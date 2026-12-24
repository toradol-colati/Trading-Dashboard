"""HTTP client of the service (standard library only).

Every request is throttled per host, retried with a growing pause on temporary failures
(429, 5xx, timeouts) and never retried on a refusal (403, 404): a refusal is reported as it is.
Responses can be kept on disk for a given time, so that a step that stops half-way resumes
without downloading again.
"""
from __future__ import annotations

import gzip
import hashlib
import json
import os
import re
import socket
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib
from pathlib import Path
from typing import Any

from . import config, inputs
from .util import StepError, log, write_bytes_atomic

# Minimum pause between two requests to the same host, in seconds. The SEC allows 10 requests
# a second; OpenFIGI without a key allows 25 a minute; DefiLlama answers 429 above a few a second.
MIN_INTERVAL = {
    "www.sec.gov": 0.25,
    "data.sec.gov": 0.25,
    "efts.sec.gov": 0.5,
    "api.openfigi.com": 2.6,
    "api.llama.fi": 1.0,
    "stablecoins.llama.fi": 1.0,
    "coins.llama.fi": 1.0,
    "yields.llama.fi": 1.0,
    "query1.finance.yahoo.com": 0.7,
    "zenodo.org": 1.0,
}
DEFAULT_INTERVAL = 0.05
RETRY_STATUS = {408, 425, 429, 500, 502, 503, 504, 520, 521, 522, 524}

_lock = threading.Lock()
_last: dict[str, float] = {}


class HttpError(Exception):
    def __init__(self, status: int, url: str, detail: str = ""):
        super().__init__(f"HTTP {status} da {urllib.parse.urlsplit(url).netloc}{(': ' + detail) if detail else ''}")
        self.status = status
        self.url = url


def _throttle(host: str) -> None:
    gap = MIN_INTERVAL.get(host, DEFAULT_INTERVAL)
    with _lock:
        wait = _last.get(host, 0.0) + gap - time.monotonic()
        _last[host] = max(time.monotonic(), _last.get(host, 0.0) + gap)
    if wait > 0:
        time.sleep(wait)


# The address typed in the page was checked by the API with this same pattern; it is checked again here,
# before it goes into a request header.
CONTACT_EMAIL = re.compile(r"[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9.-]{1,80}\.[A-Za-z]{2,24}")
NO_CONTACT_SHORT = "contatto per la SEC non impostato"
NO_CONTACT = (f"{NO_CONTACT_SHORT}: va scritto nella scheda Controllo di NA 1 "
              "(oppure in SEC_USER_AGENT nel file .env del server)")


def sec_user_agent() -> str:
    """Client name declared to the SEC, or "" when no contact is set. The address typed in the page (NA 1,
    tab Controllo) comes first; otherwise SEC_USER_AGENT of the server ("name address"). The value is
    never written in a log, in a result or in the status of the service."""
    try:
        email = inputs.settings().get("sec_contact_email")
    except ValueError:                       # unreadable settings: the steps that need them say so
        email = None
    if isinstance(email, str) and len(email) <= 120 and CONTACT_EMAIL.fullmatch(email.strip()):
        return f"UGT exam-networks {email.strip()}"
    ua = config.SEC_USER_AGENT
    if ua and "@" in ua and len(ua) <= 200 and all(32 <= ord(c) < 127 for c in ua):
        return ua
    return ""


def sec_headers() -> dict[str, str]:
    """Headers for sec.gov. Without a declared contact the SEC answers 403: better to stop here."""
    ua = sec_user_agent()
    if not ua:
        raise StepError(NO_CONTACT)
    return {"User-Agent": ua, "Accept-Encoding": "gzip, deflate"}


def browser_headers() -> dict[str, str]:
    """Yahoo refuses the default client name of Python and of generic tools."""
    return {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36",
            "Accept": "application/json,text/plain,*/*"}


def _decode(body: bytes, encoding: str | None) -> bytes:
    enc = (encoding or "").lower()
    if enc == "gzip":
        return gzip.decompress(body)
    if enc == "deflate":
        try:
            return zlib.decompress(body)
        except zlib.error:
            return zlib.decompress(body, -zlib.MAX_WBITS)
    return body


def fetch(url: str, *, headers: dict[str, str] | None = None, data: bytes | None = None, method: str | None = None,
          timeout: float = 60, retries: int = 4, quiet: bool = False, pause: float = 3.0, growth: float = 3.0) -> bytes:
    """Body of the response. Raises HttpError on a refusal and after the last failed retry.
    The wait before retry number k is pause * growth ** k seconds, at most 90."""
    host = urllib.parse.urlsplit(url).netloc
    hdrs = {"User-Agent": config.USER_AGENT, "Accept-Encoding": "gzip"}
    hdrs.update(headers or {})
    last: Exception | None = None
    for attempt in range(retries + 1):
        _throttle(host)
        req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return _decode(r.read(), r.headers.get("Content-Encoding"))
        except urllib.error.HTTPError as e:
            status = e.code
            retry_after = e.headers.get("Retry-After") if e.headers else None
            try:
                detail = e.read(300).decode("utf-8", "replace").strip().replace("\n", " ")[:160]
            except Exception:
                detail = ""
            if status not in RETRY_STATUS or attempt == retries:
                raise HttpError(status, url, detail) from None
            wait = min(120.0, float(retry_after)) if (retry_after or "").isdigit() else min(90.0, pause * growth ** attempt)
            last = HttpError(status, url, detail)
        except (urllib.error.URLError, socket.timeout, TimeoutError, ConnectionError, OSError) as e:
            if attempt == retries:
                raise HttpError(0, url, f"non raggiungibile ({getattr(e, 'reason', e)})") from None
            wait = min(90.0, pause * growth ** attempt)
            last = e
        if not quiet:
            log(f"  nuovo tentativo tra {wait:.0f} s per {host}: {last}")
        time.sleep(wait)
    raise HttpError(0, url, str(last))        # not reached


