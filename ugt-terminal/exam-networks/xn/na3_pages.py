"""NA 3: what the weekly and the daily step share. The map in use, and the blocks that tell a scenario."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import blocks as B
from . import config
from .util import fmt_num, fmt_pct, fmt_usd, i_num, il_day, il_pct, read_kept, times

MAIN, ALT = "clearing", "debtrank"
# The sums of a scenario come from R in dollars with the residue of the arithmetic: an uncovered debt of a
# thousandth of a cent, on a map of billions, is a debt covered. Under a dollar an amount counts as nothing.
MIN_EFFECT_USD = 1.0
MAIN_LABEL = "a conti fatti"            # Eisenberg-Noe: a debt loses only what its collateral no longer covers
ALT_LABEL = "stima severa"              # DebtRank: a debt loses in proportion to the margin of collateral used up
ALT_HELP = ("stima severa (DebtRank): un debito perde in proporzione al margine di garanzia consumato, anche se le garanzie bastano ancora; "
            "con un margine sottile arriva presto al 100%")
ROUND_HELP = ("giro in cui la perdita arriva: 0 = ipotesi dello scenario; 1 = protocolli che tengono un token dell'ipotesi; 2 = token che "
              "dipendono da quei protocolli o da quei token, e protocolli che li tengono; 3 o più = più lontano")
MECHANISM = {"fiat-backed": "garantita da riserve fuori dalla catena", "crypto-backed": "garantita da cripto",
             "algorithmic": "algoritmica"}


def maps_dir() -> Path:
    p = config.work("na3") / "maps"
    p.mkdir(parents=True, exist_ok=True)
    return p


class Map:
    """The map published by the weekly step, as the daily step and the pages read it."""

    def __init__(self, folder: Path, meta: dict):
        self.folder = folder
        self.meta = meta
        self.day: str = meta["day"]
        self.protocols: dict[str, dict] = {p["slug"]: p for p in meta["protocols"]}
        self.tokens: dict[str, dict] = meta["tokens"]
        self.claims: dict[str, dict] = {c["token"]: c for c in meta["claims"]}
        self.par: dict[str, list[str]] = {}
        for p in meta["par"]:
            self.par.setdefault(p["token"], []).append(p["source"])
        self.holdings: dict[str, list[list[Any]]] = meta["holdings"]          # slug -> [[token, dollars], ...]
        self.aliases: dict[str, str] = meta.get("alias_of", {})               # symbol as written -> token of the map
        self.counted = sum(1 for p in meta["protocols"] if not p["bridge"])

    def falls_with(self) -> dict[str, list[list[Any]]]:
        """Token -> [[token that drags it down, loss of the first when the second loses 25%], ...]."""
        body = read_kept(self.folder / "falls.json", None)
        return body if isinstance(body, dict) else {}

    def name(self, slug: str) -> str:
        return (self.protocols.get(slug) or {}).get("name") or slug

    def token_of(self, symbol: str) -> str | None:
        """The token of the map a symbol written by hand or by a broker stands for, if any."""
        s = " ".join(str(symbol or "").split()).upper()
        s = self.aliases.get(s, s)
        return s if s in self.tokens else None


def current() -> Map | None:
    ptr = read_kept(config.work("na3") / "current.json", None)
    if not isinstance(ptr, dict) or not ptr.get("dir"):
        return None
    folder = maps_dir() / str(ptr["dir"])
    meta = read_kept(folder / "map.json", None)
    return Map(folder, meta) if isinstance(meta, dict) and meta.get("protocols") else None


# ------------------------------------------------------------------------------------------
# a token in words
# ------------------------------------------------------------------------------------------
def what_it_is(m: Map, sym: str) -> str:
    t = m.tokens.get(sym) or {}
    if t.get("stable"):
        return "stablecoin " + MECHANISM.get(t.get("mechanism") or "", "")
    c = m.claims.get(sym)
    if c:
        return "quota di un protocollo" if c["type"] == "share" else "debito di un protocollo"
    return "token"


def depends_on(m: Map, sym: str) -> list[str]:
    """What the value of a token rests on, as far as the map knows."""
    out = []
    c = m.claims.get(sym)
    if c:
        out.append(("quota del valore di " if c["type"] == "share" else "debito garantito da ") + m.name(c["issuer"]))
    if m.par.get(sym):
        out.append("si crea alla pari consegnando " + ", ".join(m.par[sym]))
    return out


def token_facts(m: Map, sym: str) -> list[dict]:
    """Blocks that say what a token is, shown above its scenarios."""
    t = m.tokens[sym]
    c = m.claims.get(sym)
    circ = f"in circolazione {fmt_usd(t['circulating'])}" if t.get("circulating") else None
    if t.get("stable"):
        what, detail = "Stablecoin", [MECHANISM.get(t.get("mechanism") or "", ""), t.get("stable_name"), circ]
    elif c:
        what, detail = ("Quota di un protocollo" if c["type"] == "share" else "Debito di un protocollo"), []
    else:
        what, detail = "Token", ["senza legami noti alla mappa"]
    items = [
        B.kpi("Tenuto dai protocolli", fmt_usd(t["held"]), f"da {times(t['holders'], 'protocollo', 'protocolli')}"
              + (f", di cui {fmt_usd(t['bridged'])} nei ponti" if t.get("bridged", 0) >= 1e6 else "")),
        B.kpi("Che cos'è", what, " · ".join(x for x in detail if x) or None, "info"),
    ]
    deps = depends_on(m, sym)
    if c:
        items.append(B.kpi("Da cosa dipende", m.name(c["issuer"]), "; ".join(deps)))
    elif m.par.get(sym):
        items.append(B.kpi("Da cosa dipende", ", ".join(m.par[sym][:3]), deps[0]))
    elif t.get("stable") and t.get("mechanism") == "fiat-backed":
        items.append(B.kpi("Da cosa dipende", "Riserve fuori catena", "non visibili alla fonte: nessun legame nella mappa", "muted"))
    out = [B.kpis(items)]
    notes = []
    if t.get("merged"):
        notes.append("Comprende " + ", ".join(f"{k} ({fmt_usd(v)})" for k, v in list(t["merged"].items())[:6]) + ", contati come lo stesso asset.")
    if t.get("ambiguous"):
        notes.append(f"Il simbolo {sym} è usato da più stablecoin ({', '.join(t['shared_with'][:5])}): la fonte non le distingue e nessuna è "
                     "trattata come stablecoin.")
    elif t.get("shared_with"):
        notes.append(f"Il simbolo {sym} è usato anche da {', '.join(t['shared_with'][:5])}: qui è letto come {t.get('stable_name')}, che fa "
                     "almeno il 90% del valore in circolazione con quel simbolo.")
    if notes:
        out.append(B.notice(" ".join(notes), "info"))
    return out


# ------------------------------------------------------------------------------------------
# a scenario in blocks
# ------------------------------------------------------------------------------------------
def _by_rule(sc: dict) -> tuple[dict, dict | None]:
    res = {r["rule"]: r for r in sc["results"] if r.get("par")}
    main = res.get(MAIN) or sc["results"][0]
    return main, res.get(ALT)


def shocks_of(sc: dict) -> dict[str, float]:
    if sc.get("shocks"):
        return {k: float(v) for k, v in sc["shocks"].items()}
    return {sc["token"]: float(sc["loss"])}


def _explains(m, p: dict, values: dict) -> str:
    """The tokens a protocol holds that carry its loss, the heaviest in dollars lost first."""
    if not p["before"] > 0:
        return ""
    held = [(tok, usd, 1 - values[tok]) for tok, usd in m.holdings.get(p["protocol"], []) if values.get(tok, 1.0) < 1 - 1e-9]
    held.sort(key=lambda h: -h[1] * h[2])
    seen = [h for h in held if h[2] >= 0.0005] or held          # a loss written 0.0% explains nothing, unless there is nothing else
    parts = []
    for tok, usd, loss in seen[:8]:
        share = usd / p["before"]
        of_value = fmt_pct(share, 0) if share >= 0.005 else "meno dell'1%"
        parts.append(f"{tok} {fmt_usd(usd)} ({of_value} del valore), che perde " + (il_pct(loss, 1) if loss >= 0.0005 else "meno dello 0,1%"))
    return "; ".join(parts)


def scenario_blocks(m: Map, sc: dict, suffix: str = "") -> list[dict]:
    """KPIs, tokens that lose value and protocols hit for one scenario computed in R. `suffix` is added
    to the titles of the tables when a tab shows more than one scenario."""
    main, alt = _by_rule(sc)
    shocks = shocks_of(sc)
    out: list[dict] = []
    if not main.get("converged", True):
        out.append(B.notice("Il calcolo di questo scenario non è arrivato a un punto fermo: i numeri sono indicativi.", "warn"))
    values = {t["token"]: t["value"] for t in main["tokens"]}
    hit = [t for t in main["tokens"] if t["token"] not in shocks]
    out.append(B.kpis([
        B.kpi("Perdita diretta", fmt_usd(main["direct"]), "dei protocolli che tengono " + ", ".join(shocks) + ", ponti esclusi", "warn"),
        B.kpi("Perdita al secondo giro", fmt_usd(main["indirect"]),
              (f"{len(hit)} altri token perdono valore" if hit else "nessun altro token della mappa ne dipende")
              + (f"; {ALT_LABEL}: {fmt_usd(alt['indirect'])}" if alt else ""), "bad" if main["indirect"] >= MIN_EFFECT_USD else None),
        B.kpi("Protocolli che perdono almeno il 5%", main["protocols_over"], f"su {fmt_num(m.counted)}, ponti esclusi"
              + (f"; {ALT_LABEL}: {fmt_num(alt['protocols_over'])}" if alt else "")),
        B.kpi("Debito non più coperto", fmt_usd(main["unpaid"]), "debito in circolazione oltre il valore delle garanzie",
              "bad" if main["unpaid"] >= MIN_EFFECT_USD else None),
    ]))

    alt_values = {t["token"]: t["value"] for t in alt["tokens"]} if alt else {}
    lost = {p["protocol"] for p in main["protocols"]}
    trows = []
    for t in sorted(main["tokens"], key=lambda t: (t["round"], t["value"], t["token"])):
        sym = t["token"]
        info = m.tokens.get(sym) or {}
        why = []
        if sym in shocks:
            why.append("ipotesi dello scenario")
        else:
            c = m.claims.get(sym)
            srcs = [s for s in m.par.get(sym, []) if values.get(s, 1.0) < 1 - 1e-9]
            if c and (c["issuer"] in lost or not srcs):
                why.append(("quota di " if c["type"] == "share" else "debito garantito da ") + m.name(c["issuer"]))
            if srcs:
                why.append("si crea alla pari da " + ", ".join(srcs))
        trows.append({"token": sym, "loss": 100 * (1 - t["value"]), "alt": 100 * (1 - alt_values[sym]) if sym in alt_values else (0.0 if alt else None),
                      "round": t["round"], "why": "; ".join(why), "held": info.get("held"), "holders": info.get("holders"),
                      "_tone": "warn" if sym in shocks else None})
    for sym, v in sorted(alt_values.items()):                     # marked down only when the market prices the strain
        if sym not in values:
            info = m.tokens.get(sym) or {}
            trows.append({"token": sym, "loss": 0.0, "alt": 100 * (1 - v), "round": None, "why": "; ".join(depends_on(m, sym)),
                          "held": info.get("held"), "holders": info.get("holders")})
    out.append(B.table(
        "Token che perdono valore" + suffix,
        [B.col("token", "Token"), B.col("loss", "Perde", "pct", digits=1, help=MAIN_LABEL + ": un debito perde solo ciò che le garanzie non coprono più"),
         B.col("alt", "Stima severa", "pct", digits=1, help=ALT_HELP), B.col("round", "Giro", "int", help=ROUND_HELP),
         B.col("why", "Perché"), B.col("held", "Tenuto dai protocolli", "usd", hide_mobile=True),
         B.col("holders", "Protocolli", "int", hide_mobile=True)],
        trows, sortable=False, empty="Nessun token perde valore."))

    alt_share = {p["protocol"]: p["share"] for p in alt["protocols"]} if alt else {}
    prows = []
    for p in main["protocols"]:
        info = m.protocols.get(p["protocol"]) or {}
        detail = [{"label": "Tiene", "text": text}] if (text := _explains(m, p, values)) else []
        prows.append({"name": info.get("name") or p["protocol"], "category": info.get("category"),
                      "bridge": {"label": "ponte", "tone": "muted"} if info.get("bridge") else None,
                      "before": p["before"], "loss": p["loss"], "share": 100 * p["share"], "direct": p["direct"],
                      "alt": 100 * alt_share[p["protocol"]] if p["protocol"] in alt_share else None, "round": p["round"], "_detail": detail})
    shown = len(prows)
    more = main["protocols_hit"] - sum(1 for r in prows if not r["bridge"])
    out.append(B.table(
        "Protocolli colpiti" + suffix,
        [B.col("name", "Protocollo"), B.col("bridge", "", "badge"), B.col("category", "Categoria", hide_mobile=True),
         B.col("before", "Valore", "usd", hide_mobile=True), B.col("loss", "Perde", "usd"), B.col("share", "Quota del valore", "bar", digits=1, max=100),
         B.col("direct", "Di cui diretta", "usd", hide_mobile=True), B.col("alt", "Stima severa", "pct", digits=1, help=ALT_HELP, hide_mobile=True),
         B.col("round", "Giro", "int", help=ROUND_HELP, hide_mobile=True)],
        prows, sort="loss", search=shown > 15, page=15, empty="Nessun protocollo della mappa perde valore.",
        note=("La riga si apre e mostra i token che spiegano la perdita. " if shown else "")
             + (f"Altri {fmt_num(more)} protocolli perdono meno dello 0,1% del loro valore e meno di 100 mila dollari: non sono elencati. " if more > 1
                else "Un altro protocollo perde meno dello 0,1% del suo valore e meno di 100 mila dollari: non è elencato. " if more == 1 else "")
             + (f"I ponti ({fmt_usd(main['bridged'])}) sono elencati ma non sommati: lo stesso valore ricompare sulla catena di arrivo."
                if main.get("bridged", 0) > 0 else "")))
    return out


# ------------------------------------------------------------------------------------------
# the two crises of the past (results/na3/history.json, written once by tools/na3_history.py)
# ------------------------------------------------------------------------------------------
RULE_LABEL = {"clearing": "a conti fatti", "debtrank": "stima severa (DebtRank)", "prorata": "in proporzione alle garanzie"}
CRITERION = {"model": "perdita prevista dalla mappa", "first": "solo primo giro (chi tiene UST o LUNA)", "debtrank": "perdita prevista, stima severa",
             "ust_only": "perdita prevista con il solo UST", "size": "dimensione (i piccoli per primi)"}


def _points(x: float | None) -> str:
    """An error between two losses, in percentage points."""
    return "n.d." if x is None else fmt_num(100 * x, 1) + " punti"


MONTHS = ("gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio", "agosto", "settembre", "ottobre", "novembre", "dicembre")


def _when(ts: float | None) -> str:
    if not ts:
        return "n.d."
    t = datetime.fromtimestamp(int(ts), timezone.utc)
    return f"{t.day} {MONTHS[t.month - 1]} {t.year}, {t:%H:%M} UTC"


def _date(day: str) -> str:
    """2023-03-10 as 10 marzo 2023."""
    y, m, d = (int(x) for x in day.split("-"))
    return f"{d} {MONTHS[m - 1]} {y}"


def _two(x: float | None) -> float | None:
    """Two decimals, and never a zero with the minus sign."""
    return None if x is None else round(x, 2) + 0.0


def _minus(text: str) -> str:
    """Numbers below zero with the minus sign of the pages."""
    return text.replace("-", "\u2212")


def _usdc_blocks(u: dict) -> list[dict]:
    main = next(r for r in u["rules"] if r["rule"] == MAIN and r["par"])
    bench = u["benchmarks"]
    out_n = sum(len(v) for v in u["left_out"].values())
    out = [B.kpis([
        B.kpi("USDC al minimo", "−" + fmt_pct(u["loss"], 1), f"{_when(u['usdc_low_time'])}; mappa {il_day(u['day'], 'di')}", "bad"),
        B.kpi("Stablecoin confrontate", u["targets"], f"almeno 10 mln $ in circolazione e in parità quel giorno; {out_n} escluse"),
        B.kpi("Errore medio della mappa", _points(main["all"]["mae"]), f"tra caduta prevista e osservata; {_points(main['fresh']['mae'])} "
                                                                       "sulle monete non note a chi ha scritto i legami"),
        B.kpi("Errore senza mappa", f"{fmt_num(100 * bench['all_fall']['all']['mae'], 1)} e {fmt_num(100 * bench['none_falls']['all']['mae'], 1)}",
              "punti, dicendo «cadono tutte come USDC» e «non ne cade nessuna»", "muted"),
    ])]
    rows = []
    for r in u["rows"]:
        rows.append({"symbol": r["symbol"], "circ": r["circulating"], "obs": 100 * r["observed"], "pred": 100 * r["pred"]["clearing+par"],
                     "alt": 100 * r["pred"]["debtrank+par"], "nopar": 100 * r["pred"]["clearing"],
                     "link": (r["link"].strip() + (" (senza composizione: non trasmette)" if r.get("blind") else ""))
                     or ("nessuno" if r["in_map"] else "non è nella mappa"),
                     "known": {"label": "già nota", "tone": "muted"} if r["remembered"] else None,
                     "_detail": [{"label": "Nome", "text": r["name"]}, {"label": "Tenuta dai protocolli della mappa", "text": fmt_usd(r["held"])}]})
    out.append(B.table(
        "USDC, marzo 2023: caduta prevista e osservata delle altre stablecoin",
        [B.col("symbol", "Stablecoin"), B.col("known", "", "badge", help="la sorte di questa moneta in quei giorni era nota a chi ha scritto i legami"),
         B.col("circ", "In circolazione", "usd", hide_mobile=True), B.col("obs", "Osservata", "pct", digits=1),
         B.col("pred", "Prevista", "pct", digits=1, help="a conti fatti, con la creazione alla pari"),
         B.col("alt", "Stima severa", "pct", digits=1, help=ALT_HELP, hide_mobile=True),
         B.col("nopar", "Senza creazione alla pari", "pct", digits=1, hide_mobile=True), B.col("link", "Legame nella mappa", hide_mobile=True)],
        rows, sort="obs", page=12,
        note="Osservata: il prezzo orario più basso tra le 18:00 del 10 marzo e la fine del 12 marzo 2023 (UTC), rispetto al prezzo alla data "
             "della mappa. Prevista: la perdita della moneta nello scenario in cui USDC perde quanto ha perso al suo minimo. Escluse: "
             + "; ".join(x for x in (("senza prezzi orari " + ", ".join(u["left_out"]["no_price"])) if u["left_out"]["no_price"] else "",
                                     ("già fuori parità " + ", ".join(u["left_out"]["off_peg"])) if u["left_out"]["off_peg"] else "") if x) + "."))
    rrows = []
    for r in u["rules"]:
        rrows.append({"rule": RULE_LABEL[r["rule"]] + (", con creazione alla pari" if r["par"] else ", senza"), "all": 100 * r["all"]["mae"],
                      "fresh": 100 * r["fresh"]["mae"], "linked": 100 * r["linked"]["mae"] if r["linked"]["mae"] is not None else None,
                      "rho": _two(r["all"]["spearman"]), "_tone": "good" if r["rule"] == MAIN and r["par"] else None})
    for key, label in (("all_fall", "senza mappa: cadono tutte come USDC"), ("none_falls", "senza mappa: non ne cade nessuna")):
        b = bench[key]
        rrows.append({"rule": label, "all": 100 * b["all"]["mae"], "fresh": 100 * b["fresh"]["mae"],
                      "linked": 100 * b["linked"]["mae"] if b["linked"]["mae"] is not None else None, "rho": None})
    out.append(B.table(
        "USDC: errore medio per regola",
        [B.col("rule", "Regola"), B.col("all", f"Tutte ({main['all']['n']})", "num", digits=1, help="errore medio assoluto, in punti percentuali"),
         B.col("fresh", f"Non note ({main['fresh']['n']})", "num", digits=1, help="solo le monete la cui sorte non era nota a chi ha scritto i legami"),
         B.col("linked", f"Con un legame ({main['linked']['n']})", "num", digits=1, hide_mobile=True),
         B.col("rho", "Stesso ordine", "num", digits=2, help="Spearman tra caduta prevista e osservata; vuoto quando la previsione è uguale per tutte",
               hide_mobile=True)],
        rrows, sortable=False,
        note="La riga evidenziata è la regola usata nelle schede. Le due righe «senza mappa» sono i termini di paragone: una previsione vale "
             "qualcosa solo se sbaglia meno di entrambe."))
    return out


def _terra_blocks(t: dict) -> list[dict]:
    m_all, m_out, m_second = t["measures"]["all"], t["measures"]["not_terra"], t["measures"]["second_round"]
    mod = m_all["model"]
    tp = round((mod.get("precision") or 0.0) * (mod.get("flagged") or 0))
    out = [B.kpis([
        B.kpi("UST e LUNA in una settimana", f"−{fmt_pct(t['shocks']['UST'], 0)} e −{fmt_pct(t['shocks']['LUNA'], 0)}",
              f"dal 7 al 14 maggio 2022; mappa {il_day(t['day'], 'di')}", "bad"),
        B.kpi("Protocolli confrontati", mod["n"], f"almeno 10 mln $ quel giorno; variazione mediana del valore {_minus(fmt_pct(t['median_change'], 0))}"),
        B.kpi("Segnalati e finiti tra i peggiori", f"{tp} su {mod.get('flagged', 0)}",
              f"segnalato: perdita prevista di almeno il 5%; peggiori: {i_num(mod['worst'])} con il calo maggiore"),
        B.kpi("Ordine previsto e ordine osservato", "ρ " + _minus(fmt_num(mod["spearman"], 2)) if mod.get("spearman") is not None else "n.d.",
              f"Spearman tra perdita prevista e calo osservato; con la sola dimensione {_minus(fmt_num(m_all['size']['spearman'], 2))}"
              if m_all["size"].get("spearman") is not None else None),
    ])]
    rows = []
    for key in ("model", "first", "debtrank", "ust_only", "size"):
        a, b, c = m_all.get(key) or {}, m_out.get(key) or {}, m_second.get(key) or {}
        rows.append({"what": CRITERION[key], "rho": _two(a.get("spearman")), "auc": _two(a.get("auc")),
                     "hit": f"{round((a.get('precision') or 0) * a['flagged'])} su {a['flagged']}" if a.get("flagged") is not None else None,
                     "rho_out": _two(b.get("spearman")), "auc_out": _two(b.get("auc")), "auc_second": _two(c.get("auc")),
                     "_tone": "good" if key == "model" else None})
    out.append(B.table(
        "Terra, maggio 2022: quanto vale ciascun criterio",
        [B.col("what", "Criterio"), B.col("rho", "Stesso ordine", "num", digits=2, help="Spearman tra il criterio e il calo osservato del valore"),
         B.col("auc", "Riconosce i peggiori", "num", digits=2,
               help="AUC: probabilità che un protocollo del decimo peggiore abbia un valore del criterio più alto di un altro; 0,50 = a caso"),
         B.col("hit", "Segnalati giusti", help="tra i protocolli con perdita prevista di almeno il 5%, quanti sono finiti nel decimo peggiore",
               hide_mobile=True),
         B.col("rho_out", "Stesso ordine, fuori da Terra", "num", digits=2, hide_mobile=True),
         B.col("auc_out", "Peggiori, fuori da Terra", "num", digits=2, hide_mobile=True),
         B.col("auc_second", "Peggiori, senza UST né LUNA", "num", digits=2, hide_mobile=True,
               help="solo i protocolli che non tenevano UST né LUNA: qui conta soltanto il secondo giro")],
        rows, sortable=False,
        note=f"Protocolli: {m_all['model']['n']} in tutto, {m_out['model']['n']} non solo su Terra, {m_second['model']['n']} senza UST né LUNA. "
             "Calo osservato: variazione del valore del protocollo tra il 7 e il 14 maggio 2022. «Solo su Terra» segue l'elenco delle catene "
             "di oggi: chi è nato su Terra e poi si è spostato, come Anchor, è contato fuori."))
    prows = [{"name": r["name"], "category": r["category"], "terra": {"label": "solo Terra", "tone": "muted"} if r["terra_only"] else None,
              "tvl": r["tvl"], "model": 100 * r["model"], "first": 100 * r["first"], "change": 100 * r["change"],
              "change2": 100 * r["change2"] if r["change2"] is not None else None} for r in t["rows"]]
    out.append(B.table(
        "Terra: i protocolli più esposti secondo la mappa",
        [B.col("name", "Protocollo"), B.col("terra", "", "badge"), B.col("category", "Categoria", hide_mobile=True),
         B.col("tvl", "Valore il 7 maggio", "usd", hide_mobile=True), B.col("model", "Perdita prevista", "pct", digits=1),
         B.col("first", "Di cui primo giro", "pct", digits=1, hide_mobile=True), B.col("change", "Variazione osservata", "pct", digits=1),
         B.col("change2", "A due settimane", "pct", digits=1, hide_mobile=True)],
        prows, sort="model", page=10))
    return out


def _second_round(sr: dict) -> str:
    """Through which tokens the second round reaches the protocols that held neither UST nor LUNA."""
    ch = sr.get("channels") or {}
    out = f"Protocolli raggiunti dal solo secondo giro: {sr['exposed']}"
    if not ch:
        return out + "."
    out += " (" + ", ".join(f"{n} attraverso {tok}" for tok, n in ch.items()) + ")."
    if "STETH" in ch:
        out += (" stETH scende nel calcolo perché la fonte dà a Lido un solo bilancio, dove stavano insieme l'ETH e il LUNA in deposito: era "
                "garantito dal solo ETH, quindi quel passaggio è un errore del modello e non un contagio.")
    aust = [x for x in sr.get("names", []) if x.get("via") == "AUST"]
    if aust:
        out += " Attraverso aUST, la ricevuta dei depositi in UST: " + ", ".join(
            f"{x['name']} {_minus(fmt_pct(x['change'], 0)) if x['change'] < 0 else '+' + fmt_pct(x['change'], 0)}" for x in aust) + "."
    return out


def _reading(h: dict) -> list[str]:
    """What the check says, in sentences that follow the numbers (so that they cannot contradict them)."""
    u, t = h["usdc"], h["terra"]
    main = next(r for r in u["rules"] if r["rule"] == MAIN and r["par"])
    plain = next(r for r in u["rules"] if r["rule"] == MAIN and not r["par"])
    falls, holds = u["benchmarks"]["all_fall"], u["benchmarks"]["none_falls"]
    e, e_falls, e_holds = main["all"]["mae"], falls["all"]["mae"], holds["all"]["mae"]
    n = main["all"]["n"]
    if e < min(e_falls, e_holds):
        verdict = (f"Su tutte le {n} la mappa sbaglia meno di entrambi i termini di paragone: {_points(e)} contro {_points(e_falls)} "
                   f"(«cadono tutte come USDC») e {_points(e_holds)} («non ne cade nessuna»).")
    elif e < e_holds:
        verdict = (f"Su tutte le {n} la mappa sbaglia in media {_points(e)}: meno di «non ne cade nessuna» ({_points(e_holds)}), più di «cadono "
                   f"tutte come USDC» ({_points(e_falls)}). In quei giorni è sceso quasi ogni dollaro costruito sulla catena, anche dove la mappa "
                   "non conosce legami.")
    elif e < e_falls:
        verdict = (f"Su tutte le {n} la mappa sbaglia in media {_points(e)}: meno di «cadono tutte come USDC» ({_points(e_falls)}), più di «non ne "
                   f"cade nessuna» ({_points(e_holds)}).")
    else:
        verdict = (f"Su tutte le {n} la mappa non batte nessuno dei due termini di paragone: sbaglia in media {_points(e)}, contro "
                   f"{_points(e_falls)} («cadono tutte come USDC») e {_points(e_holds)} («non ne cade nessuna»).")
    silent = [r["symbol"] for r in u["rows"] if r["pred"]["clearing+par"] < 0.005 and r["observed"] >= 0.05]
    linked = main["linked"]
    own = [r for r in u["rows"] if str(r.get("origin") or "").startswith("fonte") and not r["remembered"] and not r.get("blind")]
    clean = ("" if not own else
             " Il confronto più pulito è sulle monete non note il cui legame è dichiarato dalla fonte, dove la previsione viene dalla sola "
             "composizione delle garanzie: " + ", ".join(
                 f"{r['symbol']} prevista {fmt_pct(r['pred']['clearing+par'], 1)} e osservata {fmt_pct(r['observed'], 1)}" for r in own) + ".")
    usdc = ["USDC. " + (f"Per le {linked['n']} stablecoin con un legame nella mappa l'errore medio è di {_points(linked['mae'])}, contro "
                        f"{_points(falls['linked']['mae'])} dicendo «cadono tutte come USDC» e {_points(holds['linked']['mae'])} dicendo «non ne cade "
                        "nessuna». " if linked["n"] else "") + verdict
            + (f" Monete scese di almeno il 5% senza un legame che trasmetta la perdita: {len(silent)} ({', '.join(silent[:8])}"
               f"{' e altre' if len(silent) > 8 else ''}); per quelle la mappa non diceva nulla." if silent else "")
            + clean
            + f" Senza la creazione alla pari l'errore medio è di {_points(plain['all']['mae'])}: quel legame è stato scritto dopo aver visto che "
              "senza di esso la caduta di DAI non era prevista, quindi per le monete «già note» il confronto descrive e non prova."]

    m_all, m_second = t["measures"]["all"], t["measures"]["second_round"]
    mod, size = m_all["model"], m_all["size"]
    flagged = mod.get("flagged") or 0
    tp = round((mod.get("precision") or 0.0) * flagged)
    better = mod.get("spearman") is not None and size.get("spearman") is not None and mod["spearman"] > size["spearman"]
    auc2 = (m_second.get("model") or {}).get("auc")
    sees = "non c'è abbastanza per dirlo" if auc2 is None else (
        f"la mappa distingue in parte chi è crollato (AUC {fmt_num(auc2, 2)}; 0,50 = a caso)" if auc2 >= 0.6 else
        f"la mappa non distingue chi è crollato (AUC {fmt_num(auc2, 2)}; 0,50 = a caso)")
    terra = ["Terra. " + (f"Protocolli segnalati dalla mappa: {flagged}, di cui {tp} finiti {i_num(mod['worst'], 'tra')} peggiori; segnalando a caso "
                          f"sarebbero stati {fmt_num(flagged * mod['base_rate'], 1)}. " if flagged else "La mappa non segnalava alcun protocollo. ")
             + (f"L'ordine previsto segue quello osservato {'solo debolmente' if mod['spearman'] < 0.3 else 'in parte'} "
                f"(ρ {_minus(fmt_num(mod['spearman'], 2))}), {'più' if better else 'non più'} della sola dimensione "
                f"({_minus(fmt_num(size['spearman'], 2))}). " if mod.get("spearman") is not None and size.get("spearman") is not None else "")
             + "Quasi tutto viene dal primo giro, che è un'identità contabile: chi teneva UST o LUNA ha perso con loro. Tra i "
             + f"{m_second['model']['n']} protocolli che non ne tenevano, {sees}. " + _second_round(t["second_round"])]

    cov = t["coverage"]
    limits = ["Che cosa manca. Quella settimana è sceso l'intero mercato (variazione mediana del valore dei protocolli "
              f"{_minus(fmt_pct(t['median_change'], 0))}), e lo scenario non lo contiene. Per {il_pct(1 - cov['known_share'], 0)} del valore "
              f"della mappa di maggio 2022 la fonte non pubblica una composizione utilizzabile ({', '.join(cov['largest_unusable'][:3])}). Lo "
              "storico porta i simboli, le categorie e le segnalazioni di oggi. Un protocollo con più prodotti è un solo bilancio: una perdita "
              "su uno passa anche ai token garantiti dagli altri. I prezzi di mercato, nel panico, scendono anche senza un legame di bilancio: la "
              "verifica misura quanto la mappa vede, non quanto prevede."]
    return usdc + terra + limits


def history_blocks(h: dict | None) -> list[dict]:
    """The check on the two crises as blocks of the tab Verifica."""
    if not h or not h.get("usdc") or not h.get("terra"):
        return [B.notice("La verifica sulle due crisi (USDC, marzo 2023; Terra, maggio 2022) non è stata ancora calcolata.", "warn")]
    return [B.text("La mappa avrebbe detto chi sarebbe stato colpito?", [
        "La mappa è stata ricostruita com'era alla vigilia di due crisi, con ciò che la fonte pubblica per quei giorni, e su di essa è stato "
        "calcolato lo scenario della crisi: il token all'origine perde quanto ha perso davvero. Il confronto è con ciò che è successo agli altri.",
        "Giorno della mappa, protocolli, perdita ipotizzata, misura dell'errore e termini di paragone sono stati fissati prima di guardare i "
        "risultati. I legami scritti a mano sono stati compilati sapendo com'erano finite alcune stablecoin: sono segnate «già nota» e contate a parte.",
    ])] + _usdc_blocks(h["usdc"]) + _terra_blocks(h["terra"]) + [B.text("Come leggere la verifica", _reading(h))]
