"""Daily step of SMWA 1 on forecasts and prices written by hand: outcome of a forecast, who gets the
point, score of an author, the three tabs."""
import unittest
from datetime import date, datetime, timedelta, timezone
from unittest import mock

from tests.support import DataCase
from xn import config, prices
from xn.steps import smwa1_daily as step
from xn.util import write_json

UTC = timezone.utc


def series(source: str, first: str, closes: list[float], weekdays_only: bool = False, adj: list[float] | None = None) -> prices.Series:
    d, dates = date.fromisoformat(first), []
    while len(dates) < len(closes):
        if not weekdays_only or d.weekday() < 5:
            dates.append(d.isoformat())
        d += timedelta(days=1)
    return prices.Series("X", source, dates, list(closes), list(adj or closes), label="Sample")


def forecast(said: str, direction: str = "up", horizon: int = 2, **kw) -> dict:
    """A forecast entered in the register one hour after it was said (unless created_at is given)."""
    made = said[:11] + f"{int(said[11:13]) + 1:02d}" + said[13:] if "T" in said and said[11:13].isdigit() and int(said[11:13]) < 23 else said
    return {"id": kw.pop("id", said + direction), "author": "Ann", "platform": "X", "asset": "BTC", "direction": direction,
            "horizon_days": horizon, "said_at": said, "created_at": made, **kw}


class Outcome(unittest.TestCase):
    TODAY = date(2026, 12, 23)

    def test_token_enters_at_the_close_of_the_day_of_the_forecast(self):
        s = series("llama", "2026-12-10", [100, 101, 99, 104, 103])           # closes of 10, 11, 12, 13, 14 December
        o = step.evaluate(forecast("2026-12-11T15:00:00Z"), s, self.TODAY)
        self.assertEqual((o["status"], o["entry_day"], o["exit_day"], o["deadline"]), ("closed", "2026-12-11", "2026-12-13", "2026-12-13"))
        self.assertAlmostEqual(o["ret"], 104 / 101 - 1)
        self.assertTrue(o["hit"])
        self.assertFalse(step.evaluate(forecast("2026-12-11T15:00:00Z", "down"), s, self.TODAY)["hit"])
        # said one minute before midnight: the close of that day still comes after the forecast
        self.assertEqual(step.evaluate(forecast("2026-12-11T23:59:00Z"), s, self.TODAY)["entry_day"], "2026-12-11")

    def test_share_enters_at_the_first_session_after_the_day_of_the_forecast(self):
        s = series("yahoo", "2026-12-07", [10, 11, 12, 13, 14, 15, 16], weekdays_only=True)       # Mon 7 ... Tue 15 December
        friday = step.evaluate(forecast("2026-12-11T10:00:00Z", horizon=1), s, self.TODAY)        # deadline on Saturday
        self.assertEqual((friday["entry_day"], friday["exit_day"], friday["status"]), ("2026-12-14", "2026-12-15", "closed"))
        monday = step.evaluate(forecast("2026-12-07T10:00:00Z", horizon=5), s, self.TODAY)        # deadline on Saturday 12
        self.assertEqual((monday["entry_day"], monday["exit_day"]), ("2026-12-08", "2026-12-14"))
        self.assertAlmostEqual(monday["ret"], 15 / 11 - 1)

    def test_the_return_uses_adjusted_closes_and_the_page_shows_the_traded_ones(self):
        s = series("yahoo", "2026-12-07", [100, 100, 98, 98], weekdays_only=True, adj=[98, 98, 98, 98])   # a dividend of 2 in between
        o = step.evaluate(forecast("2026-12-07T10:00:00Z", "down", horizon=2), s, self.TODAY)
        self.assertEqual((o["entry"], o["exit"], o["ret"], o["hit"]), (100, 98, 0.0, False))      # no move net of the dividend: nobody is right

    def test_open_waiting_stale_and_without_price(self):
        s = series("llama", "2026-12-18", [100, 102, 101, 105, 110])          # closes of 18 ... 22 December
        o = step.evaluate(forecast("2026-12-20T08:00:00Z", horizon=10), s, self.TODAY)
        self.assertEqual((o["status"], o["days_left"], o["exit_day"]), ("open", 7, "2026-12-22"))
        self.assertAlmostEqual(o["ret"], 110 / 101 - 1)
        self.assertIsNone(o["hit"])
        self.assertEqual(step.evaluate(forecast("2026-12-23T08:00:00Z"), s, self.TODAY)["status"], "waiting")      # said today
        self.assertEqual(step.evaluate(forecast("2026-12-22T08:00:00Z", horizon=1), s, self.TODAY)["status"], "open")
        old = series("llama", "2026-11-01", [100, 102, 101])
        self.assertEqual(step.evaluate(forecast("2026-11-02T08:00:00Z", horizon=10), old, self.TODAY)["status"], "stale")
        self.assertEqual(step.evaluate(forecast("2026-12-20T08:00:00Z"), None, self.TODAY)["status"], "noprice")
        self.assertEqual(step.evaluate(forecast("not a date"), s, self.TODAY)["status"], "noprice")

    def test_the_session_of_today_is_not_final(self):
        s = series("yahoo", "2026-12-21", [10, 11, 12])                       # 21, 22, 23 December: the last one is today
        cut = step.final_part(s, self.TODAY)
        self.assertEqual((cut.dates, cut.close, cut.label), (["2026-12-21", "2026-12-22"], [10, 11], "Sample"))
        self.assertIs(step.final_part(s, date(2026, 12, 24)), s)
        self.assertIsNone(step.final_part(None, self.TODAY))


