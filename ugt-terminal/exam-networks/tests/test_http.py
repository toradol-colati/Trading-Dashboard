"""The client of the service: what is tried again, what is not, what is kept on disk."""
from __future__ import annotations

import gzip
import io
import re
import socket
import unittest
import urllib.error
from http.client import IncompleteRead
from pathlib import Path
from unittest import mock

from xn import config, http
from xn.http import HttpError

from .support import DataCase


class Answer:
    def __init__(self, body: bytes = b"", encoding: str | None = None, cut: bool = False):
        self._body, self._cut = io.BytesIO(body), cut
        self.headers = {"Content-Encoding": encoding} if encoding else {}

    def read(self, n: int = -1) -> bytes:
        if self._cut:
            raise IncompleteRead(b"half")
        return self._body.read(n)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def status(code: int, headers: dict | None = None):
    return urllib.error.HTTPError("http://x", code, "x", headers or {}, io.BytesIO(b"no"))


class Wire(DataCase):
    """The requests as they really leave: a small server on this machine, no stand-in for urlopen."""

    def setUp(self):
        super().setUp()
        import threading
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
        release = self.release = threading.Event()

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                if self.path == "/slow":
                    release.wait(5)
                body = gzip.compress(b"ciao") if self.path == "/packed" else b"ciao"
                self.send_response(200)
                if self.path == "/packed":
                    self.send_header("Content-Encoding", "gzip")
                self.send_header("Content-Length", str(len(body)))
                try:
                    self.end_headers()
                    self.wfile.write(body)
                except OSError:                # the client gave up waiting: that is the test
                    pass

            def log_message(self, *a):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"
        self.patches = [mock.patch.dict("os.environ", {"no_proxy": "127.0.0.1", "NO_PROXY": "127.0.0.1"}),
                        mock.patch.object(http, "DEFAULT_INTERVAL", 0.0), mock.patch("time.sleep", lambda s: None)]
        for p in self.patches:
            p.start()

    def tearDown(self):
        self.release.set()
        self.server.shutdown()
        self.server.server_close()
        for p in self.patches:
            p.stop()
        super().tearDown()

    def test_a_request_goes_out_and_comes_back(self):
        self.assertEqual(http.fetch(f"{self.base}/plain", retries=0), b"ciao")
        self.assertEqual(http.fetch(f"{self.base}/packed", retries=0), b"ciao")
        self.assertEqual(http.download(f"{self.base}/plain", config.DATA / "f.bin", retries=0), 4)
        self.assertEqual((config.DATA / "f.bin").read_bytes(), b"ciao")

    def test_an_answer_that_does_not_come_is_said_in_words(self):
        with self.assertRaisesRegex(HttpError, r"^127\.0\.0\.1:\d+: non raggiungibile \(nessuna risposta in tempo\)$"):
            http.fetch(f"{self.base}/slow", timeout=0.3, retries=0, quiet=True)

    def test_a_closed_door_is_said_in_words(self):
        port = self.server.server_address[1]
        self.server.shutdown()
        self.server.server_close()
        with self.assertRaisesRegex(HttpError, r"non raggiungibile \(connessione rifiutata\)"):
            http.fetch(f"http://127.0.0.1:{port}/x", retries=0, quiet=True)
        # the other two that a network asking to sign in again produces (built by hand: no name is looked up in a test)
        import ssl
        self.assertEqual(http._how(urllib.error.URLError(socket.gaierror(-2, "Name or service not known"))),
                         "nome del sito non trovato: rete assente?")
        self.assertEqual(http._how(urllib.error.URLError(ssl.SSLCertVerificationError(1, "certificate verify failed"))),
                         "certificato non riconosciuto: rete che chiede di accedere?")
        self.assertEqual(http._how(urllib.error.URLError(OSError(101, "Network is unreachable"))), "[Errno 101] Network is unreachable")

    def test_the_host_is_reached_in_seconds_and_the_answer_waited_for_as_long_as_given(self):
        seen = {}

        class Sock:
            def settimeout(self, t):
                seen["answer"] = t

            def setsockopt(self, *a):
                pass

        def create(address, timeout, source):
            seen["reach"] = timeout
            return Sock()

        conn = http._HTTPConnection("a.example", timeout=300)
        conn._create_connection = create
        conn.connect()
        self.assertEqual(seen, {"reach": http.CONNECT_TIMEOUT, "answer": 300})
        self.assertEqual(conn.timeout, 300)
        seen.clear()
        conn = http._HTTPConnection("a.example", timeout=5)             # a shorter time asked for is kept as it is
        conn._create_connection = create
        conn.connect()
        self.assertEqual(seen, {"reach": 5})
        # a connection that fails leaves the time of the answer as it was
        conn = http._HTTPSConnection("a.example", timeout=120)

        def refuse(address, timeout, source):
            seen["reach"] = timeout
            raise ConnectionRefusedError(111, "Connection refused")

        conn._create_connection = refuse
        with self.assertRaises(ConnectionRefusedError):
            conn.connect()
        self.assertEqual((seen["reach"], conn.timeout), (http.CONNECT_TIMEOUT, 120))


