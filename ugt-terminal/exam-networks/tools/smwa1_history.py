#!/usr/bin/env python3
"""SMWA 1: does a track record on a social network say who will be right next?

Evidence from the public collection of StockTwits messages 2008-2022 (bucket stocktwits-nyu,
paper "Comprehensive records of a financial social media platform"). It is computed once, away
from the UGT server; only tables without authors go to results/smwa1/history.json, which the
daily step and the page read.

    python3 tools/smwa1_history.py collect     # reads the 34 files of labelled messages (4.6 GB), resumable
    python3 tools/smwa1_history.py prices      # daily closes of the most named symbols, resumable
    python3 tools/smwa1_history.py analyse     # outcomes, persistence, minimum N, prior

Rule fixed before looking at any outcome (constants below):
  * a forecast is a message its author labelled bullish or bearish and that names one symbol;
    one forecast per author, symbol and day (a day with both labels is dropped);
  * the files give the day of a message, not its time: the entry is the close of the first session
    after that day, so nothing known to the author can be inside the return;
  * outcome after H sessions (main: 5; also 1 and 20): right when the sign of the return in excess
    of the benchmark (SPY for shares and funds, bitcoin for the other tokens, none for the
    benchmarks themselves, currencies and futures) agrees with the label;
  * an author is rated with at least N_MIN = 30 forecasts with an outcome on at least 10 days;
  * persistence: authors with at least 2 * N_MIN forecasts, first half against second half in
    order of time.
Checks on the method, also fixed before any outcome:
  * a pause between the halves: the second starts after the return windows of the first are closed;
  * stance at random: every forecast of an author on a symbol is flipped together with probability
    one half, which keeps the dependence between forecasts and removes any skill in the direction;
  * the weight of the prior is the one that predicts best the second half of half of the authors,
    and it is judged on the other half.
"""
from __future__ import annotations

import argparse
import math
import os
import sys
import time
from datetime import date
from multiprocessing import Pool
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from xn import config, prices  # noqa: E402
from xn.http import HttpError, browser_headers, download, fetch_json  # noqa: E402
from xn.util import iso, log, now, read_json, write_json  # noqa: E402

BUCKET = "https://stocktwits-nyu.s3.amazonaws.com/dataset/v1/data/csv/symbol_sentiments/"
N_FILES = 34
HORIZONS = (1, 5, 20)
MAIN_H = 5
N_MIN = 30
MIN_DAYS = 10
N_CURVE = (5, 10, 20, 30, 50, 100, 200)
TOP_SHARE = 0.2
N_PERM = 1000
N_PLACEBO = 100
MIN_SYMBOL_FORECASTS = 3000            # a symbol enters the study with at least this many forecasts
MAX_SYMBOLS = 700
BENCH_SHARES, BENCH_TOKENS = "SPY", "BTC.X"

# Tokens named on StockTwits as <TICKER>.X and their identifier in the DefiLlama coins API.
TOKENS = {
    "BTC.X": "bitcoin", "ETH.X": "ethereum", "DOGE.X": "dogecoin", "SHIB.X": "shiba-inu", "XRP.X": "ripple", "ADA.X": "cardano",
    "LTC.X": "litecoin", "BCH.X": "bitcoin-cash", "SOL.X": "solana", "DOT.X": "polkadot", "LINK.X": "chainlink", "MATIC.X": "matic-network",
    "XLM.X": "stellar", "TRX.X": "tron", "ETC.X": "ethereum-classic", "BNB.X": "binancecoin", "AVAX.X": "avalanche-2",
    "ALGO.X": "algorand", "VET.X": "vechain", "XMR.X": "monero", "EOS.X": "eos", "ATOM.X": "cosmos", "UNI.X": "uniswap", "FTM.X": "fantom",
    "HBAR.X": "hedera-hashgraph", "XTZ.X": "tezos", "MANA.X": "decentraland", "SAND.X": "the-sandbox", "CRO.X": "crypto-com-chain",
    "LRC.X": "loopring", "AMP.X": "amp-token", "BTT.X": "bittorrent", "HOT.X": "holotoken", "DGB.X": "digibyte", "XVG.X": "verge",
    "NEO.X": "neo", "ZEC.X": "zcash", "DASH.X": "dash", "OMG.X": "omisego", "BAT.X": "basic-attention-token", "ZRX.X": "0x",
    "ICX.X": "icon", "QTUM.X": "qtum", "IOT.X": "iota", "XEM.X": "nem", "SC.X": "siacoin", "RVN.X": "ravencoin", "ENJ.X": "enjincoin",
    "GRT.X": "the-graph", "AAVE.X": "aave", "FIL.X": "filecoin", "THETA.X": "theta-token", "ONE.X": "harmony", "CHZ.X": "chiliz",
    "ANKR.X": "ankr", "CEL.X": "celsius-degree-token", "SAFEMOON.X": "safemoon", "ELON.X": "dogelon-mars", "GALA.X": "gala",
    "LUNC.X": "terra-luna", "JASMY.X": "jasmycoin", "VGX.X": "ethos", "ACH.X": "alchemy-pay", "XYO.X": "xyo-network",
    "REQ.X": "request-network", "APE.X": "apecoin", "BSV.X": "bitcoin-cash-sv", "SAITAMA.X": "saitama-inu",
}
# Symbols written differently by Yahoo.
YAHOO_NAME = {"ES_F": "ES=F", "NQ_F": "NQ=F", "YM_F": "YM=F", "RTY_F": "RTY=F", "CL_F": "CL=F", "GC_F": "GC=F", "SI_F": "SI=F", "NG_F": "NG=F",
              "ZB_F": "ZB=F", "EURUSD": "EURUSD=X", "GBPUSD": "GBPUSD=X", "USDJPY": "USDJPY=X", "AUDUSD": "AUDUSD=X", "USDCAD": "USDCAD=X",
              "SPX": "^GSPC", "VIX": "^VIX", "DJIA": "^DJI", "COMPQ": "^IXIC", "NDX": "^NDX", "RUT": "^RUT", "BRK.B": "BRK-B", "BRK.A": "BRK-A",
              "BF.B": "BF-B"}
