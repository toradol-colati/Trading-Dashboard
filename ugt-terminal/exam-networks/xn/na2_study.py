"""NA 2 - when a company moves a lot, do the companies linked to it follow?

Design, fixed on 24 December 2026 before any price was read (the place where this was written cannot
reach a source of share prices: the first numbers are the ones computed on the server).

Question. The tab Notizie shows, for a news on A, the companies that a report ties to A. That is of use
only if what happens to A says something about them. The test: on the days when A moves much more than
usual, do its customers, its suppliers and its competitors move the same way, that day and the session
after, more than companies that no report ties to A?

Data. Daily closes of the last two years of the companies of the list traded in the United States, shares
and depositary receipts. The codes of Borsa Italiana are left out (MILAN): Milan closes four and a half
hours before New York, and a share that reacts the morning after to what New York did in the evening
would look like a company that follows with a day of delay. Closes are adjusted for splits and not for
dividends. A company is in the panel when it has a close on at least 90% of the days and its price
changed on at least 90% of them: a receipt that trades a few times a month says nothing day by day.
A close that doubles or loses more than 60% in one session is taken as a split not yet adjusted, and
that return is left out.

Measures.
  return      r = close / close of the session before - 1
  excess      e = r - mean of r over the panel that day: what the whole market did is not a news on A
  event       a day when |e| of A is at least 3 standard deviations of the e of A over the two years;
              its sign is the sign of e
  response    of a linked company B at horizon h (0: the same day; 1: the session after): e of B on that
              day times the sign of the event, positive when B moves as A did
  statistic   the mean response over all the pairs (event of A, company linked to A), separately for what
              B is for A (customer, supplier, competitor) and for the two horizons

Comparison. Each pair is redone 1,000 times with a company drawn at random in place of B, on the same
event and the same day:
  any company   one of the panel that no report ties to A: do the linked companies move with A more than
                the others?
  same sector   one of the sector of B (major group of its SIC code) that no report ties to A: is it the
                link, or only being in the same business? Only for the B with a sector and at least three
                companies to draw from.
A row (kind, horizon, comparison) passes when the mean response is farther from the mean of the draws
than all of them but a share 0.05 / 12 (both sides; the twelve rows are read together). A row with fewer
than 30 pairs is not judged.

What this cannot say. The links are the ones of the reports read today, applied to the two years before:
a link born or ended in between counts all the same. A large move stands for "a news on A": most large
moves of a share are results and forecasts, not all. The same day says that two companies move together,
not who moved first. An ex-dividend day is a small move against the threshold.
"""
from __future__ import annotations

import math

import numpy as np

from .na2 import KINDS
from .util import il_pct

THRESHOLD = 3.0               # standard deviations of the excess return that make a day an event
RUNS = 1000                   # random draws for each comparison
ALPHA = 0.05
SEED = 1
HORIZONS = (0, 1)
NULLS = ("any", "sector")
MIN_HAVE = 0.9                # share of the days with a close
MIN_MOVING = 0.9              # share of the sessions in which the price changed
JUMP_UP, JUMP_DOWN = 1.0, -0.6
MIN_PAIRS = 30                # below this a row is not judged
MIN_PEERS = 3                 # companies of the sector to draw from
MIN_COMPANIES = 50            # below these there is no panel to speak of
MIN_DAYS = 250
# Codes of Borsa Italiana among the companies UGT recognises: not in the panel (see above), and the same
# letters on a United States exchange are another company (G is Genpact).
MILAN = frozenset({"BAMI", "BMPS", "ENEL", "ENI", "G", "ISP", "LDO", "PRY", "PST", "TIT", "UCG"})


def panel(closes: dict[str, dict[str, float]]) -> tuple[list[str], list[str], np.ndarray, dict[str, str]]:
    """closes: company -> {day: close}. Returns the days of the returns, the companies kept, their excess
    returns (days x companies, NaN where a return is missing) and why each of the others was left out."""
    seen: dict[str, int] = {}
    for series in closes.values():
        for d in series:
            seen[d] = seen.get(d, 0) + 1
    most = max(seen.values(), default=0)
    days = sorted(d for d, n in seen.items() if 2 * n >= most)       # a day on which half of the market was closed is not a session
    names = sorted(closes)
    if len(days) < 2 or not names:
        return [], [], np.empty((0, 0)), {t: "nessun prezzo" for t in names}
    c = np.array([[closes[t].get(d, math.nan) for t in names] for d in days], dtype=float)
    c[~(c > 0)] = math.nan
    with np.errstate(invalid="ignore", divide="ignore"):
        r = c[1:] / c[:-1] - 1
    r[(r > JUMP_UP) | (r < JUMP_DOWN)] = math.nan
    keep, left = [], {}
    for j, t in enumerate(names):
        have = float(np.isfinite(c[:, j]).mean())
        valid = np.isfinite(r[:, j])
        moving = float((r[valid, j] != 0).mean()) if valid.sum() >= 2 else 0.0
        if have < MIN_HAVE:
            left[t] = f"prezzo {il_pct(have, 0, 'in')} dei giorni"
        elif moving < MIN_MOVING:
            left[t] = f"prezzo fermo {il_pct(1 - moving, 0, 'in')} delle sedute"
        else:
            keep.append(j)
    r = r[:, keep]
    if not keep:
        return days[1:], [], np.empty((len(days) - 1, 0)), left
    valid = np.isfinite(r)
    n = valid.sum(axis=1, keepdims=True)
    market = np.where(valid, r, 0.0).sum(axis=1, keepdims=True) / np.where(n > 0, n, 1)
    return days[1:], [names[j] for j in keep], r - market, left


