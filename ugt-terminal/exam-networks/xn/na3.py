"""NA 3: from what DefiLlama publishes to the tables of the protocol-token network.

Nodes are protocols and tokens. A protocol holds tokens (dollars, from `tokensInUsd`); a token can be
a claim on a protocol (a share of its value, or a debt backed by it) or can be created at par by
delivering another token. The links between tokens and issuers come from three places, in this order:

1. xn/data/na3_links.csv, written by hand from the documents of the protocols (with dates of validity);
2. the field `assetToken` of the source: the token that represents the value of a protocol (a share);
3. the field `stablecoins` of the source: the stablecoins a protocol issues (a debt).

What the source cannot tell is declared and never guessed: a symbol shared by several tokens, a
protocol whose composition is not published or is expressed in a unit of account, the holdings of
bridges (the same value shows again on the chain of arrival), whatever is held off chain.
The propagation of losses is in r/na3_lib.R; this module only prepares its tables.
"""
from __future__ import annotations

import csv
import gzip
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

from . import config
from .util import StepError, fmt_usd, il_pct

LINKS_FILE = Path(__file__).resolve().parent / "data" / "na3_links.csv"
KINDS = ("alias", "par", "share", "debt")
MIN_HOLDING = 100_000.0        # dollars: what a protocol holds of a token below this goes into "other"
OVER_FLAG = 1.05               # tokens add up to more than the declared total: flagged
OVER_DROP = 2.0                # ... to more than twice: the composition is not used
DOMINANT = 0.90                # a symbol shared by several stablecoins goes to one of them above this share
BRIDGES = {"Bridge", "Canonical Bridge", "Cross Chain Bridge"}
FIAT = "fiat-backed"
_SLUG = re.compile(r"[^a-z0-9]+")
_SAFE = re.compile(r"[^A-Za-z0-9_.-]")


def canon(symbol: Any) -> str:
    """Symbols as the source writes them, upper case and with single spaces."""
    return " ".join(str(symbol or "").split()).upper()


def safe_id(symbol: str, taken: set[str]) -> str:
    """Name usable in an address and as a file name; made unique inside `taken`."""
    base = _SAFE.sub("_", symbol).strip("._-")[:48] or "token"
    if not base[0].isalnum():
        base = "t" + base
    out, k = base, 2
    while out.lower() in taken:
        out, k = f"{base}_{k}", k + 1
    taken.add(out.lower())
    return out


# ------------------------------------------------------------------------------------------
# links written by hand
# ------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class Link:
    token: str
    kind: str
    target: str
    start: str
    end: str
    note: str
    source: str

    def valid(self, day: str) -> bool:
        return (not self.start or self.start <= day) and (not self.end or day <= self.end)


def curated(path: Path | None = None) -> list[Link]:
    path = path or LINKS_FILE
    out: list[Link] = []
    with open(path, newline="", encoding="utf-8") as f:
        for i, r in enumerate(csv.DictReader(f), start=2):
            kind = (r.get("kind") or "").strip()
            token, target = canon(r.get("token")), (r.get("target") or "").strip()
            if kind not in KINDS or not token or not target:
                raise StepError(f"tabella dei legami, riga {i}: tipo o nomi mancanti")
            for key in ("from", "until"):
                v = (r.get(key) or "").strip()
                if v and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", v):
                    raise StepError(f"tabella dei legami, riga {i}: data non valida")
            target = canon(target) if kind in ("alias", "par") else target
            if kind in ("alias", "par") and target == token:
                raise StepError(f"tabella dei legami, riga {i}: un token legato a se stesso")
            out.append(Link(token, kind, target, (r.get("from") or "").strip(), (r.get("until") or "").strip(),
                            (r.get("note") or "").strip(), (r.get("source") or "").strip()))
    return out


def aliases(links: Iterable[Link]) -> dict[str, str]:
    """Symbol as the source writes it -> the token it is counted as; chains of names end at the last one."""
    alias = {ln.token: ln.target for ln in links if ln.kind == "alias"}
    for a, b in list(alias.items()):
        seen = {a}
        while b in alias and b not in seen:
            seen.add(b)
            b = alias[b]
        alias[a] = b
    return alias


