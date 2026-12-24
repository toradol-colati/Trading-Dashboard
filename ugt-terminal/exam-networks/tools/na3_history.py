#!/usr/bin/env python3
"""NA 3: would the network have told, before two crises, who was going to be hit?

The map of the service is rebuilt as it was on the eve of two crises, with what DefiLlama publishes
for those days, and the scenario of the crisis is run on it. It is computed once, away from the UGT
server; only summary tables go to results/na3/history.json, which the weekly step turns into the tab Verifica
(xn/na3_pages.py, history_blocks).

    python3 tools/na3_history.py collect     # history of the protocols, resumable (about an hour)
    python3 tools/na3_history.py stables     # circulation of the stablecoins and prices of the two crises
    python3 tools/na3_history.py analyse     # the two maps, the scenarios, the comparison with what happened

Design fixed before looking at any outcome of the two crises on the maps (constants below).

USDC, March 2023 (Silicon Valley Bank held part of the reserves of USDC).
  * Map of 10 March 2023, 00:00 UTC: the TOP protocols by value that day, chosen among all the protocols
    the source lists today, closed ones included.
  * Scenario: USDC loses what it lost at its lowest hourly price of the crisis.
  * What is predicted: the lowest value of every other dollar stablecoin with at least 10 million dollars
    in circulation that day and within 5% of its peg at the time of the map (a coin already off its peg is
    not a stablecoin that day). What happened: its lowest hourly price between 10 March 18:00 UTC and
    13 March 00:00 UTC, against its price at the time of the map.
  * Rules compared: clearing, DebtRank and pro rata, each with and without creation at par. Yardsticks:
    "all of them fall like USDC" and "none of them falls". Measures: mean absolute error and Spearman.
  * Each coin is marked as remembered or not: the links of xn/data/na3_links.csv were written knowing
    how DAI and FRAX ended, so for those coins the comparison is not a test.

Terra, May 2022 (UST lost its peg and LUNA its value).
  * Map of 7 May 2022. Universe: every protocol with at least 10 million dollars that day, among all
    the protocols listed before the crisis, closed ones included (not today's survivors).
  * Scenario: UST and LUNA lose what they lost between 7 and 14 May (sensitivity: UST alone).
  * What is predicted: the share of its value each protocol loses. What happened: the change of its value
    between 7 and 14 May (robustness: 21 May).
  * Compared: the loss of the model, the loss of the first round alone, the size of the protocol.
    Measures: Spearman, the area under the curve for the worst tenth, precision and recall of the warning
    "loses at least 5%" for ending in the worst tenth. With and without the protocols that lived on
    Terra alone.
  * The first round is an identity of accounting (who holds UST loses with UST): what the network adds
    is the second round, and it is reported apart.

Added after a first run on a partial collection, when part of the outcomes had been seen (no measure
above changed): two name variants of Terra tokens in the table of the links (STADER-LUNAX, BONDED-LUNA),
the chain name Terra2, the reading of each daily price at the nearest day, and three explanatory
fields of the output (origin of a link, whether its issuer has a usable composition, the token through
which the second round reaches a protocol).
"""
from __future__ import annotations

import argparse
import math
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from xn import config, defi, na3  # noqa: E402
from xn.http import HttpError  # noqa: E402
from xn.util import iso, log, now, read_json, write_json  # noqa: E402

USDC_MAP = "2023-03-10"
USDC_FROM, USDC_END = "2023-03-10T18:00:00", "2023-03-13"      # window of the lowest price (UTC)
TERRA_COINS = {"UST": "coingecko:terrausd", "LUNA": "coingecko:terra-luna"}
TERRA_MAP, TERRA_WEEK, TERRA_TWO = "2022-05-07", "2022-05-14", "2022-05-21"
DAYS = (TERRA_MAP, TERRA_WEEK, TERRA_TWO, USDC_MAP)
WINDOWS = (("2022-05-01", "2022-05-31"), ("2023-03-05", "2023-03-20"))
TOP = 300                          # protocols of a map, as in the weekly step
MIN_TVL_TERRA = 10e6               # dollars at the map date to enter the Terra universe
MIN_CIRCULATING = 10e6             # dollars in circulation to be a target of the USDC scenario
WORKERS = 2


def work() -> Path:
    p = config.work("na3") / "hist"
    p.mkdir(parents=True, exist_ok=True)
    return p