class Registered(unittest.TestCase):
    """The score uses only prices that came after the forecast was in the register."""
    TODAY = date(2026, 12, 23)
    TOKEN = series("llama", "2026-12-10", [100, 101, 99, 104, 103, 104, 106, 108, 107])           # closes of 10 ... 18 December
    SHARE = series("yahoo", "2026-12-07", [10, 11, 12, 13, 14, 15, 16, 17, 18, 19], weekdays_only=True)   # Mon 7 ... Fri 18 December

    def test_registered_before_its_entry_price_is_scored_as_said(self):
        f = forecast("2026-12-11T15:00:00Z", horizon=4, created_at="2026-12-11T23:30:00Z")
        o = step.outcome(f, self.TOKEN, self.TODAY)
        self.assertEqual((o["late"], o["entry_day"], o["exit_day"]), (None, "2026-12-11", "2026-12-15"))
        # a share said on Saturday and registered on Sunday enters on Monday either way
        weekend = step.outcome(forecast("2026-12-12T10:00:00Z", horizon=4, created_at="2026-12-13T20:00:00Z"), self.SHARE, self.TODAY)
        self.assertEqual((weekend["late"], weekend["entry_day"]), (None, "2026-12-14"))

    def test_registered_later_is_scored_from_the_registration(self):
        f = forecast("2026-12-11T15:00:00Z", horizon=4, created_at="2026-12-12T01:00:00Z")          # the close of 11 December existed already
        o = step.outcome(f, self.TOKEN, self.TODAY)
        self.assertEqual((o["entry_day"], o["exit_day"], o["deadline"], o["status"]), ("2026-12-12", "2026-12-15", "2026-12-15", "closed"))
        self.assertAlmostEqual(o["ret"], 104 / 99 - 1)
        self.assertEqual((o["late"]["days"], o["late"]["scored"], o["late"]["registered"]), (1, True, "2026-12-12"))
        self.assertEqual(o["late"]["own"]["entry_day"], "2026-12-11")
        self.assertAlmostEqual(o["late"]["own"]["ret"], 104 / 101 - 1)
        # a share said on Friday morning enters on Monday; registered on Monday, it enters on Tuesday
        share = step.outcome(forecast("2026-12-11T10:00:00Z", horizon=7, created_at="2026-12-14T10:00:00Z"), self.SHARE, self.TODAY)
        self.assertEqual((share["entry_day"], share["late"]["own"]["entry_day"], share["late"]["days"], share["exit_day"]),
                         ("2026-12-15", "2026-12-14", 3, "2026-12-18"))

    def test_registered_after_half_of_its_horizon_stays_out(self):
        f = forecast("2026-12-11T15:00:00Z", horizon=4, created_at="2026-12-14T09:00:00Z")          # three days late on four
        o = step.outcome(f, self.TOKEN, self.TODAY)
        self.assertEqual((o["late"]["scored"], o["late"]["days"], o["entry_day"]), (False, 3, "2026-12-11"))       # shown on the author's terms
        two = step.outcome({**f, "created_at": "2026-12-13T09:00:00Z"}, self.TOKEN, self.TODAY)     # two days late on four: still scored
        self.assertEqual((two["late"]["scored"], two["entry_day"]), (True, "2026-12-13"))
        day = step.outcome(forecast("2026-12-11T15:00:00Z", horizon=1, created_at="2026-12-12T00:10:00Z"), self.TOKEN, self.TODAY)
        self.assertFalse(day["late"]["scored"])                                # a one-day call registered the day after has nothing left to score

    def test_a_change_of_the_forecast_restarts_the_clock(self):
        f = forecast("2026-12-11T15:00:00Z", horizon=6, created_at="2026-12-11T16:00:00Z")
        self.assertIsNone(step.outcome(f, self.TOKEN, self.TODAY)["late"])
        edited = {**f, "direction": "down", "fixed_at": "2026-12-13T12:00:00Z"}                     # direction turned two days later
        o = step.outcome(edited, self.TOKEN, self.TODAY)
        self.assertEqual((o["entry_day"], o["late"]["days"], o["late"]["scored"]), ("2026-12-13", 2, True))
        self.assertAlmostEqual(o["ret"], 108 / 104 - 1)
        self.assertFalse(o["hit"])
        self.assertTrue(o["late"]["edited"])
        row = {**edited, "outcome": o, "count": "scored"}
        self.assertEqual(step.count_badge(row)["label"], "conta dalla modifica")
        self.assertTrue(step.count_text(row).startswith("asset, direzione o orizzonte modificati 2 giorni dopo essere stata detta: prezzi ed esito "
                                                        "partono dalla modifica. Dal giorno in cui è stata detta: +6,9% (sbagliata)"))
        late = step.outcome({**edited, "fixed_at": "2026-12-16T12:00:00Z"}, self.TOKEN, self.TODAY)       # five days later on six
        self.assertEqual(step.count_badge({**edited, "outcome": late, "count": "late"})["label"], "modificata tardi")

    def test_nothing_to_compare_yet(self):
        waiting = step.outcome(forecast("2026-12-19T10:00:00Z", created_at="2026-12-21T10:00:00Z"), self.TOKEN, self.TODAY)
        self.assertEqual((waiting["status"], waiting["late"]), ("waiting", None))
        before = step.outcome(forecast("2026-12-11T15:00:00Z", created_at="2026-12-11T14:00:00Z"), self.TOKEN, self.TODAY)
        self.assertIsNone(before["late"])
        self.assertIsNone(step.outcome(forecast("2026-12-11T15:00:00Z"), None, self.TODAY)["late"])
        # registered after the last close available: the entry from the registration is still to come
        s = series("llama", "2026-12-10", [100, 101, 99])
        late = step.outcome(forecast("2026-12-11T15:00:00Z", horizon=8, created_at="2026-12-13T10:00:00Z"), s, date(2026, 12, 13))
        self.assertEqual((late["status"], late["late"]["scored"], late["late"]["own"]["entry_day"]), ("waiting", True, "2026-12-11"))