# ------------------------------------------------------------------------------------------
# stablecoins: one entry per symbol when the symbol tells which coin it is
# ------------------------------------------------------------------------------------------
def stable_index(stables: Iterable[dict]) -> tuple[dict[str, dict], dict[str, list[str]]]:
    """By symbol: the stablecoin with that symbol, when it is the only one or makes at least 90% of
    the dollars in circulation under that symbol. Returns the index and, for each symbol left out,
    the names that share it."""
    groups: dict[str, list[dict]] = {}
    for s in stables:
        sym = canon(s.get("symbol"))
        if sym:
            groups.setdefault(sym, []).append(s)
    index: dict[str, dict] = {}
    ambiguous: dict[str, list[str]] = {}
    for sym, rows in groups.items():
        rows = sorted(rows, key=lambda r: -(r.get("circulating") or 0.0))
        total = sum(r.get("circulating") or 0.0 for r in rows)
        top = rows[0]
        share = (top.get("circulating") or 0.0) / total if total > 0 else (1.0 if len(rows) == 1 else 0.0)
        if len(rows) == 1 or share >= DOMINANT:
            index[sym] = {**top, "shared_with": [r["name"] for r in rows[1:]], "symbol_share": share}
        else:
            ambiguous[sym] = [r["name"] for r in rows]
    return index, ambiguous


def _slug(text: str) -> str:
    return _SLUG.sub("-", (text or "").lower()).strip("-")


# ------------------------------------------------------------------------------------------
# the network
# ------------------------------------------------------------------------------------------
@dataclass
class Net:
    day: str
    protocols: list[dict] = field(default_factory=list)      # slug, name, category, tvl, other, bridge, flags, t
    holdings: list[dict] = field(default_factory=list)       # protocol, token, usd
    claims: list[dict] = field(default_factory=list)         # token, issuer, type, debt, origin, note, source
    par: list[dict] = field(default_factory=list)            # token, source, note, ref
    tokens: dict[str, dict] = field(default_factory=dict)    # symbol -> held, holders, stable..., merged
    notes: dict[str, Any] = field(default_factory=dict)


