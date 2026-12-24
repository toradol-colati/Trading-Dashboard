"""SMWA 1 - register of the forecasts read on social networks and score of their authors.

A forecast is entered by hand in the page: who said it, on which asset, up or down, within how
many days. Here every forecast gets its outcome from the prices, and every author a score. The
score follows what the study on the public StockTwits collection found (tools/smwa1_history.py,
results/smwa1/history.json): a record counts from 30 closed forecasts, and its weight in the
estimate is the one that predicted best the later forecasts of the StockTwits authors. The
starting point is a coin: the average rate on StockTwits moves with the market and is not used.

Convention for the outcome, the same as in the study: the entry price is the first close after
the forecast was made (for tokens the close of that UTC day, for everything else the close of
the first session after that day); the exit is the first close on or after the deadline;
the forecast is right when the price moved in the direction said.
"""
from __future__ import annotations

import bisect
from collections import defaultdict
from datetime import date, datetime, timedelta
from decimal import Decimal

import numpy as np

from .. import blocks as B
from .. import config, inputs, prices
from ..util import StepError, day, finish, fmt_num, fmt_pct, i_num, il_day, il_pct, log, now, parse_ts, read_json, run_step, times

STEP = "smwa1_daily"
SAME_CALL_DAYS = 7          # the same call repeated within these days counts once
ST_PAPER = ("Li, Alansari e Kaufman, «StockTwits: Comprehensive records of a financial social media platform from 2008 to 2022», "
            "Journal of Quantitative Description: Digital Media, 2025 (doi:10.51685/jqd.2025.020; archivio stocktwits-nyu)")
FIRST_DAY = date(2000, 1, 1)  # the oldest moment a forecast of the register can carry (the API refuses an older one)
LATE_SHARE = 0.5            # registered after this share of its horizon has gone: shown, never scored
FALLBACK_WEIGHT = 100.0     # weight of the coin, in forecasts, until the study is in the service
NO_INFORMATION = 1e6
GRID = (np.arange(4000) + 0.5) / 4000


def sources_line(n: int) -> str:
    """How many of the authors of the table are sources quoted by others."""
    return "nessuna fonte ripresa da altri" if not n else "1 è una fonte ripresa da altri" if n == 1 else f"{n} sono fonti riprese da altri"


def history() -> dict | None:
    h = read_json(config.RESULTS / "smwa1" / "history.json", None)
    return h if isinstance(h, dict) and h.get("horizons") else None


def rule(h: dict | None) -> tuple[int, float, bool]:
    """Minimum number of closed forecasts and the weight of the starting point (a coin), in
    forecasts: an author with n closed forecasts is estimated at 50% + n / (n + weight) of the
    distance of the observed rate from 50%."""
    if not h:
        return 30, FALLBACK_WEIGHT, False
    n_min = int(h["rule"]["n_min"])
    w = (h["horizons"].get(str(h["rule"]["main_horizon"])) or {}).get("weight_raw") or {}
    if w.get("no_information"):
        return n_min, NO_INFORMATION, True               # the study found nothing in a record: the estimate stays at the coin
    if w.get("strength"):
        return n_min, float(w["strength"]), True
    return n_min, FALLBACK_WEIGHT, False


def beta_summary(a: float, b: float) -> tuple[float, float, float]:
    """10% and 90% points of a Beta(a, b) and the probability that it is above one half."""
    logp = (a - 1) * np.log(GRID) + (b - 1) * np.log1p(-GRID)
    w = np.exp(logp - logp.max())
    w /= w.sum()
    cdf = np.cumsum(w)
    low = GRID[min(int(np.searchsorted(cdf, 0.1)), len(GRID) - 1)]
    high = GRID[min(int(np.searchsorted(cdf, 0.9)), len(GRID) - 1)]
    return float(low), float(high), float(w[GRID > 0.5].sum())


def price_text(x: float | None) -> str | None:
    """A price with the digits that matter: 44 252, 70.38, 0.7375, 0.00002346."""
    if x is None:
        return None
    if x >= 1000:
        return fmt_num(x, 0)
    if x >= 1:
        return fmt_num(x, 2)
    if x >= 0.01:
        return f"{x:.4f}"
    return format(Decimal(f"{x:.4g}"), "f")              # four significant digits, never in exponent form


def it_date(d: str | None) -> str | None:
    return f"{d[8:10]}/{d[5:7]}/{d[:4]}" if d and len(d) >= 10 else d


def final_part(s: prices.Series | None, today: date) -> prices.Series | None:
    """The series without the session of the current UTC day, whose close is not final yet."""
    if s is None or not len(s) or s.dates[-1] < today.isoformat():
        return s
    n = bisect.bisect_left(s.dates, today.isoformat())
    return prices.Series(s.name, s.source, s.dates[:n], s.close[:n], s.adj[:n], s.currency, s.label, s.fetched, s.stale, s.error)


def evaluate(f: dict, s: prices.Series | None, today: date, start: datetime | None = None) -> dict:
    """Outcome of one forecast. status: closed, open, waiting (no price after the forecast yet),
    noprice (the asset has no price series), stale (deadline passed but prices are old).
    `start`: the moment from which prices count (default: when the forecast was said); the
    deadline always counts from the day it was said."""
    said = parse_ts(f.get("said_at"))
    out = {"status": "noprice", "entry": None, "exit": None, "ret": None, "hit": None, "deadline": None, "entry_day": None, "exit_day": None,
           "days_left": None}
    if said is None:
        return out
    d0 = max(start, said).date() if start is not None else said.date()
    deadline = said.date() + timedelta(days=int(f.get("horizon_days") or 0))
    out["deadline"] = deadline.isoformat()
    out["days_left"] = (deadline - today).days
    if s is None or not len(s):
        return out
    # a token closes its UTC day at midnight, after any moment of that day; a session of an
    # exchange may already be closed when the forecast is made, so the next one is taken
    i = s.index_at_or_after(d0.isoformat()) if s.source == "llama" else s.index_at_or_after((d0 + timedelta(days=1)).isoformat())
    if i is None:
        out["status"] = "waiting"
        return out
    out["entry"], out["entry_day"] = s.close[i], s.dates[i]
    j = s.index_at_or_after(deadline.isoformat())
    if j is not None and j <= i:
        j = i + 1 if i + 1 < len(s) else None
    if j is None:
        last = len(s) - 1
        out["exit"], out["exit_day"] = s.close[last], s.dates[last]
        out["ret"] = s.change(i, last) if last > i else 0.0
        out["status"] = "stale" if (today - deadline).days > 5 else "open"
        return out
    out["exit"], out["exit_day"] = s.close[j], s.dates[j]
    out["ret"] = s.change(i, j)
    if out["ret"] is None:
        out["status"] = "noprice"
        return out
    up = f.get("direction") == "up"
    out["hit"] = bool(out["ret"] > 0) if up else bool(out["ret"] < 0)
    out["status"] = "closed"
    return out