# benchmarks, futures, currencies, indices: plain direction (share classes written differently keep SPY)
NO_BENCH = {"SPY", "BTC.X"} | {s for s in YAHOO_NAME if not s.startswith(("BRK.", "BF."))}
EPOCH = date(2008, 1, 1).toordinal()


def work() -> Path:
    return config.work("smwa1") / "hist"


# ------------------------------------------------------------------------------------------
# collect
# ------------------------------------------------------------------------------------------
def collect_one(k: int) -> dict:
    out = work() / f"part-{k:02d}.npz"
    meta = work() / f"part-{k:02d}.json"
    if out.exists() and meta.exists():
        return read_json(meta)
    name = f"symbol_sentiments_{k:02d}.csv"
    tmp = work() / name
    download(BUCKET + name, tmp, timeout=300)
    users, days, signs, syms = [], [], [], []
    vocab: dict[str, int] = {}
    day_of: dict[str, int] = {}
    rows = multi = empty = bad = 0
    with open(tmp, "r", encoding="utf-8", errors="replace") as f:
        next(f, None)
        for line in f:
            rows += 1
            p = line.rstrip("\n").split(",", 4)
            if len(p) < 5:
                bad += 1
                continue
            rest = p[4]
            if rest.startswith('"'):
                multi += 1
                continue
            if len(rest) < 5:                       # []
                empty += 1
                continue
            s = p[3]
            sign = 1 if s.startswith("1") else -1 if s.startswith("-1") else 0
            if sign == 0:
                bad += 1
                continue
            d = day_of.get(p[2])
            if d is None:
                try:
                    d = date.fromisoformat(p[2][:10]).toordinal() - EPOCH
                except ValueError:
                    bad += 1
                    continue
                day_of[p[2]] = d
            sym = rest[2:-2]
            i = vocab.get(sym)
            if i is None:
                i = vocab[sym] = len(vocab)
            try:
                users.append(int(p[1]))
            except ValueError:
                bad += 1
                continue
            days.append(d)
            signs.append(sign)
            syms.append(i)
    np.savez_compressed(out, user=np.asarray(users, np.int32), day=np.asarray(days, np.int32), sign=np.asarray(signs, np.int8),
                        sym=np.asarray(syms, np.int32), vocab=np.asarray(list(vocab), dtype=object))
    tmp.unlink()
    m = {"file": name, "rows": rows, "single": len(users), "multi": multi, "empty": empty, "bad": bad}
    write_json(meta, m)
    return m


def collect(procs: int) -> None:
    work().mkdir(parents=True, exist_ok=True)
    t = time.time()
    with Pool(procs) as pool:
        for m in pool.imap_unordered(collect_one, range(N_FILES)):
            log(f"{m['file']}: {m['rows']:,} messaggi, {m['single']:,} con un solo simbolo ({time.time() - t:.0f} s)")
    metas = [read_json(work() / f"part-{k:02d}.json") for k in range(N_FILES)]
    tot = {k: sum(m[k] for m in metas) for k in ("rows", "single", "multi", "empty", "bad")}
    write_json(work() / "collect.json", {"finished": iso(now()), **tot})
    log(f"fatto: {tot}")


