"""NA 2, from the annual reports to the pages, on a world small enough to check by hand.

Seven companies of the real list. What each writes in its report (the SEC here is a dictionary of pages):
  AAPL  10-K   relies on TSM (supplier); competitors include MSFT
  MSFT  10-K   competitors include AAPL
  INTC  10-K   buys its wafers from TSM (supplier); competitors include AMD; sales to AAPL (customer)
  TSM   20-F   AAPL accounted for 25% of revenue (customer)
  WMT   listed at the SEC, no annual report among its filings
  AMD   listed, the SEC has no list of its filings (an error for that company only)
  CAT   not in the list of the SEC
Seven links: 2 customers, 2 suppliers, 3 competitors. Among the four that file: competition AAPL-MSFT is
mutual; TSM, supplier of AAPL and INTC, names only AAPL as a customer; AAPL, customer of INTC and TSM, names
only TSM as a supplier: one statement confirmed out of two, both ways.

The news of UGT (class Daily), in hours before now, and the portfolio that the step of NA 1 opened:
   2 h  "Apple unveils a new phone"                   tag AAPL     Apple 6% of the portfolio
   3 h  "TSMC lifts its spending plan"                tag TSM      TSMC 2%
   4 h  "Walmart opens new stores"                    tag WMT      Intel 1%
   5 h  "Advanced Micro Devices wins a server order"  no tag       Nestle 5% (not in the list)
   6 h  "Rain expected over the weekend"
  60 h  "Apple suppliers gain"                        tag AAPL
For Apple the linked companies are TSMC and Intel (suppliers) and Microsoft (competitor, not held): 3% of
the portfolio. For TSMC: Apple and Intel (customers), 7%. For AMD, not held: Intel (competitor), 1%, the
only news that reaches the portfolio through a link alone. Walmart has no link.
"""
import json
import shutil
import unittest
from datetime import timedelta
from unittest import mock

import numpy as np

from tests.support import DataCase, assert_blocks
from tests.test_edgar import submissions
from xn import config, edgar, http, links, na2, na2_net, na2_pages, prices, rscript, sec
from xn import na2_study as S
from xn.sec import SecError
from xn.steps import na2_daily, na2_links, na2_study
from xn.util import StepError, Waiting, clean, il_day, iso, now, parse_ts, read_json, write_json, write_jsonl

TICKERS = ("AAPL", "AMD", "CAT", "INTC", "MSFT", "TSM", "WMT")
CIK = {"AAPL": 320193, "AMD": 2488, "INTC": 50863, "MSFT": 789019, "TSM": 1046179, "WMT": 104169}
WROTE = {
    "AAPL": ("We rely on Taiwan Semiconductor Manufacturing Company Limited to manufacture substantially all of our chips.", "Our competitors include Microsoft and others."),
    "MSFT": ("Our competitors include Apple and others.",),
    "INTC": ("We purchase substantially all of our wafers from TSMC.", "Our competitors include Advanced Micro Devices and others.",
             "Sales to Apple Inc. and its affiliates represent approximately 15% of our total sales."),
    "TSM": ("Apple Inc. accounted for 25% of our net revenue.",),
}
FORM = {"AAPL": "10-K", "MSFT": "10-K", "INTC": "10-K", "TSM": "20-F"}
AGE = {"AAPL": 60, "MSFT": 100, "INTC": 30, "TSM": 200}                 # days since the report was filed
SIC = {"AAPL": ("3571", "Electronic Computers"), "MSFT": ("7372", "Services-Prepackaged Software"), "INTC": ("3674", "Semiconductors & Related Devices"),
       "TSM": ("3674", "Semiconductors & Related Devices"), "WMT": ("5331", "Retail-Variety Stores")}
LINKS = {("AAPL", "TSM", "supplier"), ("AAPL", "MSFT", "competitor"), ("MSFT", "AAPL", "competitor"), ("INTC", "TSM", "supplier"),
         ("INTC", "AMD", "competitor"), ("INTC", "AAPL", "customer"), ("TSM", "AAPL", "customer")}
R = unittest.skipUnless(shutil.which(config.RSCRIPT), "Rscript non disponibile")


def page(sentences) -> bytes:
    return ("<html><body>" + "".join(f"<p>{s}</p>" for s in sentences) + "</body></html>").encode()


def company(ticker: str, rows: list[tuple]) -> bytes:
    body = json.loads(submissions(rows, name=f"{ticker} CORP"))
    body["sic"], body["sicDescription"] = SIC[ticker]
    return json.dumps(body).encode()


class World(DataCase):
    """The SEC as a dictionary of pages; every request is written down in self.asked."""

    def setUp(self):
        super().setUp()
        self._ua = config.SEC_USER_AGENT
        config.SEC_USER_AGENT = "UGT exam-networks prova@example.org"
        self.today = now().date()
        self.universe = {t: na2.universe()[t] for t in TICKERS}
        self.sign = na2_links.signature(self.universe)
        self.pages: dict[str, bytes] = {sec.TICKERS: json.dumps({str(i): {"cik_str": c, "ticker": t, "title": t} for i, (t, c) in enumerate(CIK.items())}).encode()}
        self.docs: dict[str, str] = {}
        for t in WROTE:
            self.file(t, f"{CIK[t]:010d}-26-000001", AGE[t], WROTE[t])
        self.pages[edgar.SUBMISSIONS.format(cik=CIK["WMT"])] = company("WMT", [("8-K", "0000104169-26-000009", str(self.today), "", "a8k.htm")])
        self.asked: list[str] = []
        self.down = False                                # True: the SEC answers nothing

        def get(url, name, max_age_hours=0.0, valid=None):
            self.asked.append(url)
            if self.down:
                raise SecError("la SEC non risponde (HTTP 0)")
            if url not in self.pages:
                raise SecError(f"la SEC non ha il documento richiesto ({url.rsplit('/', 2)[-2]})")
            return self.pages[url]
        self.patches = [mock.patch.object(sec, "_get", side_effect=get), mock.patch.object(na2, "universe", return_value=self.universe),
                        mock.patch.object(http, "fetch", side_effect=AssertionError("nessuna richiesta vera nei test")),
                        mock.patch.object(edgar, "MIN_REPORT_CHARS", 0)]            # the reports of this world are a few sentences
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        config.SEC_USER_AGENT = self._ua
        super().tearDown()

    def file(self, ticker: str, accession: str, age: int, sentences) -> None:
        """The company files an annual report `age` days ago: the most recent one of its list."""
        filed = str(self.today - timedelta(days=age))
        doc = f"{ticker.lower()}-{accession[-6:]}.htm"
        self.pages[edgar.SUBMISSIONS.format(cik=CIK[ticker])] = company(ticker, [(FORM[ticker], accession, filed, filed, doc)])
        url = edgar.ARCHIVE.format(cik=CIK[ticker], folder=accession.replace("-", ""), doc=doc)
        self.pages[url] = page(sentences)
        self.docs[ticker] = url

    def update(self):
        self.asked.clear()
        stored = links.reports()
        rows, contact, pending = na2_links.update(self.universe, stored, na2_links.signature(self.universe))
        return {r["ticker"]: r for r in rows}, contact, pending

    def lists(self) -> list[str]:
        return [u for u in self.asked if "/submissions/" in u]

    def documents(self) -> list[str]:
        return [u for u in self.asked if "/Archives/" in u]

    def upload(self, text: str, purpose: str = "na2_links", name: str = "legami.csv", ident: str = "f1", when: str = "2026-12-20T10:00:00Z") -> None:
        (config.INPUT / "files").mkdir(exist_ok=True)
        (config.INPUT / "files" / f"{ident}.csv").write_bytes(text.encode("utf-8"))
        body = read_json(config.INPUT / "files.json", None) or {"version": 0, "items": []}
        body["items"].append({"id": ident, "purpose": purpose, "filename": name, "stored": f"{ident}.csv", "created_at": when})
        body["version"] += 1
        (config.INPUT / "files.json").write_text(json.dumps(body))