def registered(f: dict) -> datetime | None:
    """The moment from which asset, direction and horizon of a forecast stand in the register as
    they are now: when it was written there, or when one of the three was last changed."""
    return parse_ts(f.get("fixed_at")) or parse_ts(f.get("created_at")) or parse_ts(f.get("said_at"))


def outcome(f: dict, s: prices.Series | None, today: date) -> dict:
    """The outcome that the score may use: only prices that came after the forecast was in the
    register. Registered before its entry price existed: the outcome on the author's terms.
    Registered later: the outcome from the registration on (`late.scored`), with the author's own
    in `late.own`; when more than LATE_SHARE of the horizon had gone, the author's outcome is
    shown and the forecast stays out of the score."""
    own = evaluate(f, s, today)
    said, reg = parse_ts(f.get("said_at")), registered(f)
    if said is None or reg is None or reg <= said or own["entry_day"] is None:
        return {**own, "late": None}
    after = evaluate(f, s, today, start=reg)
    if after["entry_day"] == own["entry_day"]:
        return {**own, "late": None}
    made = parse_ts(f.get("created_at"))
    late = {"days": (reg.date() - said.date()).days, "registered": reg.date().isoformat(), "edited": bool(made and reg > made)}
    if late["days"] > LATE_SHARE * int(f.get("horizon_days") or 0):
        return {**own, "late": {**late, "scored": False}}
    return {**after, "late": {**late, "scored": True, "own": own}}


def scored_units(rows: list[dict]) -> list[dict]:
    """One unit per call: who is scored (the original source when the author repeats one), asset
    and direction; the same call repeated within SAME_CALL_DAYS counts once, at its first date.
    Forecasts registered too late are left out. Every row receives `count`: scored, repeat or late."""
    units: list[dict] = []
    last: dict[tuple[str, str, str], dict] = {}
    for r in sorted(rows, key=lambda r: r["said_at"]):
        late = r["outcome"].get("late")
        if late and not late["scored"]:
            r["count"] = "late"
            continue
        source = (r.get("source") or "").strip()
        who = source or r["author"].strip()
        key = (who.casefold(), r["asset"], r["direction"])
        prev = last.get(key)
        if prev is not None and (parse_ts(r["said_at"]) - parse_ts(prev["said_at"])).days < SAME_CALL_DAYS:
            prev["repeats"] += 1
            prev["repeated_by"].add(r["author"])
            prev["is_source"] = prev["is_source"] or bool(source)
            r["count"], r["unit_of"] = "repeat", prev["id"]
            continue
        r["count"] = "scored"
        u = {"id": r["id"], "who": who, "is_source": bool(source), "asset": r["asset"], "direction": r["direction"],
             "said_at": r["said_at"], "platform": r.get("platform") or "", "outcome": r["outcome"], "repeats": 0, "repeated_by": {r["author"]}}
        last[key] = u
        units.append(u)
    return units


def author_table(units: list[dict], n_min: int, weight: float) -> list[dict]:
    a = b = weight / 2
    by: dict[str, list[dict]] = defaultdict(list)
    names: dict[str, str] = {}
    for u in units:
        k = u["who"].casefold()
        by[k].append(u)
        names.setdefault(k, u["who"])
    rows = []
    for k, us in by.items():
        closed = [u for u in us if u["outcome"]["status"] == "closed"]
        hits = sum(1 for u in closed if u["outcome"]["hit"])
        n = len(closed)
        low, high, better = beta_summary(a + hits, b + n - hits)
        rows.append({
            "who": names[k], "is_source": any(u["is_source"] for u in us), "platforms": sorted({u["platform"] for u in us if u["platform"]}),
            "n": n, "hits": hits, "rate": hits / n if n else None, "open": sum(1 for u in us if u["outcome"]["status"] in ("open", "waiting")),
            "est": (a + hits) / (a + b + n), "low": low, "high": high, "better": better, "rated": n >= n_min, "missing": max(0, n_min - n),
            "mean_ret": float(np.mean([(u["outcome"]["ret"] if u["direction"] == "up" else -u["outcome"]["ret"]) for u in closed])) if closed else None,
            # the same windows held without a view: what the asset did, whatever the direction said
            "hold_ret": float(np.mean([u["outcome"]["ret"] for u in closed])) if closed else None,
        })
    rows.sort(key=lambda r: (-int(r["rated"]), -r["est"], -r["n"], r["who"].casefold()))
    return rows


TOKENS = [k for k, (source, _) in prices.UGT_ASSETS.items() if source == "llama"] + list(prices.TOKEN_IDS)
STATUS_BADGE = {
    "closed_hit": {"label": "giusta", "tone": "good"}, "closed_miss": {"label": "sbagliata", "tone": "bad"},
    "open": {"label": "aperta", "tone": "info"}, "waiting": {"label": "in attesa del prezzo", "tone": "muted"},
    "noprice": {"label": "senza prezzo", "tone": "warn"}, "stale": {"label": "prezzi non aggiornati", "tone": "warn"},
}


COUNT_BADGE = {"scored": {"label": "conta", "tone": "good"}, "source": {"label": "conta per la fonte", "tone": "info"},
               "after": {"label": "conta dalla registrazione", "tone": "warn"}, "after_edit": {"label": "conta dalla modifica", "tone": "warn"},
               "repeat": {"label": "già contata", "tone": "muted"},
               "late": {"label": "registrata tardi", "tone": "warn"}, "late_edit": {"label": "modificata tardi", "tone": "warn"}}


def days_text(n: int) -> str:
    return "il giorno dopo" if n == 1 else f"{n} giorni dopo"


def own_text(o: dict) -> str:
    """The outcome on the author's terms, for a forecast scored from its registration."""
    if o["ret"] is None:
        return "non ancora misurabile"
    text = f"{'+' if o['ret'] > 0 else ''}{fmt_num(100 * o['ret'], 1)}%"
    return f"{text} ({'giusta' if o['hit'] else 'sbagliata'})" if o["status"] == "closed" else f"{text} finora"


