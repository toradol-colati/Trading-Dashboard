"""Daily closing prices, with a cache on disk (cache/prices/<source>/<name>.csv).

Sources: the Yahoo chart API for shares, funds, indices and currencies; the DefiLlama coins API
for tokens. A series is downloaded once from its first day and then extended by the missing
days. When the source does not answer, the series on disk is returned with `stale` set, so
that the page can say how old the prices are; a series never seen raises PriceError.

Dates are those of the exchange for Yahoo (a session is one day) and UTC days for tokens (the
close of a day is the price at 00:00 UTC of the next). `adj` holds closes adjusted for splits
and dividends where the source gives them: returns over more than a few days must use it.
"""
from __future__ import annotations

import bisect
import csv
import io
import math
import re
import time
import urllib.parse
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from . import config
from .http import HttpError, browser_headers, fetch_json
from .util import UTC, iso, now, parse_ts, read_kept, write_bytes_atomic, write_json

YAHOO = "https://query1.finance.yahoo.com/v8/finance/chart/"
LLAMA = "https://coins.llama.fi/chart/"
LLAMA_SPAN = 450                       # points per request (the API refuses longer spans)
SPARK = "https://query1.finance.yahoo.com/v7/finance/spark"
SPARK_BATCH = 20                       # symbols a request
REFUSAL_MEMORY = 600.0                 # after a refusal by Yahoo the next symbols are asked once, for ten minutes

# Codes used inside UGT (news watchlist, exam projects) and where their price comes from.
UGT_ASSETS: dict[str, tuple[str, str]] = {
    "BTC": ("llama", "coingecko:bitcoin"), "ETH": ("llama", "coingecko:ethereum"), "SOL": ("llama", "coingecko:solana"),
    "SUI": ("llama", "coingecko:sui"),
    "SPX": ("yahoo", "^GSPC"), "NASDAQ": ("yahoo", "^NDX"), "DXY": ("yahoo", "DX-Y.NYB"), "EURUSD": ("yahoo", "EURUSD=X"),
    "GOLD": ("yahoo", "GC=F"),
}
# Tickers of the most traded tokens, read as tokens and not as shares with the same code.
TOKEN_IDS: dict[str, str] = {
    "XRP": "ripple", "DOGE": "dogecoin", "ADA": "cardano", "BNB": "binancecoin", "AVAX": "avalanche-2", "LINK": "chainlink",
    "DOT": "polkadot", "LTC": "litecoin", "TRX": "tron", "MATIC": "matic-network", "POL": "polygon-ecosystem-token",
    "SHIB": "shiba-inu", "UNI": "uniswap", "AAVE": "aave", "ATOM": "cosmos", "XLM": "stellar", "NEAR": "near", "APT": "aptos",
    "ARB": "arbitrum", "OP": "optimism", "TON": "the-open-network", "PEPE": "pepe", "HYPE": "hyperliquid", "BCH": "bitcoin-cash",
    "ETC": "ethereum-classic", "XMR": "monero", "FIL": "filecoin", "ICP": "internet-computer", "HBAR": "hedera-hashgraph",
    "USDT": "tether", "USDC": "usd-coin", "DAI": "dai",
}
_SAFE = re.compile(r"[^A-Za-z0-9._=^-]")


class PriceError(Exception):
    pass


@dataclass
class Series:
    name: str
    source: str
    dates: list[str] = field(default_factory=list)       # YYYY-MM-DD, ascending
    close: list[float] = field(default_factory=list)
    adj: list[float] = field(default_factory=list)       # same length as close
    currency: str | None = None
    label: str | None = None
    fetched: str | None = None
    stale: bool = False
    error: str | None = None
    since: str | None = None                            # first day asked to the source

    def __len__(self) -> int:
        return len(self.dates)

    @property
    def last_day(self) -> str | None:
        return self.dates[-1] if self.dates else None

    def index_at_or_before(self, day: str) -> int | None:
        i = bisect.bisect_right(self.dates, day) - 1
        return i if i >= 0 else None

    def index_at_or_after(self, day: str) -> int | None:
        i = bisect.bisect_left(self.dates, day)
        return i if i < len(self.dates) else None

    def value(self, day: str, adjusted: bool = True) -> float | None:
        """Close of the last session not after `day`."""
        i = self.index_at_or_before(day)
        if i is None:
            return None
        return (self.adj if adjusted else self.close)[i]

    def change(self, i: int, j: int) -> float | None:
        """Total return between two positions of the series (adjusted closes)."""
        if i is None or j is None or not (0 <= i < len(self.adj)) or not (0 <= j < len(self.adj)):
            return None
        a, b = self.adj[i], self.adj[j]
        return b / a - 1 if a and a > 0 else None