class Store(World):
    def test_a_report_is_kept_under_its_ticker(self):
        links.save_report({"ticker": "BRK.B", "accession": "a", "links": [{"target": "AAPL", "kind": "customer"}]})
        links.save_report({"ticker": "AAPL", "accession": "b", "links": []})
        self.assertEqual(sorted(links.reports()), ["AAPL", "BRK.B"])
        self.assertTrue((config.work("na2") / "reports" / "BRK_B.json").exists())
        # a file that is not a report is skipped: the step reads that report again
        (config.work("na2") / "reports" / "MSFT.json").write_text("{broken")
        (config.work("na2") / "reports" / "INTC.json").write_text('{"ticker": "INTC"}')
        self.assertEqual(sorted(links.reports()), ["AAPL", "BRK.B"])

    def test_every_link_once_and_the_reports_before_the_files(self):
        stored = {"AAPL": {"ticker": "AAPL", "filed": "2026-11-01", "form": "10-K", "url": "https://www.sec.gov/a.htm", "links": [
            {"target": "TSM", "kind": "supplier", "sentence": "We rely on TSMC.", "named": "TSMC", "since": "2025-11-02"},
            {"target": "TSM", "kind": "supplier", "sentence": "again"}, {"target": "AAPL", "kind": "competitor"}, {"target": "MSFT", "kind": "friend"},
            {"target": "MSFT", "kind": "competitor"}]}}
        extra = [{"source": "AAPL", "target": "TSM", "kind": "supplier", "origin": "file", "file": "x.csv", "note": "", "filed": "2026-12-20"},
                 {"source": "ASML.AS", "target": "TSM", "kind": "customer", "origin": "file", "file": "x.csv", "note": "mia", "filed": "2026-12-20"}]
        got = links.all_links(stored, extra)
        self.assertEqual([(x["source"], x["target"], x["kind"], x["origin"]) for x in got],
                         [("AAPL", "TSM", "supplier", "bilancio"), ("AAPL", "MSFT", "competitor", "bilancio"), ("ASML.AS", "TSM", "customer", "file")])
        self.assertEqual((got[0]["since"], got[0]["filed"], got[0]["sentence"], got[0]["url"]), ("2025-11-02", "2026-11-01", "We rely on TSMC.", "https://www.sec.gov/a.htm"))
        self.assertEqual(got[1]["since"], "2026-11-01")              # a link without its own date is known since its report

    def test_a_link_is_read_both_ways(self):
        got = links.partners([{"source": "AAPL", "target": "TSM", "kind": "supplier"}, {"source": "TSM", "target": "AAPL", "kind": "customer"},
                              {"source": "AAPL", "target": "MSFT", "kind": "competitor"}, {"source": "INTC", "target": "AAPL", "kind": "customer"}])
        # for Apple, TSMC is a supplier twice over: Apple says so and TSMC names Apple as a customer
        self.assertEqual([(s["role"], s["by"]) for s in got["AAPL"]["TSM"]], [("supplier", "AAPL"), ("supplier", "TSM")])
        self.assertEqual([(s["role"], s["by"]) for s in got["TSM"]["AAPL"]], [("customer", "AAPL"), ("customer", "TSM")])
        self.assertEqual([(s["role"], s["by"]) for s in got["MSFT"]["AAPL"]], [("competitor", "AAPL")])
        # Intel sells to Apple: for Apple, Intel is a supplier
        self.assertEqual(links.roles(got["AAPL"]["INTC"]), ["supplier"])
        self.assertEqual(links.roles([{"role": "competitor"}, {"role": "customer"}, {"role": "competitor"}]), ["customer", "competitor"])


class Files(World):
    def test_a_table_of_links(self):
        rows = [["I miei legami"], [], ["Source", "Target", "Tipo", "Note"], ["aapl", "tsm", "Fornitore", "chip"], ["ASML.AS", "TSM", "customer", "x" * 300],
                ["AAPL", "TSM", "supplier", "ripetuto"], ["", "", "", ""], ["AAPL", "", "customer", ""], ["AAPL", "MSFT", "amico", ""], ["AAPL", "AAPL", "competitor", ""],
                ["NVDA", "AMD", "concorrente"]]
        got, refused = links.read_file(rows)
        self.assertEqual([(x["source"], x["target"], x["kind"]) for x in got],
                         [("AAPL", "TSM", "supplier"), ("ASML.AS", "TSM", "customer"), ("NVDA", "AMD", "competitor")])
        self.assertEqual((got[0]["note"], len(got[1]["note"]), got[2]["note"]), ("chip", 200, ""))
        self.assertEqual(refused, ["riga 8: ticker mancante o non valido", "riga 9: tipo sconosciuto «amico» (customer, supplier o competitor)",
                                   "riga 10: una società legata a se stessa"])

    def test_a_table_without_its_columns_and_one_too_long(self):
        with self.assertRaisesRegex(StepError, "intestazione"):
            links.read_file([["AAPL", "TSM", "supplier"]])
        with self.assertRaisesRegex(StepError, "troppi legami"), mock.patch.object(links, "MAX_FILE_LINKS", 3):
            links.read_file([["source", "target", "type"]] + [[f"A{i}", "TSM", "customer"] for i in range(5)])

    def test_the_files_of_the_tab_and_not_the_others(self):
        self.upload("source;target;type;note\nAAPL;TSM;supplier;dal sito\nAAPL;;customer;\n", ident="f1", name="uno.csv", when="2026-12-21T10:00:00Z")
        self.upload("Bezeichnung;ISIN;Gewichtung\nSAP SE;DE0007164600;60,0 %\n", purpose="na1_holdings", ident="f2", name="fondo.csv")
        self.upload("niente che si possa leggere\n", ident="f3", name="rotto.csv", when="2026-12-19T10:00:00Z")
        body = read_json(config.INPUT / "files.json", None)
        body["items"].append({"id": "f4", "purpose": "na2_links", "filename": "tolto.csv", "stored": "f1.csv", "created_at": "2026-12-22T10:00:00Z",
                              "deleted_at": "2026-12-23T10:00:00Z"})
        (config.INPUT / "files.json").write_text(json.dumps(body))
        got, files = links.imported()
        self.assertEqual(got, [{"source": "AAPL", "target": "TSM", "kind": "supplier", "note": "dal sito", "origin": "file", "file": "uno.csv", "filed": "2026-12-21"}])
        self.assertEqual([(f["filename"], f["links"], f["refused"], bool(f["error"])) for f in files],
                         [("rotto.csv", 0, [], True), ("uno.csv", 1, ["riga 3: ticker mancante o non valido"], False)])