def count_text(r: dict) -> str | None:
    late = r["outcome"].get("late")
    if r["count"] == "repeat":
        return f"stessa chiamata di una previsione già contata nei {SAME_CALL_DAYS} giorni precedenti: conta una volta sola"
    parts = []
    if late:
        what = ("asset, direzione o orizzonte modificati " if late["edited"] else "registrata ") + days_text(late["days"]) + " essere stata detta"
        if r["count"] == "late":
            return (f"{what}, a più di metà del suo orizzonte: resta nel registro, fuori dal punteggio. "
                    "Prezzi ed esito qui sono quelli dal giorno in cui è stata detta")
        parts.append(f"{what}: prezzi ed esito partono dalla {'modifica' if late['edited'] else 'registrazione'}. "
                     f"Dal giorno in cui è stata detta: {own_text(late['own'])}")
    if (r.get("source") or "").strip():
        parts.append(f"il punto va a {r['source'].strip()}, che l'ha detta per primo")
    return ". ".join(parts) or None


def count_badge(r: dict) -> dict:
    late = r["outcome"].get("late")
    if r["count"] == "late":
        return COUNT_BADGE["late_edit" if late["edited"] else "late"]
    if r["count"] == "scored":
        if late:
            return COUNT_BADGE["after_edit" if late["edited"] else "after"]
        return COUNT_BADGE["source" if (r.get("source") or "").strip() else "scored"]
    return COUNT_BADGE[r["count"]]


def tab_registro(rows: list[dict], units: list[dict], series: dict[str, prices.Series | None], problems: dict[str, str]) -> list[dict]:
    closed = [u for u in units if u["outcome"]["status"] == "closed"]
    hits = sum(1 for u in closed if u["outcome"]["hit"])
    open_units = [u for u in units if u["outcome"]["status"] in ("open", "waiting")]
    open_rows = [r for r in rows if r["outcome"]["status"] in ("open", "waiting")]
    late = sum(1 for r in rows if r["count"] == "late")
    repeats = sum(1 for r in rows if r["count"] == "repeat")
    out = [B.kpis([
        B.kpi("Previsioni registrate", len(rows), times(len({r['author'].casefold() for r in rows}), "autore", "autori")
              + (f", {late} {'registrata' if late == 1 else 'registrate'} tardi" if late else "")
              + (f", {repeats} {'ripetuta' if repeats == 1 else 'ripetute'}" if repeats else "")),
        B.kpi("Nel punteggio", len(units), f"{len(closed)} chiuse, {len(open_units)} aperte"
              + (f", {len(units) - len(closed) - len(open_units)} senza prezzo" if len(units) > len(closed) + len(open_units) else "")),
        B.kpi("Giuste tra le chiuse", f"{hits} su {len(closed)}" if closed else "n.d.", fmt_pct(hits / len(closed)) if closed else None,
              "good" if closed and hits > len(closed) / 2 else None),
        B.kpi("Prossima scadenza", it_date(min((r["outcome"]["deadline"] for r in open_rows if r["outcome"]["deadline"]), default=None)) or "n.d.",
              "tra le previsioni aperte"),
    ])]
    if not rows:
        out.append(B.notice("Nessuna previsione registrata. Il modulo qui sopra aggiunge la prima: autore, asset, direzione, entro quanti giorni.", "info"))
        return out
    for asset, why in sorted(problems.items()):
        out.append(B.notice(f"{asset}: {why}", "warn"))
    trows = []
    for r in sorted(rows, key=lambda r: r["said_at"], reverse=True):
        o = r["outcome"]
        key = ("closed_hit" if o["hit"] else "closed_miss") if o["status"] == "closed" else o["status"]
        s = series.get(r["asset"])
        detail = []
        if r.get("source"):
            detail.append({"label": "Fonte ripresa", "text": r["source"]})
        if count_text(r):
            detail.append({"label": "Conteggio", "text": count_text(r)})
        if o["entry_day"]:
            detail.append({"label": "Prezzi", "text": f"ingresso {it_date(o['entry_day'])}, {'uscita' if o['status'] == 'closed' else 'ultimo'} "
                                                      f"{it_date(o['exit_day'])}" + (f" (serie {s.label})" if s is not None and s.label else "")})
        if o["deadline"]:
            left = o["days_left"] if o["status"] in ("open", "waiting") and o["days_left"] is not None and o["days_left"] >= 0 else None
            detail.append({"label": "Scadenza", "text": f"{it_date(o['deadline'])}, a {times(r['horizon_days'], 'giorno', 'giorni')} dalla previsione"
                                                        + ("" if left is None else ": oggi" if left == 0 else f": manca {left} giorno" if left == 1
                                                           else f": mancano {left} giorni")})
        if r.get("note"):
            detail.append({"label": "Nota", "text": r["note"]})
        if r.get("url"):
            detail.append({"label": "Dove", "text": r["url"], "href": r["url"]})
        trows.append({
            "said": r["said_at"], "author": r["author"], "platform": r.get("platform") or "", "asset": r["asset"],
            "dir": {"label": "rialzo", "tone": "good"} if r["direction"] == "up" else {"label": "ribasso", "tone": "bad"},
            "h": r["horizon_days"], "deadline": o["deadline"], "entry": price_text(o["entry"]), "last": price_text(o["exit"]),
            "ret": 100 * o["ret"] if o["ret"] is not None else None, "status": STATUS_BADGE[key],
            "count": count_badge(r),
            "left": o["days_left"] if o["status"] in ("open", "waiting") else None, "_detail": detail,
            "_tone": ("good" if key == "closed_hit" else "bad" if key == "closed_miss" else None) if r["count"] != "late" else None,
        })
    out.append(B.table(
        "Registro",
        [B.col("said", "Detta il", "date"), B.col("author", "Autore"), B.col("platform", "Dove", hide_mobile=True), B.col("asset", "Asset", "mono"),
         B.col("dir", "Direzione", "badge"), B.col("h", "Giorni", "int", hide_mobile=True), B.col("deadline", "Scadenza", "date", hide_mobile=True),
         B.col("entry", "Ingresso", "mono", align="right", hide_mobile=True), B.col("last", "Uscita o ultimo", "mono", align="right", hide_mobile=True),
         B.col("ret", "Variazione", "pct", digits=1), B.col("status", "Esito", "badge"), B.col("count", "Punteggio", "badge", hide_mobile=True),
         B.col("left", "Giorni alla scadenza", "int", hide_mobile=True)],
        trows, search=True, page=20, sort="said",
        note="Ingresso: prima chiusura dopo la previsione (per i token la chiusura del giorno UTC in cui è stata detta, per il resto la "
             "prima seduta dopo quel giorno). Uscita: prima chiusura alla scadenza o dopo. Giusta se alla scadenza il prezzo si è mosso nella "
             "direzione detta. Il punteggio usa solo prezzi venuti dopo la registrazione: una previsione registrata quando il suo prezzo "
             "d'ingresso c'era già è valutata dalla registrazione in poi e, se era passata più di metà del suo orizzonte, resta fuori dal "
             "punteggio; lo stesso vale da quando se ne cambia asset, direzione o orizzonte. "
             f"{len(TOKENS)} sigle di token ({', '.join(TOKENS[:6])} e altre) sono lette come token, SPX, NASDAQ, DXY, EURUSD e "
             "GOLD come in UGT, ogni altra sigla come simbolo di Yahoo (AAPL, VWCE.DE). La serie usata è nel dettaglio di ogni riga."))
    return out


