"""SMWA 2: assets and types, bursts against the same hour of the week, pairing of the bursts."""
import unittest

from xn import smwa2

W = smwa2.WEEK


def flat(weeks: int, level: int = 2) -> list[int]:
    return [level] * (W * weeks)


class Assets(unittest.TestCase):
    def test_tags_of_ugt_become_assets(self):
        self.assertEqual(smwa2.asset_of("NASDAQ"), "NDX")
        self.assertEqual(smwa2.asset_of("usd"), "DXY")
        self.assertEqual(smwa2.asset_of("EUR"), "EURUSD")
        self.assertEqual(smwa2.asset_of("BTC"), "BTC")

    def test_types(self):
        self.assertEqual(smwa2.asset_type("BTC"), "cripto")
        self.assertEqual(smwa2.asset_type("NASDAQ"), "macro")
        self.assertEqual(smwa2.asset_type("GOLD"), "materie prime")
        self.assertEqual(smwa2.asset_type("OIL"), "materie prime")
        self.assertEqual(smwa2.asset_type("TSLA"), "azioni")
        self.assertEqual(set(smwa2.TYPES), set(smwa2.TYPE_LABEL))

    def test_assets_of_a_news_item(self):
        got = smwa2.assets_of(["BTC", "USD", "DXY", "UCG"], "Oil slides, natural gas and silver follow")
        self.assertEqual(got, ["BTC", "DXY", "OIL", "SILVER", "NATGAS"])       # each once, Milan-only shares out
        self.assertEqual(smwa2.assets_of([], "A silvery moon over Brentwood"), [])   # whole words only
        self.assertEqual(smwa2.assets_of(None, ""), [])

    def test_symbols_of_stocktwits(self):
        self.assertEqual(smwa2.social_symbols("BTC"), ("BTC.X",))
        self.assertEqual(smwa2.social_symbols("TSLA"), ("TSLA",))
        self.assertIn("SPY", smwa2.social_symbols("SPX"))
        self.assertNotIn("GOLD", smwa2.social_symbols("GOLD"))     # GOLD on StockTwits is a mining company
        symbols = [s for group in smwa2.SOCIAL.values() for s in group]
        self.assertEqual(len(symbols), len(set(symbols)))          # a symbol counts for one asset only

    def test_on_calendar(self):
        self.assertTrue(smwa2.on_calendar(["Tesla Q3 earnings beat estimates", "Tesla shares jump"]))
        self.assertFalse(smwa2.on_calendar(["Tesla recalls cars", "Tesla shares fall", "Tesla results due"]))
        self.assertTrue(smwa2.on_calendar(["Fed decision: rates unchanged"]))
        self.assertFalse(smwa2.on_calendar([]))
        self.assertFalse(smwa2.on_calendar(["", "Exchange hacked"]))


class Bursts(unittest.TestCase):
    def test_usual_level(self):
        c = flat(10)
        c[W * 9 + 5 - W] = 50                      # one of the eight weeks was itself a burst: the median ignores it
        self.assertEqual(smwa2.baseline(c, W * 9 + 5), 2.0)
        self.assertIsNone(smwa2.baseline(c, W * 5 + 5))            # five weeks back only
        self.assertEqual(smwa2.baseline(c, W * 6 + 5), 2.0)

    def test_three_times_the_usual_and_at_least_five(self):
        c = flat(10)
        t = W * 9 + 20
        c[t] = 6
        c[t + 1] = 5                               # under three times
        self.assertEqual(smwa2.burst_hours(c), [t])
        quiet = flat(10, 0)
        quiet[t] = 5                               # usual zero counts as one: five is enough, four is not
        quiet[t + 3] = 4
        self.assertEqual(smwa2.burst_hours(quiet), [t])
        self.assertEqual(smwa2.burst_hours(quiet, floor=3), [t, t + 3])

    def test_no_burst_without_enough_history(self):
        c = flat(10)
        c[W * 5 + 3] = 100
        c[W * 6 + 3] = 100
        self.assertEqual(smwa2.burst_hours(c), [W * 6 + 3])
        self.assertEqual(smwa2.burst_hours(c, lo=W), [])           # the series starts a week later: five weeks back only

    def test_the_hour_of_the_week_is_the_yardstick(self):
        c = flat(10)
        for w in range(10):
            c[W * w + 14] = 40                     # every week the same hour is busy (the market opens)
        self.assertEqual(smwa2.burst_hours(c), [])
        c[W * 9 + 15] = 40                         # the same count an hour later is a burst
        self.assertEqual(smwa2.burst_hours(c), [W * 9 + 15])

    def test_distance_from_the_usual(self):
        c = flat(10, 4)
        t = W * 9
        c[t] = 12                                  # 4 + 4 x sqrt(4)
        c[t + 1] = 11
        self.assertEqual(smwa2.burst_hours(c, ratio=4.0, rule="z"), [t])

    def test_episodes(self):
        c = [0] * 100
        for t, x in ((10, 7), (11, 9), (15, 9), (30, 6)):
            c[t] = x
        got = smwa2.episodes([10, 11, 15, 30], c)
        self.assertEqual(got, [{"start": 10, "end": 15, "peak": 11, "hours": 3}, {"start": 30, "end": 30, "peak": 30, "hours": 1}])
        self.assertEqual(smwa2.episodes([], c), [])
        self.assertEqual(len(smwa2.episodes([10, 17], c)), 2)      # seven hours apart