def _path(source: str, name: str):
    return config.cache("prices") / source / (_SAFE.sub("_", name) + ".csv")


def _read(source: str, name: str) -> Series | None:
    p = _path(source, name)
    try:
        text = p.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    s = Series(name, source)
    for row in csv.reader(io.StringIO(text)):
        if len(row) < 3 or row[0] == "date":
            continue
        try:
            c, a = float(row[1]), float(row[2])
        except ValueError:
            continue
        if not (c > 0 and a > 0):
            continue
        s.dates.append(row[0])
        s.close.append(c)
        s.adj.append(a)
    meta = read_kept(p.with_suffix(".json"), {})
    meta = meta if isinstance(meta, dict) else {}
    s.currency, s.label, s.fetched = meta.get("currency"), meta.get("label"), meta.get("fetched")
    s.since = meta.get("since") or (s.dates[0] if s.dates else None)
    return s


def _write(s: Series) -> None:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(["date", "close", "adj"])
    for d, c, a in zip(s.dates, s.close, s.adj):
        w.writerow([d, f"{c:.12g}", f"{a:.12g}"])          # significant digits: some tokens trade at 0.00000002
    p = _path(s.source, s.name)
    p.parent.mkdir(parents=True, exist_ok=True)
    write_bytes_atomic(p, buf.getvalue().encode("utf-8"))
    write_json(p.with_suffix(".json"), {"name": s.name, "source": s.source, "currency": s.currency, "label": s.label, "fetched": s.fetched,
                                        "since": s.since})


def _fresh(s: Series | None, max_age_hours: float) -> bool:
    t = parse_ts(s.fetched) if s else None
    return t is not None and now() - t < timedelta(hours=max_age_hours)


def _reaches(s: Series | None, start: str) -> bool:
    """True when the series on disk was read from `start` or from an earlier day."""
    return s is not None and bool(s.dates) and (s.since or s.dates[0]) <= start


def _stale(s: Series, error: Exception) -> Series:
    s.stale, s.error = True, str(error)
    return s


def _d(x) -> dict:
    return x if isinstance(x, dict) else {}


def _l(x) -> list:
    return x if isinstance(x, list) else []


def _number(x) -> float | None:
    """A positive finite number, or None: the sources send nulls, and a changed format sends anything."""
    if isinstance(x, bool) or not isinstance(x, (int, float)):
        return None
    return float(x) if x > 0 and math.isfinite(x) else None


def _day_of(seconds, offset: int = 0) -> str | None:
    try:
        return datetime.fromtimestamp(int(seconds) + offset, UTC).strftime("%Y-%m-%d")
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def _overlaps(known: Series | None, rows: list[tuple[str, float, float]]) -> bool:
    """The request starts some days before the last day on disk: an answer that is what it should be
    holds at least one of the days already known. Without any, the answer is not a reading."""
    return known is None or not known.dates or any(d <= known.dates[-1] for d, _, _ in rows)


def _merge(old: Series | None, rows: list[tuple[str, float, float]], s: Series) -> None:
    """New rows replace old ones on the same day (the last session can be revised)."""
    by: dict[str, tuple[float, float]] = {}
    if old:
        by.update({d: (c, a) for d, c, a in zip(old.dates, old.close, old.adj)})
    by.update({d: (c, a) for d, c, a in rows})
    s.dates = sorted(by)
    s.close = [by[d][0] for d in s.dates]
    s.adj = [by[d][1] for d in s.dates]


# ------------------------------------------------------------------------------------------
# Yahoo
# ------------------------------------------------------------------------------------------
def _refusal_mark():
    return config.cache("prices") / "yahoo" / "_refused"


