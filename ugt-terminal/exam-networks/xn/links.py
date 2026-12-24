"""NA 2 - the links as they are kept: the ones read in the reports and the ones written in a file.

work/na2/reports/<TICKER>.json    one file per company whose annual report was read: which report, and the
                                   links the rules of xn.na2 state in it (written by the step na2_links)
files uploaded in the tab Legami   purpose na2_links: a table with the columns source, target, type and,
                                   if wanted, note; one link per row, added by who uses UGT

A link "A -> B, kind" has a direction: A states it. It says something about B as well (who is named as a
customer buys from who writes), so partners() reads every link both ways: for each company, the companies
it is tied to and what each of them is for it.
"""
from __future__ import annotations

import re

from . import config, funds, inputs
from .na2 import KINDS
from .util import StepError, read_json, write_json

MIRROR = {"customer": "supplier", "supplier": "customer", "competitor": "competitor"}
# what the linked company is for the one in the news
ROLE = {"customer": "cliente", "supplier": "fornitore", "competitor": "concorrente"}
TYPES = {"customer": "customer", "cliente": "customer", "client": "customer", "supplier": "supplier", "fornitore": "supplier",
         "vendor": "supplier", "competitor": "competitor", "concorrente": "competitor"}
COLUMNS = {"source": {"source", "da", "from", "societa", "società", "company"}, "target": {"target", "a", "to", "collegata", "partner"},
           "type": {"type", "tipo", "kind", "legame", "relazione"}, "note": {"note", "nota", "notes", "fonte"}}
MAX_FILE_LINKS = 5000
_TICKER = re.compile(r"[A-Z0-9][A-Z0-9.\-]{0,11}")


# ------------------------------------------------------------------------------------------
# reports
# ------------------------------------------------------------------------------------------
def _folder():
    p = config.work("na2") / "reports"
    p.mkdir(parents=True, exist_ok=True)
    return p


def _file(ticker: str):
    return _folder() / (re.sub(r"[^A-Z0-9]", "_", ticker.upper()) + ".json")


def save_report(report: dict) -> None:
    write_json(_file(report["ticker"]), report, digits=None)


def reports() -> dict[str, dict]:
    """Ticker -> what was read for that company. A file that cannot be read is skipped: the step reads the
    report again."""
    out: dict[str, dict] = {}
    for path in sorted(_folder().glob("*.json")):
        try:
            r = read_json(path, None)
        except ValueError:
            continue
        if isinstance(r, dict) and r.get("ticker") and isinstance(r.get("links"), list):
            out[str(r["ticker"])] = r
    return out


# ------------------------------------------------------------------------------------------
# links written in a file
# ------------------------------------------------------------------------------------------
def _header(rows: list[list[str]]) -> tuple[int, dict[str, int]]:
    for i, row in enumerate(rows[:20]):
        cols: dict[str, int] = {}
        for j, cell in enumerate(row):
            word = str(cell or "").strip().lower()
            for what, words in COLUMNS.items():
                if word in words and what not in cols:
                    cols[what] = j
        if {"source", "target", "type"} <= set(cols):
            return i, cols
    raise StepError("nel file non c'è una riga di intestazione con le colonne source, target e type")


def read_file(rows: list[list[str]]) -> tuple[list[dict], list[str]]:
    """(links, reasons of the rows left out) of a table source, target, type[, note]."""
    start, cols = _header(rows)
    out: list[dict] = []
    refused: list[str] = []
    seen: set[tuple[str, str, str]] = set()

    def cell(row: list[str], what: str) -> str:
        j = cols.get(what)
        return str(row[j] or "").strip() if j is not None and j < len(row) else ""

    for n, row in enumerate(rows[start + 1:], start + 2):
        if not any(str(c or "").strip() for c in row):
            continue
        source, target, kind = cell(row, "source").upper(), cell(row, "target").upper(), TYPES.get(cell(row, "type").lower())
        why = None
        if not _TICKER.fullmatch(source) or not _TICKER.fullmatch(target):
            why = "ticker mancante o non valido"
        elif kind is None:
            why = f"tipo sconosciuto «{cell(row, 'type')[:20]}» (customer, supplier o competitor)"
        elif source == target:
            why = "una società legata a se stessa"
        if why:
            refused.append(f"riga {n}: {why}")
            continue
        if (source, target, kind) in seen:
            continue
        seen.add((source, target, kind))
        out.append({"source": source, "target": target, "kind": kind, "note": cell(row, "note")[:200]})
        if len(out) > MAX_FILE_LINKS:
            raise StepError(f"troppi legami in un file: il limite è {MAX_FILE_LINKS}")
    return out, refused


def imported() -> tuple[list[dict], list[dict]]:
    """Links of the files uploaded in the tab Legami and one row per file with what was read from it."""
    out: list[dict] = []
    files: list[dict] = []
    for item in sorted((f for f in inputs.items("files") if f.get("purpose") == "na2_links"), key=lambda f: str(f.get("created_at") or "")):
        row = {"id": item.get("id"), "filename": str(item.get("filename") or ""), "created_at": str(item.get("created_at") or ""),
               "links": 0, "refused": [], "error": None}
        try:
            links, row["refused"] = read_file(funds.read_rows(inputs.file_path(item).read_bytes(), row["filename"]))
            row["links"] = len(links)
            for link in links:
                out.append(dict(link, origin="file", file=row["filename"], filed=row["created_at"][:10]))
        except (StepError, OSError, ValueError) as e:
            row["error"] = str(e)
        files.append(row)
    return out, files


# ------------------------------------------------------------------------------------------
# all the links
# ------------------------------------------------------------------------------------------
def all_links(stored: dict[str, dict] | None = None, extra: list[dict] | None = None) -> list[dict]:
    """Every link once (who writes, who is named, kind): the ones of the reports, then the ones of the files
    that no report states. Each: source, target, kind, origin ("bilancio" or "file") and what its origin
    gives (filed, since, form, url, sentence, named for a report; file, note, filed for a file)."""
    stored = reports() if stored is None else stored
    out: list[dict] = []
    seen: set[tuple[str, str, str]] = set()
    for ticker in sorted(stored):
        r = stored[ticker]
        for link in r["links"]:
            key = (ticker, str(link.get("target")), str(link.get("kind")))
            if key in seen or key[2] not in KINDS or key[0] == key[1]:
                continue
            seen.add(key)
            out.append({"source": ticker, "target": key[1], "kind": key[2], "origin": "bilancio", "filed": r.get("filed"), "form": r.get("form"),
                        "since": link.get("since") or r.get("filed"), "url": r.get("url"), "sentence": link.get("sentence") or "",
                        "named": link.get("named") or ""})
    for link in (imported()[0] if extra is None else extra):
        key = (link["source"], link["target"], link["kind"])
        if key not in seen:
            seen.add(key)
            out.append(link)
    return out


def partners(links: list[dict]) -> dict[str, dict[str, list[dict]]]:
    """Company -> linked company -> what the linked one is for it, once per statement:
    {role (customer, supplier, competitor), by (who states it), link}."""
    out: dict[str, dict[str, list[dict]]] = {}
    for link in links:
        a, b, kind = link["source"], link["target"], link["kind"]
        out.setdefault(a, {}).setdefault(b, []).append({"role": kind, "by": a, "link": link})
        out.setdefault(b, {}).setdefault(a, []).append({"role": MIRROR[kind], "by": a, "link": link})
    return out


def roles(statements: list[dict]) -> list[str]:
    """The roles of a linked company, each once, in the order customer, supplier, competitor."""
    have = {s["role"] for s in statements}
    return [k for k in KINDS if k in have]
