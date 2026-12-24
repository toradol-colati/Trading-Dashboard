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
"""
import json
import shutil
import unittest
from datetime import timedelta
from unittest import mock

from tests.support import DataCase, assert_blocks
from tests.test_edgar import submissions
from xn import config, edgar, http, links, na2, sec
from xn.sec import SecError
from xn.steps import na2_links
from xn.util import StepError, now, read_json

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

        def get(url, name, max_age_hours=0.0):
            self.asked.append(url)
            if self.down:
                raise SecError("la SEC non risponde (HTTP 0)")
            if url not in self.pages:
                raise SecError(f"la SEC non ha il documento richiesto ({url.rsplit('/', 2)[-2]})")
            return self.pages[url]
        self.patches = [mock.patch.object(sec, "_get", side_effect=get), mock.patch.object(na2, "universe", return_value=self.universe),
                        mock.patch.object(http, "fetch", side_effect=AssertionError("nessuna richiesta vera nei test"))]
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
        self.assertIn("SEC_USER_AGENT", contact)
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

        def get(url, name, max_age_hours=0.0):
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

    @R
    def test_the_whole_step(self):
        na2_links.main()
        res = self.result("na2_links")
        self.assertEqual(res["message"], "4 bilanci letti (4 nuovi), 7 legami: 2 clienti, 2 fornitori, 3 concorrenti")
        self.assertEqual(res["data_through"], str(self.today - timedelta(days=30)))
        self.assertEqual(len(res["warnings"]), 1)
        self.assertIn("AMD", res["warnings"][0])
        summary = read_json(config.work("na2") / "summary.json", None)
        self.assertEqual(summary["counts"], {"universe": 7, "reports": 4, "new": 4, "links": 7, "from_files": 0, "customer": 2, "supplier": 2, "competitor": 3})
        self.assertEqual((summary["contact"], summary["pending"], summary["signature"], len(summary["companies"])), (None, 0, self.sign, 7))
        tab = self.tab("na2", "rete")
        assert_blocks(self, tab["blocks"])
        self.assertEqual(tab["data_through"], str(self.today - timedelta(days=30)))
        self.assertEqual((self.kpi(tab, "Società in rete"), self.kpi(tab, "Legami"), self.kpi(tab, "Concorrenza ricambiata")), ("5", "7", "100%"))
        net = self.blocks(tab, "network")[0]
        self.assertEqual({n["id"]: n["label"] for n in net["nodes"]}, {"AAPL": "Apple", "AMD": "Advanced Micro Devices", "INTC": "Intel", "MSFT": "Microsoft", "TSM": "TSMC"})
        self.assertEqual(len(net["edges"]), 5)                       # AAPL-TSM and AAPL-MSFT are stated twice each
        apple = next(n for n in net["nodes"] if n["id"] == "AAPL")
        self.assertEqual(apple["title"], "Apple (AAPL): nomina 2 società, è nominata da 3")
        self.assertIn("bilancio non letto", next(n for n in net["nodes"] if n["id"] == "AMD")["title"])
        words = " ".join(self.blocks(tab, "text")[0]["paragraphs"])
        self.assertIn("delle 2 volte in cui una società nomina come concorrente un'altra di cui si è letto il bilancio, 2 sono ricambiate (100%)", words)
        # Intel and TSMC name Apple as a customer, and Apple names only TSMC as a supplier; Apple and Intel name TSMC, which names only Apple
        self.assertIn("fornitori sono 1 su 2; tra i fornitori dichiarati, quelli che lo nominano tra i propri clienti sono 1 su 2.", words)
        named = self.table(tab, "Le più nominate")["rows"]
        self.assertEqual([(r["kind"]["label"], r["company"], r["n"]) for r in named if r["kind"]["label"] == "fornitore"], [("fornitore", "TSMC", 2)])
        # a second run a moment later reads nothing new and says so
        na2_links.main()
        self.assertEqual(self.result("na2_links")["message"], "4 bilanci letti, 7 legami: 2 clienti, 2 fornitori, 3 concorrenti")

    @R
    def test_only_the_links_of_a_file(self):
        config.SEC_USER_AGENT = ""
        self.patches[0].stop()
        try:
            self.upload("source,target,type\nAAPL,TSM,supplier\nINTC,TSM,supplier\nAAPL,MSFT,competitor\nNVDA,AMD,competitor\n")
            na2_links.main()
        finally:
            self.patches[0].start()
        res = self.result("na2_links")
        self.assertEqual(res["message"], "0 bilanci letti, 4 legami: 0 clienti, 2 fornitori, 2 concorrenti")
        self.assertIn("SEC_USER_AGENT", res["warnings"][0])
        self.assertIn("nessun bilancio nuovo letto", res["warnings"][0])
        tab = self.tab("na2", "rete")
        assert_blocks(self, tab["blocks"])
        self.assertEqual((self.kpi(tab, "Società in rete"), self.kpi(tab, "Concorrenza ricambiata")), ("6", "n.d."))
        self.assertEqual(tab["data_through"], None)

    def test_no_link_at_all_is_a_failure_that_says_why(self):
        config.SEC_USER_AGENT = ""
        self.patches[0].stop()
        try:
            with self.assertRaisesRegex(StepError, "SEC_USER_AGENT"):
                na2_links.main()
        finally:
            self.patches[0].start()
        summary = read_json(config.work("na2") / "summary.json", None)
        self.assertEqual((summary["counts"]["links"], summary["counts"]["reports"]), (0, 0))
        self.assertIn("SEC_USER_AGENT", summary["contact"])

    def test_sectors_are_the_major_groups_of_the_sic(self):
        stored = {"A": {"sic": "3674", "sector": "SEMICONDUCTORS & RELATED DEVICES"}, "B": {"sic": "3571", "sector": "Electronic Computers"},
                  "C": {"sic": "100", "sector": "Agricultural Production-Crops"}, "D": {"sic": "", "sector": ""}, "E": {"sic": "9995", "sector": "Non-Operating Establishments"},
                  "F": {"sic": "36x4"}}
        code, label = na2_links.sectors(stored)
        self.assertEqual(code, {"A": "36", "B": "35", "C": "01", "E": "99"})
        self.assertEqual(label, {"36": "Elettronica e apparecchi elettrici", "35": "Macchinari e computer", "01": "Coltivazioni", "99": "Non classificata"})
        # a group that the table does not know keeps the words of the SEC
        with mock.patch.object(edgar, "sic_groups", return_value={}):
            self.assertEqual(na2_links.sectors(stored)[1]["36"], "Semiconductors & Related Devices")
        groups = edgar.sic_groups()
        self.assertTrue(all(len(c) == 2 and c.isdigit() and name for c, name in groups.items()))
        self.assertEqual(list(groups), sorted(groups))

    def test_the_signature_follows_names_and_rules(self):
        other = dict(self.universe, AAPL=self.universe["AAPL"] + ("Mela",))
        self.assertNotEqual(na2_links.signature(other), self.sign)
        self.assertEqual(na2_links.signature(dict(reversed(list(self.universe.items())))), self.sign)
        self.assertEqual(na2_links.age_days("2026-01-01", day_of("2026-01-31")), 30)
        self.assertGreater(na2_links.age_days(None, self.today), 10 ** 5)


def day_of(text: str):
    from datetime import date
    return date.fromisoformat(text)


if __name__ == "__main__":
    unittest.main()
