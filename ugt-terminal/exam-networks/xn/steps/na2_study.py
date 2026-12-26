"""NA 2 - the test on prices of the tab Verifica: when a company moves a lot, do the companies linked to
it follow? Every night, and after every reading of the reports (step na2_links).

  0. what the result depends on besides the prices (the companies asked, the links of the reports and of
     the uploaded files, the sectors, the numbers of the design) is compared with the result kept: while it
     is the same and the prices are less than six days old the step keeps that result and asks nothing.
     So a file of links uploaded in the tab Legami enters the test the night after, and the source of the
     prices is asked once a week;
  1. two years of daily closes of the companies of the list traded in the United States, in few requests;
  2. the panel, the events and the comparison with companies drawn at random: xn/na2_study.py, where the
     design is written with its limits;
  3. the result goes to work/na2/study.json; the step na2_daily, which follows, writes it in the tab.

Without prices, or with too few companies or days to compare, the step fails and says why: the tab keeps
the result it had.
"""
from __future__ import annotations

import hashlib
import json
from datetime import timedelta

from .. import config, figi, links, na2, na2_net, prices
from .. import na2_study as S
from ..util import StepError, Waiting, finish, fmt_num, i_num, il_day, iso, log, now, parse_ts, read_kept, run_step, write_json, times

STEP = "na2_study"
SPAN = "2y"
KEEP_DAYS = 6                 # a result on the same links is kept this long: the prices are read again once a week
FORM = 1                      # raised when the result is computed or written in another way: the one kept is made again


