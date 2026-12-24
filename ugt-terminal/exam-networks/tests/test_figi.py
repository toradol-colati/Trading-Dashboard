"""OpenFIGI client: batches, cache, unknown codes, failures."""
from unittest import mock

from tests.support import DataCase
from xn import figi, http


class Figi(DataCase):
    def test_batches_cache_and_unknown(self):
        calls = []

        def post(url, payload, **kw):
            calls.append(payload)
            out = []
            for job in payload:
                self.assertEqual((job["idType"], job["exchCode"]), ("ID_CUSIP", "US"))
                if job["idValue"] == "037833100":
                    out.append({"data": [{"ticker": "AAPL", "exchCode": "US", "securityType": "Common Stock", "marketSector": "Equity"}]})
                elif job["idValue"] == "084670702":
                    out.append({"data": [{"ticker": "BRK/B", "exchCode": "US", "securityType": "Common Stock"}]})
                else:
                    out.append({"warning": "No identifier found."})
            return out
        codes = ["037833100", "084670702"] + [f"{i:09d}" for i in range(1, 12)] + ["000000000", "N/A", "037833100"]
        with mock.patch.object(figi, "post_json", post):
            got = figi.tickers(codes)
            self.assertEqual((got["037833100"], got["084670702"], got["000000001"]), ("AAPL", "BRK/B", ""))
            self.assertEqual([len(c) for c in calls], [10, 3])            # 13 valid codes, ten a request
            self.assertNotIn("N/A", got)
            figi.tickers(codes)
            self.assertEqual(len(calls), 2)                               # nothing asked twice
        self.assertEqual(figi.yahoo_symbol("BRK/B"), "BRK-B")

    def test_a_failure_keeps_what_is_known(self):
        def post(url, payload, **kw):
            raise http.HttpError(429, url)
        with mock.patch.object(figi, "post_json", post):
            self.assertEqual(figi.tickers(["037833100"]), {})

    def test_budget(self):
        def post(url, payload, **kw):
            return [{"data": [{"ticker": "T" + j["idValue"][-3:], "exchCode": "US", "marketSector": "Equity"}]} for j in payload]
        codes = [f"{i:09d}" for i in range(1, 36)]
        with mock.patch.object(figi, "post_json", post):
            self.assertEqual(len(figi.tickers(codes, max_requests=2)), 20)
            self.assertEqual(len(figi.tickers(codes, max_requests=2)), 35)
