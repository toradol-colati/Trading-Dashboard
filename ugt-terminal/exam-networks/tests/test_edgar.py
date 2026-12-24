"""Annual reports from EDGAR: the list of the filings of a company, the choice of the report, its text."""
import json
import unittest
from unittest import mock

from tests.support import DataCase
from xn import edgar, na2, names, sec
from xn.sec import SecError

PAGE = """<html><head><title>acme-20261231</title><style>p {margin: 0}</style></head><body>
<div style="display:none"><ix:header><ix:hidden><ix:nonNumeric name="dei:EntityRegistrantName">Acme Corp hidden</ix:nonNumeric></ix:hidden></ix:header></div>
<p style="font-weight:bold">Item 1. Business</p>
<p>We design tools.&#160;Sales to <ix:nonNumeric name="x">Walmart Inc.</ix:nonNumeric> were 12% of net sales,<br>
and we rely on Taiwan Semiconductor Manufacturing Company Limited to make our chips.</p>
<ul><li>Our competitors include Caterpillar &amp; others.</li><li>Second item&#8217;s text</li></ul>
<table><tr><td>Customer</td><td>2026</td></tr><tr><td>Walmart</td><td>12%</td></tr></table>
<script>var hidden = "Intel";</script>
<div>Soft&shy;ware and zero&#8203;width.</div>
</body></html>"""


def submissions(rows: list[tuple], files: list[dict] | None = None, name: str = "ACME CORP") -> bytes:
    """The list of the filings of a company as data.sec.gov writes it. rows: (form, accession, filed, period, document)."""
    recent = {"accessionNumber": [r[1] for r in rows], "filingDate": [r[2] for r in rows], "reportDate": [r[3] for r in rows],
              "form": [r[0] for r in rows], "primaryDocument": [r[4] for r in rows]}
    return json.dumps({"cik": "1234", "name": name, "sic": "3559", "sicDescription": "Special Industry Machinery", "tickers": ["ACME"],
                       "filings": {"recent": recent, "files": files or []}}).encode()


class Text(unittest.TestCase):
    def test_blocks_become_paragraphs_and_what_the_page_hides_is_left_out(self):
        text = edgar.html_text(PAGE)
        self.assertEqual(text.split("\n\n"), [
            "Item 1. Business",
            "We design tools. Sales to Walmart Inc. were 12% of net sales,\nand we rely on Taiwan Semiconductor Manufacturing Company Limited to make our chips.",
            "Our competitors include Caterpillar & others.", "Second item\u2019s text", "Customer 2026", "Walmart 12%", "Software and zerowidth."])
        for hidden in ("hidden", "Intel", "margin", "acme-20261231"):
            self.assertNotIn(hidden, text)

    def test_the_rules_read_the_text(self):
        matcher = names.Matcher({"WMT": ["Walmart Inc"], "TSM": ["Taiwan Semiconductor Manufacturing Co Ltd", "TSMC"], "CAT": ["Caterpillar Inc", "Caterpillar"]})
        links = sorted((link.target, link.kind) for link in na2.links_of(edgar.html_text(PAGE), "ACME", matcher))
        self.assertEqual(links, [("CAT", "competitor"), ("TSM", "supplier"), ("WMT", "customer")])

    def test_an_old_page_not_in_utf8(self):
        self.assertEqual(edgar.html_text(b"<P>Caf\xe9 \x93quoted\x94</P>"), "Caf\u00e9 \u201cquoted\u201d")
        self.assertEqual(edgar.html_text("<pre>ITEM 1.\n\nBusiness\nof the year</pre><p>a\nb</p>"), "ITEM 1.\n\nBusiness\nof the year\n\na b")
        self.assertEqual(edgar.html_text(b""), "")

    def test_typographic_hyphens_become_the_plain_one(self):
        self.assertEqual(edgar.html_text("<p>Coca&#8209;Cola, Rolls\u2010Royce and a 2019\u20132020 range</p>"),
                         "Coca-Cola, Rolls-Royce and a 2019\u20132020 range")
        matcher = names.Matcher({"KO": ["Coca-Cola Co"], "PEP": ["PepsiCo Inc"], "KDP": ["Keurig Dr Pepper Inc"]})
        page = "<p>Our competitors include PepsiCo, Inc., The Coca&#8209;Cola Company and Keurig Dr Pepper Inc.</p>"
        links = sorted((link.target, link.kind) for link in na2.links_of(edgar.html_text(page), "ACME", matcher))
        self.assertEqual(links, [("KDP", "competitor"), ("KO", "competitor"), ("PEP", "competitor")])