def _yahoo_json(url: str):
    """The API answers 429 to a share of the requests whatever their pace: short pauses, many tries. After a
    refusal that outlasted them, the next requests are tried once and the step goes on with the prices on
    disk; the refusal is remembered on disk, because every step is a process of its own."""
    mark = _refusal_mark()
    try:
        patient = time.time() - mark.stat().st_mtime > REFUSAL_MEMORY
    except FileNotFoundError:
        patient = True
    try:
        return fetch_json(url, headers=browser_headers(), timeout=40, retries=8 if patient else 0, pause=2.0, growth=1.5, quiet=True,
                          break_on_429=False)
    except HttpError as e:
        if e.status == 429:
            mark.parent.mkdir(parents=True, exist_ok=True)
            write_bytes_atomic(mark, iso(now()).encode("utf-8"))
        raise


def _yahoo_rows(symbol: str, start: date, end: date) -> tuple[list[tuple[str, float, float]], dict]:
    p1 = int(datetime(start.year, start.month, start.day, tzinfo=UTC).timestamp())
    p2 = int(datetime(end.year, end.month, end.day, tzinfo=UTC).timestamp()) + 86400
    url = f"{YAHOO}{urllib.parse.quote(symbol, safe='')}?period1={p1}&period2={p2}&interval=1d&events=div%2Csplit"
    body = _yahoo_json(url)
    if not isinstance(_d(body).get("chart"), dict):
        raise PriceError(f"risposta inattesa da Yahoo per {symbol}")
    chart = body["chart"]
    result = _l(chart.get("result"))
    if chart.get("error") or not result or not isinstance(result[0], dict):
        raise PriceError(f"Yahoo non conosce {symbol}")
    res = result[0]
    meta = _d(res.get("meta"))
    ts = _l(res.get("timestamp"))
    indicators = _d(res.get("indicators"))
    closes = _l(_d((_l(indicators.get("quote")) or [{}])[0]).get("close"))
    adj = _l(_d((_l(indicators.get("adjclose")) or [{}])[0]).get("adjclose")) or closes
    offset = meta.get("gmtoffset") if isinstance(meta.get("gmtoffset"), int) else 0
    rows: dict[str, tuple[float, float]] = {}
    for i, t in enumerate(ts):
        c = _number(closes[i]) if i < len(closes) else None
        a = _number(adj[i]) if i < len(adj) else None
        d = _day_of(t, offset)
        if c is None or d is None:
            continue                                   # days without trading come as nulls
        rows[d] = (c, a if a is not None else c)
    return [(d, c, a) for d, (c, a) in sorted(rows.items())], meta


def yahoo(symbol: str, start: str = "2007-01-01", max_age_hours: float = 16.0) -> Series:
    symbol = symbol.strip().upper()
    old = _read("yahoo", symbol)
    if _fresh(old, max_age_hours) and _reaches(old, start):
        return old
    today = now().date()
    s = Series(symbol, "yahoo", currency=old.currency if old else None, label=old.label if old else None)
    known = old if _reaches(old, start) else None           # asked further back than ever before: everything is read again
    s.since = known.since or known.dates[0] if known else start
    try:
        if known:
            rows, meta = _yahoo_rows(symbol, date.fromisoformat(known.dates[-1]) - timedelta(days=10), today)
            if not _overlaps(known, rows):
                raise PriceError(f"risposta di Yahoo per {symbol} senza le sedute già note")
            # a dividend or a split rewrites the adjusted history: if the overlap moved, read everything again
            # (the last session on disk may have been read before its close: it is revised, not compared)
            before = dict(zip(known.dates[:-1], known.adj[:-1]))
            if any(d in before and abs(a / before[d] - 1) > 1e-4 for d, _, a in rows):
                rows, meta = _yahoo_rows(symbol, date.fromisoformat(s.since), today)
                known = None
        else:
            rows, meta = _yahoo_rows(symbol, date.fromisoformat(start), today)
    except (HttpError, PriceError) as e:
        if old and old.dates:
            return _stale(old, e)
        raise PriceError(f"prezzi di {symbol} non disponibili ({e})") from None
    _merge(known, rows, s)
    if not s.dates:
        raise PriceError(f"nessun prezzo per {symbol}")
    s.currency = meta.get("currency") or s.currency
    s.label = meta.get("longName") or meta.get("shortName") or s.label
    s.fetched = iso(now())
    _write(s)
    return s


