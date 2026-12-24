"""SMWA 3: the footprint of a pump in the minute prices, the clock of a group, announcements into pumps.
Prices written by hand: a flat market at 100 with 10 of volume a minute, and pushes placed where needed."""
import unittest
from datetime import datetime, timezone

from xn import pumps

UTC = timezone.utc
T0 = int(datetime(2021, 3, 6, 0, 0, tzinfo=UTC).timestamp())
DAY = 86400


def flat(start: int, end: int, price: float = 100.0, volume: float = 10.0, skip=()) -> dict[int, tuple]:
    """Minute rows of a quiet market, as {time: row}; rows are (time, open, high, low, close, base volume, quote volume, trades)."""
    return {t: (t, price, price, price, price, volume / price, volume, 3) for t in range(start, end, 60) if t not in skip}


def push(rows: dict, t: int, top: float = 130.0, volume: float = 5000.0, minutes: int = 3, settle: float = 104.0, base: float = 100.0) -> None:
    """A push that starts at minute t: `minutes` minutes that reach `top`, then the price settles."""
    for k in range(minutes):
        m = t + 60 * k
        rows[m] = (m, base if k == 0 else top, top, base if k == 0 else settle, top if k < minutes - 1 else settle, volume / top, volume, 200)
    for m in range(t + 60 * minutes, t + 60 * minutes + 180 * 60, 60):
        if m in rows:
            r = rows[m]
            rows[m] = (m, settle, settle, settle, settle, r[5], r[6], r[7])


def grid(rows: dict, start: int, end: int) -> pumps.Minutes:
    return pumps.Minutes(rows.values(), start, end)


class Footprint(unittest.TestCase):
    def setUp(self):
        self.t = T0 + 2 * DAY + 17 * 3600                      # the push starts at 17:00 of the third day
        self.rows = flat(T0, T0 + 4 * DAY)
        push(self.rows, self.t)
        self.g = grid(self.rows, T0, T0 + 4 * DAY)

    def test_jump_and_volume_at_the_minute(self):
        jump, volume = self.g.at(self.t)
        self.assertAlmostEqual(jump, 0.30)                      # top 130 against the open of two minutes before, 100
        self.assertAlmostEqual(volume, (3 * 5000 + 2 * 10) / 50)  # five minutes against the usual five minutes (50)
        self.assertEqual(self.g.at(self.t + 59), self.g.at(self.t))  # any second of the minute

    def test_quiet_minutes_measure_nothing(self):
        jump, volume = self.g.at(self.t - 6 * 3600)
        self.assertAlmostEqual(jump, 0.0)
        self.assertAlmostEqual(volume, 1.0)

    def test_the_window_looks_ahead_four_minutes(self):
        self.assertAlmostEqual(self.g.at(self.t - 4 * 60)[0], 0.30)   # the push is the fifth minute of the window
        self.assertAlmostEqual(self.g.at(self.t - 5 * 60)[0], 0.0)

    def test_first_day_cannot_be_measured(self):
        self.assertIsNone(self.g.at(T0 + 3600))                 # no day of usual volume before
        self.assertIsNone(self.g.at(T0 - 60))                   # outside the grid
        self.assertIsNotNone(self.g.at(T0 + 25 * 3600))

    def test_holes_in_the_usual_day(self):
        holes = set(range(self.t - 20 * 3600, self.t - 14 * 3600, 60))      # six hours of 24 missing: 75% is there
        g = grid({t: r for t, r in self.rows.items() if t not in holes}, T0, T0 + 4 * DAY)
        self.assertIsNone(g.at(self.t))
        holes = set(range(self.t - 20 * 3600, self.t - 16 * 3600, 60))      # four hours missing: 83%
        g = grid({t: r for t, r in self.rows.items() if t not in holes}, T0, T0 + 4 * DAY)
        jump, volume = g.at(self.t)
        self.assertAlmostEqual(jump, 0.30)
        self.assertAlmostEqual(volume, 15020 / (10 * 1200 / 288))          # the usual volume counts the minutes that are there

    def test_a_missing_minute_in_the_window(self):
        rows = dict(self.rows)
        del rows[self.t + 4 * 60]
        self.assertIsNone(grid(rows, T0, T0 + 4 * DAY).at(self.t))

    def test_pair_without_trades_before(self):
        rows = flat(T0, T0 + 4 * DAY, volume=0.0)
        push(rows, self.t)
        self.assertEqual(grid(rows, T0, T0 + 4 * DAY).at(self.t)[1], pumps.VOLUME_CAP)

    def test_returns_and_peak(self):
        g = self.g
        self.assertAlmostEqual(g.ret(self.t, 0, 30), 104 / 130 - 1)     # bought at the close of the first minute
        self.assertAlmostEqual(g.ret(self.t, -62, -2), 0.0)
        self.assertIsNone(g.ret(self.t, 0, 10 * DAY))
        top, minutes = g.peak(self.t)
        self.assertAlmostEqual(top, 0.30)
        self.assertEqual(minutes, 0)

    def test_grid_alignment(self):
        with self.assertRaises(ValueError):
            pumps.Minutes([], T0 + 1, T0 + 3600)
        self.assertEqual(self.g.index(self.t + 59), self.g.index(self.t))
        self.assertEqual(self.g.time(self.g.index(self.t)), self.t)


