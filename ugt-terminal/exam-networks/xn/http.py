"""HTTP client of the service (standard library only).

Every request is throttled per host, retried with a growing pause on temporary failures
(429, 5xx, a transfer cut half-way) and never retried on a refusal (403, 404): a refusal is
reported as it is. A request left without an answer within its time is asked once more only,
and a host must be reached within a few seconds whatever the time given to its answer.
A host that cannot be connected to, or that left two requests in a row without an answer or
with an error of the server, is not asked again for a few minutes: the other requests of the
step fail at once instead of waiting each its own round of tries, so that a step ends with its
own message well before the time it is given. Responses can be kept on disk for a given time, so that a step that stops
half-way resumes without downloading again; a response in the wrong format is never kept.
"""
from __future__ import annotations

import gzip
import hashlib
import http.client
import json
import os
import re
import socket
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib
from pathlib import Path
from typing import Any

from . import config, inputs
from .util import DISK_ERRORS, StepError, Waiting, disk_message, log, write_bytes_atomic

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

# Failures of the transfer itself, to be tried again: the connection, a body cut before its end, a
# compressed body that does not open.
TEMPORARY = (urllib.error.URLError, socket.timeout, TimeoutError, ConnectionError, OSError, http.client.HTTPException,
             EOFError, zlib.error)
DOWN_MEMORY = 300.0        # seconds during which a host that did not answer is not asked again
DOWN_AFTER = 1             # retries a request must have had before its failure says something about the host
STRIKES = 2                # requests in a row ended without an answer, or on an error of the server, after which the host is left alone
TIMEOUT_TRIES = 2          # times a request is left to wait for an answer that does not come, whatever its retries

CONNECT_TIMEOUT = 20.0     # seconds to reach a host (its proxy, the agreement on the encryption); the time of a request is for its answer

_lock = threading.Lock()
_last: dict[str, float] = {}
_down: dict[str, tuple[float, str]] = {}      # host -> (when it was left alone, why), in this process
_strikes: dict[str, int] = {}                 # host -> requests in a row that ended badly after their tries


class _Reach:
    """A connection made within CONNECT_TIMEOUT whatever the time given to the answer: a network that lets
    nothing through (a Wi-Fi that asks to sign in again, a cable out) costs seconds a try, not minutes."""

    def connect(self):
        whole = self.timeout
        if not isinstance(whole, (int, float)) or whole <= CONNECT_TIMEOUT:
            return super().connect()
        self.timeout = CONNECT_TIMEOUT
        try:
            super().connect()
        finally:
            self.timeout = whole
        self.sock.settimeout(whole)


class _HTTPConnection(_Reach, http.client.HTTPConnection):
    pass


class _HTTPSConnection(_Reach, http.client.HTTPSConnection):
    pass


class _HTTPHandler(urllib.request.HTTPHandler):
    def http_open(self, req):
        return self.do_open(_HTTPConnection, req)


class _HTTPSHandler(urllib.request.HTTPSHandler):
    def __init__(self):
        self._xn_context = ssl.create_default_context()
        super().__init__(context=self._xn_context)

    def https_open(self, req):
        return self.do_open(_HTTPSConnection, req, context=self._xn_context)


# Every request of a step goes through these two (a step is a process of its own; the runner asks nothing).
urllib.request.install_opener(urllib.request.build_opener(_HTTPHandler(), _HTTPSHandler()))


class HttpError(Exception):
    """status 0: no answer, or an answer that could not be read (the detail says which)."""

    def __init__(self, status: int, url: str, detail: str = ""):
        host = urllib.parse.urlsplit(url).netloc
        super().__init__(f"{f'HTTP {status} da {host}' if status else host}{(': ' + detail) if detail else ''}")
        self.status = status
        self.url = url
        self.detail = detail


def _check_up(host: str, url: str) -> None:
    was = _down.get(host)
    if was is None:
        return
    if time.monotonic() - was[0] < DOWN_MEMORY:
        raise HttpError(0, url, f"non raggiungibile poco fa ({was[1]}): richiesta non ripetuta")
    _down.pop(host, None)                    # asked again: one more request that ends badly and it is left alone again


def _mark_down(host: str, how: str, retries: int) -> None:
    if retries >= DOWN_AFTER:
        _down[host] = (time.monotonic(), how)


def _strike(host: str, how: str, retries: int) -> None:
    """One request that ends badly after its tries may be that page alone (a heavy one, a broken one);
    two in a row are the host."""
    if retries >= DOWN_AFTER:
        _strikes[host] = _strikes.get(host, 0) + 1
        if _strikes[host] >= STRIKES:
            _down[host] = (time.monotonic(), how)


def _answered(host: str) -> None:
    _strikes.pop(host, None)


def _is_timeout(e: Exception) -> bool:
    return isinstance(e, TimeoutError) or isinstance(getattr(e, "reason", None), TimeoutError)


def _no_connection(e: Exception) -> bool:
    """The connection itself could not be made (refused, no route, name not found, certificate not accepted):
    that is the host or the network, not one page."""
    reason = getattr(e, "reason", None)
    return isinstance(e, urllib.error.URLError) and isinstance(reason, OSError) and not isinstance(reason, TimeoutError)


def _gave_up(host: str, e: Exception, retries: int) -> str:
    """Records a request that ended without an answer after its tries; returns how, in a few words."""
    how = _how(e)
    if _no_connection(e):
        _mark_down(host, how, retries)
    else:
        _strike(host, how, retries)
    return how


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
        raise Waiting(NO_CONTACT)
    return {"User-Agent": ua, "Accept-Encoding": "gzip, deflate"}


