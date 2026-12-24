#!/usr/bin/env python3
"""SMWA 3: the registry of the announced pumps, and what the minute prices say about them.

Computed once, away from the UGT server. What goes to the repository are two tables of the package
(xn/data/smwa3_pumps.csv, xn/data/smwa3_bounties.csv) and the summary results/smwa3/study.json; no text
of any message and no name of any person is read into them.

    python3 tools/smwa3_build.py rows        # labelled announcements of PumpSense (43 Telegram groups)
    python3 tools/smwa3_build.py minutes     # minute prices of Binance around each announcement and on control days
    python3 tools/smwa3_build.py registry    # clocks of the groups, pumps, check against the prices, calibration
    python3 tools/smwa3_build.py sizes       # how much the pumped pairs trade, against all the BTC pairs of Binance
    python3 tools/smwa3_build.py network     # who announces with whom (r/smwa3_groups.R)
    python3 tools/smwa3_build.py bounties    # paid promotion campaigns on BitcoinTalk

Sources (full references and licences in xn/data/SOURCES.md). PumpSense (Mahrous and Di Pietro, IEEE
ICBC 2026; Zenodo 10.5281/zenodo.19616802, MIT licence): messages of 43 Telegram groups, 2017-2023, each
labelled by the authors as a pump announcement or not, with exchange and pair. Campaigns on BitcoinTalk
(Zilius, Spiliotopoulos, van Moorsel, ICWSM 2023; Zenodo 10.5281/zenodo.7813450, CC BY 4.0). Both
archives are read through byte ranges: only the tables needed are downloaded (11 MB of 1.9 GB, 49 MB of
7.5 GB). Minute prices: public archive of Binance.

The time of a message is written without its zone, and it is not UTC: it is the clock of whoever
exported the group, a whole number of hours away. Before anything else the clock of each group is found
from the prices (xn/pumps.py, vote and clock), and only then announcements are grouped into pumps.

Design of the check, fixed before computing it (constants below).
  * Events: pumps announced on Binance, spot, with a clock for at least one of the groups and minute
    prices that allow the measure.
  * The clock used for an announcement is found without the announcements of the same pair within a
    day: the price of a pump never decides its own hour.
  * Two numbers at the announced minute (xn/pumps.py): jump of the price and multiple of the volume.
  * Yardstick: the same two numbers for the same pair at the announced minute moved by 3 to 12 hours,
    before and after (20 moved times a pump). A pump "shows" when both numbers are above the 99th
    percentile of the moved times. Success, as in the plan: at least 8 pumps out of 10 show.
  * What a buyer gets: for the pumps that show, the run-up of the hour before, the top of the hour
    after, and the return of who buys at the close of the announcement minute or one minute later.
  * The same footprint in ordinary days: the day of each pump and four control days of the same pair
    (7, 14, 21 and 28 days before, dropped when another registered pump of the pair is within a day)
    are scanned on a grid of thresholds. Chosen: the highest share of pumps found among the cells with
    at most one false episode every 100 control days of a pair; among equals the lowest thresholds.
    The choice is made on the pumps before 2021 and checked on the later ones. A pump is found when
    its announced minute falls inside an episode (ten minutes of slack on each side).
  * Signs read on an episode, each with the share of pump episodes and of control episodes that show
    it: the push starts within a minute of the hour or of the half hour; at least half of the jump is
    given back within the hour; the price had already risen 2% in the hour before.
  * Size of the pair: median daily volume in dollars over the calendar month before the pump. "Small"
    is under the 90th percentile of the pairs pumped before 2021; checked on the later pumps, and
    against all the BTC-quoted pairs of Binance in the same months (the false alarms of this sign).
"""
from __future__ import annotations

import argparse
import csv
import io
import sys
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from xn import binance, config, pumps  # noqa: E402
from xn.http import HttpError  # noqa: E402
from xn.util import iso, log, now, read_json, write_json  # noqa: E402

PUMPSENSE = "https://zenodo.org/api/records/19616802/files/AhmedMahrous00/icbc_2026_reproducibility-v1.1.zip/content"
BOUNTIES = "https://zenodo.org/api/records/7813450/files/Bitcointalk%20Bounties(Altcoins)%20Dataset.zip/content"
UTC = timezone.utc
CONTROL_DAYS = (7, 14, 21, 28)
MOVED_HOURS = tuple(h for h in range(-12, 13) if abs(h) >= 3)
PERCENTILE = 99.0
GRID_JUMP = (0.05, 0.10, 0.15, 0.20, 0.30)
GRID_VOLUME = (10.0, 20.0, 50.0, 100.0, 200.0)
MAX_FALSE = 0.01                   # false episodes per control day of a pair
NEAR = 10                          # minutes around the announcement within which an episode is the pump
AROUND = 12 * 60                   # minutes before and after in which a pump that does not show is looked for
SPLIT = "2021-01-01"               # thresholds chosen before, checked after
WORKERS = 4

# notes of the authors of PumpSense, brought to a few flags; the others are dropped
NOTE_FLAGS = (("cancel", "cancelled"), ("postpon", "cancelled"), ("futures", "futures"), ("vip", "early"), ("early", "early"),
              ("pre-pump", "early"), ("late", "late"), ("delay", "late"), ("wrong time", "late"),
              ("not pump", "not_pump"), ("buy & hold", "not_pump"), ("buy&hold", "not_pump"))


def work() -> Path:
    return config.work("smwa3")


# ------------------------------------------------------------------------------------------
# a zip on a web server, read through byte ranges
# ------------------------------------------------------------------------------------------
class WebFile(io.RawIOBase):
    """A file on a server that answers byte ranges, as a seekable file: zipfile then reads the
    directory at the end and only the members asked for."""

    def __init__(self, url: str, block: int = 4 << 20):
        self.url, self.block, self.pos = url, block, 0
        head = fetch_range(url, 0, 0)
        self.size = head[1]
        self.blocks: dict[int, bytes] = {}
        self.requests = 1

    def seekable(self) -> bool:
        return True

    def readable(self) -> bool:
        return True

    def tell(self) -> int:
        return self.pos

    def seek(self, offset: int, whence: int = 0) -> int:
        self.pos = offset if whence == 0 else self.pos + offset if whence == 1 else self.size + offset
        return self.pos

    def read(self, n: int = -1) -> bytes:
        if n is None or n < 0:
            n = self.size - self.pos
        out = bytearray()
        while n > 0 and self.pos < self.size:
            i, off = divmod(self.pos, self.block)
            if i not in self.blocks:
                if len(self.blocks) > 8:
                    self.blocks.pop(next(iter(self.blocks)))
                self.blocks[i] = fetch_range(self.url, i * self.block, min(self.size, (i + 1) * self.block) - 1)[0]
                self.requests += 1
            piece = self.blocks[i][off:off + n]
            if not piece:
                break
            out += piece
            self.pos += len(piece)
            n -= len(piece)
        return bytes(out)

    def readinto(self, b) -> int:
        data = self.read(len(b))
        b[:len(data)] = data
        return len(data)


