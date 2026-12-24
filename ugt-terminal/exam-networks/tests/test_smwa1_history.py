"""The study on the StockTwits collection (tools/smwa1_history.py) on a small world built by hand:
authors who choose the direction well, authors who repeat one call, prices drawn at random. The
tool is not part of the image of the service: there this file is skipped."""
import math
import sys
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

import numpy as np

from tests.support import DataCase
from xn import config, prices
from xn.util import read_json, write_json

TOOLS = Path(__file__).resolve().parent.parent / "tools"
if (TOOLS / "smwa1_history.py").exists():
    sys.path.insert(0, str(TOOLS))
    import smwa1_history as H
else:
    H = None

START = date(2008, 1, 1)


@unittest.skipUnless(H, "tools/ is not in the image of the service")
class Helpers(unittest.TestCase):
    def test_ranks_and_correlation(self):
        self.assertEqual(H.rank(np.array([3.0, 1.0, 2.0, 2.0, 5.0])).tolist(), [3.0, 0.0, 1.5, 1.5, 4.0])
        self.assertAlmostEqual(H.spearman(np.arange(10.0), np.arange(10.0)[::-1] ** 3), -1.0)
        self.assertTrue(math.isnan(H.spearman(np.ones(5), np.arange(5.0))))

    def test_halves(self):
        key = np.array([1, 1, 1, 1, 2, 2, 2, 2, 2, 2, 3])
        val = np.array([1, 1, 0, 0, 1, 0, 1, 0, 1, 1, 1.0])
        _, n1, m1, n2, m2 = H.halves(key, val, None, 4)                      # author 3 has too few forecasts
        self.assertEqual((n1.tolist(), n2.tolist(), m1.tolist(), m2.tolist()), ([2, 3], [2, 3], [1.0, 2 / 3], [0.0, 2 / 3]))
        _, _, a1, _, a2 = H.halves(key, val, 2, 4)                           # first two against the next two
        self.assertEqual((a1.tolist(), a2.tolist()), ([1.0, 0.5], [0.0, 0.5]))

    def test_halves_with_a_pause(self):
        key = np.array([1] * 8 + [2] * 6)
        days = np.array([0, 1, 2, 3, 4, 20, 21, 22, 0, 1, 2, 3, 4, 5])
        val = np.array([1, 1, 0, 0, 1, 0, 1, 1, 1, 0, 1, 0, 1, 1.0])
        # author 1: first half 0.5; day 4 is inside the pause, days 20-22 are after it. Author 2 has nothing after the pause
        m1, m2 = H.halves_gap(key, days, val, 4, 10, 1)
        self.assertEqual((m1.tolist(), m2.tolist()), ([0.5], [2 / 3]))
        m1, m2 = H.halves_gap(key, days, val, 4, 10, 2, n_first=2)           # first two, then the first two after day 1 + 10
        self.assertEqual((m1.tolist(), m2.tolist()), ([1.0], [0.5]))
        self.assertEqual([H.gap_days(h) for h in (1, 5, 20)], [8, 13, 34])

    def test_round_trips_are_dropped_and_real_moves_stay(self):
        days = np.arange(12)
        close = np.array([10, 10, 0.4, 0.5, 11, 11, 60, 70, 65, 64, 66, 68.0])
        d, c = H.clean_series(days, close)
        self.assertEqual(d.tolist(), [0, 1, 4, 5, 6, 7, 8, 9, 10, 11])       # the fall to 0.4 came back, the rise to 60 did not
        self.assertEqual(c[2], 11.0)

    def test_weight_of_a_record(self):
        rng = np.random.default_rng(0)
        n = rng.integers(30, 200, 20000)
        p = np.clip(0.5 + 0.06 * rng.standard_normal(20000), 0.05, 0.95)     # true rates with a spread of 6 points
        h1 = rng.binomial(n, p).astype(float)
        f = H.fit_weight(h1, n, rng.binomial(n, p - 0.05).astype(float), n, rng)       # the level falls by 5 points after
        self.assertFalse(f["no_information"])
        self.assertTrue(50 < f["strength"] < 90)                              # 0.25 / 0.06 ** 2 - 1 = 68
        self.assertTrue(f["logloss_shrunk"] < f["logloss_raw"] and f["logloss_shrunk"] < f["logloss_mean"])
        f = H.fit_weight(h1, n, rng.binomial(n, 0.45).astype(float), n, rng)           # after, everybody is the same
        self.assertTrue(f["no_information"])
        self.assertAlmostEqual(f["logloss_shrunk"], f["logloss_mean"], places=4)
        self.assertEqual(H.fit_weight(h1[:50], n[:50], h1[:50], n[:50], rng), {"authors": 50})

    def test_weight_is_the_median_of_several_halves(self):
        rng = np.random.default_rng(1)
        n = rng.integers(30, 200, 4000)
        p = np.clip(0.5 + 0.06 * rng.standard_normal(4000), 0.05, 0.95)
        f = H.fit_weight(rng.binomial(n, p).astype(float), n, rng.binomial(n, p).astype(float), n, rng)
        self.assertEqual(f["splits"], H.N_SPLITS)
        self.assertTrue(f["strength_low"] <= f["strength"] <= f["strength_high"])
        self.assertTrue(40 < f["strength_low"] and f["strength_high"] < 110)   # every half is close to the true 68
        self.assertAlmostEqual(f["weight_at_n_min"], 30 / (30 + f["strength"]))

    def test_traits_of_the_first_half(self):
        # author 1: 4 forecasts (first half 2), author 2: 6 (first half 3), author 3: 3, too few with N_MIN = 2
        u = np.array([1, 1, 1, 1, 2, 2, 2, 2, 2, 2, 3, 3, 3])
        dd = np.array([0, 3, 5, 9, 10, 10, 12, 20, 21, 22, 1, 2, 3])
        sy = np.array([7, 7, 8, 8, 5, 6, 5, 5, 5, 5, 9, 9, 9])
        sg = np.array([1, 1, -1, 1, 1, -1, 1, 1, 1, 1, 1, 1, 1])
        with mock.patch.object(H, "N_MIN", 2):
            keep, tr = H.author_traits(u, dd, sy, sg)
        self.assertEqual(keep.tolist(), [True, True, False])
        self.assertEqual(tr["bull"].round(4).tolist(), [1.0, 0.6667])         # labels of the first half only
        self.assertEqual(tr["focus"].round(4).tolist(), [1.0, 0.6667])        # symbol 7 twice; symbol 5 twice in three
        self.assertEqual(tr["repeat"].tolist(), [0.5, 0.0])                   # the second forecast repeats the first; never for author 2
        self.assertEqual(tr["pace"].tolist(), [0.5, 1.0])                     # 2 forecasts in 4 days; 3 in 3

    def test_association_of_a_trait_with_what_came_after(self):
        rng = np.random.default_rng(1)
        x = np.arange(200.0)
        y = x + rng.normal(0, 30, 200)
        a = H.association(x, y, rng)
        self.assertTrue(a["rho"] > 0.85 and a["p"] < 0.01 and a["high"] > a["all"] > a["low"])
        self.assertEqual((a["high_share"], a["low_share"]), (0.2, 0.2))
        none = H.association(x, rng.normal(0, 1, 200), rng)
        self.assertTrue(abs(none["rho"]) < 0.2 and none["p"] > 0.01)
        down = H.association(-x, y, rng)                                      # far from zero on the other side counts the same
        self.assertTrue(down["rho"] < -0.85 and down["p"] < 0.01)
        ties = H.association(np.r_[np.ones(150), np.zeros(50)], y, rng)       # three quarters of the authors share the highest value
        self.assertEqual((ties["high_share"], ties["low_share"]), (0.75, 0.25))
        self.assertEqual(H.association(np.ones(200), y, rng), {"authors": 200})        # a trait equal for everybody says nothing
        self.assertEqual(H.association(np.r_[x[:60], np.full(140, np.nan)], y, rng)["authors"], 60)

    def test_kinds_and_benchmarks(self):
        self.assertEqual([H.kind_of(s) for s in ("AAPL", "BRK.B", "ETH.X", "BTC.X", "SPY", "ES_F", "EURUSD", "SPX")], [1, 1, 2, 3, 3, 3, 3, 3])


