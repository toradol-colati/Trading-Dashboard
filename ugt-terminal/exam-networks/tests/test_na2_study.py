"""NA 2, the test on prices, on worlds where the answer is known because it was put there.

A world: 120 companies in four sectors, 500 sessions of independent noise (1% a day). Forty companies get
six large shocks each (6%), on days drawn at random; what the others do on those days is what each test
plants. The design under test is in the docstring of xn/na2_study.py.
"""
import math
import unittest
from unittest import mock

import numpy as np

from xn import na2_study as S

N, T = 120, 500
TICKERS = [f"C{j:03d}" for j in range(N)]
SECTOR = {t: str(j % 4) for j, t in enumerate(TICKERS)}


def world(seed: int, same_day: float = 0.0, next_day: float = 0.0, whole_sector: float = 0.0, kind: str = "supplier", partner_gap: int = 41):
    """Excess returns and links. Company a (0..39) is tied to company a + partner_gap, which is `kind` for it.
    same_day, next_day: the part of a shock of a that its partner takes; whole_sector: the part that every
    company of the sector of a takes on the same day (the partner too, when it is of that sector)."""
    rng = np.random.default_rng(seed)
    e = rng.normal(0, 0.01, (T, N))
    partners: dict[str, dict[str, list[str]]] = {}
    for a in range(40):
        b = a + partner_gap
        partners.setdefault(TICKERS[a], {})[TICKERS[b]] = [kind]
        for t in rng.choice(T - 2, 6, replace=False):
            shock = float(rng.choice([-1, 1])) * 0.06
            e[t, a] += shock
            e[t, b] += same_day * shock
            e[t + 1, b] += next_day * shock
            if whole_sector:
                peers = [j for j in range(N) if j % 4 == a % 4 and j != a]
                e[t, peers] += whole_sector * shock
    return e, partners


def row(res: dict, kind: str, lag: int, null: str) -> dict:
    return next(r for r in res["rows"] if (r["kind"], r["lag"], r["null"]) == (kind, lag, null))


class Panel(unittest.TestCase):
    def test_returns_over_the_market_of_the_day(self):
        closes = {"A": {"d1": 100.0, "d2": 110.0, "d3": 110.0, "d4": 99.0}, "B": {"d1": 50.0, "d2": 50.0, "d3": 55.0, "d4": 55.0},
                  "C": {"d1": 10.0, "d2": 10.2, "d3": 10.2, "d4": 10.2, "d5": 11.0}}
        with mock.patch.object(S, "MIN_MOVING", 0.3):
            days, tickers, e, left = S.panel(closes)
        # d5 is a day of one company out of three: not a session
        self.assertEqual((days, tickers, left), (["d2", "d3", "d4"], ["A", "B", "C"], {}))
        r = np.array([[0.10, 0.0, 0.02], [0.0, 0.10, 0.0], [-0.10, 0.0, 0.0]])
        np.testing.assert_allclose(e, r - r.mean(axis=1, keepdims=True), atol=1e-12)

    def test_who_is_left_out_and_why(self):
        days = [f"2026-01-{d:02d}" for d in range(1, 21)]
        rng = np.random.default_rng(1)
        closes = {f"M{j}": dict(zip(days, 100 * np.cumprod(1 + rng.normal(0, 0.01, 20)))) for j in range(4)}
        closes["RARE"] = {d: 5.0 + i for i, d in enumerate(days[:10])}                  # a close on half of the days
        closes["STILL"] = {d: 7.0 + (i >= 15) for i, d in enumerate(days)}              # the price changes once in twenty sessions
        closes["SPLIT"] = dict(closes["M0"])
        closes["SPLIT"][days[10]] *= 0.25                                                 # a split not adjusted, for one day
        closes["ZERO"] = {d: 0.0 for d in days}
        got_days, tickers, e, left = S.panel(closes)
        self.assertEqual(got_days, days[1:])
        self.assertEqual(tickers, ["M0", "M1", "M2", "M3", "SPLIT"])
        self.assertEqual(left, {"RARE": "prezzo nel 50% dei giorni", "STILL": "prezzo fermo nel 95% delle sedute", "ZERO": "prezzo nello 0% dei giorni"})
        split = tickers.index("SPLIT")
        self.assertTrue(math.isnan(e[9, split]) and math.isnan(e[10, split]))            # the fall and the way back, both left out
        self.assertEqual(int(np.isnan(e).sum()), 2)
        np.testing.assert_allclose(np.nansum(e, axis=1), 0, atol=1e-12)                  # the market of the day is taken away
        nothing = S.panel({})
        self.assertEqual((nothing[0], nothing[1], nothing[2].size, nothing[3]), ([], [], 0, {}))
        one_day = S.panel({"A": {"d1": 1.0}})
        self.assertEqual((one_day[0], one_day[1], one_day[3]), ([], [], {"A": "nessun prezzo"}))

    def test_an_event_is_a_day_far_from_the_usual_of_that_company(self):
        rng = np.random.default_rng(2)
        e = np.clip(rng.normal(0, 0.01, (300, 4)), -0.02, 0.02)        # no day of the noise is far enough to be an event
        e[:, 1] *= 5                                                   # a company that moves five times as much: its large days are its usual
        e[50, 0], e[200, 0], e[120, 2] = 0.08, -0.07, 0.09
        e[10, 3] = math.nan
        self.assertEqual(S.events(e), [(0, 50, 1), (0, 200, -1), (2, 120, 1)])
        self.assertEqual(S.events(np.zeros((10, 2))), [])
        self.assertEqual(S.events(np.empty((0, 0))), [])
        self.assertEqual(S.events(np.full((5, 1), math.nan)), [])


