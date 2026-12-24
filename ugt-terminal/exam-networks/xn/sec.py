"""SEC EDGAR: the portfolio reports of the funds (form N-PORT).

A fund registered in the United States reports every holding of its portfolio to the SEC each month; the
report of the last month of each quarter becomes public sixty days after the end of the quarter. A report
gives, for every security, the issuer (name and LEI), the identifiers (CUSIP, ISIN), the number of shares,
the value in dollars and the share of the net assets of the fund.

Route: ticker of the fund -> registrant (CIK) and series, from the lists published by the SEC; series ->
list of its N-PORT filings; filing -> primary_doc.xml. Every request declares the contact asked by the SEC
(xn.http.sec_headers): without it this module stops with a message. A report never changes once filed, so
it is kept on disk for good, as read (the file of the SEC for a world fund weighs thirty megabytes, what is
read from it a few hundred kilobytes); the lists are read again after a day.
"""
from __future__ import annotations

import gzip
import io
import itertools
import json
import re
from dataclasses import asdict, dataclass, field, fields
from datetime import datetime
from xml.etree import ElementTree

from . import config
from . import http as _http
from .http import HttpError, cached, sec_headers
from .na1 import Composition, Holding
from .util import UTC, StepError, day, log, read_kept, write_bytes_atomic, write_json

MF_TICKERS = "https://www.sec.gov/files/company_tickers_mf.json"
TICKERS = "https://www.sec.gov/files/company_tickers.json"
BROWSE = "https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK={id}&type=NPORT-P&dateb=&owner=include&count={count}&output=atom"
DOCUMENT = "https://www.sec.gov/Archives/edgar/data/{cik}/{folder}/primary_doc.xml"
PAGE_SIZES = (10, 20, 40, 80, 100)        # lengths of the list of filings that the page of the SEC offers
EQUITY_CATEGORIES = {"EC", "EP"}          # common and preferred shares
FUND_ISSUERS = {"RF", "PF"}               # the issuer is itself a fund: not a company to open


class SecError(StepError):
    pass


def _get(url: str, name: str | None, max_age_hours: float = 0.0, valid=None) -> bytes:
    """Body of a page of the SEC; kept under cache/sec/<name> when a name is given. When the SEC does not
    answer, or answers with something that is not the list asked for (valid), a list already on disk is used
    as it is, however old (a refusal is never hidden)."""
    try:
        if name is None:
            return _http.fetch(url, headers=sec_headers(), timeout=300, retries=3)
        return cached(url, "sec", max_age_hours, name=name, valid=valid, headers=sec_headers(), timeout=120, retries=3)
    except HttpError as e:
        if e.status == 403:
            raise SecError("la SEC rifiuta la richiesta (403): il contatto dichiarato (scheda Controllo di NA 1, oppure "
                           "SEC_USER_AGENT) non è accettato") from None
        if e.status == 404:
            raise SecError(f"la SEC non ha il documento richiesto ({url.rsplit('/', 2)[-2]})") from None
        if name is not None:
            path = config.cache("sec") / name
            try:
                body = path.read_bytes()
            except OSError:
                body = b""
            if body:
                log(f"  la SEC non risponde ({e}): vale la copia su disco di {name} del {day(datetime.fromtimestamp(path.stat().st_mtime, UTC))}")
                return body
        raise SecError(f"la SEC non risponde ({e})") from None


# ------------------------------------------------------------------------------------------
# who a fund is
# ------------------------------------------------------------------------------------------
MIN_LIST_ROWS = 1000          # the two lists of the SEC hold some ten thousand rows each: a short one is something else


def is_company_list(body: bytes) -> bool:
    """The list of the companies with a listed security: {"0": {cik_str, ticker, title}, …}."""
    rows = json.loads(body)
    return (isinstance(rows, dict) and len(rows) >= MIN_LIST_ROWS
            and all(isinstance(r, dict) and "ticker" in r and "cik_str" in r for r in itertools.islice(rows.values(), 50)))


