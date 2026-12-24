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
Checks on the method, fixed before any outcome and refined after a first pass on the tokens alone
(6% of the forecasts with an outcome, before any share price was available):
  * a pause between the halves: the second starts after the return windows of the first are closed
    (the pause also applies to the curve of the minimum N: without it, 5 forecasts against the next
    5 at 20 sessions correlate 0.31 only because they share their outcome);
  * history moved in time: everything an author wrote is kept (symbols, labels, days between the
    messages) and moved as a whole by one to twelve months, forward or backward, so that what
    happened next has nothing to do with what was written. What is left is the persistence of
    repeating one call while the outcome of a symbol lasts; skill is what the real record has more;
  * the weight of a record is the one that predicts best, on half of the authors, how far their
    second half is from the average given how far their first half was; it is judged on the other
    half (21 random halves: median weight). The level of the average is left out on purpose: it
    moves with the market;
  * traits: what the first half of an author's forecasts shows (share of bullish labels, share on
    the most named symbol, share of repeated calls, forecasts a day) against the hits of the second
    half, also net of what the label alone earned in that month.
Prices: days of a fall of more than 80% taken back within a week (or the reverse) are holes or swaps
in the source and are dropped; three token series are cut where their identifier changed meaning.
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
N_PLACEBO_MAIN = 500        # main horizon: enough runs to read each row of the curve at 5% divided by the number of rows
N_SPLITS = 21               # random halves of the authors for the weight of a record: the median weight is kept
SHIFT_DAYS = (30, 365)                 # how far a history is moved in the placebo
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
# Series cut where the identifier of the source does not follow the token named on StockTwits:
# apecoin belonged to another token before the launch of ApeCoin; the source has a hole and a change
# of scale in JasmyCoin until July 2021; SafeMoon moved to a new contract at 1000 to 1 in December 2021
# and Saitama to a new one in June 2022.
TOKEN_FROM = {"APE.X": "2022-03-18", "JASMY.X": "2021-07-14"}
TOKEN_UNTIL = {"SAFEMOON.X": "2021-12-11", "SAITAMA.X": "2022-06-09"}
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


# Yahoo counts the requests of an address and refuses (429) above a pace it does not publish. Measured on
# 2026-12-24 from a cloud address shared with other machines: /v8/finance/chart and /v8/finance/spark refused
# for hours; /v7/finance/spark answered thirteen requests in seven minutes (two symbols or twenty, up to
# nineteen years of daily closes), then refused everything, also after seventeen minutes without a request.
# From that address the share prices could not be collected: the study in results/smwa1 covers the tokens.
# The v7 route ignores period1 and period2, gives monthly points with range=max and daily ones with a range
# in days, and leaves out the symbols it does not know, delisted names among them. The pace below is
# prudent, not measured: a request a minute, a quarter of an hour of silence after a refusal, and a stop
# after MAX_REFUSALS refusals in a row (what was downloaded stays, and the next run goes on from there).
SPARK = "https://query1.finance.yahoo.com/v7/finance/spark"
FIRST_DAY = date(2007, 12, 1)
BATCH_PAUSE = 60
SILENCE = 900
MAX_REFUSALS = 4


def spark_path(symbol: str) -> Path:
    return config.cache("prices") / "spark" / (prices._SAFE.sub("_", symbol) + ".json")


def spark_rows(body: dict) -> dict[str, dict[str, float]]:
    """Closes by symbol and day from an answer of the v7 route; only daily series are accepted."""
    out: dict[str, dict[str, float]] = {}
    for r in ((body or {}).get("spark") or {}).get("result") or []:
        resp = (r.get("response") or [{}])[0] or {}
        if (resp.get("meta") or {}).get("dataGranularity") != "1d":
            continue
        ts = resp.get("timestamp") or []
        cl = (((resp.get("indicators") or {}).get("quote") or [{}])[0] or {}).get("close") or []
        rows = {}
        for t_, c in zip(ts, cl):
            if c is not None and c > 0:
                # the time of a daily bar is the opening of its session: five hours later is the same day
                # for shares and futures, and the right day for currencies, whose session opens before midnight
                rows[time.strftime("%Y-%m-%d", time.gmtime(int(t_) + 5 * 3600))] = float(c)
        if rows:
            out[str(r.get("symbol"))] = rows
    return out