def load() -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, list[str]]:
    """All labelled messages naming one symbol: user, day (days from 2008-01-01), sign, symbol index."""
    vocab: dict[str, int] = {}
    parts = []
    for k in range(N_FILES):
        z = np.load(work() / f"part-{k:02d}.npz", allow_pickle=True)
        local = np.asarray([vocab.setdefault(s, len(vocab)) for s in z["vocab"]], np.int32)
        parts.append((z["user"], z["day"], z["sign"], local[z["sym"]]))
    user = np.concatenate([p[0] for p in parts])
    day = np.concatenate([p[1] for p in parts])
    sign = np.concatenate([p[2] for p in parts])
    sym = np.concatenate([p[3] for p in parts])
    return user, day, sign, sym, list(vocab)


# ------------------------------------------------------------------------------------------
# prices
# ------------------------------------------------------------------------------------------
def universe() -> list[tuple[str, int]]:
    _, _, _, sym, vocab = load()
    n = np.bincount(sym, minlength=len(vocab))
    order = np.argsort(-n)
    pick = [(vocab[i], int(n[i])) for i in order if n[i] >= MIN_SYMBOL_FORECASTS][:MAX_SYMBOLS]
    names = {s for s, _ in pick}
    for b in (BENCH_SHARES, BENCH_TOKENS):
        if b not in names:
            pick.append((b, int(n[vocab.index(b)]) if b in vocab else 0))
    return pick


def spark_path(symbol: str) -> Path:
    return config.cache("prices") / "spark" / (prices._SAFE.sub("_", symbol) + ".json")


def fetch_spark(batch: list[str]) -> int:
    """Daily closes of up to 20 symbols in one request (split-adjusted, not adjusted for dividends)."""
    url = "https://query1.finance.yahoo.com/v8/finance/spark?symbols=" + ",".join(s.replace("^", "%5E") for s in batch) + "&range=max&interval=1d"
    body = fetch_json(url, headers=browser_headers(), timeout=60, retries=0, quiet=True)
    got = 0
    for sym in batch:
        r = (body or {}).get(sym) or {}
        ts, cl = r.get("timestamp") or [], r.get("close") or []
        rows = {}
        for t_, c in zip(ts, cl):
            if c is not None and c > 0:
                # the time of a daily bar is the opening of its session: five hours later is the same day
                # for shares and futures, and the right day for currencies, whose session opens before midnight
                rows[time.strftime("%Y-%m-%d", time.gmtime(int(t_) + 5 * 3600))] = float(c)
        write_json(spark_path(sym), {"symbol": sym, "fetched": iso(now()), "dates": sorted(rows), "close": [rows[d] for d in sorted(rows)]}, digits=None)
        got += bool(rows)
    return got


def get_prices(minutes: float) -> None:
    uni = universe()
    write_json(work() / "universe.json", {"symbols": uni})
    log(f"{len(uni)} simboli nello studio")
    for s, _ in uni:
        if s in TOKENS:
            try:
                p = prices.llama("coingecko:" + TOKENS[s], start="2013-01-01", max_age_hours=24 * 30)
                if (p.label or "").upper() != s[:-2] and s not in ("LUNC.X", "IOT.X", "BTT.X"):
                    log(f"  attenzione: {s} letto come {p.label}")
            except prices.PriceError as e:
                log(f"  {s}: {e}")
    pending = [YAHOO_NAME.get(s, s.replace(".", "-")) for s, _ in uni if s not in TOKENS and not s.endswith(".X")]
    pending = [s for s in pending if not spark_path(s).exists()]
    deadline = time.time() + 60 * minutes
    fails = 0
    while pending and time.time() < deadline:
        batch = pending[:20]
        try:
            got = fetch_spark(batch)
            pending = pending[20:]
            fails = 0
            log(f"  prezzi: {got} di {len(batch)} simboli, ne restano {len(pending)}")
            time.sleep(10)
        except HttpError as e:
            fails += 1
            if e.status == 404 and len(batch) > 1:           # one unknown symbol refuses the whole request
                for s in batch:
                    try:
                        fetch_spark([s])
                    except HttpError:
                        write_json(spark_path(s), {"symbol": s, "fetched": iso(now()), "dates": [], "close": []})
                    time.sleep(2)
                pending = pending[20:]
                continue
            if fails in (1, 10) or fails % 40 == 0:
                log(f"  Yahoo rifiuta ({e.status}): tentativo {fails}, ne restano {len(pending)}")
            time.sleep(45)                                   # refused by address: only patience helps
    log(f"prezzi: restano {len(pending)} simboli" + ("" if pending else ", completi"))


