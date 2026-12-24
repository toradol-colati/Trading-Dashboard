"""SMWA 2, the study of the history (tools/smwa2_build.py) on two hand-built series.
The tool is not part of the image of the service: there these tests are skipped.

One asset, twenty-six weeks of hours; the period starts in week 9, and a burst of news can be found
from week 15 (the usual level of an hour needs six earlier weeks inside the period). Messages: 2 an hour,
always. News: 1 an hour, always. Three bursts of news of 10 titles, in weeks 16, 18 and 20, at hours 20,
76 and 132 of the week. A burst of 30 messages 5 hours before the first, one 30 hours before the second
(outside the window of a day), one 3 hours after the third. So: messages first, nothing, news first; and
no burst of messages falls within a day of a burst of news moved by whole weeks.
"""
import sys
import unittest
from datetime import date
from pathlib import Path

from xn import smwa2

TOOLS = Path(__file__).resolve().parent.parent / "tools"
if (TOOLS / "smwa2_build.py").exists():
    sys.path.insert(0, str(TOOLS))
    import numpy as np
    import smwa2_build as build
else:
    build = None

W = smwa2.WEEK


def series():
    hours = 26 * W
    soc = np.full((1, hours), 2, dtype=np.int32)
    news = np.full((1, hours), 1, dtype=np.int32)
    starts = [16 * W + 20, 18 * W + 76, 20 * W + 132]
    for t in starts:
        news[0, t] = 10
    for t, d in zip(starts, (-5, -30, 3)):
        soc[0, t + d] = 30
    return {"assets": ["TSLA"], "hours": hours, "start": 9 * W, "lo": 0, "soc": soc, "soc3": soc, "news_a": news, "news_b": news,
            "news_a_all": news, "news_b_all": news}, starts