class Pairing(unittest.TestCase):
    SOCIAL = [{"start": 100, "end": 102, "peak": 101, "hours": 3}, {"start": 130, "end": 131, "peak": 131, "hours": 2}]

    def lead(self, t, **kw):
        p = smwa2.pair(t, self.SOCIAL, **kw)
        return p["lead"], smwa2.lead_class(p)

    def test_nearest_burst_of_messages(self):
        self.assertEqual(self.lead(110), (10, "social"))
        self.assertEqual(self.lead(120), (-10, "news"))
        self.assertEqual(self.lead(100), (0, "same"))
        self.assertEqual(self.lead(115), (15, "social"))           # equally near: the earlier one
        self.assertEqual(self.lead(76), (-24, "news"))
        self.assertEqual(self.lead(75), (None, "none"))
        self.assertEqual(self.lead(154), (24, "social"))

    def test_a_burst_already_going_on(self):
        long_one = [{"start": 100, "end": 160, "peak": 120, "hours": 40}]
        p = smwa2.pair(163, long_one)
        self.assertEqual((p["lead"], p["running"], smwa2.lead_class(p)), (None, True, "running"))
        p = smwa2.pair(170, long_one)              # ended ten hours before
        self.assertEqual((p["lead"], p["running"], smwa2.lead_class(p)), (None, False, "none"))

    def test_window_and_peak(self):
        self.assertEqual(self.lead(115, window=12), (None, "none"))
        self.assertEqual(self.lead(111, window=12), (11, "social"))
        self.assertEqual(self.lead(120, key="peak"), (-11, "news"))        # peaks at 101 and 131
        self.assertEqual(self.lead(110, key="peak"), (9, "social"))
        self.assertEqual(smwa2.pair(50, [])["lead"], None)


class Panel(unittest.TestCase):
    MONTHS = ["2021-02", "2021-03", "2021-04", "2021-05", "2021-06"]

    def counts(self, *v: int) -> dict[str, int]:
        return {m: x for m, x in zip(self.MONTHS, v) if x}

    def test_outlets_read_all_along_at_a_steady_level(self):
        got = smwa2.stable_panel({
            "steady.example": self.counts(100, 120, 90, 110, 130),
            "small.example": self.counts(12, 10, 15, 11, 30),            # 30 is within three times the median (12)
            "arrives.example": self.counts(0, 0, 400, 500, 450),          # not read at the start
            "leaves.example": self.counts(300, 280, 310, 0, 0),
            "jumps.example": self.counts(100, 110, 90, 100, 301),         # one month above three times the median
            "dips.example": self.counts(100, 110, 33, 100, 105),          # one month below a third of it
            "thin.example": self.counts(9, 20, 20, 20, 20),               # fewer than ten in a month
        }, self.MONTHS)
        self.assertEqual(got, ["steady.example", "small.example"])        # the largest first

    def test_limits_are_inclusive(self):
        self.assertEqual(smwa2.stable_panel({"a": self.counts(10, 30, 30, 30, 90)}, self.MONTHS), ["a"])     # exactly a third, exactly three times
        self.assertEqual(smwa2.stable_panel({"a": self.counts(10, 30, 30, 30, 91)}, self.MONTHS), [])
        self.assertEqual(smwa2.stable_panel({}, self.MONTHS), [])
        self.assertEqual(smwa2.stable_panel({"a": {"2021-02": 50}}, []), [])


