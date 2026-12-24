"""Price series: reading the two sources (answers built by hand, no network), the cache on disk,
what happens when a source does not answer."""
from datetime import datetime, timedelta, timezone
from unittest import mock

from tests.support import DataCase
from xn import config, prices
from xn.http import HttpError
from xn.util import now

UTC = timezone.utc


def ts(day: str, hour: int = 0, minute: int = 0) -> int:
    y, m, d = (int(x) for x in day.split("-"))
    return int(datetime(y, m, d, hour, minute, tzinfo=UTC).timestamp())


def chart(days: list[str], closes: list, adj: list | None = None, offset: int = -18000, open_hour: int = 14) -> dict:
    """Answer of the Yahoo chart API for sessions that open at 14:30 UTC (New York in winter)."""
    return {"chart": {"error": None, "result": [{
        "meta": {"currency": "USD", "longName": "Sample Corp", "gmtoffset": offset},
        "timestamp": [ts(d, open_hour, 30) for d in days],
        "indicators": {"quote": [{"close": closes}], "adjclose": [{"adjclose": adj or closes}]}}]}}


def coins(coin: str, points: list[tuple[int, float]]) -> dict:
    return {"coins": {coin: {"symbol": "SMP", "confidence": 0.99, "prices": [{"timestamp": t, "price": p} for t, p in points]}}}


