"""The reader of the Binance archive, on files built here: nothing is asked to the exchange."""
import io
import zipfile
from datetime import datetime, timezone
from unittest import mock
from urllib.parse import parse_qs, urlsplit

from xn import binance, config
from xn.http import HttpError
from xn.util import StepError

from .support import DataCase

OLD = "1609459200000,0.5,0.6,0.4,0.55,100.0,1609459259999,52.5,7,60.0,31.0,0\n"                # 2021-01-01, milliseconds
NEW = "1735689660000000,2.0,2.5,1.5,2.2,10.0,1735689719999999,21.0,3,5.0,10.5,0\n"            # 2025-01-01 00:01, microseconds


def zipped(name: str, text: str) -> bytes:
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(name, text)
    return data.getvalue()


class Archive(DataCase):
    def test_split(self):
        self.assertEqual(binance.split("BNTBTC"), ("BNT", "BTC"))
        self.assertEqual(binance.split("BTCUSDT"), ("BTC", "USDT"))
        self.assertEqual(binance.split("BTCFDUSD"), ("BTC", "FDUSD"))
        with self.assertRaises(ValueError):
            binance.split("USDT")
        with self.assertRaises(ValueError):
            binance.split("ABCXYZ")

    def test_parse_both_time_units_and_a_header(self):
        rows = binance.parse(("open_time,open,high,low,close,volume,close_time,quote_volume,count\n" + NEW + OLD + "broken,row\n").encode())
        self.assertEqual(rows, [(1609459200, 0.5, 0.6, 0.4, 0.55, 100.0, 52.5, 7), (1735689660, 2.0, 2.5, 1.5, 2.2, 10.0, 21.0, 3)])

    def test_a_day_is_downloaded_once(self):
        asked = []

        def fetch(url, **kw):
            asked.append(url)
            return zipped("AAABTC-1m-2021-01-01.csv", OLD)

        with mock.patch.object(binance, "fetch", fetch):
            first = binance.minutes("AAABTC", "2021-01-01")
            again = binance.minutes("AAABTC", "2021-01-01")
        self.assertEqual(first, [(1609459200, 0.5, 0.6, 0.4, 0.55, 100.0, 52.5, 7)])
        self.assertEqual(again, first)
        self.assertEqual(asked, [binance.ARCHIVE + "/data/spot/daily/klines/AAABTC/1m/AAABTC-1m-2021-01-01.zip"])
        self.assertTrue((config.cache("binance") / "AAABTC" / "1m" / "AAABTC-1m-2021-01-01.zip").exists())

    def test_a_missing_day_is_remembered_only_when_it_is_old(self):
        asked = []

        def fetch(url, **kw):
            asked.append(url)
            raise HttpError(404, url)

        fixed = datetime(2026, 12, 24, 3, 0, tzinfo=timezone.utc)
        with mock.patch.object(binance, "fetch", fetch), mock.patch.object(binance, "now", lambda: fixed):
            self.assertIsNone(binance.minutes("AAABTC", "2021-01-01"))
            self.assertIsNone(binance.minutes("AAABTC", "2021-01-01"))          # not asked again: that day is settled
            self.assertIsNone(binance.minutes("AAABTC", "2026-12-23"))
            self.assertIsNone(binance.minutes("AAABTC", "2026-12-23"))          # asked again: it may still be published
            self.assertIsNone(binance.daily("AAABTC", "2026-11"))
            self.assertIsNone(binance.daily("AAABTC", "2026-11"))               # a month is settled later than a day
            self.assertIsNone(binance.daily("AAABTC", "2026-09"))
            self.assertIsNone(binance.daily("AAABTC", "2026-09"))
        self.assertEqual([u.rsplit("/", 1)[1] for u in asked], [
            "AAABTC-1m-2021-01-01.zip", "AAABTC-1m-2026-12-23.zip", "AAABTC-1m-2026-12-23.zip",
            "AAABTC-1d-2026-11.zip", "AAABTC-1d-2026-11.zip", "AAABTC-1d-2026-09.zip"])

    def test_other_failures_are_not_a_missing_day(self):
        def fetch(url, **kw):
            raise HttpError(503, url)

        with mock.patch.object(binance, "fetch", fetch), self.assertRaises(HttpError):
            binance.minutes("AAABTC", "2021-01-01")
        self.assertFalse((config.cache("binance") / "AAABTC").exists())

    def test_a_broken_file_is_refused_and_not_kept(self):
        with mock.patch.object(binance, "fetch", lambda url, **kw: b"not a zip"), self.assertRaises(StepError):
            binance.minutes("AAABTC", "2021-01-01")
        two = io.BytesIO()
        with zipfile.ZipFile(two, "w") as z:
            z.writestr("a.csv", OLD)
            z.writestr("b.csv", OLD)
        with mock.patch.object(binance, "fetch", lambda url, **kw: two.getvalue()), self.assertRaises(StepError):
            binance.minutes("AAABTC", "2021-01-01")
        self.assertFalse((config.cache("binance") / "AAABTC" / "1m" / "AAABTC-1m-2021-01-01.zip").exists())

    def test_pair_names_are_checked(self):
        for bad in ("../x", "aaabtc", "AB", "AAA BTC", ""):
            with self.assertRaises(ValueError):
                binance.minutes(bad, "2021-01-01")
            with self.assertRaises(ValueError):
                binance.live(bad, 0)

    def test_window(self):
        days = {"2021-01-01": OLD, "2021-01-02": "1609545600000,1,1,1,1,1,1609545659999,1,1,0,0,0\n"}

        def fetch(url, **kw):
            day = url.rsplit("-1m-", 1)[1][:10]
            if day not in days:
                raise HttpError(404, url)
            return zipped("x.csv", days[day])

        with mock.patch.object(binance, "fetch", fetch):
            w = binance.window("AAABTC", 1609459200, 1609545600 + 60)
            self.assertEqual(sorted(w), [1609459200, 1609545600])
            self.assertEqual(sorted(binance.window("AAABTC", 1609459200 + 60, 1609545600)), [])

    def test_listing_follows_the_pages(self):
        pages = [
            "<ListBucketResult><IsTruncated>true</IsTruncated><NextMarker>p/B/</NextMarker>"
            "<CommonPrefixes><Prefix>p/A/</Prefix></CommonPrefixes><CommonPrefixes><Prefix>p/B/</Prefix></CommonPrefixes></ListBucketResult>",
            "<ListBucketResult><IsTruncated>false</IsTruncated><Contents><Key>p/file.zip</Key></Contents>"
            "<CommonPrefixes><Prefix>p/C/</Prefix></CommonPrefixes></ListBucketResult>"]
        asked = []

        def fetch(url, **kw):
            asked.append(url)
            return pages[len(asked) - 1].encode()

        with mock.patch.object(binance, "fetch", fetch):
            self.assertEqual(binance.listing("p/"), (["A", "B", "C"], ["file.zip"]))
        self.assertIn("marker=p%2FB%2F", asked[1])

    def test_months(self):
        body = ("<ListBucketResult><IsTruncated>false</IsTruncated>"
                "<Contents><Key>data/spot/monthly/klines/AAABTC/1d/AAABTC-1d-2019-03.zip</Key></Contents>"
                "<Contents><Key>data/spot/monthly/klines/AAABTC/1d/AAABTC-1d-2019-03.zip.CHECKSUM</Key></Contents>"
                "<Contents><Key>data/spot/monthly/klines/AAABTC/1d/AAABTC-1d-2019-02.zip</Key></Contents></ListBucketResult>")
        with mock.patch.object(binance, "fetch", lambda url, **kw: body.encode()):
            self.assertEqual(binance.months("AAABTC"), ["2019-02", "2019-03"])