# ------------------------------------------------------------------------------------------
# collect
# ------------------------------------------------------------------------------------------
def candidates() -> list[dict]:
    """Protocols that existed on the day of the later map: listed before it, or without a listing date."""
    cutoff = defi.day_ts(USDC_MAP)
    rows = [defi.meta(p) for p in defi.protocols(max_age_hours=24 * 30)]
    return sorted((m for m in rows if m["slug"] and m["category"] not in defi.EXCLUDED_CATEGORIES and (not m["listed"] or m["listed"] < cutoff)),
                  key=lambda m: m["slug"])


def collect_one(m: dict) -> str | None:
    """Downloads one protocol and keeps its days; returns an error text, or None."""
    path = work() / "p" / f"{m['slug']}.json"
    if path.exists():
        return None
    try:
        detail = defi.fetch_detail(m["slug"], tmp_dir=work() / "tmp")
    except HttpError as e:
        return f"{m['slug']}: {e}"
    write_json(path, {"slug": m["slug"], "meta": m, **defi.extract(detail, DAYS, WINDOWS)}, digits=2)
    return None


def collect() -> None:
    (work() / "p").mkdir(parents=True, exist_ok=True)
    (work() / "tmp").mkdir(parents=True, exist_ok=True)
    cands = candidates()
    todo = [m for m in cands if not (work() / "p" / f"{m['slug']}.json").exists()]
    log(f"protocolli candidati: {len(cands)}, da scaricare: {len(todo)}")
    errors: list[str] = []
    for attempt in (1, 2):
        errors = []
        t0 = time.time()
        with ThreadPoolExecutor(max_workers=WORKERS) as ex:
            for i, err in enumerate(ex.map(collect_one, todo), start=1):
                if err:
                    errors.append(err)
                if i % 100 == 0:
                    log(f"  {i} di {len(todo)} ({len(errors)} errori, {time.time() - t0:.0f} s)")
        todo = [m for m in todo if not (work() / "p" / f"{m['slug']}.json").exists()]
        if not todo:
            break
        log(f"  giro {attempt}: {len(todo)} protocolli non scaricati")
    write_json(work() / "failed.json", {"errors": errors, "missing": [m["slug"] for m in todo]})
    log(f"protocolli: {len(cands) - len(todo)} di {len(cands)} raccolti")


def collect_stables() -> None:
    """Circulation of every dollar stablecoin on the days of the maps, and the prices of the two crises."""
    coins = [s for s in defi.stablecoins(max_age_hours=24 * 30) if s["peg"] == "peggedUSD"]
    out, errors = [], []
    for i, s in enumerate(coins, start=1):
        try:
            at = {d: v for d, v in defi.stable_history(s["id"]) if d in DAYS}
        except HttpError as e:
            errors.append(f"{s['symbol']}: {e}")
            at = None
        out.append({**s, "at": at})
        if i % 100 == 0:
            log(f"  stablecoin: {i} di {len(coins)} ({len(errors)} errori)")
    write_json(work() / "stables.json", {"coins": out, "errors": errors})
    log(f"stablecoin: {len(out)} lette, {len(errors)} errori")

    # hourly prices from the map to the end of the window, for every coin that can be a target (and for USDC)
    t0 = defi.day_ts(USDC_MAP)
    hours = (defi.day_ts(USDC_END) - t0) // 3600 + 1
    prices: dict[str, list] = {}
    for s in out:
        if s["gecko"] and ((s["at"] or {}).get(USDC_MAP) or 0.0) >= MIN_CIRCULATING:
            try:
                prices[s["id"]] = defi.chart("coingecko:" + s["gecko"], t0, hours, "1h")
            except HttpError as e:
                errors.append(f"prezzi di {s['symbol']}: {e}")
    terra = {}
    for name, coin in TERRA_COINS.items():
        terra[name] = defi.chart(coin, defi.day_ts(TERRA_MAP), 15, "1d")
    write_json(work() / "prices.json", {"usdc_window": prices, "terra": terra, "errors": errors}, digits=8)
    log(f"prezzi orari: {len(prices)} stablecoin; Terra: {', '.join(f'{k} {len(v)} giorni' for k, v in terra.items())}; {len(errors)} errori")


# ------------------------------------------------------------------------------------------
# analyse: small statistics
# ------------------------------------------------------------------------------------------
def ranks(v: list[float]) -> list[float]:
    order = sorted(range(len(v)), key=lambda i: v[i])
    out = [0.0] * len(v)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and v[order[j + 1]] == v[order[i]]:
            j += 1
        for k in range(i, j + 1):
            out[order[k]] = (i + j) / 2 + 1
        i = j + 1
    return out