class Yahoo(DataCase):
    def test_sessions_nulls_and_adjusted_closes(self):
        body = chart(["2026-12-14", "2026-12-15", "2026-12-16"], [100.0, None, 102.0], [99.0, None, 102.0])
        with mock.patch.object(prices, "fetch_json", return_value=body) as f:
            s = prices.yahoo("smp", start="2026-12-01")
        self.assertEqual(f.call_count, 1)
        self.assertEqual((s.name, s.dates, s.close, s.adj), ("SMP", ["2026-12-14", "2026-12-16"], [100.0, 102.0], [99.0, 102.0]))
        self.assertEqual((s.currency, s.label, s.since, s.stale), ("USD", "Sample Corp", "2026-12-01", False))
        self.assertAlmostEqual(s.change(0, 1), 102 / 99 - 1)

    def test_a_session_of_asia_keeps_its_local_day(self):
        # Tokyo opens at 00:00 UTC, nine hours ahead
        body = chart(["2026-12-15"], [500.0], offset=9 * 3600, open_hour=0)
        with mock.patch.object(prices, "fetch_json", return_value=body):
            self.assertEqual(prices.yahoo("7203.T", start="2026-12-01").dates, ["2026-12-15"])
        # a currency bar starts at 23:00 UTC of the evening before, with London one hour ahead of UTC only in summer
        body = chart(["2026-06-14"], [1.1], offset=3600, open_hour=23)
        with mock.patch.object(prices, "fetch_json", return_value=body):
            self.assertEqual(prices.yahoo("EURUSD=X", start="2026-06-01").dates, ["2026-06-15"])

    def test_cache_is_used_while_fresh_then_extended(self):
        with mock.patch.object(prices, "fetch_json", return_value=chart(["2026-12-14", "2026-12-15"], [10.0, 11.0])):
            prices.yahoo("SMP", start="2026-12-01")
        with mock.patch.object(prices, "fetch_json", side_effect=AssertionError("no request expected")):
            self.assertEqual(len(prices.yahoo("SMP", start="2026-12-01")), 2)
            self.assertEqual(len(prices.yahoo("SMP", start="2026-12-10")), 2)           # a later start is inside the cache
        # too old: only the last days are asked again, the revised last session replaces the old one
        with mock.patch.object(prices, "fetch_json", return_value=chart(["2026-12-15", "2026-12-16"], [11.5, 12.0])) as f:
            s = prices.yahoo("SMP", start="2026-12-01", max_age_hours=0)
        self.assertIn("period1=%d" % ts("2026-12-05"), f.call_args[0][0])
        self.assertEqual((s.dates, s.close), (["2026-12-14", "2026-12-15", "2026-12-16"], [10.0, 11.5, 12.0]))
        self.assertEqual(s.since, "2026-12-01")

    def test_an_earlier_start_reads_everything_again(self):
        with mock.patch.object(prices, "fetch_json", return_value=chart(["2026-12-14"], [10.0])):
            prices.yahoo("SMP", start="2026-12-01")
        with mock.patch.object(prices, "fetch_json", return_value=chart(["2026-11-02", "2026-12-14"], [8.0, 10.0])) as f:
            s = prices.yahoo("SMP", start="2026-11-01")
        self.assertIn("period1=%d" % ts("2026-11-01"), f.call_args[0][0])
        self.assertEqual((s.dates, s.since), (["2026-11-02", "2026-12-14"], "2026-11-01"))

    def test_a_dividend_that_moves_the_adjusted_history_reads_everything_again(self):
        with mock.patch.object(prices, "fetch_json", return_value=chart(["2026-12-10", "2026-12-11"], [100.0, 101.0])):
            prices.yahoo("SMP", start="2026-12-01")
        answers = [chart(["2026-12-10", "2026-12-11", "2026-12-14"], [100.0, 101.0, 99.0], [98.0, 99.0, 99.0]),      # the overlap moved
                   chart(["2026-12-10", "2026-12-11", "2026-12-14"], [100.0, 101.0, 99.0], [98.0, 99.0, 99.0])]
        with mock.patch.object(prices, "fetch_json", side_effect=answers) as f:
            s = prices.yahoo("SMP", start="2026-12-01", max_age_hours=0)
        self.assertEqual(f.call_count, 2)
        self.assertEqual(s.adj, [98.0, 99.0, 99.0])

    def test_no_answer_returns_the_old_series_marked_stale(self):
        with mock.patch.object(prices, "fetch_json", return_value=chart(["2026-12-14"], [10.0])):
            prices.yahoo("SMP", start="2026-12-01")
        with mock.patch.object(prices, "fetch_json", side_effect=HttpError(429, "https://query1.finance.yahoo.com/x", "Too Many Requests")):
            s = prices.yahoo("SMP", start="2026-12-01", max_age_hours=0)
            self.assertTrue(s.stale)
            self.assertIn("429", s.error)
            self.assertEqual(s.dates, ["2026-12-14"])
            with self.assertRaises(prices.PriceError):
                prices.yahoo("NEVERSEEN", start="2026-12-01")

    def test_after_a_refusal_the_next_symbols_are_asked_once(self):
        refusal = HttpError(429, "https://query1.finance.yahoo.com/x", "Too Many Requests")
        with mock.patch.object(prices, "fetch_json", side_effect=refusal) as f:
            for symbol in ("AAA", "BBB"):
                with self.assertRaises(prices.PriceError):
                    prices.yahoo(symbol, start="2026-12-01")
        self.assertEqual([c.kwargs["retries"] for c in f.call_args_list], [8, 0])
        # the refusal is remembered on disk (the next step is another process) and forgotten after ten minutes
        mark = prices._refusal_mark()
        self.assertTrue(mark.exists())
        import os
        old = mark.stat().st_mtime - prices.REFUSAL_MEMORY - 5
        os.utime(mark, (old, old))
        with mock.patch.object(prices, "fetch_json", side_effect=HttpError(500, "https://query1.finance.yahoo.com/x")) as f:
            with self.assertRaises(prices.PriceError):
                prices.yahoo("CCC", start="2026-12-01")
        self.assertEqual(f.call_args.kwargs["retries"], 8)

    def test_a_refusal_of_yahoo_does_not_stop_the_next_requests_in_the_client(self):
        """Through the real client: after a 429 that outlasted the tries, the second symbol reaches Yahoo once."""
        import io
        import json
        import urllib.error
        asked = []

        class Answer(io.BytesIO):
            headers = {}

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        def urlopen(req, timeout=None):
            asked.append(req.full_url)
            if "/AAA?" in req.full_url:
                raise urllib.error.HTTPError(req.full_url, 429, "Too Many Requests", {}, io.BytesIO(b""))
            return Answer(json.dumps(chart(["2026-12-14"], [10.0])).encode())

        with mock.patch("urllib.request.urlopen", urlopen), mock.patch("time.sleep", lambda s: None):
            with self.assertRaises(prices.PriceError):
                prices.yahoo("AAA", start="2026-12-01")
            self.assertEqual(len(asked), 9)                       # the first try and eight more
            self.assertEqual(prices.yahoo("BBB", start="2026-12-01").dates, ["2026-12-14"])
        self.assertEqual(len(asked), 10)

    def test_an_answer_in_another_shape_is_not_a_reading(self):
        with mock.patch.object(prices, "fetch_json", return_value=chart(["2026-12-14", "2026-12-15"], [10.0, 11.0])):
            prices.yahoo("SMP", start="2026-12-01")
        odd = ({}, [], None, {"chart": "x"}, {"chart": {"result": "x", "error": None}}, {"chart": {"result": [5], "error": None}},
               {"chart": {"error": None, "result": [{"meta": "x", "timestamp": "soon", "indicators": 3}]}},
               # in the right shape, but without the sessions already on disk: what a source in trouble sends
               chart([], []), chart(["2026-12-20"], [12.0]))
        for body in odd:
            with mock.patch.object(prices, "fetch_json", return_value=body):
                s = prices.yahoo("SMP", start="2026-12-01", max_age_hours=0)
            self.assertTrue(s.stale, body)
            self.assertTrue(s.error, body)
            self.assertEqual(s.dates, ["2026-12-14", "2026-12-15"], body)
        self.assertIn("senza le sedute già note", s.error)
        # nothing of this was written: the series on disk is the one read before, and it is not fresh
        with mock.patch.object(prices, "fetch_json", return_value=chart(["2026-12-15", "2026-12-16"], [11.0, 12.0])) as f:
            s = prices.yahoo("SMP", start="2026-12-01", max_age_hours=0)
        self.assertEqual((f.call_count, s.dates, s.stale), (1, ["2026-12-14", "2026-12-15", "2026-12-16"], False))

    def test_values_that_are_not_prices_are_skipped(self):
        body = chart(["2026-12-14", "2026-12-15", "2026-12-16", "2026-12-17"], [10.0, "11", True, float("nan")])
        body["chart"]["result"][0]["timestamp"][0:0] = ["yesterday", 10 ** 30]
        body["chart"]["result"][0]["indicators"]["quote"][0]["close"][0:0] = [9.0, 9.5]         # the adjusted closes are the same list
        with mock.patch.object(prices, "fetch_json", return_value=body):
            s = prices.yahoo("SMP", start="2026-12-01")
        self.assertEqual((s.dates, s.close), (["2026-12-14"], [10.0]))

    def test_a_kept_file_that_cannot_be_read_counts_as_absent(self):
        with mock.patch.object(prices, "fetch_json", return_value=chart(["2026-12-14"], [10.0])):
            prices.yahoo("SMP", start="2026-12-01")
        prices._path("yahoo", "SMP").with_suffix(".json").write_text("{half", encoding="utf-8")
        with mock.patch.object(prices, "fetch_json", return_value=chart(["2026-12-14", "2026-12-15"], [10.0, 11.0])) as f:
            s = prices.yahoo("SMP", start="2026-12-01")                    # not fresh any more: asked again, and written again
        self.assertEqual((f.call_count, s.dates), (1, ["2026-12-14", "2026-12-15"]))
        with mock.patch.object(prices, "fetch_json", side_effect=AssertionError("fresh: not asked")):
            self.assertEqual(prices.yahoo("SMP", start="2026-12-01").currency, "USD")

    def test_unknown_symbol(self):
        with mock.patch.object(prices, "fetch_json", return_value={"chart": {"error": {"code": "Not Found"}, "result": None}}):
            with self.assertRaisesRegex(prices.PriceError, "non conosce"):
                prices.yahoo("NOPE", start="2026-12-01")


