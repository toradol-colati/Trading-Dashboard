"""NA 3: what the weekly and the daily step share. The map in use, and the blocks that tell a scenario."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from . import blocks as B
from . import config
from .util import fmt_num, fmt_pct, fmt_usd, read_json

MAIN, ALT = "clearing", "debtrank"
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
        try:
            body = read_json(self.folder / "falls.json", None)
        except ValueError:
            body = None
        return body if isinstance(body, dict) else {}

    def name(self, slug: str) -> str:
        return (self.protocols.get(slug) or {}).get("name") or slug

    def token_of(self, symbol: str) -> str | None:
        """The token of the map a symbol written by hand or by a broker stands for, if any."""
        s = " ".join(str(symbol or "").split()).upper()
        s = self.aliases.get(s, s)
        return s if s in self.tokens else None


def current() -> Map | None:
    try:
        ptr = read_json(config.work("na3") / "current.json", None)
        if not isinstance(ptr, dict) or not ptr.get("dir"):
            return None
        folder = maps_dir() / str(ptr["dir"])
        meta = read_json(folder / "map.json", None)
    except ValueError:
        return None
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
        B.kpi("Tenuto dai protocolli", fmt_usd(t["held"]), f"da {fmt_num(t['holders'])} protocolli"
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
              + (f"; {ALT_LABEL}: {fmt_usd(alt['indirect'])}" if alt else ""), "bad" if main["indirect"] > 0 else None),
        B.kpi("Protocolli che perdono almeno il 5%", main["protocols_over"], f"su {fmt_num(m.counted)}, ponti esclusi"
              + (f"; {ALT_LABEL}: {fmt_num(alt['protocols_over'])}" if alt else "")),
        B.kpi("Debito non più coperto", fmt_usd(main["unpaid"]), "debito in circolazione oltre il valore delle garanzie",
              "bad" if main["unpaid"] > 0 else None),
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
        held = [(tok, usd) for tok, usd in m.holdings.get(p["protocol"], []) if values.get(tok, 1.0) < 1 - 1e-9]
        detail = [{"label": "Tiene", "text": "; ".join(f"{tok} {fmt_usd(usd)} ({fmt_pct(usd / p['before'], 0)} del valore), che perde il "
                                                      f"{fmt_pct(1 - values[tok], 1)}" for tok, usd in held[:8])}] if held and p["before"] > 0 else []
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
             + (f"Altri {fmt_num(more)} protocolli perdono meno dello 0.1% del loro valore e meno di 100 mila dollari: non sono elencati. " if more > 0 else "")
             + (f"I ponti ({fmt_usd(main['bridged'])}) sono elencati ma non sommati: lo stesso valore ricompare sulla catena di arrivo."
                if main.get("bridged", 0) > 0 else "")))
    return out
