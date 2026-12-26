"""NA 3, daily: which stablecoins are away from their peg today, and what that would mean on the map.

The price of every dollar stablecoin with at least 50 million dollars in circulation is read from
DefiLlama (now, and day by day for the last 90 days). A coin 0.5% under its peg is watched, 2% under
is an alarm; for those the map of the weekly step is asked what would fall if the price stayed there.
The tab Scenario is written here too: positions entered in UGT that are tokens of the map, the table
of the damage, the choice of a token (its file is written by the weekly step).

Nothing is assumed when the source is silent: a coin without a price is listed as such and raises no
alarm; without a map the tab says that the map is being built.
"""
from __future__ import annotations

from datetime import datetime

from .. import blocks as B
from .. import config, defi, inputs, na3, rscript, shared
from .. import na3_pages as pages
from ..util import NBSP, StepError, day, finish, fmt_num, fmt_pct, fmt_usd, il_day, il_pct, log, now, read_json, read_kept, run_step, write_json, times

STEP = "na3_daily"
MIN_CIRCULATING = 50e6        # dollars in circulation for a stablecoin to be followed
WATCH, ALARM = 0.005, 0.02    # distance under the peg
HISTORY_DAYS = 90
MAP_OLD_DAYS = 10             # a map older than this is flagged in the page
MAX_SCENARIOS = 5             # coins away from the peg whose scenario is shown
STRESS_ROWS = 60
STATE = {"alarm": ("allarme", "bad"), "watch": ("attenzione", "warn"), "ok": ("in parità", "good"), "none": ("senza prezzo", "muted")}


# ------------------------------------------------------------------------------------------
# prices
# ------------------------------------------------------------------------------------------
def state_of(price: float | None) -> str:
    if price is None:
        return "none"
    if price <= 1 - ALARM:
        return "alarm"
    return "watch" if price <= 1 - WATCH else "ok"


def peg_rows(stables: list[dict], days: list[str], series: dict[str, list]) -> list[dict]:
    """One row per dollar stablecoin followed, with today's price and what the last 90 days show."""
    out = []
    for s in stables:
        if s["peg"] != "peggedUSD" or (s["circulating"] or 0.0) < MIN_CIRCULATING:
            continue
        hist = series.get(s["gecko"]) or [] if s["gecko"] else []
        seen = [(d, v) for d, v in zip(days[-HISTORY_DAYS:], hist[-HISTORY_DAYS:]) if v]
        week = [v for _, v in seen[-7:]] if seen and seen[-1][0] >= days[-7] else []
        low = min(seen, key=lambda x: x[1]) if seen else None
        price = s["price"]
        out.append({"id": s["id"], "symbol": s["symbol"], "name": s["name"], "mechanism": s["mechanism"], "circulating": s["circulating"],
                    "price": price, "state": state_of(price), "low7": min(week) if week else None,
                    "low90": low[1] if low else None, "low90_day": low[0] if low else None,
                    "below": sum(1 for _, v in seen if v <= 1 - WATCH), "days": len(seen),
                    "last": seen[-1] if seen else None, "history": seen})
    return out


def map_token(m: pages.Map | None, coin: dict) -> str | None:
    """The token of the map that is this stablecoin (the symbol alone is not enough: homonyms exist)."""
    if m is None:
        return None
    sym = m.token_of(coin["symbol"])
    return sym if sym and str(m.tokens[sym].get("stable_id")) == str(coin["id"]) else None


def run_scenarios(m: pages.Map, shocks: dict[str, dict[str, float]]) -> dict[str, dict]:
    """Scenarios with the given losses, computed in R on the tables of the map."""
    folder = config.work("na3") / "daily"
    folder.mkdir(parents=True, exist_ok=True)
    spec, out = folder / "scenarios.json", folder / "scenarios_r.json"
    write_json(spec, {"tokens": [], "losses": [], "min_share": 0.001, "min_usd": 100_000.0,
                      "custom": [{"id": k, "shocks": v} for k, v in shocks.items()]}, digits=None)
    out.unlink(missing_ok=True)
    rscript.run("calcolo degli scenari", "na3_contagion.R", m.folder, "scenarios", spec, out)
    body = read_kept(out, None)
    if not isinstance(body, dict) or not isinstance(body.get("scenarios"), list):
        raise StepError("calcolo degli scenari: lo script R non ha scritto risultati")
    return {s["id"]: s for s in body["scenarios"]}