def series_of(symbol: str) -> tuple[np.ndarray, np.ndarray] | None:
    """Session days (days from 2008-01-01) and closes of a symbol of the study."""
    if symbol in TOKENS:
        p = prices._read("llama", "coingecko:" + TOKENS[symbol])
        if not p or len(p) < 30:
            return None
        return np.asarray([date.fromisoformat(d).toordinal() - EPOCH for d in p.dates], np.int32), np.asarray(p.adj, float)
    body = read_json(spark_path(YAHOO_NAME.get(symbol, symbol.replace(".", "-"))), None)
    if not body or len(body.get("dates", [])) < 30:
        return None
    return np.asarray([date.fromisoformat(d).toordinal() - EPOCH for d in body["dates"]], np.int32), np.asarray(body["close"], float)


# ------------------------------------------------------------------------------------------
# analyse
# ------------------------------------------------------------------------------------------
def corr(a: np.ndarray, b: np.ndarray) -> float:
    sa, sb = a.std(), b.std()
    return float(((a - a.mean()) * (b - b.mean())).mean() / (sa * sb)) if sa > 0 and sb > 0 else float("nan")


def rank(x: np.ndarray) -> np.ndarray:
    """Average ranks (ties share the mean rank)."""
    order = np.argsort(x, kind="stable")
    xs = x[order]
    start = np.r_[0, np.flatnonzero(xs[1:] != xs[:-1]) + 1]
    size = np.diff(np.r_[start, len(x)])
    r = np.empty(len(x), float)
    r[order] = np.repeat(start + (size - 1) / 2, size)
    return r


def spearman(a: np.ndarray, b: np.ndarray) -> float:
    return corr(rank(a), rank(b)) if len(a) >= 3 else float("nan")


