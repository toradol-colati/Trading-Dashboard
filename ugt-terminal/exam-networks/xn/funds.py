"""Where the composition of a fund comes from: its own report to the SEC (xn/sec.py), the report of a US
fund on the same index when the fund is European (table xn/data/na1_twins.csv), or the file of holdings
published by the issuer and uploaded by hand in the Controllo tab.

The files of the issuers differ in everything (language, order of the columns, decimal sign, lines of
text above and below the table): the reader looks for the header row and recognises the columns by their
names, in English, Italian, German and French.
"""
from __future__ import annotations

import csv
import io
import re
import zipfile
import zlib
from functools import lru_cache
from pathlib import Path
from xml.etree import ElementTree

from . import config
from .na1 import Composition, Holding
from .util import StepError, fmt_num, log, read_kept, write_json

TWINS = Path(__file__).resolve().parent / "data" / "na1_twins.csv"


# ------------------------------------------------------------------------------------------
# twins
# ------------------------------------------------------------------------------------------
def base_symbol(symbol: str) -> str:
    """SWDA.MI -> SWDA: the ticker without the suffix of the exchange."""
    return str(symbol or "").strip().upper().split(".")[0]


@lru_cache(maxsize=1)
def twins() -> dict[str, dict]:
    """Rows of the table by ticker and by ISIN."""
    out: dict[str, dict] = {}
    with open(TWINS, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            r["exact"] = r["exact"] == "1"
            out.setdefault(r["symbol"].upper(), r)
            out.setdefault(r["isin"].upper(), r)
    return out


def twin_of(symbol: str, isin: str | None = None) -> dict | None:
    t = twins()
    return t.get(str(isin or "").upper()) or t.get(base_symbol(symbol))


# ------------------------------------------------------------------------------------------
# companies recognised in the news by UGT
# ------------------------------------------------------------------------------------------
COMPANIES = Path(__file__).resolve().parent / "data" / "ugt_companies.csv"


@lru_cache(maxsize=1)
def ugt_companies() -> dict[str, tuple[str, ...]]:
    """Ticker used by UGT in the news -> cleaned names the issuer can have in the report of a fund
    (table written by tools/na1_companies.py)."""
    with open(COMPANIES, newline="", encoding="utf-8") as f:
        return {r["ticker"]: tuple(r["names"].split(";")) for r in csv.DictReader(f)}


def ugt_keys(registry) -> dict[str, str]:
    """Ticker of UGT -> key of the issuer in a registry (xn.na1.Issuers), for the companies found there."""
    out: dict[str, str] = {}
    for ticker, names in ugt_companies().items():
        for n in names:
            k = registry.find_name(n)
            if k:
                out[ticker] = k
                break
    return out


# ------------------------------------------------------------------------------------------
# files of the issuers
# ------------------------------------------------------------------------------------------
COLUMNS = {      # what a column is -> words that name it, lower case, as a whole header or at its start
    "weight": ("weight", "weighting", "% of", "% net assets", "% market value", "% of net assets", "% of fund", "% of market value",
               "ponderazione", "peso", "gewicht", "gewichtung", "poids", "% weight", "weight (%)", "weight(%)", "pct"),
    "name": ("name", "holding name", "security name", "holding", "issuer name", "nome", "titolo", "denominazione", "bezeichnung",
             "wertpapier", "nom", "security", "description", "issuer", "emittente"),
    "isin": ("isin",),
    "cusip": ("cusip",),
    "ticker": ("ticker", "holding ticker", "issuer ticker", "ticker dell'emittente", "symbol", "simbolo", "emittententicker"),
    "country": ("location", "country", "paese", "area geografica", "land", "standort", "pays", "location of risk", "nazione"),
    "kind": ("asset class", "asset type", "type of security", "tipo", "classe di attivo", "anlageklasse", "security type", "type",
             "class of shares"),
}
EQUITY_WORDS = ("equity", "azion", "stock", "aktie", "action", "common", "ordinary", "adr", "reit", "depositary")
NOT_EQUITY = re.compile(r"\b(?:cash|liquidit|futures?|fut\b|forward|swap|collateral|margin|money market|treasury bill|t-bill|"
                        r"fx|currency|devise|valuta|option|warrant|rights?)\b", re.I)
COUNTRIES = {
    "united states": "US", "usa": "US", "stati uniti": "US", "vereinigte staaten": "US", "etats-unis": "US", "états-unis": "US",
    "germany": "DE", "germania": "DE", "deutschland": "DE", "allemagne": "DE", "switzerland": "CH", "svizzera": "CH", "schweiz": "CH",
    "suisse": "CH", "united kingdom": "GB", "regno unito": "GB", "france": "FR", "francia": "FR", "frankreich": "FR", "italy": "IT",
    "italia": "IT", "italien": "IT", "japan": "JP", "giappone": "JP", "netherlands": "NL", "paesi bassi": "NL", "niederlande": "NL",
    "ireland": "IE", "irlanda": "IE", "canada": "CA", "spain": "ES", "spagna": "ES", "india": "IN", "china": "CN", "cina": "CN",
    "taiwan": "TW", "korea (south)": "KR", "south korea": "KR", "corea del sud": "KR", "australia": "AU", "denmark": "DK",
    "danimarca": "DK", "sweden": "SE", "svezia": "SE", "brazil": "BR", "brasile": "BR", "hong kong": "HK",
}
MAX_ROWS = 20000
MAX_COLS = 200                  # a composition has a dozen columns
MAX_PART_BYTES = 40_000_000     # a part of an Excel file once opened (the upload is 700 kB at most, compressed)


def _part(z: zipfile.ZipFile, name: str) -> bytes:
    """A part of an Excel file; refused when it would open into far more than a sheet of this size holds."""
    if z.getinfo(name).file_size > MAX_PART_BYTES:
        raise StepError("file Excel troppo grande una volta aperto")
    return z.read(name)


def _xlsx_rows(data: bytes) -> list[list[str]]:
    """First sheet of an Excel file, read from its XML parts (shared strings and cells)."""
    ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
        names = z.namelist()
        shared: list[str] = []
        if "xl/sharedStrings.xml" in names:
            for si in ElementTree.fromstring(_part(z, "xl/sharedStrings.xml")).findall("m:si", ns):
                shared.append("".join(t.text or "" for t in si.iter("{%s}t" % ns["m"])))
        sheets = sorted((n for n in names if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", n)),
                        key=lambda n: int(re.search(r"(\d+)\.xml$", n).group(1)))
        if not sheets:
            raise StepError("file Excel senza fogli")
        root = ElementTree.fromstring(_part(z, sheets[0]))
    except (zipfile.BadZipFile, ElementTree.ParseError, KeyError, RuntimeError, NotImplementedError, zlib.error, EOFError, ValueError) as e:
        # not an archive, a damaged or protected one, a part that is not XML
        raise StepError(f"file Excel illeggibile ({e})") from None
    rows: list[list[str]] = []
    for row in root.iter("{%s}row" % ns["m"]):
        cells: dict[int, str] = {}
        for c in row.findall("m:c", ns):
            letters = re.match(r"[A-Z]*", c.get("r") or "").group(0)
            col = 0
            for ch in letters[:4]:
                col = col * 26 + ord(ch) - 64
            if len(letters) > 3 or col > MAX_COLS or (not col and len(cells) >= MAX_COLS):
                continue                                  # a cell far to the right is not part of the table
            kind = c.get("t")
            v = c.find("m:v", ns)
            if kind == "s" and v is not None and v.text is not None:
                index = int(v.text) if v.text.strip().isdigit() else -1
                text = shared[index] if 0 <= index < len(shared) else ""
            elif kind == "inlineStr":
                text = "".join(t.text or "" for t in c.iter("{%s}t" % ns["m"]))
            else:
                text = v.text if v is not None and v.text is not None else ""
            cells[(col or len(cells) + 1) - 1] = text
        if cells:
            rows.append([cells.get(i, "") for i in range(max(cells) + 1)])
        if len(rows) > MAX_ROWS:
            break
    return rows


def _text_rows(data: bytes) -> list[list[str]]:
    text = None
    for enc in ("utf-8-sig", "utf-16", "cp1252"):
        try:
            text = data.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    if text is None:
        raise StepError("file di testo con una codifica non riconosciuta")
    lines = text.splitlines()
    # the separator is the character that splits the most lines into at least three fields
    best, sep = 0, ","
    for cand in (",", ";", "\t", "|"):
        n = sum(1 for ln in lines[:400] if ln.count(cand) >= 2)
        if n > best:
            best, sep = n, cand
    try:
        return [row[:MAX_COLS] for row in csv.reader(io.StringIO(text), delimiter=sep)][:MAX_ROWS]
    except csv.Error as e:                                 # a field of hundreds of thousands of characters, a stray character
        raise StepError(f"file di testo illeggibile ({e})") from None


def read_rows(data: bytes, filename: str = "") -> list[list[str]]:
    if data[:2] == b"PK" or filename.lower().endswith(".xlsx"):
        return _xlsx_rows(data)
    return _text_rows(data)


def parse_number(s: str) -> float | None:
    """A number written with either decimal sign, with thousands separators, a percent sign or brackets."""
    t = str(s or "").strip().replace("\u00a0", "").replace("\u202f", "").replace(" ", "").replace("%", "").replace("'", "")
    if not t or t in ("-", "--", "n/a", "N/A"):
        return None
    neg = t.startswith("(") and t.endswith(")")
    t = t.strip("()")
    if "," in t and "." in t:
        if t.rfind(",") > t.rfind("."):
            t = t.replace(".", "").replace(",", ".")       # 1.234,56
        else:
            t = t.replace(",", "")                          # 1,234.56
    elif "," in t:
        head, _, tail = t.rpartition(",")
        # 1,234 is a thousand only when what follows has three digits and more commas come before
        t = t.replace(",", "") if (len(tail) == 3 and "," in head) else t.replace(",", ".")
    try:
        x = float(t)
    except ValueError:
        return None
    return -x if neg else x


def _match(header: str) -> str | None:
    h = " ".join(str(header or "").strip().lower().split())
    if not h:
        return None
    for what, words in COLUMNS.items():
        if h in words:
            return what
    for what, words in COLUMNS.items():
        if any(h.startswith(w + " ") or h.startswith(w + "(") for w in words):
            return what
    return None


def find_header(rows: list[list[str]]) -> tuple[int, dict[str, int]]:
    """Index of the header row and position of each recognised column. The header is the first row that
    names a weight and a name or an identifier."""
    for i, row in enumerate(rows[:200]):
        cols: dict[str, int] = {}
        for j, cell in enumerate(row):
            what = _match(cell)
            if what and what not in cols:
                cols[what] = j
        if "weight" in cols and ({"name", "isin", "ticker"} & set(cols)):
            return i, cols
    raise StepError("nel file non c'è una tabella con una colonna dei pesi e una dei nomi (o ISIN, o ticker)")


AS_OF = re.compile(r"(\d{1,2})[/\-. ]([A-Za-z]{3,9}|\d{1,2})[/\-. ,]+(\d{4})|([A-Za-z]{3,9})\.? (\d{1,2}),? (\d{4})|(\d{4})-(\d{2})-(\d{2})")
MONTHS = {m: i + 1 for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split())}
MONTHS.update({m: i + 1 for i, m in enumerate("gen feb mar apr mag giu lug ago set ott nov dic".split())})
MONTHS.update({"mär": 3, "mai": 5, "okt": 10, "dez": 12})


def find_date(rows: list[list[str]], upto: int) -> str:
    """Date of the holdings, when one of the lines above the table states it ("Fund Holdings as of ...")."""
    for row in rows[:upto]:
        line = " ".join(c for c in row if c)
        if not re.search(r"as of|holdings|al |data|stand|date", line, re.I):
            continue
        m = AS_OF.search(line)
        if not m:
            continue
        try:
            if m.group(7):
                y, mo, d = int(m.group(7)), int(m.group(8)), int(m.group(9))
            elif m.group(4):
                y, mo, d = int(m.group(6)), MONTHS[m.group(4)[:3].lower()], int(m.group(5))
            else:
                mid = m.group(2)
                y, mo, d = int(m.group(3)), (int(mid) if mid.isdigit() else MONTHS[mid[:3].lower()]), int(m.group(1))
                if mo > 12 and d <= 12:
                    mo, d = d, mo                       # month first, as in the United States
            if 1 <= mo <= 12 and 1 <= d <= 31 and 1990 <= y <= 2100:
                return f"{y:04d}-{mo:02d}-{d:02d}"
        except (KeyError, ValueError):
            continue
    return ""


def composition_from_rows(rows: list[list[str]], fund: str) -> Composition:
    start, cols = find_header(rows)

    def cell(row: list[str], what: str) -> str:
        j = cols.get(what)
        return str(row[j]).strip() if j is not None and j < len(row) else ""

    lines = []
    for row in rows[start + 1:]:
        w = parse_number(cell(row, "weight"))
        name = cell(row, "name") or cell(row, "ticker") or cell(row, "isin")
        if w is None or not name:
            if lines and not any(str(c).strip() for c in row):
                break                                   # an empty line closes the table: what follows is small print
            continue
        lines.append((row, name, w))
    if not lines:
        raise StepError("la tabella del file non ha righe con un peso")
    total = sum(w for _, _, w in lines if w > 0)
    # weights are written in percent (they add up to about 100) or as fractions (about 1)
    if 60 <= total <= 140:
        scale = 0.01
    elif 0.6 <= total <= 1.4:
        scale = 1.0
    else:
        raise StepError(f"i pesi del file sommano a {fmt_num(total, 2)}: non sono né percentuali né frazioni di un fondo intero")
    comp = Composition(fund=fund, source="file", as_of=find_date(rows, start))
    for row, name, w in lines:
        kind = cell(row, "kind").lower()
        ticker = cell(row, "ticker")
        # the kind of security when the file states it, otherwise the name (cash, futures and the like are not companies)
        equity = any(k in kind for k in EQUITY_WORDS) if kind else not NOT_EQUITY.search(name)
        country = cell(row, "country")
        comp.holdings.append(Holding(name=name, weight=w * scale, isin=cell(row, "isin"), cusip=cell(row, "cusip"),
                                     ticker=ticker if re.fullmatch(r"[A-Za-z0-9.\-]{1,10}", ticker or "") else "",
                                     country=COUNTRIES.get(country.lower(), country.upper() if len(country) == 2 else ""),
                                     equity=bool(equity and w > 0)))
    return comp


# ------------------------------------------------------------------------------------------
# compositions kept by the weekly step
# ------------------------------------------------------------------------------------------
def storable(fund: str) -> bool:
    """Whether a ticker can name the file of a fund: letters, digits, dot, underscore and hyphen."""
    return isinstance(fund, str) and re.fullmatch(r"[A-Z0-9][A-Z0-9._\-]{0,23}", fund) is not None


def _store(fund: str) -> Path:
    if not storable(fund):
        raise ValueError(f"sigla di fondo non valida: {fund!r}")
    return config.work("na1") / "funds" / f"{fund}.json"


def save(comp: Composition, extra: dict | None = None) -> None:
    body = {"fund": comp.fund, "name": comp.name, "source": comp.source, "as_of": comp.as_of, "filed": comp.filed, "of": comp.of,
            "index": comp.index, "exact": comp.exact,
            "holdings": [[h.name, round(h.weight, 10), h.lei, h.isin, h.cusip, h.ticker, h.country, 1 if h.equity else 0] for h in comp.holdings]}
    body.update(extra or {})
    write_json(_store(comp.fund), body, digits=None)


def load(fund: str) -> Composition | None:
    if not storable(fund):                            # nothing is ever kept under a name like "^GSPC"
        return None
    body = read_kept(_store(fund), None)
    if not isinstance(body, dict) or not body.get("fund"):
        return None
    comp = Composition(fund=body["fund"], name=body.get("name") or "", source=body.get("source") or "", as_of=body.get("as_of") or "",
                       filed=body.get("filed") or "", of=body.get("of") or "", index=body.get("index") or "", exact=bool(body.get("exact", True)))
    try:
        for name, weight, lei, isin, cusip, ticker, country, equity in body.get("holdings", []):
            comp.holdings.append(Holding(name=name, weight=float(weight), lei=lei, isin=isin, cusip=cusip, ticker=ticker, country=country,
                                         equity=bool(equity)))
    except (TypeError, ValueError):                   # a copy in another format counts as absent: the step reads the fund again
        log(f"composizione di {fund} tenuta in un formato inatteso: sarà letta di nuovo")
        return None
    return comp
