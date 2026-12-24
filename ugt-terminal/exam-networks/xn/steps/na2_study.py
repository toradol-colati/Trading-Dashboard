"""NA 2 - the test on prices of the tab Verifica: when a company moves a lot, do the companies linked to
it follow? After every reading of the reports (step na2_links).

  1. two years of daily closes of the companies of the list traded in the United States, in few requests;
  2. the panel, the events and the comparison with companies drawn at random: xn/na2_study.py, where the
     design is written with its limits;
  3. the result goes to work/na2/study.json; the step na2_daily, which follows, writes it in the tab.

Without prices, or with too few companies or days to compare, the step fails and says why: the tab keeps
the result it had.
"""
from __future__ import annotations

from .. import config, figi, links, na2, na2_net, prices
from .. import na2_study as S
from ..util import StepError, Waiting, finish, fmt_num, i_num, iso, log, now, run_step, write_json, times

STEP = "na2_study"
SPAN = "2y"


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
        raise Waiting("nessun legame su cui fare la prova: servono i bilanci letti dal passo «Legami dai bilanci (SEC)» o un file caricato")
    found, note = closes(universe)
    if not found:
        raise StepError("prezzi non disponibili: " + (note["error"] if note.get("error") else f"Yahoo non ha dato nessuno {i_num(note.get('asked', 0), 'di')} titoli chiesti"))
    days, tickers, e, left = S.panel(found)
    if len(tickers) < S.MIN_COMPANIES or len(days) < S.MIN_DAYS:
        raise StepError(f"prezzi insufficienti per la prova: {len(tickers)} società con una serie completa su {times(len(days), 'seduta', 'sedute')} "
                        f"(ne servono {S.MIN_COMPANIES} su {S.MIN_DAYS})" + (f"; {note['error']}" if note.get("error") else ""))
    partners = {a: {b: links.roles(said) for b, said in others.items()} for a, others in links.partners(every).items()}
    res = S.study(e, tickers, partners, na2_net.sectors(stored)[0])
    asked = sum(1 for t in universe if t not in S.MILAN)
    res.update({"generated": iso(now()), "from": days[0], "to": days[-1], "asked": asked, "without_prices": asked - len(found),
                "left_out": [{"ticker": t, "why": why} for t, why in sorted(left.items())], "links": len(every)})
    write_json(config.work("na2") / "study.json", res)

    judged = [r for r in res["rows"] if r["pass"] is not None]
    passed = [r for r in judged if r["pass"]]
    message = (f"{fmt_num(len(tickers))} società, {times(len(days), 'seduta', 'sedute')}, "
               f"{times(res['events'], 'giorno', 'giorni')} di forte movimento; "
               + (f"{times(len(passed), 'riga', 'righe')} su {len(judged)} oltre il caso" if judged else "nessuna riga con abbastanza casi"))
    warnings = []
    if note.get("error"):
        warnings.append(f"prezzi letti solo in parte: {note['error']}")
    if asked - len(found):
        warnings.append(f"{asked - len(found)} società senza prezzi")
    if left:
        warnings.append(f"{len(left)} società fuori dal confronto per serie incompleta o prezzo fermo: " + ", ".join(sorted(left)[:15]) + ("…" if len(left) > 15 else ""))
    log(f"società {len(tickers)}, sedute {len(days)}, eventi {res['events']}, righe giudicate {len(judged)}, oltre il caso {len(passed)}")
    finish(STEP, message, data_through=days[-1], warnings=warnings)


if __name__ == "__main__":
    run_step(STEP, main)