def build(day: str, snaps: Iterable[dict], stables: Iterable[dict], links: Iterable[Link] | None = None,
          debts: dict[str, float] | None = None, min_holding: float = MIN_HOLDING) -> Net:
    """snaps: one dict per protocol with slug, name, category, misrepresented, asset_token, stablecoins,
    t, tvl, tokens {symbol: dollars}, small, and stale (the day of a composition too old to be used).
    stables: list of xn.defi.stablecoins(). debts: dollars in
    circulation by symbol at `day` (for a map of the past); today's circulation is used otherwise."""
    links = [ln for ln in (curated() if links is None else links) if ln.valid(day)]
    alias = aliases(links)
    name_of = lambda sym: alias.get(canon(sym), canon(sym))   # noqa: E731
    stable_by_symbol, ambiguous = stable_index(stables)
    stable_by_name = {_slug(s.get("name")): s for s in stables}
    stable_by_gecko = {s.get("gecko"): s for s in stables if s.get("gecko")}
    net = Net(day)
    merged: dict[str, dict[str, float]] = {}
    snaps = sorted(snaps, key=lambda s: (-(s.get("tvl") or 0.0), s["slug"]))
    slugs = {s["slug"] for s in snaps}

    # 1. protocols and what they hold
    raw: dict[str, dict[str, float]] = {}
    for s in snaps:
        tokens: dict[str, float] = {}
        for sym, usd in (s.get("tokens") or {}).items():
            c = canon(sym)
            t = alias.get(c, c)
            tokens[t] = tokens.get(t, 0.0) + float(usd)
            if t != c:
                merged.setdefault(t, {})
                merged[t][c] = merged[t].get(c, 0.0) + float(usd)
        listed = sum(tokens.values()) + float(s.get("small") or 0.0)
        declared = s.get("tvl")
        flags: list[str] = []
        usable = True
        if s.get("misrepresented"):
            usable = False
            flags.append("composizione espressa dalla fonte in un'unità di conto: non usata")
        elif s.get("stale"):
            usable = False
            flags.append(f"composizione ferma al {s['stale']}: non usata")
        elif not tokens:
            usable = False
            flags.append("composizione non pubblicata dalla fonte")
        elif declared and listed > OVER_DROP * declared:
            usable = False
            flags.append("i token elencati valgono più del doppio del totale dichiarato: composizione non usata")
        elif declared and listed > OVER_FLAG * declared:
            flags.append(f"i token elencati superano il totale dichiarato {il_pct(listed / declared - 1, 0, 'di')}")
        tvl = max(float(declared or 0.0), listed) if usable else float(declared or listed or 0.0)
        raw[s["slug"]] = tokens if usable else {}
        net.protocols.append({"slug": s["slug"], "name": s.get("name") or s["slug"], "category": s.get("category") or "",
                              "tvl": tvl, "other": 0.0, "bridge": (s.get("category") or "") in BRIDGES, "usable": usable,
                              "flags": flags, "t": s.get("t"), "chains": list(s.get("chains") or [])[:12]})

    # 2. claims: by hand first, then what the source declares
    claims: dict[str, dict] = {}
    dropped: list[str] = []
    for ln in links:
        if ln.kind in ("share", "debt") and ln.target in slugs:
            if ln.token in claims:
                raise StepError(f"tabella dei legami: {ln.token} ha due emittenti nello stesso giorno")
            claims[ln.token] = {"token": ln.token, "issuer": ln.target, "type": ln.kind, "origin": "tabella", "note": ln.note, "source": ln.source}
    auto: dict[str, list[dict]] = {}
    for s in snaps:
        sym = name_of(s.get("asset_token"))
        if sym and sym != "-":
            auto.setdefault(sym, []).append({"token": sym, "issuer": s["slug"], "type": "share", "origin": "fonte (assetToken)",
                                             "note": "token che la fonte indica come rappresentativo del valore del protocollo", "source": ""})
        for name in s.get("stablecoins") or []:
            st = stable_by_name.get(_slug(name)) or stable_by_gecko.get(name)
            if not st:
                dropped.append(f"{s['slug']}: stablecoin «{name}» non trovata nell'elenco della fonte")
                continue
            sym = canon(st.get("symbol"))
            if stable_by_symbol.get(sym, {}).get("id") != st.get("id"):
                dropped.append(f"{s['slug']}: il simbolo {sym} è condiviso con altre stablecoin e non indica questa")
                continue
            auto.setdefault(name_of(sym), []).append({"token": name_of(sym), "issuer": s["slug"], "type": "debt", "origin": "fonte (stablecoins)",
                                                      "note": "stablecoin che la fonte attribuisce al protocollo", "source": ""})
    for sym, cands in auto.items():
        if sym in claims:
            continue
        debt = [c for c in cands if c["type"] == "debt"]
        pick = debt if debt else cands                         # the stablecoin of that symbol comes before a homonym
        if len({c["issuer"] for c in pick}) == 1:
            claims[sym] = pick[0]
            others = sorted({c["issuer"] for c in cands} - {pick[0]["issuer"]})
            if others:
                dropped.append(f"{sym}: attribuito a {pick[0]['issuer']}; stesso simbolo indicato anche da {', '.join(others)}")
        else:
            dropped.append(f"{sym}: indicato da più protocolli ({', '.join(sorted(c['issuer'] for c in pick))}), nessun legame")

    # 3. debt needs the dollars in circulation
    for sym, c in list(claims.items()):
        if c["type"] != "debt":
            continue
        d = (debts or {}).get(sym) if debts is not None else (stable_by_symbol.get(sym) or {}).get("circulating")
        if not d or d <= 0:
            dropped.append(f"{sym}: debito in circolazione non noto, legame non usato")
            del claims[sym]
        else:
            c["debt"] = float(d)

    # 4. holdings: a protocol does not hold what it issues (the source counts its value in its own token)
    by_slug = {p["slug"]: p for p in net.protocols}
    issued = {(c["issuer"], sym) for sym, c in claims.items()}
    for slug, tokens in raw.items():
        p = by_slug[slug]
        kept = 0.0
        for sym, usd in sorted(tokens.items(), key=lambda kv: (-kv[1], kv[0])):
            if (slug, sym) in issued:
                if usd >= min_holding:
                    p["flags"].append(f"la fonte conta {fmt_usd(usd)} nel token {sym}, che il protocollo stesso emette: non è un'esposizione")
                continue
            if usd < min_holding:
                continue
            net.holdings.append({"protocol": slug, "token": sym, "usd": round(usd, 2)})
            kept += usd
        p["other"] = round(max(0.0, p["tvl"] - kept), 2)
        p["tvl"] = round(kept + p["other"], 2)

    net.claims = sorted(claims.values(), key=lambda c: c["token"])
    # creation at par: only the links that reach a token somebody holds (directly or along a chain)
    pairs: dict[tuple[str, str], Link] = {}
    for ln in links:
        if ln.kind == "par":
            t, src = name_of(ln.token), name_of(ln.target)
            if t != src:
                pairs.setdefault((t, src), ln)
    present = {h["token"] for h in net.holdings}
    wanted: set[tuple[str, str]] = set()
    reach = set(present)
    while True:
        more = {k for k in pairs if k[0] in reach and k not in wanted}
        if not more:
            break
        wanted |= more
        reach |= {src for _, src in more}                     # the token it is created from may itself be created at par
    net.par = [{"token": t, "source": src, "note": pairs[(t, src)].note, "ref": pairs[(t, src)].source} for t, src in sorted(wanted)]

    # 5. tokens
    held: dict[str, float] = {}
    holders: dict[str, int] = {}
    bridged: dict[str, float] = {}
    for h in net.holdings:
        held[h["token"]] = held.get(h["token"], 0.0) + h["usd"]
        holders[h["token"]] = holders.get(h["token"], 0) + 1
        if by_slug[h["protocol"]]["bridge"]:
            bridged[h["token"]] = bridged.get(h["token"], 0.0) + h["usd"]
    names = set(held) | set(claims) | {p["token"] for p in net.par} | {p["source"] for p in net.par}
    taken: set[str] = set()
    for sym in sorted(names, key=lambda t: (-held.get(t, 0.0), t)):
        st = stable_by_symbol.get(sym)
        net.tokens[sym] = {
            "token": sym, "id": safe_id(sym, taken), "held": round(held.get(sym, 0.0), 2), "holders": holders.get(sym, 0),
            "bridged": round(bridged.get(sym, 0.0), 2),
            "stable": bool(st), "stable_id": st.get("id") if st else None, "stable_name": st.get("name") if st else None,
            "peg": st.get("peg") if st else None, "mechanism": st.get("mechanism") if st else None,
            "price": st.get("price") if st else None, "circulating": st.get("circulating") if st else None,
            "shared_with": st.get("shared_with") if st else (ambiguous.get(sym) or []),
            "ambiguous": sym in ambiguous,
            "merged": {k: round(v, 2) for k, v in sorted((merged.get(sym) or {}).items(), key=lambda kv: -kv[1])},
        }
    total = sum(p["tvl"] for p in net.protocols)
    unusable = [p for p in net.protocols if not p["usable"]]
    linked = set(claims) | {p["token"] for p in net.par}
    plain_stables = {t for t, v in net.tokens.items() if v["stable"] and v["mechanism"] == FIAT}
    net.notes = {
        "total": round(total, 2), "protocols": len(net.protocols), "holdings": len(net.holdings), "tokens": len(net.tokens),
        "in_tokens": round(sum(held.values()), 2), "other": round(sum(p["other"] for p in net.protocols), 2),
        "unusable": [{"slug": p["slug"], "name": p["name"], "tvl": p["tvl"], "why": p["flags"][0]} for p in unusable],
        "unusable_value": round(sum(p["tvl"] for p in unusable), 2),
        "bridges": sum(1 for p in net.protocols if p["bridge"]), "bridge_value": round(sum(p["tvl"] for p in net.protocols if p["bridge"]), 2),
        "claims": len(net.claims), "claims_by_origin": _count(c["origin"] for c in net.claims), "par": len(net.par),
        "linked_value": round(sum(held.get(t, 0.0) for t in linked), 2),
        "fiat_value": round(sum(held.get(t, 0.0) for t in plain_stables - linked), 2),
        "dropped": sorted(set(dropped)), "ambiguous": {k: v for k, v in sorted(ambiguous.items()) if held.get(k, 0.0) > 0},
        "aliases": {k: v for k, v in sorted(merged.items())},
    }
    return net


