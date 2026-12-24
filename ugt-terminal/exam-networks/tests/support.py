"""Temporary data folders for the tests: nothing is read from or written to the real volumes."""
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from xn import config


class DataCase(unittest.TestCase):
    """A test with its own /data and /input."""

    def setUp(self):
        self._old = (config.DATA, config.INPUT)
        self.tmp = Path(tempfile.mkdtemp(prefix="xn-test-"))
        config.DATA = self.tmp / "data"
        config.INPUT = self.tmp / "input"
        config.DATA.mkdir()
        config.INPUT.mkdir()

    def tearDown(self):
        config.DATA, config.INPUT = self._old
        shutil.rmtree(self.tmp, ignore_errors=True)

    def tab(self, project: str, tab: str) -> dict:
        with open(config.DATA / "out" / project / f"tab-{tab}.json", encoding="utf-8") as f:
            return json.load(f)

    def result(self, step: str) -> dict:
        with open(config.DATA / "work" / "_results" / f"{step}.json", encoding="utf-8") as f:
            return json.load(f)

    @staticmethod
    def blocks(tab: dict, kind: str) -> list[dict]:
        return [b for b in tab["blocks"] if b["type"] == kind]

    @staticmethod
    def table(tab: dict, title_start: str) -> dict:
        for b in tab["blocks"]:
            if b["type"] == "table" and b["title"].startswith(title_start):
                return b
        raise AssertionError(f"tabella non trovata: {title_start}")

    @staticmethod
    def kpi(tab: dict, label_start: str):
        for b in tab["blocks"]:
            if b["type"] == "kpis":
                for k in b["items"]:
                    if k["label"].startswith(label_start):
                        return k["value"]
        raise AssertionError(f"numero non trovato: {label_start}")