class Weekly(World):
    def test_the_first_run_reads_every_report_once(self):
        rows, contact, pending = self.update()
        self.assertEqual((contact, pending), (None, 0))
        self.assertEqual({t: r["state"] for t, r in rows.items()}, {
            "AAPL": "letto", "MSFT": "letto", "INTC": "letto", "TSM": "letto", "WMT": "nessun bilancio annuale alla SEC",
            "AMD": "non letto", "CAT": "non in elenco alla SEC"})
        self.assertIn("non ha il documento", rows["AMD"]["error"])
        self.assertEqual([t for t, r in rows.items() if r["new"]], ["AAPL", "INTC", "MSFT", "TSM"])
        self.assertEqual((rows["TSM"]["form"], rows["TSM"]["filed"], rows["TSM"]["links"]), ("20-F", str(self.today - timedelta(days=200)), 1))
        self.assertEqual((rows["WMT"]["filed"], rows["WMT"]["links"], rows["CAT"]["filed"]), (None, 0, None))
        self.assertEqual(sorted(self.documents()), sorted(self.docs.values()))
        stored = links.reports()
        self.assertEqual({(x["source"], x["target"], x["kind"]) for x in links.all_links(stored, [])}, LINKS)
        apple = stored["AAPL"]
        self.assertEqual((apple["cik"], apple["form"], apple["sic"], apple["sector"], apple["signature"], apple["url"]),
                         (320193, "10-K", "3571", "Electronic Computers", self.sign, self.docs["AAPL"]))
        self.assertEqual(apple["links"][0], {"target": "TSM", "kind": "supplier", "named": "Taiwan Semiconductor Manufacturing", "cue": "We rely on",
                                             "sentence": WROTE["AAPL"][0], "since": apple["filed"]})

    def test_a_week_later_nothing_is_asked_for_a_report_of_this_year(self):
        self.update()
        rows, contact, pending = self.update()
        self.assertEqual(self.documents(), [])
        # only who has no report on disk is looked for again
        self.assertEqual(sorted(self.lists()), sorted(edgar.SUBMISSIONS.format(cik=CIK[t]) for t in ("AMD", "WMT")))
        self.assertEqual([t for t, r in rows.items() if r["new"]], [])
        self.assertEqual({rows[t]["state"] for t in WROTE}, {"letto"})

    def test_the_report_of_the_year_after_keeps_since_when_a_link_is_known(self):
        self.file("AAPL", "0000320193-25-000001", 400, WROTE["AAPL"])
        self.update()
        first = links.reports()["AAPL"]
        self.assertEqual({x["since"] for x in first["links"]}, {str(self.today - timedelta(days=400))})
        # a year has passed and no new report yet: the list is asked, the report is not read again
        rows, _, _ = self.update()
        self.assertEqual((self.lists().count(edgar.SUBMISSIONS.format(cik=CIK["AAPL"])), self.documents(), rows["AAPL"]["new"]), (1, [], False))
        # the new report: TSMC is still there, Microsoft is not named any more, Intel is new
        self.file("AAPL", "0000320193-26-000002", 10, (WROTE["AAPL"][0], "Our competitors include Intel and others."))
        rows, _, _ = self.update()
        self.assertEqual((rows["AAPL"]["new"], self.documents()), (True, [self.docs["AAPL"]]))
        second = links.reports()["AAPL"]
        self.assertEqual(second["accession"], "0000320193-26-000002")
        self.assertEqual({(x["target"], x["kind"]): x["since"] for x in second["links"]},
                         {("TSM", "supplier"): str(self.today - timedelta(days=400)), ("INTC", "competitor"): str(self.today - timedelta(days=10))})

    def test_new_rules_read_again_the_texts_on_disk(self):
        self.update()
        with mock.patch.object(na2_links, "READER", na2_links.READER + 1):
            rows, contact, pending = self.update()
            new_sign = na2_links.signature(self.universe)
        self.assertNotEqual(new_sign, self.sign)
        self.assertEqual((self.documents(), contact, pending), ([], None, 0))
        self.assertEqual([(rows[t]["state"], rows[t]["new"]) for t in WROTE], [("letto", False)] * 4)
        self.assertEqual({r["signature"] for r in links.reports().values()}, {new_sign})
        # and with the texts gone and the SEC silent, the links read with the rules of before stay
        shutil.rmtree(config.cache("sec") / "annual")
        self.down = True
        rows, contact, pending = self.update()
        self.assertEqual({rows[t]["state"] for t in WROTE}, {"letto con le regole di prima"})
        self.assertEqual(len(links.all_links(links.reports(), [])), 7)

    def test_without_the_contact_nothing_is_asked(self):
        self.update()
        config.SEC_USER_AGENT = ""
        self.patches[0].stop()                           # the real route: it stops before any request
        try:
            rows, contact, pending = self.update()
        finally:
            self.patches[0].start()
        self.assertIn("scheda Controllo di NA 1", contact)
        self.assertEqual(pending, 0)
        self.assertEqual({t: r["state"] for t, r in rows.items()}, {"AAPL": "letto", "MSFT": "letto", "INTC": "letto", "TSM": "letto",
                                                                   "WMT": "non letto", "AMD": "non letto", "CAT": "non letto"})
        self.assertEqual([r["error"] for r in rows.values() if r["error"]], [])

    def test_when_the_time_is_over_the_rest_waits_for_the_next_run(self):
        with mock.patch.object(na2_links, "BUDGET", -1):
            rows, contact, pending = self.update()
        self.assertEqual((contact, self.lists(), self.documents()), (None, [], []))
        # who is at the SEC waits; who is not in its list is not waited for
        self.assertEqual({t: r["state"] for t, r in rows.items()}, {"AAPL": "da leggere", "MSFT": "da leggere", "INTC": "da leggere", "TSM": "da leggere",
                                                                   "WMT": "da leggere", "AMD": "da leggere", "CAT": "non in elenco alla SEC"})
        self.assertEqual(pending, 6)
        # a report of two years ago on disk: without time it stays the one in use, and nobody looks for the next
        self.file("AAPL", "0000320193-25-000001", 400, WROTE["AAPL"])
        self.update()
        self.file("AAPL", "0000320193-26-000002", 10, WROTE["AAPL"])
        with mock.patch.object(na2_links, "BUDGET", -1):
            rows, contact, pending = self.update()
        self.assertEqual((rows["AAPL"]["state"], rows["AAPL"]["filed"], self.lists(), self.documents()),
                         ("letto", str(self.today - timedelta(days=400)), [], []))

    def test_an_sec_that_stops_answering_is_left_alone(self):
        self.pages = {sec.TICKERS: self.pages[sec.TICKERS]}

        def get(url, name, max_age_hours=0.0, valid=None):
            self.asked.append(url)
            if url == sec.TICKERS:
                return self.pages[url]
            raise SecError("la SEC non risponde (HTTP 0: non raggiungibile)")
        with mock.patch.object(sec, "_get", side_effect=get):
            rows, contact, pending = self.update()
        self.assertEqual(len(self.lists()), na2_links.SEC_DOWN)
        self.assertIn("non risponde", contact)
        self.assertEqual([t for t, r in rows.items() if r["error"]], ["AAPL", "AMD", "INTC"])        # CAT is not asked for: it is not in the list
        self.assertEqual({rows[t]["state"] for t in ("MSFT", "TSM", "WMT")}, {"non letto"})
        self.assertEqual(pending, 0)

    def test_one_company_without_an_answer_does_not_stop_the_others(self):
        del self.pages[edgar.SUBMISSIONS.format(cik=CIK["INTC"])]
        rows, contact, pending = self.update()
        self.assertEqual((contact, rows["INTC"]["state"], rows["MSFT"]["state"], rows["TSM"]["state"]), (None, "non letto", "letto", "letto"))

    def test_the_whole_step(self):
        na2_links.main()
        res = self.result("na2_links")
        self.assertEqual(res["message"], "4 bilanci letti (4 nuovi), 7 legami: 2 clienti, 2 fornitori, 3 concorrenti")
        self.assertEqual(res["data_through"], str(self.today - timedelta(days=30)))
        self.assertEqual(len(res["warnings"]), 1)
        self.assertIn("AMD", res["warnings"][0])
        summary = read_json(config.work("na2") / "summary.json", None)
        self.assertEqual(summary["counts"], {"universe": 7, "reports": 4, "new": 4, "links": 7, "customer": 2, "supplier": 2, "competitor": 3})
        self.assertEqual((summary["contact"], summary["pending"], summary["signature"], len(summary["companies"])), (None, 0, self.sign, 7))
        # a second run a moment later reads nothing new and says so
        na2_links.main()
        self.assertEqual(self.result("na2_links")["message"], "4 bilanci letti, 7 legami: 2 clienti, 2 fornitori, 3 concorrenti")

    def test_without_a_report_the_step_fails_and_says_why(self):
        config.SEC_USER_AGENT = ""
        self.patches[0].stop()
        try:
            with self.assertRaisesRegex(Waiting, "nessun bilancio letto: contatto per la SEC non impostato: va scritto nella scheda Controllo"):
                na2_links.main()
        finally:
            self.patches[0].start()
        summary = read_json(config.work("na2") / "summary.json", None)
        self.assertEqual((summary["counts"]["links"], summary["counts"]["reports"]), (0, 0))
        self.assertIn("scheda Controllo di NA 1", summary["contact"])
        # the SEC answers, and for each company something else goes wrong: the first reason is the one given
        self.pages = {sec.TICKERS: self.pages[sec.TICKERS]}
        with self.assertRaisesRegex(StepError, "nessun bilancio letto: la SEC non ha il documento richiesto") as caught:
            na2_links.main()
        self.assertNotIsInstance(caught.exception, Waiting)             # this one is a failure: the contact is there

    def test_with_reports_on_disk_a_missing_contact_is_a_warning(self):
        na2_links.main()
        config.SEC_USER_AGENT = ""
        self.patches[0].stop()
        try:
            na2_links.main()
        finally:
            self.patches[0].start()
        res = self.result("na2_links")
        self.assertEqual(res["message"], "4 bilanci letti, 7 legami: 2 clienti, 2 fornitori, 3 concorrenti")
        self.assertIn("scheda Controllo di NA 1", res["warnings"][0])
        self.assertIn("nessun bilancio nuovo letto", res["warnings"][0])

    def test_sectors_are_the_major_groups_of_the_sic(self):
        stored = {"A": {"sic": "3674", "sector": "SEMICONDUCTORS & RELATED DEVICES"}, "B": {"sic": "3571", "sector": "Electronic Computers"},
                  "C": {"sic": "100", "sector": "Agricultural Production-Crops"}, "D": {"sic": "", "sector": ""}, "E": {"sic": "9995", "sector": "Non-Operating Establishments"},
                  "F": {"sic": "36x4"}}
        code, label = na2_net.sectors(stored)
        self.assertEqual(code, {"A": "36", "B": "35", "C": "01", "E": "99"})
        self.assertEqual(label, {"36": "Elettronica e apparecchi elettrici", "35": "Macchinari e computer", "01": "Coltivazioni", "99": "Non classificata"})
        # a group that the table does not know keeps the words of the SEC
        with mock.patch.object(edgar, "sic_groups", return_value={}):
            self.assertEqual(na2_net.sectors(stored)[1]["36"], "Semiconductors & Related Devices")
        groups = edgar.sic_groups()
        self.assertTrue(all(len(c) == 2 and c.isdigit() and name for c, name in groups.items()))
        self.assertEqual(list(groups), sorted(groups))

    def test_the_signature_follows_names_and_rules(self):
        other = dict(self.universe, AAPL=self.universe["AAPL"] + ("Mela",))
        self.assertNotEqual(na2_links.signature(other), self.sign)
        self.assertEqual(na2_links.signature(dict(reversed(list(self.universe.items())))), self.sign)
        self.assertEqual(na2_links.age_days("2026-01-01", day_of("2026-01-31")), 30)
        self.assertGreater(na2_links.age_days(None, self.today), 10 ** 5)


