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
    return gzip.compress("\n".join(json.dumps(r) for r in rows).encode("utf-8") + b"\nnot a json line\n", mtime=0)      # the same bytes at any second


ROWS = [{"title": "Example Bank shares slide after warning on loan losses", "domain": "a.example", "lang": "ENGLISH", "desc": "x"},
        {"title": "", "domain": "b.example"}, {"domain": "c.example"}]


class Files(DataCase):
    def test_lines_that_are_not_articles_are_skipped(self):
        self.assertEqual([r["domain"] for r in gdelt.parse(packed(ROWS))], ["a.example"])

    def test_a_damaged_file_is_said_and_not_read_by_halves(self):
        whole = packed(ROWS * 200)
        for raw in (whole[:len(whole) // 2], b"<html><body>Back soon</body></html>", whole[:-8] + b"12345678", b""):
            with self.assertRaises(gdelt.BadFile):
                list(gdelt.parse(raw))

    def test_an_empty_answer_is_not_kept_as_a_file_that_gdelt_skipped(self):
        stamp = gdelt.stamps("2026-12-20")[0]
        path = config.cache("gdelt") / f"{stamp}.gal.json.gz"
        with mock.patch.object(gdelt, "fetch", return_value=b""):
            self.assertEqual(gdelt.fetch_file(stamp, keep=True), b"")
        self.assertFalse(path.exists())
        with mock.patch.object(gdelt, "fetch", side_effect=gdelt.HttpError(404, "https://x/y")):
            self.assertIsNone(gdelt.fetch_file(stamp, keep=True))
        self.assertEqual(path.read_bytes(), b"")                     # skipped by GDELT: remembered, not asked again

    def write_day(self, day: str, content=lambda stamp: packed(ROWS)) -> list[str]:
        stamps = gdelt.stamps(na4_outlets.shift(day, -1)) + gdelt.stamps(day) + gdelt.stamps(na4_outlets.shift(day, 1))
        for s in stamps:
            (config.cache("gdelt") / f"{s}.gal.json.gz").write_bytes(content(s))
        return stamps

    def test_a_file_damaged_at_the_source_is_asked_again_and_then_counted_as_skipped(self):
        day = "2026-12-20"
        bad = gdelt.stamps(day)[5]
        self.write_day(day, lambda s: packed(ROWS)[:30] if s == bad else packed(ROWS))
        # asked once more at once; the source sends the same damaged file
        with mock.patch.object(gdelt, "fetch", return_value=packed(ROWS)[:30]) as f:
            b = na4_outlets.read_batch(day)
        self.assertEqual((f.call_count, bad in f.call_args[0][0]), (1, True))
        self.assertEqual((b.files_ok, b.files_bad, b.files_missing, b.total), (191, 1, 0, 191))
        self.assertFalse((config.cache("gdelt") / f"{bad}.gal.json.gz").exists())        # never kept: a later reading asks again
        self.assertTrue((config.cache("gdelt") / f"{gdelt.stamps(day)[4]}.gal.json.gz").exists())
        # the damage was on the way: the second transfer is whole, and the file is read
        (config.cache("gdelt") / f"{bad}.gal.json.gz").write_bytes(packed(ROWS)[:30])
        with mock.patch.object(gdelt, "fetch", return_value=packed(ROWS)) as f:
            b = na4_outlets.read_batch(day)
        self.assertEqual((f.call_count, b.files_ok, b.files_bad, b.total), (1, 192, 0, 192))
        self.assertEqual((config.cache("gdelt") / f"{bad}.gal.json.gz").read_bytes(), packed(ROWS))

    def test_a_day_of_files_that_are_not_what_they_were_is_not_counted(self):
        day = "2026-12-20"
        # the source answers every request with nothing: no file of the day is a file
        for s in gdelt.stamps(na4_outlets.shift(day, -1)) + gdelt.stamps(day) + gdelt.stamps(na4_outlets.shift(day, 1)):
            gdelt.drop(s)
        with mock.patch.object(gdelt, "fetch", return_value=b""):
            with self.assertRaisesRegex(StepError, "^solo 0 file leggibili su 192, 192 illeggibili$"):
                na4_outlets.process_day(day)
        self.assertEqual(list(config.cache("gdelt").iterdir()), [])
        # the files open, but the fields of the articles have other names: nothing is read from them
        renamed = packed([{"headline": "Example Bank shares slide", "site": "a.example", "language": "en"}] * 50)
        self.write_day(day, lambda s: renamed)
        with self.assertRaisesRegex(StepError, r"^solo 0 articoli nei file, 0 in inglese e italiano: i file di GDELT non sono più quelli di prima$"):
            na4_outlets.process_day(day)
        self.assertFalse((na4_outlets.days_dir() / f"{day}.meta.json").exists())
        # a thin day is refused by the same rule; with the floor lowered the day is counted and says what it left out
        self.write_day(day, lambda s: b"" if s == gdelt.stamps(day)[7] else packed(ROWS))
        with self.assertRaisesRegex(StepError, "^solo 191 articoli nei file"):
            na4_outlets.process_day(day)
        with mock.patch.object(na4_outlets, "MIN_ARTICLES", 100), mock.patch.object(na4_outlets, "MIN_ARTICLES_LANG", 0):
            meta = na4_outlets.process_day(day)
        self.assertEqual((meta["files"], meta["missing"], meta["unreadable"], meta["articles"]), (191, 1, 0, 191))
