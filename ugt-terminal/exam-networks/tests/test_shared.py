"""The files of the common step as the other steps read them, the values typed in the pages, the disk:
what cannot be read or written is said, and never taken for nothing."""
from __future__ import annotations

import errno
import io
from contextlib import redirect_stdout
from unittest import mock

from xn import config, http, inputs, news, positions, shared
from xn.util import StepError, run_step, write_json

from .support import DataCase


class Shared(DataCase):
    def setUp(self):
        super().setUp()
        self.feed = config.work("feed")

    def test_a_file_never_written_is_empty_and_a_damaged_one_is_not(self):
        self.assertIsNone(shared.read("meta.json"))
        self.assertEqual(shared.table("portfolio.json", "items"), [])
        self.assertEqual(shared.values("watchlist.json", "tickers"), [])
        self.assertEqual(list(shared.rows("news.jsonl")), [])
        (self.feed / "portfolio.json").write_text('{"items": [{"symbol": "BT')
        (self.feed / "watchlist.json").write_text("")
        (self.feed / "news.jsonl").write_text('{"id": 1}\n{"id": 2, "title": "cut he')
        (self.feed / "meta.json").write_bytes(b"\xff\xfe\x00\x00")
        for read in (lambda: shared.table("portfolio.json", "items"), lambda: shared.values("watchlist.json", "tickers"),
                     lambda: list(shared.rows("news.jsonl")), lambda: shared.read("meta.json"), positions.load, news.meta):
            with self.assertRaisesRegex(StepError, r"dati comuni illeggibili \(\S+ danneggiato\): li riscrive il passo «Notizie e posizioni dalla UGT»"):
                read()

    def test_a_file_in_another_shape_is_not_an_empty_one(self):
        for body in ({}, {"items": None}, {"items": {"symbol": "BTC"}}, {"items": ["BTC"]}, []):
            write_json(self.feed / "portfolio.json", body)
            with self.assertRaisesRegex(StepError, "portfolio.json danneggiato"):
                shared.table("portfolio.json", "items")
        write_json(self.feed / "portfolio.json", {"items": []})
        self.assertEqual(shared.table("portfolio.json", "items"), [])
        (self.feed / "news.jsonl").write_text('{"id": 1}\n\n[1, 2]\n')
        with self.assertRaisesRegex(StepError, "news.jsonl danneggiato"):
            list(shared.rows("news.jsonl"))


class Typed(DataCase):
    def test_a_damaged_list_stops_the_step_with_its_name(self):
        self.assertEqual(inputs.items("positions"), [])                        # never written: no position
        (config.INPUT / "positions.json").write_text('{"version": 9, "items": [{"symb')
        with self.assertRaisesRegex(StepError, r"inserimenti illeggibili: il file positions.json è danneggiato.*history.jsonl"):
            inputs.items("positions")
        with self.assertRaises(ValueError):                                    # still what the older callers expect
            inputs.version("positions")
        (config.INPUT / "settings.json").write_text("{")
        self.assertEqual(http.sec_user_agent(), "")                            # the contact is not read; no failure here
        with self.assertRaisesRegex(StepError, "settings.json"):
            inputs.settings()

    def test_an_uploaded_file_that_is_gone_is_said_in_words(self):
        item = {"id": "1", "stored": "abc.csv", "filename": "titoli.csv"}
        with self.assertRaisesRegex(StepError, "^il file non è più tra quelli caricati: va caricato di nuovo$"):
            inputs.file_bytes(item)
        (config.INPUT / "files").mkdir(parents=True, exist_ok=True)
        (config.INPUT / "files" / "abc.csv").write_bytes(b"a,b\n")
        self.assertEqual(inputs.file_bytes(item), b"a,b\n")
        with self.assertRaises(ValueError):
            inputs.file_bytes({"stored": "../positions.json"})


class Disk(DataCase):
    def outcome(self, main) -> tuple[int, str]:
        out = io.StringIO()
        with redirect_stdout(out), self.assertRaises(SystemExit) as stop:
            run_step("selftest", main)
        return stop.exception.code, out.getvalue().strip()

    def test_a_full_disk_is_said_as_a_full_disk(self):
        def full():
            raise OSError(errno.ENOSPC, "No space left on device", "/data/work/x.json")
        code, said = self.outcome(full)
        self.assertEqual((code, said), (2, "STEP_ERROR: scrittura sul disco del server non riuscita (spazio esaurito): il passo non ha salvato il suo lavoro"))

        def read_only():
            raise OSError(errno.EROFS, "Read-only file system")
        self.assertIn("disco in sola lettura", self.outcome(read_only)[1])

    def test_a_download_that_cannot_be_written_is_not_asked_again(self):
        class Body:
            headers: dict = {}

            def __init__(self):
                self.left = [b"x" * 100, b""]

            def read(self, n=-1):
                return self.left.pop(0)

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        asked = []

        def urlopen(req, timeout=None):
            asked.append(req.full_url)
            return Body()

        def fsync(fd):
            raise OSError(errno.ENOSPC, "No space left on device")

        dest = config.DATA / "big.bin"
        with mock.patch("urllib.request.urlopen", urlopen), mock.patch("time.sleep", lambda s: None), mock.patch("os.fsync", fsync):
            with self.assertRaisesRegex(StepError, r"scrittura sul disco del server non riuscita \(spazio esaurito\)"):
                http.download("https://a.example/big", dest)
        self.assertEqual(len(asked), 1)                                        # the source was not at fault
        self.assertNotIn("a.example", http._down)
        self.assertEqual([p.name for p in config.DATA.iterdir() if "big" in p.name], [])