def fetch_range(url: str, first: int, last: int) -> tuple[bytes, int]:
    """Bytes first..last of a file and its whole size."""
    import urllib.request
    req = urllib.request.Request(url, headers={"Range": f"bytes={first}-{last}", "User-Agent": config.USER_AGENT})
    for attempt in range(5):
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                if r.status != 206:
                    raise SystemExit(f"il server non accetta richieste parziali ({r.status}): {url}")
                return r.read(), int(r.headers["Content-Range"].rsplit("/", 1)[1])
        except OSError as e:
            if attempt == 4:
                raise SystemExit(f"archivio non raggiungibile: {e}")
            time.sleep(5 * (attempt + 1))
    raise AssertionError


def open_zip(source: str, block: int = 1 << 20) -> zipfile.ZipFile:
    """A zip on disk, or on a server through byte ranges (block: bytes asked at a time)."""
    if source.startswith("https://"):
        return zipfile.ZipFile(io.BufferedReader(WebFile(source, block), 1 << 16))
    return zipfile.ZipFile(source)


# ------------------------------------------------------------------------------------------
# rows: the labelled announcements
# ------------------------------------------------------------------------------------------
def flags_of(note: str) -> list[str]:
    note = note.strip().lower()
    return sorted({flag for key, flag in NOTE_FLAGS if key in note})


ACCOUNT = ("BTC", "ETH", "USDT", "USDC", "BUSD", "BNB", "USD")        # what a pumped coin is paid with


def coin_of(label: str) -> tuple[str, str]:
    """Base and quote of a label such as "bnt/btc". A label written the other way round ("btc/erc") is turned;
    a label that names only what coins are paid with ("usdt/btc") has no coin. Added after the first run,
    reading the page of BTC: the two labels concerned are not on Binance, so the check does not change."""
    base, _, quote = label.strip().lower().partition("/")
    base, quote = pumps.token_key(base), pumps.token_key(quote)
    if base in ACCOUNT:
        return (quote, base) if quote and quote not in ACCOUNT else ("", "")
    return base, quote


def read_rows(z: zipfile.ZipFile) -> tuple[list[dict], list[dict]]:
    """Announcements labelled as pumps and one line of description per group. The text of the messages
    is in the same files: it is skipped here and never written anywhere."""
    rows, groups = [], []
    members = sorted(n for n in z.namelist() if n.endswith("/result11.csv") and "/chat_data/" in n)
    for name in members:
        group = name.split("/chat_data/")[1].rsplit("/", 1)[0].strip()
        n = labelled = 0
        first = last = None
        with z.open(name) as raw:
            for r in csv.DictReader(io.TextIOWrapper(raw, encoding="utf-8", errors="replace", newline="")):
                n += 1
                date = (r.get("date") or "").strip()
                if len(date) == 19:
                    first, last = min(first or date, date), max(last or date, date)
                if (r.get("Pump") or "").strip() not in ("1", "1.0") or len(date) != 19:
                    continue
                labelled += 1
                base, quote = coin_of(r.get("Coin") or "")
                rows.append({"group": group, "date": date, "exchange": (r.get("Exchange") or "").strip().lower(),
                             "base": base, "quote": quote, "flags": flags_of(r.get("Notes") or "")})
        groups.append({"group": group, "messages": n, "labelled": labelled, "first": (first or "")[:10], "last": (last or "")[:10]})
    return rows, groups


def cmd_rows(args) -> None:
    z = open_zip(args.zip or PUMPSENSE)
    rows, groups = read_rows(z)
    write_json(work() / "rows.json", {"generated": iso(now()), "rows": rows, "groups": groups})
    log(f"gruppi: {len(groups)}; messaggi: {sum(g['messages'] for g in groups)}; annunci etichettati: {len(rows)}")


# ------------------------------------------------------------------------------------------
# minutes: the prices around each announcement
# ------------------------------------------------------------------------------------------
def binance_rows() -> list[dict]:
    body = read_json(work() / "rows.json")
    if not body:
        raise SystemExit("mancano gli annunci: eseguire prima `rows`")
    out = []
    for r in body["rows"]:
        if r["exchange"] == "binance" and r["base"]:
            r = dict(r, pair=r["base"] + (r["quote"] or "BTC"), naive=pumps.naive_ts(r["date"]))
            out.append(r)
    return out


def day_of(ts: float, shift: int = 0) -> str:
    return (datetime.fromtimestamp(ts, UTC) + timedelta(days=shift)).strftime("%Y-%m-%d")


def cmd_minutes(args) -> None:
    rows = binance_rows()
    wanted: set[tuple[str, str]] = set()
    for r in rows:
        for shift in (-2, -1, 0, 1):
            wanted.add((r["pair"], day_of(r["naive"], shift)))
        for back in CONTROL_DAYS:
            for shift in (-2, -1, 0):
                wanted.add((r["pair"], day_of(r["naive"], shift - back)))
    todo = sorted(wanted)
    log(f"file da leggere: {len(todo)} per {len({p for p, _ in todo})} coppie")
    done = [0, 0]
    t0 = time.time()

    def one(item: tuple[str, str]) -> None:
        try:
            got = binance.minutes(*item)
        except (HttpError, SystemExit) as e:
            log(f"  {item}: {e}")
            got = None
        done[0] += 1
        done[1] += got is None
        if done[0] % 500 == 0:
            log(f"  {done[0]} di {len(todo)} ({done[1]} senza file, {time.time() - t0:.0f} s)")

    with ThreadPoolExecutor(WORKERS) as pool:
        list(pool.map(one, todo))
    log(f"minuti: {done[0]} file, {done[1]} senza dati")


