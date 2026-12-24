"""NA 2 - the links read in the annual reports (weekly).

For every company of the universe (xn.na2.universe) that files with the SEC:
  1. its most recent annual report is looked for, unless the one already read is less than ten months old;
  2. a new report is read once from the SEC and its text kept; the rules of xn.na2 state its links;
  3. a link that the report before already stated keeps the date since when it is known.
What was read stays in work/na2/reports, one file per company; the pages and the network are written from
there by the step na2_daily, which follows this one.

Without the contact for the SEC no report is read: what is on disk stays in use and the step says so; with
nothing on disk the step fails with the reason. The first run reads some three hundred reports (an hour or
two); the ones it does not reach in its time are read at the next run.
"""
from __future__ import annotations

import hashlib
import time
from collections import Counter
from datetime import date

from .. import config, edgar, links, na2
from ..names import Matcher
from ..http import NO_CONTACT_SHORT
from ..util import StepError, Waiting, finish, iso, log, now, run_step, times, write_json

STEP = "na2_links"
READER = 1                    # raised when the rules change: the texts on disk are read again, without asking the SEC
FRESH_DAYS = 300              # a report younger than this is the last one: the SEC is not asked
BUDGET = 150 * 60             # seconds after which no new report is read from the SEC in this run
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
                found = len(report["links"])
                log(f"{ticker}: {report['form']} del {report['filed']}, {found} {'legame' if found == 1 else 'legami'}" + (" (nuovo)" if fresh else " (riletto)"))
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
                    "chars": (now_stored or {}).get("chars"),
                    "url": (now_stored or {}).get("url")})
        rows.append(row)
    return rows, contact, pending


def main() -> None:
    universe = na2.universe()
    sign = signature(universe)
    stored = links.reports()
    rows, contact, pending = update(universe, stored, sign)
    every = links.all_links(stored, [])
    by_kind = Counter(x["kind"] for x in every)
    read_n, new_n = sum(1 for r in rows if r["filed"]), sum(1 for r in rows if r["new"])
    last = max((r["filed"] for r in rows if r["filed"]), default=None)
    summary = {"generated": iso(now()), "signature": sign, "contact": contact, "pending": pending, "companies": rows,
               "counts": {"universe": len(universe), "reports": read_n, "new": new_n, "links": len(every), **{k: by_kind.get(k, 0) for k in na2.KINDS}}}
    write_json(config.work("na2") / "summary.json", summary, digits=None)
    if not stored:
        why = contact or next((r["error"] for r in rows if r["error"]), None) or "nessuna società dell'elenco ha un bilancio annuale alla SEC"
        waits = contact is not None and contact.startswith(NO_CONTACT_SHORT)       # nothing is broken: the address has to be typed
        raise (Waiting if waits else StepError)(f"nessun bilancio letto: {why}")

    message = (times(read_n, "bilancio letto", "bilanci letti") + (f" ({times(new_n, 'nuovo', 'nuovi')})" if new_n else "")
               + f", {times(len(every), 'legame', 'legami')}: {times(by_kind.get('customer', 0), 'cliente', 'clienti')}, "
               f"{times(by_kind.get('supplier', 0), 'fornitore', 'fornitori')}, {times(by_kind.get('competitor', 0), 'concorrente', 'concorrenti')}")
    warnings = []
    if contact:
        warnings.append(f"{contact}: " + (f"lettura interrotta dopo {times(new_n, 'bilancio nuovo', 'bilanci nuovi')}" if new_n else "nessun bilancio nuovo letto"))
    if pending:
        warnings.append(f"{times(pending, 'bilancio', 'bilanci')} da leggere al prossimo giro (tempo finito)")
    warnings += [f"{r['ticker']}: {r['error']}" for r in rows if r["error"]][:10]
    log(f"bilanci {read_n}, nuovi {new_n}, legami {len(every)}, in attesa {pending}")
    finish(STEP, message, data_through=last, warnings=warnings[:20])


if __name__ == "__main__":
    run_step(STEP, main)