def spark_body(symbols: dict[str, tuple[list[str], list]], currency: str = "USD") -> dict:
    """Answer of the batch endpoint, in the shape of a real one (spark.result[].response[0])."""
    return {"spark": {"error": None, "result": [
        {"symbol": sym, "response": [{"meta": {"currency": currency, "symbol": sym, "gmtoffset": -18000, "dataGranularity": "1d", "range": "6mo"},
                                      "timestamp": [ts(d, 14, 30) for d in days], "indicators": {"quote": [{"close": closes}]}}]}
        for sym, (days, closes) in symbols.items()]}}


class Spark(DataCase):
    def test_batches_cache_and_missing_symbols(self):
        symbols = [f"S{i:02d}" for i in range(45)]
        calls = []

        def answer(url, **kw):
            asked = url.split("symbols=")[1].split("&")[0].split(",")
            calls.append(asked)
            return spark_body({x: (["2026-12-14", "2026-12-15", "2026-12-16"], [10.0, None, 11.0]) for x in asked if x != "S07"})
        with mock.patch.object(prices, "fetch_json", side_effect=answer):
            got, note = prices.spark(symbols)
            self.assertEqual([len(c) for c in calls], [20, 20, 5])
            self.assertEqual((note["asked"], note["found"], note["error"]), (45, 44, None))
            self.assertNotIn("S07", got)                                  # Yahoo did not answer for it: missing, not invented
            s = got["S00"]
            self.assertEqual((s.dates, s.close, s.currency), (["2026-12-14", "2026-12-16"], [10.0, 11.0], "USD"))
            self.assertEqual(s.value("2026-12-15", adjusted=False), 10.0)
            prices.spark(symbols + ["S07"])
            self.assertEqual(len(calls), 3)                               # nothing asked again in the same night
            prices.spark(["NEW1"])
            self.assertEqual(calls[-1], ["NEW1"])

    def test_a_refusal_keeps_the_closes_on_disk(self):
        with mock.patch.object(prices, "fetch_json", return_value=spark_body({"AAA": (["2026-12-14"], [5.0])})):
            prices.spark(["AAA"])
        with mock.patch.object(prices, "fetch_json", side_effect=HttpError(429, "https://query1.finance.yahoo.com/x")):
            got, note = prices.spark(["AAA", "BBB"], max_age_hours=0)
        self.assertEqual((list(got), got["AAA"].stale, got["AAA"].close), (["AAA"], True, [5.0]))
        self.assertIn("429", note["error"])


    def test_an_answer_in_another_shape_is_said_and_the_symbols_are_asked_again(self):
        with mock.patch.object(prices, "fetch_json", return_value={"spark": {"result": [
                {"symbol": "AAA", "response": [{"meta": {"currency": "USD", "gmtoffset": 0}, "timestamp": [ts("2026-12-14", 14)],
                                                "indicators": {"quote": [{"close": [5.0]}]}}]}]}}):
            prices.spark(["AAA"], max_age_hours=0)
        for body in ({}, [], None, {"spark": None}, {"spark": {"result": None}}, {"finance": {"error": "moved"}}):
            with mock.patch.object(prices, "fetch_json", return_value=body):
                got, note = prices.spark(["AAA", "BBB"], max_age_hours=0)
            self.assertEqual((list(got), got["AAA"].stale, note["error"]), (["AAA"], True, "risposta inattesa da Yahoo"), body)
        # rows in an odd shape inside a right answer are skipped one by one
        body = {"spark": {"result": ["x", {"symbol": "BBB", "response": "none"}, {"symbol": "CCC", "response": [{"timestamp": [ts("2026-12-15", 14), "x"],
                                                                                                                  "indicators": {"quote": [{"close": [7.0, 8.0]}]}}]}]}}
        with mock.patch.object(prices, "fetch_json", return_value=body):
            got, note = prices.spark(["BBB", "CCC"], max_age_hours=0)
        self.assertEqual((list(got), got["CCC"].close, note["error"]), (["CCC"], [7.0], None))
        (config.cache("prices") / "spark-6mo.json").write_text("not json", encoding="utf-8")
        with mock.patch.object(prices, "fetch_json", return_value=body):
            got, note = prices.spark(["CCC"])                                # the store is unreadable: asked again
        self.assertEqual((list(got), note["error"]), (["CCC"], None))