class Study(unittest.TestCase):
    def test_a_partner_that_moves_the_same_day_is_found_that_day_only(self):
        e, partners = world(11, same_day=0.3)
        res = S.study(e, TICKERS, partners, SECTOR)
        self.assertEqual((res["companies"], res["days"], res["params"]), (N, T, {"threshold": 3.0, "runs": 1000, "alpha": 0.05, "rows": 12, "min_pairs": 30}))
        self.assertGreaterEqual(res["events"], 240)                       # the forty companies, six days each, and what noise adds
        for null in S.NULLS:
            same, after = row(res, "supplier", 0, null), row(res, "supplier", 1, null)
            self.assertTrue(same["pass"])
            self.assertGreater(same["z"], 8)
            self.assertAlmostEqual(same["mean"], 0.3 * 0.06, delta=0.004)
            self.assertAlmostEqual(same["null_mean"], 0.0, delta=0.002)
            self.assertFalse(after["pass"])
            self.assertGreaterEqual(same["pairs"], 230)
        # nobody is a customer or a competitor here: no pair, no judgement
        self.assertEqual({(r["pairs"], r["mean"], r["pass"]) for r in res["rows"] if r["kind"] != "supplier"}, {(0, None, None)})

    def test_a_partner_that_follows_the_day_after(self):
        e, partners = world(12, next_day=0.3, kind="customer")
        res = S.study(e, TICKERS, partners, SECTOR)
        for null in S.NULLS:
            self.assertFalse(row(res, "customer", 0, null)["pass"])
            self.assertTrue(row(res, "customer", 1, null)["pass"])

    def test_no_effect_no_row_passes(self):
        for seed in (13, 14, 15):
            e, partners = world(seed)
            res = S.study(e, TICKERS, partners, SECTOR)
            judged = [r for r in res["rows"] if r["pass"] is not None]
            self.assertEqual(len(judged), 4)
            self.assertEqual([r for r in judged if r["pass"]], [], seed)
            self.assertTrue(all(abs(r["z"]) < 3.5 for r in judged))

    def test_a_sector_that_moves_together_is_not_a_link(self):
        # the partner is a competitor of the same sector, and the whole sector takes a third of each shock
        e, partners = world(16, whole_sector=0.3, kind="competitor", partner_gap=40)
        res = S.study(e, TICKERS, partners, SECTOR)
        self.assertTrue(row(res, "competitor", 0, "any")["pass"])          # they do move with it more than a company taken at random
        self.assertFalse(row(res, "competitor", 0, "sector")["pass"])      # and not more than the others of the sector
        self.assertAlmostEqual(row(res, "competitor", 0, "sector")["null_mean"], 0.3 * 0.06, delta=0.004)
        # with a partner of another sector the sector says nothing, and nothing is found
        e, partners = world(16, whole_sector=0.3, kind="competitor", partner_gap=41)
        res = S.study(e, TICKERS, partners, SECTOR)
        self.assertFalse(row(res, "competitor", 0, "sector")["pass"])

    def test_sectors_that_move_together_do_not_deceive_the_comparison_within_the_sector(self):
        # forty worlds without any link at work: each sector has its own factor, with fat tails, and the partner is of the same sector
        sector_of = np.array([j % 4 for j in range(N)])
        within, anywhere = [], []
        for seed in range(100, 140):
            e, partners = world(seed, kind="competitor", partner_gap=40)
            e = e + (np.random.default_rng(seed + 1).standard_t(4, size=(T, 4)) * 0.006)[:, sector_of]
            res = S.study(e - e.mean(axis=1, keepdims=True), TICKERS, partners, SECTOR, runs=300)
            within += [row(res, "competitor", lag, "sector") for lag in S.HORIZONS]
            anywhere.append(row(res, "competitor", 0, "any"))
        self.assertEqual(sum(r["pass"] for r in within), 0)
        self.assertLess(sum(r["p"] < 0.05 for r in within), 0.15 * len(within))
        self.assertLess(abs(np.mean([r["z"] for r in within])), 0.5)
        self.assertGreater(np.mean([r["z"] for r in anywhere]), 3)           # against any company, what is found is the sector

    def test_few_pairs_are_counted_and_not_judged(self):
        e, partners = world(17, same_day=0.5)
        few = dict(list(partners.items())[:3])
        res = S.study(e, TICKERS, few, SECTOR)
        r = row(res, "supplier", 0, "any")
        self.assertTrue(0 < r["pairs"] < S.MIN_PAIRS)
        self.assertEqual((r["pass"], r["z"], r["null_mean"]), (None, None, None))
        self.assertGreater(r["mean"], 0.02)

    def test_who_has_no_price_and_who_has_no_sector(self):
        e, partners = world(18, same_day=0.3)
        partners["C000"]["FUORI"] = ["supplier"]                           # a linked company that is not in the panel
        partners["FUORI"] = {"C050": ["supplier"]}
        some = {t: s for t, s in SECTOR.items() if int(t[1:]) % 2 == 0}    # every other company has no sector
        res = S.study(e, TICKERS, partners, some)
        any_, sector = row(res, "supplier", 0, "any"), row(res, "supplier", 0, "sector")
        self.assertGreater(any_["pairs"], sector["pairs"])
        self.assertGreater(sector["pairs"], S.MIN_PAIRS)
        self.assertTrue(any_["pass"] and sector["pass"])
        # a sector with fewer than three companies to draw from is not a comparison: here each partner is alone in its own
        alone = {t: (f"solo{j}" if 41 <= j <= 80 else "tutti") for j, t in enumerate(TICKERS)}
        res = S.study(e, TICKERS, partners, alone)
        self.assertEqual((row(res, "supplier", 0, "sector")["pairs"], row(res, "supplier", 0, "sector")["pass"]), (0, None))
        self.assertEqual(row(res, "supplier", 0, "any")["pairs"], any_["pairs"])

    def test_the_same_numbers_every_time(self):
        e, partners = world(19, same_day=0.2)
        one, two = S.study(e, TICKERS, partners, SECTOR), S.study(e, TICKERS, partners, SECTOR)
        self.assertEqual(one, two)
        other = S.study(e, TICKERS, partners, SECTOR, seed=2)
        self.assertNotEqual(row(one, "supplier", 0, "any")["null_mean"], row(other, "supplier", 0, "any")["null_mean"])
        self.assertEqual(row(one, "supplier", 0, "any")["mean"], row(other, "supplier", 0, "any")["mean"])

    def test_an_empty_panel(self):
        res = S.study(np.empty((0, 0)), [], {}, {})
        self.assertEqual((res["events"], res["companies"], res["days"], len(res["rows"])), (0, 0, 0, 12))
        self.assertTrue(all(r["pairs"] == 0 and r["pass"] is None for r in res["rows"]))

    def test_the_codes_of_milan_are_those_of_the_table_of_ugt(self):
        from xn import funds
        self.assertLessEqual(S.MILAN, set(funds.ugt_companies()))


if __name__ == "__main__":
    unittest.main()