def fetch_spark(batch: list[str]) -> int:
    """Daily closes of up to 20 symbols in one request (split-adjusted, not adjusted for dividends).
    A symbol missing from the answer gets an empty file: Yahoo does not know it (delisted, renamed)."""
    days = (date.today() - FIRST_DAY).days
    url = f"{SPARK}?symbols=" + ",".join(s.replace("^", "%5E") for s in batch) + f"&range={days}d&interval=1d"
    got = spark_rows(fetch_json(url, headers=browser_headers(), timeout=90, retries=0, quiet=True))
    for sym in batch:
        rows = got.get(sym) or {}
        write_json(spark_path(sym), {"symbol": sym, "fetched": iso(now()), "dates": sorted(rows), "close": [rows[d] for d in sorted(rows)]}, digits=None)
    return len(got)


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
            if pending:
                time.sleep(BATCH_PAUSE)
        except HttpError as e:
            fails += 1
            if fails >= MAX_REFUSALS:
                log(f"  Yahoo rifiuta ({e.status}) per la {fails}ª volta di seguito: da questo indirizzo non risponde, scaricamento interrotto")
                break
            log(f"  Yahoo rifiuta ({e.status}): rifiuto {fails}, ne restano {len(pending)}; silenzio per {SILENCE // 60} minuti")
            time.sleep(SILENCE)
    log(f"prezzi delle azioni: restano {len(pending)} simboli" + ("" if pending else ", completi"))