def is_fund_list(body: bytes) -> bool:
    """The list of the classes of the funds: {fields: [cik, seriesId, classId, symbol], data: [[…], …]}."""
    b = json.loads(body)
    return (isinstance(b, dict) and isinstance(b.get("fields"), list) and {"cik", "seriesId", "classId", "symbol"} <= set(b["fields"])
            and isinstance(b.get("data"), list) and len(b["data"]) >= MIN_LIST_ROWS)


def _json(url: str, name: str, valid=_http.is_json):
    try:
        return json.loads(_get(url, name, 24.0, valid=valid))
    except ValueError:
        raise SecError(f"elenco della SEC illeggibile ({name})") from None


def fund_ids(ticker: str) -> dict | None:
    """{cik, series, klass} of the fund with this ticker; series is None for the funds registered as a
    single trust (SPY, DIA). None when the SEC does not list the ticker."""
    t = ticker.strip().upper()
    body = _json(MF_TICKERS, "tickers_mf.json", is_fund_list)
    try:
        f = body["fields"]
        ci, si, ki, yi = f.index("cik"), f.index("seriesId"), f.index("classId"), f.index("symbol")
        for row in body["data"]:
            if str(row[yi]).upper() == t:
                return {"cik": int(row[ci]), "series": str(row[si]), "klass": str(row[ki])}
    except (KeyError, ValueError, TypeError, IndexError):
        raise SecError("elenco dei fondi della SEC in un formato inatteso") from None
    body = _json(TICKERS, "tickers.json", is_company_list)
    try:
        for row in body.values():
            if str(row["ticker"]).upper() == t:
                return {"cik": int(row["cik_str"]), "series": None, "klass": None}
    except (KeyError, ValueError, TypeError, AttributeError):
        raise SecError("elenco delle società della SEC in un formato inatteso") from None
    return None


def _is_xml(body: bytes) -> bool:
    try:
        ElementTree.fromstring(body)
    except ElementTree.ParseError:
        return False
    return True


_ACCESSION = re.compile(r"/data/(\d+)/(\d{18})/(\d{10}-\d{2}-\d{6})")


def filings(ids: dict, count: int = 12) -> list[dict]:
    """N-PORT filings of a fund, the most recent first: {cik, accession, filed}. Amended reports (NPORT-P/A)
    are listed too, each with its own accession."""
    key = ids["series"] or f"{int(ids['cik']):010d}"
    page = next((n for n in PAGE_SIZES if n >= count), PAGE_SIZES[-1])
    xml = _get(BROWSE.format(id=key, count=page), f"filings-{key}-{page}.xml", 24.0, valid=_is_xml)
    try:
        root = ElementTree.fromstring(xml)
    except ElementTree.ParseError:
        raise SecError(f"elenco dei rendiconti di {key} illeggibile") from None
    out = []
    for entry in root.iter():
        if _local(entry.tag) != "entry":
            continue
        text = {_local(e.tag): (e.text or "").strip() for e in entry.iter()}
        form = text.get("filing-type") or ""
        m = _ACCESSION.search(text.get("filing-href") or "")
        if not form.upper().startswith("NPORT-P") or not m:
            continue
        out.append({"cik": int(m.group(1)), "accession": m.group(3), "filed": (text.get("filing-date") or "")[:10], "form": form.upper()})
    out.sort(key=lambda r: (r["filed"], r["accession"]), reverse=True)
    return out[:count]


# ------------------------------------------------------------------------------------------
# one report
# ------------------------------------------------------------------------------------------
@dataclass
class Line:
    name: str
    title: str = ""
    lei: str = ""
    cusip: str = ""
    isin: str = ""
    ticker: str = ""
    balance: float | None = None
    units: str = ""
    currency: str = ""
    value: float | None = None           # dollars
    pct: float | None = None             # percent of net assets
    payoff: str = ""
    asset: str = ""
    issuer: str = ""
    country: str = ""

    @property
    def equity(self) -> bool:
        return self.asset in EQUITY_CATEGORIES and self.issuer not in FUND_ISSUERS and self.payoff.lower() != "short"