def halves(key: np.ndarray, value: np.ndarray, n_first: int | None, need: int) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Rows are sorted by author and time. For every author with at least `need` rows: the mean of
    `value` on the first part and on the second (first n_first rows and the next n_first, or the
    two halves when n_first is None). Returns authors' positions, n1, mean1, n2, mean2."""
    start = np.r_[0, np.flatnonzero(key[1:] != key[:-1]) + 1]
    count = np.diff(np.r_[start, len(key)])
    ok = count >= need
    start, count = start[ok], count[ok]
    n1 = (count // 2) if n_first is None else np.full(len(count), n_first)
    n2 = (count - n1) if n_first is None else np.full(len(count), n_first)
    cs = np.r_[0.0, np.cumsum(value)]
    m1 = (cs[start + n1] - cs[start]) / n1
    m2 = (cs[start + n1 + n2] - cs[start + n1]) / n2
    return start, n1, m1, n2, m2


def persistence(m1: np.ndarray, m2: np.ndarray, rng: np.random.Generator) -> dict:
    if len(m1) < 50:
        return {"authors": int(len(m1))}
    ra, rb = rank(m1), rank(m2)
    rho = corr(ra, rb)
    cut = np.quantile(m1, 1 - TOP_SHARE)
    low = np.quantile(m1, TOP_SHARE)
    top, bottom = m1 >= cut, m1 <= low
    lift = float(m2[top].mean() - m2.mean())
    perm = np.empty(N_PERM)
    lifts = np.empty(N_PERM)
    for i in range(N_PERM):
        o = rng.permutation(len(m2))                    # second halves dealt at random to the authors
        perm[i] = corr(ra, rb[o])
        lifts[i] = m2[o][top].mean() - m2.mean()
    boot = np.empty(500)
    idx = np.arange(len(m1))
    for i in range(500):
        b = rng.choice(idx, len(idx))
        t = m1[b] >= np.quantile(m1[b], 1 - TOP_SHARE)
        boot[i] = m2[b][t].mean() - m2[b].mean()
    return {"authors": int(len(m1)), "rho": rho, "rho_p": float((np.sum(perm >= rho) + 1) / (N_PERM + 1)),
            "top_first": float(m1[top].mean()), "top_second": float(m2[top].mean()), "bottom_second": float(m2[bottom].mean()),
            "all_second": float(m2.mean()), "lift": lift, "lift_p": float((np.sum(lifts >= lift) + 1) / (N_PERM + 1)),
            "lift_low": float(np.quantile(boot, 0.05)), "lift_high": float(np.quantile(boot, 0.95))}


def beta_prior(hits: np.ndarray, n: np.ndarray) -> dict:
    """Beta(a, b) for the true hit rates of the authors, by moments, net of binomial noise."""
    p = hits / n
    m = float(np.average(p, weights=n))
    v_obs = float(np.average((p - m) ** 2, weights=n))
    inv = float(np.average(1 / n, weights=n))
    v_true = (v_obs - m * (1 - m) * inv) / (1 - inv)
    if v_true <= 1e-6:
        return {"mean": m, "a": None, "b": None, "strength": None, "sd": 0.0}
    k = m * (1 - m) / v_true - 1
    return {"mean": m, "a": m * k, "b": (1 - m) * k, "strength": k, "sd": math.sqrt(v_true)}


def logloss(p: np.ndarray, hits: np.ndarray, n: np.ndarray) -> float:
    p = np.clip(p, 1e-4, 1 - 1e-4)
    return float(-(hits * np.log(p) + (n - hits) * np.log(1 - p)).sum() / n.sum())


def gap_days(h: int) -> int:
    """Calendar days after which the return window of a forecast is closed: the entry is at most a
    long weekend away and h sessions take h * 7 / 5 days."""
    return math.ceil(h * 7 / 5) + 6


def halves_gap(key: np.ndarray, days: np.ndarray, value: np.ndarray, need: int, gap: int, min_second: int) -> tuple[np.ndarray, np.ndarray]:
    """As halves() on the two halves in order of time, but the forecasts of the second half made
    within `gap` days of the last forecast of the first are left out."""
    start = np.r_[0, np.flatnonzero(key[1:] != key[:-1]) + 1]
    count = np.diff(np.r_[start, len(key)])
    n1 = count // 2
    author = np.repeat(np.arange(len(start)), count)
    pos = np.arange(len(key)) - start[author]
    split = days[np.maximum(start + n1 - 1, start)]
    second = (count[author] >= need) & (pos >= n1[author]) & (days > split[author] + gap)
    cs = np.r_[0.0, np.cumsum(value)]
    m1 = (cs[start + n1] - cs[start]) / np.maximum(n1, 1)
    k2 = np.bincount(author[second], minlength=len(start))
    s2 = np.bincount(author[second], weights=value[second], minlength=len(start))
    ok = (count >= need) & (k2 >= min_second)
    return m1[ok], s2[ok] / k2[ok]


def placebo(u: np.ndarray, dd: np.ndarray, sy: np.ndarray, hit: np.ndarray, rng: np.random.Generator, observed: dict) -> dict:
    """Stance at random: the forecasts of an author on a symbol are flipped together with
    probability one half. What is left is the persistence that comes from repeating the same call
    on the same symbol while its outcome lasts, not from choosing the direction."""
    start = np.r_[0, np.flatnonzero(u[1:] != u[:-1]) + 1]
    count = np.diff(np.r_[start, len(u)])
    keep = np.repeat(count >= N_MIN, count)
    u, dd, sy, hit = u[keep], dd[keep], sy[keep], hit[keep]
    _, block = np.unique(u.astype(np.int64) * (int(sy.max()) + 1) + sy, return_inverse=True)
    nb = int(block.max()) + 1
    start = np.r_[0, np.flatnonzero(u[1:] != u[:-1]) + 1]
    count = np.diff(np.r_[start, len(u)])
    ndays = np.add.reduceat(np.r_[True, (u[1:] != u[:-1]) | (dd[1:] != dd[:-1])].astype(np.int64), start)
    rated = ndays >= MIN_DAYS
    rho, lift, above, below = (np.empty(N_PLACEBO) for _ in range(4))
    for i in range(N_PLACEBO):
        flip = rng.random(nb) < 0.5
        hp = np.where(flip[block], 1.0 - hit, hit)
        _, _, m1, _, m2 = halves(u, hp, None, 2 * N_MIN)
        rho[i] = spearman(m1, m2)
        top = m1 >= np.quantile(m1, 1 - TOP_SHARE)
        lift[i] = m2[top].mean() - m2.mean()
        z = ((np.add.reduceat(hp, start) - 0.5 * count) / np.sqrt(0.25 * count))[rated]
        above[i], below[i] = (z > 1.645).mean(), (z < -1.645).mean()
    return {"runs": N_PLACEBO, "blocks": nb,
            "rho_mean": float(rho.mean()), "rho_p95": float(np.quantile(rho, 0.95)),
            "rho_p": float((np.sum(rho >= observed["rho"]) + 1) / (N_PLACEBO + 1)),
            "lift_mean": float(lift.mean()), "lift_p95": float(np.quantile(lift, 0.95)),
            "lift_p": float((np.sum(lift >= observed["lift"]) + 1) / (N_PLACEBO + 1)),
            "above_coin": float(above.mean()), "below_coin": float(below.mean())}


def fit_prior(h1: np.ndarray, n1: np.ndarray, h2: np.ndarray, n2: np.ndarray, rng: np.random.Generator) -> dict:
    """Beta prior of the hit rate of an author. The mean is the rate of all first halves; the weight
    (in forecasts) is the one that predicts best the second halves of half of the authors; the
    errors are measured on the other half."""
    side = rng.random(len(n1)) < 0.5
    m = float(h1.sum() / n1.sum())
    ks = np.exp(np.linspace(math.log(2), math.log(20000), 120))
    loss = [logloss((m * k + h1[side]) / (k + n1[side]), h2[side], n2[side]) for k in ks]
    k = float(ks[int(np.argmin(loss))])
    mom = beta_prior(h1, n1)
    t = ~side
    out = {"mean": m, "strength": k, "a": m * k, "b": (1 - m) * k, "sd": math.sqrt(m * (1 - m) / (k + 1)),
           "strength_moments": mom["strength"], "authors_fit": int(side.sum()), "authors_test": int(t.sum()),
           "logloss_shrunk": logloss((m * k + h1[t]) / (k + n1[t]), h2[t], n2[t]),
           "logloss_raw": logloss(h1[t] / n1[t], h2[t], n2[t]),
           "logloss_mean": logloss(np.full(int(t.sum()), m), h2[t], n2[t]), "logloss_coin": math.log(2)}
    if mom["strength"]:
        km = mom["strength"]
        out["logloss_moments"] = logloss((m * km + h1[t]) / (km + n1[t]), h2[t], n2[t])
    return out


def analyse() -> None:
    rng = np.random.default_rng(20261224)
    t0 = time.time()
    user, day, sign, sym, vocab = load()
    n_messages = len(user)
    log(f"messaggi con etichetta e un solo simbolo: {n_messages:,}; autori {len(np.unique(user)):,}; simboli {len(vocab):,}")
    # one forecast per author, symbol and day; a day with both labels is dropped
    order = np.lexsort((day, sym, user))
    user, day, sign, sym = user[order], day[order], sign[order].astype(np.int32), sym[order]
    new = np.r_[True, (user[1:] != user[:-1]) | (sym[1:] != sym[:-1]) | (day[1:] != day[:-1])]
    grp = np.cumsum(new) - 1
    tot = np.bincount(grp, weights=sign)
    cnt = np.bincount(grp)
    first = np.flatnonzero(new)
    keep = np.abs(tot) == cnt
    user, day, sym, sign = user[first][keep], day[first][keep], sym[first][keep], np.sign(tot[keep]).astype(np.int8)
    n_forecasts = len(user)
    n_mixed = int((~keep).sum())
    log(f"previsioni (autore, simbolo, giorno): {n_forecasts:,}; giorni con etichette opposte scartati: {n_mixed:,} ({time.time() - t0:.0f} s)")
    bull_share = float((sign > 0).mean())

    uni = [s for s, _ in read_json(work() / "universe.json")["symbols"]]
    series = {s: series_of(s) for s in uni}
    have = [s for s in uni if series[s] is not None]
    index = {s: i for i, s in enumerate(vocab)}
    in_universe = np.isin(sym, [index[s] for s in uni if s in index])
    in_prices = np.isin(sym, [index[s] for s in have if s in index])
    coverage = {"symbols_total": len(vocab), "symbols_universe": len(uni), "symbols_with_prices": len(have),
                "forecasts": n_forecasts, "forecasts_universe": int(in_universe.sum()), "forecasts_with_prices": int(in_prices.sum())}
    log(f"copertura: {coverage}")

    # outcome of every forecast, for every horizon
    N = n_forecasts
    ret = {h: np.full(N, np.nan, np.float32) for h in HORIZONS}
    exc = {h: np.full(N, np.nan, np.float32) for h in HORIZONS}
    cls = np.zeros(N, np.int8)                 # 1 shares and funds, 2 tokens, 3 benchmarks, futures, currencies
    bench = {BENCH_SHARES: series.get(BENCH_SHARES), BENCH_TOKENS: series.get(BENCH_TOKENS)}
    by_sym = np.argsort(sym, kind="stable")
    bounds = np.searchsorted(sym[by_sym], np.arange(len(vocab) + 1))
    for s in have:
        i = index.get(s)
        if i is None:
            continue
        rows = by_sym[bounds[i]:bounds[i + 1]]
        if not len(rows):
            continue
        d, c = series[s]
        kind = 3 if s in NO_BENCH else 2 if s in TOKENS else 1
        cls[rows] = kind
        b = None if kind == 3 else bench[BENCH_TOKENS if kind == 2 else BENCH_SHARES]
        e = np.searchsorted(d, day[rows], side="right")           # first session after the day of the message
        for h in HORIZONS:
            x = e + h
            ok = x < len(d)
            # a gap of more than 10 days between the message and the entry means the symbol was not trading
            ok &= (d[np.minimum(e, len(d) - 1)] - day[rows]) <= 10
            r = np.full(len(rows), np.nan)
            r[ok] = c[x[ok]] / c[e[ok]] - 1
            ret[h][rows] = r
            if b is None:
                exc[h][rows] = r
            else:
                bd, bc = b
                i0 = np.searchsorted(bd, d[np.minimum(e, len(d) - 1)], side="right") - 1
                i1 = np.searchsorted(bd, d[np.minimum(x, len(d) - 1)], side="right") - 1
                okb = ok & (i0 >= 0) & (i1 > i0)
                rb = np.full(len(rows), np.nan)
                rb[okb] = bc[i1[okb]] / bc[i0[okb]] - 1
                exc[h][rows] = r - rb
    log(f"esiti calcolati ({time.time() - t0:.0f} s)")

    stamp = np.datetime64("2008-01-01") + day.astype("timedelta64[D]")
    year = stamp.astype("datetime64[Y]").astype(int) + 1970
    month = stamp.astype("datetime64[M]").astype(int)
    del stamp
    out: dict = {"generated": iso(now()), "source": "StockTwits 2008-2022, collezione pubblica stocktwits-nyu (file symbol_sentiments)",
                 "rule": {"n_min": N_MIN, "min_days": MIN_DAYS, "main_horizon": MAIN_H, "horizons": list(HORIZONS), "top_share": TOP_SHARE,
                          "entry": "chiusura della prima seduta dopo il giorno del messaggio",
                          "benchmark": "SPY per azioni e fondi, bitcoin per gli altri token, nessuno per SPY, bitcoin, valute, future e indici"},
                 "counts": {"messages_single_symbol": n_messages, "forecasts": n_forecasts, "mixed_days_dropped": n_mixed,
                            "authors": int(len(np.unique(user))), "bull_share": bull_share, **coverage,
                            "first_day": date.fromordinal(EPOCH + int(day.min())).isoformat(),
                            "last_day": date.fromordinal(EPOCH + int(day.max())).isoformat()},
                 "horizons": {}}

    for h in HORIZONS:
        e_, r_ = exc[h], ret[h]
        ok = np.isfinite(e_) & (e_ != 0) & np.isfinite(r_) & (r_ != 0)
        hit = (sign * e_ > 0)[ok].astype(float)             # against the benchmark
        raw = (sign * r_ > 0)[ok].astype(float)             # plain direction
        u, dd, sg, sy, cl, yr, mo = user[ok], day[ok], sign[ok], sym[ok], cls[ok], year[ok], month[ok]
        # the same hit net of what the label alone earned that month on that kind of asset
        cell = (mo - mo.min()).astype(np.int64) * 8 + cl * 2 + (sg > 0)
        stance = hit - (np.bincount(cell, weights=hit) / np.maximum(np.bincount(cell), 1))[cell]
        res: dict = {"forecasts": int(ok.sum()), "authors": int(len(np.unique(u))),
                     "hit": float(hit.mean()), "hit_raw": float(raw.mean()),
                     "by_sign": [{"sign": "rialzo", "n": int((sg > 0).sum()), "hit": float(hit[sg > 0].mean()), "hit_raw": float(raw[sg > 0].mean()),
                                  "mean_excess": float(e_[ok][sg > 0].mean(dtype=float)), "median_excess": float(np.median(e_[ok][sg > 0])),
                                  "mean_return": float(r_[ok][sg > 0].mean(dtype=float)), "median_return": float(np.median(r_[ok][sg > 0]))},
                                 {"sign": "ribasso", "n": int((sg < 0).sum()), "hit": float(hit[sg < 0].mean()), "hit_raw": float(raw[sg < 0].mean()),
                                  "mean_excess": float(-e_[ok][sg < 0].mean(dtype=float)), "median_excess": float(-np.median(e_[ok][sg < 0])),
                                  "mean_return": float(r_[ok][sg < 0].mean(dtype=float)), "median_return": float(np.median(r_[ok][sg < 0]))}],
                     "by_class": [{"class": name, "n": int((cl == k).sum()), "hit": float(hit[cl == k].mean()) if (cl == k).any() else None,
                                   "hit_raw": float(raw[cl == k].mean()) if (cl == k).any() else None}
                                  for k, name in ((1, "azioni e fondi"), (2, "token"), (3, "indici, future, valute e riferimenti"))],
                     "by_year": [{"year": int(y), "n": int((yr == y).sum()), "hit": float(hit[yr == y].mean()), "hit_raw": float(raw[yr == y].mean()),
                                  "bull_share": float((sg[yr == y] > 0).mean())} for y in np.unique(yr)]}
        # rows by author and time (the sort above is by author, symbol, day: sort again by author, day)
        o = np.lexsort((sy, dd, u))
        u, dd, hit_s, raw_s, sy_s, stance_s = u[o], dd[o], hit[o], raw[o], sy[o], stance[o]
        del hit, raw, stance, cell, o
        # crowd on the same symbol in the same week: the hit of the others (leave one out)
        week = dd // 7
        key = sy_s.astype(np.int64) * 100000 + week
        ko = np.argsort(key, kind="stable")
        ks = key[ko]
        st = np.r_[0, np.flatnonzero(ks[1:] != ks[:-1]) + 1]
        size = np.diff(np.r_[st, len(ks)])
        ssum = np.add.reduceat(hit_s[ko], st)
        gsize = np.repeat(size, size)
        gsum = np.repeat(ssum, size)
        others = np.full(len(hit_s), np.nan)
        many = gsize >= 2
        others[ko[many]] = (gsum[many] - hit_s[ko][many]) / (gsize[many] - 1)
        crowd = hit_s - others                              # NaN where the author is alone on that symbol that week

        start = np.r_[0, np.flatnonzero(u[1:] != u[:-1]) + 1]
        count = np.diff(np.r_[start, len(u)])
        ndays = np.add.reduceat(np.r_[True, (u[1:] != u[:-1]) | (dd[1:] != dd[:-1])].astype(np.int64), start)
        rated = (count >= N_MIN) & (ndays >= MIN_DAYS)
        hits_a = np.add.reduceat(hit_s, start)
        res["authors_rated"] = int(rated.sum())
        res["forecasts_of_rated"] = int(count[rated].sum())
        res["count_quantiles"] = {q: float(np.quantile(count, float(q))) for q in ("0.5", "0.9", "0.99")}
        rate = hits_a[rated] / count[rated]
        res["rated_hit_quantiles"] = {q: float(np.quantile(rate, float(q))) for q in ("0.05", "0.25", "0.5", "0.75", "0.95")}
        # share of rated authors whose record cannot be told from a coin (two-sided 10%)
        z = (hits_a[rated] - 0.5 * count[rated]) / np.sqrt(0.25 * count[rated])
        res["rated_above_coin"] = float((z > 1.645).mean())
        res["rated_below_coin"] = float((z < -1.645).mean())

        # persistence: first half against second half, authors with at least 2 * N_MIN
        _, n1, m1, n2, m2 = halves(u, hit_s, None, 2 * N_MIN)
        res["persistence"] = persistence(m1, m2, rng)
        _, _, r1, _, r2 = halves(u, raw_s, None, 2 * N_MIN)
        res["persistence_raw"] = persistence(r1, r2, rng)
        # the same on the hit in excess of the crowd (authors alone on a symbol-week contribute nothing there)
        okc = np.isfinite(crowd)
        _, _, c1, _, c2 = halves(u[okc], crowd[okc], None, 2 * N_MIN)
        res["persistence_crowd"] = persistence(c1, c2, rng)
        _, _, s1, _, s2 = halves(u, stance_s, None, 2 * N_MIN)
        res["persistence_stance"] = persistence(s1, s2, rng)
        g1, g2 = halves_gap(u, dd, hit_s, 2 * N_MIN, gap_days(h), N_MIN // 2)
        res["persistence_gap"] = {**persistence(g1, g2, rng), "gap_days": gap_days(h)}
        if res["persistence"].get("rho") is not None:
            res["placebo"] = placebo(u, dd, sy_s, hit_s, rng, res["persistence"])

        # how many forecasts before a record says something: first N against the next N
        curve = []
        for n in N_CURVE:
            _, _, a1, _, a2 = halves(u, hit_s, n, 2 * n)
            p = persistence(a1, a2, rng)
            p["n"] = n
            curve.append(p)
        res["curve"] = curve

        # prior for the scoreboard and its check on the second half
        _, n1, m1, n2, m2 = halves(u, hit_s, None, 2 * N_MIN)
        res["prior"] = fit_prior(np.rint(m1 * n1), n1, np.rint(m2 * n2), n2, rng)
        _, _, q1, _, q2 = halves(u, raw_s, None, 2 * N_MIN)
        res["prior_raw"] = fit_prior(np.rint(q1 * n1), n1, np.rint(q2 * n2), n2, rng)
        out["horizons"][str(h)] = res
        del u, dd, hit_s, raw_s, sy_s, stance_s, crowd, others
        log(f"orizzonte {h}: {res['forecasts']:,} previsioni con esito, giuste {res['hit']:.4f}, autori valutabili {res['authors_rated']:,}, "
            f"persistenza rho {res['persistence'].get('rho')}")
    dest = config.RESULTS / "smwa1"
    dest.mkdir(parents=True, exist_ok=True)
    write_json(dest / "history.json", out)
    log(f"scritto {dest / 'history.json'} ({time.time() - t0:.0f} s)")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("command", choices=("collect", "prices", "analyse"))
    ap.add_argument("--procs", type=int, default=min(4, os.cpu_count() or 1))
    ap.add_argument("--minutes", type=float, default=60)
    a = ap.parse_args()
    if a.command == "collect":
        collect(a.procs)
    elif a.command == "prices":
        get_prices(a.minutes)
    else:
        analyse()


if __name__ == "__main__":
    main()