class Currencies(DataCase):
    def test_to_eur(self):
        self.assertEqual(prices.to_eur("EUR"), (1.0, None))
        fx = chart(["2026-12-15", "2026-12-16"], [1.25, 1.20], offset=0, open_hour=0)
        with mock.patch.object(prices, "fetch_json", return_value=fx) as f:
            factor, day = prices.to_eur("USD")
            self.assertIn("EURUSD%3DX", f.call_args[0][0])
        self.assertAlmostEqual(factor, 1 / 1.20)
        self.assertEqual(day, "2026-12-16")
        with mock.patch.object(prices, "fetch_json", return_value=chart(["2026-12-16"], [0.80], offset=0, open_hour=0)):
            pounds, _ = prices.to_eur("GBP")
            pence, _ = prices.to_eur("GBp")                                # London quotes many funds in pence
        self.assertAlmostEqual(pounds, 1.25)
        self.assertAlmostEqual(pence, 0.0125)
        with self.assertRaises(prices.PriceError):
            prices.to_eur(None)

    def test_rate_of_a_past_day(self):
        with mock.patch.object(prices, "fetch_json", return_value=chart(["2026-12-15", "2026-12-16"], [1.25, 1.20], offset=0, open_hour=0)):
            factor, day = prices.to_eur("USD", "2026-12-15")
        self.assertEqual((round(factor, 6), day), (0.8, "2026-12-15"))


