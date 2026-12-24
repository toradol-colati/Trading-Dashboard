"""NA 1: how much of the portfolio a news item touches.

A portfolio is a list of positions; an ETF is a list of holdings; a holding belongs to an issuer.
Opening every ETF into its holdings gives the true exposure to each issuer, whatever the fund and the
broker it sits in. The same arithmetic compares a candidate ETF with what is already there and says
which share of the portfolio a news item on a company reaches.

Everything here is arithmetic on lists: where the compositions come from (SEC, a twin fund, a file of
the issuer) is in xn/funds.py, prices are in xn/prices.py.
"""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Iterable

# ------------------------------------------------------------------------------------------
# names of issuers
# ------------------------------------------------------------------------------------------
# Words that close the name of a security without being part of the name of the company: legal
# forms, share classes, kinds of share. Only at the end of the name ("Coca-Cola Co" loses Co,
# "Costco Wholesale" keeps its words).
TAIL = frozenset("""
    INC INCORPORATED CORP CORPORATION CO COMPANY COS COMPANIES LTD LIMITED PLC LLC LP SA AG NV SE SPA AB ASA OYJ
    AS KGAA GMBH BHD TBK HOLDINGS HOLDING GROUP GRP THE CLASS CL SERIES SER ADR ADS GDR REG REGISTERED ORD ORDINARY
    COM COMMON STOCK SHARES SHS NEW PAR BEARER PREFERENCE PREF PFD GENUSSCHEIN NPV VOTING NON
""".split())
# Different companies whose names become equal once the legal form is dropped: for these the country
# stays in the key.
HOMONYMS = frozenset({"MERCK", "SIEMENS"})
# One company with two legal entities, each with its own LEI and its own shares, bound by contract to move
# together (dual-listed companies): the two are one issuer, whatever the LEI says.
DUAL_LISTED = frozenset({"RIO TINTO", "CARNIVAL", "INVESTEC", "NINETY ONE"})
_INITIALS = re.compile(r"\b(?:[A-Z]\.){2,}")
_JOINED_AMP = re.compile(r"(?<=[A-Z0-9])&(?=[A-Z0-9])")
LINKING_WORDS = frozenset("OF AND THE DE LA LE DU VAN VON FOR DI DEI".split())
# Names that are acronyms with a vowel: left in capitals when the report writes everything in capitals.
ACRONYM_NAMES = frozenset("ASML RELX CBRE BASF BBVA KDDI IQVIA EPAM AECOM SAIC ICICI MSCI CITIC PICC CNOOC SMIC POSCO ADNOC "
                          "ONGC".split())
SMALL_WORDS = frozenset("OF AND THE NEW DE LA LE DU VAN VON SAN BIG ONE TWO AIR GAS OIL CAR FOX GAP KEY SUN TOP BOX MAX PAY RED SEA SKY WEB ALL FOR "
                        "ELI LAM DOW RIO LAS LOS DEL EL OLD LI ARM AON ENI JOE LEE RAY ROY SAM YUM ZIM VIA SIX TEN NU ST MT MAN BIO ECO PRO NET SOL".split())


_STATE = re.compile(r"/(?:THE|[A-Z]{2})$")           # "MARRIOTT INTERNATIONAL INC/MD", "HOME DEPOT INC/THE"


def _tokens(name: str) -> list[str]:
    s = _STATE.sub("", str(name or "").upper().replace("\u2019", "'").strip())
    s = _INITIALS.sub(lambda m: m.group(0).replace(".", ""), s)        # U.S. -> US, J.P. -> JP
    s = _JOINED_AMP.sub("\x00", s)                                      # AT&T, S&P stay one word
    s = s.replace("'", "")
    s = re.sub(r"[^A-Z0-9\x00]+", " ", s)
    return [t.replace("\x00", "&") for t in s.split() if t != "AND"]


@lru_cache(maxsize=1 << 17)
def clean_name(name: str) -> str:
    """Name of the company behind a security: upper case, no punctuation, without the closing words that
    are not part of it (legal form, share class). "Alphabet Inc Class A" and "ALPHABET INC-CL C" -> ALPHABET."""
    t = _tokens(name)
    while len(t) > 1 and (t[-1] in TAIL or len(t[-1]) == 1):
        t.pop()
    if len(t) > 1 and t[0] == "THE":
        t = t[1:]
    return " ".join(t)