class Score(unittest.TestCase):
    def rows(self) -> list[dict]:
        closed = {"status": "closed", "hit": True, "ret": 0.1}
        missed = {"status": "closed", "hit": False, "ret": 0.05}
        open_ = {"status": "open", "hit": None, "ret": 0.0}
        late = {"status": "closed", "hit": True, "ret": 0.5, "late": {"days": 2, "scored": False}}
        return [
            {**forecast("2026-11-01T10:00:00Z", id="f0"), "author": "Ann", "outcome": late},        # registered when most of its horizon had gone
            {**forecast("2026-12-01T10:00:00Z", id="f1"), "author": "Ann", "source": "Guru", "outcome": closed},
            {**forecast("2026-12-03T10:00:00Z", id="f2"), "author": "Bob", "source": "guru", "outcome": closed},      # Bob repeats the same call
            {**forecast("2026-12-04T10:00:00Z", "down", id="f3"), "author": "Ann", "source": "Guru", "outcome": missed},   # other direction: counts
            {**forecast("2026-12-09T10:00:00Z", id="f4"), "author": "Ann", "source": "Guru", "outcome": open_},       # 8 days after f1: a new call
            {**forecast("2026-12-05T10:00:00Z", id="f5"), "author": "Ann", "outcome": closed},                        # Ann's own call
            {**forecast("2026-12-06T10:00:00Z", id="f6", asset="ETH"), "author": "Ann", "outcome": missed},
        ]

    def test_the_point_goes_to_the_source_and_a_repeated_call_counts_once(self):
        rows = self.rows()
        units = step.scored_units(rows)
        self.assertEqual([(u["id"], u["who"], u["repeats"]) for u in units],
                         [("f1", "Guru", 1), ("f3", "Guru", 0), ("f5", "Ann", 0), ("f6", "Ann", 0), ("f4", "Guru", 0)])
        self.assertEqual(units[0]["repeated_by"], {"Ann", "Bob"})
        self.assertEqual(next(r for r in rows if r["id"] == "f2")["unit_of"], "f1")
        self.assertEqual({r["id"]: r["count"] for r in rows}, {"f0": "late", "f1": "scored", "f2": "repeat", "f3": "scored", "f4": "scored",
                                                               "f5": "scored", "f6": "scored"})

    def test_a_source_is_marked_when_someone_repeats_it(self):
        closed = {"status": "closed", "hit": True, "ret": 0.1}
        rows = [{**forecast("2026-12-01T10:00:00Z", id="g1"), "author": "Guru", "outcome": closed},
                {**forecast("2026-12-02T10:00:00Z", id="g2"), "author": "Bob", "source": "Guru", "outcome": closed}]
        units = step.scored_units(rows)
        self.assertEqual([(u["who"], u["is_source"], u["repeats"]) for u in units], [("Guru", True, 1)])

    def test_prices_as_text(self):
        self.assertEqual([step.price_text(x) for x in (44252.25, 70.3804, 0.7375, 0.00234567, 0.00002345678, 5.83e-11, None)],
                         ["44.252", "70,38", "0,7375", "0,002346", "0,00002346", "0,0000000000583", None])

    def test_estimate_pulled_towards_a_coin(self):
        table = {r["who"]: r for r in step.author_table(step.scored_units(self.rows()), 30, 100.0)}
        guru, ann = table["Guru"], table["Ann"]
        self.assertEqual((guru["n"], guru["hits"], guru["open"], guru["is_source"], guru["rated"], guru["missing"]), (2, 1, 1, True, False, 28))
        self.assertEqual((ann["n"], ann["hits"], ann["is_source"]), (2, 1, False))
        self.assertAlmostEqual(guru["hold_ret"], (0.1 + 0.05) / 2)            # the asset rose both times, whatever was said
        self.assertAlmostEqual(guru["est"], (50 + 1) / (100 + 2))
        self.assertAlmostEqual(guru["mean_ret"], (0.1 - 0.05) / 2)            # the missed bearish call lost 5%
        many = [{"id": f"g{k}", "who": "Pro", "is_source": False, "asset": "BTC", "direction": "up", "said_at": "", "platform": "X",
                 "outcome": {"status": "closed", "hit": k < 30, "ret": 0.01}, "repeats": 0, "repeated_by": set()} for k in range(40)]
        pro = step.author_table(many, 30, 100.0)[0]
        self.assertTrue(pro["rated"])
        self.assertAlmostEqual(pro["est"], 80 / 140)                          # 75% observed, 57% estimated
        self.assertTrue(pro["low"] < pro["est"] < pro["high"] and pro["better"] > 0.9)

    def test_beta_summary(self):
        low, high, better = step.beta_summary(1, 1)
        self.assertAlmostEqual(low, 0.1, places=3)
        self.assertAlmostEqual(high, 0.9, places=3)
        self.assertAlmostEqual(better, 0.5, places=6)
        low, high, better = step.beta_summary(60, 40)
        self.assertAlmostEqual(better, 0.9781, places=3)                      # exact value of P(Beta(60, 40) > 0.5)
        self.assertTrue(0.53 < low < 0.55 and 0.65 < high < 0.67)


