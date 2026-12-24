"""Temporary data folders for the tests: nothing is read from or written to the real volumes."""
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from xn import config, http, sec


class DataCase(unittest.TestCase):
    """A test with its own /data and /input."""

    def setUp(self):
        http._down.clear()                     # a host found unreachable by another test is asked again
        http._strikes.clear()
        self._old = (config.DATA, config.INPUT, sec.MIN_LIST_ROWS)
        sec.MIN_LIST_ROWS = 1                  # the lists of the SEC written by hand for the tests hold a few rows
        self.tmp = Path(tempfile.mkdtemp(prefix="xn-test-"))
        config.DATA = self.tmp / "data"
        config.INPUT = self.tmp / "input"
        config.DATA.mkdir()
        config.INPUT.mkdir()

    def tearDown(self):
        config.DATA, config.INPUT, sec.MIN_LIST_ROWS = self._old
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


KINDS = {"text", "mono", "int", "num", "pct", "eur", "usd", "date", "when", "link", "badge", "chips", "bar"}
NUMERIC = {"int", "num", "pct", "eur", "usd", "bar"}
TONES = {None, "good", "warn", "bad", "muted", "info", "error"}


def assert_blocks(case: unittest.TestCase, blocks: list) -> None:
    """The contract with the page: what xn/blocks.py may write and ui/src/exam/net/Blocks.tsx draws."""
    import math

    def number(x, where):
        case.assertTrue(x is None or (isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)), f"{where}: {x!r}")

    case.assertIsInstance(blocks, list)
    for b in blocks:
        kind = b.get("type")
        where = f"{kind} {b.get('title')!r}"
        if kind == "kpis":
            case.assertTrue(b["items"], where)
            for k in b["items"]:
                case.assertTrue(isinstance(k["label"], str) and k["label"], where)
                case.assertTrue(isinstance(k["value"], str) and k["value"], f"{where}: {k!r}")
                case.assertIn(k.get("tone"), TONES, where)
        elif kind == "table":
            keys = set()
            for c in b["columns"]:
                case.assertIn(c["kind"], KINDS, where)
                case.assertTrue(c["key"] and isinstance(c["label"], str), where)
                keys.add(c["key"])
            kinds = {c["key"]: c["kind"] for c in b["columns"]}
            if b.get("sort"):
                case.assertIn(b["sort"], keys, where)
            for r in b["rows"]:
                case.assertLessEqual(set(r) - {"_detail", "_tone"}, keys, where)
                for k, v in r.items():
                    if k == "_detail":
                        for d in v:
                            case.assertTrue(isinstance(d["label"], str) and isinstance(d["text"], str) and d["text"], f"{where}: {d!r}")
                    elif k == "_tone":
                        case.assertIn(v, TONES, where)
                    elif kinds[k] in NUMERIC:
                        number(v, f"{where}.{k}")
                    elif kinds[k] == "badge":
                        case.assertTrue(v is None or (isinstance(v["label"], str) and v.get("tone") in TONES), f"{where}.{k}: {v!r}")
                    elif kinds[k] == "link":
                        case.assertTrue(v is None or (str(v["href"]).startswith(("https://", "#")) and v["label"]), f"{where}.{k}: {v!r}")
                    elif kinds[k] == "chips":
                        case.assertTrue(v is None or all(isinstance(x, str) or (isinstance(x["label"], str) and x.get("tone") in TONES) for x in v),
                                        f"{where}.{k}: {v!r}")
                    else:
                        case.assertTrue(v is None or isinstance(v, str), f"{where}.{k}: {v!r}")
        elif kind == "text":
            case.assertTrue(b["paragraphs"] and all(isinstance(x, str) and x for x in b["paragraphs"]), where)
        elif kind == "notice":
            case.assertTrue(isinstance(b["text"], str) and b["text"], where)
            case.assertIn(b.get("tone"), {"info", "warn", "error"}, where)
        elif kind == "network":
            ids = set()
            for n in b["nodes"]:
                case.assertTrue(n["id"] not in ids and isinstance(n["label"], str), where)
                ids.add(n["id"])
                for k in ("x", "y", "size"):
                    case.assertTrue(isinstance(n[k], (int, float)) and 0 <= n[k] <= 1, f"{where}: {n!r}")
            for e in b["edges"]:
                case.assertTrue(e["s"] in ids and e["t"] in ids and 0 <= e["w"] <= 1, f"{where}: {e!r}")
            for c in b.get("captions") or []:
                case.assertTrue(0 <= c["x"] <= 1 and 0 <= c["y"] <= 1 and c["text"], f"{where}: {c!r}")
        elif kind in ("bars", "series"):
            case.assertTrue(isinstance(b.get("title"), str), where)
        else:
            case.fail(f"blocco sconosciuto: {b!r}")