class Live(DataCase):
    NOW = datetime(2026, 12, 24, 2, 30, 20, tzinfo=timezone.utc)

    def kline(self, t: int) -> list:
        return [t * 1000, "1.0", "1.2", "0.9", "1.1", "50", t * 1000 + 59999, "55.5", 4, "0", "0", "0"]

    def test_pages_until_now_and_leaves_the_minute_in_course(self):
        now = int(self.NOW.timestamp()) // 60 * 60
        start = now - 1500 * 60
        asked = []

        def fetch_json(url, **kw):
            params = {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}
            asked.append(params)
            self.assertEqual((params["interval"], params["limit"]), ("1m", "1000"))
            first = int(params["startTime"]) // 1000
            stop = int(params["endTime"]) // 1000
            return [self.kline(t) for t in range(first, min(stop + 1, first + 1000 * 60), 60)]

        with mock.patch.object(binance, "fetch_json", fetch_json), mock.patch.object(binance, "now", lambda: self.NOW), \
                mock.patch.object(binance, "API", "https://api.invalid"):
            rows = binance.live("AAAUSDT", start)
        self.assertEqual(len(rows), 1500)
        self.assertEqual((rows[0][0], rows[-1][0]), (start, now - 60))            # the minute in course is not there
        self.assertEqual(rows[0][1:], (1.0, 1.2, 0.9, 1.1, 50.0, 55.5, 4))
        self.assertEqual(len(asked), 2)
        self.assertEqual({a["symbol"] for a in asked}, {"AAAUSDT"})
        self.assertEqual([r[0] for r in rows], sorted({r[0] for r in rows}))

    def test_switched_off(self):
        with mock.patch.object(binance, "API", "off"), self.assertRaises(StepError) as e:
            binance.live("AAAUSDT", 0)
        self.assertIn("XN_BINANCE_API", str(e.exception))

    def test_an_unexpected_answer_is_refused(self):
        with mock.patch.object(binance, "fetch_json", lambda url, **kw: {"code": -1121}), \
                mock.patch.object(binance, "now", lambda: self.NOW), mock.patch.object(binance, "API", "https://api.invalid"), \
                self.assertRaises(StepError):
            binance.live("AAAUSDT", int(self.NOW.timestamp()) - 3600)

    def test_nothing_to_read(self):
        with mock.patch.object(binance, "fetch_json", lambda *a, **k: self.fail("asked")), \
                mock.patch.object(binance, "now", lambda: self.NOW), mock.patch.object(binance, "API", "https://api.invalid"):
            self.assertEqual(binance.live("AAAUSDT", int(self.NOW.timestamp()) + 600), [])