@lru_cache(maxsize=1 << 17)
def display_name(name: str) -> str:
    """The same name for the page: "PROCTER & GAMBLE CO/THE" -> Procter & Gamble."""
    raw = re.sub(r"\s+", " ", str(name or "").replace("\u2019", "'")).strip()
    raw = re.sub(r"/(?:THE|[A-Z]{2})$", "", raw, flags=re.I)
    parts = re.split(r"[\s/,\-]+", raw)
    while len(parts) > 1 and (parts[-1].upper().strip(".()") in TAIL or len(parts[-1].strip(".()")) <= 1 or parts[-1].upper() == "AND"):
        parts.pop()
    if len(parts) > 1 and parts[0].upper() == "THE":
        parts = parts[1:]
    out = " ".join(parts).strip(" .,&-")
    # a name written in capitals ("ASML HOLDING NV"; not "ASML Holding NV", where the capitals are the name's own):
    # small letters, except short codes and acronyms
    if out and raw == raw.upper():
        words = []
        for n, w in enumerate(out.split()):
            keep = ("&" in w or any(c.isdigit() for c in w) or (len(w) <= 3 and w not in SMALL_WORDS and not (n and w in LINKING_WORDS))
                    or w in ACRONYM_NAMES
                    or (len(w) <= 5 and w.isalpha() and not set(w) & set("AEIOUY")))
            words.append(w if keep else w.lower() if n and w in LINKING_WORDS else w.capitalize())
        out = " ".join(words)
    # the hyphen that is part of the name comes back ("COCA-COLA CO/THE" -> Coca-Cola), not the one before a share class
    low = raw.lower()
    joined: list[str] = []
    for w in out.split(" "):
        last = joined[-1].rsplit("-", 1)[-1] if joined else ""
        if last and re.search(r"(?<![a-z0-9])" + re.escape(f"{last}-{w}".lower()) + r"(?![a-z0-9])", low):
            joined[-1] += "-" + w
        else:
            joined.append(w)
    return " ".join(joined) or raw


def _valid(code: str | None, length: int) -> str:
    c = re.sub(r"[^A-Z0-9]", "", str(code or "").upper())
    if len(c) != length or set(c) <= {"0"} or c.startswith("NA") and len(set(c)) < 3:
        return ""
    return c


@dataclass
class Holding:
    """One line of the composition of a fund. weight: share of the net assets of the fund (0.071 = 7.1%)."""
    name: str
    weight: float
    lei: str = ""
    isin: str = ""
    cusip: str = ""
    ticker: str = ""
    country: str = ""
    equity: bool = True          # False: cash, bonds, derivatives, other funds: not opened into an issuer

    def identifiers(self) -> list[tuple[str, str]]:
        ids = []
        lei, isin, cusip = _valid(self.lei, 20), _valid(self.isin, 12), _valid(self.cusip, 9)
        if lei:
            ids.append(("L", lei))
        if isin:
            ids.append(("I", isin))
        if cusip:
            ids.append(("C", cusip))
        n = clean_name(self.name)
        if n:
            ids.append(("N", f"{n}|{self.country.upper()}" if n in HOMONYMS else n))
        return ids


@dataclass
class Composition:
    fund: str                    # ticker of the fund the holdings belong to
    name: str = ""
    source: str = ""             # sec | twin | file
    as_of: str = ""              # date of the portfolio
    filed: str = ""              # date it was made public
    of: str = ""                 # for a twin: the fund the position really is
    index: str = ""
    exact: bool = True           # False: the twin follows a close index, not the same one
    holdings: list[Holding] = field(default_factory=list)

    @property
    def opened(self) -> float:
        """Share of the fund that is opened into issuers."""
        return sum(h.weight for h in self.holdings if h.equity and h.weight > 0 and h.identifiers())