def events(e: np.ndarray, threshold: float = THRESHOLD) -> list[tuple[int, int, int]]:
    """(company, day, sign) of every day when a company moves at least `threshold` of its own standard
    deviations, in order of company and day."""
    if not e.size:
        return []
    valid = np.isfinite(e)
    n = valid.sum(axis=0)
    filled = np.where(valid, e, 0.0)
    mean = filled.sum(axis=0) / np.where(n > 0, n, 1)
    sd = np.sqrt((np.where(valid, e - mean, 0.0) ** 2).sum(axis=0) / np.where(n > 0, n, 1))
    big = valid & (n >= 2) & (sd > 0) & (np.abs(filled) >= threshold * sd)
    days, cols = np.nonzero(big)
    order = np.lexsort((days, cols))
    return [(int(cols[i]), int(days[i]), 1 if e[days[i], cols[i]] > 0 else -1) for i in order]


def study(e: np.ndarray, tickers: list[str], partners: dict[str, dict[str, list[str]]], sector: dict[str, str], *,
          threshold: float = THRESHOLD, runs: int = RUNS, alpha: float = ALPHA, seed: int = SEED) -> dict:
    """e: excess returns, days x companies; partners: company -> linked company -> what the linked one is
    for it (kinds); sector: company -> code of its sector. Returns the rows of the table and the counts."""
    col = {t: j for j, t in enumerate(tickers)}
    n_days, n = e.shape if e.size else (0, 0)
    found = events(e, threshold)
    linked = {col[a]: {col[b] for b in others if b in col} for a, others in partners.items() if a in col}
    role = {(col[a], col[b]): set(kinds) for a, others in partners.items() if a in col for b, kinds in others.items() if b in col and b != a}
    by_sector: dict[str, list[int]] = {}
    for t, j in col.items():
        if sector.get(t):
            by_sector.setdefault(sector[t], []).append(j)
    pool_any: dict[int, np.ndarray] = {}
    pool_sector: dict[tuple[int, str], np.ndarray] = {}

    def pool(null: str, a: int, b: int) -> np.ndarray:
        """The companies that can stand in place of b for an event of a."""
        if null == "any":
            if a not in pool_any:
                out = linked.get(a, set()) | {a}
                pool_any[a] = np.array([j for j in range(n) if j not in out], dtype=int)
            return pool_any[a]
        s = sector.get(tickers[b])
        if not s:
            return np.empty(0, dtype=int)
        if (a, s) not in pool_sector:
            out = linked.get(a, set()) | {a}
            pool_sector[(a, s)] = np.array([j for j in by_sector.get(s, []) if j not in out], dtype=int)
        return pool_sector[(a, s)]                       # b is linked to a: it is never in its own pool

    rng = np.random.default_rng(seed)
    judged = len(KINDS) * len(HORIZONS) * len(NULLS)
    rows = []
    for kind in KINDS:
        for lag in HORIZONS:
            pairs = [(a, t, g, b) for a, t, g in found if t + lag < n_days for b in sorted(linked.get(a, ())) if kind in role.get((a, b), ())]
            for null in NULLS:
                total, count = np.zeros(runs), np.zeros(runs)
                seen = []
                for a, t, g, b in pairs:
                    x = g * e[t + lag, b]
                    p = pool(null, a, b)
                    if not math.isfinite(x) or len(p) < (MIN_PEERS if null == "sector" else 1):
                        continue
                    seen.append(x)
                    drawn = g * e[t + lag, p[rng.integers(0, len(p), runs)]]
                    ok = np.isfinite(drawn)
                    total += np.where(ok, drawn, 0.0)
                    count += ok
                row = {"kind": kind, "lag": lag, "null": null, "pairs": len(seen), "mean": float(np.mean(seen)) if seen else None,
                       "null_mean": None, "null_sd": None, "z": None, "p": None, "pass": None}
                if len(seen) >= MIN_PAIRS and (count > 0).all():
                    means = total / count
                    centre, spread = float(means.mean()), float(means.std(ddof=1))
                    far = abs(row["mean"] - centre)
                    row.update({"null_mean": centre, "null_sd": spread, "z": (row["mean"] - centre) / spread if spread > 0 else None,
                                "p": float((1 + (np.abs(means - centre) >= far).sum()) / (runs + 1))})
                    row["pass"] = bool(row["p"] < alpha / judged)
                rows.append(row)
    return {"rows": rows, "events": len(found), "companies": n, "days": n_days,
            "params": {"threshold": threshold, "runs": runs, "alpha": alpha, "rows": judged, "min_pairs": MIN_PAIRS}}