# ------------------------------------------------------------------------------------------
# registry: clocks, pumps, check against the prices, calibration
# ------------------------------------------------------------------------------------------
class Prices:
    """Minute grids of the pairs, from the files of the archive (kept on disk; a day is parsed once)."""

    def __init__(self, keep: int = 400):
        self.days: dict[tuple[str, str], list | None] = {}
        self.keep = keep

    def day(self, pair: str, day: str) -> list | None:
        key = (pair, day)
        if key not in self.days:
            if len(self.days) >= self.keep:
                self.days.pop(next(iter(self.days)))
            self.days[key] = binance.minutes(pair, day)
        return self.days[key]

    def grid(self, pair: str, start: int, end: int) -> pumps.Minutes:
        rows: list = []
        d = datetime.fromtimestamp(start, UTC).replace(hour=0, minute=0, second=0, microsecond=0)
        while d.timestamp() < end:
            rows += self.day(pair, d.strftime("%Y-%m-%d")) or []
            d += timedelta(days=1)
        return pumps.Minutes(rows, start, end)


def minute(t: float) -> int:
    return int(t) // 60 * 60


def usable(r: dict) -> bool:
    return bool(r["base"]) and "cancelled" not in r["flags"] and "not_pump" not in r["flags"]


def pair_of(r: dict) -> str:
    """BASE/QUOTE; on Binance an announcement without the quote is read as a BTC pair."""
    return r["base"] + "/" + (r["quote"] or ("BTC" if r["exchange"] == "binance" else ""))


def symbol(pair: str) -> str:
    return pair.replace("/", "")


def find_clocks(rows: list[dict], grid) -> dict:
    """Votes of the announcements on Binance. Adds to each row: id, pair, naive, year, vote (or None).
    Returns {group: [(year, hours, pair, naive)]} of the clear votes."""
    votes: dict[str, list[tuple[int, int, str, float]]] = {}
    for i, r in enumerate(rows):
        r.update(id=i, pair=pair_of(r), naive=pumps.naive_ts(r["date"]), year=int(r["date"][:4]), vote=None)
        if r["exchange"] != "binance" or not usable(r) or "futures" in r["flags"]:
            continue
        m0 = minute(r["naive"])
        v = pumps.vote(grid(symbol(r["pair"]), m0 - 15 * 3600, m0 + 15 * 3600), r["naive"])
        r["vote"] = list(v) if v else None
        if pumps.clear(v):
            votes.setdefault(r["group"], []).append((r["year"], v[0], r["pair"], r["naive"]))
    return votes


def clock_of(votes: dict, r: dict, leave_out: bool) -> int | None:
    """Clock of the group of an announcement in its year; leave_out: without the votes of the same pair within a day."""
    mine = votes.get(r["group"], [])
    if leave_out:
        mine = [v for v in mine if not (v[2] == r["pair"] and abs(v[3] - r["naive"]) <= 86400)]
    return pumps.clock([(y, h) for y, h, _, _ in mine], r["year"])


def whole_hours(r: dict, index: dict) -> set[tuple[int, float]]:
    """(hours, time of the pump) for the pumps of the same pair that an announcement without a clock
    matches at a whole number of hours, two minutes of slack."""
    hits = set()
    for t in index.get((r["exchange"], r["pair"]), ()):
        h = round((r["naive"] - t) / 3600)
        if h in pumps.HOURS and abs(r["naive"] - t - 3600 * h) <= 120:
            hits.add((h, t))
    return hits


def place(rows: list[dict], votes: dict) -> None:
    """Gives each usable announcement its time in UTC where a clock can be found. Three ways, in order:
    the clock of the group from the prices; for the groups without one, the hours by which their
    announcements differ from pumps of the same pair already placed (at least three, four out of five
    agreeing); for a single announcement, the one pump of the same pair it matches at a whole hour."""
    for r in rows:
        h = clock_of(votes, r, False) if usable(r) else None
        r["clock"], r["clock_from"] = h, "prezzi" if h is not None else None
        r["time"] = r["naive"] - 3600 * h if h is not None else None

    def index() -> dict:
        out: dict = {}
        for e in pumps.events([r for r in rows if usable(r) and r["time"] is not None]):
            out.setdefault((e["exchange"], e["pair"]), []).append(e["time"])
        return out

    known = index()
    shared: dict[str, list[tuple[int, int]]] = {}
    for r in rows:
        if usable(r) and r["time"] is None:
            hours = {h for h, _ in whole_hours(r, known)}
            if len(hours) == 1:
                shared.setdefault(r["group"], []).append((r["year"], hours.pop()))
    for r in rows:
        if usable(r) and r["time"] is None:
            h = pumps.clock(shared.get(r["group"], []), r["year"])
            if h is not None:
                r["clock"], r["clock_from"], r["time"] = h, "annunci in comune", r["naive"] - 3600 * h
    known = index()
    for r in rows:
        if usable(r) and r["time"] is None:
            hits = whole_hours(r, known)
            if len(hits) == 1:
                h = next(iter(hits))[0]
                r["clock"], r["clock_from"], r["time"] = h, "stesso pump", r["naive"] - 3600 * h


def measure(pair: str, t: float, grid) -> dict | None:
    """The numbers of a pump at the minute of t; None when the prices do not allow them."""
    m0 = minute(t)
    g = grid(symbol(pair), m0 - 38 * 3600, m0 + 25 * 3600)
    at = g.at(t)
    if at is None:
        return None
    moved, moved_runup = [], []
    for h in MOVED_HOURS:
        x = g.at(t + 3600 * h)
        if x is not None:
            moved.append(x)
            moved_runup.append(g.ret(t + 3600 * h, -60 - pumps.LEAD, -pumps.LEAD))
    jump, mult = g.footprint()
    i = g.index(t)
    around = (jump[i - AROUND:i + AROUND + 1].copy(), mult[i - AROUND:i + AROUND + 1].copy())
    peak = g.peak(t, 60)
    return {"jump": at[0], "volume": at[1], "moved": moved, "moved_runup": moved_runup, "around": around,
            "runup": g.ret(t, -60 - pumps.LEAD, -pumps.LEAD),
            "peak": peak[0] if peak else None, "peak_minutes": peak[1] if peak else None,
            "after": {str(k): g.ret(t, 0, k) for k in (5, 15, 30, 60, 1440)},
            "late": {str(k): g.ret(t, 1, 1 + k) for k in (5, 15, 30, 60)}}


