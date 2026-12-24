"""Temporary data folders for the tests: nothing is read from or written to the real volumes."""
import re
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
        try:
            assert_outputs(self, config.DATA)  # whatever a test made a step write is held to the contract with the page
        finally:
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


# What a sentence of the page must not carry: a date as the files write it, a number as the files write it
# (the pages write 1.234,5), the wrong article before a number, a plural after "1", the words of the program.
_COMMAND = re.compile(r"\S+\.(?:py|R)\b[^.;:]*")
# an address and the name of a licence are copied, not written: the day or the point inside them stays as it is
_ADDRESS = re.compile(r"https?://\S+|\bdoi:\S+|\bCC(?:0| BY(?:-[A-Z]{2})*) \d\.\d\b")
_VOWEL = r"(?:8\d{0,2}|11)(?:\.\d{3})*"         # read with a vowel first: otto, ottanta, ottocento, ottomila, undici, undicimila
_END = r"(?![\d%]|[.,]\d)"                      # the whole number ends here and is not a percentage
_FILE_NUMBER = re.compile(r"(?<![\d.,])\d+\.(?:\d{1,2}|\d{4,})(?![\d.])")           # 12.5 and 0.0001: after a point come three digits
_THIN = re.compile("\\d[\u202f\u2009]\\d")
_SLIPS = (
    ("data scritta come nei file", re.compile(r"\b\d{4}-\d{2}-\d{2}\b")),
    ("numero scritto con il punto decimale", _FILE_NUMBER),
    ("spazio al posto del punto tra le migliaia", _THIN),
    ("articolo davanti alla percentuale", re.compile(rf"\b(?:il|del|al|nel|dal|sul) (?:[01]|{_VOWEL})(?:,\d+)?%")),
    ("apostrofo davanti a un numero che non lo vuole", re.compile(rf"\b(?:l|dell|all|nell|dall|sull)'(?!(?:1|{_VOWEL})(?:,\d+)?%)\d[\d.,]*%")),
    ("plurale dopo 1", re.compile(r"(?<![\d.,])\b1 (?:notizie|fondi|giorni|legami|articoli|gruppi|testate|ore|volte|righe|bilanci|titoli|messaggi|"
                                 r"previsioni|autori|posizioni|coppie|casi|schede|storie|fonti|temi|protocolli|società sono|sono|minuti|sedute|clienti|fornitori|concorrenti|"
                                 r"simboli|scenari|annunci|settimane|mesi|anni|parole|punti|prove|famiglie|salti|secondi|divisioni|estrazioni|candidati|"
                                 r"emittenti|errori|avvisi|canali|trimestri|nodi|mercati|dichiarazioni|file caricati|token seguiti|stablecoin seguite)\b")),
    ("articolo plurale davanti a un numero", re.compile(rf"\b(?:[Ii]|[Dd]ei|[Aa]i|[Dd]ai|[Nn]ei|[Ss]ui) {_VOWEL}{_END}"
                                                         rf"|\b(?:[Gg]li|[Dd]egli|[Aa]gli|[Dd]agli|[Nn]egli|[Ss]ugli) (?!{_VOWEL}{_END})[1-9]\d{{0,2}}(?:\.\d{{3}})*{_END}")),
    ("preposizione senza articolo davanti alla percentuale", re.compile(r"\b(?:per|da|di|su|con|tra|fra|in|contro|sotto|sopra|oltre|entro|verso|circa) [\u2212-]?\d[\d.,]*%")),
    ("meno scritto con il trattino", re.compile(r"(?:^|[\s(\u00ab:])-\d")),
    ("parola del programma", re.compile(r"\b(?:None|True|False|null|undefined|NaN|nan)\b")),
)


def slips(text: str) -> list[str]:
    """The names of the slips found in a sentence."""
    plain = _COMMAND.sub("", _ADDRESS.sub("", text))
    return [label for label, rx in _SLIPS if rx.search(plain)]