class Episodes(unittest.TestCase):
    def setUp(self):
        self.t = T0 + 2 * DAY + 17 * 3600
        self.rows = flat(T0, T0 + 4 * DAY)

    def test_one_push_one_episode(self):
        push(self.rows, self.t)
        e = pumps.episodes(grid(self.rows, T0, T0 + 4 * DAY), 0.10, 50)
        self.assertEqual(len(e), 1)
        e = e[0]
        self.assertEqual(e["time"], self.t - 4 * 60)            # the first window that holds the push
        self.assertEqual(e["end"], self.t + 2 * 60)             # the last one whose reference is still the old price
        self.assertEqual(e["spike"], self.t)
        self.assertTrue(e["round"])
        self.assertAlmostEqual(e["jump"], 0.30)
        self.assertAlmostEqual(e["back"], (130 - 104) / 30)     # 26 of the 30 points given back
        self.assertAlmostEqual(e["runup"], 0.0)
        self.assertEqual(pumps.signs(e), {"round": True, "back": True, "runup": False})

    def test_thresholds(self):
        push(self.rows, self.t)
        g = grid(self.rows, T0, T0 + 4 * DAY)
        self.assertEqual(pumps.episodes(g, 0.31, 50), [])
        self.assertEqual(pumps.episodes(g, 0.10, 400), [])
        self.assertEqual(len(pumps.episodes(g, 0.30, 300)), 1)

    def test_two_pushes_close_are_one_episode_and_far_are_two(self):
        push(self.rows, self.t)
        push(self.rows, self.t + 40 * 60, top=140.0, base=104.0, settle=106.0)
        push(self.rows, self.t + 6 * 3600 + 17 * 60, top=150.0, base=106.0, settle=150.0, minutes=5)
        e = pumps.episodes(grid(self.rows, T0, T0 + 4 * DAY), 0.10, 50)
        self.assertEqual(len(e), 2)
        self.assertAlmostEqual(e[0]["jump"], 140 / 104 - 1)      # the strongest minute describes the episode
        self.assertEqual(e[0]["spike"], self.t)                  # equal volumes: the first
        self.assertFalse(e[1]["round"])                          # 23:17
        self.assertAlmostEqual(e[1]["back"], 0.0)                # it stays up
        self.assertEqual(pumps.signs(e[1])["back"], False)

    def test_run_up_before(self):
        for m in range(self.t - 40 * 60, self.t, 60):            # forty minutes at 103 before the push
            r = self.rows[m]
            self.rows[m] = (m, 103.0, 103.0, 103.0, 103.0, r[5], r[6], r[7])
        push(self.rows, self.t, base=103.0)
        e = pumps.episodes(grid(self.rows, T0, T0 + 4 * DAY), 0.10, 50)[0]
        self.assertAlmostEqual(e["runup"], 0.03)
        self.assertTrue(pumps.signs(e)["runup"])

    def test_only_from_a_position(self):
        push(self.rows, self.t)
        g = grid(self.rows, T0, T0 + 4 * DAY)
        self.assertEqual(pumps.episodes(g, 0.10, 50, first=g.index(self.t + 3600)), [])
        self.assertEqual(len(pumps.episodes(g, 0.10, 50, first=g.index(self.t - 3600))), 1)