def _spark_rows(symbols: list[str], span: str) -> dict[str, dict]:
    url = f"{SPARK}?symbols={urllib.parse.quote(','.join(symbols), safe=',')}&range={span}&interval=1d"
    body = _yahoo_json(url)
    spark_ = _d(body).get("spark")
    if not isinstance(spark_, dict) or not isinstance(spark_.get("result"), list):
        raise PriceError("risposta inattesa da Yahoo")
    out: dict[str, dict] = {}
    for item in spark_["result"]:
        resp = _d((_l(_d(item).get("response")) or [{}])[0])
        meta = _d(resp.get("meta"))
        ts = _l(resp.get("timestamp"))
        closes = _l(_d((_l(_d(resp.get("indicators")).get("quote")) or [{}])[0]).get("close"))
        offset = meta.get("gmtoffset") if isinstance(meta.get("gmtoffset"), int) else 0
        rows: dict[str, float] = {}
        for i, t in enumerate(ts):
            c = _number(closes[i]) if i < len(closes) else None
            d = _day_of(t, offset)
            if c is not None and d is not None:
                rows[d] = c
        if rows and _d(item).get("symbol"):
            days = sorted(rows)
            out[str(item["symbol"]).upper()] = {"d": days, "c": [rows[d] for d in days], "cur": meta.get("currency")}
    return out


def spark(symbols: list[str], span: str = "6mo", max_age_hours: float = 16.0) -> tuple[dict[str, Series], dict]:
    """Daily closes of many symbols in few requests (twenty a request), adjusted for splits and without
    dividends: for the places where hundreds of shares are needed for one number each. The answers of a
    night are kept together (cache/prices/spark-<span>.json). Returns the series found and a note
    {asked, found, fetched, error}: a symbol Yahoo does not answer for is simply missing."""
    wanted = list(dict.fromkeys(x.strip().upper() for x in symbols if x and x.strip()))
    path = config.cache("prices") / f"spark-{span}.json"
    store = _d(read_kept(path, None))
    data: dict[str, dict] = _d(store.get("symbols"))
    asked_at: dict[str, str] = _d(store.get("asked"))
    limit = now() - timedelta(hours=max_age_hours)
    todo = [x for x in wanted if (parse_ts(asked_at.get(x)) or datetime(1970, 1, 1, tzinfo=UTC)) < limit]
    error = None
    for i in range(0, len(todo), SPARK_BATCH):
        part = todo[i:i + SPARK_BATCH]
        try:
            got = _spark_rows(part, span)
        except (HttpError, PriceError) as e:
            error = str(e)
            break
        stamp = iso(now())
        for x in part:
            asked_at[x] = stamp
            if x in got:
                data[x] = got[x]
    if todo:
        write_json(path, {"symbols": data, "asked": asked_at}, digits=None)
    out: dict[str, Series] = {}
    for x in wanted:
        d = _d(data.get(x))
        if _l(d.get("d")) and len(_l(d.get("c"))) == len(d["d"]):
            out[x] = Series(x, "yahoo", dates=list(d["d"]), close=list(d["c"]), adj=list(d["c"]), currency=d.get("cur"),
                            fetched=asked_at.get(x), stale=error is not None and x in todo)
    return out, {"asked": len(wanted), "found": len(out), "error": error}


# ------------------------------------------------------------------------------------------
# currencies
# ------------------------------------------------------------------------------------------
def to_eur(currency: str | None, day: str | None = None) -> tuple[float, str | None]:
    """(factor that turns an amount in `currency` into euro, day of the exchange rate). Prices in pence
    (GBp, GBX), as on the London exchange, are pounds divided by one hundred. Raises PriceError when the
    rate is not available."""
    cur = (currency or "").strip()
    if cur in ("EUR", ""):
        if not cur:
            raise PriceError("valuta del prezzo non dichiarata")
        return 1.0, None
    pence = cur in ("GBp", "GBX", "GBx")
    code = "GBP" if pence else cur.upper()
    s = yahoo(f"EUR{code}=X", start="2015-01-01")           # units of the currency for one euro
    i = s.index_at_or_before(day) if day else len(s) - 1
    if i is None or i < 0:
        raise PriceError(f"cambio euro/{code} non disponibile")
    return (0.01 if pence else 1.0) / s.close[i], s.dates[i]