# ------------------------------------------------------------------------------------------
# the daily step
# ------------------------------------------------------------------------------------------
NEWS = [("Apple unveils a new phone", ["AAPL"], 2), ("TSMC lifts its spending plan", ["TSM"], 3), ("Walmart opens new stores", ["WMT"], 4),
        ("Advanced Micro Devices wins a server order", [], 5), ("Rain expected over the weekend", [], 6), ("Apple suppliers gain", ["AAPL"], 60)]
HELD = [("Apple", 0.06, ["I|US0378331005", "N|APPLE"]), ("TSMC", 0.02, ["N|TAIWAN SEMICONDUCTOR MANUFACTURING"]), ("Intel", 0.01, ["C|458140100", "N|INTEL"]),
        ("Nestle", 0.05, ["N|NESTLE"])]


def write_news(news=NEWS) -> None:
    t = now()
    feed = config.work("feed")
    write_json(feed / "meta.json", {"fetched": iso(t), "articles": len(news)})
    write_jsonl(feed / "news.jsonl", [{"id": f"id{n}", "source": "REUTERS", "url": f"https://example.org/{n}", "title": title, "body": "",
                                       "first_seen": iso(t - timedelta(hours=h)), "tickers": tags} for n, (title, tags, h) in enumerate(news)])


def write_portfolio(held=HELD) -> None:
    write_json(config.work("na1") / "exposure.json", {"generated": iso(now()), "total": 100000.0, "funds": [],
                                                      "issuers": [{"name": n, "share": x, "ids": ids} for n, x, ids in held]}, digits=None)


class Portfolio(DataCase):
    LIST = {"AAPL": ("Apple Inc", "Apple"), "GOOGL": ("Alphabet Inc", "Google"), "MRK": ("Merck & Co Inc", "Merck"), "SIEGY": ("Siemens AG",),
            "JPM": ("JPMorgan Chase & Co", "Chase"), "MSTR": ("STRATEGY", "MICROSTRATEGY"), "ROG": ("Roche Holding AG",), "BMW": ("Merck KGaA",)}

    def test_without_the_step_of_na1_there_is_no_portfolio(self):
        self.assertEqual(na2_daily.portfolio(self.LIST), ({}, False))
        write_portfolio([])
        self.assertEqual(na2_daily.portfolio(self.LIST), ({}, False))
        (config.work("na1") / "exposure.json").write_text("{broken")
        self.assertEqual(na2_daily.portfolio(self.LIST), ({}, False))

    def test_a_company_is_found_by_the_name_of_its_issuer(self):
        write_portfolio([("Apple", 0.05, ["I|US0378331005", "N|APPLE"]),
                         ("Alphabet", 0.04, ["L|5493006MHB84DD0ZWV18", "N|ALPHABET"]),
                         ("Merck (US)", 0.01, ["N|MERCK|US"]), ("Merck (DE)", 0.02, ["N|MERCK|DE"]),
                         ("Siemens (DE)", 0.008, ["N|SIEMENS|DE"]), ("Siemens (IN)", 0.003, ["N|SIEMENS|IN"]),
                         ("Chase", 0.001, ["N|CHASE"]),                      # another company: a brand of JPMorgan is not the name of a security
                         ("MicroStrategy", 0.002, ["N|MICROSTRATEGY", "N|STRATEGY"]),
                         ("Roche", 0.0, ["N|ROCHE"])])
        share, has = na2_daily.portfolio(self.LIST)
        self.assertTrue(has)
        # Merck of the United States and Siemens of Germany, each by its country; the company held with two names counts once;
        # a company of the list with a name of another country's Merck stays out: its country is not known
        self.assertEqual(share, {"AAPL": 0.05, "GOOGL": 0.04, "MRK": 0.01, "SIEGY": 0.008, "MSTR": 0.002})


class Readers(unittest.TestCase):
    LIST = {"AAPL": ("Apple Inc", "Apple"), "GS": ("Goldman Sachs Group Inc/The", "Goldman Sachs"), "MSFT": ("Microsoft Corp", "Microsoft"),
            "MSTR": ("STRATEGY", "MICROSTRATEGY"), "XOM": ("Exxon Mobil Corp", "Exxon")}

    def setUp(self):
        self.reader = na2_daily.Reader(self.LIST)

    def about(self, title, tags=()):
        return self.reader.companies({"title": title, "tickers": list(tags)})

    def test_tags_of_ugt_and_names_in_the_title(self):
        self.assertEqual(self.about("Apple unveils a new phone", ["AAPL", "BTC", "NDX"]), ({"AAPL"}, set()))
        self.assertEqual(self.about("Exxon to buy a rival", []), ({"XOM"}, set()))                       # UGT does not tag it: the name in the title
        self.assertEqual(self.about("Chip makers rally", ["aapl"]), ({"AAPL"}, set()))                  # named in the summary only
        self.assertEqual(self.about("Rain expected over the weekend", ["ZZZ"]), (set(), set()))

    def test_a_judge_counts_only_in_the_title_and_not_as_an_author(self):
        self.assertEqual(self.about("Oil will reach 100 dollars, Goldman Sachs says", ["GS"]), (set(), {"GS"}))
        self.assertEqual(self.about("Goldman Sachs upgrades Apple to buy", ["GS", "AAPL"]), ({"AAPL"}, {"GS"}))
        self.assertEqual(self.about("Goldman Sachs buys a fintech lender", ["GS"]), ({"GS"}, set()))
        self.assertEqual(self.about("Oil falls for a third day", ["GS"]), (set(), {"GS"}))               # a bank of the summary: a source
        self.assertEqual(self.about("Oil falls for a third day", ["AAPL"]), ({"AAPL"}, set()))           # not so for the others

    def test_a_name_that_is_a_common_word_comes_only_from_the_tag(self):
        self.assertEqual(self.about("Strategy shifts at Microsoft", []), ({"MSFT"}, set()))
        self.assertEqual(self.about("MicroStrategy buys more bitcoin", []), (set(), set()))
        self.assertEqual(self.about("Strategy buys more bitcoin", ["MSTR", "BTC"]), ({"MSTR"}, set()))