class Client(DataCase):
    def setUp(self):
        super().setUp()
        self.script: list = []                 # what the source does at each request: an Answer or an exception
        self.asked: list[str] = []
        self.patches = [mock.patch("urllib.request.urlopen", self.urlopen), mock.patch("time.sleep", lambda s: None),
                        mock.patch.object(http, "MIN_INTERVAL", {}), mock.patch.object(http, "DEFAULT_INTERVAL", 0.0)]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        super().tearDown()

    def urlopen(self, req, timeout=None):
        self.asked.append(req.full_url)
        step = self.script.pop(0)
        if isinstance(step, BaseException):
            raise step
        return step

    def test_a_temporary_failure_is_tried_again_and_a_refusal_is_not(self):
        self.script = [status(503), socket.timeout("timed out"), Answer(b"ok")]
        self.assertEqual(http.fetch("https://a.example/x", quiet=True), b"ok")
        self.assertEqual(len(self.asked), 3)
        for code in (403, 404):
            self.script = [status(code), Answer(b"never")]
            with self.assertRaises(HttpError) as e:
                http.fetch("https://a.example/x", quiet=True)
            self.assertEqual(e.exception.status, code)
            self.assertEqual(len(self.script), 1)                      # asked once

    def test_a_transfer_cut_half_way_is_tried_again(self):
        self.script = [Answer(cut=True), Answer(gzip.compress(b"x" * 5000)[:30], "gzip"), Answer(gzip.compress(b"whole"), "gzip")]
        self.assertEqual(http.fetch("https://a.example/x", quiet=True), b"whole")
        self.script = [Answer(cut=True)] * 3
        with self.assertRaisesRegex(HttpError, "trasferimento interrotto"):
            http.fetch("https://b.example/x", retries=2, quiet=True)
        self.script = [Answer(b"not gzip at all", "gzip") for _ in range(2)]
        with self.assertRaisesRegex(HttpError, "risposta compressa illeggibile"):
            http.fetch("https://c.example/x", retries=1, quiet=True)

    def test_a_host_that_cannot_be_connected_to_is_not_asked_again_for_a_while(self):
        refused = urllib.error.URLError(ConnectionRefusedError(111, "Connection refused"))
        self.script = [refused] * 5
        with self.assertRaisesRegex(HttpError, r"non raggiungibile \("):
            http.fetch("https://a.example/one", quiet=True)
        self.assertEqual(len(self.asked), 5)
        with self.assertRaisesRegex(HttpError, "non raggiungibile poco fa .*richiesta non ripetuta"):
            http.fetch("https://a.example/two", quiet=True)
        with self.assertRaisesRegex(HttpError, "richiesta non ripetuta"):
            http.download("https://a.example/file", config.DATA / "file")
        self.assertEqual(len(self.asked), 5)                           # not asked
        self.script = [Answer(b"other host")]
        self.assertEqual(http.fetch("https://b.example/x", quiet=True), b"other host")
        # when the time has passed it is asked again
        when, how = http._down["a.example"]
        http._down["a.example"] = (when - http.DOWN_MEMORY - 1, how)
        self.script = [Answer(b"back")]
        self.assertEqual(http.fetch("https://a.example/two", quiet=True), b"back")
        self.assertNotIn("a.example", http._down)

    def test_transfers_that_fail_say_something_about_the_host_only_twice_in_a_row(self):
        self.script = [Answer(cut=True) for _ in range(4)]
        with self.assertRaises(HttpError):
            http.fetch("https://a.example/heavy", retries=1, quiet=True)          # a page too heavy for the line: that page alone
        self.assertNotIn("a.example", http._down)
        with self.assertRaises(HttpError):
            http.fetch("https://a.example/heavy-too", retries=1, quiet=True)
        self.assertEqual(self.script, [])
        with self.assertRaisesRegex(HttpError, r"non raggiungibile poco fa \(trasferimento interrotto\)"):
            http.fetch("https://a.example/light", retries=1, quiet=True)
        # with an answer in between the count starts again
        self.script = [Answer(cut=True), Answer(cut=True), Answer(b"ok"), Answer(cut=True), Answer(cut=True)]
        for page, fails in (("one", True), ("two", False), ("three", True)):
            if fails:
                with self.assertRaises(HttpError):
                    http.fetch(f"https://b.example/{page}", retries=1, quiet=True)
            else:
                self.assertEqual(http.fetch(f"https://b.example/{page}", retries=1, quiet=True), b"ok")
        self.assertNotIn("b.example", http._down)

    def test_a_request_left_without_an_answer_is_asked_once_more_only(self):
        self.script = [socket.timeout("timed out"), urllib.error.URLError(TimeoutError("timed out")), Answer(b"never")]
        with self.assertRaisesRegex(HttpError, r"non raggiungibile \(nessuna risposta in tempo\)"):
            http.fetch("https://a.example/slow", retries=4, quiet=True)
        self.assertEqual(len(self.asked), 2)                           # not five waits of a minute each
        self.script = [socket.timeout("timed out"), status(503), Answer(b"ok")]
        self.assertEqual(http.fetch("https://b.example/x", retries=4, quiet=True), b"ok")
        self.script = [socket.timeout("timed out")] * 2
        with self.assertRaises(HttpError):
            http.download("https://c.example/big", config.DATA / "big.bin")
        self.assertEqual(self.script, [])

    def test_one_failed_request_with_no_retries_says_nothing_about_the_host(self):
        self.script = [socket.timeout("timed out"), Answer(b"ok")]
        with self.assertRaises(HttpError):
            http.fetch("https://a.example/x", retries=0, quiet=True)
        self.assertEqual(http.fetch("https://a.example/y", retries=0, quiet=True), b"ok")

    def test_too_many_requests_after_all_the_pauses_stops_the_asking(self):
        self.script = [status(429, {"Retry-After": "2"})] * 3
        with self.assertRaises(HttpError) as e:
            http.fetch("https://a.example/x", retries=2, quiet=True)
        self.assertEqual(e.exception.status, 429)
        with self.assertRaisesRegex(HttpError, r"troppe richieste \(429\)"):
            http.fetch("https://a.example/y", quiet=True)
        self.script = [status(500)] * 3                                  # a broken page is not a host that does not answer
        with self.assertRaises(HttpError):
            http.fetch("https://b.example/x", retries=2, quiet=True)
        self.script = [Answer(b"ok")]
        self.assertEqual(http.fetch("https://b.example/y", quiet=True), b"ok")
        # a caller that keeps its own memory of the refusals (Yahoo) goes on asking
        self.script = [status(429)] * 3 + [Answer(b"ok")]
        with self.assertRaises(HttpError):
            http.fetch("https://c.example/x", retries=2, quiet=True, break_on_429=False)
        self.assertEqual(http.fetch("https://c.example/y", retries=0, quiet=True), b"ok")

    def test_a_server_that_fails_every_request_is_left_alone(self):
        self.script = [status(503)] * 2 + [Answer(b"ok")] + [status(503)] * 4
        with self.assertRaises(HttpError):
            http.fetch("https://a.example/one", retries=1, quiet=True)
        self.assertEqual(http.fetch("https://a.example/two", retries=1, quiet=True), b"ok")      # one page alone says nothing: asked, and it answers
        for page in ("three", "four"):
            with self.assertRaises(HttpError) as e:
                http.fetch(f"https://a.example/{page}", retries=1, quiet=True)
            self.assertEqual(e.exception.status, 503)
        self.assertEqual(self.script, [])
        with self.assertRaisesRegex(HttpError, r"non raggiungibile poco fa \(errore del server \(503\)\): richiesta non ripetuta"):
            http.fetch("https://a.example/five", retries=1, quiet=True)
        # a refusal of one request (404) between two errors is an answer of the host: the count starts again
        self.script = [status(500)] * 2 + [status(404)] + [status(500)] * 2 + [Answer(b"ok")]
        for page, code in (("one", 500), ("two", 404), ("three", 500)):
            with self.assertRaises(HttpError) as e:
                http.fetch(f"https://b.example/{page}", retries=1, quiet=True)
            self.assertEqual(e.exception.status, code)
        self.assertEqual(http.fetch("https://b.example/four", quiet=True), b"ok")

    def test_a_response_in_the_wrong_format_is_never_kept(self):
        page = b"<html><body>Back soon</body></html>"
        self.script = [Answer(page)]
        with self.assertRaisesRegex(HttpError, "formato inatteso"):
            http.cached_json("https://a.example/list", "prova", 24)
        self.assertEqual(list(config.cache("prova").iterdir()), [])
        self.script = [Answer(b'{"a": 1}')]
        self.assertEqual(http.cached_json("https://a.example/list", "prova", 24), {"a": 1})
        self.assertEqual(http.cached_json("https://a.example/list", "prova", 24), {"a": 1})     # from the disk: nothing asked
        self.assertEqual(self.script, [])
        self.script = [Answer(page), Answer(b"<feed/>")]
        with self.assertRaisesRegex(HttpError, "formato inatteso"):
            http.cached("https://a.example/feed", "prova", 24, name="feed.xml", valid=lambda b: b.startswith(b"<feed"))
        self.assertFalse((config.cache("prova") / "feed.xml").exists())
        self.assertEqual(http.cached("https://a.example/feed", "prova", 24, name="feed.xml", valid=lambda b: b.startswith(b"<feed")), b"<feed/>")

    def test_a_download_cut_half_way_leaves_no_file(self):
        self.script = [Answer(cut=True)] * 2
        with self.assertRaisesRegex(HttpError, "trasferimento interrotto"):
            http.download("https://a.example/big", config.DATA / "big.bin", retries=1)
        self.assertEqual([p.name for p in config.DATA.iterdir() if "big" in p.name], [])
        self.script = [Answer(b"12345")]
        self.assertEqual(http.download("https://b.example/big", config.DATA / "big.bin", retries=1), 5)
        self.assertEqual((config.DATA / "big.bin").read_bytes(), b"12345")


class Names(unittest.TestCase):
    def test_the_service_never_passes_for_a_browser(self):
        # a source that refuses programs is left alone, not deceived
        name = http.yahoo_headers()["User-Agent"]
        self.assertIn(config.USER_AGENT, name)
        browser = re.compile(r"AppleWebKit|Chrome/|Safari/|Firefox/|Gecko/|Edg/|Windows NT|Macintosh|X11;")
        self.assertIsNone(browser.search(name))
        root = Path(__file__).resolve().parent.parent
        for folder in ("xn", "tools", "r"):
            for path in sorted((root / folder).rglob("*")):
                if path.suffix in (".py", ".R"):
                    self.assertIsNone(browser.search(path.read_text(encoding="utf-8")), path.name)