class Issuers:
    """Groups securities into issuers: two securities belong to the same issuer when they share the LEI,
    the ISIN, the CUSIP or the cleaned name. The name joins two groups only when it cannot be wrong: two
    groups that carry different LEIs are different companies with the same name (First Bancorp of Puerto
    Rico and of North Carolina; Orion of Finland, of Korea and of Texas) and stay apart; the name then
    belongs to the first of them. The dual-listed companies of DUAL_LISTED are the exception. Add every
    holding first, then ask for keys."""

    def __init__(self) -> None:
        self.parent: dict[tuple[str, str], tuple[str, str]] = {}
        self.names: dict[tuple[str, str], Counter] = {}
        self.raw: dict[tuple[str, str], Counter] = {}
        self.tickers: dict[tuple[str, str], Counter] = {}
        self.leis: dict[tuple[str, str], set[str]] = {}       # root of a group -> the LEIs inside it
        self.homonyms: set[str] = set()                       # cleaned names found on companies with different LEIs

    def _find(self, x: tuple[str, str]) -> tuple[str, str]:
        root = x
        while self.parent[root] != root:
            root = self.parent[root]
        while self.parent[x] != root:
            self.parent[x], x = root, self.parent[x]
        return root

    def _union(self, a: tuple[str, str], b: tuple[str, str]) -> tuple[str, str]:
        ra, rb = self._find(a), self._find(b)
        if ra == rb:
            return ra
        root, other = (ra, rb) if ra < rb else (rb, ra)
        self.parent[other] = root
        for store in (self.names, self.raw, self.tickers):
            if other in store:
                store.setdefault(root, Counter()).update(store.pop(other))
        if other in self.leis:
            self.leis.setdefault(root, set()).update(self.leis.pop(other))
        return root

    def add(self, h: Holding, weight: float = 1.0) -> None:
        ids = h.identifiers()
        if not ids:
            return
        for i in ids:
            if i not in self.parent:
                self.parent[i] = i
                if i[0] == "L":
                    self.leis[i] = {i[1]}
        root = self._find(ids[0])
        for i in ids[1:]:
            if i[0] == "N":
                other = self._find(i)
                mine, theirs = self.leis.get(root), self.leis.get(other)
                if other != root and mine and theirs and mine.isdisjoint(theirs) and i[1] not in DUAL_LISTED:
                    self.homonyms.add(i[1])
                    continue
            root = self._union(root, i)
        self.names.setdefault(root, Counter())[display_name(h.name)] += weight
        self.raw.setdefault(root, Counter())[re.sub(r"\s+", " ", h.name).strip()] += weight
        if h.ticker:
            self.tickers.setdefault(root, Counter())[h.ticker.upper()] += weight

    def key(self, h: Holding) -> str | None:
        ids = h.identifiers()
        if not ids or ids[0] not in self.parent:
            return None
        return "|".join(self._find(ids[0]))

    def key_of(self, ident: tuple[str, str]) -> str | None:
        """Key of the issuer an identifier belongs to (("C", "037833100") -> "L|HWUPKR0MPOU8FGXBT394"),
        or None when no holding with that identifier was added."""
        return "|".join(self._find(ident)) if ident in self.parent else None

    def members(self) -> dict[str, list[str]]:
        """Key of every issuer -> all its identifiers, written as "kind|value" and with the most reliable
        kind first (LEI, ISIN, CUSIP, name): what another registry needs to find the same issuers."""
        order = {"L": 0, "I": 1, "C": 2, "N": 3}
        out: dict[str, list[tuple[str, str]]] = {}
        for i in self.parent:
            out.setdefault("|".join(self._find(i)), []).append(i)
        return {k: ["|".join(i) for i in sorted(v, key=lambda i: (order.get(i[0], 9), i[1]))] for k, v in out.items()}

    def _root(self, key: str) -> tuple[str, str]:
        kind, _, value = key.partition("|")
        return self._find((kind, value))

    def name(self, key: str) -> str:
        names = self.names.get(self._root(key))
        return max(names.items(), key=lambda kv: (kv[1], -len(kv[0]), kv[0]))[0] if names else key

    def report_name(self, key: str) -> str:
        """The name as the reports write it, legal form included ("Booking Holdings Inc"); with several
        spellings, the one written in small letters, which tells acronyms from words."""
        names = self.raw.get(self._root(key))
        if not names:
            return key
        return max(names.items(), key=lambda kv: (kv[0] != kv[0].upper(), kv[1], kv[0]))[0]

    def ticker_list(self, key: str) -> list[str]:
        return [t for t, _ in (self.tickers.get(self._root(key)) or Counter()).most_common()]

    def by_ticker(self) -> dict[str, str]:
        """ticker -> key of the issuer, for the tickers read in the compositions."""
        out: dict[str, str] = {}
        for root, c in self.tickers.items():
            for t in c:
                out.setdefault(t, "|".join(self._find(root)))
        return out

    def find_name(self, name: str) -> str | None:
        """Key of the issuer with this cleaned name ("APPLE"; "MERCK|US" for the names shared by several
        companies), or None."""
        i = ("N", name)
        return "|".join(self._find(i)) if i in self.parent else None

    def by_name(self) -> dict[str, str]:
        """cleaned name -> key of the issuer."""
        out: dict[str, str] = {}
        for i in self.parent:
            if i[0] == "N":
                out.setdefault(i[1].split("|")[0], "|".join(self._find(i)))
        return out