@dataclass
class Report:
    registrant: str = ""
    series_name: str = ""
    series: str = ""
    as_of: str = ""                      # date the portfolio refers to
    fiscal_year_end: str = ""
    net_assets: float | None = None
    total_assets: float | None = None
    returns: dict[str, list[float | None]] = field(default_factory=dict)    # class -> total return of the three months, percent
    flows: list[list[float | None]] = field(default_factory=list)           # for each of the three months: sales, reinvestment, redemption (dollars)
    lines: list[Line] = field(default_factory=list)
    filed: str = ""
    accession: str = ""


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _num(s: str | None) -> float | None:
    try:
        return float(s) if s not in (None, "", "N/A") else None
    except ValueError:
        return None


def parse_nport(xml: bytes) -> Report:
    """Reads a primary_doc.xml. The file is read as a stream (the report of a world fund has ten thousand
    lines) and namespaces are ignored."""
    r = Report()
    path: list[str] = []
    line: Line | None = None
    try:
        for event, el in ElementTree.iterparse(io.BytesIO(xml), events=("start", "end")):
            tag = _local(el.tag)
            if event == "start":
                path.append(tag)
                if tag == "invstOrSec":
                    line = Line(name="")
                continue
            text = (el.text or "").strip()
            parent = path[-2] if len(path) > 1 else ""
            if line is not None:
                if tag == "invstOrSec":
                    r.lines.append(line)
                    line = None
                    el.clear()
                elif parent == "invstOrSec":
                    if tag == "name":
                        line.name = text
                    elif tag == "title":
                        line.title = text
                    elif tag == "lei":
                        line.lei = text
                    elif tag == "cusip":
                        line.cusip = text
                    elif tag == "balance":
                        line.balance = _num(text)
                    elif tag == "units":
                        line.units = text
                    elif tag == "curCd":
                        line.currency = text
                    elif tag == "currencyConditional":
                        line.currency = el.get("curCd") or line.currency
                    elif tag == "valUSD":
                        line.value = _num(text)
                    elif tag == "pctVal":
                        line.pct = _num(text)
                    elif tag == "payoffProfile":
                        line.payoff = text
                    elif tag == "assetCat":
                        line.asset = text
                    elif tag == "assetConditional":
                        line.asset = el.get("assetCat") or line.asset or "OTHER"
                    elif tag == "issuerCat":
                        line.issuer = text
                    elif tag == "issuerConditional":
                        line.issuer = el.get("issuerCat") or line.issuer or "OTHER"
                    elif tag == "invCountry":
                        line.country = text
                elif parent == "identifiers":
                    if tag == "isin":
                        line.isin = el.get("value") or ""
                    elif tag == "ticker":
                        line.ticker = el.get("value") or ""
            elif parent == "genInfo":
                if tag == "regName":
                    r.registrant = text
                elif tag == "seriesName":
                    r.series_name = text
                elif tag == "seriesId":
                    r.series = text
                elif tag == "repPdDate":
                    r.as_of = text[:10]
                elif tag == "repPdEnd":
                    r.fiscal_year_end = text[:10]
            elif parent == "fundInfo":
                if tag == "netAssets":
                    r.net_assets = _num(text)
                elif tag == "totAssets":
                    r.total_assets = _num(text)
                elif tag in ("mon1Flow", "mon2Flow", "mon3Flow"):
                    while len(r.flows) < 3:
                        r.flows.append([None, None, None])
                    r.flows[int(tag[3]) - 1] = [_num(el.get("sales")), _num(el.get("reinvestment")), _num(el.get("redemption"))]
            elif tag == "monthlyTotReturn":
                r.returns[el.get("classId") or ""] = [_num(el.get("rtn1")), _num(el.get("rtn2")), _num(el.get("rtn3"))]
            path.pop()
    except ElementTree.ParseError as e:
        raise SecError(f"rendiconto N-PORT illeggibile ({e})") from None
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", r.as_of) or not r.lines:
        raise SecError("rendiconto N-PORT senza data o senza titoli")
    return r