class Words(unittest.TestCase):
    def test_tokens_keep_letters_and_drop_a_final_s(self):
        self.assertEqual(smwa2.tokens("Tesla SHARES fall 12% as Q3 miss; the boss says 'no'"),
                         ["tesla", "share", "fall", "miss", "the", "boss", "says"])      # four letters: untouched

    def test_a_text_counts_a_word_once(self):
        doc = smwa2.document(["recall recall of trucks", "recall widens"])
        self.assertEqual(doc["recall"], 2)
        self.assertEqual(doc["truck"], 1)
        self.assertNotIn("of", doc)

    def test_a_word_in_every_document_weighs_nothing(self):
        docs = [{"tesla": 3, "recall": 1}, {"tesla": 1, "strike": 2}, {"tesla": 5}]
        idf = smwa2.rarity(docs)
        self.assertEqual(idf["tesla"], 0.0)
        self.assertAlmostEqual(idf["recall"], 0.6931471805599453)      # log(4 / 2)
        self.assertEqual(smwa2.weighted(docs[2], idf), {})
        self.assertAlmostEqual(smwa2.weighted(docs[1], idf)["strike"], (1 + 0.6931471805599453) * 0.6931471805599453)

    def test_cosine_by_hand(self):
        self.assertAlmostEqual(smwa2.cosine({"a": 3.0, "b": 4.0}, {"a": 4.0, "c": 3.0}), 12 / 25)
        self.assertEqual(smwa2.cosine({"a": 1.0}, {"b": 1.0}), 0.0)
        self.assertEqual(smwa2.cosine({}, {"b": 1.0}), 0.0)
        self.assertAlmostEqual(smwa2.cosine({"a": 2.0}, {"a": 7.0}), 1.0)

    def test_quantile_interpolates(self):
        self.assertAlmostEqual(smwa2.quantile([4, 1, 3, 2], 0.5), 2.5)
        self.assertAlmostEqual(smwa2.quantile(list(range(21)), 0.95), 19.0)
        with self.assertRaises(ValueError):
            smwa2.quantile([], 0.5)

    def test_same_thing_needs_enough_other_dates_and_a_strict_excess(self):
        others = [i / 100 for i in range(21)]                # 0.00 ... 0.20, quantile 0.95 = 0.19
        self.assertIsNone(smwa2.same_thing(0.9, others[:19]))
        self.assertTrue(smwa2.same_thing(0.191, others))
        self.assertFalse(smwa2.same_thing(0.19, others))
        self.assertFalse(smwa2.same_thing(0.0, [0.0] * 30))  # no word in common is never "the same thing"


class Topics(unittest.TestCase):
    TABLE = [{"id": 3, "words": [["earnings", 0.5]], "vector": [["earnings", 0.5], ["beat", 0.3], ["earnings beat", 0.2], ["guidance", 0.1]]},
             {"id": 7, "words": [["recall", 0.6], ["vehicles", 0.3], ["safety", 0.2]]},
             {"id": 9, "words": [["earnings", 0.9]]}]

    def test_index_takes_the_long_vector_when_there_is_one(self):
        index = smwa2.topic_index(self.TABLE)
        self.assertEqual([k for k, _, _ in index], [3, 7, 9])
        self.assertEqual(len(index[0][1]), 4)
        self.assertAlmostEqual(index[2][2], 0.9)
        self.assertAlmostEqual(index[1][2], 0.7)                 # sqrt(0.36 + 0.09 + 0.04)

    def test_the_nearest_topic(self):
        index = smwa2.topic_index(self.TABLE)
        self.assertEqual(smwa2.topic_of("Chipmaker earnings beat estimates, guidance raised", index), 3)
        self.assertEqual(smwa2.topic_of("Carmaker to RECALL 2 million vehicles", index), 7)

    def test_one_word_is_not_enough(self):
        index = smwa2.topic_index(self.TABLE)
        self.assertIsNone(smwa2.topic_of("Earnings season opens", index))       # topic 9 is the nearest, with one word only
        self.assertIsNone(smwa2.topic_of("Nothing of the kind", index))
        self.assertIsNone(smwa2.topic_of("", index))
        self.assertEqual(smwa2.topic_of("Earnings season opens", index, need=1), 9)

    def test_a_pair_of_words_counts_when_adjacent(self):
        index = smwa2.topic_index([{"id": 1, "words": [["price target", 1.0], ["analyst", 0.1], ["lifts", 0.1]]}])
        self.assertEqual(smwa2.topic_of("Analyst lifts price target", index), 1)
        self.assertEqual(smwa2.topic_of("Analyst lifts target, price unchanged", index), 1)      # two single words of the topic
        self.assertIsNone(smwa2.topic_of("Target price", index))                # neither the pair nor two words of the topic

    def test_a_title_between_two_topics_gets_none(self):
        table = [{"id": 1, "words": [["rates", 0.5], ["fed", 0.5]]}, {"id": 2, "words": [["rates", 0.5], ["ecb", 0.5]]},
                 {"id": 3, "words": [["oil", 0.7], ["opec", 0.7]]}]
        index = smwa2.topic_index(table)
        self.assertIsNone(smwa2.topic_of("Fed and ECB hold rates", index))      # as near to topic 1 as to topic 2
        self.assertEqual(smwa2.topic_of("Fed holds rates", index), 1)
        # by hand: 4 words and 3 pairs, score (0.7 + 0.7) / (sqrt(0.98) * sqrt(7)), no other topic with two words
        self.assertEqual(smwa2.topic_of("OPEC cuts oil output", index), 3)
        self.assertIsNone(smwa2.topic_of("OPEC cuts oil output", index, margin=0.6))      # 0.5345 from nothing: under the margin asked


if __name__ == "__main__":
    unittest.main()