def basis(universe: dict[str, tuple[str, ...]], every: list[dict], sector: dict[str, str]) -> str:
    """Fingerprint of what the result depends on besides the prices: the companies asked, the links, the
    sectors and the numbers of the design."""
    body = {"form": FORM, "span": SPAN,
            "asked": sorted(t for t in universe if t not in S.MILAN),
            "links": sorted([str(x["source"]), str(x["target"]), str(x["kind"])] for x in every),
            "sectors": sorted([str(t), str(code)] for t, code in sector.items()),
            "design": [S.THRESHOLD, S.RUNS, S.ALPHA, S.SEED, list(S.HORIZONS), list(S.NULLS), S.MIN_HAVE, S.MIN_MOVING, S.JUMP_UP, S.JUMP_DOWN,
                       S.MIN_PAIRS, S.MIN_PEERS, S.MIN_COMPANIES, S.MIN_DAYS]}
    return hashlib.sha256(json.dumps(body, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:16]


def kept(mark: str) -> dict | None:
    """The result on disk, when it is the one this run would compute again: same basis, every price read,
    less than KEEP_DAYS old. One with a piece missing counts as absent and is made again."""
    res = read_kept(config.work("na2") / "study.json", None)
    if not isinstance(res, dict) or res.get("basis") != mark or res.get("price_error"):
        return None
    made = parse_ts(res.get("generated"))
    if made is None or not timedelta(0) <= now() - made < timedelta(days=KEEP_DAYS):
        return None
    count = lambda x: isinstance(x, int) and not isinstance(x, bool)       # noqa: E731
    whole = (all(count(res.get(k)) for k in ("companies", "days", "events")) and isinstance(res.get("to"), str)
             and isinstance(res.get("rows"), list) and bool(res["rows"]) and all(isinstance(r, dict) and "pass" in r for r in res["rows"])
             and isinstance(res.get("left_out"), list) and all(isinstance(x, dict) and isinstance(x.get("ticker"), str) for x in res["left_out"]))
    return res if whole else None


def report(res: dict) -> tuple[str, list[str]]:
    """(closing line, warnings) of a result, just computed or kept."""
    judged = [r for r in res["rows"] if r["pass"] is not None]
    passed = [r for r in judged if r["pass"]]
    message = (f"{fmt_num(res['companies'])} società, {times(res['days'], 'seduta', 'sedute')}, "
               f"{times(res['events'], 'giorno', 'giorni')} di forte movimento; "
               + (f"{times(len(passed), 'riga', 'righe')} su {len(judged)} oltre il caso" if judged else "nessuna riga con abbastanza casi"))
    warnings = []
    if res.get("price_error"):
        warnings.append(f"prezzi letti solo in parte: {res['price_error']}")
    if res.get("without_prices"):
        warnings.append(f"{res['without_prices']} società senza prezzi")
    left = [x["ticker"] for x in res.get("left_out") or []]
    if left:
        warnings.append(f"{len(left)} società fuori dal confronto per serie incompleta o prezzo fermo: " + ", ".join(left[:15]) + ("…" if len(left) > 15 else ""))
    return message, warnings


def closes(universe: dict[str, tuple[str, ...]]) -> tuple[dict[str, dict[str, float]], dict]:
    """Company -> {day: close} for the companies traded in the United States that have prices, and the note
    of the source {asked, found, error}."""
    wanted = {t: figi.yahoo_symbol(t).upper() for t in sorted(universe) if t not in S.MILAN}
    series, note = prices.spark(list(wanted.values()), span=SPAN)
    out = {}
    for t, symbol in wanted.items():
        s = series.get(symbol)
        if s is not None and len(s):
            out[t] = dict(zip(s.dates, s.close))
    return out, note


def main() -> None:
    universe = na2.universe()
    stored = links.reports()
    every = links.all_links(stored)
    if not every:
        raise Waiting("nessun legame su cui fare la prova: servono i bilanci letti dal passo «Legami dai bilanci (SEC)» o un file caricato "
                      "nella scheda Legami (il passo riparte ogni notte)")
    sector = na2_net.sectors(stored)[0]
    mark = basis(universe, every, sector)
    same = kept(mark)
    if same is not None:
        message, warnings = report(same)
        log(f"legami, società e settori come nella prova {il_day(same['generated'], 'di')}: il risultato resta quello, nessun prezzo chiesto")
        finish(STEP, f"{message}; prova {il_day(same['generated'], 'di')}, non rifatta perché i legami sono gli stessi", data_through=same.get("to"),
               warnings=warnings)
        return
    found, note = closes(universe)
    if not found:
        raise StepError("prezzi non disponibili: " + (note["error"] if note.get("error") else f"Yahoo non ha dato nessuno {i_num(note.get('asked', 0), 'di')} titoli chiesti"))
    days, tickers, e, left = S.panel(found)
    if len(tickers) < S.MIN_COMPANIES or len(days) < S.MIN_DAYS:
        raise StepError(f"prezzi insufficienti per la prova: {len(tickers)} società con una serie completa su {times(len(days), 'seduta', 'sedute')} "
                        f"(ne servono {S.MIN_COMPANIES} su {S.MIN_DAYS})" + (f"; {note['error']}" if note.get("error") else ""))
    partners = {a: {b: links.roles(said) for b, said in others.items()} for a, others in links.partners(every).items()}
    res = S.study(e, tickers, partners, sector)
    asked = sum(1 for t in universe if t not in S.MILAN)
    res.update({"generated": iso(now()), "from": days[0], "to": days[-1], "asked": asked, "without_prices": asked - len(found),
                "left_out": [{"ticker": t, "why": why} for t, why in sorted(left.items())], "links": len(every),
                "basis": mark, "price_error": note.get("error") or None})
    write_json(config.work("na2") / "study.json", res)

    message, warnings = report(res)
    log(f"società {len(tickers)}, sedute {len(days)}, eventi {res['events']}, righe giudicate {sum(1 for r in res['rows'] if r['pass'] is not None)}, "
        f"oltre il caso {sum(1 for r in res['rows'] if r['pass'])}")
    finish(STEP, message, data_through=days[-1], warnings=warnings)


if __name__ == "__main__":
    run_step(STEP, main)
