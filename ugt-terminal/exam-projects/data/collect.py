#!/usr/bin/env python3
"""Download 5-minute closing prices for the assets listed in assets.csv.

Crypto comes from the public Binance archive (5-minute klines, last trade
price). The other assets come from Dukascopy (1-minute BID candles, aggregated
here to 5 minutes; minutes without ticks are dropped).

Output, one file per asset and month:
    <root>/raw/<ASSET>/<YYYY-MM>.csv.gz   columns: time, close
time is the opening time of the 5-minute bar in Unix seconds (UTC) and close
is its last price. A manifest per asset (<root>/raw/<ASSET>/manifest.csv)
lists the days already fetched, so an interrupted run resumes where it stopped
and the daily run on the server downloads only the new days.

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
import struct
import sys
import time
import urllib.error
import urllib.request
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
UA = {"User-Agent": "Mozilla/5.0 (UGT exam-projects collector)"}
BINANCE = ["https://data.binance.vision",
           "https://s3-ap-northeast-1.amazonaws.com/data.binance.vision"]
DUKASCOPY = "https://datafeed.dukascopy.com/datafeed"


class Missing(Exception):
    """The source answered that the file does not exist (HTTP 404/403)."""


def get(url, tries=6, pause=2.0):
    """GET with retries and exponential back-off on throttling or network errors."""
    for k in range(tries):
        try:
            req = urllib.request.Request(url, headers=UA)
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


def read_manifest(path):
    if not os.path.exists(path):
        return {}
    with open(path) as f:
        return {row["date"]: int(row["nbars"]) for row in csv.DictReader(f)}


def write_manifest(path, man):
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        f.write("date,nbars\n")
        for d in sorted(man):
            f.write("%s,%d\n" % (d, man[d]))
    os.replace(tmp, path)


def collect(a, first, last, root, pause):
    out = os.path.join(root, "raw", a["asset"])
    os.makedirs(out, exist_ok=True)
    man_path = os.path.join(out, "manifest.csv")
    man = read_manifest(man_path)
    start = max(first, dt.date.fromisoformat(a["start"]))
    today = dt.datetime.now(dt.timezone.utc).date()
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
                    man[d.isoformat()] = count.get(d.isoformat(), 0)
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
            man[d.isoformat()] = len(rows)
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