def spearman(a: list[float], b: list[float]) -> float | None:
    """Rank correlation with average ranks for ties; None when one side is constant or the pairs are fewer than 4."""
    if len(a) < 4:
        return None
    ra, rb = ranks(a), ranks(b)
    ma, mb = sum(ra) / len(ra), sum(rb) / len(rb)
    va, vb = sum((x - ma) ** 2 for x in ra), sum((y - mb) ** 2 for y in rb)
    if va == 0 or vb == 0:
        return None
    return sum((x - ma) * (y - mb) for x, y in zip(ra, rb)) / (va * vb) ** 0.5


def auc(score: list[float], hit: list[bool]) -> float | None:
    """Probability that a case of the event has a higher score than another case (ties count a half)."""
    pos = [s for s, h in zip(score, hit) if h]
    neg = [s for s, h in zip(score, hit) if not h]
    if not pos or not neg:
        return None
    r = ranks(score)
    rp = sum(x for x, h in zip(r, hit) if h)
    return (rp - len(pos) * (len(pos) + 1) / 2) / (len(pos) * len(neg))


def mae(pred: list[float], obs: list[float]) -> float | None:
    return sum(abs(p - o) for p, o in zip(pred, obs)) / len(obs) if obs else None


# ------------------------------------------------------------------------------------------
# analyse: the maps of the past
# ------------------------------------------------------------------------------------------
def load_protocols() -> list[dict]:
    out = []
    for path in sorted((work() / "p").glob("*.json")):
        d = read_json(path)
        if d and d.get("snapshots"):
            out.append(d)
    return out


def tvl_at(p: dict, day: str) -> float | None:
    s = p["snapshots"].get(day)
    if not s:
        return None
    return s["tvl"] if s.get("tvl") else (sum(s["tokens"].values()) + (s.get("small") or 0.0) or None)


def stables_then(day: str) -> tuple[list[dict], dict[str, float]]:
    """The list of the stablecoins with the circulation of that day (a coin not yet born is left out), and the
    debts by symbol for the builder."""
    body = read_json(work() / "stables.json")
    if not body:
        raise SystemExit("manca stables.json: eseguire prima `stables`")
    coins = [{**c, "circulating": (c["at"] or {}).get(day), "price": None} for c in body["coins"] if ((c["at"] or {}).get(day) or 0.0) > 0]
    index, _ = na3.stable_index(coins)
    return coins, {sym: float(c["circulating"]) for sym, c in index.items()}


def build_map(name: str, day: str, chosen: list[dict]):
    coins, debts = stables_then(day)
    snaps = [{**p["meta"], **{k: p["snapshots"][day].get(k) for k in ("t", "tvl", "tokens", "small")}} for p in chosen]
    net = na3.build(day, snaps, coins, debts=debts)
    folder = work() / "maps" / name
    na3.write_tables(net, folder)
    return net, folder


def scenarios(folder: Path, custom: list[dict]) -> dict[str, dict]:
    spec, out = folder / "scenarios.json", folder / "scenarios_r.json"
    write_json(spec, {"tokens": [], "losses": [], "min_share": 0, "min_usd": 0, "custom": custom}, digits=None)
    out.unlink(missing_ok=True)
    r = subprocess.run([config.RSCRIPT, "na3_contagion.R", str(folder), "scenarios", str(spec), str(out)], cwd=str(config.R_DIR))
    body = read_json(out, None) if r.returncode == 0 else None
    if not body:
        raise SystemExit("calcolo degli scenari non riuscito")
    if body.get("skipped"):
        log(f"  scenari saltati: {body['skipped']}")
    return {s["id"]: s for s in body["scenarios"]}


def result(sc: dict, rule: str, par: bool) -> dict:
    return next(r for r in sc["results"] if r["rule"] == rule and bool(r["par"]) == par)


def coverage(net) -> dict:
    n = net.notes
    return {"protocols": n["protocols"], "value": n["total"], "unusable": len(n["unusable"]), "unusable_value": n["unusable_value"],
            "known_share": 1 - n["unusable_value"] / n["total"] if n["total"] else None, "tokens": n["tokens"], "holdings": n["holdings"],
            "claims": n["claims"], "par": n["par"], "largest_unusable": [u["name"] for u in n["unusable"][:5]]}