@unittest.skipIf(build is None, "tools/ is not in this image")
class Study(unittest.TestCase):
    def test_pairs_classes_and_moved_copies(self):
        s, starts = series()
        eps = build.analyse(s, dict(build.MAIN))
        self.assertEqual([e["start"] for e in eps], starts)
        self.assertEqual([e["class"] for e in eps], ["social", "none", "news"])
        self.assertEqual([e["lead"] for e in eps], [5, None, -3])
        self.assertEqual({e["type"] for e in eps}, {"azioni"})
        for e in eps:
            self.assertEqual(len(e["moved"]), 16)
            self.assertTrue(all(m is None or m[0] == "none" for m in e["moved"]))
        # week 16 moved back by eight weeks is week 8, before the start of the period; weeks 18 and 20 moved
        # forward reach week 26, past the end of the series, with one shift (+8) and with three (+6, +7, +8)
        self.assertEqual([sum(1 for m in e["moved"] if m is None) for e in eps], [1, 1, 3])

    def test_a_burst_before_the_usual_level_exists_is_not_found(self):
        s, starts = series()
        s["news_a"] = s["news_a"].copy()
        s["news_a"][0, 12 * W + 40] = 10                      # week 12: three weeks of usual level only
        eps = build.analyse(s, dict(build.MAIN))
        self.assertEqual([e["start"] for e in eps], starts)
        # the series with the time of reading has its usual levels from the first hour: there the burst is found
        s["news_b"] = s["news_a"]
        self.assertEqual(len(build.analyse(s, dict(build.MAIN, time="b"))), 4)

    def test_summary_by_hand(self):
        s, _ = series()
        eps = build.analyse(s, dict(build.MAIN))
        x = build.summary(eps)
        self.assertEqual(x["n"], 3)
        self.assertAlmostEqual(x["share"]["social"], 1 / 3)
        self.assertAlmostEqual(x["share"]["news"], 1 / 3)
        self.assertAlmostEqual(x["share"]["none"], 1 / 3)
        self.assertEqual(x["moved"]["social"], 0.0)
        self.assertEqual(x["lead_median"], 5)
        self.assertEqual(x["news_ahead_median"], 3)
        self.assertFalse(x["judged"])                         # three bursts: under the thirty asked
        self.assertFalse(x["passes"])
        self.assertIsNone(x["net_social"])

    def test_a_row_is_judged_from_thirty_bursts_and_passes_above_every_copy(self):
        base = {"class": "social", "lead": 4, "moved": [("none", None, None)] * 16}
        eps = [dict(base) for _ in range(20)] + [dict(base, **{"class": "none", "lead": None}) for _ in range(10)]
        x = build.summary(eps)
        self.assertTrue(x["judged"])
        self.assertAlmostEqual(x["share"]["social"], 2 / 3)
        self.assertAlmostEqual(x["net_social"], 2 / 3)
        self.assertTrue(x["passes"])
        # one moved copy as high as the observed share: no longer above all of them
        for e in eps[:20]:
            e["moved"] = [("social", 4, 0)] + [("none", None, None)] * 15
        y = build.summary(eps)
        self.assertAlmostEqual(y["moved_max_social"], 2 / 3)
        self.assertFalse(y["passes"])
        self.assertAlmostEqual(y["moved"]["social"], (2 / 3) / 16)

    def test_histogram_counts_each_lead(self):
        s, _ = series()
        h = build.histogram(build.analyse(s, dict(build.MAIN)), 24)
        self.assertEqual(h["lead"][0], -24)
        self.assertEqual(h["observed"][h["lead"].index(5)], 1)
        self.assertEqual(h["observed"][h["lead"].index(-3)], 1)
        self.assertEqual(sum(h["observed"]), 2)
        self.assertEqual(sum(h["moved"]), 0)

    def test_a_wider_window_reaches_the_far_burst(self):
        s, _ = series()
        eps = build.analyse(s, dict(build.MAIN, window=48))
        self.assertEqual([e["class"] for e in eps], ["social", "social", "news"])
        self.assertEqual(eps[1]["lead"], 30)

    def test_small_helpers(self):
        self.assertEqual(build.months_between(date(2021, 11, 20), date(2022, 2, 1)), ["2021-11", "2021-12", "2022-01", "2022-02"])
        self.assertEqual(build._quantile([5, 1, 3], 0.5), 3)
        self.assertIsNone(build._quantile([], 0.5))
        good = [10.0] * 10 + [200.0] * 90
        self.assertTrue(build.outlet_clock(100, 2, good))
        self.assertFalse(build.outlet_clock(100, 6, good))                 # too many declared times after the reading
        self.assertFalse(build.outlet_clock(100, 0, [200.0] * 100))        # none read within the hour: a clock hours off
        self.assertFalse(build.outlet_clock(40, 0, [10.0] * 40))           # too few titles to judge


@unittest.skipIf(build is None, "tools/ is not in this image")
class Words(unittest.TestCase):
    def test_counts_of_the_same_thing(self):
        moved_none = [("none", None, None)] * 16
        eps = []
        for k in range(40):
            cls = "social" if k < 20 else "news" if k < 30 else "none"
            eps.append({"id": k, "class": cls, "lead": 6 if cls == "social" else (-2 if cls == "news" else None), "moved": list(moved_none)})
        eps[0]["moved"] = [("social", 3, 0)] + [("none", None, None)] * 15
        verdict = {k: (k < 5) for k in range(18)}                  # of the twenty pairs "messages first": 18 judged, 5 the same thing
        verdict.update({k: False for k in range(20, 30)})
        placebo = {(0, 0): True}
        x = build._words_stats(eps, verdict, placebo)
        self.assertEqual((x["social"]["pairs"], x["social"]["judged"], x["social"]["same"]), (20, 18, 5))
        self.assertAlmostEqual(x["social"]["share"], 5 / 18)
        self.assertEqual((x["news"]["judged"], x["news"]["same"]), (10, 0))
        self.assertEqual((x["social"]["moved_judged"], x["social"]["moved_same"]), (1, 1))
        self.assertAlmostEqual(x["first_and_same"], 5 / 40)
        self.assertAlmostEqual(x["moved_max_first_and_same"], 1 / 40)
        self.assertAlmostEqual(x["moved_first_and_same"], (1 / 40) / 16)
        self.assertTrue(x["passes"])
        self.assertEqual(x["social"]["lead_median_same"], 6)


if __name__ == "__main__":
    unittest.main()
