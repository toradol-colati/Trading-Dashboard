"""Coordinated pumps (SMWA 3): the footprint a pump leaves in the minute prices, the clock of a
Telegram group, the grouping of the announcements into events, the registry kept in the package.

A pump is announced with the name of the coin at the moment it starts: within the same minutes
the price jumps and the volume is a multiple of the usual one. Two numbers describe it, for a
minute m:

    jump    highest price of the WINDOW minutes from m, against the open LEAD minutes before m
    volume  quote volume of the same minutes, against the mean volume of WINDOW minutes over
            the day that ends BASE_TO minutes before m (the hour before is left out: whoever
            organises the pump buys there)

The same two numbers, with the same code, are used to find the clock of a group, to check the
announcements against the prices and to look for the same footprint in the days just past.
"""
from __future__ import annotations

import csv
from datetime import datetime
from typing import Iterable

import numpy as np

from . import config
from .util import UTC

WINDOW = 5                       # minutes of the jump
LEAD = 2                         # the reference price is the open two minutes before
BASE_FROM, BASE_TO = 25 * 60, 60  # usual volume: from 25 hours to 1 hour before, in minutes
MIN_BASE_COVER = 0.8             # share of those minutes that must be there
VOLUME_CAP = 1e6                 # a volume against a day without trades
HOURS = range(-14, 15)           # clocks tried for a group: UTC-14 ... UTC+14
EVENT_GAP = 600                  # seconds: announcements of the same pair this close are one pump
ROUND = (59, 0, 1, 29, 30, 31)   # minutes of the hour around the hour and the half hour
BACK_MIN = 0.5                   # sign: at least half of the jump given back within the hour
RUNUP_MIN = 0.02                 # sign: the price had already risen 2% in the hour before
DATA = config.APP / "xn" / "data"


