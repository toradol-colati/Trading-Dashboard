"""GDELT article list (GAL): one JSON line per article read by GDELT, in files published about
every 15 minutes since January 2020. Fields used: date (time declared by the page), url, domain,
outletName, title, desc, lang, author.

The search service of GDELT (DOC API) refuses automated requests, so the raw files are read
instead. A day is about 190 files and 130 MB: files are processed as they arrive and kept only
when the caller asks (or XN_GDELT_KEEP is set, in development)."""
from __future__ import annotations

import gzip
import io
import json
import os
import zlib
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from typing import Iterator

from . import config
from .http import HttpError, fetch
from .util import UTC, StepError, log, write_bytes_atomic

BASES = ("https://storage.googleapis.com/data.gdeltproject.org/gdeltv3/gal/",
         "https://data.gdeltproject.org/gdeltv3/gal/")
MINUTES = (1, 2, 16, 17, 31, 32, 46, 47)      # minutes of the hour at which files are published


def stamps(day: str) -> list[str]:
    """File names (YYYYMMDDHHMMSS) of one UTC day."""
    d = day.replace("-", "")
    return [f"{d}{h:02d}{m:02d}00" for h in range(24) for m in MINUTES]


def fetch_file(stamp: str, keep: bool | None = None) -> bytes | None:
    """Compressed content of one file; None when the file does not exist (GDELT skips some).
    keep: leave the file in the cache (a step that reads the same hours for two days asks for it)."""
    if keep is None:
        keep = bool(os.environ.get("XN_GDELT_KEEP"))
    path = config.cache("gdelt") / f"{stamp}.gal.json.gz"
    if keep and path.exists():
        return path.read_bytes() or None
    last: Exception | None = None
    for base in BASES:
        try:
            raw = fetch(f"{base}{stamp}.gal.json.gz", timeout=90, retries=3, quiet=True,
                        headers={"Accept-Encoding": "identity"})
            if keep and raw:                 # an empty answer is not a file (and on disk it would say "GDELT skipped it")
                write_bytes_atomic(path, raw)
            return raw
        except HttpError as e:
            if e.status == 404:
                if keep:
                    write_bytes_atomic(path, b"")
                return None
            last = e
    raise last if last else RuntimeError("GDELT non raggiungibile")


class BadFile(StepError):
    """A file that does not open: a transfer damaged on the way, or a page served in its place."""


def drop(stamp: str) -> None:
    """Forgets the copy on disk of a file, so that the next reading asks for it again."""
    (config.cache("gdelt") / f"{stamp}.gal.json.gz").unlink(missing_ok=True)


def parse(raw: bytes) -> Iterator[dict]:
    """The articles of one file. Raises BadFile when the content is not the compressed file it should be."""
    if not raw:
        raise BadFile("file di GDELT vuoto")
    try:
        with gzip.GzipFile(fileobj=io.BytesIO(raw)) as f:
            for line in f:
                try:
                    r = json.loads(line)
                except (json.JSONDecodeError, UnicodeDecodeError):
                    continue
                if isinstance(r, dict) and r.get("title") and r.get("domain"):
                    yield r
    except (OSError, EOFError, zlib.error):
        raise BadFile("file di GDELT illeggibile") from None


def declared_time(r: dict) -> datetime | None:
    """Time declared by the page (UTC), or None."""
    s = str(r.get("date") or "")[:19]
    try:
        return datetime.strptime(s, "%Y-%m-%dT%H:%M:%S").replace(tzinfo=UTC)
    except ValueError:
        return None


def crawl_time(stamp: str) -> datetime:
    return datetime.strptime(stamp, "%Y%m%d%H%M%S").replace(tzinfo=UTC)


def day_files(day: str, threads: int = 8) -> Iterator[tuple[str, bytes | None]]:
    """(stamp, raw content or None) for every file of the day, in time order. A file that cannot
    be downloaded after the retries raises: a day is either complete or not counted."""
    with ThreadPoolExecutor(max_workers=threads) as ex:
        names = stamps(day)
        for stamp, raw in zip(names, ex.map(fetch_file, names)):
            yield stamp, raw


def recent_days(n: int, end: datetime | None = None) -> list[str]:
    """The n complete UTC days before today, oldest first."""
    e = (end or datetime.now(UTC)).date()
    return [(e - timedelta(days=k)).isoformat() for k in range(n, 0, -1)]


if __name__ == "__main__":       # python3 -m xn.gdelt 2026-12-22  -> counts, for a quick check
    import sys
    n = files = missing = size = 0
    for stamp, raw in day_files(sys.argv[1], threads=16):
        if raw is None:
            missing += 1
            continue
        files += 1
        size += len(raw)
        n += sum(1 for _ in parse(raw))
    log(f"{sys.argv[1]}: {files} file, {missing} mancanti, {size / 1e6:.0f} MB, {n} articoli")
