"""Reports N-PORT: reading one, the lists of the SEC, the check that rebuilds the return of the fund."""
import json
import os
import time
import unittest
from unittest import mock
from xml.sax.saxutils import escape

from tests.support import DataCase
from xn import config, http, sec
from xn.util import StepError, Waiting, write_json


def nport(as_of: str, lines: list[dict], returns=("1.00", "2.00", "-0.50"), net: float = 1e9, series: str = "S000004310",
          flows=((2.0, 0.0, 1.0), (30e6, 1e6, 11e6), (5e6, 0.0, 45e6)), name: str = "iShares Core S&P 500 ETF") -> bytes:
    """A report written as the SEC publishes it (form N-PORT, primary_doc.xml)."""
    out = []
    for ln in lines:
        ids = "".join(f'<{k} value="{v}"/>' for k, v in ln.get("ids", {}).items())
        asset = '<assetConditional desc="unit" assetCat="OTHER"/>' if ln.get("asset") == "OTHER" else f"<assetCat>{ln.get('asset', 'EC')}</assetCat>"
        out.append(f"""<invstOrSec><name>{escape(ln['name'])}</name><lei>{ln.get('lei', 'N/A')}</lei><title>{escape(ln.get('title', ln['name']))}</title>
            <cusip>{ln.get('cusip', '000000000')}</cusip><identifiers>{ids}</identifiers>
            <balance>{ln['balance']}</balance><units>NS</units><curCd>USD</curCd><valUSD>{ln['value']}</valUSD><pctVal>{ln['pct']}</pctVal>
            <payoffProfile>{ln.get('payoff', 'Long')}</payoffProfile>{asset}<issuerCat>{ln.get('issuer', 'CORP')}</issuerCat>
            <invCountry>{ln.get('country', 'US')}</invCountry><isRestrictedSec>N</isRestrictedSec><fairValLevel>1</fairValLevel>
            <securityLending><isCashCollateral>N</isCashCollateral><isNonCashCollateral>N</isNonCashCollateral><isLoanByFund>N</isLoanByFund></securityLending>
            </invstOrSec>""")
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<edgarSubmission xmlns="http://www.sec.gov/edgar/nport" xmlns:com="http://www.sec.gov/edgar/common" xmlns:ncom="http://www.sec.gov/edgar/nport/common">
  <headerData><submissionType>NPORT-P</submissionType><filerInfo><seriesClassInfo><seriesId>{series}</seriesId></seriesClassInfo></filerInfo></headerData>
  <formData>
    <genInfo><regName>iShares Trust</regName><regCik>0001100663</regCik><seriesName>{escape(name)}</seriesName>
      <seriesId>{series}</seriesId><repPdEnd>2027-03-31</repPdEnd><repPdDate>{as_of}</repPdDate><isFinalFiling>N</isFinalFiling></genInfo>
    <fundInfo><totAssets>{net * 1.01}</totAssets><totLiabs>{net * 0.01}</totLiabs><netAssets>{net}</netAssets>
      <returnInfo><monthlyTotReturns><monthlyTotReturn classId="C000012040" rtn1="{returns[0]}" rtn2="{returns[1]}" rtn3="{returns[2]}"/></monthlyTotReturns>
        <othMon1><netRealizedGain>1.0</netRealizedGain></othMon1></returnInfo>
      {''.join(f'<mon{k + 1}Flow redemption="{f[2]}" reinvestment="{f[1]}" sales="{f[0]}"/>' for k, f in enumerate(flows))}</fundInfo>
    <invstOrSecs>{''.join(out)}</invstOrSecs>
  </formData>
