"""Nightly step of SMWA 2: the three tabs from the study of the package, from a small table of topics
and from a hand-built archive of news in the format written by the feed step."""
import copy
import json
from datetime import timedelta

from tests.support import DataCase, assert_blocks
from xn import config, smwa2
from xn import smwa2_pages as pages
from xn.steps import smwa2_daily as step
from xn.util import StepError, iso, now, write_json, write_jsonl

REAL = config.RESULTS


def topic(k, words, social, moved, top, n=40, judged=True, cal=0):
    return {"id": k, "words": [[w, x] for w, x in words[:20]], "vector": [[w, x] for w, x in words], "titles": 3 * n, "episodes": n + cal,
            "off_calendar": n, "on_calendar": cal, "types": {"macro": 0, "cripto": 0, "materie prime": 0, "azioni": n + cal}, "social": social,
            "moved": moved, "moved_max": top, "news": 0.1, "moved_news": 0.2, "lead_median": 5, "judged": judged,
            "passes": bool(judged and social > top)}


TOPICS = {"generated": "2026-12-24T00:00:00Z", "period": ["2021-02-01", "2023-08-31"], "series": "b", "library": "BERTopic",
          "config": {"svd": 100, "min_cluster_size": 40}, "episodes": 100, "titles": 400, "titles_outside": 40, "episodes_outside": 5,
          "by_words": {"titles_with_topic": 360, "same_topic": 250, "other_topic": 10, "no_topic": 100, "titles_outside": 40, "outside_given_a_topic": 12},
          "topics": [topic(1, [("recall", 0.6), ("vehicles", 0.4), ("brake", 0.3), ("fault", 0.3)], 0.55, 0.25, 0.35),
                     topic(2, [("earnings", 0.6), ("beat", 0.4), ("estimates", 0.4), ("guidance", 0.2)], 0.30, 0.28, 0.40, cal=12),
                     topic(3, [("lawsuit", 0.7), ("court", 0.5), ("judge", 0.3)], 0.60, 0.20, 0.30, n=10, judged=False)]}


def article(i, source, title, t, tickers):
    return {"id": f"a{i}", "source": source, "url": f"https://example.org/{i}", "title": title, "body": "", "published_at": iso(t),
            "ingested_at": iso(t + timedelta(minutes=3)), "first_seen": iso(t), "tickers": tickers}