class Lists(DataCase):
    def fake(self, pages: dict[str, bytes]):
        self.asked: list[str] = []

        def get(url, name, max_age_hours=0.0, valid=None):
            self.asked.append(url)
            if url not in pages:
                raise SecError(f"la SEC non ha il documento richiesto ({url})")
            return pages[url]
        return mock.patch.object(sec, "_get", side_effect=get)

    def test_tickers(self):
        body = json.dumps({"0": {"cik_str": 320193, "ticker": "AAPL", "title": "Apple Inc."}, "1": {"cik_str": 1067983, "ticker": "BRK-B", "title": "BERKSHIRE"}}).encode()
        with self.fake({sec.TICKERS: body}):
            self.assertEqual(edgar.ciks(), {"AAPL": 320193, "BRK-B": 1067983})
        self.assertEqual(edgar.sec_ticker(" brk.b "), "BRK-B")
        with self.fake({sec.TICKERS: b'{"0": {"ticker": "AAPL"}}'}), self.assertRaises(SecError):
            edgar.ciks()

    def test_the_most_recent_report_not_its_amendment(self):
        rows = [("8-K", "0001234-27-000009", "2027-03-01", "2027-02-27", "a8k.htm"), ("10-K/A", "0001234-27-000007", "2027-02-20", "2026-12-31", "amend.htm"),
                ("10-K", "0001234-27-000005", "2027-02-10", "2026-12-31", "acme-20261231.htm"), ("10-K", "0001234-26-000004", "2026-02-11", "2025-12-31", "acme-20251231.htm")]
        with self.fake({edgar.SUBMISSIONS.format(cik=1234): submissions(rows)}):
            got = edgar.annual(1234)
        self.assertEqual(got, {"cik": 1234, "name": "ACME CORP", "sic": "3559", "sector": "Special Industry Machinery", "form": "10-K",
                               "accession": "0001234-27-000005", "filed": "2027-02-10", "period": "2026-12-31",
                               "url": "https://www.sec.gov/Archives/edgar/data/1234/000123427000005/acme-20261231.htm"})

    def test_a_foreign_company_and_one_without_reports(self):
        with self.fake({edgar.SUBMISSIONS.format(cik=1234): submissions([("6-K", "0001234-27-000002", "2027-01-05", "", "six.htm"),
                                                                           ("20-F", "0001234-26-000001", "2026-04-01", "2025-12-31", "annual.htm")])}):
            self.assertEqual(edgar.annual(1234)["form"], "20-F")
        with self.fake({edgar.SUBMISSIONS.format(cik=1234): submissions([("F-6", "0001234-20-000001", "2020-04-01", "", "f6.htm")])}):
            self.assertIsNone(edgar.annual(1234))
        # a number of filing that is not a number is not used in an address or in a file name
        with self.fake({edgar.SUBMISSIONS.format(cik=1234): submissions([("10-K", "../../../x", "2027-02-10", "2026-12-31", "a.htm")])}):
            self.assertIsNone(edgar.annual(1234))
        # a report filed on paper has no page to read
        with self.fake({edgar.SUBMISSIONS.format(cik=1234): submissions([("10-K", "0001234-99-000001", "1999-03-01", "1998-12-31", "")])}):
            self.assertIsNone(edgar.annual(1234))

    def test_who_files_thousands_of_documents_has_its_report_some_pages_back(self):
        recent = [("424B2", f"0001234-27-{n:06d}", "2027-03-01", "", "p.htm") for n in range(5)]
        files = [{"name": "CIK0000001234-submissions-001.json", "filingCount": 2}, {"name": "CIK0000001234-submissions-002.json", "filingCount": 2}]
        page1 = json.dumps({"accessionNumber": ["0001234-27-000100"], "filingDate": ["2027-02-25"], "reportDate": [""], "form": ["424B2"], "primaryDocument": ["p.htm"]}).encode()
        page2 = json.dumps({"accessionNumber": ["0001234-27-000050"], "filingDate": ["2027-02-15"], "reportDate": ["2026-12-31"], "form": ["10-K"],
                            "primaryDocument": ["bank-20261231.htm"]}).encode()
        pages = {edgar.SUBMISSIONS.format(cik=1234): submissions(recent, files), edgar.PAGE.format(name=files[0]["name"]): page1,
                 edgar.PAGE.format(name=files[1]["name"]): page2}
        with self.fake(pages):
            got = edgar.annual(1234)
        self.assertEqual((got["accession"], got["filed"]), ("0001234-27-000050", "2027-02-15"))
        self.assertEqual(len(self.asked), 3)
        # the name of a page comes from the SEC: one that is not a page of the list is refused, not asked for
        bad = submissions(recent, [{"name": "../../etc/passwd"}])
        with self.fake({edgar.SUBMISSIONS.format(cik=1234): bad}), self.assertRaises(SecError):
            edgar.annual(1234)
        self.assertEqual(len(self.asked), 1)

    def test_a_list_in_another_format_is_an_error_not_an_empty_answer(self):
        for body in (b"[]", b"not json", json.dumps({"filings": {"recent": {"accessionNumber": ["1"], "form": []}}}).encode()):
            with self.fake({edgar.SUBMISSIONS.format(cik=1234): body}), self.assertRaises(SecError):
                edgar.annual(1234)

    def test_the_text_is_read_once_and_kept(self):
        filing = {"cik": 1234, "accession": "0001234-27-000005", "url": "https://www.sec.gov/Archives/edgar/data/1234/000123427000005/acme-20261231.htm"}
        with self.fake({filing["url"]: PAGE.encode()}), mock.patch.object(edgar, "MIN_REPORT_CHARS", 0):
            first = edgar.text(filing)
            second = edgar.text(filing)
        self.assertEqual(first, second)
        self.assertIn("Sales to Walmart Inc.", first)
        self.assertEqual(len(self.asked), 1)
        # a broken copy on disk is read again from the SEC
        edgar._path(filing).write_bytes(b"not gzip")
        with self.fake({filing["url"]: PAGE.encode()}), mock.patch.object(edgar, "MIN_REPORT_CHARS", 0):
            self.assertEqual(edgar.text(filing), first)
        self.assertEqual(len(self.asked), 1)

    def test_a_page_served_in_place_of_the_report_is_not_kept(self):
        filing = {"cik": 1234, "accession": "0001234-27-000005", "url": "https://www.sec.gov/Archives/edgar/data/1234/000123427000005/acme-20261231.htm"}
        sorry = b"<html><body><h1>Request Rate Threshold Exceeded</h1><p>Please come back later.</p></body></html>"
        with self.fake({filing["url"]: sorry}):
            with self.assertRaisesRegex(SecError, "non è un bilancio"):
                edgar.text(filing)
            self.assertFalse(edgar.on_disk(filing))
            with self.assertRaises(SecError):
                edgar.text(filing)
        self.assertEqual(len(self.asked), 2)                         # asked again: nothing was kept
        long = ("<html><body>" + "<p>Our competitors include Caterpillar and many others in every market we serve.</p>" * 80 + "</body></html>").encode()
        with self.fake({filing["url"]: long}):
            self.assertGreater(len(edgar.text(filing)), edgar.MIN_REPORT_CHARS)
        self.assertTrue(edgar.on_disk(filing))


if __name__ == "__main__":
    unittest.main()
