"""Prices of the Binance spot pairs from the public archive of the exchange (data.binance.vision).

The archive is a public storage bucket: one zip per pair and day (minute rows) or per pair and
month (daily rows), written a few hours after the day ends. A published day never changes, so a
file is downloaded once and kept. A day that is not there is either not published yet or a day
in which the pair was not traded: the caller is told which days are missing, never given zeros.

The last hours, not yet in the archive, come from the market data API of the exchange (no key);
XN_BINANCE_API=off turns that reading off, where the API cannot be reached.
"""
from __future__ import annotations

import io
import os
import re
import urllib.parse
import zipfile
from datetime import datetime, timedelta

from . import config
from .http import HttpError, fetch, fetch_json
from .util import UTC, StepError, day as day_of, now, write_bytes_atomic

ARCHIVE = os.environ.get("XN_BINANCE_ARCHIVE", "https://s3-ap-northeast-1.amazonaws.com/data.binance.vision").rstrip("/")
API = os.environ.get("XN_BINANCE_API", "https://api.binance.com").rstrip("/")
PAIR = re.compile(r"^[A-Z0-9]{5,20}$")
# quote currencies, the longest first: the base of BTCUSDT is BTC, not BTCU
QUOTES = ("FDUSD", "USDT", "USDC", "BUSD", "TUSD", "BTC", "ETH", "BNB", "EUR")
# a recent day that is missing may still be published: its absence is not written down
SETTLE_DAYS = 3

# one row: open time (seconds, UTC), open, high, low, close, volume, quote volume, trades
Row = tuple[int, float, float, float, float, float, float, int]


def split(pair: str) -> tuple[str, str]:
    """BNTBTC -> (BNT, BTC). Raises ValueError when the quote currency is not a known one."""
    for q in QUOTES:
        if pair.endswith(q) and len(pair) > len(q):
            return pair[:-len(q)], q
    raise ValueError(f"coppia non riconosciuta: {pair}")


def parse(data: bytes) -> list[Row]:
    """Rows of a kline file of the archive, or of the same columns as text. Times are in
    milliseconds until 2024 and in microseconds from 2025; a header line, if any, is skipped."""
    rows: list[Row] = []
    for line in data.decode("ascii", "replace").splitlines():
        f = line.split(",")
        if len(f) < 9 or not f[0].isdigit():
            continue
        t = int(f[0])
        t = t // 1_000_000 if t >= 10 ** 14 else t // 1000
        rows.append((t, float(f[1]), float(f[2]), float(f[3]), float(f[4]), float(f[5]), float(f[7]), int(f[8])))
    rows.sort()
    return rows


def _unzip(body: bytes, name: str) -> bytes:
    try:
        with zipfile.ZipFile(io.BytesIO(body)) as z:
            members = z.namelist()
            if len(members) != 1:
                raise StepError(f"archivio di Binance inatteso ({name}): {len(members)} file")
            return z.read(members[0])                       # checks the CRC of the member
    except zipfile.BadZipFile:
        raise StepError(f"archivio di Binance illeggibile ({name})") from None


def _period(pair: str, interval: str, period: str, kind: str) -> list[Row] | None:
    """Rows of one file of the archive (kind: daily or monthly), or None when the archive has no such file."""
    if not PAIR.match(pair):
        raise ValueError(f"coppia non valida: {pair!r}")
    name = f"{pair}-{interval}-{period}.zip"
    folder = config.cache("binance") / pair / interval
    path, missing = folder / name, folder / (name + ".missing")
    if path.exists():
        return parse(_unzip(path.read_bytes(), name))
    if missing.exists():
        return None
    try:
        body = fetch(f"{ARCHIVE}/data/spot/{kind}/klines/{pair}/{interval}/{name}", timeout=60, retries=3, quiet=True)
    except HttpError as e:
        if e.status != 404:
            raise
        last = datetime.strptime(period + ("-28" if kind == "monthly" else ""), "%Y-%m-%d").replace(tzinfo=UTC)
        if now() - last > timedelta(days=SETTLE_DAYS + (35 if kind == "monthly" else 0)):
            folder.mkdir(parents=True, exist_ok=True)
            missing.touch()
        return None
    rows = parse(_unzip(body, name))
    folder.mkdir(parents=True, exist_ok=True)
    write_bytes_atomic(path, body)
    return rows


