"""Building blocks of a UGT tab. A step describes what the tab shows (numbers, tables, notes,
networks) and the page draws it: the contract is the JSON written here.

Texts are in Italian because they are shown as they are. Nothing is ever invented: a block
without data is replaced by a notice that says so.
"""
from __future__ import annotations

from typing import Any, Iterable

from . import config
from .util import iso, now, write_json

TONES = ("good", "warn", "bad", "info", "muted")


def kpi(label: str, value: Any, sub: str | None = None, tone: str | None = None) -> dict:
    return {"label": label, "value": value, "sub": sub, "tone": tone}


def kpis(items: Iterable[dict]) -> dict:
    return {"type": "kpis", "items": list(items)}


def col(key: str, label: str, kind: str = "text", *, digits: int | None = None, align: str | None = None,
        help: str | None = None, max: float | None = None, hide_mobile: bool = False) -> dict:
    """Column of a table. kind: text, mono, int, num, pct, eur, usd, date, when, link, badge, chips,
    bar (number with a bar scaled on `max` or on the column maximum)."""
    c: dict[str, Any] = {"key": key, "label": label, "kind": kind}
    if digits is not None:
        c["digits"] = digits
    if align:
        c["align"] = align
    if help:
        c["help"] = help
    if max is not None:
        c["max"] = max
    if hide_mobile:
        c["hide_mobile"] = True
    return c


def table(title: str, columns: list[dict], rows: list[dict], *, note: str | None = None, sort: str | None = None,
          desc: bool = True, search: bool = False, page: int | None = None, empty: str | None = None,
          sortable: bool = True, id: str | None = None, filter: dict | None = None) -> dict:
    """rows: one dict per row, keyed by column key. Optional row keys: _detail (list of
    {label, text, href}) shown when the row is opened; _tone (good, warn, bad) for the row.
    filter: a slider that keeps the rows with a numeric column at or above the chosen value,
    {key, label, min, max, step, default, unit}."""
    if filter is not None:
        missing = {"key", "label", "min", "max", "step", "default"} - set(filter)
        if missing:
            raise ValueError(f"filtro della tabella '{title}' senza {sorted(missing)}")
    return {"type": "table", "id": id, "title": title, "columns": columns, "rows": rows, "note": note,
            "sort": sort, "desc": desc, "search": search, "page": page, "sortable": sortable,
            "empty": empty or "Nessuna riga.", "filter": filter}


def text(title: str | None, paragraphs: Iterable[str]) -> dict:
    return {"type": "text", "title": title, "paragraphs": [p for p in paragraphs if p]}


def notice(message: str, tone: str = "info") -> dict:
    return {"type": "notice", "tone": tone, "text": message}


def bars(title: str, rows: list[dict], *, unit: str = "", note: str | None = None, digits: int = 1,
         max: float | None = None) -> dict:
    """Horizontal bars. rows: {label, value, sub?, tone?}."""
    return {"type": "bars", "title": title, "rows": rows, "unit": unit, "note": note, "digits": digits, "max": max}


def series(title: str, x: list[Any], lines: list[dict], *, note: str | None = None, unit: str = "",
           digits: int = 2, zero_line: bool = False) -> dict:
    """Line chart. x: labels; lines: {name, values (same length as x, null allowed), tone?}."""
    for ln in lines:
        if len(ln.get("values", [])) != len(x):
            raise ValueError(f"serie '{ln.get('name')}': {len(ln.get('values', []))} valori per {len(x)} ascisse")
    return {"type": "series", "title": title, "x": x, "lines": lines, "note": note, "unit": unit,
            "digits": digits, "zero_line": zero_line}


def network(title: str, nodes: list[dict], edges: list[dict], *, note: str | None = None,
            legend: list[dict] | None = None, directed: bool = False, id: str | None = None,
            captions: list[dict] | None = None) -> dict:
    """Network drawn from coordinates computed in R (layout of igraph), scaled to [0, 1].
    nodes: {id, label, x, y, size (0..1), group, title?, show?}; edges: {s, t, w (0..1)}.
    legend: {label, group}; captions: {x, y, text, group?}, text written on the drawing."""
    ids = {n["id"] for n in nodes}
    edges = [e for e in edges if e["s"] in ids and e["t"] in ids]
    return {"type": "network", "id": id, "title": title, "nodes": nodes, "edges": edges, "note": note,
            "legend": legend or [], "directed": directed, "captions": captions or []}


def unit(values: Iterable[float | None], power: float = 0.5, floor: float = 0.0) -> list[float]:
    """Raw sizes or weights brought to [floor, 1]: value / max, raised to `power` (0.5 = areas
    proportional to the value when the page draws radii with a square root)."""
    v = [float(x) if x is not None and x > 0 else 0.0 for x in values]
    top = max(v, default=0.0) or 1.0
    return [round(floor + (1 - floor) * (x / top) ** power, 4) for x in v]


def write_tab(project: str, tab: str, blocks: list[dict], *, data_through: str | None = None,
              extra: dict | None = None) -> None:
    """Writes out/<project>/tab-<tab>.json, the file the page reads for one tab."""
    if project not in config.PROJECTS:
        raise ValueError(f"progetto sconosciuto: {project}")
    body: dict[str, Any] = {"project": project, "tab": tab, "generated": iso(now()),
                            "data_through": data_through, "blocks": [b for b in blocks if b]}
    if extra:
        body.update(extra)
    write_json(config.out(project) / f"tab-{tab}.json", body)


def write_data(project: str, name: str, obj: Any, digits: int | None = 6) -> None:
    """Writes out/<project>/<name>.json for the interactive parts of a tab."""
    if project not in config.PROJECTS:
        raise ValueError(f"progetto sconosciuto: {project}")
    write_json(config.out(project) / f"{name}.json", obj, digits)