HISTORY = {
    "rule": {"n_min": 30, "min_days": 10, "main_horizon": 5, "horizons": [5], "entry": "chiusura della prima seduta dopo il giorno del messaggio",
             "benchmark": "SPY per azioni e fondi"},
    "counts": {"messages_single_symbol": 1000, "forecasts": 900, "authors": 50, "bull_share": 0.8, "symbols_universe": 5, "symbols_with_prices": 4,
               "forecasts_with_prices": 800, "first_day": "2010-06-02", "last_day": "2022-12-31"},
    "horizons": {"5": {
        "forecasts": 700, "authors": 45, "hit": 0.48, "hit_raw": 0.51, "authors_rated": 12, "forecasts_of_rated": 500,
        "count_quantiles": {"0.5": 3.0, "0.9": 20.0, "0.99": 90.0}, "rated_above_coin": 0.1, "rated_below_coin": 0.2,
        "rated_hit_quantiles": {"0.05": 0.3, "0.25": 0.42, "0.5": 0.48, "0.75": 0.55, "0.95": 0.66},
        "persistence": {"authors": 300, "rho": 0.2, "rho_p": 0.001, "top_second": 0.55, "all_second": 0.5, "bottom_second": 0.46, "lift": 0.05,
                        "lift_low": 0.03, "lift_high": 0.07},
        "persistence_gap": {"authors": 280, "rho": 0.15, "rho_p": 0.002, "top_second": 0.54, "all_second": 0.5, "bottom_second": 0.47, "lift": 0.04,
                            "lift_low": 0.02, "lift_high": 0.06, "gap_days": 13},
        "persistence_raw": {"authors": 300}, "persistence_crowd": {"authors": 300}, "persistence_stance": {"authors": 300},
        "placebo": {"runs": 100, "rho_mean": 0.05, "rho_p95": 0.08, "rho_p": 0.01, "lift_mean": 0.01, "lift_p95": 0.02, "lift_p": 0.01,
                    "above_coin": 0.06, "below_coin": 0.07},
        "curve": [{"n": 5, "authors": 40}, {"n": 30, "authors": 300, "rho": 0.12, "rho_p": 0.001, "lift": 0.03, "lift_low": 0.01, "lift_high": 0.05,
                                                     "placebo_rho_mean": 0.02, "placebo_rho_p95": 0.05, "placebo_p": 0.01}],
        "by_sign": [{"sign": "rialzo", "n": 600, "hit": 0.47, "hit_raw": 0.52, "median_excess": -0.002, "median_return": 0.001},
                    {"sign": "ribasso", "n": 100, "hit": 0.53, "hit_raw": 0.46, "median_excess": 0.001, "median_return": 0.002}],
        "by_class": [{"class": "azioni e fondi", "n": 600, "hit": 0.48, "hit_raw": 0.51}, {"class": "token", "n": 0, "hit": None, "hit_raw": None}],
        "by_year": [{"year": 2021, "n": 700, "hit": 0.48, "hit_raw": 0.51, "bull_share": 0.8}],
        "weight": {"authors": 300, "splits": 21, "strength": 120.0, "strength_low": 100.0, "strength_high": 150.0, "no_information": False,
                   "weight_at_n_min": 0.2, "mean_first": 0.48, "mean_second": 0.47,
                   "logloss_shrunk": 0.69, "logloss_raw": 0.7, "logloss_mean": 0.692, "logloss_coin": 0.6931},
        "weight_raw": {"authors": 300, "splits": 21, "strength": 90.0, "strength_low": 70.0, "strength_high": 115.0, "no_information": False,
                       "weight_at_n_min": 0.25, "mean_first": 0.51, "mean_second": 0.5,
                       "logloss_shrunk": 0.69, "logloss_raw": 0.7, "logloss_mean": 0.692, "logloss_coin": 0.6931},
        "traits": [
            {"trait": "record", "authors": 300, "rho": 0.2, "p": 0.001, "high": 0.55, "low": 0.46, "all": 0.5, "high_share": 0.2, "low_share": 0.2,
             "net": {"authors": 300, "rho": 0.18, "p": 0.001, "high": 0.02, "low": -0.02, "all": 0.0, "high_share": 0.2, "low_share": 0.2}},
            {"trait": "bull", "authors": 300, "rho": -0.3, "p": 0.001, "high": 0.44, "low": 0.56, "all": 0.5, "high_share": 0.6, "low_share": 0.2,
             "net": {"authors": 300, "rho": 0.01, "p": 0.8, "high": 0.0, "low": 0.0, "all": 0.0, "high_share": 0.6, "low_share": 0.2}},
            {"trait": "pace", "authors": 300, "rho": 0.02, "p": 0.7, "high": 0.5, "low": 0.5, "all": 0.5, "high_share": 0.2, "low_share": 0.2,
             "net": {"authors": 300, "rho": 0.2, "p": 0.001, "high": 0.0, "low": 0.0, "all": 0.0, "high_share": 0.2, "low_share": 0.2}},
            {"trait": "focus", "authors": 300}],
    }},
}