# ------------------------------------------------------------------------------------------
# analyse: USDC, March 2023
# ------------------------------------------------------------------------------------------
RULES = [("clearing", True), ("clearing", False), ("debtrank", True), ("debtrank", False), ("prorata", True), ("prorata", False)]
# coins whose fate in those days was remembered when the links were written (declared, not hidden)
REMEMBERED = {"DAI", "FRAX", "MIM", "GUSD", "USDP", "LUSD", "TUSD", "USDT", "USDD"}


def usdc_study(P: list[dict]) -> dict:
    day = USDC_MAP
    have = [p for p in P if tvl_at(p, day)]
    have.sort(key=lambda p: (-tvl_at(p, day), p["slug"]))
    issuers = {ln.target for ln in na3.curated() if ln.kind in ("share", "debt") and ln.valid(day)}
    chosen = have[:TOP] + [p for p in have[TOP:] if p["slug"] in issuers]
    net, folder = build_map("usdc", day, chosen)
    log(f"USDC: mappa del {day} con {len(net.protocols)} protocolli, {len(net.tokens)} token, {len(net.holdings)} posizioni")

    prices = read_json(work() / "prices.json")["usdc_window"]
    body = read_json(work() / "stables.json")["coins"]
    t0 = defi.day_ts(day)
    a, b = int(datetime.fromisoformat(USDC_FROM).replace(tzinfo=timezone.utc).timestamp()), defi.day_ts(USDC_END)

    def path(cid: str) -> tuple[float, float, int] | None:
        """Price at the time of the map, lowest price of the window and its time."""
        rows = prices.get(cid) or []
        start = [p for t, p in rows if t0 - 1800 <= t <= t0 + 2 * 3600]
        window = [(p, t) for t, p in rows if a <= t <= b]
        if not start or len(window) < 24:
            return None
        low, when = min(window)
        return start[0], low, when

    usdc = next(c for c in body if c["symbol"] == "USDC" and c["gecko"] == "usd-coin")
    u = path(usdc["id"])
    if u is None:
        raise SystemExit("prezzi orari di USDC mancanti")
    loss = 1 - u[1] / u[0]
    log(f"USDC: da {u[0]:.4f} a {u[1]:.4f} il {datetime.fromtimestamp(u[2], timezone.utc):%d/%m %H:%M} UTC, perdita {100 * loss:.2f}%")
    sc = scenarios(folder, [{"id": "usdc", "shocks": {"USDC": round(loss, 6)}, "rules": [{"rule": r, "par": p} for r, p in RULES]}])["usdc"]

    usable = {p["slug"]: p["usable"] for p in net.protocols}
    rows, left_out = [], {"no_price": [], "off_peg": []}
    for c in body:
        if c["id"] == usdc["id"] or ((c["at"] or {}).get(day) or 0.0) < MIN_CIRCULATING:
            continue
        pth = path(c["id"])
        if pth is None:
            left_out["no_price"].append(c["symbol"])
            continue
        if not 0.95 <= pth[0] <= 1.05:
            left_out["off_peg"].append(c["symbol"])
            continue
        sym = na3.canon(c["symbol"])
        tok = net.tokens.get(sym)
        in_map = bool(tok) and str(tok.get("stable_id")) == str(c["id"])
        claim = next((x for x in net.claims if x["token"] == sym), None) if in_map else None
        pars = [x["source"] for x in net.par if x["token"] == sym] if in_map else []
        pred = {}
        for rule, par in RULES:
            v = next((t["value"] for t in result(sc, rule, par)["tokens"] if t["token"] == sym), 1.0) if in_map else 1.0
            pred[f"{rule}{'+par' if par else ''}"] = 1 - v
        rows.append({"id": c["id"], "symbol": c["symbol"], "name": c["name"], "mechanism": c["mechanism"], "circulating": c["at"][day],
                     "observed": max(0.0, 1 - pth[1] / pth[0]), "low": pth[1], "start": pth[0], "in_map": in_map,
                     "held": tok["held"] if in_map else 0.0, "link": ("debito: " + claim["issuer"] if claim else "") + (" pari: " + ", ".join(pars) if pars else ""),
                     "origin": claim["origin"] if claim else None, "blind": bool(claim) and not usable.get(claim["issuer"], False),
                     "remembered": sym in REMEMBERED, "pred": pred})
    rows.sort(key=lambda r: -r["observed"])
    obs = [r["observed"] for r in rows]

    def score(pred: list[float], subset: list[int] | None = None) -> dict:
        idx = range(len(rows)) if subset is None else subset
        p, o = [pred[i] for i in idx], [obs[i] for i in idx]
        return {"n": len(o), "mae": mae(p, o), "spearman": spearman(p, o)}

    fresh = [i for i, r in enumerate(rows) if not r["remembered"]]
    linked = [i for i, r in enumerate(rows) if r["link"]]
    table = []
    for rule, par in RULES:
        key = f"{rule}{'+par' if par else ''}"
        pred = [r["pred"][key] for r in rows]
        table.append({"rule": rule, "par": par, "all": score(pred), "fresh": score(pred, fresh), "linked": score(pred, linked)})
    bench = {"all_fall": {"all": score([loss] * len(rows)), "fresh": score([loss] * len(rows), fresh), "linked": score([loss] * len(rows), linked)},
             "none_falls": {"all": score([0.0] * len(rows)), "fresh": score([0.0] * len(rows), fresh), "linked": score([0.0] * len(rows), linked)}}
    return {"day": day, "loss": loss, "usdc_start": u[0], "usdc_low": u[1], "usdc_low_time": u[2], "coverage": coverage(net),
            "targets": len(rows), "left_out": left_out, "rows": rows, "rules": table, "benchmarks": bench}