def tab_autori(table: list[dict], units: list[dict], n_min: int, weight: float, from_history: bool) -> list[dict]:
    rated = [r for r in table if r["rated"]]
    out = [B.kpis([
        B.kpi("Autori e fonti", len(table), sources_line(sum(1 for r in table if r["is_source"]))),
        B.kpi(f"Con almeno {n_min} chiuse", len(rated), "il minimo fissato dalla regola", "good" if rated else "muted"),
        B.kpi("Previsioni contate", len(units), "una per chiamata: le ripetizioni e le riprese non si sommano"),
        B.kpi(f"Peso dello storico a {n_min} previsioni", fmt_pct(n_min / (n_min + weight)),
              "il resto della stima è una moneta; misurato su StockTwits" if from_history else "il resto è una moneta; valore provvisorio"),
    ])]
    if not table:
        out.append(B.notice("Nessun autore nel punteggio: il registro non ha previsioni contate.", "info"))
        return out
    out.append(B.notice(
        f"Sugli autori di StockTwits, con {n_min} previsioni chiuse lo storico pesa {il_pct(n_min / (n_min + weight))} della stima: "
        "una quota alta su poche previsioni non distingue un autore da una moneta." if from_history else
        "Lo studio su StockTwits non è ancora nel servizio: il peso dello storico nella stima è provvisorio.", "info" if from_history else "warn"))
    rows = []
    for r in table:
        rows.append({
            "who": r["who"], "kind": {"label": "fonte ripresa", "tone": "info"} if r["is_source"] else None,
            "n": r["n"], "hits": r["hits"], "rate": 100 * r["rate"] if r["rate"] is not None else None,
            "est": 100 * r["est"], "range": f"{fmt_num(100 * r['low'])}% - {fmt_num(100 * r['high'])}%", "better": 100 * r["better"],
            "ret": 100 * r["mean_ret"] if r["mean_ret"] is not None else None,
            "hold": 100 * r["hold_ret"] if r["hold_ret"] is not None else None, "open": r["open"],
            "verdict": ({"label": f"{n_min} o più", "tone": "good"} if r["rated"] else
                        {"label": f"troppo poche: mancano {r['missing']}", "tone": "muted"}),
            "_detail": [{"label": "Dove", "text": ", ".join(r["platforms"]) or "non indicato"}],
        })
    out.append(B.table(
        "Punteggio di autori e fonti",
        [B.col("who", "Autore o fonte"), B.col("kind", "", "badge"), B.col("n", "Chiuse", "int"), B.col("hits", "Giuste", "int"),
         B.col("rate", "Quota", "pct", digits=0, hide_mobile=True),
         B.col("est", "Stima prudente", "pct", digits=1, help="quota attesa sulle prossime previsioni: la quota osservata avvicinata al 50% di una moneta, tanto più quanto meno previsioni ci sono"),
         B.col("range", "Tra", "mono", align="right", hide_mobile=True, help="la quota vera sta qui dentro con probabilità dell'80%"),
         B.col("better", "Meglio di una moneta", "pct", digits=0, help="probabilità che la quota vera superi il 50%"),
         B.col("ret", "Seguendo le previsioni", "pct", digits=1, hide_mobile=True, help="variazione media nella direzione detta, sulle previsioni chiuse"),
         B.col("hold", "Tenendo l'asset", "pct", digits=1, hide_mobile=True, help="variazione media degli stessi asset nelle stesse finestre, senza guardare la direzione detta"),
         B.col("open", "Aperte", "int", hide_mobile=True), B.col("verdict", "Previsioni chiuse", "badge")],
        rows, search=True, page=20,
        note=f"La regola chiede almeno {n_min} previsioni chiuse prima di leggere uno storico. Stima prudente = 50% + n / (n + {fmt_num(weight)}) della distanza della "
             "quota osservata dal 50%. «Seguendo le previsioni» e «Tenendo l'asset» usano le stesse finestre: sono uguali per chi dice sempre "
             "rialzo, e allora l'autore non ha aggiunto nulla al tenere l'asset. Chi riprende la previsione di una fonte non prende punti: il "
             f"punteggio va alla fonte. La stessa chiamata (stesso asset, stessa direzione) ripetuta entro {SAME_CALL_DAYS} giorni conta una volta."))
    return out


def _pers_row(label: str, p: dict | None) -> dict | None:
    if not p or p.get("rho") is None:
        return None
    return {"label": label, "authors": p["authors"], "rho": p["rho"], "p": p["rho_p"], "top": 100 * p["top_second"], "all": 100 * p["all_second"],
            "bottom": 100 * p["bottom_second"], "lift": 100 * p["lift"], "range": f"{fmt_num(100 * p['lift_low'], 1)} - {fmt_num(100 * p['lift_high'], 1)}"}


TRAIT_NAMES = {"record": "Quota di giuste (lo storico)", "bull": "Quota di etichette rialziste",
               "focus": "Quota di previsioni sul simbolo più nominato", "repeat": "Quota di previsioni che ripetono simbolo ed etichetta della precedente",
               "pace": "Previsioni al giorno"}


def curve_level(main: dict) -> tuple[float | None, list[int]]:
    """The curve of the first N forecasts against the next N has one comparison per row: a row is
    beyond repetition only below 5% divided by the number of rows. Returns that level and the N
    of the rows that pass."""
    rows = [k for k in main.get("curve") or [] if k.get("placebo_p") is not None]
    if not rows:
        return None, []
    level = 0.05 / len(rows)
    return level, [k["n"] for k in rows if k.get("rho") is not None and (k.get("rho_p") or 1) < 0.05 and (k.get("lift_low") or 0) > 0
                   and k["placebo_p"] < level]