class Shown(unittest.TestCase):
    def test_a_company_written_as_the_sec_does(self):
        names = {"NVDA": "NVIDIA", "SNX": "TD Synnex"}
        tickers = {"NVIDIA": "NVDA", "TD SYNNEX": "SNX", "SYNNEX": "SNX"}
        shown = lambda company: na2_pages.filer_name(company, tickers, names)                  # noqa: E731
        self.assertEqual(shown("NVIDIA CORP"), "NVIDIA")                                        # of the list: as the other tabs write it
        self.assertEqual(shown("SYNNEX CORP"), "TD Synnex")                                     # under one of its names
        self.assertEqual(shown("CHURCH & DWIGHT CO INC /DE/"), "Church & Dwight")              # the State is not part of the name
        self.assertEqual(shown("PROGRESSIVE CORP/OH/"), "Progressive")
        self.assertEqual(shown("QUALCOMM INC/DE"), "Qualcomm")
        self.assertEqual(shown("CHARTER COMMUNICATIONS, INC. /MO/"), "Charter Communications")
        self.assertEqual(shown("Wave Life Sciences Ltd."), "Wave Life Sciences")
        self.assertEqual(shown("NOVO NORDISK A/S"), "Novo Nordisk")                            # one letter after the bar: a legal form
        self.assertEqual(shown(""), "")