READER = 2          # raised when parse_nport reads something more: the reports on disk are then read again from the SEC
_LINE_FIELDS = tuple(f.name for f in fields(Line))


def _store(path, r: Report) -> None:
    body = asdict(r)
    body["lines"] = [[getattr(ln, k) for k in _LINE_FIELDS] for ln in r.lines]
    body["reader"], body["line_fields"] = READER, list(_LINE_FIELDS)
    write_bytes_atomic(path, gzip.compress(json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8"), 6))


def _load(path) -> Report | None:
    try:
        body = json.loads(gzip.decompress(path.read_bytes()))
    except FileNotFoundError:
        return None
    except (OSError, EOFError, ValueError):
        return None                          # a damaged file is read again from the SEC
    if not isinstance(body, dict) or body.get("reader") != READER or body.get("line_fields") != list(_LINE_FIELDS):
        return None
    try:
        lines = [Line(**dict(zip(_LINE_FIELDS, row))) for row in body.pop("lines")]
        for k in ("reader", "line_fields"):
            body.pop(k)
        return Report(lines=lines, **body)
    except (TypeError, KeyError):
        return None


def report(filing: dict) -> Report:
    """Downloads (once) and reads the report of a filing; what stays on disk is the report as read."""
    path = config.cache("sec") / f"nport-{filing['accession']}.json.gz"
    r = _load(path)
    if r is None:
        folder = filing["accession"].replace("-", "")
        r = parse_nport(_get(DOCUMENT.format(cik=int(filing["cik"]), folder=folder), None))
        _store(path, r)
    r.filed, r.accession = filing.get("filed") or "", filing["accession"]
    return r


def quarter_flow(r: Report) -> float | None:
    """Net money that entered the fund in the three months of the report (sales and reinvested
    distributions less redemptions), as a share of the net assets at the end. None when a month is missing."""
    if len(r.flows) != 3 or not r.net_assets or r.net_assets <= 0:
        return None
    total = 0.0
    for sales, reinvested, redeemed in r.flows:
        if sales is None or redeemed is None:
            return None
        total += sales + (reinvested or 0.0) - redeemed
    return total / r.net_assets


def quarter_return(r: Report, klass: str | None = None) -> float | None:
    """Total return of the fund over the three months that end at the date of the report, as the fund
    states it (a fraction). With several classes: the one asked, or the first."""
    months = r.returns.get(klass or "") or next(iter(r.returns.values()), None)
    if not months or any(m is None for m in months):
        return None
    total = 1.0
    for m in months:
        total *= 1 + m / 100
    return total - 1


def composition(r: Report, fund: str) -> Composition:
    """The report as a composition: weights are shares of the net assets; what is not a share of a company
    (cash, loans of securities, futures, other funds) stays in the list as not opened."""
    c = Composition(fund=fund, name=r.series_name or r.registrant, source="sec", as_of=r.as_of, filed=r.filed)
    for ln in r.lines:
        if ln.pct is None:
            continue
        c.holdings.append(Holding(name=ln.name or ln.title, weight=ln.pct / 100, lei=ln.lei, isin=ln.isin, cusip=ln.cusip,
                                  ticker=ln.ticker, country=ln.country, equity=ln.equity and ln.pct > 0))
    return c


def latest(ticker: str, count: int = 1) -> list[Report]:
    """The last `count` reports of a fund, the most recent first, one per date (an amended report replaces
    the original). Raises SecError when the SEC does not know the fund or has no report."""
    ids = fund_ids(ticker)
    if ids is None:
        raise SecError(f"la SEC non elenca un fondo con la sigla {ticker}")
    out: dict[str, Report] = {}
    for f in filings(ids, count=3 * count + 6):
        r = report(f)
        if ids["series"] and r.series and r.series != ids["series"]:
            continue
        if r.as_of not in out or f["filed"] > out[r.as_of].filed:
            out[r.as_of] = r
        if len(out) > count:                 # one more than asked: an amendment of the oldest could still follow
            break
    reports = sorted(out.values(), key=lambda x: x.as_of, reverse=True)[:count]
    if not reports:
        raise SecError(f"nessun rendiconto N-PORT per {ticker}")
    return reports


# ------------------------------------------------------------------------------------------
# does the report rebuild the return of the fund?
# ------------------------------------------------------------------------------------------
# Fixed before any report was read. The return rebuilt from the holdings has no dividends, the one stated
# by the fund has them: about 0.3 points a quarter for the S&P 500, more for European shares in spring.
# One point is wide enough for that and narrow enough to catch a wrong fund, a wrong column or a wrong scale.
TOLERANCE = 0.01
SPLITS = (2, 3, 4, 5, 6, 7, 8, 10, 15, 20, 25, 50)


def rebuilt_return(old: Report, new: Report) -> dict:
    """Return of the fund between two reports, rebuilt from the earlier weights and from the price of every
    holding in the two reports (value / shares). A split changes the shares and not the value: it is
    recognised when the shares of a line grow by a whole factor more than those of the rest of the fund.

    {rebuilt, matched (share of the earlier fund found again), stated, gap, within}"""
    def key(ln: Line) -> str:
        return ln.cusip if len(ln.cusip) == 9 and set(ln.cusip) != {"0"} else ln.isin or f"{ln.name}|{ln.title}"

    later = {key(ln): ln for ln in new.lines if ln.equity and ln.balance and ln.value}
    pairs = []
    for ln in old.lines:
        if not (ln.equity and ln.balance and ln.value and ln.pct and ln.pct > 0):
            continue
        b = later.get(key(ln))
        if b is not None and ln.balance > 0 and b.balance > 0 and ln.value > 0 and b.value > 0:
            pairs.append((ln, b))
    if not pairs:
        return {"rebuilt": None, "matched": 0.0, "stated": quarter_return(new), "gap": None, "within": None}
    ratios = sorted(b.balance / a.balance for a, b in pairs)
    common = ratios[len(ratios) // 2]                  # growth of the whole fund (new shares issued, or redeemed)
    total = sum(a.pct for a, _ in pairs)
    acc = 0.0
    for a, b in pairs:
        price = (b.value / b.balance) / (a.value / a.balance)
        q = (b.balance / a.balance) / common
        for k in SPLITS:
            if abs(q / k - 1) < 0.03:
                price *= k
                break
            if abs(q * k - 1) < 0.03:
                price /= k
                break
        acc += a.pct * (price - 1)
    rebuilt = acc / total
    stated = quarter_return(new)
    gap = stated - rebuilt if stated is not None else None
    equity = sum(ln.pct for ln in old.lines if ln.equity and ln.pct and ln.pct > 0)
    return {"rebuilt": rebuilt, "matched": total / equity if equity else 0.0, "stated": stated, "gap": gap,
            "within": abs(gap) <= TOLERANCE if gap is not None else None}


# ------------------------------------------------------------------------------------------
def _file_name(fund: str) -> str:
    return re.sub(r"[^A-Z0-9._-]", "_", str(fund).upper()).lstrip(".") or "_"


def save_summary(fund: str, reports: list[Report]) -> None:
    """Dates and sizes of the reports read for a fund (work/na1/reports/<fund>.json), for the Controllo tab."""
    write_json(config.work("na1") / "reports" / f"{_file_name(fund)}.json", {
        "fund": fund, "reports": [{"as_of": r.as_of, "filed": r.filed, "accession": r.accession, "lines": len(r.lines),
                                   "net_assets": r.net_assets, "series": r.series_name} for r in reports]})


def load_summary(fund: str) -> dict | None:
    body = read_kept(config.work("na1") / "reports" / f"{_file_name(fund)}.json", None)
    return body if isinstance(body, dict) else None