def verdict(main: dict, n_min: int) -> tuple[str, str]:
    """What the study says, in one sentence, from its own numbers."""
    p, g, pl, w = (main.get(k) or {} for k in ("persistence", "persistence_gap", "placebo", "weight_raw"))
    if p.get("rho") is None:
        return "Lo studio non ha abbastanza autori con esito per dire se lo storico conta.", "warn"
    if not ((p.get("lift_low") or 0) > 0 and (p.get("rho_p") or 1) < 0.05):
        return ("Lo storico di un autore non distingue chi avrà ragione: il miglior quinto della prima metà non fa meglio degli altri nella "
                "seconda, oltre quanto farebbe il caso."), "warn"
    lift = f"{fmt_num(100 * p['lift'], 1)} punti"
    if not (g.get("rho") is not None and (g.get("lift_low") or 0) > 0 and (g.get("rho_p") or 1) < 0.05):
        return (f"Lo storico sembra contare ({lift} di vantaggio del miglior quinto), ma il vantaggio non regge con una pausa tra le due metà: "
                "viene da previsioni vicine nel tempo che condividono lo stesso esito."), "warn"
    share = "" if not w.get("strength") else (
        f" Nel registro, a {n_min} previsioni lo storico pesa "
        f"{il_pct(n_min / (n_min + (NO_INFORMATION if w.get('no_information') else w['strength'])))} della stima.")
    if pl.get("rho_p") is not None and pl["rho_p"] < 0.05:
        return (f"Lo storico dice qualcosa: il miglior quinto degli autori nella prima metà resta sopra gli altri di {lift} nella seconda, anche "
                "con una pausa tra le due metà e più di quanto succede spostando nel tempo la storia di ogni autore." + share), "good"
    beyond = curve_level(main)[1]
    long_record = "" if not beyond else (
        f" Fa eccezione chi ha uno storico lungo: con {' e '.join(str(n) for n in beyond)} previsioni alle spalle la correlazione con le "
        "successive supera quella delle storie spostate.")
    return (f"Chi ha avuto ragione tende ad averla ancora ({lift} di vantaggio del miglior quinto, anche con una pausa tra le due metà), ma "
            "non più di quanto succede spostando nel tempo la storia di ogni autore: dura l'esito di una chiamata ripetuta, non si vede una "
            "bravura nello scegliere direzione e momento." + long_record + share), "warn"