class Verdict(unittest.TestCase):
    def main(self, **changes) -> dict:
        m = {k: (dict(v) if isinstance(v, dict) else v) for k, v in HISTORY["horizons"]["5"].items()}
        for key, value in changes.items():
            m[key] = {**m[key], **value}
        return m

    def test_four_readings(self):
        self.assertEqual(step.verdict(self.main(), 30)[1], "good")
        text, tone = step.verdict(self.main(placebo={"rho_p": 0.6}), 30)
        self.assertEqual(tone, "warn")
        self.assertIn("spostando nel tempo", text)
        self.assertIn("Nel registro, a 30 previsioni lo storico pesa il 25%", text)      # 30 / (30 + 90), the weight the register uses
        text, tone = step.verdict(self.main(persistence_gap={"lift_low": -0.01}), 30)
        self.assertIn("non regge con una pausa", text)
        text, tone = step.verdict(self.main(persistence={"rho_p": 0.4}), 30)
        self.assertIn("non distingue", text)
        self.assertEqual(step.verdict({"persistence": {"authors": 3}}, 30)[1], "warn")

    def test_a_row_of_the_curve_passes_only_below_five_percent_divided_by_the_rows(self):
        def row(n, p, rho_p=0.001, low=0.01):
            return {"n": n, "authors": 500, "rho": 0.2, "rho_p": rho_p, "lift": 0.03, "lift_low": low, "lift_high": 0.05, "placebo_p": p}
        main = self.main()
        main["curve"] = [row(5, 0.3), row(10, 0.02), row(30, 0.011), row(100, 0.002), row(200, 0.002, rho_p=0.2), {"n": 400, "authors": 10}]
        level, beyond = step.curve_level(main)
        self.assertAlmostEqual(level, 0.01)                                    # five rows have the comparison
        self.assertEqual(beyond, [100])                                        # 0.02 would pass alone, not among five; 200 is not beyond chance
        text, tone = step.verdict({**main, "placebo": {**main["placebo"], "rho_p": 0.6}}, 30)
        self.assertEqual(tone, "warn")
        self.assertIn("Fa eccezione chi ha uno storico lungo: con 100 previsioni alle spalle", text)
        self.assertEqual(step.curve_level({"curve": [{"n": 5, "authors": 3}]}), (None, []))

    def test_weight_from_the_study(self):
        self.assertEqual(step.rule(None), (30, step.FALLBACK_WEIGHT, False))
        self.assertEqual(step.rule(HISTORY), (30, 90.0, True))
        flat = {**HISTORY, "horizons": {"5": {**HISTORY["horizons"]["5"], "weight_raw": {"strength": 5000.0, "no_information": True}}}}
        self.assertEqual(step.rule(flat), (30, step.NO_INFORMATION, True))


