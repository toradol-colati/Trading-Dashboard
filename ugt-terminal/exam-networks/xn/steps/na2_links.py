"""NA 2 - the links read in the annual reports, and their network (weekly).

For every company of the universe (xn.na2.universe) that files with the SEC:
  1. its most recent annual report is looked for, unless the one already read is less than ten months old;
  2. a new report is read once from the SEC and its text kept; the rules of xn.na2 state its links;
  3. a link that the report before already stated keeps the date since when it is known.
Then all the links, with the ones written in the files of the tab Legami, go to R (r/na2_links.R): who is
named by most companies, whether competition is mutual, whether two reports confirm each other, whether
the groups the network forms by itself are the sectors.

Without the contact for the SEC no report is read: what is on disk stays, the links of the files are used,
and the step says so. The first run reads some three hundred reports (an hour or two); the ones it does not
reach in its time are read at the next run.
"""
from __future__ import annotations

import csv
import hashlib
import subprocess
import time
from collections import Counter
from datetime import date

from .. import blocks as B
from .. import config, edgar, links, na2
from .. import na2_pages as pages
from ..names import Matcher
from ..util import StepError, finish, fmt_num, iso, log, now, read_json, run_step, write_json

STEP = "na2_links"
READER = 1                    # raised when the rules change: the texts on disk are read again, without asking the SEC
FRESH_DAYS = 300              # a report younger than this is the last one: the SEC is not asked
BUDGET = 150 * 60             # seconds after which no new report is read from the SEC in this run
RUNS = 100                    # random networks for each comparison in R
SEED = 1
MIN_LINKS = 3                 # below this there is no network to measure
SEC_DOWN = 3                  # companies in a row without an answer after which the SEC is left alone until the next run


def signature(universe: dict[str, tuple[str, ...]]) -> str:
    """Changes when the companies that can be named, their names or the rules change."""
    return hashlib.sha1(repr(sorted(universe.items())).encode("utf-8")).hexdigest()[:12] + f"-r{READER}"


def age_days(day: str | None, today: date) -> int:
    try:
        return (today - date.fromisoformat(str(day)[:10])).days
    except ValueError:
        return 10 ** 6


def read(ticker: str, filing: dict, matcher: Matcher, old: dict | None, sign: str) -> dict:
    """The report of a company with the links the rules state in it."""
    text = edgar.text(filing)
    since = {(x.get("target"), x.get("kind")): x.get("since") for x in (old or {}).get("links", [])}
    found = [{"target": x.target, "kind": x.kind, "named": x.named, "cue": x.cue, "sentence": x.sentence,
              "since": since.get((x.target, x.kind)) or filing["filed"]} for x in na2.links_of(text, ticker, matcher)]
    keep = ("cik", "name", "sic", "sector", "form", "accession", "filed", "period", "url")
    return {"ticker": ticker, **{k: filing.get(k) for k in keep}, "signature": sign, "chars": len(text), "links": found, "read_at": iso(now())}


def update(universe: dict[str, tuple[str, ...]], stored: dict[str, dict], sign: str) -> tuple[list[dict], str | None, int]:
    """Brings the reports on disk up to date. Returns one row per company of the universe, the reason why the
    SEC could not be asked (None when it could) and how many reports are left for the next run."""
    matcher = Matcher({t: list(n) for t, n in universe.items()})
    today = now().date()
    started = time.monotonic()
    contact: str | None = None
    try:
        known = edgar.ciks()
    except StepError as e:                              # no contact, or the SEC does not answer: nothing new can be read
        contact, known = str(e), {}
    rows: list[dict] = []
    pending = 0
    down = 0                                            # companies in a row for which the SEC did not answer
    for ticker in sorted(universe):
        old = stored.get(ticker)
        row = {"ticker": ticker, "name": universe[ticker][0], "state": "", "error": None, "new": False}
        in_time = time.monotonic() - started <= BUDGET
        try:
            filing = None
            if old and age_days(old.get("filed"), today) < FRESH_DAYS:
                filing = old
            elif contact is None:
                cik = known.get(edgar.sec_ticker(ticker))
                if cik is None:
                    row["state"] = "non in elenco alla SEC"
                elif in_time:
                    filing = edgar.annual(cik)
                    down = 0
                    if filing is None:
                        row["state"] = "nessun bilancio annuale alla SEC"
            filing = filing or old                      # an old report is better than none
            if filing is None:
                if not row["state"]:
                    row["state"] = "non letto" if contact is not None else "da leggere"
                    pending += contact is None
            elif old and old.get("accession") == filing.get("accession") and old.get("signature") == sign:
                row["state"] = "letto"
            elif not edgar.on_disk(filing) and (contact is not None or not in_time):
                # only a report read with other rules whose text is not on disk any more gets here
                pending += contact is None
                row["state"] = "letto con le regole di prima"
            else:
                fresh = not edgar.on_disk(filing)
                report = read(ticker, filing, matcher, old, sign)
                links.save_report(report)
                stored[ticker] = report
                down = 0
                row.update(state="letto", new=fresh)
                log(f"{ticker}: {report['form']} del {report['filed']}, {len(report['links'])} legami" + (" (nuovo)" if fresh else " (riletto)"))
        except StepError as e:
            row["error"] = str(e)
            row["state"] = "letto, non aggiornato" if old else "non letto"
            log(f"{ticker}: {e}")
            if str(e).startswith(("la SEC non risponde", "la SEC rifiuta")):
                down += 1
                if down >= SEC_DOWN and contact is None:
                    contact = str(e)                    # the SEC is not asked again in this run
                    log(f"la SEC non ha risposto per {down} società di seguito: in questo giro non le si chiede altro")
        now_stored = stored.get(ticker)
        row.update({"filed": now_stored.get("filed") if now_stored else None, "form": now_stored.get("form") if now_stored else None,
                    "links": len(now_stored["links"]) if now_stored else 0, "sector": (now_stored or {}).get("sector") or "",
                    "url": (now_stored or {}).get("url")})
        rows.append(row)
    return rows, contact, pending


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