</edgarSubmission>""".encode("utf-8")


LINES = [
    {"name": "APPLE INC", "lei": "HWUPKR0MPOU8FGXBT394", "cusip": "037833100", "ids": {"isin": "US0378331005"}, "balance": 1000, "value": 200000, "pct": 40.0},
    {"name": "NVIDIA CORP", "cusip": "67066G104", "ids": {"isin": "US67066G1040", "ticker": "NVDA"}, "balance": 2000, "value": 250000, "pct": 50.0},
    {"name": "Alphabet Inc", "title": "Alphabet Inc Class C", "cusip": "02079K107", "balance": 100, "value": 44500, "pct": 8.9},
    {"name": "BlackRock Cash Funds: Treasury", "cusip": "066922477", "balance": 5000, "value": 5000, "pct": 1.0, "asset": "STIV", "issuer": "RF"},
    {"name": "S&P500 EMINI FUT", "balance": 1, "value": 10, "pct": 0.002, "asset": "DE"},
    {"name": "Some Unit", "balance": 5, "value": 500, "pct": 0.098, "asset": "OTHER"},
    {"name": "Vanguard Sector ETF", "cusip": "92204A702", "balance": 5, "value": 100, "pct": 0.02, "issuer": "RF"},
]


class Parse(unittest.TestCase):
    def test_report(self):
        r = sec.parse_nport(nport("2026-09-30", LINES))
        self.assertEqual((r.registrant, r.series_name, r.series, r.as_of, r.fiscal_year_end),
                         ("iShares Trust", "iShares Core S&P 500 ETF", "S000004310", "2026-09-30", "2027-03-31"))
        self.assertEqual((r.net_assets, len(r.lines)), (1e9, 7))
        a, n = r.lines[0], r.lines[1]
        self.assertEqual((a.name, a.lei, a.cusip, a.isin, a.balance, a.value, a.pct, a.country), ("APPLE INC", "HWUPKR0MPOU8FGXBT394",
                                                                                                    "037833100", "US0378331005", 1000.0, 200000.0, 40.0, "US"))
        self.assertEqual(n.ticker, "NVDA")
        self.assertEqual([ln.equity for ln in r.lines], [True, True, True, False, False, False, False])
        self.assertEqual(r.lines[5].asset, "OTHER")
        self.assertAlmostEqual(sec.quarter_return(r), 1.01 * 1.02 * 0.995 - 1)
        # money in less money out over the three months: 1 + 20 million - 40 million, on a billion
        self.assertEqual(r.flows[1], [30e6, 1e6, 11e6])
        self.assertAlmostEqual(sec.quarter_flow(r), (1.0 + 20e6 - 40e6) / 1e9)
        self.assertIsNone(sec.quarter_flow(sec.parse_nport(nport("2026-09-30", LINES, flows=((1.0, 0.0, 1.0),)))))      # a month is missing

    def test_composition(self):
        r = sec.parse_nport(nport("2026-09-30", LINES))
        r.filed = "2026-11-25"
        c = sec.composition(r, "IVV")
        self.assertEqual((c.fund, c.source, c.as_of, c.filed, c.name), ("IVV", "sec", "2026-09-30", "2026-11-25", "iShares Core S&P 500 ETF"))
        self.assertAlmostEqual(c.opened, 0.989)                   # the three companies; cash, future, unit and the other fund stay closed
        self.assertAlmostEqual(c.holdings[0].weight, 0.40)
        self.assertEqual(c.holdings[2].name, "Alphabet Inc")      # the issuer, not the title of the share class

    def test_broken_reports(self):
        with self.assertRaises(StepError):
            sec.parse_nport(b"<edgarSubmission><formData>")
        with self.assertRaises(StepError):
            sec.parse_nport(nport("2026-09-30", []))
        with self.assertRaises(StepError):
            sec.parse_nport(nport("", LINES))


class Rebuilt(unittest.TestCase):
    def test_prices_flows_and_a_split(self):
        old = sec.parse_nport(nport("2026-06-30", LINES))
        # three months later: the fund issued 10% more shares; Apple +10%; Nvidia +20% after a 4-for-1 split; Alphabet -5%
        later = [dict(LINES[0], balance=1100, value=200000 * 1.1 * 1.10),
                 dict(LINES[1], balance=2000 * 1.1 * 4, value=250000 * 1.1 * 1.20),
                 dict(LINES[2], balance=110, value=44500 * 1.1 * 0.95)]
        want = (40.0 * 0.10 + 50.0 * 0.20 + 8.9 * -0.05) / 98.9
        stated = (1 + want + 0.003)                                # the fund also earned 0.3% of dividends
        new = sec.parse_nport(nport("2026-09-30", later, returns=(f"{(stated ** (1 / 3) - 1) * 100:.6f}",) * 3))
        out = sec.rebuilt_return(old, new)
        self.assertAlmostEqual(out["rebuilt"], want, places=9)
        self.assertAlmostEqual(out["matched"], 1.0)
        self.assertAlmostEqual(out["gap"], 0.003, places=6)
        self.assertTrue(out["within"])

    def test_a_wrong_fund_is_caught(self):
        old = sec.parse_nport(nport("2026-06-30", LINES))
        later = [dict(LINES[0], balance=1000, value=200000 * 1.10), dict(LINES[1], balance=2000, value=250000 * 1.20)]
        new = sec.parse_nport(nport("2026-09-30", later, returns=("-1.0", "-1.0", "-1.0")))
        out = sec.rebuilt_return(old, new)
        self.assertAlmostEqual(out["matched"], 90 / 98.9)
        self.assertFalse(out["within"])
        none = sec.rebuilt_return(old, sec.parse_nport(nport("2026-09-30", [dict(LINES[3])])))
        self.assertEqual((none["rebuilt"], none["within"]), (None, None))

    def test_tolerance_is_the_declared_one(self):
        self.assertEqual(sec.TOLERANCE, 0.01)


ATOM = """<?xml version="1.0" encoding="ISO-8859-1" ?>
<feed xmlns="http://www.w3.org/2005/Atom"><company-info><cik>0001100663</cik></company-info>
{entries}</feed>"""
ENTRY = """<entry><category label="form type" scheme="https://www.sec.gov/" term="{form}" />
<content type="text/xml"><accession-number>{acc}</accession-number><filing-date>{filed}</filing-date>
<filing-href>https://www.sec.gov/Archives/edgar/data/1100663/{folder}/{acc}-index.htm</filing-href><filing-type>{form}</filing-type></content></entry>"""