def fund_weights(comp: Composition, issuers: Issuers) -> dict[str, float]:
    """Issuer -> share of the fund, share classes of the same issuer added up."""
    out: dict[str, float] = {}
    for h in comp.holdings:
        if not h.equity or not h.weight > 0:
            continue
        k = issuers.key(h)
        if k:
            out[k] = out.get(k, 0.0) + h.weight
    return out


# ------------------------------------------------------------------------------------------
# weights of a report brought to today
# ------------------------------------------------------------------------------------------
MIN_REST = 0.02          # under this share of the fund without a price, the rest is left where it was


def refresh_weights(comp: Composition, returns: dict[str, float], fund_return: float | None) -> tuple[Composition, dict]:
    """A report is two to five months old; since then every share moved by its own price. returns: price
    return since the date of the report, by ticker, for the holdings that have one; fund_return: return of
    the fund itself over the same days (None when unknown).

    A holding with a price moves with it. The rest of the fund (shares without a price, cash) moves
    together by what is left of the return of the fund; when that is unknown, like the priced part.
    Returns the new composition and a note {priced, rebuilt, fund_return, rest_return, gap}: priced is the
    share of the fund that had a price, rebuilt the return of that part, gap the return of the fund less
    the rebuilt one (None unless the fund return is known)."""
    def own(h: Holding) -> float | None:
        r = returns.get(h.ticker.upper()) if h.equity and h.ticker else None
        return r if r is not None and -0.95 < r < 10 else None

    priced = sum(h.weight for h in comp.holdings if h.weight > 0 and own(h) is not None)
    gain = sum(h.weight * own(h) for h in comp.holdings if h.weight > 0 and own(h) is not None)
    rebuilt = gain / priced if priced > 0 else None
    rest = 1.0 - priced
    if fund_return is not None:
        total = fund_return
        rest_return = (total - gain) / rest if rest >= MIN_REST else 0.0
        rest_return = min(3.0, max(-0.9, rest_return))
    else:
        rest_return = rebuilt or 0.0
        total = gain + rest * rest_return
    out = Composition(fund=comp.fund, name=comp.name, source=comp.source, as_of=comp.as_of, filed=comp.filed, of=comp.of,
                      index=comp.index, exact=comp.exact)
    for h in comp.holdings:
        r = own(h) if h.weight > 0 else None
        factor = (1 + (r if r is not None else rest_return)) / (1 + total)
        out.holdings.append(Holding(name=h.name, weight=h.weight * factor, lei=h.lei, isin=h.isin, cusip=h.cusip, ticker=h.ticker,
                                    country=h.country, equity=h.equity))
    return out, {"priced": priced, "rebuilt": rebuilt, "fund_return": fund_return, "rest_return": rest_return,
                 "gap": fund_return - rebuilt if fund_return is not None and rebuilt is not None else None}