class Tabs(DataCase):
    def setUp(self):
        super().setUp()
        self.now = datetime(2026, 12, 23, 2, 30, tzinfo=UTC)
        self._patch = [mock.patch.object(step, "now", return_value=self.now), mock.patch.object(step, "history", return_value=HISTORY)]
        for p in self._patch:
            p.start()

    def tearDown(self):
        for p in self._patch:
            p.stop()
        super().tearDown()

    def inputs(self, items: list[dict]) -> None:
        write_json(config.INPUT / "forecasts.json", {"version": 3, "items": items})

    def get(self, asset: str, start: str) -> prices.Series:
        self.asked.append((asset, start))
        if asset == "BTC":
            return series("llama", "2026-12-10", [100, 101, 99, 104, 103, 104, 106, 108, 107, 109, 111, 110, 112])     # 10 ... 22 December
        if asset == "SPX":
            s = series("yahoo", "2026-12-07", [10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22], weekdays_only=True)   # ... to today
            s.stale, s.error = True, "HTTP 429 da query1.finance.yahoo.com"
            return s
        raise prices.PriceError(f"Yahoo non conosce {asset}")

    def run_step(self) -> None:
        self.asked = []
        with mock.patch.object(prices, "get", side_effect=self.get):
            step.main()

    def test_register_authors_and_rule(self):
        self.inputs([
            forecast("2026-12-11T15:00:00Z", id="f1", source="Guru", url="https://example.org/post/1", note="video del mattino"),
            forecast("2026-12-12T09:00:00Z", id="f2", author="Bob", source="Guru"),
            forecast("2026-12-14T09:00:00Z", "down", id="f3", author="Bob"),
            forecast("2026-12-20T09:00:00Z", id="f4", horizon=30),
            forecast("2026-12-11T10:00:00Z", id="f5", asset="SPX", horizon=3),
            forecast("2026-12-15T10:00:00Z", id="f6", asset="NOPE"),
            forecast("2026-12-10T09:00:00Z", id="f8", author="Late", created_at="2026-12-20T09:00:00Z"),      # registered ten days later
            forecast("2026-12-12T10:00:00Z", id="f9", author="Slow", horizon=6, created_at="2026-12-14T08:00:00Z"),   # two days later on six
            {**forecast("2026-12-15T10:00:00Z", id="f7"), "deleted_at": "2026-12-16T00:00:00Z"},
        ])
        self.run_step()
        self.assertEqual(self.asked, [("BTC", "2024-01-01"), ("NOPE", "2024-01-01"), ("SPX", "2024-01-01")])
        reg = self.tab("smwa1", "registro")
        self.assertEqual(reg["inputs_version"], {"forecasts": 3})
        self.assertEqual(reg["data_through"], "2026-12-22")                   # the session of today is left out
        self.assertEqual((self.kpi(reg, "Previsioni registrate"), self.kpi(reg, "Nel punteggio"), self.kpi(reg, "Giuste tra le chiuse")), (8, 6, "3 su 4"))
        self.assertIn("1 registrata tardi, 1 ripetuta", self.blocks(reg, "kpis")[0]["items"][0]["sub"])
        self.assertEqual(self.kpi(reg, "Prossima scadenza"), "19/01/2027")
        notices = [b["text"] for b in self.blocks(reg, "notice")]
        self.assertTrue(any(n.startswith("NOPE: Yahoo non conosce") for n in notices))
        self.assertTrue(any(n.startswith("SPX: prezzi fermi al 22 dicembre 2026") for n in notices))
        rows = {r["said"][:10] + r["asset"] + r["author"]: r for r in self.table(reg, "Registro")["rows"]}
        f1 = rows["2026-12-11BTCAnn"]
        self.assertEqual((f1["status"]["label"], f1["entry"], f1["last"], f1["deadline"]), ("giusta", "101,00", "104,00", "2026-12-13"))
        self.assertEqual(f1["count"]["label"], "conta per la fonte")
        late = rows["2026-12-10BTCLate"]
        self.assertEqual((late["count"]["label"], late["status"]["label"]), ("registrata tardi", "sbagliata"))
        self.assertTrue(all("_tone" not in r for r in rows.values()))        # the outcome is said by its badge: a wrong forecast is not an error of the page
        self.assertIn("registrata 10 giorni dopo essere stata detta, a più di metà", late["_detail"][0]["text"])
        slow = rows["2026-12-12BTCSlow"]                                      # in at the close of 14 December, 103, out on the 18th at 107
        self.assertEqual((slow["count"]["label"], slow["status"]["label"], slow["entry"], slow["last"]),
                         ("conta dalla registrazione", "giusta", "103,00", "107,00"))
        self.assertIn("registrata 2 giorni dopo essere stata detta: prezzi ed esito partono dalla registrazione. "
                      "Dal giorno in cui è stata detta: +8,1% (giusta)", slow["_detail"][0]["text"])
        self.assertAlmostEqual(f1["ret"], 100 * (104 / 101 - 1))
        self.assertEqual([d["label"] for d in f1["_detail"]], ["Fonte ripresa", "Conteggio", "Prezzi", "Scadenza", "Nota", "Dove"])
        self.assertEqual(f1["_detail"][3]["text"], "13/12/2026, a 2 giorni dalla previsione")
        self.assertEqual(rows["2026-12-20BTCAnn"]["_detail"][-1]["text"], "19/01/2027, a 30 giorni dalla previsione: mancano 27 giorni")
        self.assertEqual(rows["2026-12-12BTCBob"]["count"]["label"], "già contata")
        self.assertEqual(rows["2026-12-14BTCBob"]["status"]["label"], "sbagliata")              # said down at 103, two days later 106
        self.assertEqual(rows["2026-12-20BTCAnn"]["status"]["label"], "aperta")
        self.assertEqual(rows["2026-12-20BTCAnn"]["left"], 27)
        self.assertEqual(rows["2026-12-15NOPEAnn"]["status"]["label"], "senza prezzo")
        spx = rows["2026-12-11SPXAnn"]                                        # said on Friday: in on Monday 14, out on Tuesday 15
        self.assertEqual((spx["status"]["label"], spx["entry"], spx["last"]), ("giusta", "15,00", "16,00"))

        aut = self.tab("smwa1", "autori")
        self.assertEqual(self.kpi(aut, "Autori e fonti"), 4)
        self.assertEqual(self.kpi(aut, "Previsioni contate"), 6)              # Bob's repeat of Guru's call is not counted
        table = {r["who"]: r for r in self.table(aut, "Punteggio")["rows"]}
        self.assertEqual((table["Guru"]["n"], table["Guru"]["hits"], table["Guru"]["kind"]["label"]), (1, 1, "fonte ripresa"))
        self.assertEqual((table["Ann"]["n"], table["Ann"]["open"], table["Ann"]["verdict"]["label"]), (1, 1, "troppo poche: mancano 29"))
        self.assertAlmostEqual(table["Bob"]["ret"], -table["Bob"]["hold"])    # Bob said down and the asset rose
        self.assertNotIn("Late", table)                                       # registered too late: no score
        self.assertEqual((table["Slow"]["n"], table["Slow"]["hits"]), (1, 1))
        self.assertIn("pesa il 25%", self.blocks(aut, "notice")[0]["text"])    # 30 / (30 + 90)
        self.assertAlmostEqual(table["Guru"]["est"], 100 * 46 / 91, places=4)           # weight 90 from the study: (45 + 1) / (90 + 1)

        rule = self.tab("smwa1", "regola")
        self.assertEqual(self.blocks(rule, "notice")[0]["tone"], "info")       # the page draws a notice blue, amber or red
        self.assertEqual(self.blocks(rule, "kpis")[0]["items"][3]["tone"], "good")
        self.assertEqual(len(self.table(rule, "Lo storico di un autore")["rows"]), 2)           # the measures without numbers are left out
        moved = self.table(rule, "E se la storia")["rows"]
        self.assertEqual((moved[0]["obs"], moved[0]["mean"], moved[0]["p"]), ("0,200", "0,050", "0,010"))
        self.assertEqual((moved[1]["obs"], moved[2]["obs"], moved[2]["p"]), ("5,0", "10,0", None))
        curve = self.table(rule, "Quante previsioni servono")["rows"]
        self.assertEqual([c["verdict"]["label"] for c in curve], ["non distinguibile dal caso", "oltre la ripetizione"])
        self.assertIn("meno del 5,0% delle storie spostate", self.table(rule, "Quante previsioni servono")["note"])     # one row with a placebo
        weight = self.table(rule, "Quanto pesa uno storico")
        self.assertEqual((weight["rows"][0]["raw"], weight["rows"][1]["raw"], weight["rows"][1]["ref"]), ("90", "70 - 115", "100 - 150"))
        self.assertIn("21 divisioni a caso", weight["note"])
        traits = self.table(rule, "Quali tratti")["rows"]
        self.assertEqual([(t["what"][:22], t["verdict"]["label"]) for t in traits],
                         [("Quota di giuste (lo st", "più giuste dopo"), ("Quota di etichette ria", "solo per l'etichetta"), ("Previsioni al giorno", "non distingue")])
        result = self.result("smwa1_daily")
        self.assertEqual(result["message"], "8 previsioni registrate, 6 nel punteggio, 4 chiuse, 3 giuste")
        self.assertEqual(len(result["warnings"]), 2)

    def test_empty_register(self):
        self.run_step()
        reg = self.tab("smwa1", "registro")
        self.assertEqual(self.kpi(reg, "Previsioni registrate"), 0)
        self.assertEqual(self.blocks(reg, "notice")[0]["tone"], "info")
        self.assertEqual(self.result("smwa1_daily")["message"], "registro vuoto: nessuna previsione inserita")
        self.assertEqual(self.asked, [])

    def test_a_forecast_with_an_impossible_date_is_left_out_and_said(self):
        # the year 1 (a slip in the field of the date) made the step fail with an error nobody could read
        self.inputs([forecast("2026-12-11T15:00:00Z", id="f1"), forecast("0001-01-01T00:00:00Z", id="f2"), forecast("9999-12-31T23:59:59Z", id="f3"),
                     forecast("1969-12-31T23:59:59+14:00", id="f4")])
        self.run_step()
        r = self.result("smwa1_daily")
        self.assertIn("1 previsione registrata, 1 nel punteggio", r["message"])
        self.assertEqual(r["warnings"][0], "3 previsioni hanno una data impossibile (prima del 2000 o nel futuro): non sono contate; va corretta nel registro")
        self.assertEqual(self.kpi(self.tab("smwa1", "registro"), "Previsioni registrate"), 1)
        self.assertTrue(all(start >= "1999-12-01" for _, start in self.asked))
        self.inputs([forecast("0001-01-01T00:00:00Z", id="f2")])
        self.run_step()
        self.assertIn("1 previsione ha una data impossibile", self.result("smwa1_daily")["warnings"][0])
        self.assertIn("non è contata", self.result("smwa1_daily")["warnings"][0])

    def test_no_price_at_all_is_a_failure(self):
        self.inputs([forecast("2026-12-15T10:00:00Z", id="f6", asset="NOPE")])
        with self.assertRaisesRegex(step.StepError, "nessun prezzo disponibile"):
            self.run_step()
        self.assertEqual(self.table(self.tab("smwa1", "registro"), "Registro")["rows"][0]["status"]["label"], "senza prezzo")

    def test_without_the_study_the_weight_is_provisional(self):
        self._patch[1].stop()
        self._patch[1] = mock.patch.object(step, "history", return_value=None)
        self._patch[1].start()
        self.inputs([forecast("2026-12-11T15:00:00Z", id="f1")])
        self.run_step()
        self.assertEqual(self.blocks(self.tab("smwa1", "regola"), "notice")[0]["tone"], "warn")
        self.assertIn("provvisorio", self.blocks(self.tab("smwa1", "autori"), "kpis")[0]["items"][3]["sub"])
        self.assertEqual(self.blocks(self.tab("smwa1", "autori"), "notice")[0]["tone"], "warn")


if __name__ == "__main__":
    unittest.main()