# ------------------------------------------------------------------------------------------
# DefiLlama
# ------------------------------------------------------------------------------------------
def _llama_rows(coin: str, start: date, end: date) -> tuple[list[tuple[str, float, float]], dict]:
    rows: dict[str, tuple[float, float]] = {}
    meta: dict = {}
    d = start
    while d <= end:
        # the close of day D is the price at 00:00 UTC of D+1
        t0 = int(datetime(d.year, d.month, d.day, tzinfo=UTC).timestamp()) + 86400
        span = min(LLAMA_SPAN, (end - d).days + 1)
        url = f"{LLAMA}{urllib.parse.quote(coin, safe=':')}?start={t0}&span={span}&period=1d"
        body = fetch_json(url, timeout=60, retries=4)
        if not isinstance(_d(body).get("coins"), dict):
            raise PriceError(f"risposta inattesa da DefiLlama per {coin}")
        c = _d(body["coins"].get(coin))
        if c:
            meta = {"symbol": c.get("symbol"), "confidence": c.get("confidence")}
            for p in _l(c.get("prices")):
                price, day_ = _number(_d(p).get("price")), _day_of(_d(p).get("timestamp"), -43200)
                if price is not None and day_ is not None and start.isoformat() <= day_ <= end.isoformat():
                    rows[day_] = (price, price)
        d += timedelta(days=span)
    return [(k, c, a) for k, (c, a) in sorted(rows.items())], meta


def llama(coin: str, start: str = "2017-01-01", max_age_hours: float = 6.0) -> Series:
    """coin: an identifier of the DefiLlama coins API, such as coingecko:bitcoin or ethereum:0x..."""
    old = _read("llama", coin)
    if _fresh(old, max_age_hours) and _reaches(old, start):
        return old
    last_full = now().date() - timedelta(days=1)           # yesterday is the last complete UTC day
    s = Series(coin, "llama", currency="USD", label=old.label if old else None)
    known = old if _reaches(old, start) else None
    s.since = known.since or known.dates[0] if known else start
    try:
        since = date.fromisoformat(known.dates[-1]) - timedelta(days=3) if known else date.fromisoformat(start)
        rows, meta = _llama_rows(coin, since, last_full) if since <= last_full else ([], {})
        if since <= last_full and not _overlaps(known, rows):
            raise PriceError(f"risposta di DefiLlama per {coin} senza i giorni già noti")
    except (HttpError, PriceError) as e:
        if old and old.dates:
            return _stale(old, e)
        raise PriceError(f"prezzi di {coin} non disponibili ({e})") from None
    _merge(known, rows, s)
    if not s.dates:
        raise PriceError(f"nessun prezzo per {coin}")
    s.label = meta.get("symbol") or s.label
    s.fetched = iso(now())
    _write(s)
    return s


# ------------------------------------------------------------------------------------------
def get(asset: str, start: str = "2015-01-01") -> Series:
    """Price of an asset named as in UGT (BTC, SPX, GOLD...), as a DefiLlama identifier
    (coingecko:..., chain:0x...) or as a Yahoo symbol (AAPL, VWCE.DE, EURUSD=X)."""
    code = asset.strip()
    key = code.upper()
    if key in UGT_ASSETS:
        source, name = UGT_ASSETS[key]
        return llama(name, start=max(start, "2013-01-01")) if source == "llama" else yahoo(name, start=start)
    if key in TOKEN_IDS:
        return llama("coingecko:" + TOKEN_IDS[key], start=max(start, "2013-01-01"))
    if ":" in code:
        return llama(code.lower() if code.lower().startswith("coingecko:") else code, start=max(start, "2013-01-01"))
    return yahoo(key, start=start)