class Client(DataCase):
    def setUp(self):
        super().setUp()
        self._ua = config.SEC_USER_AGENT
        config.SEC_USER_AGENT = "UGT exam-networks prova@example.org"
        self.served: dict[str, bytes] = {}
        self.asked: list[str] = []

        def fetch(url, **kw):
            self.asked.append(url)
            self.assertEqual(kw["headers"]["User-Agent"], "UGT exam-networks prova@example.org")
            for part, body in self.served.items():
                if part in url:
                    return body
            raise http.HttpError(404, url)
        self.patch = mock.patch.object(http, "fetch", fetch)
        self.patch.start()

    def tearDown(self):
        self.patch.stop()
        config.SEC_USER_AGENT = self._ua
        super().tearDown()

    def serve_lists(self):
        self.served["company_tickers_mf.json"] = json.dumps({"fields": ["cik", "seriesId", "classId", "symbol"],
                                                             "data": [[1100663, "S000004310", "C000012040", "IVV"]]}).encode()
        self.served["company_tickers.json"] = json.dumps({"0": {"cik_str": 884394, "ticker": "SPY", "title": "SPDR S&P 500 ETF TRUST"}}).encode()

    def test_who_a_fund_is(self):
        self.serve_lists()
        self.assertEqual(sec.fund_ids("ivv"), {"cik": 1100663, "series": "S000004310", "klass": "C000012040"})
        self.assertEqual(sec.fund_ids("SPY"), {"cik": 884394, "series": None, "klass": None})
        self.assertIsNone(sec.fund_ids("SWDA"))
        self.assertEqual(len(self.asked), 2)                      # the lists are read once

    def test_latest_reports_and_amendments(self):
        self.serve_lists()
        rows = [("NPORT-P", "0001752724-26-000300", "2026-11-25"), ("NPORT-P/A", "0001752724-26-000250", "2026-09-10"),
                ("NPORT-P", "0001752724-26-000200", "2026-08-27"), ("NPORT-P", "0001752724-26-000100", "2026-05-28"),
                ("N-CEN", "0001752724-26-000050", "2026-06-10")]
        self.served["browse-edgar"] = ATOM.format(entries="".join(ENTRY.format(form=f, acc=a, filed=d, folder=a.replace("-", "")) for f, a, d in rows)).encode()
        self.served["000175272426000300/primary_doc.xml"] = nport("2026-09-30", LINES)
        self.served["000175272426000250/primary_doc.xml"] = nport("2026-06-30", LINES[:2])       # amended: replaces the one below
        self.served["000175272426000200/primary_doc.xml"] = nport("2026-06-30", LINES)
        self.served["000175272426000100/primary_doc.xml"] = nport("2026-03-31", LINES)
        got = sec.latest("IVV", count=2)
        self.assertEqual([(r.as_of, r.filed, len(r.lines)) for r in got], [("2026-09-30", "2026-11-25", 7), ("2026-06-30", "2026-09-10", 2)])
        self.assertTrue(any("CIK=S000004310" in u for u in self.asked))
        before = len(self.asked)
        again = sec.latest("IVV", count=2)
        self.assertEqual(len(self.asked), before)                 # everything is on disk
        # ... as read, not as sent by the SEC: same report, a small file
        self.assertEqual(again[0], got[0])
        kept = sorted(p.name for p in config.cache("sec").iterdir())
        self.assertIn("nport-0001752724-26-000300.json.gz", kept)
        self.assertFalse(any(n.endswith(".xml") and n.startswith("nport") for n in kept))

    def test_report_on_disk_is_read_again_when_the_reader_changes(self):
        self.serve_lists()
        self.served["browse-edgar"] = ATOM.format(entries=ENTRY.format(form="NPORT-P", acc="0001752724-26-000300", filed="2026-11-25",
                                                                       folder="000175272426000300")).encode()
        self.served["000175272426000300/primary_doc.xml"] = nport("2026-09-30", LINES)
        sec.latest("IVV")
        asked = len(self.asked)
        with mock.patch.object(sec, "READER", sec.READER + 1):
            sec.latest("IVV")
        self.assertEqual(len(self.asked), asked + 1)              # the document, once more
        path = config.cache("sec") / "nport-0001752724-26-000300.json.gz"
        path.write_bytes(b"not a gzip file")
        self.assertEqual(sec.latest("IVV")[0].as_of, "2026-09-30")       # a damaged file does not stop the step

    def test_when_the_sec_does_not_answer_a_list_on_disk_is_used(self):
        self.serve_lists()
        self.served["browse-edgar"] = ATOM.format(entries=ENTRY.format(form="NPORT-P", acc="0001752724-26-000300", filed="2026-11-25",
                                                                       folder="000175272426000300")).encode()
        self.served["000175272426000300/primary_doc.xml"] = nport("2026-09-30", LINES)
        self.assertEqual(sec.latest("IVV")[0].as_of, "2026-09-30")
        for path in config.cache("sec").iterdir():                 # two days later the lists are old and the SEC is down
            if not path.name.startswith("nport-"):
                os.utime(path, (time.time() - 2 * 86400,) * 2)
        with mock.patch.object(http, "fetch", side_effect=http.HttpError(503, "https://www.sec.gov/x")):
            self.assertEqual(sec.latest("IVV")[0].as_of, "2026-09-30")
        with mock.patch.object(http, "fetch", side_effect=http.HttpError(403, "https://www.sec.gov/x")):
            with self.assertRaisesRegex(StepError, "rifiuta"):    # a refusal is never hidden by a copy on disk
                sec.latest("IVV")
        for path in config.cache("sec").iterdir():
            path.unlink()
        with mock.patch.object(http, "fetch", side_effect=http.HttpError(503, "https://www.sec.gov/x")):
            with self.assertRaisesRegex(StepError, "non risponde"):
                sec.latest("IVV")

    def test_a_list_that_is_not_the_list_is_never_kept(self):
        companies = {str(i): {"cik_str": 1000 + i, "ticker": f"T{i}", "title": "x"} for i in range(1200)}
        funds = {"fields": ["cik", "seriesId", "classId", "symbol"], "data": [[1, "S1", "C1", f"F{i}"] for i in range(1200)]}
        with mock.patch.object(sec, "MIN_LIST_ROWS", 1000):
            self.assertTrue(sec.is_company_list(json.dumps(companies).encode()))
            self.assertTrue(sec.is_fund_list(json.dumps(funds).encode()))
            for body in ({}, [], None, {"error": "moved"}, dict(list(companies.items())[:900]), {str(i): [1, 2] for i in range(1200)}):
                self.assertFalse(sec.is_company_list(json.dumps(body).encode()), str(body)[:60])
            for body in ({}, [], None, {"fields": ["cik"], "data": funds["data"]}, {"fields": funds["fields"], "data": funds["data"][:900]},
                         {"fields": funds["fields"], "data": "many"}):
                self.assertFalse(sec.is_fund_list(json.dumps(body).encode()), str(body)[:60])
            # through the client: the wrong answer is not written, and a list already on disk stays the one in use
            good = json.dumps(companies).encode()
            self.served["company_tickers.json"] = good
            self.assertEqual(len(sec._json(sec.TICKERS, "tickers.json", sec.is_company_list)), 1200)
            self.served["company_tickers.json"] = b"{}"
            old = (config.cache("sec") / "tickers.json").stat().st_mtime - 3 * 86400
            os.utime(config.cache("sec") / "tickers.json", (old, old))
            self.assertEqual(len(sec._json(sec.TICKERS, "tickers.json", sec.is_company_list)), 1200)
            self.assertEqual((config.cache("sec") / "tickers.json").read_bytes(), good)

    def test_failures_are_said(self):
        self.serve_lists()
        with self.assertRaisesRegex(StepError, "non elenca"):
            sec.latest("XXXX")
        with self.assertRaisesRegex(StepError, "non ha il documento"):
            sec.latest("IVV")                                     # no list of filings served: 404
        config.SEC_USER_AGENT = ""
        with self.assertRaisesRegex(Waiting, "scheda Controllo di NA 1"):        # not a failure: the address has to be typed
            sec.fund_ids("QQQ")


