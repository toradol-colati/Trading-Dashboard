"""Price series: reading the two sources (answers built by hand, no network), the cache on disk,
what happens when a source does not answer."""
from datetime import datetime, timedelta, timezone
from unittest import mock

from tests.support import DataCase
from xn import prices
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
        prices._refused_at = None
        refusal = HttpError(429, "https://query1.finance.yahoo.com/x", "Too Many Requests")
        try:
            with mock.patch.object(prices, "fetch_json", side_effect=refusal) as f:
                for symbol in ("AAA", "BBB"):
                    with self.assertRaises(prices.PriceError):
                        prices.yahoo(symbol, start="2026-12-01")
            self.assertEqual([c.kwargs["retries"] for c in f.call_args_list], [8, 0])
        finally:
            prices._refused_at = None

    def test_unknown_symbol(self):
        with mock.patch.object(prices, "fetch_json", return_value={"chart": {"error": {"code": "Not Found"}, "result": None}}):
            with self.assertRaisesRegex(prices.PriceError, "non conosce"):
                prices.yahoo("NOPE", start="2026-12-01")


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