# ------------------------------------------------------------------------------------------
# look-through
# ------------------------------------------------------------------------------------------
def look_through(positions: list[dict], comps: dict[str, Composition], aliases: dict[str, tuple[str, ...]] | None = None) -> dict:
    """Opens the portfolio. positions: {symbol, kind (etf, stock, crypto, other), value (euro, None when
    unknown), broker, name, isin}. comps: composition to use for an ETF, by the symbol of the position.
    aliases: for a share held directly, the cleaned names its issuer can have in the reports, by ticker
    (xn.funds.ugt_companies): a position written as AAPL then joins the Apple of the funds.

    Returns total (value of the positions that have one), issuers (true exposure to each company, with
    the paths it comes from), other (crypto and the rest: positions that are not companies), unopened
    (what could not be opened: an ETF without a composition, and in every fund cash, derivatives and
    unmatched lines), unvalued (positions without a value, left out of every share)."""
    issuers = Issuers()
    for c in comps.values():
        for h in c.holdings:
            if h.equity and h.weight > 0:
                issuers.add(h, h.weight)
    stocks: dict[int, Holding] = {}
    for n, p in enumerate(positions):
        if p.get("kind") == "stock":
            h = Holding(name=p.get("name") or p["symbol"], weight=1.0, isin=p.get("isin") or "", ticker=p["symbol"].split(".")[0])
            stocks[n] = h
    by_ticker = issuers.by_ticker()
    valued = [p for p in positions if p.get("value") is not None and p["value"] > 0]
    total = sum(p["value"] for p in valued)
    acc: dict[str, dict] = {}
    other, unopened = [], []

    def put(key: str, name: str, n: int, p: dict, weight: float, via: str | None) -> None:
        e = acc.setdefault(key, {"key": key, "name": name, "value": 0.0, "direct": 0.0, "indirect": 0.0, "paths": []})
        v = p["value"] * weight
        e["value"] += v
        e["indirect" if via else "direct"] += v
        e["paths"].append({"pos": n, "symbol": p["symbol"], "broker": p.get("broker") or "", "via": via, "weight": weight, "value": v,
                           "position": p["value"]})

    for n, p in enumerate(positions):
        if p.get("value") is None or not p["value"] > 0:
            continue
        kind = p.get("kind")
        if kind == "stock":
            h = stocks[n]
            key = None
            if not _valid(h.isin, 12):
                key = by_ticker.get(h.ticker.upper())
                for alias in (aliases or {}).get(h.ticker.upper(), ()) if key is None else ():
                    key = issuers.find_name(alias)
                    if key:
                        break
            if key is None:
                issuers.add(h)
                key = issuers.key(h)
            put(key, issuers.name(key), n, p, 1.0, None)
        elif kind == "etf":
            c = comps.get(p["symbol"])
            if c is None or not c.holdings:
                unopened.append({"pos": n, "symbol": p["symbol"], "broker": p.get("broker") or "", "value": p["value"], "why": "senza composizione"})
                continue
            w = fund_weights(c, issuers)
            for key, x in w.items():
                put(key, issuers.name(key), n, p, x, c.fund)
            rest = 1.0 - sum(w.values())
            if rest > 1e-9:
                unopened.append({"pos": n, "symbol": p["symbol"], "broker": p.get("broker") or "", "value": p["value"] * rest,
                                 "why": "liquidità, derivati e titoli non abbinati"})
        else:
            other.append({"pos": n, "symbol": p["symbol"], "kind": kind or "other", "broker": p.get("broker") or "", "value": p["value"],
                          "name": p.get("name") or p["symbol"], "tag": str(p.get("tag") or p["symbol"]).upper()})
    rows = sorted(acc.values(), key=lambda e: (-e["value"], e["name"]))
    for e in rows:
        e["name"] = issuers.name(e["key"])
        e["tickers"] = issuers.ticker_list(e["key"])
        e["share"] = e["value"] / total if total else 0.0
        e["paths"].sort(key=lambda x: -x["value"])
    for e in other + unopened:
        e["share"] = e["value"] / total if total else 0.0
    equity = sum(e["value"] for e in rows)
    return {"total": total, "issuers": rows, "other": other, "unopened": unopened,
            "unvalued": [p for p in positions if p.get("value") is None or not p["value"] > 0],
            "equity": equity, "opened_share": equity / total if total else 0.0, "registry": issuers}


def effective_number(values: Iterable[float]) -> float:
    """How many equal positions would be as concentrated: 1 / sum of squared shares."""
    v = [x for x in values if x > 0]
    s = sum(v)
    if not s:
        return 0.0
    return 1.0 / sum((x / s) ** 2 for x in v)


