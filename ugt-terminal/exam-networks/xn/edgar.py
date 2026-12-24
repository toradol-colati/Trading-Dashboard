"""SEC EDGAR: the annual report of a listed company (form 10-K; 20-F for a foreign company).

Route: ticker -> registrant (CIK), from the list published by the SEC; CIK -> list of its filings
(data.sec.gov/submissions); the most recent annual report -> its main document, a page of HTML that is
turned into text here. Amended reports (10-K/A) are skipped: most of them only add the part on directors.
Every request declares the contact asked by the SEC (xn.http.sec_headers): without it this module stops
with a message. A report never changes once filed, so its text is kept on disk for good; the lists are
read again after six days, and not at all for a company whose last report is less than ten months old.

The whole main document is read, not only the items on which the rules were measured (business, risk
factors, management discussion, financial statements): where the financial statements stand, inside their
item or at the end of the document, changes from one company to the other, and what the other items add
is short (the exhibits are separate documents and are not read).
"""
from __future__ import annotations

import csv
import gzip
import json
import re
from functools import lru_cache
from html.parser import HTMLParser
from pathlib import Path

from . import config, sec
from .http import is_json
from .sec import SecError
from .util import write_bytes_atomic

SUBMISSIONS = "https://data.sec.gov/submissions/CIK{cik:010d}.json"
PAGE = "https://data.sec.gov/submissions/{name}"
ARCHIVE = "https://www.sec.gov/Archives/edgar/data/{cik}/{folder}/{doc}"
ANNUAL = ("10-K", "10-K405", "10-KT", "20-F")      # 40-F (Canada) is a cover: the report is among its exhibits
LIST_HOURS = 6 * 24.0
GROUPS = Path(__file__).resolve().parent / "data" / "sic_groups.csv"
MAX_PAGES = 15                # older pages of the list read to find the report of who files thousands of documents a year
MIN_REPORT_CHARS = 5000       # an annual report has hundreds of thousands of characters; a page of apologies a few hundred
_PAGE_NAME = re.compile(r"CIK\d{10}-submissions-\d{3}\.json")
_DOC_NAME = re.compile(r"[\w.\-]+\.html?", re.I)


# ------------------------------------------------------------------------------------------
# who files
# ------------------------------------------------------------------------------------------
@lru_cache(maxsize=1)
def sic_groups() -> dict[str, str]:
    """Major group of the SIC, the first two digits of the code the SEC gives to who files -> its name."""
    with open(GROUPS, encoding="utf-8", newline="") as f:
        return {r["code"]: r["label"] for r in csv.DictReader(f)}


def sec_ticker(ticker: str) -> str:
    """The ticker as the SEC writes it: the class of a share after a dash (BRK.B -> BRK-B)."""
    return ticker.strip().upper().replace(".", "-").replace("/", "-")


def ciks() -> dict[str, int]:
    """Ticker (as the SEC writes it) -> CIK, for every company with a listed security."""
    body = sec._json(sec.TICKERS, "tickers.json", sec.is_company_list)
    try:
        return {str(row["ticker"]).upper(): int(row["cik_str"]) for row in body.values()}
    except (KeyError, ValueError, TypeError, AttributeError):
        raise SecError("elenco delle società della SEC in un formato inatteso") from None


# ------------------------------------------------------------------------------------------
# which report
# ------------------------------------------------------------------------------------------
def _rows(block) -> list[dict]:
    """The filings of one page of the list of a company, one row each."""
    if isinstance(block, dict) and "accessionNumber" not in block:
        block = (block.get("filings") or {}).get("recent") or block
    try:
        n = len(block["accessionNumber"])
        period = block.get("reportDate") or [""] * n
        doc = block.get("primaryDocument") or [""] * n
        return [{"form": str(block["form"][i]).upper(), "accession": str(block["accessionNumber"][i]), "filed": str(block["filingDate"][i])[:10],
                 "period": str(period[i] or "")[:10], "doc": str(doc[i] or "")} for i in range(n)]
    except (KeyError, TypeError, IndexError):
        raise SecError("elenco dei documenti di una società in un formato inatteso") from None


_ACCESSION = re.compile(r"\d[\d-]{0,24}")          # the number of a filing becomes part of an address and of a file name


def _latest(rows: list[dict]) -> dict | None:
    hits = [r for r in rows if r["form"] in ANNUAL and r["doc"] and _ACCESSION.fullmatch(r["accession"])]
    return max(hits, key=lambda r: (r["filed"], r["accession"])) if hits else None


def _list(url: str, name: str) -> dict:
    try:
        body = json.loads(sec._get(url, name, LIST_HOURS, valid=is_json))
    except ValueError:
        raise SecError(f"elenco della SEC illeggibile ({name})") from None
    if not isinstance(body, dict):
        raise SecError(f"elenco della SEC in un formato inatteso ({name})")
    return body