# ------------------------------------------------------------------------------------------
# analyse: Terra, May 2022
# ------------------------------------------------------------------------------------------
TERRA_CHAINS = {"Terra", "Terra Classic", "Terra2"}      # the names the source gives to the old chain and to the one reborn after the crash


def terra_study(P: list[dict]) -> dict:
    day = TERRA_MAP
    cut = defi.day_ts(day)
    uni = [p for p in P if (tvl_at(p, day) or 0.0) >= MIN_TVL_TERRA and (not p["meta"]["listed"] or p["meta"]["listed"] < cut)]
    uni.sort(key=lambda p: (-tvl_at(p, day), p["slug"]))
    net, folder = build_map("terra", day, uni)
    log(f"Terra: mappa del {day} con {len(net.protocols)} protocolli, {len(net.tokens)} token, {len(net.holdings)} posizioni")
    terra = read_json(work() / "prices.json")["terra"]

    def fall(name: str, end: str) -> float:
        # the daily points of the source fall a few seconds before or after 00:00 UTC: each goes to the nearest day
        rows = dict((defi.ts_day(t + 12 * 3600), p) for t, p in terra[name])
        if day not in rows or end not in rows:
            raise SystemExit(f"prezzi di {name} mancanti per il {day} o per il {end}")
        return 1 - rows[end] / rows[day]

    shocks = {name: round(min(1.0, max(0.0, fall(name, TERRA_WEEK))), 6) for name in ("UST", "LUNA")}
    log(f"Terra: perdite osservate {shocks}")
    rules = [{"rule": "clearing", "par": True}, {"rule": "debtrank", "par": True}]
    sc = scenarios(folder, [{"id": "both", "shocks": shocks, "rules": rules}, {"id": "ust", "shocks": {"UST": shocks["UST"]}, "rules": rules}])

    def shares(s: dict, rule: str) -> tuple[dict[str, float], dict[str, float]]:
        r = result(s, rule, True)
        return ({p["protocol"]: p["share"] for p in r["protocols"]},
                {p["protocol"]: (p["direct"] / p["before"] if p["before"] > 0 else 0.0) for p in r["protocols"]})

    total, direct = shares(sc["both"], "clearing")
    total_dr, _ = shares(sc["both"], "debtrank")
    total_ust, _ = shares(sc["ust"], "clearing")
    usable = {p["slug"]: p["usable"] for p in net.protocols}
    rows = []
    for p in uni:
        v0, v1, v2 = tvl_at(p, day), tvl_at(p, TERRA_WEEK), tvl_at(p, TERRA_TWO)
        if v1 is None:
            continue
        slug = p["slug"]
        rows.append({"slug": slug, "name": p["meta"]["name"], "category": p["meta"]["category"], "tvl": v0, "change": v1 / v0 - 1,
                     "change2": (v2 / v0 - 1) if v2 is not None else None, "model": total.get(slug, 0.0), "first": direct.get(slug, 0.0),
                     "debtrank": total_dr.get(slug, 0.0), "ust_only": total_ust.get(slug, 0.0), "size": math.log(v0),
                     "terra_only": bool(p["meta"]["chains"]) and set(p["meta"]["chains"]) <= TERRA_CHAINS, "usable": usable.get(slug, False)})
    missing = len(uni) - len(rows)

    def measures(sub: list[dict], key: str, outcome: str = "change") -> dict:
        sub = [r for r in sub if r[outcome] is not None]
        if len(sub) < 10:
            return {"n": len(sub)}
        lost = [-r[outcome] for r in sub]
        k = max(1, round(len(sub) / 10))
        cutoff = sorted(lost, reverse=True)[k - 1]
        worst = [x >= cutoff for x in lost]
        score = [r[key] if key != "size" else -r[key] for r in sub]        # size: the smaller, the more fragile
        flag = [r[key] >= 0.05 for r in sub] if key != "size" else None
        out = {"n": len(sub), "worst": sum(worst), "spearman": spearman(score, lost), "auc": auc(score, worst)}
        if flag is not None:
            tp = sum(1 for f, w in zip(flag, worst) if f and w)
            out.update(flagged=sum(flag), precision=tp / sum(flag) if sum(flag) else None, recall=tp / sum(worst), base_rate=sum(worst) / len(sub))
        return out

    groups = {"all": rows, "not_terra": [r for r in rows if not r["terra_only"]],
              "second_round": [r for r in rows if not r["terra_only"] and r["first"] < 0.001]}
    out_measures = {g: {k: measures(sub, k) for k in ("model", "first", "debtrank", "ust_only", "size")} for g, sub in groups.items()}
    out_measures["all_two_weeks"] = {k: measures(rows, k, "change2") for k in ("model", "first", "size")}

    def median(v: list[float]) -> float | None:
        v = sorted(v)
        return None if not v else (v[len(v) // 2] if len(v) % 2 else (v[len(v) // 2 - 1] + v[len(v) // 2]) / 2)

    indirect = [r for r in groups["second_round"] if r["model"] >= 0.01]
    clean = [r for r in groups["second_round"] if r["model"] < 0.001]
    # Added after the first complete run, to explain the second round (no measure fixed in advance changes):
    # the token through which most of the loss reaches each protocol.
    lost = {t["token"]: 1 - t["value"] for t in result(sc["both"], "clearing", True)["tokens"]}
    held: dict[str, dict[str, float]] = {}
    for h in net.holdings:
        held.setdefault(h["protocol"], {})[h["token"]] = h["usd"]

    def via(slug: str) -> str | None:
        loss, token = max(((usd * lost.get(tok, 0.0), tok) for tok, usd in held.get(slug, {}).items()), default=(0.0, None))
        return token if loss > 0 else None

    channels: dict[str, int] = {}
    for r in indirect:
        r["via"] = via(r["slug"])
        channels[r["via"] or "?"] = channels.get(r["via"] or "?", 0) + 1
    second = {"exposed": len(indirect), "exposed_median_change": median([r["change"] for r in indirect]),
              "unexposed": len(clean), "unexposed_median_change": median([r["change"] for r in clean]),
              "channels": dict(sorted(channels.items(), key=lambda kv: (-kv[1], kv[0]))),
              "names": [{"name": r["name"], "model": r["model"], "change": r["change"], "via": r["via"]}
                        for r in sorted(indirect, key=lambda r: -r["model"])[:12]]}
    top = sorted(rows, key=lambda r: -r["model"])[:25]
    return {"day": day, "shocks": shocks, "coverage": coverage(net), "universe": len(uni), "without_outcome": missing,
            "terra_only": sum(1 for r in rows if r["terra_only"]), "median_change": median([r["change"] for r in rows]),
            "median_change_not_terra": median([r["change"] for r in groups["not_terra"]]),
            "measures": out_measures, "second_round": second,
            "rows": [{k: r[k] for k in ("name", "category", "tvl", "change", "change2", "model", "first", "debtrank", "terra_only")} for r in top]}


def analyse(out: Path | None = None) -> dict:
    P = load_protocols()
    failed = read_json(work() / "failed.json", None) or {}
    log(f"protocolli con uno storico: {len(P)}; non scaricati: {len(failed.get('missing', []))}")
    body = {"generated": iso(now()), "source": "DefiLlama (api.llama.fi, stablecoins.llama.fi, coins.llama.fi)",
            "with_history": len(P), "not_downloaded": len(failed.get("missing", [])),
            "usdc": usdc_study(P), "terra": terra_study(P)}
    out = out or config.RESULTS / "na3" / "history.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    write_json(out, body)
    log(f"scritto {out}")
    return body


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("command", choices=("collect", "stables", "analyse"))
    args = ap.parse_args()
    {"collect": collect, "stables": collect_stables, "analyse": analyse}[args.command]()


if __name__ == "__main__":
    main()
