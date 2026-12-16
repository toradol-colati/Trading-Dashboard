#!/usr/bin/env python3
"""Download 5-minute closing prices for the assets listed in assets.csv.

Crypto comes from the public Binance archive (5-minute klines, last trade
price). For the other assets the history comes from HistData (1-minute BID
bars, one zip per year, one per month in the current year) and the days not
covered yet, including the daily updates, from Dukascopy (1-minute BID
candles, one file per day; minutes without ticks are dropped). Dukascopy
throttles series of requests after a few files, so it is used only for the
last days. Both are aggregated here to 5 minutes. Each day comes from one
source only; the manifest records which, and build_daily.R drops the return
that crosses a change of source (the two feeds may quote different levels).

Output, one file per asset and month:
    <root>/raw/<ASSET>/<YYYY-MM>.csv.gz   columns: time, close
time is the opening time of the 5-minute bar in Unix seconds (UTC) and close
is its last price. A manifest per asset (<root>/raw/<ASSET>/manifest.csv,
columns date, nbars, src) lists the UTC days already fetched and their source,
so an interrupted run resumes where it stopped and the daily run on the server
downloads only the new days.

Standard-library Python only. The statistics are done in R (build_daily.R).

Run:  python3 collect.py [--root DIR] [--from YYYY-MM-DD] [--to YYYY-MM-DD]
                         [--assets BTC,SPX] [--pause 0.3]
"""
import argparse
import csv
import datetime as dt
import gzip
import io
import json
import lzma
import os
import re
import struct
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
UA = {"User-Agent": "Mozilla/5.0 (UGT exam-projects collector)"}
BINANCE = ["https://data.binance.vision",
           "https://s3-ap-northeast-1.amazonaws.com/data.binance.vision"]
DUKASCOPY = "https://datafeed.dukascopy.com/datafeed"
HISTDATA = "https://www.histdata.com"


class Missing(Exception):
    """The source answered that the file does not exist (HTTP 404/403)."""


def get(url, tries=6, pause=2.0, data=None, headers=None):
    """GET (POST if data is given) with retries and exponential back-off on throttling or
    network errors."""
    for k in range(tries):
        try:
            req = urllib.request.Request(url, data=data, headers=dict(UA, **(headers or {})))
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code in (403, 404):
                raise Missing(url)
            err = "HTTP %d" % e.code
        except Exception as e:  # timeouts, resets, DNS
            err = type(e).__name__
        if tries == 1:
            break
        wait = pause * 2 ** k
        print("  retry %d/%d in %.0fs (%s): %s" % (k + 1, tries, wait, err, url),
              file=sys.stderr)
        time.sleep(wait)
    raise IOError("giving up: " + url)


def day_range(a, b):
    d = a
    while d <= b:
        yield d
        d += dt.timedelta(days=1)


def month_key(d):
    return "%04d-%02d" % (d.year, d.month)


# ----------------------------------------------------------------------------
# Binance: 5-minute klines. Monthly zip for complete months, daily zip for the
# current month, REST API for the last days not yet archived (server only).
# ----------------------------------------------------------------------------
def binance_rows(raw_zip):
    rows = []
    with zipfile.ZipFile(io.BytesIO(raw_zip)) as z:
        for name in z.namelist():
            for rec in csv.reader(io.TextIOWrapper(z.open(name), "ascii")):
                if not rec or not rec[0].strip().isdigit():
                    continue  # header line, if any
                t = int(rec[0])
                t = t // 1000000 if t > 10 ** 14 else t // 1000  # us since 2025, ms before
                rows.append((t, float(rec[4])))
    return rows


def binance_get(path, rounds=3):
    """Try each mirror once per round; the first one that answers is tried first next time."""
    for k in range(rounds):
        for base in list(BINANCE):
            try:
                raw = get(base + path, tries=1)
            except Missing:
                raise
            except IOError:
                continue
            BINANCE.remove(base)
            BINANCE.insert(0, base)
            return raw
        time.sleep(2 * 2 ** k)
    raise IOError("giving up: " + path)


def binance_month(sym, d):
    path = "/data/spot/monthly/klines/%s/5m/%s-5m-%04d-%02d.zip" % (sym, sym, d.year, d.month)
    return binance_rows(binance_get(path))