def _main_rule(sc: dict) -> dict:
    return next((r for r in sc["results"] if r["rule"] == pages.MAIN and r.get("par")), sc["results"][0])


def matters(sc: dict) -> bool:
    """A scenario worth its tables: something beyond the direct loss, or a protocol that loses 5%.
    An amount under a dollar is the residue of the sums (pages.MIN_EFFECT_USD), not an effect: tables of
    zeros say less than the sentence."""
    r = _main_rule(sc)
    return r["indirect"] >= pages.MIN_EFFECT_USD or r["protocols_over"] > 0 or r["unpaid"] >= pages.MIN_EFFECT_USD


def small_effect(sc: dict) -> str:
    r = _main_rule(sc)
    worst = max((p["share"] for p in r["protocols"]), default=0.0)
    return (f"Effetto contenuto: perdita diretta di {fmt_usd(r['direct'])}, nessun protocollo perde più {il_pct(max(worst, 0.001), 1, 'di')} "
            f"del suo valore e nessun altro token della mappa ne dipende.")


# ------------------------------------------------------------------------------------------
# tab Parità
# ------------------------------------------------------------------------------------------
def tab_parita(m: pages.Map | None, coins: list[dict], scenarios: dict[str, dict], others: list[str], today: str) -> list[dict]:
    alarm = [c for c in coins if c["state"] == "alarm"]
    watch = [c for c in coins if c["state"] == "watch"]
    silent = [c for c in coins if c["state"] == "none"]
    names = lambda cs: ", ".join(c["symbol"] for c in cs[:6]) + ("…" if len(cs) > 6 else "")   # noqa: E731
    out = [B.kpis([
        B.kpi("Stablecoin seguite", len(coins), f"ancorate al dollaro, almeno {fmt_usd(MIN_CIRCULATING)} in circolazione"),
        B.kpi("In allarme", len(alarm), names(alarm) or f"nessuna oltre {il_pct(ALARM)} sotto la parità", "bad" if alarm else "good"),
        B.kpi("In attenzione", len(watch), names(watch) or f"nessuna tra {il_pct(WATCH, 1)} e {il_pct(ALARM)} sotto la parità",
              "warn" if watch else "good"),
        B.kpi("Senza prezzo", len(silent), "la fonte non dà un prezzo: nessun giudizio", "muted"),
    ])]
    rows = []
    for c in coins:
        label, tone = STATE[c["state"]]
        sym = map_token(m, c)
        detail = []
        if c["low90"] is not None:
            detail.append({"label": "Ultimi 90 giorni", "text": f"minimo {fmt_num(c['low90'], 4)} {il_day(c['low90_day'])}; {times(c['below'], 'giorno', 'giorni')} su {c['days']} "
                                                                f"ad almeno {il_pct(WATCH, 1)} sotto la parità"})
        if c["price"] is None and c["last"]:
            detail.append({"label": "Ultimo prezzo noto", "text": f"{fmt_num(c['last'][1], 4)} {il_day(c['last'][0])}"})
        rows.append({"name": f"{c['name']} ({c['symbol']})", "state": {"label": label, "tone": tone}, "price": c["price"],
                     "dev": 100 * (c["price"] - 1) if c["price"] is not None else None, "low7": c["low7"], "low90": c["low90"], "below": c["below"],
                     "mechanism": pages.MECHANISM.get(c["mechanism"], c["mechanism"]), "circulating": c["circulating"],
                     "held": (m.tokens[sym]["held"] or None) if sym else None, "_detail": detail,
                     "_tone": tone if c["state"] in ("alarm", "watch") else None})
    rows.sort(key=lambda r: (r["price"] is None, r["price"] if r["price"] is not None else 0.0))
    out.append(B.table(
        "Distanza dalla parità",
        [B.col("name", "Stablecoin"), B.col("state", "", "badge"), B.col("price", "Prezzo", "num", digits=4),
         B.col("dev", "Scarto", "pct", digits=2, help="rispetto a un dollaro"), B.col("low7", "Minimo 7 giorni", "num", digits=4, hide_mobile=True),
         B.col("low90", "Minimo 90 giorni", "num", digits=4, hide_mobile=True),
         B.col("below", "Giorni sotto", "int", help=f"giorni, degli ultimi 90, ad almeno {il_pct(WATCH, 1)} sotto la parità", hide_mobile=True),
         B.col("mechanism", "Garanzia", hide_mobile=True), B.col("circulating", "In circolazione", "usd", hide_mobile=True),
         B.col("held", "Nei protocolli della mappa", "usd", hide_mobile=True)],
        rows, sortable=True, search=True, page=20,
        note=f"Attenzione {il_pct(WATCH, 1, 'da')} sotto la parità, allarme {il_pct(ALARM, 0, 'da')}. Prezzo corrente e storia giornaliera (alle 00:00 UTC) "
             f"di DefiLlama: un minimo toccato durante la giornata non compare nella storia."))

    drawn = sorted((c for c in coins if c["price"] is not None and len(c["history"]) >= 30), key=lambda c: c["low90"])[:6]
    if drawn:
        x = sorted({d for c in drawn for d, _ in c["history"]})
        lines = []
        for c in drawn:
            h = dict(c["history"])
            lines.append({"name": c["symbol"], "values": [h.get(d) for d in x]})
        out.append(B.series("Le sei più lontane dalla parità negli ultimi 90 giorni", x, lines, digits=4,
                            note="Prezzo in dollari alle 00:00 UTC di ogni giorno."))

    shown = (alarm + watch)[:MAX_SCENARIOS]
    for c in sorted(shown, key=lambda c: c["price"]):
        sym = map_token(m, c)
        head = f"Se {c['symbol']} restasse a {fmt_num(c['price'], 4)}"
        loss = il_pct(1 - c["price"], 1, "di")
        if m is None:
            out.append(B.text(head, ["La mappa dei protocolli non è ancora pronta: lo scenario sarà calcolato alla prossima esecuzione."]))
        elif sym is None:
            out.append(B.text(head, [f"{c['name']} non è tra i token tenuti dai protocolli della mappa per almeno {fmt_usd(na3.MIN_HOLDING)}, "
                                     f"oppure il simbolo non lo distingue da un altro token: una perdita {loss} non produce effetti misurabili "
                                     f"sulla mappa."]))
        elif f"peg-{m.tokens[sym]['id']}" in scenarios:
            t = m.tokens[sym]
            sc = scenarios[f"peg-{t['id']}"]
            intro = (f"Perdita {loss} applicata a {sym} sulla mappa {il_day(m.day, 'di')}: i protocolli ne tengono {fmt_usd(t['held'])}, "
                     f"in {fmt_num(t['holders'])}.")
            if matters(sc):
                out.append(B.text(head, [intro]))
                out.extend(pages.scenario_blocks(m, sc, suffix=f" se {sym} resta a {fmt_num(c['price'], 4)}"))
            else:
                out.append(B.text(head, [intro + " " + small_effect(sc)]))
    if "peg-all" in scenarios and m is not None and matters(scenarios["peg-all"]):
        out.append(B.text("Se tutte restassero dove sono", ["Le perdite di oggi applicate insieme a tutte le stablecoin in attenzione o in allarme "
                                                            "presenti nella mappa."]))
        out.extend(pages.scenario_blocks(m, scenarios["peg-all"], suffix=", tutte insieme"))
    out.append(B.text("Cosa non è seguito", [
        "Stablecoin ancorate ad altre valute" + (f" ({', '.join(others[:8])})" if others else "") + ": il prezzo è in dollari e lo scarto "
        "dipenderebbe dal cambio. Stablecoin con meno di 50 milioni di dollari in circolazione. Token che maturano un rendimento e non hanno una "
        "parità fissa (le quote dei depositi): per quelli vale lo scenario della scheda Scenario.",
    ]))
    return out