def _count(items: Iterable[str]) -> dict[str, int]:
    out: dict[str, int] = {}
    for x in items:
        out[x] = out.get(x, 0) + 1
    return out


# ------------------------------------------------------------------------------------------
# tables for R
# ------------------------------------------------------------------------------------------
def _write_gz(path: Path, header: list[str], rows: Iterable[Iterable[Any]]) -> None:
    tmp = path.with_name(path.name + ".tmp")
    with gzip.open(tmp, "wt", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)
    os.replace(tmp, path)


def write_tables(net: Net, folder: Path | None = None) -> Path:
    """protocols, holdings, claims, par and tokens as csv.gz in `folder` (data dictionary: docs/na3.md)."""
    folder = folder or config.work("na3")
    folder.mkdir(parents=True, exist_ok=True)
    _write_gz(folder / "protocols.csv.gz", ["protocol", "name", "category", "tvl", "other", "bridge", "usable"],
              ([p["slug"], p["name"], p["category"], p["tvl"], p["other"], int(p["bridge"]), int(p["usable"])] for p in net.protocols))
    _write_gz(folder / "holdings.csv.gz", ["protocol", "token", "usd"], ([h["protocol"], h["token"], h["usd"]] for h in net.holdings))
    _write_gz(folder / "claims.csv.gz", ["token", "issuer", "type", "debt"],
              ([c["token"], c["issuer"], c["type"], c.get("debt", "")] for c in net.claims))
    _write_gz(folder / "par.csv.gz", ["token", "source"], ([p["token"], p["source"]] for p in net.par))
    _write_gz(folder / "tokens.csv.gz", ["token", "id", "held", "holders", "stable", "mechanism", "peg"],
              ([t["token"], t["id"], t["held"], t["holders"], int(t["stable"]), t["mechanism"] or "", t["peg"] or ""] for t in net.tokens.values()))
    return folder
