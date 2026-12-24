"""NA 2 - the network of the links: what goes to R (r/na2_links.R) and what comes back.

The links change when a report is read or a file is uploaded, not every time the news are: the answer of R
is kept with a key made of what it was computed from, and computed again only when that changes.
"""
from __future__ import annotations

import csv
import hashlib
import io
import subprocess
from collections import Counter

from . import config, edgar
from .util import StepError, read_json, write_bytes_atomic, write_json

RUNS = 100                    # random networks for each comparison in R
SEED = 1
MIN_LINKS = 3                 # below this there is no network to measure
SCRIPTS = ("na2_links.R", "na2_lib.R", "lib.R")    # the first is the one that runs; all are part of the key


def sectors(stored: dict[str, dict]) -> tuple[dict[str, str], dict[str, str]]:
    """Sector of each company with a report (the first two digits of its SIC code, the major group) and the
    name of each sector: the one of the table, or the description that most of its companies carry at the SEC."""
    code = {}
    for t, r in stored.items():
        sic = str(r.get("sic") or "").strip()
        if sic.isdigit() and 3 <= len(sic) <= 4:
            code[t] = sic.zfill(4)[:2]
    words: dict[str, Counter] = {}
    for t, c in code.items():
        if stored[t].get("sector"):
            words.setdefault(c, Counter())[str(stored[t]["sector"]).title()] += 1
    label = {c: max(w.items(), key=lambda kv: (kv[1], kv[0]))[0] for c, w in words.items()}
    label.update({c: name for c, name in edgar.sic_groups().items() if c in set(code.values())})
    return code, label


def _table(header: list[str], rows) -> bytes:
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\n")
    w.writerow(header)
    w.writerows(rows)
    return out.getvalue().encode("utf-8")


def network(all_links: list[dict], universe: dict[str, tuple[str, ...]], stored: dict[str, dict]) -> dict | None:
    """What r/na2_links.R measures on the links. None when there are too few of them."""
    if len(all_links) < MIN_LINKS:
        return None
    work = config.work("na2") / "net"
    work.mkdir(parents=True, exist_ok=True)
    code, _ = sectors(stored)
    ids = sorted({x["source"] for x in all_links} | {x["target"] for x in all_links})
    files = {
        "links.csv": _table(["source", "target", "kind"], ([x["source"], x["target"], x["kind"]] for x in all_links)),
        "nodes.csv": _table(["id", "name", "sector", "filer"], ([t, (universe.get(t) or (t,))[0], code.get(t, ""), int(t in stored)] for t in ids)),
    }
    spec = {"runs": RUNS, "seed": SEED}
    h = hashlib.sha1(repr(sorted(spec.items())).encode("utf-8"))
    for name in sorted(files):
        h.update(files[name])
    for name in SCRIPTS:
        h.update((config.R_DIR / name).read_bytes())
    key = h.hexdigest()
    result = work / "net_r.json"
    try:
        kept = read_json(result, None) if read_json(work / "key.json", None) == {"key": key} else None
    except ValueError:
        kept = None
    if isinstance(kept, dict) and kept.get("nodes"):
        return kept

    for name, body in files.items():
        write_bytes_atomic(work / name, body)
    write_json(work / "spec.json", spec, digits=None)
    result.unlink(missing_ok=True)
    (work / "key.json").unlink(missing_ok=True)
    r = subprocess.run([config.RSCRIPT, SCRIPTS[0], str(work)], cwd=str(config.R_DIR))
    if r.returncode != 0:
        raise StepError(f"il calcolo della rete in R è fallito (codice {r.returncode}): il motivo è nel registro del passo")
    res = read_json(result, None)
    if not isinstance(res, dict) or not res.get("nodes"):
        raise StepError("il calcolo della rete in R non ha scritto risultati")
    write_json(work / "key.json", {"key": key}, digits=None)
    return res