def yahoo_headers() -> dict[str, str]:
    """Yahoo refuses the default client name of Python. The service says what it is, in the form sites expect from a
    program (the first word is the customary one; nothing here passes for a browser). If Yahoo refuses this name too,
    the pages keep the last valid series and say at which day it stops."""
    return {"User-Agent": f"Mozilla/5.0 (compatible; {config.USER_AGENT})", "Accept": "application/json,text/plain,*/*"}


def _how(e: Exception) -> str:
    """A transfer failure in a few words."""
    if isinstance(e, http.client.IncompleteRead):
        return "trasferimento interrotto"
    if isinstance(e, (EOFError, zlib.error, gzip.BadGzipFile)):
        return "risposta compressa illeggibile"
    reason = getattr(e, "reason", e)
    if isinstance(reason, TimeoutError):
        return "nessuna risposta in tempo"
    if isinstance(reason, ConnectionRefusedError):
        return "connessione rifiutata"
    if isinstance(reason, socket.gaierror):
        return "nome del sito non trovato: rete assente?"
    if isinstance(reason, ssl.SSLCertVerificationError):
        return "certificato non riconosciuto: rete che chiede di accedere?"
    return str(reason) or type(e).__name__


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
          timeout: float = 60, retries: int = 4, quiet: bool = False, pause: float = 3.0, growth: float = 3.0,
          break_on_429: bool = True) -> bytes:
    """Body of the response. Raises HttpError on a refusal and after the last failed retry.
    The wait before retry number k is pause * growth ** k seconds, at most 90.
    break_on_429=False: a 429 that outlasts the tries does not stop the next requests to the host (Yahoo
    refuses a share of the requests whatever their pace, and its caller keeps its own memory of it)."""
    host = urllib.parse.urlsplit(url).netloc
    _check_up(host, url)
    hdrs = {"User-Agent": config.USER_AGENT, "Accept-Encoding": "gzip"}
    hdrs.update(headers or {})
    last: Exception | None = None
    timeouts = 0
    for attempt in range(retries + 1):
        _throttle(host)
        req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                body = _decode(r.read(), r.headers.get("Content-Encoding"))
            _answered(host)
            return body
        except urllib.error.HTTPError as e:
            status = e.code
            retry_after = e.headers.get("Retry-After") if e.headers else None
            try:
                detail = e.read(300).decode("utf-8", "replace").strip().replace("\n", " ")[:160]
            except Exception:
                detail = ""
            if status not in RETRY_STATUS or attempt == retries:
                if status == 429:                       # still refused for the pace after all the pauses
                    if break_on_429:
                        _mark_down(host, "troppe richieste (429)", retries)
                elif status >= 500:
                    _strike(host, f"errore del server ({status})", retries)
                else:                                   # the host answers: what it refuses is this request
                    _answered(host)
                raise HttpError(status, url, detail) from None
            wait = min(120.0, float(retry_after)) if (retry_after or "").isdigit() else min(90.0, pause * growth ** attempt)
            last = HttpError(status, url, detail)
        except TEMPORARY as e:
            timeouts += _is_timeout(e)
            if attempt == retries or timeouts >= TIMEOUT_TRIES:
                raise HttpError(0, url, f"non raggiungibile ({_gave_up(host, e, retries)})") from None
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


def cached(url: str, source: str, max_age_hours: float, *, name: str | None = None, valid=None, **kw: Any) -> bytes:
    """Response kept on disk under cache/<source>/ and reused while younger than max_age_hours.
    valid: a function of the body; when it says no (or raises ValueError) the response is not kept and the
    request fails, so that a page of apologies served in place of the data is asked again the next time."""
    path = config.cache(source) / name if name else cache_path(source, url)
    try:
        if time.time() - path.stat().st_mtime < max_age_hours * 3600:
            return path.read_bytes()
    except FileNotFoundError:
        pass
    body = fetch(url, **kw)
    if valid is not None:
        try:
            ok = valid(body)
        except ValueError:
            ok = False
        if not ok:
            raise HttpError(0, url, "risposta in un formato inatteso")
    write_bytes_atomic(path, body)
    return body


def is_json(body: bytes) -> bool:
    json.loads(body)            # a ValueError says no
    return True


def cached_json(url: str, source: str, max_age_hours: float, **kw: Any) -> Any:
    body = cached(url, source, max_age_hours, valid=is_json, **kw)
    try:
        return json.loads(body)
    except (json.JSONDecodeError, UnicodeDecodeError):          # a file on disk damaged afterwards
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
    _check_up(host, url)
    timeouts = 0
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
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, dest)
            _answered(host)
            return n
        except urllib.error.HTTPError as e:
            if e.code not in RETRY_STATUS or attempt == retries:
                _unlink(tmp)
                if e.code == 429:
                    _mark_down(host, "troppe richieste (429)", retries)
                elif e.code >= 500:
                    _strike(host, f"errore del server ({e.code})", retries)
                else:
                    _answered(host)
                raise HttpError(e.code, url) from None
            pause = min(90.0, 3.0 * 3 ** attempt)
        except StepError:
            _unlink(tmp)
            raise
        except TEMPORARY as e:
            if isinstance(e, OSError) and e.errno in DISK_ERRORS:      # the disk of the server, not the source: asking again changes nothing
                _unlink(tmp)
                raise StepError(disk_message(e)) from None
            timeouts += _is_timeout(e)
            if attempt == retries or timeouts >= TIMEOUT_TRIES:
                _unlink(tmp)
                raise HttpError(0, url, f"non raggiungibile ({_gave_up(host, e, retries)})") from None
            pause = min(90.0, 3.0 * 3 ** attempt)
        log(f"  nuovo tentativo di scaricamento tra {pause:.0f} s da {host}")
        time.sleep(pause)
    return 0


def _unlink(p: Path) -> None:
    try:
        p.unlink()
    except OSError:
        pass