def clean_series(days: np.ndarray, close: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Drops the days of a round trip that no market makes: a fall of more than 80% (or a rise of
    more than five times) taken back within a week to less than a factor two from where it started."""
    keep = np.ones(len(close), bool)
    ratio = close[1:] / close[:-1]
    for i in np.flatnonzero((ratio < 0.2) | (ratio > 5.0)):
        for j in range(i + 2, min(i + 9, len(close))):
            if 0.5 < close[j] / close[i] < 2.0:
                keep[i + 1:j] = False
                break
    return days[keep], close[keep]


def series_of(symbol: str) -> tuple[np.ndarray, np.ndarray] | None:
    """Session days (days from 2008-01-01) and closes of a symbol of the study."""
    if symbol in TOKENS:
        p = prices._read("llama", "coingecko:" + TOKENS[symbol])
        dates, close = (p.dates, p.adj) if p else ([], [])
    else:
        body = read_json(spark_path(YAHOO_NAME.get(symbol, symbol.replace(".", "-"))), None) or {}
        dates, close = body.get("dates", []), body.get("close", [])
    lo, hi = TOKEN_FROM.get(symbol, "0000"), TOKEN_UNTIL.get(symbol, "9999")
    rows = [(date.fromisoformat(d).toordinal() - EPOCH, c) for d, c in zip(dates, close) if lo <= d <= hi and c and c > 0]
    if len(rows) < 30:
        return None
    return clean_series(np.asarray([r[0] for r in rows], np.int32), np.asarray([r[1] for r in rows], float))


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


def halves_gap(key: np.ndarray, days: np.ndarray, value: np.ndarray, need: int, gap: int, min_second: int,
               n_first: int | None = None) -> tuple[np.ndarray, np.ndarray]:
    """As halves(), but the forecasts of the second part made within `gap` days of the last forecast
    of the first are left out. With n_first: the first n_first rows against the next n_first that
    are far enough (authors without that many are left out)."""
    start = np.r_[0, np.flatnonzero(key[1:] != key[:-1]) + 1]
    count = np.diff(np.r_[start, len(key)])
    n1 = count // 2 if n_first is None else np.minimum(n_first, count)
    author = np.repeat(np.arange(len(start)), count)
    pos = np.arange(len(key)) - start[author]
    split = days[np.maximum(start + n1 - 1, start)]
    second = (count[author] >= need) & (pos >= n1[author]) & (days > split[author] + gap)
    if n_first is not None:
        seen = np.cumsum(second)
        before = np.r_[0, seen][start]                       # eligible rows before the author's first row
        second &= (seen - before[author]) <= n_first
        min_second = n_first
    cs = np.r_[0.0, np.cumsum(value)]
    m1 = (cs[start + n1] - cs[start]) / np.maximum(n1, 1)
    k2 = np.bincount(author[second], minlength=len(start))
    s2 = np.bincount(author[second], weights=value[second], minlength=len(start))
    ok = (count >= need) & (k2 >= min_second)
    return m1[ok], s2[ok] / k2[ok]


def kind_of(symbol: str) -> int:
    """1 shares and funds, 2 tokens, 3 benchmarks, futures, currencies and indices."""
    return 3 if symbol in NO_BENCH else 2 if symbol in TOKENS else 1


def outcome_tables(series: dict, have: list[str], n_days: int) -> tuple[dict, dict]:
    """For every symbol with prices (a row) and every calendar day (a column): the return of a
    forecast made that day and the same in excess of the benchmark, for every horizon; NaN where
    there is no outcome. A forecast is looked up here, on its own day or on a moved one."""
    ret = {h: np.full((len(have), n_days), np.nan, np.float32) for h in HORIZONS}
    exc = {h: np.full((len(have), n_days), np.nan, np.float32) for h in HORIZONS}
    made = np.arange(n_days)
    for k, s in enumerate(have):
        d, c = series[s]
        kind = kind_of(s)
        b = None if kind == 3 else series[BENCH_TOKENS if kind == 2 else BENCH_SHARES]
        e = np.minimum(np.searchsorted(d, made, side="right"), len(d) - 1)        # first session after the day of the message
        for h in HORIZONS:
            x = np.minimum(e + h, len(d) - 1)
            # the entry within 10 days of the message (otherwise the symbol was not trading) and a window as
            # long as its sessions can take (otherwise days are missing in the source: tokens trade every day)
            span = d[x] - d[e]
            ok = (np.searchsorted(d, made, side="right") + h < len(d)) & (d[e] - made <= 10)
            ok &= (span == h) if s in TOKENS else (span <= gap_days(h))
            r = np.full(n_days, np.nan, np.float32)
            r[ok] = c[x[ok]] / c[e[ok]] - 1
            ret[h][k] = r
            if b is None:
                exc[h][k] = r
            else:
                bd, bc = b
                i0 = np.searchsorted(bd, d[e], side="right") - 1
                i1 = np.searchsorted(bd, d[x], side="right") - 1
                okb = ok & (i0 >= 0) & (i1 > i0)
                rb = np.full(n_days, np.nan, np.float32)
                rb[okb] = bc[i1[okb]] / bc[i0[okb]] - 1
                exc[h][k] = r - rb
    return ret, exc


def placebo(u: np.ndarray, dd: np.ndarray, row: np.ndarray, sg: np.ndarray, ret: np.ndarray, exc: np.ndarray,
            rng: np.random.Generator, observed: dict, curve: list[dict] | None = None, gap: int = 0, runs: int | None = None) -> dict:
    """History moved in time: the forecasts of an author keep symbols, labels and distances in days,
    and move together by SHIFT_DAYS, forward or backward. `row` is the row of the symbol in the
    tables of the outcomes. With `curve` (the rows of the first N against the next N, with a pause of
    `gap` days) every row receives what the same measure gives on the moved histories."""
    start = np.r_[0, np.flatnonzero(u[1:] != u[:-1]) + 1]
    count = np.diff(np.r_[start, len(u)])
    keep = np.repeat(count >= N_MIN, count)
    u, dd, row, sg = u[keep], dd[keep], row[keep], sg[keep]
    start = np.r_[0, np.flatnonzero(u[1:] != u[:-1]) + 1]
    author = np.repeat(np.arange(len(start)), np.diff(np.r_[start, len(u)]))
    n_days = ret.shape[1]
    runs = runs or N_PLACEBO
    rho, lift, above, below, used = (np.full(runs, np.nan) for _ in range(5))
    by_n = {k["n"]: np.full(runs, np.nan) for k in curve or []}
    for i in range(runs):
        move = rng.integers(SHIFT_DAYS[0], SHIFT_DAYS[1] + 1, len(start)) * rng.choice((-1, 1), len(start))
        day = dd + move[author]
        inside = (day >= 0) & (day < n_days)
        day = np.where(inside, day, 0)
        e, r = exc[row, day], ret[row, day]
        ok = inside & np.isfinite(e) & (e != 0) & np.isfinite(r) & (r != 0)
        uu, dok = u[ok], day[ok]
        hp = (sg[ok] * e[ok] > 0).astype(float)
        used[i] = ok.mean()
        _, _, m1, _, m2 = halves(uu, hp, None, 2 * N_MIN)
        if len(m1) >= 50:
            rho[i] = spearman(m1, m2)
            lift[i] = m2[m1 >= np.quantile(m1, 1 - TOP_SHARE)].mean() - m2.mean()
        st = np.r_[0, np.flatnonzero(uu[1:] != uu[:-1]) + 1]
        cnt = np.diff(np.r_[st, len(uu)])
        nd = np.add.reduceat(np.r_[True, (uu[1:] != uu[:-1]) | (dok[1:] != dok[:-1])].astype(np.int64), st)
        rated = (cnt >= N_MIN) & (nd >= MIN_DAYS)
        z = ((np.add.reduceat(hp, st) - 0.5 * cnt) / np.sqrt(0.25 * cnt))[rated]
        above[i], below[i] = (z > 1.645).mean(), (z < -1.645).mean()
        for n, values in by_n.items():
            a1, a2 = halves_gap(uu, dok, hp, 2 * n, gap, n, n_first=n)
            if len(a1) >= 50:
                values[i] = spearman(a1, a2)
    for k in curve or []:
        v = by_n[k["n"]][np.isfinite(by_n[k["n"]])]
        if len(v) and k.get("rho") is not None:
            k.update(placebo_runs=int(len(v)), placebo_rho_mean=float(v.mean()), placebo_rho_p95=float(np.quantile(v, 0.95)),
                     placebo_p=float((np.sum(v >= k["rho"]) + 1) / (len(v) + 1)))
    done = np.isfinite(rho)
    if not done.any():
        return {"runs": 0}
    return {"runs": int(done.sum()), "shift_days": list(SHIFT_DAYS), "forecasts_kept": float(np.nanmean(used)),
            "rho_mean": float(rho[done].mean()), "rho_p95": float(np.quantile(rho[done], 0.95)),
            "rho_p": float((np.sum(rho[done] >= observed["rho"]) + 1) / (done.sum() + 1)),
            "lift_mean": float(lift[done].mean()), "lift_p95": float(np.quantile(lift[done], 0.95)),
            "lift_p": float((np.sum(lift[done] >= observed["lift"]) + 1) / (done.sum() + 1)),
            "above_coin": float(np.nanmean(above)), "below_coin": float(np.nanmean(below))}


def fit_weight(h1: np.ndarray, n1: np.ndarray, h2: np.ndarray, n2: np.ndarray, rng: np.random.Generator) -> dict:
    """How much a record is worth, in forecasts. The rate of an author after is predicted as the
    average after plus w times how far the author was from the average before, w = n / (n + k).
    k is chosen on half of the authors and judged on the other half, against the record taken at
    face value (k = 0) and against no record at all (everybody at the average). The halves are
    drawn N_SPLITS times: the weight is the median, the losses are means."""
    if len(n1) < 100:
        return {"authors": int(len(n1))}
    r1 = h1 / n1

    def predict(sel: np.ndarray, k: float) -> np.ndarray:
        m1, m2 = h1[sel].sum() / n1[sel].sum(), h2[sel].sum() / n2[sel].sum()
        return m2 + n1[sel] / (n1[sel] + k) * (r1[sel] - m1)

    ks = np.exp(np.linspace(math.log(2), math.log(50000), 140))
    fits, flats, shrunk, raw, mean = [], [], [], [], []
    for _ in range(N_SPLITS):
        side = rng.random(len(n1)) < 0.5
        loss = [logloss(predict(side, k), h2[side], n2[side]) for k in ks]
        best = int(np.argmin(loss))
        fits.append(float(ks[best]))
        # no information when the best weight predicts no better than no record at all (the loss is flat for large weights)
        flats.append(logloss(predict(side, math.inf), h2[side], n2[side]) - loss[best] < 2e-5)
        t = ~side
        shrunk.append(logloss(predict(t, fits[-1]), h2[t], n2[t]))
        raw.append(logloss(predict(t, 0.0), h2[t], n2[t]))
        mean.append(logloss(predict(t, math.inf), h2[t], n2[t]))
    k = float(np.median(fits))
    return {"authors": int(len(n1)), "splits": N_SPLITS, "strength": k, "strength_low": float(np.quantile(fits, 0.1)),
            "strength_high": float(np.quantile(fits, 0.9)), "no_information": bool(np.mean(flats) >= 0.5),
            "strength_moments": beta_prior(h1, n1)["strength"],
            "mean_first": float(h1.sum() / n1.sum()), "mean_second": float(h2.sum() / n2.sum()),
            "median_n": float(np.median(n1)), "weight_at_n_min": N_MIN / (N_MIN + k),
            "logloss_shrunk": float(np.mean(shrunk)), "logloss_raw": float(np.mean(raw)), "logloss_mean": float(np.mean(mean)),
            "logloss_coin": math.log(2)}


def author_traits(u: np.ndarray, dd: np.ndarray, sy: np.ndarray, sg: np.ndarray) -> tuple[np.ndarray, dict[str, np.ndarray]]:
    """Rows sorted by author and day. For every author with at least 2 * N_MIN rows, what the first
    half of the rows shows: share of bullish labels (bull), share of forecasts on the most named
    symbol (focus), share of forecasts with symbol and label of the one before (repeat), forecasts
    a day between the first and the last of that half (pace). Returns the authors kept (a mask on
    the authors in order) and their traits."""
    start = np.r_[0, np.flatnonzero(u[1:] != u[:-1]) + 1]
    count = np.diff(np.r_[start, len(u)])
    keep = count >= 2 * N_MIN
    n1 = np.maximum(count // 2, 1)
    first = (np.arange(len(u)) - np.repeat(start, count)) < np.repeat(count // 2, count)

    def total(v: np.ndarray) -> np.ndarray:
        return np.add.reduceat(np.where(first, v, False).astype(float), start)

    same = np.r_[False, (u[1:] == u[:-1]) & (sy[1:] == sy[:-1]) & (sg[1:] == sg[:-1])]
    span = dd[start + n1 - 1] - dd[start] + 1
    author = np.repeat(np.arange(len(start)), count)[first]
    symbol = sy[first]
    o = np.lexsort((symbol, author))
    author, symbol = author[o], symbol[o]
    run = np.r_[0, np.flatnonzero((author[1:] != author[:-1]) | (symbol[1:] != symbol[:-1])) + 1] if len(author) else np.zeros(0, int)
    most = np.zeros(len(start))
    if len(run):
        np.maximum.at(most, author[run], np.diff(np.r_[run, len(author)]))
    traits = {"bull": total(sg > 0) / n1, "focus": most / n1, "repeat": total(same) / n1, "pace": n1 / span}
    return keep, {k: v[keep] for k, v in traits.items()}


def association(x: np.ndarray, y: np.ndarray, rng: np.random.Generator) -> dict:
    """Rank correlation between a trait of the authors (first half) and what came after (second
    half), with the share of shuffles of the authors that give one at least as far from zero, and
    the mean of what came after for the fifth of the authors with the highest and with the lowest
    trait (with ties a group is larger than a fifth: its share of the authors is reported)."""
    ok = np.isfinite(x) & np.isfinite(y)
    x, y = x[ok], y[ok]
    if len(x) < 50 or np.all(x == x[0]):
        return {"authors": int(len(x))}
    rx, ry = rank(x), rank(y)
    rho = corr(rx, ry)
    perm = np.array([corr(rx, ry[rng.permutation(len(y))]) for _ in range(N_PERM)])
    high, low = x >= np.quantile(x, 1 - TOP_SHARE), x <= np.quantile(x, TOP_SHARE)
    return {"authors": int(len(x)), "rho": rho, "p": float((np.sum(np.abs(perm) >= abs(rho)) + 1) / (N_PERM + 1)),
            "high": float(y[high].mean()), "low": float(y[low].mean()), "all": float(y.mean()),
            "high_share": float(high.mean()), "low_share": float(low.mean())}


def by_sign(name: str, m: np.ndarray, side: float, hit: np.ndarray, raw: np.ndarray, e: np.ndarray, r: np.ndarray) -> dict:
    """Forecasts with one label: how often right, and what the label earned (in its own direction) and the symbol did."""
    if not m.any():
        return {"sign": name, "n": 0}
    # medians: a few tokens that lost everything or multiplied by thousands make any mean meaningless
    return {"sign": name, "n": int(m.sum()), "hit": float(hit[m].mean()), "hit_raw": float(raw[m].mean()),
            "median_excess": float(side * np.median(e[m])), "median_return": float(np.median(r[m]))}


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
    for s in uni:                                           # without its benchmark a symbol has no outcome
        b = None if kind_of(s) == 3 else BENCH_TOKENS if kind_of(s) == 2 else BENCH_SHARES
        if series[s] is not None and b and series.get(b) is None:
            series[s] = None
    have = [s for s in uni if series[s] is not None]
    index = {s: i for i, s in enumerate(vocab)}
    in_universe = np.isin(sym, [index[s] for s in uni if s in index])
    in_prices = np.isin(sym, [index[s] for s in have if s in index])
    coverage = {"symbols_total": len(vocab), "symbols_universe": len(uni), "symbols_with_prices": len(have),
                "forecasts": n_forecasts, "forecasts_universe": int(in_universe.sum()), "forecasts_with_prices": int(in_prices.sum())}
    log(f"copertura: {coverage}")

    # outcome of every forecast, for every horizon, looked up in the tables by symbol and day
    N = n_forecasts
    n_days = int(day.max()) + SHIFT_DAYS[1] + 2
    ret_t, exc_t = outcome_tables(series, have, n_days)
    row_of = np.full(len(vocab), -1, np.int32)
    kind = np.zeros(len(vocab), np.int8)
    for k, s in enumerate(have):
        if s in index:
            row_of[index[s]], kind[index[s]] = k, kind_of(s)
    row = row_of[sym]
    priced = row >= 0
    cls = kind[sym]
    ret = {h: np.full(N, np.nan, np.float32) for h in HORIZONS}
    exc = {h: np.full(N, np.nan, np.float32) for h in HORIZONS}
    for h in HORIZONS:
        ret[h][priced] = ret_t[h][row[priced], day[priced]]
        exc[h][priced] = exc_t[h][row[priced], day[priced]]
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
        if not ok.any():
            out["horizons"][str(h)] = {"forecasts": 0}
            continue
        hit = (sign * e_ > 0)[ok].astype(float)             # against the benchmark
        raw = (sign * r_ > 0)[ok].astype(float)             # plain direction
        u, dd, sg, sy, cl, yr, mo, rw = user[ok], day[ok], sign[ok], sym[ok], cls[ok], year[ok], month[ok], row[ok]
        # the same hit net of what the label alone earned that month on that kind of asset
        cell = (mo - mo.min()).astype(np.int64) * 8 + cl * 2 + (sg > 0)
        stance = hit - (np.bincount(cell, weights=hit) / np.maximum(np.bincount(cell), 1))[cell]
        res: dict = {"forecasts": int(ok.sum()), "authors": int(len(np.unique(u))),
                     "hit": float(hit.mean()), "hit_raw": float(raw.mean()),
                     "by_sign": [by_sign("rialzo", sg > 0, 1.0, hit, raw, e_[ok], r_[ok]), by_sign("ribasso", sg < 0, -1.0, hit, raw, e_[ok], r_[ok])],
                     "by_class": [{"class": name, "n": int((cl == k).sum()), "hit": float(hit[cl == k].mean()) if (cl == k).any() else None,
                                   "hit_raw": float(raw[cl == k].mean()) if (cl == k).any() else None}
                                  for k, name in ((1, "azioni e fondi"), (2, "token"), (3, "indici, future, valute e riferimenti"))],
                     "by_year": [{"year": int(y), "n": int((yr == y).sum()), "hit": float(hit[yr == y].mean()), "hit_raw": float(raw[yr == y].mean()),
                                  "bull_share": float((sg[yr == y] > 0).mean())} for y in np.unique(yr)]}
        # rows by author and time (the sort above is by author, symbol, day: sort again by author, day)
        o = np.lexsort((sy, dd, u))
        u, dd, hit_s, raw_s, sy_s, sg_s, rw_s, stance_s = u[o], dd[o], hit[o], raw[o], sy[o], sg[o], rw[o], stance[o]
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
        if rated.any():
            rate = hits_a[rated] / count[rated]
            res["rated_hit_quantiles"] = {q: float(np.quantile(rate, float(q))) for q in ("0.05", "0.25", "0.5", "0.75", "0.95")}
            # share of rated authors whose record is further from a coin than a coin gets one time in twenty, on each side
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
        # how many forecasts before a record says something: first N against the next N, after the pause
        curve = []
        for n in N_CURVE:
            a1, a2 = halves_gap(u, dd, hit_s, 2 * n, gap_days(h), n, n_first=n)
            p = persistence(a1, a2, rng)
            p["n"] = n
            curve.append(p)
        res["curve"] = curve
        if res["persistence"].get("rho") is not None:
            res["placebo"] = placebo(u, dd, rw_s, sg_s, ret_t[h], exc_t[h], rng, res["persistence"],
                                     curve if h == MAIN_H else None, gap_days(h), N_PLACEBO_MAIN if h == MAIN_H else N_PLACEBO)

        # which traits of the first half tell who is right more often in the second (main horizon): against the
        # benchmark, and net of what the label alone earned that month
        if h == MAIN_H and res["persistence"].get("rho") is not None:
            _, tr = author_traits(u, dd, sy_s, sg_s)
            res["traits"] = [{"trait": name, **association(x, m2, rng), "net": association(x, s2, rng)}
                             for name, x in (("record", m1), *tr.items())]

        # prior for the scoreboard and its check on the second half
        _, n1, m1, n2, m2 = halves(u, hit_s, None, 2 * N_MIN)
        res["weight"] = fit_weight(np.rint(m1 * n1), n1, np.rint(m2 * n2), n2, rng)
        _, _, q1, _, q2 = halves(u, raw_s, None, 2 * N_MIN)
        res["weight_raw"] = fit_weight(np.rint(q1 * n1), n1, np.rint(q2 * n2), n2, rng)
        out["horizons"][str(h)] = res
        del u, dd, hit_s, raw_s, sy_s, sg_s, rw_s, stance_s, crowd, others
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