def tab_regola(h: dict | None) -> list[dict]:
    if not h:
        return [B.notice("Lo studio sulla collezione di StockTwits non è ancora nel servizio: la regola usa per ora valori provvisori.", "warn")]
    c, r = h["counts"], h["rule"]
    main = h["horizons"][str(r["main_horizon"])]
    if not main.get("authors_rated"):
        return [B.notice("Lo studio sulla collezione di StockTwits non ha ancora autori valutabili: mancano i prezzi.", "warn")]
    p = main.get("persistence") or {}
    text_, tone = verdict(main, int(r["n_min"]))
    out = [B.notice(text_, "info" if tone == "good" else tone), B.kpis([      # a notice is blue, amber or red: the green goes on the number
        B.kpi("Previsioni analizzate", main["forecasts"], f"di {fmt_num(main['authors'])} autori, {c['first_day'][:4]}-{c['last_day'][:4]}"),
        B.kpi("Giuste", fmt_pct(main["hit"], 1), f"contro il riferimento, a {r['main_horizon']} sedute; direzione semplice {fmt_pct(main['hit_raw'], 1)}"),
        B.kpi("Autori valutabili", main["authors_rated"], f"almeno {r['n_min']} previsioni in {r['min_days']} giorni diversi"),
        B.kpi("Vantaggio del miglior quinto", f"{fmt_num(100 * p['lift'], 1)} punti" if p.get("lift") is not None else "n.d.",
              "quota di giuste nella seconda metà, in più rispetto a tutti", tone if tone == "good" else None),
    ])]
    out.append(B.text("La regola, fissata prima di calcolare gli esiti", [
        "Una previsione è un messaggio che l'autore stesso ha etichettato come rialzista o ribassista e che nomina un solo simbolo. "
        "Conta una previsione per autore, simbolo e giorno; un giorno con entrambe le etichette è scartato.",
        f"L'ingresso è la {r['entry']}: i file danno il giorno del messaggio e non l'ora, quindi nel rendimento non entra nulla che l'autore "
        f"sapesse già. L'esito si misura dopo {', '.join(str(x) for x in r['horizons'])} sedute. La previsione è giusta quando il rendimento in "
        f"eccesso sul riferimento ha il segno dell'etichetta ({r['benchmark']}).",
        f"Un autore è valutabile con almeno {r['n_min']} previsioni con esito in almeno {r['min_days']} giorni diversi. La prova della persistenza "
        f"usa gli autori con almeno {2 * r['n_min']} previsioni: prima metà contro seconda metà, in ordine di tempo.",
    ]))
    gap = (main.get("persistence_gap") or {}).get("gap_days")
    rows = [_pers_row(label, main.get(key)) for label, key in (
        (f"{r['main_horizon']} sedute, contro il riferimento", "persistence"),
        ("direzione semplice, senza riferimento", "persistence_raw"),
        ("contro gli altri autori sullo stesso simbolo nella stessa settimana", "persistence_crowd"),
        ("al netto di quanto ha reso l'etichetta in quel mese", "persistence_stance"),
        (f"con una pausa di {gap} giorni tra le due metà", "persistence_gap"))]
    for hz in r["horizons"]:
        if hz != r["main_horizon"]:
            x = h["horizons"][str(hz)]
            rows.append(_pers_row(f"{times(hz, 'seduta', 'sedute')}, contro il riferimento", x.get("persistence")))
            rows.append(_pers_row(f"{times(hz, 'seduta', 'sedute')}, con una pausa di {(x.get('persistence_gap') or {}).get('gap_days')} giorni", x.get("persistence_gap")))
    out.append(B.table(
        "Lo storico di un autore dice qualcosa? Prima metà contro seconda metà",
        [B.col("label", "Misura"), B.col("authors", "Autori", "int"), B.col("rho", "Correlazione per ranghi", "num", digits=3),
         B.col("p", "p, autori rimescolati", "num", digits=3, help="quota di rimescolamenti degli autori con una correlazione almeno uguale"),
         B.col("top", "Miglior quinto, dopo", "pct", digits=1), B.col("all", "Tutti, dopo", "pct", digits=1),
         B.col("bottom", "Peggior quinto, dopo", "pct", digits=1, hide_mobile=True),
         B.col("lift", "Vantaggio (punti)", "num", digits=1), B.col("range", "Tra", "mono", align="right", hide_mobile=True)],
        [x for x in rows if x], sortable=False,
        note="Il miglior quinto è scelto sulla prima metà delle previsioni di ogni autore; le colonne «dopo» sono la quota di previsioni giuste "
             "nella seconda metà (per le righe al netto di qualcosa, la differenza da quel qualcosa). Con la pausa, la seconda metà comincia "
             "quando gli esiti della prima sono chiusi: nessun rendimento è condiviso. Rimescolare gli autori tratta le previsioni di un "
             "autore come indipendenti, e non lo sono: il confronto che conta è quello della tabella seguente."))
    pl = main.get("placebo") or {}
    if pl.get("runs") and p.get("rho") is not None:
        def moved(what: str, obs: float, mean: float, p95: float | None = None, prob: float | None = None, digits: int = 3) -> dict:
            return {"what": what, "obs": fmt_num(obs, digits), "mean": fmt_num(mean, digits), "p95": fmt_num(p95, digits) if p95 is not None else None,
                    "p": fmt_num(prob, 3) if prob is not None else None}
        out.append(B.table(
            "E se la storia di ogni autore fosse spostata nel tempo?",
            [B.col("what", "Misura"), B.col("obs", "Osservato", "mono", align="right"), B.col("mean", "Storia spostata, media", "mono", align="right"),
             B.col("p95", "Storia spostata, 95° percentile", "mono", align="right", hide_mobile=True),
             B.col("p", "Storie spostate almeno uguali", "mono", align="right", help="quota delle prove con le storie spostate che danno un valore almeno uguale all'osservato")],
            [moved("Correlazione tra prima e seconda metà", p["rho"], pl["rho_mean"], pl["rho_p95"], pl["rho_p"]),
             moved("Vantaggio del miglior quinto (punti)", 100 * p["lift"], 100 * pl["lift_mean"], 100 * pl["lift_p95"], pl["lift_p"], digits=1),
             moved("Autori valutabili sopra una moneta (%)", 100 * main["rated_above_coin"], 100 * pl["above_coin"], digits=1),
             moved("Autori valutabili sotto una moneta (%)", 100 * main["rated_below_coin"], 100 * pl["below_coin"], digits=1)],
            sortable=False,
            note=f"{pl['runs']} prove: in ognuna tutto quello che un autore ha scritto (simboli, etichette, distanze tra i messaggi) è spostato "
                 "insieme di uno-dodici mesi, avanti o indietro. Quello che è successo dopo non c'entra più con quello che è stato scritto: "
                 "resta solo l'effetto di ripetere la stessa chiamata mentre l'esito di un titolo dura. Sopra e sotto una moneta: quota di "
                 "autori il cui conto dista dal 50% più di quanto capita a una moneta una volta su venti."))
    level, beyond = curve_level(main)

    def reading(k: dict) -> dict:
        if k.get("rho") is None or (k.get("rho_p") or 1) >= 0.05 or (k.get("lift_low") or 0) <= 0:
            return {"label": "non distinguibile dal caso", "tone": "muted"}
        if k.get("placebo_p") is None:
            return {"label": "oltre il caso", "tone": "info"}
        return {"label": "oltre la ripetizione", "tone": "good"} if k["n"] in beyond else {"label": "come la ripetizione", "tone": "warn"}

    curve = [{"n": f"prime {k['n']}, poi altre {k['n']}", "authors": k["authors"], "rho": k.get("rho"), "moved": k.get("placebo_rho_mean"),
              "p95": k.get("placebo_rho_p95"), "p": k.get("placebo_p"), "lift": 100 * k["lift"] if k.get("lift") is not None else None,
              "range": f"{fmt_num(100 * k['lift_low'], 1)} - {fmt_num(100 * k['lift_high'], 1)}" if k.get("lift_low") is not None else "",
              "verdict": reading(k)} for k in main["curve"]]
    runs = max((k.get("placebo_runs") or 0 for k in main["curve"]), default=0)
    out.append(B.table(
        "Quante previsioni servono prima che lo storico conti",
        [B.col("n", "Storico usato"), B.col("authors", "Autori", "int"), B.col("rho", "Correlazione", "num", digits=3),
         B.col("moved", "Storia spostata, media", "num", digits=3), B.col("p95", "Storia spostata, 95° percentile", "num", digits=3, hide_mobile=True),
         B.col("p", "Storie spostate almeno uguali", "num", digits=3, help="quota delle prove con le storie spostate che danno una correlazione almeno uguale"),
         B.col("lift", "Vantaggio del miglior quinto (punti)", "num", digits=1, hide_mobile=True),
         B.col("range", "Tra", "mono", align="right", hide_mobile=True), B.col("verdict", "", "badge")],
        curve, sortable=False,
        note=f"Orizzonte di {r['main_horizon']} sedute, contro il riferimento. Ogni riga usa gli autori che hanno abbastanza previsioni; tra le "
             f"prime e le successive passa la pausa di {gap} giorni. "
             + (f"Le righe sono {round(0.05 / level)} e le prove {fmt_num(runs)}: una riga supera la ripetizione solo se meno "
                f"{il_pct(level, 1, 'di')} delle storie spostate la raggiunge, cioè il 5% diviso per il numero di righe." if level else
                "Il confronto con le storie spostate nel tempo non è disponibile per questa curva.")))
    traits = [t for t in main.get("traits") or [] if t.get("rho") is not None]
    if traits:
        def far(t: dict) -> bool:
            return t.get("rho") is not None and t["p"] < 0.05 / len(traits)
        trows = []
        for t in traits:
            net = t.get("net") or {}
            trows.append({"what": TRAIT_NAMES.get(t["trait"], t["trait"]), "rho": t["rho"], "p": t["p"], "net": net.get("rho"), "net_p": net.get("p"),
                          "high": 100 * t["high"], "low": 100 * t["low"],
                          "verdict": ({"label": "più giuste dopo" if net["rho"] > 0 else "meno giuste dopo", "tone": "good" if net["rho"] > 0 else "bad"}
                                      if far(t) and far(net) and (t["rho"] > 0) == (net["rho"] > 0) else
                                      {"label": "solo per l'etichetta", "tone": "warn"} if far(t) else {"label": "non distingue", "tone": "muted"})})
        out.append(B.table(
            "Quali tratti distinguono chi avrà ragione",
            [B.col("what", "Tratto, misurato sulla prima metà"), B.col("rho", "Correlazione con le giuste dopo", "num", digits=3),
             B.col("p", "p", "num", digits=3, hide_mobile=True), B.col("net", "Al netto dell'etichetta", "num", digits=3),
             B.col("net_p", "p", "num", digits=3, hide_mobile=True), B.col("high", "Giuste dopo, quinto più alto", "pct", digits=1, hide_mobile=True),
             B.col("low", "Quinto più basso", "pct", digits=1, hide_mobile=True), B.col("verdict", "", "badge")],
            trows, sortable=False,
            note=f"{fmt_num(traits[0]['authors'])} autori con almeno {2 * r['n_min']} previsioni: il tratto è misurato sulla prima metà, le giuste "
                 "sulla seconda, contro il riferimento. «Al netto dell'etichetta»: tolta la quota di giuste che in quel mese ha avuto chiunque "
                 "con la stessa etichetta sullo stesso tipo di asset. Un tratto distingue solo se regge in entrambe le colonne con lo stesso "
                 f"segno e con p sotto il 5% diviso {i_num(len(traits), 'per')} tratti; p è la quota di rimescolamenti degli autori con una correlazione "
                 "almeno altrettanto lontana da zero. Con tanti autori anche una differenza piccola è distinguibile dal caso: quanto vale "
                 "si legge nelle due colonne dei quinti."))
    q = main["rated_hit_quantiles"]
    out.append(B.table(
        "Gli autori valutabili",
        [B.col("what", "Voce"), B.col("value", "Valore", "mono", align="right")],
        [{"what": "Autori valutabili e loro previsioni", "value": f"{fmt_num(main['authors_rated'])} · {fmt_num(main['forecasts_of_rated'])}"},
         {"what": "Quota di giuste: 5°, 25°, 50°, 75°, 95° percentile",
          "value": " · ".join(fmt_pct(q[k]) for k in ("0.05", "0.25", "0.5", "0.75", "0.95"))},
         {"what": "Previsioni per autore: mediana, 90° e 99° percentile",
          "value": " · ".join(fmt_num(main["count_quantiles"][k]) for k in ("0.5", "0.9", "0.99"))}],
        sortable=False))
    base = []
    for hz in r["horizons"]:
        for x in h["horizons"][str(hz)].get("by_sign") or []:
            if x["n"]:
                base.append({"h": hz, "what": x["sign"], "n": x["n"], "hit": 100 * x["hit"], "raw": 100 * x["hit_raw"], "ret": 100 * x["median_return"],
                             "med": 100 * x["median_excess"]})
    out.append(B.table(
        "Il seguace medio: quanto spesso una previsione è giusta",
        [B.col("h", "Sedute", "int"), B.col("what", "Etichetta"), B.col("n", "Previsioni", "int"),
         B.col("hit", "Giuste contro il riferimento", "pct", digits=1), B.col("raw", "Giuste, direzione semplice", "pct", digits=1),
         B.col("ret", "Rendimento mediano del titolo", "pct", digits=2, hide_mobile=True),
         B.col("med", "Guadagno mediano", "pct", digits=2, help="contro il riferimento, nella direzione dell'etichetta")],
        base, sortable=False, note=f"Le etichette rialziste sono {il_pct(c['bull_share'])} del totale."))
    cls = [{"what": k["class"], "n": k["n"], "hit": 100 * k["hit"] if k["hit"] is not None else None,
            "raw": 100 * k["hit_raw"] if k["hit_raw"] is not None else None} for k in main["by_class"] if k["n"]]
    yrs = [{"what": str(k["year"]), "n": k["n"], "hit": 100 * k["hit"], "raw": 100 * k["hit_raw"], "bull": 100 * k["bull_share"]} for k in main["by_year"]]
    out.append(B.table("Per tipo di asset", [B.col("what", "Tipo"), B.col("n", "Previsioni", "int"), B.col("hit", "Giuste contro il riferimento", "pct", digits=1),
                                             B.col("raw", "Direzione semplice", "pct", digits=1)], cls, sortable=False))
    out.append(B.table("Per anno", [B.col("what", "Anno"), B.col("n", "Previsioni", "int"), B.col("hit", "Giuste contro il riferimento", "pct", digits=1),
                                    B.col("raw", "Direzione semplice", "pct", digits=1), B.col("bull", "Etichette rialziste", "pct", digits=0)],
                       yrs, sortable=False))
    pr, pw = main.get("weight") or {}, main.get("weight_raw") or {}
    if pr.get("strength") and pw.get("strength"):
        def cell(w: dict, key: str, digits: int = 5) -> str:
            return fmt_num(w[key], digits)
        def span(w: dict) -> str:
            return f"{fmt_num(w['strength_low'])} - {fmt_num(w['strength_high'])}" if w.get("strength_low") is not None else "n.d."
        rows = [{"what": "Peso del punto di partenza, in previsioni", "ref": "nessun limite" if pr["no_information"] else fmt_num(pr["strength"]),
                 "raw": "nessun limite" if pw["no_information"] else fmt_num(pw["strength"])},
                {"what": "Lo stesso peso, in 8 divisioni su 10 degli autori", "ref": span(pr), "raw": span(pw)},
                {"what": f"Quanto conta lo storico con {r['n_min']} previsioni", "ref": fmt_pct(pr["weight_at_n_min"], 1), "raw": fmt_pct(pw["weight_at_n_min"], 1)},
                {"what": "Quota media di giuste, prima e dopo", "ref": f"{fmt_pct(pr['mean_first'], 1)} · {fmt_pct(pr['mean_second'], 1)}",
                 "raw": f"{fmt_pct(pw['mean_first'], 1)} · {fmt_pct(pw['mean_second'], 1)}"},
                {"what": "Errore dopo: stima prudente", "ref": cell(pr, "logloss_shrunk"), "raw": cell(pw, "logloss_shrunk")},
                {"what": "Errore dopo: storico preso alla lettera", "ref": cell(pr, "logloss_raw"), "raw": cell(pw, "logloss_raw")},
                {"what": "Errore dopo: nessuno storico, tutti alla media", "ref": cell(pr, "logloss_mean"), "raw": cell(pw, "logloss_mean")},
                {"what": "Errore di una moneta", "ref": cell(pr, "logloss_coin"), "raw": cell(pw, "logloss_coin")}]
        out.append(B.table(
            "Quanto pesa uno storico", [B.col("what", "Voce"), B.col("ref", "Contro il riferimento", "mono", align="right"),
                                        B.col("raw", "Direzione semplice", "mono", align="right")], rows, sortable=False,
            note="La quota di un autore dopo è prevista come la media di tutti più w volte la distanza dell'autore dalla media prima, con "
                 "w = n / (n + peso). Il peso è quello che prevede meglio la seconda metà su una metà degli autori presa a caso; gli errori "
                 f"sono misurati sull'altra metà (perdita logaritmica media per previsione: più bassa è meglio). {fmt_num(pr['authors'])} autori, "
                 f"{pr.get('splits', 1)} divisioni a caso: il peso è la mediana, gli errori sono medie. Il livello della media non entra nella "
                 "prova, perché si sposta con il mercato: per questo nel registro di UGT il punto di partenza è una moneta, con il peso della "
                 "colonna della direzione semplice."))
    cov = c["forecasts_with_prices"] / max(1, c["forecasts"])
    covered = [k["class"] for k in main["by_class"] if k["n"]]
    out.append(B.text("Dati e limiti", [
        f"Collezione pubblica di StockTwits ({c['first_day'][:4]}-{c['last_day'][:4]}) che accompagna {ST_PAPER}: "
        f"{fmt_num(c['messages_single_symbol'])} messaggi con "
        f"etichetta e un solo simbolo, {fmt_num(c['forecasts'])} previsioni di {fmt_num(c['authors'])} autori. Lo studio usa i "
        f"{fmt_num(c['symbols_universe'])} simboli più citati; hanno un prezzo {fmt_num(c['symbols_with_prices'])} simboli, che coprono "
        f"{il_pct(cov)} delle previsioni.",
        ("Per ora hanno un prezzo solo i token, e sono quelli che UGT segue oggi: i token scomparsi nel frattempo restano fuori, quindi i "
         "numeri di questa scheda valgono per i sopravvissuti. Le azioni e i fondi, che sono la gran parte della collezione, entrano "
         "quando i loro prezzi sono scaricati. " if "azioni e fondi" not in covered else
         "I titoli usciti dal listino non hanno più prezzi nelle fonti gratuite e restano fuori: tra questi ci sono molti dei titoli più "
         "speculativi, quindi il risultato vale per i titoli sopravvissuti. I prezzi delle azioni non includono i dividendi. ")
        + "La collezione è chiusa: serve a fissare la regola, non dà segnali di oggi. Il registro di UGT applica la stessa regola alle "
          "previsioni inserite a mano.",
        "Gli autori del registro non sono quelli di StockTwits e i loro orizzonti sono più lunghi: il peso misurato qui è il punto di partenza "
        "disponibile, non una proprietà di chi verrà registrato. Il punteggio del registro vale per le previsioni registrate: se di un "
        "autore se ne registrano solo alcune, misura quelle e non l'autore.",
    ]))
    return out