class Daily(World):
    def setUp(self):
        super().setUp()
        na2_links.main()
        write_news()

    def run_r(self):
        return mock.patch.object(rscript.subprocess, "run", wraps=rscript.subprocess.run)

    @R
    def test_the_four_tabs(self):
        write_portfolio()
        na2_daily.main()
        res = self.result("na2_daily")
        self.assertEqual(res["message"], "7 legami tra 5 società; oggi 3 notizie su società con legami, 1 tocca il portafoglio solo per un legame")
        self.assertEqual((res["warnings"], res["data_through"]), ([], str(self.today)))
        filed = {t: str(self.today - timedelta(days=AGE[t])) for t in AGE}
        for name in ("legami", "notizie", "verifica", "rete"):
            assert_blocks(self, self.tab("na2", name)["blocks"])

        tab = self.tab("na2", "legami")
        self.assertEqual((tab["data_through"], tab["inputs_version"]), (filed["INTC"], {"files": 0}))
        self.assertEqual([self.kpi(tab, k) for k in ("Legami", "Bilanci letti", "Società collegate", "Aggiunti da file")], ["7", "4", "5", "0"])
        self.assertEqual(self.blocks(tab, "notice"), [])
        rows = self.table(tab, "I legami dichiarati")["rows"]
        self.assertEqual({(r["source"], r["kind"]["label"], r["target"]) for r in rows}, {
            ("Apple", "fornitore", "TSMC"), ("Apple", "concorrente", "Microsoft"), ("Microsoft", "concorrente", "Apple"), ("Intel", "fornitore", "TSMC"),
            ("Intel", "concorrente", "Advanced Micro Devices"), ("Intel", "cliente", "Apple"), ("TSMC", "cliente", "Apple")})
        one = next(r for r in rows if (r["source"], r["target"]) == ("TSMC", "Apple"))
        self.assertEqual((one["since"], one["where"], one["_detail"]),
                         (filed["TSM"], f"20-F {il_day(filed['TSM'], 'di')}", [{"label": "Frase", "text": WROTE["TSM"][0], "href": self.docs["TSM"]}]))

        tab = self.tab("na2", "notizie")
        self.assertEqual([self.kpi(tab, k) for k in ("Notizie lette", "Su una società con legami", "Toccano il portafoglio solo per un legame", "Quota collegata più alta")],
                         ["5", "3", "1", "7,0%"])
        rows = self.table(tab, "Le notizie di oggi")["rows"]
        self.assertEqual([(r["company"], r["direct"], r["indirect"], [c["label"] for c in r["partners"]]) for r in rows], [
            ("TSMC", 2.0, 7.0, ["Apple · cliente", "Intel · cliente"]),
            ("Apple", 6.0, 3.0, ["TSMC · fornitore", "Intel · fornitore"]),
            ("Advanced Micro Devices", 0.0, 1.0, ["Intel · concorrente"])])
        self.assertEqual(rows[1]["title"], {"href": "https://example.org/0", "label": "Apple unveils a new phone"})
        # for Apple, TSMC is a supplier twice: Apple says so and TSMC names Apple as a customer; Intel sells to Apple
        self.assertEqual(rows[1]["_detail"], [
            {"label": "TSMC · fornitore · 2,00%", "text": f"Secondo il bilancio di Apple (10-K {il_day(filed['AAPL'], 'di')}): «{WROTE['AAPL'][0]}»", "href": self.docs["AAPL"]},
            {"label": "TSMC · fornitore · 2,00%", "text": f"Secondo il bilancio di TSMC (20-F {il_day(filed['TSM'], 'di')}): «{WROTE['TSM'][0]}»", "href": self.docs["TSM"]},
            {"label": "Intel · fornitore · 1,00%", "text": f"Secondo il bilancio di Intel (10-K {il_day(filed['INTC'], 'di')}): «{WROTE['INTC'][2]}»", "href": self.docs["INTC"]}])
        week = self.table(tab, "Le società più nominate")["rows"]
        self.assertEqual([(r["company"], r["day"], r["week"], r["links"], r["held"], r["indirect"]) for r in week],
                         [("Apple", 1, 2, 3, 2, 3.0), ("TSMC", 1, 1, 2, 2, 7.0), ("Advanced Micro Devices", 1, 1, 1, 1, 1.0)])   # same news: larger share first
        # on a phone: the news with its company and the share linked; the names of the linked companies are in the opened row
        shown = lambda title: [c["key"] for c in self.table(tab, title)["columns"] if not c.get("hide_mobile")]   # noqa: E731
        self.assertEqual((shown("Le notizie di oggi"), shown("Le società più nominate")), (["when", "title", "company", "indirect"], ["company", "week", "indirect"]))
        self.assertNotIn("linked", rows[0])

        tab = self.tab("na2", "verifica")
        self.assertEqual(self.kpi(tab, "Legami giusti alla lettura"), "151 su 168")
        words = " ".join(self.blocks(tab, "text")[1]["paragraphs"])
        self.assertIn("Dei 300 estratti a sorte e letti, nessuno nomina un'altra cosa e 2 sono dubbi", words)
        self.assertIn("quando dice «autore» ha ragione 92 volte su 100, quando dice «protagonista» 80 su 100", words)
        self.assertIn("non è ancora stata eseguita", self.blocks(tab, "notice")[0]["text"])
        companies = self.table(tab, "Le società dell'elenco")
        states = {r["ticker"]: (r["state"], r["links"]) for r in companies["rows"]}
        # the reports of the test are a few lines long, and the page says it: a whole annual report is not that short
        self.assertEqual((states["TSM"], states["CAT"], states["WMT"]),
                         (("letto, testo breve (48 caratteri)", 1), ("non in elenco alla SEC", None), ("nessun bilancio annuale alla SEC", None)))
        self.assertIn("non ha il documento", states["AMD"][0])
        self.assertEqual({r["ticker"]: r.get("_tone") for r in companies["rows"]}["TSM"], "warn")
        self.assertIn("«Testo breve»: il documento letto ha meno di 30.000 caratteri", companies["note"])
        with mock.patch.object(na2_pages, "SHORT_TEXT", 40):
            na2_daily.main()
        companies = self.table(self.tab("na2", "verifica"), "Le società dell'elenco")
        self.assertEqual([(r["state"], r.get("_tone")) for r in companies["rows"] if r["ticker"] == "TSM"], [("letto", None)])
        self.assertNotIn("Testo breve", companies["note"])

        tab = self.tab("na2", "rete")
        self.assertEqual(tab["data_through"], filed["INTC"])
        self.assertEqual((self.kpi(tab, "Società in rete"), self.kpi(tab, "Legami"), self.kpi(tab, "Concorrenza ricambiata")), ("5", "7", "100%"))
        net = self.blocks(tab, "network")[0]
        self.assertEqual({n["id"]: n["label"] for n in net["nodes"]}, {"AAPL": "Apple", "AMD": "Advanced Micro Devices", "INTC": "Intel", "MSFT": "Microsoft", "TSM": "TSMC"})
        self.assertEqual(len(net["edges"]), 5)                       # AAPL-TSM and AAPL-MSFT are stated twice each
        apple = next(n for n in net["nodes"] if n["id"] == "AAPL")
        self.assertEqual(apple["title"], "Apple (AAPL): nomina 2 società, è nominata da 3")
        self.assertIn("bilancio non letto", next(n for n in net["nodes"] if n["id"] == "AMD")["title"])
        words = " ".join(self.blocks(tab, "text")[0]["paragraphs"])
        self.assertIn("una società nomina come concorrente un'altra di cui si è letto il bilancio 2 volte, e la nomina è ricambiata 2 volte (100%)", words)
        # Intel and TSMC name Apple as a customer, and Apple names only TSMC as a supplier; Apple and Intel name TSMC, which names only Apple
        # the pair that confirms itself is one: Apple and TSMC, counted once
        self.assertIn("Succede per 1 coppia, su 2 clienti dichiarati e 2 fornitori dichiarati che depositano a loro volta un bilancio (una coppia conta", words)
        named = self.table(tab, "Le più nominate")["rows"]
        self.assertEqual([(r["kind"]["label"], r["company"], r["n"]) for r in named if r["kind"]["label"] == "fornitore"], [("fornitore", "TSMC", 2)])

    @R
    def test_the_network_is_computed_again_only_when_the_links_change(self):
        with self.run_r() as r:
            na2_daily.main()
            na2_daily.main()
            self.assertEqual(r.call_count, 1)
            self.upload("source,target,type\nWMT,MSFT,customer\n")
            na2_daily.main()
            self.assertEqual(r.call_count, 2)
        self.assertEqual(self.kpi(self.tab("na2", "rete"), "Società in rete"), "6")
        # an answer of R that cannot be read is not kept
        (config.work("na2") / "net" / "net_r.json").write_text("{broken")
        with self.run_r() as r:
            na2_daily.main()
            self.assertEqual(r.call_count, 1)

    def test_without_a_portfolio_the_linked_companies_are_shown_without_shares(self):
        with mock.patch.object(na2_net, "network", return_value=None):
            na2_daily.main()
        self.assertEqual(self.result("na2_daily")["message"], "7 legami tra 5 società; oggi 3 notizie su società con legami")
        tab = self.tab("na2", "notizie")
        assert_blocks(self, tab["blocks"])
        self.assertEqual([self.kpi(tab, k) for k in ("Su una società con legami", "Toccano il portafoglio solo per un legame", "Quota collegata più alta")], ["3", "n.d.", "n.d."])
        self.assertIn("Nessuna posizione con un valore", self.blocks(tab, "notice")[0]["text"])
        rows = self.table(tab, "Le notizie di oggi")["rows"]
        # the most recent first; for each, who is named by more statements first; no column of shares, and how many are linked
        self.assertEqual([(r["company"], r["linked"], [c["label"] for c in r["partners"]]) for r in rows], [
            ("Apple", 3, ["Microsoft · concorrente", "TSMC · fornitore", "Intel · fornitore"]),
            ("TSMC", 2, ["Apple · cliente", "Intel · cliente"]),
            ("Advanced Micro Devices", 1, ["Intel · concorrente"])])
        self.assertFalse({"direct", "indirect"} & set(rows[0]))
        self.assertEqual(rows[2]["_detail"][0]["label"], "Intel · concorrente")
        news = self.table(tab, "Le notizie di oggi")
        self.assertEqual([c["key"] for c in news["columns"] if not c.get("hide_mobile")], ["when", "title", "company", "linked"])
        week = self.table(tab, "Le società più nominate")
        self.assertEqual([c["key"] for c in week["columns"]], ["company", "day", "week", "links"])
        self.assertEqual((week["rows"][0]["company"], week["rows"][0]["links"]), ("Apple", 3))

    def test_a_file_adds_links_and_says_what_it_could_not_read(self):
        self.upload("source;target;type;note\nWMT;MSFT;customer;dal sito di Walmart\nAAPL;TSM;supplier;già nel bilancio\nWMT;;supplier;\n", name="miei.csv")
        self.upload("niente che si possa leggere\n", ident="f2", name="rotto.csv", when="2026-12-19T10:00:00Z")
        write_portfolio()
        with mock.patch.object(na2_net, "network", return_value=None):
            na2_daily.main()
        res = self.result("na2_daily")
        self.assertEqual(res["message"], "8 legami tra 6 società; oggi 4 notizie su società con legami, 1 tocca il portafoglio solo per un legame")
        self.assertIn("rotto.csv: nel file non c'è una riga di intestazione", res["warnings"][0])
        self.assertEqual(res["warnings"][1], "miei.csv: 1 riga scartata")
        tab = self.tab("na2", "legami")
        assert_blocks(self, tab["blocks"])
        self.assertEqual((self.kpi(tab, "Legami"), self.kpi(tab, "Aggiunti da file"), tab["inputs_version"]), ("8", "1", {"files": 2}))
        mine = next(r for r in self.table(tab, "I legami dichiarati")["rows"] if r["source"] == "Walmart")
        self.assertEqual((mine["kind"]["label"], mine["target"], mine["where"], mine["_detail"]),
                         ("cliente", "Microsoft", "file miei.csv", [{"label": "Nota", "text": "dal sito di Walmart"}]))
        files = self.table(tab, "I file caricati")["rows"]
        self.assertEqual([(f["file"], f["links"], f["problem"], f.get("_tone")) for f in files],
                         [("rotto.csv", 0, "nel file non c'è una riga di intestazione con le colonne source, target e type", "bad"), ("miei.csv", 2, "1 riga scartata", "warn")])
        # Walmart, which sells to Microsoft, is in the news: nobody of the two is held, so the news has no row
        self.assertEqual(len(self.table(self.tab("na2", "notizie"), "Le notizie di oggi")["rows"]), 3)

    @R
    def test_only_the_links_of_a_file(self):
        shutil.rmtree(config.work("na2"))
        self.upload("source,target,type,note\nAAPL,TSM,supplier,\nINTC,TSM,supplier,\nAAPL,MSFT,competitor,letto altrove\nNVDA,AMD,competitor,\n")
        write_portfolio()
        na2_daily.main()
        self.assertEqual(self.result("na2_daily")["message"], "4 legami tra 6 società; oggi 3 notizie su società con legami, nessuna tocca il portafoglio solo per un legame")
        tab = self.tab("na2", "legami")
        self.assertEqual((self.kpi(tab, "Bilanci letti"), tab["data_through"]), ("0", None))
        self.assertIn("I bilanci non sono ancora stati letti", self.blocks(tab, "notice")[0]["text"])
        rows = self.table(self.tab("na2", "notizie"), "Le notizie di oggi")["rows"]
        apple = next(r for r in rows if r["company"] == "Apple")
        self.assertEqual(apple["_detail"], [{"label": "TSMC · fornitore · 2,00%", "text": "Secondo il file legami.csv.", "href": None}])
        tab = self.tab("na2", "rete")
        assert_blocks(self, tab["blocks"])
        self.assertEqual((self.kpi(tab, "Società in rete"), self.kpi(tab, "Concorrenza ricambiata"), tab["data_through"]), ("6", "n.d.", None))

    def test_no_link_at_all(self):
        shutil.rmtree(config.work("na2"))
        na2_daily.main()
        res = self.result("na2_daily")
        self.assertEqual((res["message"], res["warnings"]), ("nessun legame: nessun bilancio letto e nessun file caricato", []))
        for name in ("legami", "notizie", "verifica", "rete"):
            assert_blocks(self, self.tab("na2", name)["blocks"])
        self.assertIn("Nessun legame ancora", self.blocks(self.tab("na2", "notizie"), "notice")[0]["text"])
        self.assertIn("Troppo pochi legami", self.blocks(self.tab("na2", "rete"), "notice")[0]["text"])
        self.assertEqual(self.kpi(self.tab("na2", "verifica"), "Legami giusti alla lettura"), "151 su 168")

    def test_without_the_news_the_links_are_shown_all_the_same(self):
        shutil.rmtree(config.work("feed"))
        with mock.patch.object(na2_net, "network", return_value=None):
            na2_daily.main()
        res = self.result("na2_daily")
        self.assertEqual(res["message"], "7 legami tra 5 società; notizie non lette")
        self.assertIn("archivio delle notizie non ancora letto", res["warnings"][0])
        self.assertIn("archivio delle notizie", self.blocks(self.tab("na2", "notizie"), "notice")[0]["text"])
        self.assertEqual(self.kpi(self.tab("na2", "legami"), "Legami"), "7")

    def test_when_r_fails_the_other_tabs_are_written_and_the_step_fails(self):
        with mock.patch.object(rscript.subprocess, "run", return_value=mock.Mock(returncode=1)):
            with self.assertRaisesRegex(StepError, r"calcolo della rete dei legami: lo script R è fallito \(codice 1\)"):
                na2_daily.main()
        self.assertEqual(self.kpi(self.tab("na2", "legami"), "Legami"), "7")
        self.assertTrue((config.DATA / "out" / "na2" / "tab-verifica.json").exists())
        self.assertFalse((config.DATA / "out" / "na2" / "tab-rete.json").exists())