# ------------------------------------------------------------------------------------------
# minute prices on a continuous grid
# ------------------------------------------------------------------------------------------
class Minutes:
    """Minute rows of a pair between two times (seconds, multiples of 60), missing minutes included."""

    def __init__(self, rows: Iterable[tuple], start: int, end: int):
        if start % 60 or end % 60 or end <= start:
            raise ValueError("intervallo non allineato al minuto")
        n = (end - start) // 60
        self.start, self.end = start, end
        self.open = np.full(n, np.nan)
        self.high = np.full(n, np.nan)
        self.low = np.full(n, np.nan)
        self.close = np.full(n, np.nan)
        self.volume = np.zeros(n)                      # quote volume; 0 where the minute is missing
        self.have = np.zeros(n, dtype=bool)
        for r in rows:
            i = (r[0] - start) // 60
            if 0 <= i < n and r[1] > 0:
                self.open[i], self.high[i], self.low[i], self.close[i] = r[1], r[2], r[3], r[4]
                self.volume[i] = r[6]
                self.have[i] = True
        self._foot: tuple[np.ndarray, np.ndarray] | None = None

    def __len__(self) -> int:
        return len(self.volume)

    def index(self, t: float) -> int:
        """Position of the minute that contains t (it may fall outside the grid)."""
        return (int(t) // 60 * 60 - self.start) // 60

    def time(self, i: int) -> int:
        return self.start + 60 * int(i)

    def footprint(self) -> tuple[np.ndarray, np.ndarray]:
        """(jump, volume) for every minute; NaN where the data do not allow the measure."""
        if self._foot is not None:
            return self._foot
        n = len(self)
        jump = np.full(n, np.nan)
        mult = np.full(n, np.nan)
        if n >= BASE_FROM + WINDOW:
            cs = np.concatenate(([0.0], np.cumsum(self.volume)))
            ch = np.concatenate(([0], np.cumsum(self.have)))
            m = np.arange(BASE_FROM, n - WINDOW + 1)
            v = cs[m + WINDOW] - cs[m]
            base = (cs[m - BASE_TO] - cs[m - BASE_FROM]) / ((BASE_FROM - BASE_TO) / WINDOW)
            cover = (ch[m - BASE_TO] - ch[m - BASE_FROM]) / (BASE_FROM - BASE_TO)
            whole = (ch[m + WINDOW] - ch[m]) == WINDOW
            ref = self.open[m - LEAD]
            ok = whole & self.have[m - LEAD] & (cover >= MIN_BASE_COVER)
            top = np.lib.stride_tricks.sliding_window_view(np.nan_to_num(self.high, nan=0.0), WINDOW).max(axis=1)[m]
            with np.errstate(divide="ignore", invalid="ignore"):
                j = top / ref - 1
                x = np.where(base > 0, v / base, np.where(v > 0, VOLUME_CAP, 0.0))
            jump[m] = np.where(ok, j, np.nan)
            mult[m] = np.where(ok, np.minimum(x, VOLUME_CAP), np.nan)
        self._foot = (jump, mult)
        return self._foot

    def at(self, t: float) -> tuple[float, float] | None:
        """(jump, volume) at the minute that contains t, or None when it cannot be measured."""
        i = self.index(t)
        if not 0 <= i < len(self):
            return None
        jump, mult = self.footprint()
        return None if np.isnan(jump[i]) or np.isnan(mult[i]) else (float(jump[i]), float(mult[i]))

    def ret(self, t: float, a: int, b: int) -> float | None:
        """Close of the minute `b` minutes after the one of t against the close `a` minutes after it
        (negative numbers: before). None when one of the two minutes is missing."""
        i = self.index(t)
        if not (0 <= i + a < len(self) and 0 <= i + b < len(self)) or not (self.have[i + a] and self.have[i + b]):
            return None
        return float(self.close[i + b] / self.close[i + a] - 1)

    def peak(self, t: float, within: int = 60) -> tuple[float, int] | None:
        """Highest price of the `within` minutes from the minute of t against the open LEAD minutes
        before, and the minutes it takes to get there."""
        i = self.index(t)
        if i - LEAD < 0 or i + within > len(self) or not self.have[i - LEAD]:
            return None
        seg = self.high[i:i + within]
        if not np.isfinite(seg).any():
            return None
        k = int(np.nanargmax(seg))
        return float(seg[k] / self.open[i - LEAD] - 1), k


def episodes(m: Minutes, jump_min: float, volume_min: float, first: int = 0, merge: int = 60) -> list[dict]:
    """Minutes where both numbers pass their thresholds, from position `first`; the ones closer than
    `merge` minutes are one episode. Each:
      time, end   first and last minute that pass
      spike       minute with the highest volume, the one taken as the start of the push
      jump, volume  the two numbers at the strongest minute
      back        share of the jump given back within the hour after the top
      runup       return of the hour that ends LEAD minutes before the first minute (None without prices)
      round       the spike is within a minute of the hour or of the half hour"""
    jump, mult = m.footprint()
    with np.errstate(invalid="ignore"):
        hits = np.flatnonzero((jump >= jump_min) & (mult >= volume_min))
    hits = hits[hits >= first]
    out: list[dict] = []
    group: list[int] = []

    def close_group() -> None:
        if not group:
            return
        best = max(group, key=lambda i: (jump[i], -i))
        start, last = group[0], group[-1]
        ref = m.open[start - LEAD]
        seg_hi = m.high[start:min(len(m), start + merge + 60)]
        back = None
        if np.isfinite(seg_hi).any() and ref > 0:
            k = int(np.nanargmax(seg_hi))
            top = seg_hi[k]
            later = m.close[start + k:min(len(m), start + k + 60)]
            later = later[np.isfinite(later)]
            if top > ref and len(later):
                back = float((top - later.min()) / (top - ref))
        spike = start + int(np.argmax(m.volume[start:min(len(m), last + WINDOW)]))
        a, b = start - LEAD - 60, start - LEAD
        runup = float(m.close[b] / m.close[a] - 1) if a >= 0 and m.have[a] and m.have[b] else None
        out.append({"time": m.time(start), "end": m.time(last), "spike": m.time(spike), "jump": float(jump[best]),
                    "volume": float(mult[best]), "back": back, "runup": runup, "round": (m.time(spike) // 60) % 60 in ROUND})

    for i in hits:
        if group and i - group[-1] > merge:
            close_group()
            group = []
        group.append(int(i))
    close_group()
    return out


def signs(e: dict) -> dict:
    """The three signs read on an episode (None: not measurable)."""
    return {"round": bool(e["round"]),
            "back": None if e["back"] is None else bool(e["back"] >= BACK_MIN),
            "runup": None if e["runup"] is None else bool(e["runup"] >= RUNUP_MIN)}


# ------------------------------------------------------------------------------------------
# the clock of a group
# ------------------------------------------------------------------------------------------
def vote(m: Minutes, naive: float) -> tuple[int, float, float] | None:
    """Reads a time written without its zone as if it were UTC, and looks at which whole-hour shift
    the volume of the pair is highest: (hours, volume against the second best shift, jump there).
    hours = +2 means that the clock was two hours ahead of UTC."""
    best: list[tuple[float, int, float]] = []
    for h in HOURS:
        i = m.index(naive - 3600 * h)
        if i - LEAD < 0 or i + WINDOW > len(m) or not m.have[i - LEAD:i + WINDOW].all():
            continue
        v = float(m.volume[i:i + WINDOW].sum())
        j = float(np.max(m.high[i:i + WINDOW]) / m.open[i - LEAD] - 1)
        best.append((v, h, j))
    if len(best) < 20:
        return None
    best.sort(key=lambda x: (-x[0], abs(x[1])))
    (v1, h1, j1), (v2, _, _) = best[0], best[1]
    if v1 <= 0:
        return None
    return h1, (v1 / v2 if v2 > 0 else VOLUME_CAP), j1


CLEAR_RATIO, CLEAR_JUMP = 2.0, 0.05     # a vote counts when the volume is twice the second best and the price rose 5%
MIN_VOTES, MIN_AGREE = 3, 0.8           # a clock needs three votes, four out of five on the same hour


def clear(v: tuple[int, float, float] | None) -> bool:
    return v is not None and v[1] >= CLEAR_RATIO and v[2] >= CLEAR_JUMP


def _mode(votes: list[int]) -> int | None:
    if len(votes) < MIN_VOTES:
        return None
    counts: dict[int, int] = {}
    for h in votes:
        counts[h] = counts.get(h, 0) + 1
    h, n = max(counts.items(), key=lambda kv: (kv[1], -abs(kv[0])))
    return h if n / len(votes) >= MIN_AGREE else None


def clock(votes: list[tuple[int, int]], year: int) -> int | None:
    """Hours ahead of UTC of the clock of a group in a year, from its clear votes [(year, hours)]:
    the year itself, else the nearest year with a clock (the earlier of two), else all years together."""
    by_year: dict[int, list[int]] = {}
    for y, h in votes:
        by_year.setdefault(y, []).append(h)
    known = {y: _mode(v) for y, v in by_year.items()}
    known = {y: h for y, h in known.items() if h is not None}
    if year in known:
        return known[year]
    if known:
        return known[min(known, key=lambda y: (abs(y - year), y))]
    return _mode([h for _, h in votes])


# ------------------------------------------------------------------------------------------
# announcements into events
# ------------------------------------------------------------------------------------------
def naive_ts(text: str) -> float:
    """A time written without its zone, read as if it were UTC."""
    return datetime.fromisoformat(text.strip()).replace(tzinfo=UTC).timestamp()


def events(rows: list[dict]) -> list[dict]:
    """Announcements of the same pair on the same exchange closer than EVENT_GAP are one pump.
    rows: {group, time (UTC seconds), exchange, pair, flags, id (optional)}; rows without a time are kept
    apart by the caller. Each event: {time, last, exchange, pair, groups (sorted), flags (sorted), rows,
    ids (of the rows), first (group -> time of its first announcement)}."""
    out: list[dict] = []
    for r in sorted(rows, key=lambda r: (r["exchange"], r["pair"], r["time"], r["group"])):
        e = out[-1] if out else None
        if e and e["exchange"] == r["exchange"] and e["pair"] == r["pair"] and r["time"] - e["last"] <= EVENT_GAP:
            e["last"] = r["time"]
            e["flags"] |= set(r.get("flags") or ())
            e["rows"] += 1
        else:
            e = {"time": r["time"], "last": r["time"], "exchange": r["exchange"], "pair": r["pair"],
                 "flags": set(r.get("flags") or ()), "rows": 1, "ids": [], "first": {}}
            out.append(e)
        e["first"].setdefault(r["group"], r["time"])
        if r.get("id") is not None:
            e["ids"].append(r["id"])
    for e in out:
        e["groups"] = sorted(e["first"])
        e["flags"] = sorted(e["flags"])
    out.sort(key=lambda e: (e["time"], e["exchange"], e["pair"]))
    return out


# ------------------------------------------------------------------------------------------
# registry in the package (written by tools/smwa3_build.py)
# ------------------------------------------------------------------------------------------
def _table(name: str) -> list[dict]:
    path = DATA / name
    if not path.exists():
        return []
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def registry() -> list[dict]:
    """Announced pumps: time (UTC, ISO; empty hour when the clock of the group is not known), day,
    exchange, base, quote, groups (list), flags (list), and for the Binance ones with minute prices
    jump, volume, shown (1 when both pass the thresholds of the check); unchecked says why the others
    have no numbers (exchange, futures, clock, prices)."""
    out = []
    for r in _table("smwa3_pumps.csv"):
        r["groups"] = [g for g in r["groups"].split(";") if g]
        r["flags"] = [g for g in r["flags"].split(";") if g]
        for k in ("jump", "volume", "peak", "peak_minutes", "after_30"):
            r[k] = float(r[k]) if r.get(k) not in (None, "") else None
        r["shown"] = {"1": True, "0": False}.get(r.get("shown", ""))
        out.append(r)
    return out


def bounties() -> list[dict]:
    """Paid promotion campaigns on BitcoinTalk: thread, start, end, tokens (list), categories, replies,
    views, registered, reports, reward."""
    out = []
    for r in _table("smwa3_bounties.csv"):
        r["tokens"] = [t for t in r["tokens"].split(";") if t]
        for k in ("replies", "views", "registered", "reports"):
            r[k] = int(r[k]) if r.get(k) not in (None, "") else None
        out.append(r)
    return out


def token_key(text: str) -> str:
    """Symbol or name as it is compared: upper case, letters and digits only."""
    return "".join(ch for ch in str(text).upper() if ch.isalnum())