def main() -> None:
    t = now()
    today = t.date()
    h = history()
    n_min, weight, from_history = rule(h)
    listed = [f for f in inputs.items("forecasts") if f.get("author") and f.get("asset") and parse_ts(f.get("said_at")) is not None]
    # a moment before FIRST_DAY or after today is a slip of the hand (the year 1, a year with a digit too many): not counted, and said
    items = [f for f in listed if FIRST_DAY <= parse_ts(f["said_at"]).date() <= today + timedelta(days=1)]
    odd_dates = len(listed) - len(items)
    series: dict[str, prices.Series | None] = {}
    problems: dict[str, str] = {}
    oldest = min((parse_ts(f["said_at"]).date() for f in items), default=today)
    start = (oldest - timedelta(days=30)).isoformat()
    for asset in sorted({f["asset"] for f in items}):
        try:
            s = prices.get(asset, start=min(start, "2024-01-01"))
            s = series[asset] = final_part(s, today)
            if s.stale:
                problems[asset] = f"prezzi fermi {il_day(s.last_day, 'a')} ({s.error})"
        except prices.PriceError as e:
            series[asset] = None
            problems[asset] = str(e)
    rows = []
    for f in items:
        r = dict(f)
        r["outcome"] = outcome(f, series.get(f["asset"]), today)
        rows.append(r)
    units = scored_units(rows)
    table = author_table(units, n_min, weight)
    last_price = max((s.last_day for s in series.values() if s is not None and s.last_day), default=None)
    B.write_tab("smwa1", "registro", tab_registro(rows, units, series, problems), data_through=last_price,
                extra={"inputs_version": {"forecasts": inputs.version("forecasts")}})
    B.write_tab("smwa1", "autori", tab_autori(table, units, n_min, weight, from_history), data_through=last_price,
                extra={"inputs_version": {"forecasts": inputs.version("forecasts")}})
    B.write_tab("smwa1", "regola", tab_regola(h), data_through=(h or {}).get("counts", {}).get("last_day"))
    closed = [u for u in units if u["outcome"]["status"] == "closed"]
    hits = sum(1 for u in closed if u["outcome"]["hit"])
    log(f"previsioni {len(rows)}, nel punteggio {len(units)}, chiuse {len(closed)}, autori {len(table)}")
    if items and all(s is None for s in series.values()):
        raise StepError("nessun prezzo disponibile per gli asset del registro: " + "; ".join(f"{k}: {v}" for k, v in list(problems.items())[:3]))
    msg = (f"{times(len(rows), 'previsione registrata', 'previsioni registrate')}, {len(units)} nel punteggio, {times(len(closed), 'chiusa', 'chiuse')}"
           + (f", {times(hits, 'giusta', 'giuste')}" if closed else "")
           if rows else "registro vuoto: nessuna previsione inserita")
    warnings = [f"{k}: {v}" for k, v in problems.items()]
    if odd_dates:
        warnings.insert(0, f"{times(odd_dates, 'previsione ha', 'previsioni hanno')} una data impossibile (prima del {FIRST_DAY.year} o nel futuro): "
                           f"non {'è contata' if odd_dates == 1 else 'sono contate'}; va corretta nel registro")
    finish(STEP, msg, data_through=last_price or day(t), warnings=warnings)


if __name__ == "__main__":
    run_step(STEP, main)