# ------------------------------------------------------------------------------------------
# tab Scenario
# ------------------------------------------------------------------------------------------
def positions() -> list[dict]:
    """Crypto positions known to UGT: read from the brokers, or entered by hand."""
    out = []
    for p in shared.table("portfolio.json", "items"):
        if str(p.get("asset_class") or "").lower() == "crypto" and p.get("symbol") and (p.get("quantity") or 0) > 0:
            out.append({"symbol": str(p["symbol"]).upper(), "where": p.get("broker_label") or p.get("broker_code") or "broker",
                        "amount": fmt_num(p["quantity"], 4 if p["quantity"] < 100 else 0)})
    for p in inputs.items("positions"):
        if p.get("kind") == "crypto" and p.get("symbol"):
            amount = fmt_num(p["value_eur"]) + NBSP + "€" if p.get("value_eur") else fmt_num(p.get("quantity"), 4 if (p.get("quantity") or 0) < 100 else 0)
            out.append({"symbol": str(p["symbol"]).upper(), "where": p.get("broker") or "inserita a mano", "amount": amount})
    return out


def positions_block(m: pages.Map, coins: list[dict]) -> dict:
    pos = positions()
    if not pos:
        return B.notice("Nessuna posizione in cripto nota a UGT: quelle dei broker arrivano da sole, le altre si inseriscono nella scheda "
                        "Portafoglio del progetto NA 1. Qui compariranno con ciò da cui dipendono.", "info")
    falls = m.falls_with()
    by_id = {str(c["id"]): c for c in coins}
    rows = []
    for p in pos:
        sym = m.token_of(p["symbol"])
        if sym is None:
            rows.append({"symbol": p["symbol"], "where": p["where"], "amount": p["amount"], "what": "non è tra i token della mappa", "_tone": None})
            continue
        t = m.tokens[sym]
        coin = by_id.get(str(t.get("stable_id"))) if t.get("stable") else None
        drag = falls.get(sym, [])
        peg = None
        if coin:
            label, tone = STATE[coin["state"]]
            peg = {"label": label + (f" · {fmt_num(coin['price'], 4)}" if coin["price"] is not None else ""), "tone": tone}
        rows.append({"symbol": p["symbol"] + (f" (contato come {sym})" if sym != p["symbol"] else ""), "where": p["where"], "amount": p["amount"],
                     "what": pages.what_it_is(m, sym), "peg": peg, "depends": "; ".join(pages.depends_on(m, sym)) or None,
                     "falls": [{"label": f"{s} −{fmt_pct(v, 0 if v >= 0.095 else 1)}", "tone": "warn"} for s, v in drag[:5]],
                     "held": t["held"], "_tone": "warn" if coin and coin["state"] in ("alarm", "watch") else None})
    return B.table(
        "Posizioni in cripto note a UGT",
        [B.col("symbol", "Posizione"), B.col("where", "Dove", hide_mobile=True), B.col("amount", "Quantità", "mono", align="right", hide_mobile=True),
         B.col("what", "Che cos'è"), B.col("peg", "Parità oggi", "badge"), B.col("depends", "Dipende da", hide_mobile=True),
         B.col("falls", "Perde se un altro perde il 25%", "chips", help="token la cui perdita del 25% farebbe scendere questa posizione, e di quanto"),
         B.col("held", "Tenuto dai protocolli", "usd", hide_mobile=True)],
        rows, sortable=False,
        note="Dipendenze note alla mappa: una posizione senza dipendenze non è per questo sicura, soltanto non ha garanzie visibili sulla catena.")