def minutes(pair: str, day: str) -> list[Row] | None:
    """Minute rows of one UTC day (up to 1,440), or None when the archive has no file for it."""
    return _period(pair, "1m", day, "daily")


def daily(pair: str, month: str) -> list[Row] | None:
    """Daily rows of one month (YYYY-MM), or None when the archive has no file for it."""
    return _period(pair, "1d", month, "monthly")


def day_rows(pair: str, day: str) -> list[Row] | None:
    """The daily row of one day, from the daily file of the archive (for the days of the month in course)."""
    return _period(pair, "1d", day, "daily")


def window(pair: str, start: int, end: int) -> dict[int, Row]:
    """Minute rows with start <= open time < end (seconds), by open time. Days without a file give no rows."""
    out: dict[int, Row] = {}
    d = datetime.fromtimestamp(start, UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    while d.timestamp() < end:
        for r in minutes(pair, day_of(d)) or ():
            if start <= r[0] < end:
                out[r[0]] = r
        d += timedelta(days=1)
    return out


def listing(prefix: str) -> tuple[list[str], list[str]]:
    """Folders and files directly under a prefix of the archive (names without the prefix)."""
    folders: list[str] = []
    files: list[str] = []
    marker = ""
    for _ in range(50):
        q = urllib.parse.urlencode({"delimiter": "/", "prefix": prefix, "marker": marker})
        body = fetch(f"{ARCHIVE}?{q}", timeout=60, retries=3).decode("utf-8", "replace")
        folders += [p[len(prefix):].rstrip("/") for p in re.findall(r"<CommonPrefixes><Prefix>([^<]+)</Prefix>", body)]
        keys = re.findall(r"<Key>([^<]+)</Key>", body)
        files += [k[len(prefix):] for k in keys]
        if "<IsTruncated>true</IsTruncated>" not in body:
            return folders, files
        nxt = re.search(r"<NextMarker>([^<]+)</NextMarker>", body)
        marker = nxt.group(1) if nxt else (keys[-1] if keys else "")
        if not marker:
            break
    raise StepError(f"elenco dell'archivio di Binance troppo lungo o interrotto ({prefix})")


def pairs() -> list[str]:
    """Every spot pair that has ever had daily files in the archive (delisted ones included)."""
    return sorted(p for p in listing("data/spot/daily/klines/")[0] if PAIR.match(p))


def months(pair: str) -> list[str]:
    """Months (YYYY-MM) with a monthly file of daily rows: the first is the month of the listing."""
    files = listing(f"data/spot/monthly/klines/{pair}/1d/")[1]
    return sorted(m.group(1) for f in files if (m := re.fullmatch(rf"{pair}-1d-(\d{{4}}-\d{{2}})\.zip", f)))


LIVE_REQUESTS = 6            # 1,000 minutes a request: a little more than four days


def live(pair: str, start: int, end: int | None = None) -> list[Row]:
    """Minute rows from the market data API, from `start` (seconds) to now or `end`: the hours the
    archive does not hold yet (at most LIVE_REQUESTS requests of 1,000 rows). The minute in course
    is left out: its volume is not whole."""
    if not PAIR.match(pair):
        raise ValueError(f"coppia non valida: {pair!r}")
    if API in ("", "OFF", "off"):
        raise StepError("lettura delle ultime ore spenta (XN_BINANCE_API)")
    rows: list[Row] = []
    current = int(now().timestamp()) // 60 * 60
    cursor = start * 1000
    stop = min(end or current, current) * 1000
    for _ in range(LIVE_REQUESTS):
        if cursor >= stop:
            break
        q = urllib.parse.urlencode({"symbol": pair, "interval": "1m", "startTime": cursor, "endTime": stop - 1, "limit": 1000})
        body = fetch_json(f"{API}/api/v3/klines?{q}", timeout=30, retries=1, quiet=True)
        if not isinstance(body, list):
            raise StepError("risposta inattesa dall'API di Binance")
        got = parse("\n".join(",".join(str(x) for x in r) for r in body).encode("ascii"))
        if not got:
            break
        rows += got
        cursor = (got[-1][0] + 60) * 1000
        if len(body) < 1000:
            break
    return [r for r in rows if r[0] < current]