class Clock(unittest.TestCase):
    def test_vote_finds_the_shift(self):
        t = T0 + 2 * DAY + 17 * 3600
        rows = flat(T0, T0 + 4 * DAY)
        push(rows, t)
        g = grid(rows, t - 15 * 3600 - 2 * 3600, t + 15 * 3600 + 3 * 3600)
        hours, ratio, jump = pumps.vote(g, t + 2 * 3600 + 7)     # the group wrote 19:00:07
        self.assertEqual(hours, 2)
        self.assertAlmostEqual(jump, 0.30)
        self.assertAlmostEqual(ratio, 15020 / 50)
        self.assertTrue(pumps.clear((hours, ratio, jump)))
        hours, _, _ = pumps.vote(g, t - 3 * 3600)                # a clock behind UTC
        self.assertEqual(hours, -3)

    def test_no_push_no_clear_vote(self):
        t = T0 + 2 * DAY + 17 * 3600
        g = grid(flat(T0, T0 + 4 * DAY), t - 16 * 3600, t + 16 * 3600)
        v = pumps.vote(g, t)
        self.assertEqual(v[0], 0)                                # equal volumes: the nearest hour
        self.assertFalse(pumps.clear(v))
        self.assertFalse(pumps.clear(None))
        self.assertIsNone(pumps.vote(grid({}, t - 16 * 3600, t + 16 * 3600), t))

    def test_clock_by_year(self):
        votes = [(2018, 1)] * 4 + [(2020, 2)] * 5 + [(2021, 2), (2021, 3)]
        self.assertEqual(pumps.clock(votes, 2018), 1)
        self.assertEqual(pumps.clock(votes, 2020), 2)
        self.assertEqual(pumps.clock(votes, 2019), 1)            # two years equally near: the earlier
        self.assertEqual(pumps.clock(votes, 2021), 2)            # two votes are not a clock: the nearest year with one
        self.assertEqual(pumps.clock(votes, 2023), 2)
        self.assertIsNone(pumps.clock([(2020, 2), (2020, 2)], 2020))
        self.assertEqual(pumps.clock([(2019, 2), (2020, 2), (2021, 2)], 2020), 2)   # all years together
        self.assertIsNone(pumps.clock([(2019, 2), (2020, 3), (2021, 2), (2021, 1)], 2020))   # no agreement
        self.assertEqual(pumps.clock([(2020, 2)] * 4 + [(2020, 3)], 2020), 2)       # four out of five
        self.assertIsNone(pumps.clock([(2020, 2)] * 3 + [(2020, 3)], 2020))         # three out of four


class Events(unittest.TestCase):
    def test_grouping(self):
        t = float(T0 + 17 * 3600)
        rows = [
            {"id": 0, "group": "B", "time": t + 2, "exchange": "binance", "pair": "ABC/BTC", "flags": []},
            {"id": 1, "group": "A", "time": t, "exchange": "binance", "pair": "ABC/BTC", "flags": ["late"]},
            {"id": 2, "group": "A", "time": t + 500, "exchange": "binance", "pair": "ABC/BTC", "flags": []},      # a reminder, same pump
            {"id": 3, "group": "C", "time": t + 1000, "exchange": "binance", "pair": "ABC/BTC", "flags": []},     # chained: 500 s after the last
            {"id": 4, "group": "C", "time": t + 1700, "exchange": "binance", "pair": "ABC/BTC", "flags": []},     # more than ten minutes later
            {"id": 5, "group": "A", "time": t, "exchange": "yobit", "pair": "ABC/BTC", "flags": []},
            {"id": 6, "group": "A", "time": t, "exchange": "binance", "pair": "XYZ/BTC", "flags": []},
        ]
        e = pumps.events(rows)
        self.assertEqual(len(e), 4)
        first = next(x for x in e if x["exchange"] == "binance" and x["pair"] == "ABC/BTC")
        self.assertEqual(first["groups"], ["A", "B", "C"])
        self.assertEqual(first["time"], t)
        self.assertEqual(first["rows"], 4)
        self.assertEqual(sorted(first["ids"]), [0, 1, 2, 3])
        self.assertEqual(first["first"], {"A": t, "B": t + 2, "C": t + 1000})
        self.assertEqual(first["flags"], ["late"])
        self.assertEqual([x["time"] for x in e], sorted(x["time"] for x in e))
        self.assertEqual(e[-1]["groups"], ["C"])

    def test_times_and_keys(self):
        self.assertEqual(pumps.naive_ts("2021-03-07T19:00:07"), datetime(2021, 3, 7, 19, 0, 7, tzinfo=UTC).timestamp())
        self.assertEqual(pumps.token_key(" bnt "), "BNT")
        self.assertEqual(pumps.token_key("$Wind-Han 2"), "WINDHAN2")


if __name__ == "__main__":
    unittest.main()