def fetch_json(url: str, **kw: Any) -> Any:
    body = fetch(url, **kw)
    try:
        return json.loads(body)
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise HttpError(0, url, "risposta non in formato JSON") from None


def post_json(url: str, payload: Any, **kw: Any) -> Any:
    headers = dict(kw.pop("headers", None) or {})
    headers["Content-Type"] = "application/json"
    body = fetch(url, data=json.dumps(payload).encode("utf-8"), method="POST", headers=headers, **kw)
    try:
        return json.loads(body)
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise HttpError(0, url, "risposta non in formato JSON") from None


def cache_path(source: str, url: str, suffix: str = "") -> Path:
    key = hashlib.sha1(url.encode("utf-8")).hexdigest()[:20]
    return config.cache(source) / f"{key}{suffix}"


def cached(url: str, source: str, max_age_hours: float, *, name: str | None = None, **kw: Any) -> bytes:
    """Response kept on disk under cache/<source>/ and reused while younger than max_age_hours."""
    path = config.cache(source) / name if name else cache_path(source, url)
    try:
        if time.time() - path.stat().st_mtime < max_age_hours * 3600:
            return path.read_bytes()
    except FileNotFoundError:
        pass
    body = fetch(url, **kw)
    write_bytes_atomic(path, body)
    return body


def cached_json(url: str, source: str, max_age_hours: float, **kw: Any) -> Any:
    body = cached(url, source, max_age_hours, **kw)
    try:
        return json.loads(body)
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise HttpError(0, url, "risposta non in formato JSON") from None


def download(url: str, dest: Path | str, *, headers: dict[str, str] | None = None, timeout: float = 120,
             retries: int = 4, max_bytes: int | None = None, compress: bool = False) -> int:
    """Streams a large file to disk (temporary name, then rename). Returns its size in bytes.
    compress: asks for a gzip transfer and writes the expanded bytes (JSON answers shrink ten times)."""
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    host = urllib.parse.urlsplit(url).netloc
    hdrs = {"User-Agent": config.USER_AGENT}
    if compress:
        hdrs["Accept-Encoding"] = "gzip"
    hdrs.update(headers or {})
    tmp = dest.with_name(f".{dest.name}.part")
    for attempt in range(retries + 1):
        _throttle(host)
        try:
            req = urllib.request.Request(url, headers=hdrs)
            n = wire = 0
            with urllib.request.urlopen(req, timeout=timeout) as r, open(tmp, "wb") as f:
                packed = (r.headers.get("Content-Encoding") or "").lower() in ("gzip", "x-gzip")
                unpack = zlib.decompressobj(16 + zlib.MAX_WBITS) if packed else None
                while True:
                    chunk = r.read(1 << 20)
                    if not chunk:
                        break
                    wire += len(chunk)
                    if unpack is not None:
                        chunk = unpack.decompress(chunk)
                    n += len(chunk)
                    if max_bytes is not None and n > max_bytes:
                        raise StepError(f"file più grande del previsto ({n} byte) da {host}")
                    f.write(chunk)
                if unpack is not None:
                    tail = unpack.flush()
                    n += len(tail)
                    f.write(tail)
                    if not unpack.eof:
                        raise ConnectionError("trasferimento compresso interrotto")
                declared = r.headers.get("Content-Length")
                if declared and declared.isdigit() and int(declared) != wire:
                    raise ConnectionError(f"scaricati {wire} byte su {declared}")
            os.replace(tmp, dest)
            return n
        except urllib.error.HTTPError as e:
            if e.code not in RETRY_STATUS or attempt == retries:
                _unlink(tmp)
                raise HttpError(e.code, url) from None
            pause = min(90.0, 3.0 * 3 ** attempt)
        except StepError:
            _unlink(tmp)
            raise
        except (urllib.error.URLError, socket.timeout, TimeoutError, ConnectionError, OSError, zlib.error) as e:
            if attempt == retries:
                _unlink(tmp)
                raise HttpError(0, url, f"non raggiungibile ({getattr(e, 'reason', e)})") from None
            pause = min(90.0, 3.0 * 3 ** attempt)
        log(f"  nuovo tentativo di scaricamento tra {pause:.0f} s da {host}")
        time.sleep(pause)
    return 0


def _unlink(p: Path) -> None:
    try:
        p.unlink()
    except OSError:
        pass