class Contact(DataCase):
    """The contact declared to the SEC: the address typed in the page first, then the variable of the server."""

    def setUp(self):
        super().setUp()
        self._ua = config.SEC_USER_AGENT
        config.SEC_USER_AGENT = ""

    def tearDown(self):
        config.SEC_USER_AGENT = self._ua
        super().tearDown()

    def typed(self, value) -> None:
        write_json(config.INPUT / "settings.json", {"kind": "settings", "version": 3, "values": {"alert_pct": 5, "sec_contact_email": value}})

    def test_nothing_set_stops_with_the_place_where_to_write_it(self):
        self.assertEqual(http.sec_user_agent(), "")
        with self.assertRaisesRegex(Waiting, "contatto per la SEC non impostato: va scritto nella scheda Controllo di NA 1"):
            http.sec_headers()

    def test_the_address_typed_in_the_page_comes_first(self):
        config.SEC_USER_AGENT = "Altro nome altro@example.org"
        self.assertEqual(http.sec_headers()["User-Agent"], "Altro nome altro@example.org")
        self.typed("prova.nome+x@example.org")
        self.assertEqual(http.sec_headers()["User-Agent"], "UGT exam-networks prova.nome+x@example.org")
        self.typed(" prova@example.org ")
        self.assertEqual(http.sec_user_agent(), "UGT exam-networks prova@example.org")

    def test_what_is_not_an_address_never_reaches_a_header(self):
        for bad in ("prova", "a@b", "a b@example.org", "a@example.org\r\nX-Other: 1", "a@example.org\nX: 1", "nome <a@example.org>",
                    "x" * 70 + "@example.org", "a@" + "d" * 90 + ".org", "", None, 5, ["a@example.org"], {"a": 1}):
            self.typed(bad)
            self.assertEqual(http.sec_user_agent(), "", repr(bad))
            config.SEC_USER_AGENT = "Nome riserva@example.org"                 # the variable of the server is used instead
            self.assertEqual(http.sec_user_agent(), "Nome riserva@example.org", repr(bad))
            config.SEC_USER_AGENT = ""
        for bad in ("Nome senza indirizzo", "Nome a@example.org\r\nX-Other: 1", "Nome\ta@example.org", "N" * 200 + " a@example.org", "Nomé a@example.org"):
            config.SEC_USER_AGENT = bad
            self.assertEqual(http.sec_user_agent(), "", repr(bad))

    def test_unreadable_settings_fall_back_on_the_variable(self):
        (config.INPUT / "settings.json").write_text("{ not json", encoding="utf-8")
        self.assertEqual(http.sec_user_agent(), "")
        config.SEC_USER_AGENT = "Nome riserva@example.org"
        self.assertEqual(http.sec_user_agent(), "Nome riserva@example.org")
        (config.INPUT / "settings.json").write_text('["a list"]', encoding="utf-8")
        self.assertEqual(http.sec_user_agent(), "Nome riserva@example.org")


if __name__ == "__main__":
    unittest.main()
