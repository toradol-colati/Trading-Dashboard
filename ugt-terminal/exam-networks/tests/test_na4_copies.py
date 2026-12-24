"""Daily step of NA 4 on a hand-built archive in the format written by the feed step: copies,
voices of a story, ranking of the News page as it is and as it would be, order of the sources."""
from datetime import timedelta

from tests.support import DataCase
from xn import config
from xn.steps import na4_copies as step
from xn.util import iso, now, write_json, write_jsonl

TEXT_A = ("The fictional Example Exchange stopped all withdrawals on Tuesday after its security team found an "
          "unauthorised transfer from one of its hot wallets, the company said in a statement.")
TEXT_B = ("Customers of Example Exchange could not move their coins for hours while the venue investigated what "
          "it described as a breach of a single wallet, people familiar with the matter said.")


def article(i, source, title, body, t):
    return {"id": f"a{i}", "source": source, "url": f"https://example.org/{i}", "title": title, "body": body,
            "published_at": iso(t), "ingested_at": iso(t + timedelta(minutes=3)), "first_seen": iso(t), "tickers": []}


def card(aid, source, title, related, scores, sentiment=0.1):
    return {"id": aid, "title": title, "source": source, "cluster_size": len(related) + 1, "sentiment_compound": sentiment,
            "related_sources": [{"id": r["id"], "source": r["source"], "title": r["title"], "url": r["url"]} for r in related],
            "section_scores": scores}


class Copies(DataCase):
    def setUp(self):
        super().setUp()
        t0 = (now() - timedelta(days=1)).replace(hour=9, minute=0, second=0, microsecond=0)
        self.day = t0.strftime("%Y-%m-%d")
        head = "Example Exchange halts withdrawals after a security incident on Tuesday"
        self.a = [
            article(1, "COINDESK", head, TEXT_A, t0),
            article(2, "COINTELEGRAPH", head + " - Cointelegraph", TEXT_A, t0 + timedelta(minutes=30)),      # same text, other source
            article(3, "COINDESK", "Example Exchange halts withdrawals after a security incident on Tuesday morning", "", t0 + timedelta(hours=2)),
            article(4, "THEBLOCK", "Example Exchange pauses withdrawals following wallet breach", TEXT_B, t0 + timedelta(minutes=50)),
            article(5, "FINANCIALTIMES", "Central bank of Sampleland keeps its policy rate unchanged for a third meeting", "", t0 + timedelta(hours=1)),
            article(6, "WSJ", "Sample Motors recalls two hundred thousand vehicles over a brake fault", "", t0 + timedelta(hours=3)),
        ]
        feed = config.work("feed")
        write_jsonl(feed / "news.jsonl", self.a)
        write_json(feed / "meta.json", {"fetched": iso(now()), "articles": len(self.a), "ranking_days": [self.day]})
        a = self.a
        write_json(feed / f"intelligence-{self.day}.json", {"day": self.day, "sections": [], "all_selected": [
            card("a1", "COINDESK", a[0]["title"], [a[1], a[2], a[3]], {"crypto_stablecoin": 6.0, "extreme_sentiment": 9.0}),
            card("a5", "FINANCIALTIMES", a[4]["title"], [], {"crypto_stablecoin": 5.2, "macro_relevant": 4.0}),
            card("a6", "WSJ", a[5]["title"], [], {"crypto_stablecoin": 3.0}),
        ]})

    def test_groups_voices_and_ranking(self):
        step.main()
        tab = self.tab("na4", "copie")
        self.assertEqual(self.kpi(tab, "Articoli in archivio"), 6)
        self.assertEqual(self.kpi(tab, "Articoli che ripetono"), 2)          # a2 repeats a1, a3 almost repeats a1
        self.assertEqual(self.kpi(tab, "Storie contate più del dovuto"), 1)
        groups = self.table(tab, "Articoli con lo stesso testo")["rows"]
        self.assertEqual(len(groups), 1)
        self.assertEqual(groups[0]["n"], 3)
        self.assertEqual(groups[0]["origin"], "CoinDesk")                    # out 30 minutes before the copy
        self.assertEqual([d["href"] for d in groups[0]["_detail"]], ["https://example.org/1", "https://example.org/2", "https://example.org/3"])
        rank = {(r["section"], r["title"]): r for r in self.table(tab, "Classifica della pagina News")["rows"]}
        crypto = rank[("Crypto e stablecoin", self.a[0]["title"])]
        # 4 articles, 2 voices (CoinDesk with its copy on Cointelegraph, The Block): 6.0 - 2 * 0.75 = 4.5, below 5.2
        self.assertEqual((crypto["old"], crypto["new"], crypto["size"], crypto["voices"]), (1, 2, 4, 2))
        self.assertAlmostEqual(crypto["score_new"], 4.5)
        # alone in its section: the score drops, the place does not change, so the card is not listed there
        self.assertNotIn(("Sentiment estremo", self.a[0]["title"]), rank)
        a = self.a
        c = card("a1", "COINDESK", a[0]["title"], [a[1], a[2], a[3]], {"extreme_sentiment": 9.0})
        self.assertAlmostEqual(step.corrected(c, 2)["extreme_sentiment"], 9.0 - 2 * (0.75 + 1.3))
        up = rank[("Crypto e stablecoin", self.a[4]["title"])]
        self.assertEqual((up["old"], up["new"]), (2, 1))
        lead = {r["source"]: r for r in self.table(tab, "Stessa storia su più fonti")["rows"]}
        self.assertEqual(lead["CoinDesk"]["first"], 1)
        self.assertEqual({r["chance"] for r in lead.values()}, {0.3})         # one story, three sources: one in three each
        self.assertEqual(lead["The Block"]["behind"], 2)
        self.assertEqual(self.result("na4_copies")["data_through"], self.day)

    def test_card_that_entered_a_section_only_through_copies_leaves_it(self):
        c = card("a1", "COINDESK", "t", [self.a[2]], {"extreme_sentiment": 5.0}, sentiment=0.05)
        self.assertEqual(step.corrected(c, 1), {})
        c = card("a1", "COINDESK", "t", [self.a[2]], {"extreme_sentiment": 5.0}, sentiment=0.4)
        self.assertAlmostEqual(step.corrected(c, 1)["extreme_sentiment"], 5.0 - 0.75 - 1.3)
        self.assertEqual(step.corrected(c, 2), {"extreme_sentiment": 5.0})

    def test_empty_archive(self):
        write_jsonl(config.work("feed") / "news.jsonl", [])
        step.main()
        self.assertEqual(self.blocks(self.tab("na4", "copie"), "notice")[0]["tone"], "warn")

    def test_without_ranking(self):
        write_json(config.work("feed") / "meta.json", {"fetched": iso(now()), "articles": 6, "ranking_days": []})
        step.main()
        tab = self.tab("na4", "copie")
        self.assertTrue(any("classifica" in b["text"].lower() for b in self.blocks(tab, "notice")))
        self.assertEqual(len(self.table(tab, "Articoli con lo stesso testo")["rows"]), 1)
