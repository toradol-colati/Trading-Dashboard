"""The files of GDELT: what is read, and what happens when a file arrives damaged."""
from __future__ import annotations

import gzip
import json
from unittest import mock

from xn import config, gdelt
from xn.steps import na4_outlets
from xn.util import StepError

from .support import DataCase


def packed(rows: list[dict]) -> bytes:
    return gzip.compress("\n".join(json.dumps(r) for r in rows).encode("utf-8") + b"\nnot a json line\n")


ROWS = [{"title": "Example Bank shares slide after warning on loan losses", "domain": "a.example", "lang": "ENGLISH", "desc": "x"},
        {"title": "", "domain": "b.example"}, {"domain": "c.example"}]


class Files(DataCase):
    def test_lines_that_are_not_articles_are_skipped(self):
        self.assertEqual([r["domain"] for r in gdelt.parse(packed(ROWS))], ["a.example"])

    def test_a_damaged_file_is_said_and_not_read_by_halves(self):
        whole = packed(ROWS * 200)
        for raw in (whole[:len(whole) // 2], b"<html><body>Back soon</body></html>", whole[:-8] + b"12345678"):
            with self.assertRaises(gdelt.BadFile):
                list(gdelt.parse(raw))
        self.assertEqual(list(gdelt.parse(b"")), [])                 # an empty file is a file without articles

    def test_the_day_with_a_damaged_file_is_not_counted_and_the_file_is_asked_again(self):
        day = "2026-12-20"
        stamps = gdelt.stamps("2026-12-19") + gdelt.stamps(day) + gdelt.stamps("2026-12-21")
        bad = gdelt.stamps(day)[5]
        for s in stamps:
            (config.cache("gdelt") / f"{s}.gal.json.gz").write_bytes(packed(ROWS)[:30] if s == bad else packed(ROWS))
        with mock.patch.object(gdelt, "fetch", side_effect=AssertionError("i file sono su disco")):
            with self.assertRaisesRegex(StepError, f"file di GDELT illeggibile \\({bad}\\): sarà scaricato di nuovo"):
                na4_outlets.read_batch(day)
        self.assertFalse((config.cache("gdelt") / f"{bad}.gal.json.gz").exists())
        self.assertTrue((config.cache("gdelt") / f"{gdelt.stamps(day)[4]}.gal.json.gz").exists())