def tab_scenario(m: pages.Map, coins: list[dict], today: str) -> tuple[list[dict], dict]:
    r = read_json(m.folder / "map_r.json", None)
    if not r:
        raise StepError("risultati della mappa non leggibili")
    n = m.meta["notes"]
    away = [c for c in coins if c["state"] in ("alarm", "watch")]
    age = (datetime.strptime(today, "%Y-%m-%d") - datetime.strptime(m.day, "%Y-%m-%d")).days
    out = []
    if age > MAP_OLD_DAYS:
        out.append(B.notice(f"La mappa è {il_day(m.day, 'di')} ({age} giorni fa): l'aggiornamento settimanale non è riuscito. Gli scenari sono calcolati su "
                            "quella mappa.", "warn"))
    out.append(B.kpis([
        B.kpi("Valore nella mappa", fmt_usd(n["total"]), f"{fmt_num(n['protocols'])} protocolli, mappa {il_day(m.day, 'di')}", "info"),
        B.kpi("Token con uno scenario", sum(1 for t in m.tokens.values() if t["held"] >= 1e6), "tenuti dai protocolli per almeno un milione di dollari"),
        B.kpi("Stablecoin lontane dalla parità", len(away), ", ".join(c["symbol"] for c in away[:6]) + " · scheda Parità" if away
              else "nessuna oggi", "warn" if away else "good"),
        B.kpi("Token legati ad altri", n["claims"] + n["par"], "diritti su un protocollo o creazione alla pari: è da qui che passa il secondo giro"),
    ]))
    out.append(positions_block(m, coins))
    loss = il_pct(r["params"]["loss"])
    rows = [{"token": s["token"], "kind": {"label": "stablecoin", "tone": "info"} if (m.tokens.get(s["token"]) or {}).get("stable") else None,
             "held": s["held"], "total": s["total"], "indirect": s["indirect"], "over": s["protocols_over"], "tokens": s["tokens_hit"],
             "unpaid": s["unpaid"], "alt": s["total_debtrank"]} for s in r["stress"][:STRESS_ROWS]]
    out.append(B.table(
        f"Se un token perde {loss}: i più dannosi",
        [B.col("token", "Token"), B.col("kind", "", "badge"), B.col("held", "Tenuto dai protocolli", "usd", hide_mobile=True),
         B.col("total", "Perdita dei protocolli", "usd", help="di chi tiene il token e, al secondo giro, di chi tiene un token che ne dipende"),
         B.col("indirect", "Di cui al secondo giro", "usd"),
         B.col("over", "Protocolli oltre il 5%", "int"), B.col("tokens", "Altri token colpiti", "int", hide_mobile=True),
         B.col("unpaid", "Debito non coperto", "usd", hide_mobile=True), B.col("alt", "Stima severa", "usd", help=pages.ALT_HELP, hide_mobile=True)],
        rows, sort="total", page=15, search=True,
        note="Perdite dei protocolli della mappa, ponti esclusi. Sotto, lo stesso calcolo per un token a scelta e per quattro misure della "
             "perdita."))
    items = [{"id": t["id"], "label": sym + (f" · {t['stable_name']}" if t.get("stable_name") and t["stable_name"].upper() != sym else ""),
              "sub": f"{fmt_usd(t['held'])} · {times(t['holders'], 'protocollo', 'protocolli')}"}
             for sym, t in sorted(m.tokens.items(), key=lambda kv: (-kv[1]["held"], kv[0])) if t["held"] >= 1e6]
    default = next((i["id"] for i in items if i["id"] == (m.tokens.get("USDC") or {}).get("id")), items[0]["id"] if items else None)
    picker = {"label": "Scenario per un token", "placeholder": "Cercare un token: USDC, ETH, DAI…", "prefix": "token-", "items": items,
              "default": default, "empty": "Nessun token con uno scenario."}
    return out, picker