def network(all_links: list[dict], universe: dict[str, tuple[str, ...]], stored: dict[str, dict]) -> dict | None:
    """Runs r/na2_links.R on the links. None when there are too few of them."""
    if len(all_links) < MIN_LINKS:
        return None
    work = config.work("na2") / "net"
    work.mkdir(parents=True, exist_ok=True)
    code, _ = sectors(stored)
    ids = sorted({x["source"] for x in all_links} | {x["target"] for x in all_links})
    with open(work / "links.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["source", "target", "kind"])
        w.writerows([x["source"], x["target"], x["kind"]] for x in all_links)
    with open(work / "nodes.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["id", "name", "sector", "filer"])
        w.writerows([t, (universe.get(t) or (t,))[0], code.get(t, ""), int(t in stored)] for t in ids)
    write_json(work / "spec.json", {"runs": RUNS, "seed": SEED}, digits=None)
    (work / "net_r.json").unlink(missing_ok=True)
    r = subprocess.run([config.RSCRIPT, "na2_links.R", str(work)], cwd=str(config.R_DIR))
    if r.returncode != 0:
        raise StepError(f"il calcolo della rete in R è fallito (codice {r.returncode}): il motivo è nel registro del passo")
    res = read_json(work / "net_r.json", None)
    if not isinstance(res, dict) or not res.get("nodes"):
        raise StepError("il calcolo della rete in R non ha scritto risultati")
    return res


def main() -> None:
    universe = na2.universe()
    sign = signature(universe)
    stored = links.reports()
    rows, contact, pending = update(universe, stored, sign)
    extra, files = links.imported()
    every = links.all_links(stored, extra)
    by_kind = Counter(x["kind"] for x in every)
    read_n, new_n = sum(1 for r in rows if r["filed"]), sum(1 for r in rows if r["new"])
    last = max((r["filed"] for r in rows if r["filed"]), default=None)
    summary = {"generated": iso(now()), "signature": sign, "contact": contact, "pending": pending, "companies": rows, "files": files,
               "counts": {"universe": len(universe), "reports": read_n, "new": new_n, "links": len(every), "from_files": sum(1 for x in every if x["origin"] == "file"),
                          **{k: by_kind.get(k, 0) for k in na2.KINDS}}}
    write_json(config.work("na2") / "summary.json", summary, digits=None)
    if not every:
        raise StepError(contact or "nessun legame: nessun bilancio letto e nessun file caricato")
    net = network(every, universe, stored)
    _, label = sectors(stored)
    names = {t: pages.short_name(n) for t, n in universe.items()}
    B.write_tab("na2", "rete", pages.network_blocks(net, summary, names, label), data_through=last)

    message = (f"{fmt_num(read_n)} bilanci letti" + (f" ({fmt_num(new_n)} nuovi)" if new_n else "")
               + f", {fmt_num(len(every))} legami: {fmt_num(by_kind.get('customer', 0))} clienti, {fmt_num(by_kind.get('supplier', 0))} fornitori, "
               f"{fmt_num(by_kind.get('competitor', 0))} concorrenti")
    warnings = []
    if contact:
        warnings.append(f"{contact}: " + (f"lettura interrotta dopo {new_n} bilanci nuovi" if new_n else "nessun bilancio nuovo letto"))
    if pending:
        warnings.append(f"{pending} bilanci da leggere al prossimo giro (tempo finito)")
    warnings += [f"{r['ticker']}: {r['error']}" for r in rows if r["error"]][:10]
    warnings += [f"{f['filename']}: {f['error']}" for f in files if f["error"]]
    if net is None:
        warnings.append(f"meno di {MIN_LINKS} legami: nessuna rete da misurare")
    log(f"bilanci {read_n}, nuovi {new_n}, legami {len(every)}, in attesa {pending}")
    finish(STEP, message, data_through=last, warnings=warnings[:20])


if __name__ == "__main__":
    run_step(STEP, main)