# ------------------------------------------------------------------------------------------
# the test on prices
# ------------------------------------------------------------------------------------------
class Prices(World):
    """Three hundred sessions of the seven companies: noise, and ten large days of Apple that TSMC follows."""

    def setUp(self):
        super().setUp()
        na2_links.main()
        rng = np.random.default_rng(3)
        self.days = [str(self.today - timedelta(days=300 - i)) for i in range(301)]
        r = rng.normal(0, 0.01, (300, len(TICKERS)))
        col = {t: j for j, t in enumerate(TICKERS)}
        for t in range(10, 300, 29):
            shock = 0.08 * (1 if t % 2 else -1)
            r[t, col["AAPL"]] += shock
            r[t, col["TSM"]] += 0.5 * shock
        self.closes = {t: 100 * np.cumprod(np.concatenate([[1.0], 1 + r[:, j]])) for t, j in col.items()}
        self.asked: list[str] = []
        self.error = None

        self.downloads = 0

        def spark(symbols, span="6mo", max_age_hours=16.0):
            self.downloads += 1
            self.asked_span = span
            self.asked_symbols = list(symbols)
            found = {x: prices.Series(x, "yahoo", dates=list(self.days), close=list(self.closes[x]), adj=list(self.closes[x])) for x in symbols if x in self.closes}
            return found, {"asked": len(symbols), "found": len(found), "error": self.error}
        p = mock.patch.object(prices, "spark", side_effect=spark)
        p.start()
        self.addCleanup(p.stop)
        for name, value in (("MIN_COMPANIES", 5), ("MIN_DAYS", 100), ("MIN_PAIRS", 5)):
            q = mock.patch.object(S, name, value)
            q.start()
            self.addCleanup(q.stop)

    def test_the_step_writes_what_the_tab_shows(self):
        na2_study.main()
        res = self.result("na2_study")
        self.assertRegex(res["message"], r"^7 società, 300 sedute, \d+ giorni di forte movimento; \d+ righe su \d+ oltre il caso$")
        self.assertEqual((res["data_through"], res["warnings"]), (self.days[-1], []))
        self.assertEqual((self.asked_span, self.asked_symbols), ("2y", sorted(TICKERS)))
        study = read_json(config.work("na2") / "study.json", None)
        self.assertEqual((study["companies"], study["days"], study["from"], study["to"], study["asked"], study["without_prices"], study["left_out"], study["links"]),
                         (7, 300, self.days[1], self.days[-1], 7, 0, [], 7))
        # the numbers are the ones of the study on the same closes, links and sectors (its own tests say what they mean)
        days, tickers, e, left = S.panel({t: dict(zip(self.days, c)) for t, c in self.closes.items()})
        partners = {a: {b: links.roles(said) for b, said in others.items()} for a, others in links.partners(links.all_links()).items()}
        expected = S.study(e, tickers, partners, {"AAPL": "35", "MSFT": "73", "INTC": "36", "TSM": "36"})
        self.assertEqual(study["rows"], clean(expected["rows"], 6))
        self.assertEqual((study["events"], study["params"]), (expected["events"], expected["params"]))
        rows = {(r["kind"], r["lag"], r["null"]): r for r in study["rows"]}
        self.assertEqual(len(rows), 12)
        # Apple has two suppliers, TSMC and Intel: ten large days of Apple are at least twenty pairs
        same = rows[("supplier", 0, "any")]
        self.assertGreaterEqual(same["pairs"], 20)
        self.assertIsNotNone(same["pass"])
        self.assertEqual(rows[("supplier", 0, "sector")]["pairs"], 0)            # no sector here has three companies to draw from
        # the tab
        write_news()
        with mock.patch.object(na2_net, "network", return_value=None):
            na2_daily.main()
        tab = self.tab("na2", "verifica")
        assert_blocks(self, tab["blocks"])
        table = self.table(tab, "Quando una società si muove molto")
        self.assertEqual(len(table["rows"]), 12)
        first = next(r for r in table["rows"] if (r["kind"]["label"], r["horizon"], r["null"]) == ("fornitore", "stesso giorno", "qualunque società"))
        self.assertEqual((first["verdict"]["label"], first["pairs"]), ("oltre il caso" if same["pass"] else "come il caso", same["pairs"]))
        self.assertAlmostEqual(first["move"], 100 * same["mean"], places=3)
        self.assertAlmostEqual(first["random"], 100 * same["null_mean"], places=3)
        none = next(r for r in table["rows"] if (r["kind"]["label"], r["horizon"], r["null"]) == ("fornitore", "stesso giorno", "stesso settore"))
        self.assertEqual((none["verdict"], none["pairs"], none["move"], none["z"]), ({"label": "pochi casi", "tone": "muted"}, 0, None, None))
        self.assertIn("Chiusure giornaliere di 7 società quotate negli Stati Uniti", table["note"])
        self.assertEqual([b for b in self.blocks(tab, "notice") if "non è ancora stata eseguita" in b["text"]], [])

    def test_the_symbols_asked(self):
        got, note = na2_study.closes({"BRK.B": ("Berkshire Hathaway Inc",), "ENEL": ("ENEL",), "G": ("ASSICURAZIONI GENERALI",), "AAPL": ("Apple Inc",), "ZZZ": ("Nobody",)})
        self.assertEqual(self.asked_symbols, ["AAPL", "BRK-B", "ZZZ"])                 # the codes of Milan are not asked: G is another company in New York
        self.assertEqual((sorted(got), note["found"]), (["AAPL"], 1))
        self.assertEqual(len(got["AAPL"]), 301)

    def test_without_prices_the_step_fails_and_the_result_of_before_stays(self):
        na2_study.main()
        self.kept_since(days=7)                         # old enough to be made again
        before = read_json(config.work("na2") / "study.json", None)
        self.closes, self.error = {}, "Yahoo rifiuta le richieste (HTTP 429)"
        with self.assertRaisesRegex(StepError, "prezzi non disponibili: Yahoo rifiuta le richieste"):
            na2_study.main()
        self.assertEqual(read_json(config.work("na2") / "study.json", None), before)

    def test_too_few_companies_or_days(self):
        self.closes = {t: c for t, c in self.closes.items() if t in ("AAPL", "TSM", "MSFT")}
        with self.assertRaisesRegex(StepError, r"prezzi insufficienti per la prova: 3 società con una serie completa su 300 sedute \(ne servono 5 su 100\)"):
            na2_study.main()
        self.assertFalse((config.work("na2") / "study.json").exists())

    def test_a_company_with_a_still_price_is_left_out_and_said(self):
        self.closes["WMT"] = np.full(301, 50.0)
        na2_study.main()
        res = self.result("na2_study")
        self.assertRegex(res["message"], r"^6 società, 300 sedute")
        self.assertEqual(res["warnings"], ["1 società fuori dal confronto per serie incompleta o prezzo fermo: WMT"])
        self.assertEqual(read_json(config.work("na2") / "study.json", None)["left_out"], [{"ticker": "WMT", "why": "prezzo fermo nel 100% delle sedute"}])

    def test_without_links_there_is_nothing_to_test(self):
        shutil.rmtree(config.work("na2"))
        with self.assertRaisesRegex(Waiting, r"nessun legame su cui fare la prova: servono i bilanci .* o un file caricato nella scheda Legami \(il passo riparte ogni notte\)"):
            na2_study.main()
        self.assertEqual(self.downloads, 0)

    # --- the step starts every night: when it computes again and when it keeps what it has ---
    def kept_since(self, **ago) -> None:
        """The result on disk was made that long ago."""
        path = config.work("na2") / "study.json"
        body = read_json(path, None)
        body["generated"] = iso(now() - timedelta(**ago))
        path.write_text(json.dumps(body))

    def test_a_night_with_the_same_links_keeps_the_result_and_asks_no_price(self):
        na2_study.main()
        first, made = self.result("na2_study"), read_json(config.work("na2") / "study.json", None)
        self.assertEqual((self.downloads, len(made["basis"]), made["price_error"]), (1, 16, None))
        na2_study.main()
        again = self.result("na2_study")
        self.assertEqual(self.downloads, 1)                                         # nothing asked to the source of the prices
        self.assertEqual(read_json(config.work("na2") / "study.json", None), made)  # and the result is the one of before, with its date
        self.assertEqual(again["message"], f"{first['message']}; prova {il_day(made['generated'], 'di')}, non rifatta perché i legami sono gli stessi")
        self.assertEqual((again["data_through"], again["warnings"]), (first["data_through"], first["warnings"]))

    def test_a_kept_result_repeats_its_warnings(self):
        self.closes["WMT"] = np.full(301, 50.0)
        na2_study.main()
        na2_study.main()
        self.assertEqual((self.downloads, self.result("na2_study")["warnings"]), (1, ["1 società fuori dal confronto per serie incompleta o prezzo fermo: WMT"]))

    def test_the_prices_are_read_again_after_six_days(self):
        na2_study.main()
        self.kept_since(days=5, hours=23)
        na2_study.main()
        self.assertEqual(self.downloads, 1)
        self.kept_since(days=6, minutes=1)
        na2_study.main()
        self.assertEqual(self.downloads, 2)
        self.assertNotIn("non rifatta", self.result("na2_study")["message"])
        self.assertLess(now() - parse_ts(read_json(config.work("na2") / "study.json", None)["generated"]), timedelta(minutes=5))
        self.kept_since(hours=-2)                                                   # a date ahead of the clock is not trusted
        na2_study.main()
        self.assertEqual(self.downloads, 3)

    def test_the_links_of_an_uploaded_file_enter_the_test_at_the_next_run(self):
        na2_study.main()
        before = read_json(config.work("na2") / "study.json", None)
        self.upload("source,target,type\nMSFT,WMT,customer\n")
        # until the step runs the tab says that the test is older than the links
        write_news()
        with mock.patch.object(na2_net, "network", return_value=None):
            na2_daily.main()
        behind = [b["text"] for b in self.blocks(self.tab("na2", "verifica"), "notice") if "dopo la prova sui prezzi" in b["text"]]
        self.assertEqual(behind, ["I legami, o le società dell'elenco, sono cambiati dopo la prova sui prezzi qui sotto: il passo «Legami e prezzi (Yahoo)» "
                                  "la rifà nella notte."])
        na2_study.main()
        after = read_json(config.work("na2") / "study.json", None)
        self.assertEqual((self.downloads, after["links"]), (2, before["links"] + 1))
        self.assertNotEqual(after["basis"], before["basis"])
        self.assertNotIn("non rifatta", self.result("na2_study")["message"])
        with mock.patch.object(na2_net, "network", return_value=None):
            na2_daily.main()
        tab = self.tab("na2", "verifica")
        self.assertEqual([b for b in self.blocks(tab, "notice") if "dopo la prova sui prezzi" in b["text"]], [])
        self.assertIn(f"I legami sono quelli noti {il_day(after['generated'], 'a')}, dai bilanci letti e dai file caricati", self.table(tab, "Quando una società si muove molto")["note"])

    def test_a_file_that_adds_no_link_changes_nothing(self):
        na2_study.main()
        known = links.all_links()[0]
        self.upload(f"source,target,type\n{known['source']},{known['target']},{known['kind']}\n")      # a link a report already states
        self.upload("Bezeichnung;ISIN;Gewichtung\nSAP SE;DE0007164600;60,0 %\n", purpose="na1_holdings", ident="f2", name="fondo.csv")   # a file of NA 1
        na2_study.main()
        self.assertEqual(self.downloads, 1)
        self.assertIn("non rifatta", self.result("na2_study")["message"])

    def test_a_result_on_part_of_the_prices_is_made_again_the_night_after(self):
        self.error = "Yahoo rifiuta le richieste (HTTP 429)"
        na2_study.main()
        self.assertEqual(self.result("na2_study")["warnings"], ["prezzi letti solo in parte: Yahoo rifiuta le richieste (HTTP 429)"])
        self.error = None
        na2_study.main()
        self.assertEqual((self.downloads, self.result("na2_study")["warnings"]), (2, []))
        self.assertNotIn("non rifatta", self.result("na2_study")["message"])

    def test_a_result_of_another_design_or_damaged_is_made_again(self):
        na2_study.main()
        with mock.patch.object(S, "THRESHOLD", 2.5):                                 # another threshold: another test
            na2_study.main()
        self.assertEqual(self.downloads, 2)
        with mock.patch.object(na2_study, "FORM", na2_study.FORM + 1):               # the result is written in another way
            na2_study.main()
        self.assertEqual(self.downloads, 3)
        (config.work("na2") / "study.json").write_text("{ not json")
        na2_study.main()
        self.assertEqual(self.downloads, 4)
        self.assertEqual(len(read_json(config.work("na2") / "study.json", None)["rows"]), 12)
        whole = read_json(config.work("na2") / "study.json", None)
        for n, cut in enumerate(({"rows": None}, {"rows": [{"kind": "customer"}]}, {"events": None}, {"left_out": [{}]}), 5):   # a result with a piece missing
            (config.work("na2") / "study.json").write_text(json.dumps(dict(whole, **cut)))
            na2_study.main()
            self.assertEqual(self.downloads, n, cut)

    def test_the_fingerprint_reads_the_links_not_their_order(self):
        every = links.all_links()
        sector = {"AAPL": "35", "MSFT": "73"}
        a = na2_study.basis(self.universe, every, sector)
        self.assertEqual(a, na2_study.basis(dict(reversed(list(self.universe.items()))), list(reversed(every)), dict(reversed(list(sector.items())))))
        self.assertNotEqual(a, na2_study.basis(self.universe, every[1:], sector))
        self.assertNotEqual(a, na2_study.basis(self.universe, every, dict(sector, MSFT="36")))
        self.assertNotEqual(a, na2_study.basis({t: n for t, n in self.universe.items() if t != "WMT"}, every, sector))
        flipped = [dict(every[0], source=every[0]["target"], target=every[0]["source"])] + every[1:]
        self.assertNotEqual(a, na2_study.basis(self.universe, flipped, sector))
        # what a link carries besides who, whom and what (the sentence, the date of the report) does not make another test
        self.assertEqual(a, na2_study.basis(self.universe, [dict(x, sentence="altro", filed="2020-01-01") for x in every], sector))


def day_of(text: str):
    from datetime import date
    return date.fromisoformat(text)


if __name__ == "__main__":
    unittest.main()