# ------------------------------------------------------------------------------------------
# main
# ------------------------------------------------------------------------------------------
def followed(coins: int, away: int) -> str:
    return f"{times(coins, 'stablecoin seguita', 'stablecoin seguite')}, {times(away, 'lontana', 'lontane')} dalla parità"


def main() -> None:
    t = now()
    today = day(t)
    m = pages.current()
    stables = defi.stablecoins(max_age_hours=1)
    days, series = defi.stable_prices(max_age_hours=12)
    coins = peg_rows(stables, days, series)
    if len(coins) < 10:
        raise StepError(f"DefiLlama elenca solo {len(coins)} stablecoin sopra la soglia: elenco non credibile, schede non aggiornate")
    others = sorted({s["symbol"] for s in stables if s["peg"] != "peggedUSD" and (s["circulating"] or 0.0) >= MIN_CIRCULATING})
    away = sorted((c for c in coins if c["state"] in ("alarm", "watch")), key=lambda c: c["price"])
    log(f"stablecoin seguite: {len(coins)}, lontane dalla parità: {len(away)}")

    scenarios: dict[str, dict] = {}
    if m is not None:
        shocks: dict[str, dict[str, float]] = {}
        together: dict[str, float] = {}
        for c in away:
            sym = map_token(m, c)
            if sym:
                together[sym] = round(1 - c["price"], 6)
                if c in away[:MAX_SCENARIOS]:
                    shocks[f"peg-{m.tokens[sym]['id']}"] = {sym: round(1 - c["price"], 6)}
        if len(together) > 1:
            shocks["peg-all"] = together
        if shocks:
            scenarios = run_scenarios(m, shocks)

    B.write_tab("na3", "parita", tab_parita(m, coins, scenarios, others, today), data_through=today)
    if m is None:
        B.write_tab("na3", "scenario", [B.notice(
            "La mappa dei protocolli è costruita dal passo settimanale: alla prima esecuzione legge circa 300 protocolli da DefiLlama e richiede "
            "alcuni minuti. Questa scheda si compila da sola appena la mappa è pronta.", "info")], data_through=None)
        finish(STEP, f"{followed(len(coins), len(away))}; mappa dei protocolli non ancora pronta", data_through=today)
        return
    blocks, picker = tab_scenario(m, coins, today)
    B.write_tab("na3", "scenario", blocks, data_through=m.day,
                extra={"picker": picker, "inputs_version": {"positions": inputs.version("positions")}})
    names = ", ".join(c["symbol"] for c in away[:4])
    finish(STEP, followed(len(coins), len(away)) + (f" ({names})" if away else "") + f"; mappa {il_day(m.day, 'di')}",
           data_through=today)


if __name__ == "__main__":
    run_step(STEP, main)