class Step(DataCase):
    def setUp(self):
        super().setUp()
        self.results = self.tmp / "results"
        (self.results / "smwa2").mkdir(parents=True)
        self.study = json.loads((REAL / "smwa2" / "study.json").read_text(encoding="utf-8"))
        config.RESULTS = self.results
        self.put(self.study, TOPICS)
        t = now()
        self.news = [
            article(1, "WSJ", "Sample Motors to recall 200,000 vehicles over a brake fault", t - timedelta(hours=3), ["TSLA"]),
            article(2, "COINDESK", "Bitcoin steadies as traders wait for the week ahead", t - timedelta(hours=12), ["BTC"]),
            article(3, "FINANCIALTIMES", "Chipmaker earnings beat estimates and guidance is raised", t - timedelta(hours=30), ["NVDA"]),
            article(4, "REUTERS", "Oil slips as crude stocks build", t - timedelta(hours=40), []),            # commodity read from the title
            article(5, "WSJ", "A profile of a museum director", t - timedelta(hours=5), []),                   # no asset of the study
            article(6, "WSJ", "Old story about recall of vehicles", t - timedelta(hours=60), ["TSLA"]),      # outside the window
        ]
        write_jsonl(config.work("feed") / "news.jsonl", self.news)
        write_json(config.work("feed") / "meta.json", {"fetched": iso(t), "articles": len(self.news), "ranking_days": []})

    def tearDown(self):
        config.RESULTS = REAL
        super().tearDown()

    def put(self, study, topics):
        for name, obj in (("study.json", study), ("topics.json", topics)):
            path = self.results / "smwa2" / name
            if obj is None:
                path.unlink(missing_ok=True)
            else:
                path.write_text(json.dumps(obj), encoding="utf-8")

    def test_three_tabs_from_the_package(self):
        step.main()
        for tab in ("oggi", "regola", "temi"):
            assert_blocks(self, self.tab("smwa2", tab)["blocks"])
        oggi = self.tab("smwa2", "oggi")
        self.assertEqual(self.kpi(oggi, "Notizie delle ultime 48 ore"), "5")
        rows = self.table(oggi, "Le notizie")["rows"]
        self.assertEqual([r["title"]["label"][:12] for r in rows], ["Sample Motor", "Bitcoin stea", "Chipmaker ea", "Oil slips as"])      # newest first
        self.assertEqual([r["type"] for r in rows], ["Azioni", "Cripto", "Azioni", "Materie prime"])
        self.assertEqual(rows[0]["topic"], "recall, vehicles, brake")
        self.assertEqual(rows[0]["topic_social"], 55.0)
        self.assertEqual(rows[0]["_tone"], "warn")                          # its topic is preceded by messages more than by chance
        self.assertIsNone(rows[1]["topic"])
        self.assertEqual(rows[2]["topic"], "earnings, beat, estimates")
        self.assertNotIn("_tone", rows[2])                                  # judged, does not pass
        self.assertAlmostEqual(rows[0]["age"], 3.0, places=1)
        self.assertEqual(rows[0]["fresh"], 94.0)                            # 1 - 3 / 48
        self.assertEqual(rows[3]["assets"], ["OIL"])
        by_type = {r["type"]: r for r in self.table(oggi, "Per tipo di notizia")["rows"]}
        self.assertEqual(by_type["Azioni"]["today"], 2)
        self.assertEqual(by_type["Macro"]["today"], 0)
        msg = self.result("smwa2_daily")["message"]
        self.assertIn("5 notizie in 48 ore, 4 su un'attività dello studio, 2 con un tema", msg)
        self.assertEqual(self.tab("smwa2", "regola")["data_through"], self.study["period"][1])

    def test_the_numbers_of_the_rule_are_those_of_the_study(self):
        step.main()
        s = self.study
        regola = self.tab("smwa2", "regola")
        rows = {r["type"]: r for r in self.table(regola, "Per tipo di notizia")["rows"]}
        off = s["main"]["off"]
        self.assertEqual(rows["Tutte"]["n"], off["tutte"]["n"])
        self.assertAlmostEqual(rows["Azioni"]["social"], 100 * off["azioni"]["share"]["social"], places=3)
        self.assertAlmostEqual(rows["Azioni"]["moved"], 100 * off["azioni"]["moved"]["social"], places=3)
        for t in smwa2.TYPES:
            want = s["rule"][t]["hours"] if s["rule"][t]["applies"] else 0.0
            self.assertEqual(rows[smwa2.TYPE_LABEL[t]]["hours"], want)
        self.assertEqual(len(self.table(regola, "Cambiando le scelte")["rows"]), len(s["variants"]))
        notice = self.blocks(regola, "notice")[0]["text"]
        if not any(s["rule"][t]["applies"] for t in smwa2.TYPES):
            self.assertIn("nessun tipo di notizia ottiene una correzione", notice)
            self.assertEqual(self.kpi(regola, "Correzione della freschezza"), "nessuna")

    def test_a_type_that_passes_corrects_the_freshness(self):
        s = copy.deepcopy(self.study)
        s["rule"]["azioni"].update(applies=True, hours=6.0, passes=[True, True, True])
        self.put(s, TOPICS)
        step.main()
        oggi = self.tab("smwa2", "oggi")
        assert_blocks(self, oggi["blocks"])
        self.assertEqual(self.kpi(oggi, "Correzione della freschezza"), "applicata")
        rows = self.table(oggi, "Le notizie")["rows"]
        self.assertEqual(rows[0]["fresh"], 94.0)
        self.assertEqual(rows[0]["fixed"], 81.0)                            # 1 - (3 + 6) / 48
        self.assertEqual(rows[1]["fixed"], rows[1]["fresh"])                # crypto: no correction
        self.assertIn("correzione per azioni", self.result("smwa2_daily")["message"])
        self.assertIn("Ottengono una correzione: azioni (6,0 ore)", self.blocks(oggi, "notice")[0]["text"])

    def test_without_the_study_the_tabs_say_so(self):
        self.put(None, TOPICS)
        with self.assertRaises(StepError):
            step.main()
        for tab in ("oggi", "regola", "temi"):
            b = self.tab("smwa2", tab)["blocks"]
            self.assertEqual((b[0]["type"], b[0]["tone"]), ("notice", "error"))

    def test_without_the_topics_the_rule_is_still_shown(self):
        self.put(self.study, None)
        step.main()
        temi = self.tab("smwa2", "temi")["blocks"]
        self.assertEqual((temi[0]["type"], temi[0]["tone"]), ("notice", "error"))
        rows = self.table(self.tab("smwa2", "oggi"), "Le notizie")["rows"]
        self.assertTrue(all(r["topic"] is None for r in rows))
        self.assertTrue(self.result("smwa2_daily")["warnings"])

    def test_no_news_with_an_asset(self):
        write_jsonl(config.work("feed") / "news.jsonl", [self.news[4]])
        step.main()
        oggi = self.tab("smwa2", "oggi")
        assert_blocks(self, oggi["blocks"])
        self.assertIn("non ha raccolto notizie", self.blocks(oggi, "notice")[-1]["text"])


class Package(DataCase):
    def test_the_package_holds_the_study_and_the_topics(self):
        s, t = pages.study(), pages.topics()
        self.assertIsNotNone(s)
        self.assertIsNotNone(t)
        assert_blocks(self, pages.rule_blocks(s, t))
        assert_blocks(self, pages.topics_blocks(t, s))
        # nothing of a title or of a message is in the package: words only
        for x in t["topics"]:
            self.assertTrue(all(len(w.split()) <= 2 for w, _ in x["vector"]))
        index = smwa2.topic_index(t["topics"])
        self.assertEqual(len(index), len(t["topics"]))