def annual(cik: int) -> dict | None:
    """The most recent annual report of a company: {cik, name, sic, sector, form, accession, filed, period,
    url}. None when the company has none among its filings (a foreign company that only sponsors
    certificates of its shares, a company that left the market)."""
    body = _list(SUBMISSIONS.format(cik=int(cik)), f"submissions-{int(cik):010d}.json")
    filings = body.get("filings") if isinstance(body.get("filings"), dict) else {}
    hit = _latest(_rows(filings.get("recent") or {"accessionNumber": [], "form": [], "filingDate": []}))
    if hit is None:
        # a bank that files thousands of prospectuses a year: its report is some pages back in the list
        for page in (filings.get("files") or [])[:MAX_PAGES]:
            name = str((page or {}).get("name") or "")
            if not _PAGE_NAME.fullmatch(name):
                raise SecError("elenco dei documenti di una società in un formato inatteso")
            hit = _latest(_rows(_list(PAGE.format(name=name), name)))
            if hit:
                break
    if hit is None:
        return None
    if not _DOC_NAME.fullmatch(hit["doc"]):
        return None                                   # a report on paper, or a document that is not a page
    return {"cik": int(cik), "name": str(body.get("name") or ""), "sic": str(body.get("sic") or ""),
            "sector": str(body.get("sicDescription") or ""), "form": hit["form"], "accession": hit["accession"], "filed": hit["filed"],
            "period": hit["period"], "url": ARCHIVE.format(cik=int(cik), folder=hit["accession"].replace("-", ""), doc=hit["doc"])}


# ------------------------------------------------------------------------------------------
# the text of a report
# ------------------------------------------------------------------------------------------
_SPACE = re.compile(r"\s+")


class _Text(HTMLParser):
    """The words of a page, a blank line between two blocks (paragraphs, rows of a table, items of a list).
    The line breaks of the source are spaces, as a browser reads them, except inside <pre>. What the page
    hides for the machines that read its figures (the header of inline XBRL) is left out."""
    BLOCK = frozenset("p div tr li ul ol table h1 h2 h3 h4 h5 h6 hr section article blockquote pre center dd dt caption".split())
    SKIP = frozenset("script style title ix:header".split())

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.skip = 0
        self.pre = 0

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skip += 1
        elif not self.skip:
            self.pre += tag == "pre"
            self.parts.append("\n\n" if tag in self.BLOCK else "\n" if tag == "br" else " " if tag in ("td", "th") else "")

    def handle_startendtag(self, tag, attrs):
        if not self.skip and tag not in self.SKIP:
            self.parts.append("\n\n" if tag in self.BLOCK else "\n" if tag == "br" else "")

    def handle_endtag(self, tag):
        if tag in self.SKIP:
            self.skip = max(0, self.skip - 1)
        elif not self.skip and tag in self.BLOCK:
            self.pre = max(0, self.pre - (tag == "pre"))
            self.parts.append("\n\n")

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data if self.pre else _SPACE.sub(" ", data))


# Characters that do not print are dropped; the two typographic hyphens become the plain one, so that a name
# is read the same however the page writes it ("Coca\u2011Cola" as "Coca-Cola").
_CLEAN = {**dict.fromkeys(map(ord, "\u00ad\u200b\u200c\u200d\ufeff")), 0x2010: "-", 0x2011: "-"}


def html_text(page: bytes | str) -> str:
    """The text of the main document of a report."""
    if isinstance(page, bytes):
        try:
            page = page.decode("utf-8")
        except UnicodeDecodeError:
            page = page.decode("cp1252", "replace")
    p = _Text()
    p.feed(page)
    p.close()
    text = "".join(p.parts).translate(_CLEAN).replace("\u00a0", " ")
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    text = re.sub(r" ?\n ?", "\n", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def _path(filing: dict):
    folder = config.cache("sec") / "annual"
    folder.mkdir(parents=True, exist_ok=True)
    return folder / f"{int(filing['cik'])}-{filing['accession']}.txt.gz"


def on_disk(filing: dict) -> bool:
    return _path(filing).is_file()


def text(filing: dict) -> str:
    """The text of a report, read from the SEC the first time and kept on disk."""
    path = _path(filing)
    try:
        return gzip.decompress(path.read_bytes()).decode("utf-8")
    except FileNotFoundError:
        pass
    except (OSError, EOFError, UnicodeDecodeError):
        path.unlink(missing_ok=True)                  # a broken copy: read again
    body = html_text(sec._get(filing["url"], None))
    if len(body) < MIN_REPORT_CHARS:
        # a page of apologies served in place of the document: not kept, so that it is asked again
        raise SecError(f"il documento ricevuto dalla SEC ha solo {len(body)} caratteri: non è un bilancio")
    write_bytes_atomic(path, gzip.compress(body.encode("utf-8"), 6))
    return body