def assert_prose(case: unittest.TestCase, text, where: str) -> None:
    if not isinstance(text, str):
        return
    plain = _COMMAND.sub("", _ADDRESS.sub("", text))
    for label, rx in _SLIPS:
        m = rx.search(plain)
        case.assertIsNone(m, f"{where}: {label}: {plain[max(0, (m.start() if m else 0) - 60):(m.end() if m else 0) + 40]!r}")


def assert_blocks(case: unittest.TestCase, blocks: list) -> None:
    """The contract with the page: what xn/blocks.py may write and ui/src/exam/net/Blocks.tsx draws."""
    import math

    def finite(x):
        return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)

    def number(x, where):
        case.assertTrue(x is None or finite(x), f"{where}: {x!r}")

    def prose(b):
        """Every sentence of a block, whatever its kind."""
        for key in ("title", "note", "empty", "text", "caption"):
            assert_prose(case, b.get(key), f"{b.get('type')} {b.get('title')!r} {key}")
        for p in b.get("paragraphs") or []:
            assert_prose(case, p, f"text {b.get('title')!r}")
        for k in b.get("items") or []:
            if isinstance(k, dict):
                assert_prose(case, k.get("sub"), f"kpi {k.get('label')!r}")
        for c in b.get("columns") or []:
            assert_prose(case, c.get("help"), f"column {c.get('label')!r}")
        for x in b.get("x") or []:                 # the labels under a chart: a day as the files write it, or a number
            case.assertFalse(isinstance(x, str) and x.startswith("-"), f"series {b.get('title')!r} x: meno scritto con il trattino: {x!r}")
        for r in b.get("rows") or []:
            for d in (r.get("_detail") or []) if isinstance(r, dict) else []:
                assert_prose(case, d.get("text"), f"detail {d.get('label')!r}")

    for b in blocks if isinstance(blocks, list) else []:
        if isinstance(b, dict):
            prose(b)

    case.assertIsInstance(blocks, list)
    for b in blocks:
        kind = b.get("type")
        where = f"{kind} {b.get('title')!r}"
        if kind == "kpis":
            case.assertTrue(b["items"], where)
            for k in b["items"]:
                case.assertTrue(isinstance(k["label"], str) and k["label"], where)
                # a text, or a number the page writes with its own separators, or nothing (drawn as a dash)
                case.assertTrue(k["value"] is None or (isinstance(k["value"], str) and k["value"]) or finite(k["value"]), f"{where}: {k!r}")
                assert_prose(case, k["value"], f"kpi {k['label']!r} value")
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
                        if isinstance(v, str) and kinds[k] == "text":         # a cell of words writes its numbers as a sentence does
                            plain = _ADDRESS.sub("", v)
                            case.assertIsNone(_FILE_NUMBER.search(plain), f"{where}.{k}: numero scritto con il punto decimale: {v!r}")
                            case.assertIsNone(_THIN.search(plain), f"{where}.{k}: spazio al posto del punto tra le migliaia: {v!r}")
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


def assert_outputs(case: unittest.TestCase, data: Path) -> None:
    """Every file of blocks under the folder of the results: the tabs, the pages of one token, their variants."""
    for path in sorted((Path(data) / "out").glob("*/*.json")):
        with open(path, encoding="utf-8") as f:
            body = json.load(f)
        if not isinstance(body, dict) or "blocks" not in body:
            continue
        with case.subTest(file=f"{path.parent.name}/{path.name}"):
            assert_blocks(case, body["blocks"])
            for v in body.get("variants") or []:
                if isinstance(v, dict) and "blocks" in v:
                    assert_blocks(case, v["blocks"])
    # what a step says of itself is read in the page too: its closing line and its warnings
    for path in sorted((Path(data) / "work" / "_results").glob("*.json")):
        with open(path, encoding="utf-8") as f:
            body = json.load(f)
        with case.subTest(result=path.name):
            assert_prose(case, body.get("message"), f"{path.stem} message")
            for w in body.get("warnings") or []:
                assert_prose(case, w, f"{path.stem} warning")