def overlap(a: dict[str, float], b: dict[str, float]) -> float:
    """Common part of two sets of weights, each first brought to sum 1: sum of the smaller of the two
    weights of every issuer (1 = same portfolio, 0 = nothing in common)."""
    sa, sb = sum(a.values()), sum(b.values())
    if not sa or not sb:
        return 0.0
    return sum(min(x / sa, b[k] / sb) for k, x in a.items() if k in b)


def alerts(look: dict, threshold: float) -> list[dict]:
    """Issuers at or above the threshold (share of the whole portfolio). hidden: the direct position
    alone is under it, the weight comes from the funds."""
    out = []
    for e in look["issuers"]:
        if e["share"] >= threshold:
            out.append({"key": e["key"], "name": e["name"], "share": e["share"],
                        "direct": e["direct"] / look["total"], "indirect": e["indirect"] / look["total"],
                        "hidden": e["direct"] / look["total"] < threshold, "funds": len({p["symbol"] for p in e["paths"] if p["via"]})})
    return out


def candidate_effect(look: dict, comp: Composition, amount: float) -> dict:
    """What changes when `amount` euro go into a fund: overlap with the companies already held, weight of
    the fund in companies not held, concentration before and after, largest exposure after."""
    issuers: Issuers = look["registry"]
    for h in comp.holdings:
        if h.equity and h.weight > 0:
            issuers.add(h, h.weight)
    w = fund_weights(comp, issuers)
    before = {e["key"]: e["value"] for e in look["issuers"]}
    # a key can have changed when the candidate joined two groups: read the old ones again
    before = _rekey(before, look, issuers)
    opened = sum(w.values())
    after = dict(before)
    for k, x in w.items():
        after[k] = after.get(k, 0.0) + amount * x
    new = {k: x for k, x in w.items() if k not in before}
    total_after = look["total"] + amount
    top = max(after.items(), key=lambda kv: kv[1], default=(None, 0.0))
    moves = sorted(((k, amount * x) for k, x in w.items()), key=lambda kv: -kv[1])[:10]
    return {"fund": comp.fund, "opened": opened, "overlap": overlap(w, before) if before else 0.0,
            "new_issuers": len(new), "new_weight": sum(new.values()) / opened if opened else 0.0,
            "effective_before": effective_number(before.values()), "effective_after": effective_number(after.values()),
            "top_after": {"name": issuers.name(top[0]) if top[0] else None, "share": top[1] / total_after if total_after else 0.0},
            "top_before": max(before.values(), default=0.0) / look["total"] if look["total"] else 0.0,
            "moves": [{"name": issuers.name(k), "add": v, "share_before": before.get(k, 0.0) / look["total"] if look["total"] else 0.0,
                       "share_after": after[k] / total_after if total_after else 0.0} for k, v in moves]}


def _rekey(values: dict[str, float], look: dict, issuers: Issuers) -> dict[str, float]:
    out: dict[str, float] = {}
    for k, v in values.items():
        kind, _, value = k.partition("|")
        root = "|".join(issuers._find((kind, value))) if (kind, value) in issuers.parent else k
        out[root] = out.get(root, 0.0) + v
    return out


def touched(look: dict, keys: Iterable[str], symbols: Iterable[str] = (), whole: Iterable[int] = ()) -> dict:
    """Share of the portfolio reached by a news item. keys: the issuers it names; symbols: what is not a
    company and is named by its code (BTC, GOLD for a gold ETC); whole: positions reached as a whole (the
    index number in the list of positions), as a fund when the news is about the index it follows.
    Every euro is counted once, whatever the number of ways the news reaches it."""
    keys, symbols, whole = set(keys), {s.upper() for s in symbols}, set(whole)
    direct = indirect = 0.0
    names = []
    for e in look["issuers"]:
        named = e["key"] in keys
        got = 0.0
        for q in e["paths"]:
            if named or q["pos"] in whole:
                got += q["value"]
                if q["via"]:
                    indirect += q["value"]
                else:
                    direct += q["value"]
        if named and got:
            names.append(e["name"])
    for e in look["unopened"]:
        if e["pos"] in whole:
            indirect += e["value"]
    for e in look["other"]:
        if e["tag"] in symbols or e["pos"] in whole:
            direct += e["value"]
            names.append(e["symbol"])
    value = direct + indirect
    return {"value": value, "share": value / look["total"] if look["total"] else 0.0, "direct": direct, "indirect": indirect, "names": names}