def where_else(around: tuple, jump_min: float, volume_min: float) -> str:
    """For a pump that does not show at its minute: where, in the twelve hours before and after, there are
    minutes above both thresholds. The nearest explanation wins: within ten minutes (an announcement repeated
    late), at a whole number of hours (the clock of the group is wrong for that announcement), elsewhere,
    never. Added after the first run, to describe the misses."""
    import numpy as np
    jump, mult = around
    with np.errstate(invalid="ignore"):
        k = np.flatnonzero((jump > jump_min) & (mult > volume_min)) - AROUND          # minutes from the announcement
    if not len(k):
        return "mai"
    if (np.abs(k) <= NEAR).any():
        return "entro dieci minuti"
    if (np.abs(k - 60 * np.round(k / 60)) <= 5).any():
        return "a ore intere di distanza"
    return "altrove"


def median(v: list) -> float | None:
    v = sorted(x for x in v if x is not None)
    return None if not v else (v[len(v) // 2] if len(v) % 2 else (v[len(v) // 2 - 1] + v[len(v) // 2]) / 2)


def share(v: list) -> float | None:
    v = [x for x in v if x is not None]
    return sum(1 for x in v if x) / len(v) if v else None


def scan(checked: list[dict], taken: dict[str, set[str]], grid) -> dict:
    """The footprint looked for without knowing the hour: around each pump and on control days of the same pair.
    checked: the pumps measured ({pair, t}); taken: pair -> days with a registered pump."""
    import numpy as np
    cells = [(j, v) for j in GRID_JUMP for v in GRID_VOLUME]
    pump_eps: list[dict] = []          # per pump: day and, per cell, the episode that holds the announced minute (or None)
    ctrl_eps: list[dict] = []          # per control day: day and, per cell, the episodes
    seen: set[tuple[str, str]] = set()
    for e in checked:
        m0 = minute(e["t"])
        g = grid(symbol(e["pair"]), m0 - 37 * 3600, m0 + 12 * 3600)
        if g.at(e["t"]) is None:
            continue
        first = g.index(m0 - 12 * 3600)
        rec = {"day": day_of(e["t"]), "cells": {}}
        for c in cells:
            hit = [x for x in pumps.episodes(g, c[0], c[1], first=first) if x["time"] - 60 * NEAR <= m0 <= x["end"] + 60 * NEAR]
            rec["cells"][c] = hit[0] if hit else None
        pump_eps.append(rec)
        d0 = datetime.fromtimestamp(e["t"], UTC).replace(hour=0, minute=0, second=0, microsecond=0)
        for back in CONTROL_DAYS:
            d = d0 - timedelta(days=back)
            key = (e["pair"], d.strftime("%Y-%m-%d"))
            near = {(d + timedelta(days=k)).strftime("%Y-%m-%d") for k in (-1, 0, 1)}
            if key in seen or near & taken.get(e["pair"], set()):
                continue
            seen.add(key)
            start = int(d.timestamp())
            g = grid(symbol(e["pair"]), start - 25 * 3600, start + 24 * 3600)
            jump, _ = g.footprint()
            first = g.index(start)
            if np.isnan(jump[first:]).mean() > 0.2:           # a day with holes is not a control day
                continue
            ctrl_eps.append({"day": key[1], "cells": {c: pumps.episodes(g, c[0], c[1], first=first) for c in cells}})

    def rates(sel_p, sel_c) -> list[dict]:
        out = []
        P, C = [r for r in pump_eps if sel_p(r)], [r for r in ctrl_eps if sel_c(r)]
        for c in cells:
            n_false = sum(len(r["cells"][c]) for r in C)
            out.append({"jump": c[0], "volume": c[1], "pumps": len(P), "found": share([r["cells"][c] is not None for r in P]),
                        "control_days": len(C), "false": n_false, "false_rate": n_false / len(C) if C else None})
        return out

    before, after, everything = (lambda r: r["day"] < SPLIT), (lambda r: r["day"] >= SPLIT), (lambda r: True)
    fit = rates(before, before)
    ok = [c for c in fit if c["false_rate"] is not None and c["false_rate"] <= MAX_FALSE and c["found"] is not None]
    best = max(ok, key=lambda c: (c["found"], -c["jump"], -c["volume"])) if ok else None
    out = {"grid_before": fit, "grid_after": rates(after, after), "grid_all": rates(everything, everything),
           "split": SPLIT, "max_false": MAX_FALSE, "near_minutes": NEAR, "control_offsets": list(CONTROL_DAYS), "chosen": None, "signs": None}
    if not best:
        return out
    cell = (best["jump"], best["volume"])
    pick = lambda table: next(c for c in table if (c["jump"], c["volume"]) == cell)  # noqa: E731
    out["chosen"] = {"jump": cell[0], "volume": cell[1], "before": best, "after": pick(out["grid_after"]), "all": pick(out["grid_all"])}

    def sign_rates(sel) -> dict:
        P = [pumps.signs(r["cells"][cell]) for r in pump_eps if sel(r) and r["cells"][cell] is not None]
        C = [pumps.signs(x) for r in ctrl_eps if sel(r) for x in r["cells"][cell]]
        row = {"pump_episodes": len(P), "control_episodes": len(C)}
        for k in ("round", "back", "runup"):
            row[k] = {"pumps": share([s[k] for s in P]), "control": share([s[k] for s in C])}
        count = lambda S: [sum(1 for k in ("round", "back", "runup") if s[k]) for s in S]  # noqa: E731
        row["two_or_more"] = {"pumps": share([n >= 2 for n in count(P)]), "control": share([n >= 2 for n in count(C)])}
        return row

    out["signs"] = {"before": sign_rates(before), "after": sign_rates(after), "all": sign_rates(everything)}
    hit = [r["cells"][cell] for r in pump_eps if r["cells"][cell] is not None]
    out["episode"] = {"back": median([x["back"] for x in hit]), "runup": median([x["runup"] for x in hit]),
                      "jump": median([x["jump"] for x in hit]), "volume": median([x["volume"] for x in hit])}
    return out


def build(rows: list[dict], groups: list[dict], grid) -> tuple[list[dict], dict]:
    """From the labelled announcements to the registry of the pumps and the study. grid(symbol, start, end)
    gives the minute prices (pumps.Minutes)."""
    import numpy as np
    votes = find_clocks(rows, grid)
    place(rows, votes)
    good = [r for r in rows if usable(r)]
    timed = [r for r in good if r["time"] is not None]
    untimed = [dict(r, time=r["naive"]) for r in good if r["time"] is None]
    events = [dict(e, clock="ok") for e in pumps.events(timed)] + [dict(e, clock="unknown") for e in pumps.events(untimed)]

    # the check: Binance, spot, each announcement placed without the prices of its own pump
    own = {}
    for r in timed:
        if r["exchange"] == "binance" and r["clock_from"] == "prezzi" and "futures" not in r["flags"]:
            h = clock_of(votes, r, True)
            if h is not None:
                own[r["id"]] = r["naive"] - 3600 * h
    checked, why = [], {}
    for e in events:
        e.update(t=None, m=None, jump=None, volume=None, shown=None, peak=None, peak_minutes=None, after_30=None, unchecked="")
        if e["exchange"] != "binance" or "futures" in e["flags"]:
            e["unchecked"] = "futures" if e["exchange"] == "binance" else "exchange"
            continue
        times = [own[i] for i in e["ids"] if i in own] if e["clock"] == "ok" else []
        if not times:
            why["senza orologio"] = why.get("senza orologio", 0) + 1
            e["unchecked"] = "clock"
            continue
        e["t"] = min(times)
        e["m"] = measure(e["pair"], e["t"], grid)
        if e["m"] is None:
            why["senza prezzi"] = why.get("senza prezzi", 0) + 1
            e["unchecked"] = "prices"
            continue
        checked.append(e)

    moved_j = np.array([x[0] for e in checked for x in e["m"]["moved"]])
    moved_v = np.array([x[1] for e in checked for x in e["m"]["moved"]])
    if len(moved_j) < 200:
        raise SystemExit(f"troppo pochi tempi spostati per fissare le soglie ({len(moved_j)})")
    j99, v99 = float(np.percentile(moved_j, PERCENTILE)), float(np.percentile(moved_v, PERCENTILE))
    for e in checked:
        m = e["m"]
        e.update(jump=m["jump"], volume=m["volume"], shown=bool(m["jump"] > j99 and m["volume"] > v99),
                 peak=m["peak"], peak_minutes=m["peak_minutes"], after_30=m["after"]["30"])
        e["where"] = "al minuto annunciato" if e["shown"] else where_else(m["around"], j99, v99)
    shown = [e for e in checked if e["shown"]]

    def by(key) -> list[dict]:
        out: dict = {}
        for e in checked:
            out.setdefault(key(e), []).append(e["shown"])
        return [{"key": k, "pumps": len(v), "shown": sum(v)} for k, v in sorted(out.items())]

    def rets(field: str) -> list[dict]:
        out = []
        for k in ("5", "15", "30", "60", "1440"):
            v = [e["m"][field].get(k) for e in shown]
            v = [x for x in v if x is not None]
            if v:
                out.append({"minutes": int(k), "n": len(v), "median": median(v), "losing": share([x < 0 for x in v]),
                            "worst_quarter": float(np.percentile(v, 25)), "best_quarter": float(np.percentile(v, 75))})
        return out

    def after_30_all() -> dict:
        v = [e["m"]["after"].get("30") for e in checked]
        v = [x for x in v if x is not None]
        return {"pumps": len(v), "median": median(v), "losing": share([x < 0 for x in v])}

    crowd = []
    for label, lo, hi in (("un gruppo", 1, 1), ("due o tre", 2, 3), ("quattro o più", 4, 999)):
        v = [e for e in checked if lo <= len(e["groups"]) <= hi]
        crowd.append({"groups": label, "pumps": len(v), "shown": share([e["shown"] for e in v]), "jump": median([e["m"]["jump"] for e in v]),
                      "volume": median([e["m"]["volume"] for e in v]), "peak": median([e["m"]["peak"] for e in v])})

    # one line per group
    info = {g["group"]: dict(g, pumps=0, alone=0, exchanges={}, checked=0, shown=0, clocks={}, clock_from=None,
                             votes=len(votes.get(g["group"], []))) for g in groups}
    for r in good:
        if r["clock"] is not None:
            g = info[r["group"]]
            g["clocks"][str(r["clock"])] = g["clocks"].get(str(r["clock"]), 0) + 1
            g["clock_from"] = g["clock_from"] or r["clock_from"]
    for e in events:
        for name in e["groups"]:
            g = info[name]
            g["pumps"] += 1
            g["alone"] += len(e["groups"]) == 1
            g["exchanges"][e["exchange"]] = g["exchanges"].get(e["exchange"], 0) + 1
            if e["m"]:
                g["checked"] += 1
                g["shown"] += bool(e["shown"])

    taken: dict[str, set[str]] = {}
    for e in events:
        if e["exchange"] == "binance":
            taken.setdefault(e["pair"], set()).add(day_of(e["time"]))
    cal = scan(checked, taken, grid)
    runups = [e["m"]["runup"] for e in shown if e["m"]["runup"] is not None]
    moved_runups = [x for e in shown for x in e["m"]["moved_runup"] if x is not None]
    study = {
        "generated": iso(now()),
        "source": {"messages": sum(g["messages"] for g in groups), "groups": len(groups), "labelled": len(rows),
                   "cancelled": sum(1 for r in rows if "cancelled" in r["flags"]), "not_pumps": sum(1 for r in rows if "not_pump" in r["flags"]),
                   "without_coin": sum(1 for r in rows if not r["base"] and "cancelled" not in r["flags"] and "not_pump" not in r["flags"]),
                   "usable": len(good), "first": min(r["date"] for r in rows)[:10], "last": max(r["date"] for r in rows)[:10]},
        "clocks": {"groups_from_prices": sum(1 for g in info.values() if g["clock_from"] == "prezzi"),
                   "groups_from_shared": sum(1 for g in info.values() if g["clock_from"] == "annunci in comune"),
                   "groups_without": sum(1 for g in info.values() if g["clock_from"] in (None, "stesso pump") and g["labelled"]),
                   "rows_timed": len(timed), "rows_untimed": len(untimed),
                   "rows_by_way": _count(r["clock_from"] for r in timed),
                   "clear_votes": sum(len(v) for v in votes.values()),
                   "binance_rows": sum(1 for r in good if r["exchange"] == "binance"),
                   "hours": _count(str(r["clock"]) for r in timed)},
        "events": {"all": len(events), "timed": sum(1 for e in events if e["clock"] == "ok"),
                   "by_exchange": sorted(({"exchange": k, "pumps": v} for k, v in _count(e["exchange"] for e in events).items()), key=lambda x: -x["pumps"]),
                   "by_year": [{"year": k, "pumps": v} for k, v in sorted(_count(day_of(e["time"])[:4] for e in events).items())],
                   "tokens": len({e["pair"].split("/")[0] for e in events}), "repeated": _repeats(events),
                   "one_group": sum(1 for e in events if len(e["groups"]) == 1), "most_groups": max(len(e["groups"]) for e in events),
                   "minute_of_hour": _minute_of_hour(events)},
        "check": {"binance": sum(1 for e in events if e["exchange"] == "binance"),
                  "futures": sum(1 for e in events if e["exchange"] == "binance" and "futures" in e["flags"]),
                  "left_out": why, "pumps": len(checked), "shown": len(shown), "share": len(shown) / len(checked) if checked else None,
                  "misses": _count(e["where"] for e in checked if not e["shown"]),
                  "jump_min": j99, "volume_min": v99, "percentile": PERCENTILE, "moved_times": int(len(moved_j)),
                  "moved_shown": float(np.mean((moved_j > j99) & (moved_v > v99))), "moved_hours": [min(abs(h) for h in MOVED_HOURS), max(MOVED_HOURS)],
                  "by_year": by(lambda e: day_of(e["t"])[:4]), "by_flag": by(lambda e: ", ".join(e["flags"]) or "nessuna nota"),
                  "by_quote": by(lambda e: e["pair"].split("/")[1]),
                  "median_jump": median([e["m"]["jump"] for e in shown]), "median_volume": median([e["m"]["volume"] for e in shown]),
                  "median_jump_all": median([e["m"]["jump"] for e in checked]), "median_volume_all": median([e["m"]["volume"] for e in checked])},
        "buyer": {"pumps": len(shown), "runup": median(runups), "runup_up": share([x > 0 for x in runups]),
                  "runup_over": share([x >= pumps.RUNUP_MIN for x in runups]),
                  "moved_runup": median(moved_runups), "moved_runup_over": share([x >= pumps.RUNUP_MIN for x in moved_runups]),
                  "peak": median([e["m"]["peak"] for e in shown]), "peak_minutes": median([e["m"]["peak_minutes"] for e in shown]),
                  "peak_within_2": share([e["m"]["peak_minutes"] <= 2 for e in shown if e["m"]["peak_minutes"] is not None]),
                  "at_close": rets("after"), "one_minute_late": rets("late"),
                  # whether a pump shows is known five minutes after the purchase: the same number on every checked pump
                  "all_30": after_30_all()},
        "crowd": {"table": crowd, "spearman": _spearman([len(e["groups"]) for e in checked], [e["m"]["jump"] for e in checked])},
        "scan": cal,
        "groups": sorted(info.values(), key=lambda g: (-g["pumps"], g["group"])),
    }
    return events, study


def _count(items) -> dict:
    out: dict = {}
    for x in items:
        out[x] = out.get(x, 0) + 1
    return dict(sorted(out.items(), key=lambda kv: (-kv[1], str(kv[0]))))


def _repeats(events: list[dict]) -> dict:
    n = _count((e["exchange"], e["pair"]) for e in events)
    top = sorted(n.items(), key=lambda kv: (-kv[1], kv[0]))[:10]
    return {"once": sum(1 for v in n.values() if v == 1), "more": sum(1 for v in n.values() if v > 1),
            "top": [{"exchange": k[0], "pair": k[1], "pumps": v} for k, v in top]}


def _minute_of_hour(events: list[dict]) -> dict:
    """Where in the hour the pumps with a known time start: on the hour, on the half hour (a minute of slack), elsewhere."""
    timed = [int(e["time"]) // 60 % 60 for e in events if e["clock"] == "ok"]
    return {"pumps": len(timed), "hour": sum(1 for m in timed if m in (59, 0, 1)), "half": sum(1 for m in timed if m in (29, 30, 31)),
            "expected": len(pumps.ROUND) / 60}


def _spearman(a: list[float], b: list[float]) -> float | None:
    import numpy as np
    if len(a) < 3:
        return None

    def ranks(v):
        v = np.asarray(v, dtype=float)
        order = v.argsort(kind="stable")
        r = np.empty(len(v))
        r[order] = np.arange(1, len(v) + 1)
        for x in np.unique(v):
            idx = v == x
            r[idx] = r[idx].mean()
        return r

    ra, rb = ranks(a), ranks(b)
    if ra.std() == 0 or rb.std() == 0:
        return None
    return float(np.corrcoef(ra, rb)[0, 1])


REGISTRY_COLUMNS = ("id", "day", "time", "clock", "exchange", "base", "quote", "groups", "flags", "jump", "volume", "shown",
                    "peak", "peak_minutes", "after_30", "unchecked")


def registry_rows(events: list[dict]) -> list[dict]:
    """The lines of the table kept in the package. Without a clock only the day is given, as written by the group.
    unchecked: why a pump has no numbers (exchange: not Binance; futures; clock: the hour cannot be found without
    the announcements of the same pair; prices: no minute prices around it)."""
    out = []
    num = lambda x, d: "" if x is None else f"{x:.{d}f}"  # noqa: E731
    for i, e in enumerate(sorted(events, key=lambda e: (e["time"], e["exchange"], e["pair"])), 1):
        e["id"] = i
        base, quote = e["pair"].split("/")
        t = datetime.fromtimestamp(e["time"], UTC)
        out.append({"id": i, "day": t.strftime("%Y-%m-%d"), "time": t.strftime("%Y-%m-%dT%H:%M:%SZ") if e["clock"] == "ok" else "",
                    "clock": e["clock"], "exchange": e["exchange"], "base": base, "quote": quote,
                    "groups": ";".join(e["groups"]), "flags": ";".join(e["flags"]),
                    "jump": num(e["jump"], 4), "volume": num(e["volume"], 1), "shown": "" if e["shown"] is None else int(e["shown"]),
                    "peak": num(e["peak"], 4), "peak_minutes": "" if e["peak_minutes"] is None else e["peak_minutes"],
                    "after_30": num(e["after_30"], 4), "unchecked": e["unchecked"]})
    return out


def write_csv(path: Path, columns: tuple, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=columns, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def cmd_registry(args) -> None:
    body = read_json(work() / "rows.json")
    if not body:
        raise SystemExit("mancano gli annunci: eseguire prima `rows`")
    events, study = build(body["rows"], body["groups"], Prices().grid)
    out = registry_rows(events)
    write_csv(pumps.DATA / "smwa3_pumps.csv", REGISTRY_COLUMNS, out)
    old = read_json(config.RESULTS / "smwa3" / "study.json") or {}
    for key in ("size", "bounties", "network"):          # written by the other commands
        if key in old:
            study[key] = old[key]
    write_json(config.RESULTS / "smwa3" / "study.json", study)
    write_json(work() / "checked.json", [{"id": e["id"], "pair": e["pair"], "t": e["t"], "shown": e["shown"]} for e in events if e["m"]])
    members = [{"event": e["id"], "exchange": e["exchange"], "day": day_of(e["time"]), "group": g, "t": int(t)}
               for e in events if e["clock"] == "ok" for g, t in sorted(e["first"].items())]
    write_csv(work() / "members.csv", ("event", "exchange", "day", "group", "t"), members)
    c = study["check"]
    log(f"pump: {len(out)} ({study['events']['timed']} con l'ora); controllati {c['pumps']}, mostrano il salto {c['shown']} "
        f"({100 * c['share']:.1f}%); soglie: salto {100 * c['jump_min']:.1f}%, volume {c['volume_min']:.1f} volte")


# ------------------------------------------------------------------------------------------
# sizes: how much the pumped pairs trade
# ------------------------------------------------------------------------------------------
SIZE_PERCENTILE = 90.0
MIN_DAYS = 10                      # days of the month a pair must have traded


def month_before(day: str) -> str:
    y, m = int(day[:4]), int(day[5:7])
    return f"{y - 1}-12" if m == 1 else f"{y}-{m - 1:02d}"


def usd_volume(sym: str, month: str, btc: dict[str, float]) -> float | None:
    """Median daily volume of a BTC-quoted pair in a month, in dollars at the close of BTC of each day."""
    try:
        rows = binance.daily(sym, month)
    except HttpError as e:
        log(f"  {sym} {month}: {e}")
        return None
    v = [r[6] * btc[day_of(r[0])] for r in rows or [] if day_of(r[0]) in btc]
    return median(v) if len(v) >= MIN_DAYS else None


def cmd_sizes(args) -> None:
    import numpy as np
    checked = read_json(work() / "checked.json")
    if not checked:
        raise SystemExit("mancano i pump controllati: eseguire prima `registry`")
    pumped = [dict(e, day=day_of(e["t"]), month=month_before(day_of(e["t"]))) for e in checked if e["pair"].endswith("/BTC")]
    months = sorted({e["month"] for e in pumped})
    btc: dict[str, float] = {}
    for m in months:
        for r in binance.daily("BTCUSDT", m) or []:
            btc[day_of(r[0])] = r[4]
    for e in pumped:
        e["usd"] = usd_volume(symbol(e["pair"]), e["month"], btc)
    have = [e for e in pumped if e["usd"] is not None]
    before = [e["usd"] for e in have if e["day"] < SPLIT]
    if len(before) < 30:
        raise SystemExit(f"troppo pochi pump con il volume del mese prima ({len(before)})")
    limit = float(np.percentile(before, SIZE_PERCENTILE))
    # all the BTC-quoted pairs of the same months
    everyone = [p for p in binance.pairs() if p.endswith("BTC") and p != "BTC"]
    todo = [(p, m) for m in months for p in everyone]
    log(f"coppie in BTC: {len(everyone)}; mesi: {len(months)}; file da provare: {len(todo)}")
    cross: dict[str, list[float]] = {m: [] for m in months}
    done = [0]

    def one(item: tuple[str, str]) -> None:
        x = usd_volume(item[0], item[1], btc)
        if x is not None:
            cross[item[1]].append(x)
        done[0] += 1
        if done[0] % 2000 == 0:
            log(f"  {done[0]} di {len(todo)}")

    with ThreadPoolExecutor(WORKERS) as pool:
        list(pool.map(one, todo))
    weight = _count(e["month"] for e in have)
    under = sum(n * float(np.mean(np.array(cross[m]) < limit)) for m, n in weight.items() if cross[m]) / sum(n for m, n in weight.items() if cross[m])
    ranks = [float(np.mean(np.array(cross[e["month"]]) < e["usd"])) for e in have if cross[e["month"]]]
    after = [e["usd"] for e in have if e["day"] >= SPLIT]
    size = {"pumps": len(have), "without_month": len(pumped) - len(have), "limit_usd": limit, "percentile": SIZE_PERCENTILE, "split": SPLIT,
            "before": {"pumps": len(before), "median_usd": median(before), "under": float(np.mean(np.array(before) < limit))},
            "after": {"pumps": len(after), "median_usd": median(after), "under": float(np.mean(np.array(after) < limit)) if after else None},
            "all_pairs_under": under, "pairs_per_month": median([len(v) for v in cross.values()]), "months": len(months),
            "median_rank": median(ranks), "shown_median_usd": median([e["usd"] for e in have if e["shown"]]),
            "not_shown_median_usd": median([e["usd"] for e in have if not e["shown"]]),
            "quartiles_usd": [float(np.percentile([e["usd"] for e in have], q)) for q in (25, 50, 75, 90)]}
    study = read_json(config.RESULTS / "smwa3" / "study.json") or {}
    study["size"] = size
    write_json(config.RESULTS / "smwa3" / "study.json", study)
    log(f"taglia: soglia {limit:,.0f} dollari al giorno; sotto la soglia {100 * size['before']['under']:.0f}% dei pump prima del {SPLIT[:4]}, "
        f"{100 * (size['after']['under'] or 0):.0f}% dopo, {100 * under:.0f}% di tutte le coppie in BTC")


def cmd_network(args) -> None:
    """The network of the groups, computed in R from the table written by `registry`."""
    import subprocess
    r = subprocess.run([config.RSCRIPT, "smwa3_groups.R", str(work())], cwd=str(config.R_DIR))
    if r.returncode != 0:
        raise SystemExit("lo script della rete dei gruppi è fallito")
    study = read_json(config.RESULTS / "smwa3" / "study.json")
    if not study:
        raise SystemExit("manca lo studio: eseguire prima `registry`")
    study["network"] = read_json(work() / "groups_r.json")
    write_json(config.RESULTS / "smwa3" / "study.json", study)
    f = study["network"]["facts"]
    log(f"rete dei gruppi: {f['kept']} legami tenuti su {f['pairs_shared']} coppie con pump in comune, {f['communities']} comunità")


# ------------------------------------------------------------------------------------------
# bounties: paid promotion campaigns on BitcoinTalk
# ------------------------------------------------------------------------------------------
BOUNTY_COLUMNS = ("thread", "start", "end", "tokens", "category", "replies", "views", "registered", "reports", "reward")
MAX_CAMPAIGNS = 5                  # a name that appears in more campaigns than this is a common word, not a token
BOUNTY_FIELDS = ("thread_id", "post_time", "last_post_time", "categories", "replies", "views", "reward_allocation",
                 "token_names", "registration_comment_count", "participation_comment_count")


def paid(allocation: str) -> list[str]:
    """What a campaign pays for, from a line such as "SIGNATURE: 39%, ARTICLE, BLOG: 35%": the names, without the shares."""
    out = []
    for part in allocation.replace(";", ",").split(","):
        name = part.split(":")[0].strip().upper()
        if name and len(name) <= 20 and all(ch.isalpha() or ch in " /&-" for ch in name) and name not in out:
            out.append(name)
    return out[:12]


def read_bounties(lines) -> tuple[list[dict], dict]:
    """Campaign threads with the names of their tokens. Of each thread only the fields of BOUNTY_FIELDS are
    read: no user, no title, no text."""
    reader = csv.reader(lines, delimiter="\t", quoting=csv.QUOTE_NONE)
    head = [h.strip() for h in next(reader)]
    at = {name: head.index(name) for name in BOUNTY_FIELDS}
    threads, broken = [], 0
    for row in reader:
        if len(row) != len(head):
            broken += 1
            continue
        d = {name: row[i].strip() for name, i in at.items()}
        keys = []
        for name in d["token_names"].split(","):
            k = pumps.token_key(name)
            if len(k) >= 2 and not k.isdigit() and k not in keys:
                keys.append(k)
        threads.append(dict(d, keys=keys))
    count: dict[str, int] = {}
    for t in threads:
        for k in t["keys"]:
            count[k] = count.get(k, 0) + 1
    common = {k for k, n in count.items() if n > MAX_CAMPAIGNS}
    out = []
    num = lambda x: int(x) if x.isdigit() else ""  # noqa: E731
    for t in threads:
        keys = [k for k in t["keys"] if k not in common]
        if not keys or len(t["post_time"]) < 10:
            continue
        out.append({"thread": t["thread_id"], "start": t["post_time"][:10], "end": t["last_post_time"][:10], "tokens": ";".join(keys),
                    "category": t["categories"].replace(";", ",")[:60], "replies": num(t["replies"]), "views": num(t["views"]),
                    "registered": num(t["registration_comment_count"]), "reports": num(t["participation_comment_count"]),
                    "reward": ",".join(paid(t["reward_allocation"]))})
    out.sort(key=lambda r: (r["start"], r["thread"]))
    facts = {"threads": len(threads), "broken_rows": broken, "with_names": sum(1 for t in threads if t["keys"]), "kept": len(out),
             "names": len({k for r in out for k in r["tokens"].split(";")}), "common_names": len(common),
             "first": out[0]["start"] if out else None, "last": out[-1]["start"] if out else None,
             "by_year": [{"year": y, "campaigns": n} for y, n in sorted(_count(r["start"][:4] for r in out).items())],
             "paid": [{"what": k, "campaigns": n} for k, n in list(_count(x for r in out for x in r["reward"].split(",") if x).items())[:12]]}
    return out, facts


def cmd_bounties(args) -> None:
    if args.tsv:
        with open(args.tsv, newline="", encoding="utf-8", errors="replace") as f:
            rows, facts = read_bounties(f)
    else:
        z = open_zip(BOUNTIES, block=4 << 20)
        member = next(n for n in z.namelist() if n.endswith("labeled/events.tsv"))
        with z.open(member) as raw:
            rows, facts = read_bounties(io.TextIOWrapper(raw, encoding="utf-8", errors="replace", newline=""))
    write_csv(pumps.DATA / "smwa3_bounties.csv", BOUNTY_COLUMNS, rows)
    # tokens of the pump registry that had a paid campaign before their first pump
    first: dict[str, str] = {}
    for r in pumps.registry():
        first[r["base"]] = min(first.get(r["base"], "9999"), r["day"])
    start: dict[str, str] = {}
    for r in rows:
        for k in r["tokens"].split(";"):
            start[k] = min(start.get(k, "9999"), r["start"])
    both = [k for k in first if k in start]
    facts["pumped_tokens"] = len(first)
    facts["pumped_with_campaign"] = len(both)
    facts["campaign_before_pump"] = sum(1 for k in both if start[k] < first[k])
    study = read_json(config.RESULTS / "smwa3" / "study.json") or {}
    study["bounties"] = facts
    write_json(config.RESULTS / "smwa3" / "study.json", study)
    log(f"campagne: {facts['kept']} con {facts['names']} nomi (su {facts['threads']} discussioni; {facts['common_names']} nomi comuni scartati); "
        f"token dei pump con una campagna: {facts['pumped_with_campaign']} su {facts['pumped_tokens']}")


def main() -> None:
    csv.field_size_limit(10 ** 9)       # the tables of the archive hold whole messages; set here, not on import: it is of the whole process
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("rows")
    p.add_argument("--zip", help="archivio di PumpSense già scaricato (altrimenti si leggono da Zenodo solo le tabelle)")
    sub.add_parser("minutes")
    sub.add_parser("registry")
    sub.add_parser("sizes")
    sub.add_parser("network")
    p = sub.add_parser("bounties")
    p.add_argument("--tsv", help="tabella events.tsv già estratta (altrimenti si legge da Zenodo solo quella)")
    args = ap.parse_args()
    {"rows": cmd_rows, "minutes": cmd_minutes, "registry": cmd_registry, "sizes": cmd_sizes, "network": cmd_network, "bounties": cmd_bounties}[args.cmd](args)


if __name__ == "__main__":
    main()