class Llama(DataCase):
    def test_the_close_of_a_day_is_the_price_at_the_next_midnight(self):
        last = now().date() - timedelta(days=1)
        d1, d2 = (last - timedelta(days=1)).isoformat(), last.isoformat()
        # the points come a few minutes around midnight
        body = coins("coingecko:sample", [(ts(d2) + 40, 10.0), (ts(d2) + 86400 - 120, 11.0)])
        with mock.patch.object(prices, "fetch_json", return_value=body) as f:
            s = prices.llama("coingecko:sample", start=d1)
        self.assertEqual((s.dates, s.close, s.label, s.currency), ([d1, d2], [10.0, 11.0], "SMP", "USD"))
        self.assertIn(f"start={ts(d1) + 86400}&span=2&period=1d", f.call_args[0][0])

    def test_long_histories_are_asked_in_pieces(self):
        start = (now().date() - timedelta(days=1000)).isoformat()
        with mock.patch.object(prices, "fetch_json", return_value=coins("coingecko:sample", [])) as f:
            with self.assertRaises(prices.PriceError):
                prices.llama("coingecko:sample", start=start)
        self.assertEqual(f.call_count, 3)                                               # 450 + 450 + 100 days
        self.assertTrue(all("span=450" in c[0][0] for c in f.call_args_list[:2]))

    def test_no_answer_returns_the_old_series_marked_stale(self):
        last = now().date() - timedelta(days=1)
        with mock.patch.object(prices, "fetch_json", return_value=coins("coingecko:sample", [(ts(last.isoformat()) + 86400, 5.0)])):
            prices.llama("coingecko:sample", start=last.isoformat())
        with mock.patch.object(prices, "fetch_json", side_effect=HttpError(502, "https://coins.llama.fi/x")):
            s = prices.llama("coingecko:sample", start=last.isoformat(), max_age_hours=0)
        self.assertTrue(s.stale)
        self.assertEqual(s.close, [5.0])


    def test_an_answer_in_another_shape_is_not_a_reading(self):
        last = now().date() - timedelta(days=1)
        d0, d1 = (last - timedelta(days=1)).isoformat(), last.isoformat()
        with mock.patch.object(prices, "fetch_json", return_value=coins("coingecko:sample", [(ts(d0) + 86400, 4.0)])):
            with mock.patch.object(prices, "now", lambda: now() - timedelta(days=1)):
                prices.llama("coingecko:sample", start=d0)
        odd = ({}, [], None, {"coins": 5}, {"coins": []}, {"coins": {"coingecko:sample": 7}},
               # the right shape without the days on disk: an empty list of coins, a coin without prices, a price of another day only
               {"coins": {}}, coins("coingecko:sample", []), coins("coingecko:sample", [(ts(d1) + 86400, 5.0)]))
        for body in odd:
            with mock.patch.object(prices, "fetch_json", return_value=body):
                s = prices.llama("coingecko:sample", start=d0, max_age_hours=0)
            self.assertTrue(s.stale, body)
            self.assertEqual((s.dates, s.close), ([d0], [4.0]), body)
        self.assertIn("senza i giorni già noti", s.error)
        with mock.patch.object(prices, "fetch_json", return_value=coins("coingecko:sample", [(ts(d0) + 86400, 4.0), (ts(d1) + 86400, 5.0), ("x", 9.0),
                                                                                                (ts(d1) + 86500, "9"), (ts(d1) + 86600, None)])):
            s = prices.llama("coingecko:sample", start=d0, max_age_hours=0)
        self.assertEqual((s.dates, s.close, s.stale), ([d0, d1], [4.0, 5.0], False))


class Routing(DataCase):
    def test_names_of_ugt_tokens_and_symbols(self):
        seen = []
        with mock.patch.object(prices, "llama", side_effect=lambda coin, start: seen.append(("llama", coin)) or prices.Series(coin, "llama")), \
                mock.patch.object(prices, "yahoo", side_effect=lambda symbol, start: seen.append(("yahoo", symbol)) or prices.Series(symbol, "yahoo")):
            for asset in ("btc", "SPX", "GOLD", "XRP", "aapl", "VWCE.DE", "coingecko:Sample-Coin", "ethereum:0xAbC"):
                prices.get(asset)
        self.assertEqual(seen, [("llama", "coingecko:bitcoin"), ("yahoo", "^GSPC"), ("yahoo", "GC=F"), ("llama", "coingecko:ripple"),
                                ("yahoo", "AAPL"), ("yahoo", "VWCE.DE"), ("llama", "coingecko:sample-coin"), ("llama", "ethereum:0xAbC")])

    def test_series_lookups(self):
        s = prices.Series("X", "yahoo", ["2026-12-11", "2026-12-14", "2026-12-15"], [1.0, 2.0, 4.0], [1.0, 2.0, 4.0])
        self.assertEqual((s.index_at_or_before("2026-12-13"), s.index_at_or_after("2026-12-12"), s.index_at_or_after("2026-12-16")), (0, 1, None))
        self.assertEqual((s.value("2026-12-13"), s.value("2026-12-10"), s.last_day), (1.0, None, "2026-12-15"))
        self.assertEqual((s.change(0, 2), s.change(0, 5)), (3.0, None))