def binance_day(sym, d):
    path = "/data/spot/daily/klines/%s/5m/%s-5m-%s.zip" % (sym, sym, d.isoformat())
    try:
        return binance_rows(binance_get(path))
    except Missing:
        pass
    # not archived yet: REST API (reachable from the server, not from every network)
    t0 = int(dt.datetime(d.year, d.month, d.day, tzinfo=dt.timezone.utc).timestamp())
    url = ("https://api.binance.com/api/v3/klines?symbol=%s&interval=5m"
           "&startTime=%d&endTime=%d&limit=1000" % (sym, t0 * 1000, (t0 + 86400) * 1000 - 1))
    data = json.loads(get(url, tries=3).decode())
    return [(int(k[0]) // 1000, float(k[4])) for k in data]


# ----------------------------------------------------------------------------
# Dukascopy: one LZMA file of 1-minute candles per UTC day. Each record has 24
# bytes, big-endian: seconds from midnight, open, close, low, high (integers in
# points) and volume (float).
# ----------------------------------------------------------------------------
def dukascopy_day(sym, d, point):
    url = "%s/%s/%04d/%02d/%02d/BID_candles_min_1.bi5" % (DUKASCOPY, sym, d.year, d.month - 1, d.day)
    raw = get(url)
    if not raw:
        return []
    buf = lzma.decompress(raw, format=lzma.FORMAT_ALONE)
    t0 = int(dt.datetime(d.year, d.month, d.day, tzinfo=dt.timezone.utc).timestamp())
    bars = {}
    for k in range(0, len(buf) - len(buf) % 24, 24):
        s, o, c, lo, hi, vol = struct.unpack(">iiiiif", buf[k:k + 24])
        if vol <= 0:
            continue  # no ticks in this minute: market closed or illiquid
        t = t0 + s
        bars[t - t % 300] = c / point  # minutes come in time order: keep the last close
    return sorted(bars.items())


# ----------------------------------------------------------------------------
# HistData: 1-minute BID bars in a zip, one file per past year and one per month
# of the current year. The download page carries a token (tk) that must be sent
# back, with the page as Referer, to get.php. Rows: "YYYYMMDD HHMMSS;open;high;
# low;close;volume". HistData describes the time as EST without daylight saving
# (UTC - 5 hours), but that holds only in the European winter: in the European
# summer the time is UTC - 4 hours. Checked against Dukascopy, whose 1-minute
# BID candles HistData reproduces exactly (EURUSD, 2025): on 9 January, 13 March
# and 30 October the bars coincide with time + 5 hours, on 3 April and 10 July
# with time + 4 hours (13 March and 30 October are in American but not in
# European summer time).
# ----------------------------------------------------------------------------
_EU_SUMMER = {}


def eu_summer(t):
    """True if European summer time is in effect at Unix time t: from 01:00 UTC on the last
    Sunday of March to 01:00 UTC on the last Sunday of October."""
    y = dt.datetime.fromtimestamp(t, dt.timezone.utc).year
    if y not in _EU_SUMMER:
        def last_sunday(month):
            d = dt.datetime(y, month + 1, 1, 1, tzinfo=dt.timezone.utc) - dt.timedelta(days=1)
            return (d - dt.timedelta(days=(d.weekday() + 1) % 7)).timestamp()
        _EU_SUMMER[y] = (last_sunday(3), last_sunday(10))
    return _EU_SUMMER[y][0] <= t < _EU_SUMMER[y][1]


def histdata_utc(stamp):
    """Unix time (UTC) of a HistData time stamp 'YYYYMMDD HHMMSS'."""
    t = int(dt.datetime.strptime(stamp, "%Y%m%d %H%M%S").replace(tzinfo=dt.timezone.utc).timestamp())
    t += 5 * 3600  # UTC in the European winter
    return t - 3600 if eu_summer(t - 3600) else t
def histdata_unit(sym, year, month=None):
    page = "%s/download-free-forex-historical-data/?/ascii/1-minute-bar-quotes/%s/%d" % (
        HISTDATA, sym.lower(), year)
    if month is not None:
        page += "/%d" % month
    html = get(page, tries=3).decode("utf-8", "replace")
    tk = re.search(r'id="tk"[^>]*value="([^"]+)"', html) or re.search(
        r'value="([^"]+)"[^>]*id="tk"', html)
    if not tk:
        raise Missing(page)  # no file for this period (not published yet)
    form = {"tk": tk.group(1), "date": str(year),
            "datemonth": "%d%02d" % (year, month) if month else str(year),
            "platform": "ASCII", "timeframe": "M1", "fxpair": sym.upper()}
    raw = get(HISTDATA + "/get.php", tries=3, data=urllib.parse.urlencode(form).encode(),
              headers={"Referer": page, "Origin": HISTDATA,
                       "Content-Type": "application/x-www-form-urlencoded"})
    try:
        z = zipfile.ZipFile(io.BytesIO(raw))
    except zipfile.BadZipFile:
        raise Missing(page)
    bars = {}
    for name in z.namelist():
        if not name.lower().endswith(".csv"):
            continue  # the zip also holds a status report
        for line in io.TextIOWrapper(z.open(name), "ascii"):
            f = line.strip().split(";")
            if len(f) < 5:
                continue
            t = histdata_utc(f[0])
            bars[t - t % 300] = float(f[4])  # rows in time order: keep the last close
    return sorted(bars.items())


def covers(last_t, hi):
    """True if a HistData file whose last bar opens at last_t (Unix seconds) reaches the end of
    trading on the UTC day hi. Trading stops on Friday at 17:00 New York (21:00 UTC in summer)
    and restarts on Sunday evening; on the other days it runs until midnight UTC. Twelve hours
    of slack cover holidays and early closes."""
    wd = hi.weekday()  # Monday 0 ... Sunday 6
    if wd in (4, 5):   # Friday, Saturday: the week ends on Friday at 21:00 UTC
        end = dt.datetime.combine(hi - dt.timedelta(days=wd - 4), dt.time(21), dt.timezone.utc)
    else:
        end = dt.datetime.combine(hi, dt.time(23, 55), dt.timezone.utc)
    return last_t >= end.timestamp() - 12 * 3600


def histdata_fill(a, start, last, out, man, pause):
    """Fill from HistData every UTC day in [start, last] not yet in the manifest, by year for
    past years and by month in the current year (the current month is never published)."""
    today = dt.datetime.now(dt.timezone.utc).date()
    units = [(y, None) for y in range(start.year, min(last.year, today.year - 1) + 1)]
    if last.year == today.year:
        units += [(today.year, m) for m in range(1, today.month)]
    spill = []  # bars of the last EST hours of a file fall on the next UTC day (next file)
    for y, m in units:
        lo = max(start, dt.date(y, m or 1, 1))
        hi = min(last, dt.date(y + 1, 1, 1) - dt.timedelta(days=1) if m is None else
                 (dt.date(y, m + 1, 1) if m < 12 else dt.date(y + 1, 1, 1)) - dt.timedelta(days=1))
        days = [d for d in day_range(lo, hi) if d.weekday() != 5 and d.isoformat() not in man]
        if not days:
            spill = []
            continue
        try:
            rows = histdata_unit(a["hist"], y, m)
        except Missing:
            print("  HistData has no file for %s %d%s" % (a["hist"], y, "-%02d" % m if m else ""),
                  file=sys.stderr)
            spill = []
            continue
        except IOError as e:
            print("  skipped HistData %s %d%s (%s)" % (a["hist"], y, "-%02d" % m if m else "", e),
                  file=sys.stderr)
            spill = []
            continue
        want = {d.isoformat() for d in days}
        by_day, nxt = {}, []
        for t, c in spill + rows:
            day = dt.datetime.fromtimestamp(t, dt.timezone.utc).date()
            if day > hi:
                nxt.append((t, c))
            elif day.isoformat() in want:
                by_day.setdefault(day.isoformat(), {})[t] = c
        spill = nxt
        # HistData may publish a month in parts. Only a file that reaches the end of its period
        # covers all its days; for a partial file the days from its last bar on (the last day
        # may be cut short) stay out of the manifest and are taken later from HistData again or
        # from Dukascopy.
        last_t = max(t for t, _ in rows) if rows else 0
        if nxt or covers(last_t, hi):
            done = want
        else:
            end = dt.datetime.fromtimestamp(last_t, dt.timezone.utc).date().isoformat()
            done = {d for d in want if d < end}
        by_month = {}
        for d in done:
            by_month.setdefault(d[:7], {}).update(by_day.get(d, {}))
        for mk, new in sorted(by_month.items()):
            path = os.path.join(out, mk + ".csv.gz")
            bars = read_month(path)
            bars.update(new)
            write_month(path, bars)
        for d in done:
            man[d] = (len(by_day.get(d, {})), "histdata")
        write_manifest(os.path.join(out, "manifest.csv"), man)
        print("%s %d%s: %d bars from HistData, %d of %d days%s" % (
            a["asset"], y, "-%02d" % m if m else "", sum(len(by_day.get(d, {})) for d in done),
            len(done), len(want), "" if done == want else " (file ends early)"))
        time.sleep(max(pause, 2.0))


# ----------------------------------------------------------------------------
# Cache on disk
# ----------------------------------------------------------------------------
def read_month(path):
    if not os.path.exists(path):
        return {}
    with gzip.open(path, "rt") as f:
        r = csv.reader(f)
        next(r, None)
        return {int(t): float(c) for t, c in r}


def write_month(path, bars):
    tmp = path + ".tmp"
    with gzip.open(tmp, "wt") as f:
        f.write("time,close\n")
        for t in sorted(bars):
            f.write("%d,%.10g\n" % (t, bars[t]))
    os.replace(tmp, path)


def read_manifest(path, source):
    """{date: (nbars, source)}; manifests written before the src column get the asset's source."""
    if not os.path.exists(path):
        return {}
    with open(path) as f:
        return {row["date"]: (int(row["nbars"]), row.get("src") or source)
                for row in csv.DictReader(f)}


def write_manifest(path, man):
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        f.write("date,nbars,src\n")
        for d in sorted(man):
            f.write("%s,%d,%s\n" % (d, man[d][0], man[d][1]))
    os.replace(tmp, path)


def collect(a, first, last, root, pause):
    out = os.path.join(root, "raw", a["asset"])
    os.makedirs(out, exist_ok=True)
    man_path = os.path.join(out, "manifest.csv")
    man = read_manifest(man_path, a["source"])
    start = max(first, dt.date.fromisoformat(a["start"]))
    today = dt.datetime.now(dt.timezone.utc).date()
    if a.get("hist"):
        # Before the check on partial files, a file published in parts left its missing days
        # in the manifest with no bars: drop those after the last HistData day with bars.
        hd = [d for d, (n, s) in man.items() if s == "histdata" and n > 0]
        for d in [d for d, (n, s) in man.items() if hd and s == "histdata" and n == 0 and d > max(hd)]:
            del man[d]
        histdata_fill(a, start, last, out, man, pause)
    months = sorted({month_key(d) for d in day_range(start, last)})
    for mk in months:
        days = [d for d in day_range(start, last) if month_key(d) == mk]
        todo = [d for d in days if d.isoformat() not in man]
        if a["source"] == "dukascopy":
            todo = [d for d in todo if d.weekday() != 5]  # nothing trades on Saturday (UTC)
        if not todo:
            continue
        path = os.path.join(out, mk + ".csv.gz")
        bars = read_month(path)
        y, m = map(int, mk.split("-"))
        month_done = (y, m) < (today.year, today.month) and len(todo) == len(
            [d for d in days if a["source"] != "dukascopy" or d.weekday() != 5])
        try:
            if a["source"] == "binance" and month_done and days[0].day == 1:
                rows = binance_month(a["symbol"], dt.date(y, m, 1))
                bars.update(rows)
                count = {}
                for t, _ in rows:
                    key = dt.datetime.fromtimestamp(t, dt.timezone.utc).date().isoformat()
                    count[key] = count.get(key, 0) + 1
                for d in days:
                    man[d.isoformat()] = (count.get(d.isoformat(), 0), "binance")
                todo = []
        except Missing:
            pass  # monthly file missing: fall back to the daily files
        n_ok = 0
        for d in todo:
            try:
                if a["source"] == "binance":
                    rows = binance_day(a["symbol"], d)
                else:
                    rows = dukascopy_day(a["symbol"], d, float(a["point"]))
            except Missing:
                rows = []
            except IOError as e:
                print("  skipped %s %s (%s), will retry next run" % (a["asset"], d, e), file=sys.stderr)
                continue
            if d >= today - dt.timedelta(days=1) and not rows:
                continue  # possibly not published yet: do not mark as done
            bars.update(rows)
            man[d.isoformat()] = (len(rows), a["source"])
            n_ok += 1
            time.sleep(pause)
        write_month(path, bars)
        write_manifest(man_path, man)
        print("%s %s: %d bars in cache, %d days fetched" % (a["asset"], mk, len(bars), n_ok if todo else len(days)))


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--root", default=HERE)
    p.add_argument("--from", dest="first", default="2018-01-01")
    p.add_argument("--to", dest="last", default=None, help="default: yesterday (UTC)")
    p.add_argument("--assets", default=None, help="comma-separated, default: all")
    p.add_argument("--pause", type=float, default=0.3, help="seconds between requests")
    args = p.parse_args()
    first = dt.date.fromisoformat(args.first)
    last = (dt.date.fromisoformat(args.last) if args.last else
            dt.datetime.now(dt.timezone.utc).date() - dt.timedelta(days=1))
    with open(os.path.join(HERE, "assets.csv")) as f:
        assets = list(csv.DictReader(f))
    if args.assets:
        keep = set(args.assets.split(","))
        assets = [a for a in assets if a["asset"] in keep]
    for a in assets:
        collect(a, first, last, args.root, args.pause)


if __name__ == "__main__":
    main()