@unittest.skipUnless(H, "tools/ is not in the image of the service")
class World(DataCase):
    """Three shares and two tokens for 1 500 days; 150 authors who choose the direction right 7 times
    in 10, 150 who write the same label on one symbol whatever happens."""
    DAYS = 1500

    def setUp(self):
        super().setUp()
        self._patch = [mock.patch.object(H, "N_FILES", 1), mock.patch.object(H, "N_PERM", 80), mock.patch.object(H, "N_PLACEBO", 30),
                       mock.patch.object(H, "N_PLACEBO_MAIN", 30),
                       mock.patch.object(config, "RESULTS", self.tmp / "results")]
        for p in self._patch:
            p.start()
        rng = np.random.default_rng(7)
        self.rng = rng
        days = [START + timedelta(days=k) for k in range(self.DAYS + 400)]
        sessions = [d for d in days if d.weekday() < 5]
        for sym, vol in (("SPY", 0.01), ("AAA", 0.03), ("BBB", 0.03)):
            close = 50 * np.exp(np.cumsum(vol * rng.standard_normal(len(sessions))))
            write_json(H.spark_path(sym), {"symbol": sym, "dates": [d.isoformat() for d in sessions], "close": close.tolist()}, digits=None)
        for sym, vol in (("BTC.X", 0.03), ("ETH.X", 0.05)):
            close = (100 * np.exp(np.cumsum(vol * rng.standard_normal(len(days))))).tolist()
            prices._write(prices.Series("coingecko:" + H.TOKENS[sym], "llama", [d.isoformat() for d in days], close, close))
        self.vocab = ["AAA", "BBB", "ETH.X", "BTC.X", "SPY", "ZZZ"]           # ZZZ has no prices
        write_json(H.work() / "universe.json", {"symbols": [[s, 1000] for s in self.vocab[:5]]})
        series = {s: H.series_of(s) for s in self.vocab[:5]}
        self.have = self.vocab[:5]
        _, exc = H.outcome_tables(series, self.have, self.DAYS + 400)
        self.truth = exc[5]                                                    # excess return at 5 sessions by symbol row and day

    def tearDown(self):
        for p in self._patch:
            p.stop()
        super().tearDown()

    def write(self, rows: list[tuple[int, int, int, int]]) -> None:
        a = np.asarray(rows, np.int64)
        H.work().mkdir(parents=True, exist_ok=True)
        np.savez_compressed(H.work() / "part-00.npz", user=a[:, 0].astype(np.int32), day=a[:, 1].astype(np.int32),
                            sign=a[:, 2].astype(np.int8), sym=a[:, 3].astype(np.int32), vocab=np.asarray(self.vocab, dtype=object))

    def skilled(self, user: int, n: int = 90, p: float = 0.7) -> list[tuple[int, int, int, int]]:
        rows = []
        for day in self.rng.choice(np.arange(30, self.DAYS), n, replace=False):
            sym = int(self.rng.integers(0, 3))
            e = self.truth[sym, day]
            right = 1 if (np.isfinite(e) and e > 0) else -1
            rows.append((user, int(day), right if self.rng.random() < p else -right, sym))
        return rows

    def stubborn(self, user: int, n: int = 90) -> list[tuple[int, int, int, int]]:
        sym, sign = int(self.rng.integers(0, 3)), 1 if self.rng.random() < 0.8 else -1
        first = int(self.rng.integers(30, self.DAYS - 2 * n))
        return [(user, first + 2 * k, sign, sym) for k in range(n)]           # the same call every other day

    def run_study(self) -> dict:
        H.analyse()
        return read_json(config.RESULTS / "smwa1" / "history.json")

    def test_skill_is_found_and_told_from_repetition(self):
        rows = []
        for u in range(150):
            rows += self.skilled(u)
        for u in range(150, 300):
            rows += self.skilled(u, p=0.5)                                    # as many authors who toss a coin
        rows += [(900, 100, 1, 0), (900, 100, -1, 0), (900, 100, 1, 0)]       # a day with both labels: dropped
        rows += [(901, 100, 1, 1), (901, 100, 1, 1)]                          # the same label twice in a day: one forecast
        rows += [(902, 100, 1, 5)]                                            # a symbol without prices
        self.write(rows)
        h = self.run_study()
        c = h["counts"]
        self.assertEqual((c["messages_single_symbol"], c["forecasts"], c["mixed_days_dropped"]), (len(rows), 300 * 90 + 2, 1))
        self.assertEqual((c["symbols_universe"], c["symbols_with_prices"], c["forecasts_with_prices"]), (5, 5, 300 * 90 + 1))
        m = h["horizons"]["5"]
        self.assertTrue(0.58 < m["hit"] < 0.62)                               # half at 0.7, half at 0.5
        p, g, pl, w = m["persistence"], m["persistence_gap"], m["placebo"], m["weight"]
        self.assertEqual(p["authors"], 300)
        self.assertTrue(p["rho"] > 0.5 and p["rho_p"] < 0.02 and p["lift_low"] > 0.05)
        self.assertTrue(g["rho"] > 0.5 and g["gap_days"] == 13)
        self.assertTrue(pl["runs"] == 30 and pl["rho_p"] < 0.05 and abs(pl["rho_mean"]) < 0.15)     # moved in time, the skill is gone
        self.assertFalse(w["no_information"])
        self.assertTrue(w["logloss_shrunk"] < w["logloss_mean"])
        self.assertTrue(m["rated_above_coin"] > 0.3 > pl["above_coin"])
        self.assertEqual([k["n"] for k in m["curve"]], list(H.N_CURVE))
        at30 = next(k for k in m["curve"] if k["n"] == 30)                    # 30 forecasts tell the skilled from the others
        self.assertTrue(at30["rho"] > 0.4 and at30["placebo_p"] < 0.05 and abs(at30["placebo_rho_mean"]) < 0.15)
        self.assertEqual(m["by_class"][0]["class"], "azioni e fondi")
        traits = {x["trait"]: x for x in m["traits"]}
        self.assertEqual(list(traits), ["record", "bull", "focus", "repeat", "pace"])
        self.assertAlmostEqual(traits["record"]["rho"], p["rho"])             # the record as a trait is the persistence itself
        self.assertEqual(traits["record"]["authors"], 300)
        self.assertTrue(traits["record"]["net"]["rho"] > 0.4)                 # skill stays net of what the label earned
        self.assertNotIn("traits", h["horizons"]["1"])                        # main horizon only
        self.assertEqual(set(h["rule"]), {"n_min", "min_days", "main_horizon", "horizons", "top_share", "entry", "benchmark"})

    def test_repetition_without_skill_is_not_called_skill(self):
        rows = []
        for u in range(300):
            rows += self.stubborn(u)
        self.write(rows)
        m = self.run_study()["horizons"]["5"]
        p, pl = m["persistence"], m["placebo"]
        self.assertEqual(p["authors"], 300)
        # one call repeated while its outcome lasts looks persistent, and as much when the history is moved in time
        self.assertTrue(pl["rho_p"] > 0.05, (p["rho"], pl))
        self.assertTrue(abs(m["hit"] - 0.5) < 0.05)

    def test_a_share_without_its_benchmark_has_no_outcome(self):
        H.spark_path("SPY").unlink()
        self.write([(1, 100 + k, 1, k % 2) for k in range(40)] + [(2, 100, 1, 2)])       # 40 forecasts on shares, one on a token
        h = self.run_study()
        self.assertEqual((h["counts"]["symbols_with_prices"], h["counts"]["forecasts_with_prices"]), (2, 1))
