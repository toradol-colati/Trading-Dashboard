#!/usr/bin/env python3
"""SMWA 2: when the financial press writes about an asset, had StockTwits already been talking about it?

Computed once, away from the UGT server. What goes to the repository are the table of the outlets
(xn/data/smwa2_outlets.csv), the summary results/smwa2/study.json and the table of the topics
results/smwa2/topics.json; no title, no message and no name of any person is read into them.

    python3 tools/smwa2_build.py social      # StockTwits: one row for each message that names an asset
    python3 tools/smwa2_build.py news        # GDELT: tagged titles of the candidate outlets, day by day
    python3 tools/smwa2_build.py series      # hourly counts for each asset, clocks of the outlets
    python3 tools/smwa2_build.py study       # bursts, leads, moved times, sensitivity, halves
    python3 tools/smwa2_build.py words       # do the two bursts speak of the same thing (words of the messages)
    python3 tools/smwa2_build.py topics      # topics of the bursts of news (BERTopic)

Sources. StockTwits: public collection of the paper "Comprehensive records of a financial social media
platform" (bucket stocktwits-nyu), table feature_wo_messages (time of each message and the symbols it
names; 248 files, 31 GB) and table msg_info (three "important words" for each message). News: article
list of GDELT (GAL), read through xn/gdelt.py. The titles are tagged with the recogniser of UGT itself
(worker-nlp/src/nlp/ticker_ner.py), so that the rule fits what UGT will tag tomorrow.

Design, fixed before computing any lead (constants here and in xn/smwa2.py).

  * Period: 2021-02-01 (first month in which GDELT reports a time of the article different from the time
    it read it) to 2023-08-31 (last whole month of the StockTwits collection). The eight weeks before the
    start are read as well, for the usual levels. The period is confirmed on the monthly totals of the
    two sources, before any burst is computed. Halves: up to 2022-05-16 and after.
  * Outlets: the financial press. Candidates = sites with at least 20 English titles on six days spread
    over 2021 and 2022 and a word of the markets in at least a quarter of them, classified by hand in
    xn/data/smwa2_outlets.csv, plus the newsrooms and crypto sites added by name there. Kept: classes
    finance and crypto. Left out: press releases and sponsored research, chains that republish agency
    copy, stories written by a program. A title counts once for each outlet (first time its address or
    the same title of the same outlet is read).
  * Assets: those the recogniser of UGT tags (xn/smwa2.py: crypto, indices and currencies, gold, about a
    hundred companies) plus oil, silver and natural gas read from the words of the commodities section
    of UGT. Messages: the symbols of StockTwits listed in xn/smwa2.py SOCIAL.
  * Panel (added on 2026-12-24, after the monthly counts of each outlet and before any burst was
    computed). GDELT does not read the same outlets through the period: Reuters is read until the end of
    2021 and again from March 2023, Benzinga leaves for a year and a half and comes back five times
    larger, CNBC, Barron's and Kitco only appear in 2023. An outlet that enters would look like a burst
    of news for the eight weeks the usual level takes to follow it. Each series is therefore built from
    the outlets read in every month it covers (at least ten titles), with no month above three times
    their median month or below a third of it: three is the factor that defines a burst (xn/smwa2.py,
    stable_panel). All the kept outlets together are one more row of the sensitivity table.
  * Time of a title, two definitions. A, "declared": the time GDELT reports for the article when it is
    not the time of reading, is not after it and is at most 48 hours before it, for the outlets whose
    clock passes a check (at least 50 such titles, fewer than 5% of the declared times after the time of
    reading, and a tenth of the titles read within an hour of the declared time: an outlet whose clock
    is hours off never is). Only titles with such a time enter series A. B, "read": the time of the
    GDELT file in which the title first appears, for every title. B is late by construction (GDELT reads
    an article hours after it is out): it is shown to say how much of a lead is only that delay.
    Declared times start in the middle of January 2021: for series A the usual levels are computed from
    2021-02-01 only, and its first episodes can be found six weeks later.
  * Burst: an hour with at least three times the usual count and at least five titles (or messages);
    usual = median of the same hour of the week in the eight weeks before. Burst hours at most six hours
    apart are one episode; its start is the first hour. Same rule on both series, so that the larger
    series is not found earlier just because it is larger.
  * Lead of an episode of news: hours between its start and the start of the nearest episode of messages
    on the same asset within 24 hours before or after (positive: the messages come first). Classes:
    messages first, same hour, news first, a burst of messages already going on for more than a day,
    none.
  * Yardstick: the same pairing with the start of the news moved by one to eight weeks, back and forward
    (sixteen moved copies, same hour of the week). Net share of "messages first" = observed less the mean
    of the moved copies. A row "passes" when the observed share is above all sixteen moved copies.
  * Without thresholds on the messages: for every episode of news, messages of each hour from 24 before
    to 24 after its start, divided by the usual level of that hour; median over the episodes, against the
    same curve at the moved times.
  * Sensitivity: ratio 2, 3, 5; floor 3, 5, 8; the other definition of a burst (distance from the usual
    in units of spread); peak hour instead of first hour; time B; window 12 and 48 hours; messages that
    name at most three symbols. Success, as in the plan: the share of "messages first" is above the moved
    times, and the table by type keeps its sign across these variants and in the two halves.
  * On the calendar: an episode of news whose titles (first two hours) name, in at least half of the
    cases, something with a known date (results of a quarter, central bank meeting, data release; words
    in xn/smwa2.py CALENDAR). Messages before such news are waiting for it, not telling it: the rule for
    today's news uses the episodes off the calendar.
  * Same thing? For the pairs "messages first": words of the titles of the episode against the important
    words of the messages of the paired burst (first two hours of each), weighted by how rare each word
    is among the episodes of that asset; yardstick: the same titles against bursts of messages of the
    same asset at other dates. A pair "speaks of the same thing" above the 95th percentile of that
    yardstick. The lead is reported again on those pairs only. Fixed on 2026-12-24 before reading any
    word of a paired burst (xn/smwa2.py): a word is three letters or more, lower case, without the final
    s; a title or a message counts a word once; weight (1 + log count) x log((1 + documents) / (1 +
    documents with the word)), documents = bursts of messages and episodes of news of the asset; cosine;
    other dates = more than seven days away, at least twenty of them or the pair is not judged. By
    construction 5% of unrelated pairs pass: the pairs at the moved times are run through the same
    judgement and must give about that. Episodes "messages first and same thing" are then counted like
    the others: observed share against the sixteen moved copies.
  * Topics: BERTopic on the titles of the episodes of news (first two hours), names of the assets
    removed. No pretrained language model can be downloaded where this runs: the embedding is TF-IDF
    reduced to 100 dimensions (a configuration BERTopic documents); UMAP, HDBSCAN and c-TF-IDF as in the
    library. The table kept is topic, words with weights, episodes, lead: the nightly step assigns a title
    to the topic with the nearest words, without the library (xn/smwa2.py topic_of: the two hundred
    heaviest words of each topic, cosine, at least two words of the topic in the title and a distance of
    0.05 from the second nearest topic; chosen among several sizes and rules so that a topic given is
    the topic of the library 97 times in 100, at the price of leaving three titles in ten without one;
    those shares are written in the table). Fixed on 2026-12-24, after the first
    results and before any topic was computed: the topics are built on the episodes of time B (stable
    panel), because time A gives 85 episodes in all, too few to form topics; numbers of the method in
    TOPIC_CONFIG (the library's defaults, a smallest topic of 40 titles, seed 1); the words an outlet
    puts in at least a fifth of its titles are taken out of them (its name at the end of the title: seen
    in the first run, where three topics were named after an outlet); an episode takes the
    topic of most of its titles when at least half of them have one; each topic is judged like a type,
    against the sixteen moved copies, on its episodes off the calendar. Time B is late by construction:
    what is read is the difference from the moved copies and between topics, not the hours.
  * Rule for today's news: by type, from time A and the episodes off the calendar. A type gets a
    correction only if it passes in both halves; the correction is net share x median lead of the pairs
    "messages first", in hours, added to the age of the news.

Limits known before starting. The time of a title is never earlier than its first publication, in
either definition: every lead is an upper bound. GDELT reads the crypto press only in small part, and
does not read the Financial Times, the Wall Street Journal, CoinDesk or The Block: the rule reaches the
feeds of UGT by analogy. A burst of messages can be the reaction to a price, not knowledge of the news:
for the freshness of a news item the two are the same thing, for everything else they are not.
"""
from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import os
import re
import sys
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from xn import config, gdelt, smwa2  # noqa: E402
from xn.http import download  # noqa: E402
from xn.util import UTC, log, read_json, write_bytes_atomic, write_json  # noqa: E402

START = "2021-02-01"
END = "2023-08-31"
SPLIT = "2022-05-16"                # first day of the second half
LEAD_IN_DAYS = 63                   # read before START: eight weeks for the usual levels, one to spare
EPOCH = datetime(2020, 1, 1, tzinfo=UTC)

ST_BASE = "https://stocktwits-nyu.s3.amazonaws.com/dataset/v1/data/csv/"
ST_FILES = 248
OUTLETS = ROOT / "xn" / "data" / "smwa2_outlets.csv"
KEPT = ("finance", "crypto")
OWN_MAX_HOURS = 48                  # a declared time older than this is an old article read again
CLOCK_MIN = 50                      # titles with a declared time needed to judge the clock of an outlet
CLOCK_FUTURE = 0.05                 # at most this share of declared times after the time of reading
CLOCK_P10 = 60                      # minutes: a tenth of the titles must be read within an hour
DOMAIN = re.compile(rb'"domain":\s*"([^"]*)"')


def hour_index(t: datetime) -> int:
    return int((t - EPOCH).total_seconds() // 3600)


def first_day() -> date:
    return date.fromisoformat(START) - timedelta(days=LEAD_IN_DAYS)


def outlets() -> dict[str, str]:
    """domain -> class, from the table of the package."""
    with open(OUTLETS, newline="", encoding="utf-8") as f:
        return {r["domain"]: r["class"] for r in csv.DictReader(f)}


def company_symbols() -> list[str]:
    """Companies the recogniser of UGT knows (worker-nlp), without those listed in Milan only."""
    sys.path.insert(0, str(ROOT.parent / "worker-nlp" / "src"))
    from nlp.companies import COMPANY_SYMBOLS
    return sorted(s for s in COMPANY_SYMBOLS if s not in smwa2.NOT_ON_STOCKTWITS)


def study_assets() -> list[str]:
    return list(smwa2.MACRO) + list(smwa2.CRYPTO) + list(smwa2.COMMODITY) + company_symbols()


# ------------------------------------------------------------------------------------------
# social: one row for each message that names an asset
# ------------------------------------------------------------------------------------------
def _social_file(k: int) -> tuple[int, int, int]:
    """Reads file k of feature_wo_messages. Writes f_kkk.npz (id of the message, hour, asset, number of
    symbols in the message; one row for each asset named) and f_kkk.json (all messages by month)."""
    import numpy as np
    out = config.work("smwa2") / "social"
    done = out / f"f_{k:03d}.npz"
    if done.exists():
        return k, -1, -1
    assets = study_assets()
    index = {a: i for i, a in enumerate(assets)}
    symbol_asset = {s: index[a] for a in assets for s in smwa2.social_symbols(a)}
    lo = first_day().isoformat()
    hi = (date.fromisoformat(END) + timedelta(days=1)).isoformat()
    tmp = out / f".f_{k:03d}.csv"
    download(f"{ST_BASE}feature_wo_messages/feature_wo_messages_{k:03d}.csv", tmp, timeout=180)
    ids: list[int] = []
    hours: list[int] = []
    which: list[int] = []
    nsym: list[int] = []
    months: Counter = Counter()
    hour_of: dict[str, int] = {}
    rows = 0
    with open(tmp, newline="", encoding="utf-8", errors="replace") as f:
        reader = csv.reader(f)
        head = next(reader)
        if head[:3] != ["message_id", "user_id", "created_at"] or head[6] != "symbol_list":
            raise SystemExit(f"file {k}: colonne inattese {head}")
        for row in reader:
            if len(row) < 7:
                continue
            rows += 1
            t = row[2]
            months[t[:7]] += 1
            if not (lo <= t[:10] < hi):
                continue
            s = row[6]
            if len(s) < 5:
                continue
            symbols = [x.strip().strip("'\"") for x in s[1:-1].split(",")]
            found = {symbol_asset[x] for x in symbols if x in symbol_asset}
            if not found:
                continue
            key = t[:13]
            h = hour_of.get(key)
            if h is None:
                h = hour_of[key] = hour_index(datetime.strptime(key, "%Y-%m-%dT%H").replace(tzinfo=UTC))
            try:
                mid = int(row[0])
            except ValueError:
                continue
            for a in found:
                ids.append(mid)
                hours.append(h)
                which.append(a)
                nsym.append(min(len(symbols), 127))
    tmp.unlink()
    write_json(out / f"f_{k:03d}.json", {"rows": rows, "months": dict(months)})
    part = out / f".f_{k:03d}.part.npz"
    np.savez_compressed(part, id=np.array(ids, dtype=np.int64), hour=np.array(hours, dtype=np.int32),
                        asset=np.array(which, dtype=np.int16), nsym=np.array(nsym, dtype=np.int8))
    os.replace(part, done)
    return k, rows, len(ids)


def cmd_social(args) -> None:
    out = config.work("smwa2") / "social"
    out.mkdir(parents=True, exist_ok=True)
    write_json(config.work("smwa2") / "assets.json", study_assets())
    todo = [k for k in range(ST_FILES) if not (out / f"f_{k:03d}.npz").exists()]
    log(f"StockTwits: {ST_FILES - len(todo)} file già letti, {len(todo)} da leggere")
    t0 = time.time()
    n = 0
    with ProcessPoolExecutor(max_workers=args.jobs) as ex:
        for k, rows, kept in ex.map(_social_file, todo):
            n += 1
            if n % 10 == 0 or n == len(todo):
                log(f"  {n} di {len(todo)} (file {k}: {rows} messaggi, {kept} righe tenute; {time.time() - t0:.0f} s)")


# ------------------------------------------------------------------------------------------
# news: tagged titles of the candidate outlets
# ------------------------------------------------------------------------------------------
def _days(a: date, b: date) -> list[str]:
    return [(a + timedelta(days=i)).isoformat() for i in range((b - a).days + 1)]


def _news_day(day: str) -> tuple[str, int, int]:
    """One day of GDELT. Writes <day>.jsonl.gz (one line for each English title of a candidate outlet with
    at least one asset: s time of reading, d time of the article when different, o outlet, u short hash of
    the address, t title, a assets) and <day>.json (titles, titles with their own time, tagged titles,
    for each outlet)."""
    out = config.work("smwa2") / "news"
    done = out / f"{day}.json"
    if done.exists():
        return day, -1, -1
    sys.path.insert(0, str(ROOT.parent / "worker-nlp" / "src"))
    from nlp.ticker_ner import TickerNER
    ner = TickerNER()
    wanted = {d.encode() for d in outlets()}
    counts: dict[str, list[int]] = {}
    lines: list[str] = []
    seen: set[tuple[str, str]] = set()
    files = missing = 0
    for stamp, raw in gdelt.day_files(day, threads=12):
        if raw is None:
            missing += 1
            continue
        files += 1
        s_iso = f"{stamp[:4]}-{stamp[4:6]}-{stamp[6:8]}T{stamp[8:10]}:{stamp[10:12]}:{stamp[12:14]}"
        try:
            text = gzip.decompress(raw)
        except (OSError, EOFError):
            missing += 1
            continue
        for line in text.split(b"\n"):
            m = DOMAIN.search(line)          # only the lines of the outlets wanted are parsed in full
            if m is None or m.group(1) not in wanted:
                continue
            try:
                r = json.loads(line)
            except (json.JSONDecodeError, UnicodeDecodeError):
                continue
            dom = r.get("domain")
            title = r.get("title")
            if not isinstance(dom, str) or dom.encode() not in wanted or not isinstance(title, str) or r.get("lang") != "en":
                continue
            title = " ".join(title.split())
            url = str(r.get("url") or "")
            key = (dom, url)
            if not title or key in seen:
                continue
            seen.add(key)
            c = counts.setdefault(dom, [0, 0, 0])
            c[0] += 1
            d_iso = str(r.get("date") or "")[:19]
            own = d_iso != s_iso and len(d_iso) == 19
            if own:
                c[1] += 1
            assets = smwa2.assets_of(ner.extract(title), title)
            if not assets:
                continue
            c[2] += 1
            lines.append(json.dumps({"s": s_iso, "d": d_iso if own else "", "o": dom,
                                     "u": hashlib.blake2b(url.encode(), digest_size=8).hexdigest(),
                                     "t": title, "a": assets}, ensure_ascii=False, separators=(",", ":")))
    if files == 0:
        raise SystemExit(f"{day}: nessun file GDELT")
    write_bytes_atomic(out / f"{day}.jsonl.gz", gzip.compress(("\n".join(lines) + "\n").encode("utf-8"), 6))
    write_json(done, {"files": files, "missing": missing, "outlets": counts})
    return day, files, len(lines)


def cmd_news(args) -> None:
    out = config.work("smwa2") / "news"
    out.mkdir(parents=True, exist_ok=True)
    a = date.fromisoformat(args.start) if args.start else first_day()
    b = date.fromisoformat(args.end) if args.end else date.fromisoformat(END)
    todo = [d for d in _days(a, b) if not (out / f"{d}.json").exists()]
    if args.reverse:
        todo.reverse()
    log(f"GDELT: {len(_days(a, b)) - len(todo)} giorni già letti, {len(todo)} da leggere")
    t0 = time.time()
    n = 0
    with ProcessPoolExecutor(max_workers=args.jobs) as ex:
        for day, files, kept in ex.map(_news_day, todo):
            n += 1
            if n % 10 == 0 or n == len(todo):
                log(f"  {n} di {len(todo)} ({day}: {files} file, {kept} titoli tenuti; {time.time() - t0:.0f} s)")


# ------------------------------------------------------------------------------------------
# series: hourly counts for each asset, clocks of the outlets
# ------------------------------------------------------------------------------------------
def _span() -> tuple[int, int, int]:
    """(index of the first hour read, number of hours, offset of START inside the series)."""
    lo = hour_index(datetime.combine(first_day(), datetime.min.time(), tzinfo=UTC))
    end = hour_index(datetime.combine(date.fromisoformat(END) + timedelta(days=1), datetime.min.time(), tzinfo=UTC))
    return lo, end - lo, LEAD_IN_DAYS * 24


def months_between(a: date, b: date) -> list[str]:
    """Calendar months from the one of a to the one of b, as YYYY-MM."""
    out, y, m = [], a.year, a.month
    while (y, m) <= (b.year, b.month):
        out.append(f"{y}-{m:02d}")
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def _quantile(v: list[float], q: float) -> float | None:
    if not v:
        return None
    v = sorted(v)
    return v[int(q * (len(v) - 1))]


def outlet_clock(own: int, future: int, delays: list[float]) -> bool:
    """The time an outlet declares can be trusted: enough titles, almost none "after" the reading, and a
    tenth of them read within an hour (delays in minutes, of the titles not in the future)."""
    if len(delays) < CLOCK_MIN or own == 0:
        return False
    return future / own < CLOCK_FUTURE and _quantile(delays, 0.10) < CLOCK_P10


def read_news() -> list[dict]:
    """Tagged titles of the candidate outlets, in order of reading, each once for its outlet: the first
    time its address is read, and the first time in a day the outlet uses that title."""
    out = config.work("smwa2") / "news"
    rows: list[dict] = []
    seen: set[tuple[str, str]] = set()
    last: dict[tuple[str, str], str] = {}
    a, b = first_day(), date.fromisoformat(END)
    for day in _days(a, b):
        path = out / f"{day}.jsonl.gz"
        if not path.exists():
            raise SystemExit(f"manca il giorno {day}: prima `news`")
        with gzip.open(path, "rt", encoding="utf-8") as f:
            today = [json.loads(line) for line in f if line.strip()]
        today.sort(key=lambda r: r["s"])
        for r in today:
            key = (r["o"], r["u"])
            if key in seen:
                continue
            seen.add(key)
            tkey = (r["o"], r["t"].lower())
            before = last.get(tkey)
            last[tkey] = r["s"]
            if before is not None and _ts(r["s"]) - _ts(before) < timedelta(hours=24):
                continue
            rows.append(r)
    return rows


def _ts(s: str) -> datetime:
    return datetime.strptime(s, "%Y-%m-%dT%H:%M:%S").replace(tzinfo=UTC)


def cmd_series(args) -> None:
    import numpy as np
    work = config.work("smwa2")
    assets = study_assets()
    index = {a: i for i, a in enumerate(assets)}
    lo, hours, start = _span()

    # messages
    soc = np.zeros((len(assets), hours), dtype=np.int32)
    soc3 = np.zeros((len(assets), hours), dtype=np.int32)
    months: Counter = Counter()
    keys = []
    for k in range(ST_FILES):
        path = work / "social" / f"f_{k:03d}.npz"
        if not path.exists():
            raise SystemExit(f"manca il file {k} di StockTwits: prima `social`")
        z = np.load(path)
        months.update(read_json(work / "social" / f"f_{k:03d}.json")["months"])
        keys.append(z["id"].astype(np.int64) * 1000 + z["asset"].astype(np.int64))
        h = z["hour"].astype(np.int64) - lo
        ok = (h >= 0) & (h < hours)
        np.add.at(soc, (z["asset"][ok], h[ok]), 1)
        few = ok & (z["nsym"] <= 3)
        np.add.at(soc3, (z["asset"][few], h[few]), 1)
    allkeys = np.concatenate(keys)
    repeated = int(allkeys.size - np.unique(allkeys).size)
    del keys, allkeys
    log(f"messaggi: {int(soc.sum())} righe (messaggio, attività), {repeated} ripetute")
    if repeated:
        raise SystemExit("messaggi ripetuti tra i file: da togliere prima di contare")

    # titles
    cls = outlets()
    rows = read_news()
    stats: dict[str, dict] = {}
    for r in rows:
        st = stats.setdefault(r["o"], {"titles": 0, "own": 0, "future": 0, "old": 0, "delays": []})
        st["titles"] += 1
        if r["d"]:
            st["own"] += 1
            late = (_ts(r["s"]) - _ts(r["d"])).total_seconds() / 60
            if late < 0:
                st["future"] += 1
            elif late > OWN_MAX_HOURS * 60:
                st["old"] += 1
            else:
                st["delays"].append(late)
    clocks = {o: outlet_clock(st["own"], st["future"], st["delays"]) for o, st in stats.items()}
    kept = []
    by_month: dict[str, list[int]] = {}
    per_outlet: dict[str, dict[str, dict[str, int]]] = {"a": {}, "b": {}}

    def month_of(h: int) -> str:
        return (EPOCH + timedelta(hours=lo + h)).strftime("%Y-%m")

    for r in rows:
        if cls.get(r["o"]) not in KEPT:
            continue
        hb = hour_index(_ts(r["s"])) - lo
        ha = -1
        if r["d"] and clocks[r["o"]]:
            late = (_ts(r["s"]) - _ts(r["d"])).total_seconds() / 60
            if 0 <= late <= OWN_MAX_HOURS * 60:
                ha = hour_index(_ts(r["d"])) - lo
        ids = [index[a] for a in r["a"] if a in index]
        if not ids or not (0 <= hb < hours):
            continue
        m = by_month.setdefault(r["s"][:7], [0, 0])
        m[0] += 1
        c = per_outlet["b"].setdefault(r["o"], {})
        c[month_of(hb)] = c.get(month_of(hb), 0) + 1
        if 0 <= ha < hours:
            m[1] += 1
            c = per_outlet["a"].setdefault(r["o"], {})
            c[month_of(ha)] = c.get(month_of(ha), 0) + 1
        else:
            ha = -1
        kept.append({"b": hb, "a": ha, "o": r["o"], "i": ids, "t": r["t"]})
    # the outlets read all along, at a steady level: series B needs the months of the lead-in too
    whole = first_day() if first_day().day == 1 else (first_day().replace(day=1) + timedelta(days=32)).replace(day=1)
    months_b = months_between(whole, date.fromisoformat(END))             # from the first whole month read
    months_a = months_between(date.fromisoformat(START), date.fromisoformat(END))
    panel = {"a": smwa2.stable_panel(per_outlet["a"], months_a), "b": smwa2.stable_panel(per_outlet["b"], months_b)}
    in_a, in_b = set(panel["a"]), set(panel["b"])
    arr = {k: np.zeros((len(assets), hours), dtype=np.int32) for k in ("news_a", "news_b", "news_a_all", "news_b_all")}
    for r in kept:
        r["p"] = (1 if r["o"] in in_a else 0) + (2 if r["o"] in in_b else 0)
        for i in r["i"]:
            arr["news_b_all"][i, r["b"]] += 1
            if r["p"] & 2:
                arr["news_b"][i, r["b"]] += 1
            if r["a"] >= 0:
                arr["news_a_all"][i, r["a"]] += 1
                if r["p"] & 1:
                    arr["news_a"][i, r["a"]] += 1
    np.savez_compressed(work / "series.npz", soc=soc, soc3=soc3, **arr)
    write_bytes_atomic(work / "news_kept.jsonl.gz", gzip.compress(
        ("\n".join(json.dumps(r, ensure_ascii=False, separators=(",", ":")) for r in kept) + "\n").encode("utf-8"), 6))
    missing = {}
    for day in _days(first_day(), date.fromisoformat(END)):
        c = read_json(work / "news" / f"{day}.json")
        if c["missing"] > 12:
            missing[day] = c["missing"]
    table = []
    for o, st in sorted(stats.items(), key=lambda kv: -kv[1]["titles"]):
        table.append({"outlet": o, "class": cls.get(o, ""), "titles": st["titles"], "own": st["own"], "future": st["future"],
                      "old": st["old"], "p10": _quantile(st["delays"], 0.10), "p50": _quantile(st["delays"], 0.50),
                      "clock": bool(clocks[o])})
    msg_month = {m: int(v) for m, v in sorted(months.items())}
    tracked: dict[str, int] = {}
    month_of_hour = [(EPOCH + timedelta(hours=lo + h)).strftime("%Y-%m") for h in range(0, hours, 24)]
    per_day = soc.sum(axis=0).reshape(-1, 24).sum(axis=1)
    for m, v in zip(month_of_hour, per_day):
        tracked[m] = tracked.get(m, 0) + int(v)
    panel_months = {k: {m: int(sum(per_outlet[k].get(o, {}).get(m, 0) for o in panel[k])) for m in ms}
                    for k, ms in (("a", months_a), ("b", months_b))}
    write_json(work / "series.json", {
        "assets": assets, "lo": lo, "hours": hours, "start": start, "outlets": table,
        "months": {"messages_all": msg_month, "messages_assets": tracked, "titles": by_month, "panel_a": panel_months["a"], "panel_b": panel_months["b"]},
        "panel": {"a": panel["a"], "b": panel["b"], "min": smwa2.PANEL_MIN, "band": smwa2.PANEL_BAND,
                  "titles_a": int(sum(1 for r in kept if r["a"] >= 0 and r["p"] & 1)),
                  "titles_b": int(sum(1 for r in kept if r["p"] & 2)),
                  "left_out": sorted(o for o in per_outlet["b"] if o not in in_b)},
        "days_with_missing_files": missing,
        "totals": {"titles_read": len(rows), "titles_kept": len(kept), "titles_a": int(sum(1 for r in kept if r["a"] >= 0)),
                   "messages": int(soc.sum())},
    })
    good = [t for t in table if t["class"] in KEPT]
    log(f"titoli: {len(rows)} letti una volta, {len(kept)} delle testate tenute, {sum(1 for r in kept if r['a'] >= 0)} con l'ora dichiarata; "
        f"testate tenute {len(good)}, con orologio valido {sum(1 for t in good if t['clock'])}")
    log(f"testate lette tutto il periodo a livello stabile: {len(panel['b'])} per l'ora di lettura ({sum(1 for r in kept if r['p'] & 2)} titoli), "
        f"{len(panel['a'])} per l'ora dichiarata ({sum(1 for r in kept if r['a'] >= 0 and r['p'] & 1)} titoli)")


# ------------------------------------------------------------------------------------------
# study: bursts, leads, moved times, sensitivity, halves
# ------------------------------------------------------------------------------------------
MAIN = {"time": "a", "ratio": smwa2.RATIO, "floor": smwa2.FLOOR, "rule": "ratio", "anchor": "start",
        "window": smwa2.WINDOW, "social": "soc", "panel": "stable"}
VARIANTS = [
    ("regola principale", {}),
    ("soglia a 2 volte il solito", {"ratio": 2.0}),
    ("soglia a 5 volte il solito", {"ratio": 5.0}),
    ("almeno 3 nell'ora", {"floor": 3}),
    ("almeno 8 nell'ora", {"floor": 8}),
    ("picco come distanza dal solito", {"rule": "z", "ratio": 4.0}),
    ("ora del massimo invece dell'inizio", {"anchor": "peak"}),
    ("ora di lettura di GDELT", {"time": "b"}),
    ("finestra di 12 ore", {"window": 12}),
    ("finestra di 48 ore", {"window": 48}),
    ("messaggi con al più tre simboli", {"social": "soc3"}),
    ("tutte le testate tenute, anche quelle lette solo a tratti", {"panel": "all"}),
    ("tutte le testate tenute, ora di lettura di GDELT", {"panel": "all", "time": "b"}),
]
SHIFTS = [k for k in range(-8, 9) if k != 0]        # weeks by which the start of the news is moved
MIN_ROW = 30                                         # episodes needed for a row to be judged
SPAN = 24                                            # hours before and after, in the curve without thresholds


def load_series() -> dict:
    import numpy as np
    work = config.work("smwa2")
    meta = read_json(work / "series.json")
    if meta is None:
        raise SystemExit("prima `series`")
    z = np.load(work / "series.npz")
    meta.update({k: z[k] for k in ("soc", "soc3", "news_a", "news_b", "news_a_all", "news_b_all")})
    return meta


def titles_by_hour(time_key: str, panel: str = "stable") -> dict[tuple[int, int], list[str]]:
    """Titles of each asset and hour, from the outlets of the series asked for."""
    bit = {"a": 1, "b": 2}[time_key]
    out: dict[tuple[int, int], list[str]] = {}
    with gzip.open(config.work("smwa2") / "news_kept.jsonl.gz", "rt", encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            r = json.loads(line)
            h = r[time_key]
            if h < 0 or (panel != "all" and not r["p"] & bit):
                continue
            for i in r["i"]:
                out.setdefault((i, h), []).append(r["t"])
    return out


def find(row, v: dict, lo: int = 0) -> list[dict]:
    counts = row.tolist()
    return smwa2.episodes(smwa2.burst_hours(counts, v["ratio"], v["floor"], lo, v["rule"]), counts)


def analyse(series: dict, v: dict, titles: dict | None = None) -> list[dict]:
    """One row for each episode of news inside the period: asset, type, half, start, lead and class, the
    same for each of the sixteen moved copies (None when the moved time falls outside the period), and
    whether it is on the calendar."""
    assets, hours, start = series["assets"], series["hours"], series["start"]
    split = start + (date.fromisoformat(SPLIT) - date.fromisoformat(START)).days * 24
    news, soc = series["news_" + v["time"] + ("_all" if v["panel"] == "all" else "")], series[v["social"]]
    key, window = v["anchor"], v["window"]
    last = hours - window                    # an episode needs its whole "after" inside the data
    news_lo = start if v["time"] == "a" else 0          # declared times exist from the start of the period only
    out = []
    for i, asset in enumerate(assets):
        eps = find(news[i], v, news_lo)
        if not eps:
            continue
        s_eps = find(soc[i], v)
        marks = [e[key] for e in s_eps]
        for e in eps:
            if not (start <= e["start"] and e[key] < last):
                continue
            t = e[key]
            p = smwa2.pair(t, s_eps, marks, window, key)
            moved = []
            for k in SHIFTS:
                t2 = t + smwa2.WEEK * k
                if t2 < start or t2 >= last:
                    moved.append(None)
                    continue
                q = smwa2.pair(t2, s_eps, marks, window, key)
                moved.append((smwa2.lead_class(q), q["lead"], q["match"]))
            row = {"asset": i, "type": smwa2.asset_type(asset), "half": 1 if e["start"] < split else 2,
                   "start": e["start"], "t": t, "hours": e["hours"], "lead": p["lead"], "class": smwa2.lead_class(p),
                   "match": p["match"], "moved": moved}
            if titles is not None:
                row["cal"] = smwa2.on_calendar(titles.get((i, e["start"]), []) + titles.get((i, e["start"] + 1), []))
            out.append(row)
    return out


def summary(eps: list[dict]) -> dict:
    """Shares of each class, observed and at the moved times; net shares; median lead of "messages first"."""
    n = len(eps)
    obs = Counter(e["class"] for e in eps)
    per_shift = []
    for j in range(len(SHIFTS)):
        cls = [e["moved"][j][0] for e in eps if e["moved"][j] is not None]
        if len(cls) >= max(1, n // 4):
            c = Counter(cls)
            per_shift.append({k: c[k] / len(cls) for k in smwa2.CLASSES})
    share = {k: (obs[k] / n if n else None) for k in smwa2.CLASSES}
    moved = {k: (sum(x[k] for x in per_shift) / len(per_shift) if per_shift else None) for k in smwa2.CLASSES}
    leads = sorted(e["lead"] for e in eps if e["class"] == "social")
    ahead = sorted(-e["lead"] for e in eps if e["class"] == "news")
    out = {"n": n, "share": share, "moved": moved, "copies": len(per_shift),
           "moved_max_social": max((x["social"] for x in per_shift), default=None),
           "moved_min_social": min((x["social"] for x in per_shift), default=None),
           "pairs_social": len(leads), "lead_median": _quantile(leads, 0.5), "lead_q1": _quantile(leads, 0.25),
           "lead_q3": _quantile(leads, 0.75), "news_ahead_median": _quantile(ahead, 0.5), "judged": n >= MIN_ROW and bool(per_shift)}
    if out["judged"]:
        out["net_social"] = share["social"] - moved["social"]
        out["net_news"] = share["news"] - moved["news"]
        out["advantage"] = out["net_social"] - out["net_news"]
        out["passes"] = share["social"] > out["moved_max_social"]
    else:
        out.update({"net_social": None, "net_news": None, "advantage": None, "passes": False})
    return out


def by_type(eps: list[dict]) -> dict:
    out = {"tutte": summary(eps)}
    for t in smwa2.TYPES:
        out[t] = summary([e for e in eps if e["type"] == t])
    return out


def histogram(eps: list[dict], window: int) -> dict:
    """Episodes for each lead from -window to +window: observed, and the mean of the moved copies."""
    obs = Counter(e["lead"] for e in eps if e["lead"] is not None)
    moved: Counter = Counter()
    for e in eps:
        for m in e["moved"]:
            if m is not None and m[1] is not None:
                moved[m[1]] += 1
    xs = list(range(-window, window + 1))
    return {"lead": xs, "observed": [obs[x] for x in xs], "moved": [moved[x] / len(SHIFTS) for x in xs]}


def profile(series: dict, eps: list[dict], which: str = "soc") -> dict:
    """Messages around the start of an episode of news, divided by the usual level of each hour
    ((count + 1) / (usual + 1)); median over the episodes, and the same at the moved times."""
    import numpy as np
    soc = series[which].astype(np.float64)
    hours = series["hours"]
    xs = list(range(-SPAN, SPAN + 1))
    cache: dict[int, object] = {}

    def ratio(i: int):
        if i not in cache:
            row = soc[i]
            stack = np.full((smwa2.BASE_WEEKS, hours), np.nan)
            for j in range(1, smwa2.BASE_WEEKS + 1):
                stack[j - 1, smwa2.WEEK * j:] = row[:-smwa2.WEEK * j]
            cache[i] = (row + 1.0) / (np.nanmedian(stack, axis=0) + 1.0)
        return cache[i]

    real, moved = [], []
    for e in eps:
        r = ratio(e["asset"])
        t = e["t"]
        if t - SPAN >= smwa2.WEEK * smwa2.BASE_WEEKS and t + SPAN < hours:
            real.append(r[t - SPAN:t + SPAN + 1])
        for k, m in zip(SHIFTS, e["moved"]):
            t2 = t + smwa2.WEEK * k
            if m is not None and t2 - SPAN >= smwa2.WEEK * smwa2.BASE_WEEKS and t2 + SPAN < hours:
                moved.append(r[t2 - SPAN:t2 + SPAN + 1])
    if len(real) < MIN_ROW or not moved:
        return {"hour": xs, "observed": None, "moved": None, "n": len(real)}
    real, moved = np.array(real), np.array(moved)
    return {"hour": xs, "n": len(real), "observed": np.median(real, axis=0).tolist(), "moved": np.median(moved, axis=0).tolist(),
            "above_double": (real >= 2).mean(axis=0).tolist(), "moved_above_double": (moved >= 2).mean(axis=0).tolist()}


def cmd_study(args) -> None:
    series = load_series()
    assets = series["assets"]
    out: dict = {"generated": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"), "period": [START, END], "split": SPLIT,
                 "design": {"ratio": smwa2.RATIO, "floor": smwa2.FLOOR, "base_weeks": smwa2.BASE_WEEKS, "merge_gap": smwa2.MERGE_GAP,
                            "window": smwa2.WINDOW, "shifts": len(SHIFTS), "min_row": MIN_ROW, "own_max_hours": OWN_MAX_HOURS}}
    t = series["totals"]
    kept = [o for o in series["outlets"] if o["class"] in KEPT]
    out["sources"] = {
        "titles_read": t["titles_read"], "titles_kept": t["titles_kept"], "titles_a": t["titles_a"], "messages": t["messages"],
        "outlets_kept": len(kept), "outlets_clock": sum(1 for o in kept if o["clock"]),
        "assets": {ty: sum(1 for a in assets if smwa2.asset_type(a) == ty) for ty in smwa2.TYPES},
        "months": series["months"], "days_with_missing_files": len(series["days_with_missing_files"]),
        "outlets": [{k: o[k] for k in ("outlet", "class", "titles", "own", "future", "p10", "p50", "clock")} for o in kept[:60]],
    }
    out["sources"]["panel"] = series["panel"]
    titles = {(k, p): titles_by_hour(k, p) for k in ("a", "b") for p in ("stable", "all")}
    variants = []
    main_eps = None
    for name, change in VARIANTS:
        v = dict(MAIN, **change)
        eps = analyse(series, v, titles[(v["time"], v["panel"])])
        off = [e for e in eps if not e["cal"]]
        variants.append({"name": name, "all": by_type(eps), "off": by_type(off)})
        log(f"{name}: {len(eps)} episodi di notizie, {len(off)} fuori calendario; messaggi prima "
            f"{variants[-1]['off']['tutte']['share']['social']}, a orari spostati {variants[-1]['off']['tutte']['moved']['social']}")
        if not change:
            main_eps = eps
    out["variants"] = variants
    eps = main_eps
    off = [e for e in eps if not e["cal"]]
    on = [e for e in eps if e["cal"]]
    out["main"] = {
        "all": by_type(eps), "off": by_type(off), "on": by_type(on),
        "half1": by_type([e for e in off if e["half"] == 1]), "half2": by_type([e for e in off if e["half"] == 2]),
        "histogram": histogram(off, MAIN["window"]),
        "profile": {"tutte": profile(series, off), **{ty: profile(series, [e for e in off if e["type"] == ty]) for ty in smwa2.TYPES}},
        "profile_on": profile(series, on),
    }
    rows = []
    for i, a in enumerate(assets):
        mine = [e for e in off if e["asset"] == i]
        if len(mine) >= MIN_ROW:
            s = summary(mine)
            rows.append({"asset": a, "type": smwa2.asset_type(a), "n": s["n"], "social": s["share"]["social"], "moved": s["moved"]["social"],
                         "news": s["share"]["news"], "moved_news": s["moved"]["news"], "lead_median": s["lead_median"], "passes": s["passes"]})
    out["assets"] = sorted(rows, key=lambda r: -r["n"])
    rule = {}
    for ty in smwa2.TYPES:
        whole, h1, h2 = out["main"]["off"][ty], out["main"]["half1"][ty], out["main"]["half2"][ty]
        ok = bool(whole["passes"] and h1["passes"] and h2["passes"])
        rule[ty] = {"applies": ok, "n": whole["n"], "net_social": whole["net_social"], "lead_median": whole["lead_median"],
                    "hours": (whole["net_social"] * whole["lead_median"]) if ok and whole["lead_median"] is not None else 0.0,
                    "share_social": whole["share"]["social"], "moved_social": whole["moved"]["social"],
                    "passes": [bool(whole["passes"]), bool(h1["passes"]), bool(h2["passes"])]}
    out["rule"] = rule
    old = read_json(config.RESULTS / "smwa2" / "study.json") or {}
    for k in ("words", "topics"):
        if k in old:
            out[k] = old[k]
    write_json(config.work("smwa2") / "episodes.json", [{k: e[k] for k in ("asset", "type", "half", "start", "t", "hours", "lead", "class", "match", "cal")} for e in eps])
    write_json(config.RESULTS / "smwa2" / "study.json", out)
    for ty in ("tutte",) + smwa2.TYPES:
        s = out["main"]["off"][ty]
        log(f"  {ty}: {s['n']} episodi; messaggi prima {s['share']['social']}, spostati {s['moved']['social']} (max {s['moved_max_social']}); "
            f"notizie prima {s['share']['news']}, spostati {s['moved']['news']}; anticipo mediano {s['lead_median']} h; passa {s['passes']}")


# ------------------------------------------------------------------------------------------
# words: do the burst of news and the burst of messages speak of the same thing?
# ------------------------------------------------------------------------------------------
MSG_FILES = 66
WORD_VARIANTS = ("regola principale", "ora di lettura di GDELT", "tutte le testate tenute, anche quelle lette solo a tratti")
PAIRED = ("social", "same", "news")
_WANTED: set[int] = set()


def social_bursts(series: dict) -> list[list[dict]]:
    return [find(series["soc"][i], MAIN) for i in range(len(series["assets"]))]


def _wanted_ids(series: dict, bursts: list[list[dict]]):
    """(id of the message, asset, index of the burst) for the messages of the first hours of every burst."""
    import numpy as np
    work = config.work("smwa2")
    path = work / "words" / "ids.npz"
    if path.exists():
        z = np.load(path)
        return z["id"], z["asset"], z["burst"]
    hours, lo = series["hours"], series["lo"]
    cell = np.full((len(series["assets"]), hours), -1, dtype=np.int32)
    for i, eps in enumerate(bursts):
        for j, e in enumerate(eps):
            cell[i, e["start"]:min(e["start"] + smwa2.WORD_HOURS, hours)] = j
    ids, which, burst = [], [], []
    for k in range(ST_FILES):
        z = np.load(work / "social" / f"f_{k:03d}.npz")
        h = z["hour"].astype(np.int64) - lo
        ok = (h >= 0) & (h < hours)
        a = z["asset"][ok].astype(np.int64)
        j = cell[a, h[ok]]
        keep = j >= 0
        ids.append(z["id"][ok][keep])
        which.append(a[keep].astype(np.int16))
        burst.append(j[keep])
    ids, which, burst = np.concatenate(ids), np.concatenate(which), np.concatenate(burst)
    tmp = work / "words" / ".ids.part.npz"
    np.savez_compressed(tmp, id=ids, asset=which, burst=burst)
    os.replace(tmp, path)
    return ids, which, burst


def _words_init(path: str) -> None:
    import numpy as np
    global _WANTED
    _WANTED = set(np.unique(np.load(path)["id"]).tolist())


def _words_file(k: int) -> tuple[int, int, int]:
    """Reads file k of msg_info and keeps the important words of the wanted messages (w_kk.json.gz)."""
    out = config.work("smwa2") / "words"
    done = out / f"w_{k:02d}.json.gz"
    if done.exists():
        return k, -1, -1
    tmp = out / f".w_{k:02d}.csv"
    download(f"{ST_BASE}msg_info/msg_info_{k:02d}.csv", tmp, timeout=300)
    found: dict[int, list[str]] = {}
    rows = 0
    with open(tmp, newline="", encoding="utf-8", errors="replace") as f:
        reader = csv.reader(f)
        head = next(reader)
        if head != ["message_id", "length", "important_words"]:
            raise SystemExit(f"msg_info {k}: colonne inattese {head}")
        for row in reader:
            rows += 1
            if len(row) != 3:
                continue
            try:
                mid = int(row[0])
            except ValueError:
                continue
            if mid in _WANTED:
                s = row[2]
                found[mid] = [x.strip().strip("'\"") for x in s[1:-1].split(",")] if len(s) > 2 else []
    tmp.unlink()
    write_bytes_atomic(done, gzip.compress(json.dumps(found, separators=(",", ":")).encode("utf-8"), 6))
    return k, rows, len(found)


def _words_stats(eps: list[dict], verdict: dict, placebo: dict) -> dict:
    """For the pairs of each class: how many speak of the same thing, against the pairs at the moved
    times. Then, over the episodes: messages first AND same thing, observed and in each moved copy."""
    out: dict = {"n": len(eps)}
    for c in PAIRED:
        mine = [e for e in eps if e["class"] == c]
        judged = [e for e in mine if verdict.get(e["id"]) is not None]
        same = [e for e in judged if verdict[e["id"]]]
        pj = ps = 0
        for e in eps:
            for j, m in enumerate(e["moved"]):
                if m is not None and m[0] == c:
                    r = placebo.get((e["id"], j))
                    if r is not None:
                        pj += 1
                        ps += 1 if r else 0
        row = {"pairs": len(mine), "judged": len(judged), "same": len(same), "share": len(same) / len(judged) if judged else None,
               "moved_judged": pj, "moved_same": ps, "moved_share": ps / pj if pj else None}
        if c == "social":
            row["lead_median_same"] = _quantile(sorted(e["lead"] for e in same), 0.5)
            row["lead_median_judged"] = _quantile(sorted(e["lead"] for e in judged), 0.5)
        out[c] = row
    n = len(eps)
    first = sum(1 for e in eps if e["class"] == "social" and verdict.get(e["id"]))
    copies = []
    for j in range(len(SHIFTS)):
        have = [e for e in eps if e["moved"][j] is not None]
        if len(have) >= max(1, n // 4):
            copies.append(sum(1 for e in have if e["moved"][j][0] == "social" and placebo.get((e["id"], j))) / len(have))
    out["first_and_same"] = first / n if n else None
    out["moved_first_and_same"] = sum(copies) / len(copies) if copies else None
    out["moved_max_first_and_same"] = max(copies, default=None)
    out["copies"] = len(copies)
    out["judged"] = n >= MIN_ROW and bool(copies)
    out["passes"] = bool(out["judged"] and out["first_and_same"] > out["moved_max_first_and_same"])
    return out


def cmd_words(args) -> None:
    import numpy as np
    series = load_series()
    work = config.work("smwa2")
    (work / "words").mkdir(parents=True, exist_ok=True)
    bursts = social_bursts(series)
    ids, which, burst = _wanted_ids(series, bursts)
    log(f"raffiche di messaggi: {sum(len(b) for b in bursts)}; messaggi delle prime {smwa2.WORD_HOURS} ore: {np.unique(ids).size}")

    todo = [k for k in range(MSG_FILES) if not (work / "words" / f"w_{k:02d}.json.gz").exists()]
    if todo:
        log(f"parole dei messaggi: {MSG_FILES - len(todo)} file già letti, {len(todo)} da leggere")
        t0 = time.time()
        with ProcessPoolExecutor(max_workers=args.jobs, initializer=_words_init, initargs=(str(work / "words" / "ids.npz"),)) as ex:
            for n, (k, rows, kept) in enumerate(ex.map(_words_file, todo), 1):
                if n % 6 == 0 or n == len(todo):
                    log(f"  {n} di {len(todo)} (file {k}: {rows} righe, {kept} tenute; {time.time() - t0:.0f} s)")

    # documents of the bursts of messages
    where: dict[int, list[tuple[int, int]]] = {}
    for m, a, j in zip(ids.tolist(), which.tolist(), burst.tolist()):
        where.setdefault(m, []).append((a, j))
    docs: list[list[Counter]] = [[Counter() for _ in b] for b in bursts]
    with_words = 0
    for k in range(MSG_FILES):
        with gzip.open(work / "words" / f"w_{k:02d}.json.gz", "rt", encoding="utf-8") as f:
            found = json.load(f)
        for mid, words in found.items():
            toks = set(smwa2.tokens(" ".join(words)))
            with_words += 1
            for a, j in where.get(int(mid), ()):
                docs[a][j].update(toks)
    n_bursts = sum(len(b) for b in bursts)
    n_docs = sum(1 for d in docs for x in d if x)
    log(f"messaggi con le parole: {with_words} di {len(where)}; raffiche con almeno una parola: {n_docs} di {n_bursts}")

    far = smwa2.OTHER_DAYS * 24
    out_variants = []
    for name, change in VARIANTS:
        if name not in WORD_VARIANTS:
            continue
        v = dict(MAIN, **change)
        titles = titles_by_hour(v["time"], v["panel"])
        eps = analyse(series, v, titles)
        for n, e in enumerate(eps):
            e["id"] = n
        verdict: dict[int, bool | None] = {}
        placebo: dict[tuple[int, int], bool | None] = {}
        by_asset: dict[int, list[dict]] = {}
        for e in eps:
            by_asset.setdefault(e["asset"], []).append(e)
        for i, mine in by_asset.items():
            news_docs = [smwa2.document(t for h in range(e["start"], e["start"] + smwa2.WORD_HOURS) for t in titles.get((i, h), [])) for e in mine]
            idf = smwa2.rarity(list(docs[i]) + news_docs)
            ws = [smwa2.weighted(d, idf) for d in docs[i]]
            starts = [b["start"] for b in bursts[i]]
            for e, nd in zip(mine, news_docs):
                wn = smwa2.weighted(nd, idf)
                wanted = {e["match"]} if e["class"] in PAIRED else set()
                wanted |= {m[2] for m in e["moved"] if m is not None and m[0] in PAIRED}
                if not wanted or not wn:
                    continue
                sims = [smwa2.cosine(wn, w) if w else None for w in ws]
                if e["class"] in PAIRED and sims[e["match"]] is not None:
                    others = [x for x, st in zip(sims, starts) if x is not None and abs(st - e["t"]) > far]
                    verdict[e["id"]] = smwa2.same_thing(sims[e["match"]], others)
                for j, (k, m) in enumerate(zip(SHIFTS, e["moved"])):
                    if m is None or m[0] not in PAIRED or sims[m[2]] is None:
                        continue
                    t2 = e["t"] + smwa2.WEEK * k
                    others = [x for x, st in zip(sims, starts) if x is not None and abs(st - e["t"]) > far and abs(st - t2) > far]
                    placebo[(e["id"], j)] = smwa2.same_thing(sims[m[2]], others)
        off = [e for e in eps if not e["cal"]]
        row = {"name": name}
        for label, group in (("off", off), ("all", eps)):
            row[label] = {"tutte": _words_stats(group, verdict, placebo),
                          **{ty: _words_stats([e for e in group if e["type"] == ty], verdict, placebo) for ty in smwa2.TYPES}}
        out_variants.append(row)
        s_ = row["off"]["tutte"]
        log(f"{name}: coppie 'messaggi prima' giudicate {s_['social']['judged']}, stessa cosa {s_['social']['same']} "
            f"({s_['social']['share']}); a orari spostati {s_['social']['moved_share']}; 'notizie prima' {s_['news']['share']} "
            f"(spostati {s_['news']['moved_share']}); episodi con messaggi prima e stessa cosa {s_['first_and_same']} "
            f"contro {s_['moved_first_and_same']} (max {s_['moved_max_first_and_same']})")
    study = read_json(config.RESULTS / "smwa2" / "study.json")
    if study is None:
        raise SystemExit("prima `study`")
    study["words"] = {"generated": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"), "hours": smwa2.WORD_HOURS,
                      "other_days": smwa2.OTHER_DAYS, "others_min": smwa2.OTHERS_MIN, "quantile": smwa2.SAME_QUANTILE,
                      "bursts": n_bursts, "bursts_with_words": n_docs, "messages": len(where), "messages_with_words": with_words,
                      "variants": out_variants}
    write_json(config.RESULTS / "smwa2" / "study.json", study)


# ------------------------------------------------------------------------------------------
# topics: what the bursts of news are about (BERTopic)
# ------------------------------------------------------------------------------------------
TOPIC_SERIES = {"time": "b"}            # the series with enough episodes to form topics (see the design)
TOPIC_CONFIG = {"tfidf_min_df": 3, "tfidf_max_df": 0.5, "svd": 100, "umap_neighbors": 15, "umap_components": 5,
                "min_cluster_size": 40, "words_min_df": 5, "top_n_words": 20, "seed": 1}
TOPIC_VECTOR = 200                      # heaviest words of a topic kept for the nightly step, which has no library
TOPIC_WORD = smwa2.TOPIC_WORD           # a word as the library counts it
SIGNATURE_MIN = 30                      # titles of an outlet needed to look for its signature
SIGNATURE_SHARE = 0.2                   # a word in at least this share of the titles of an outlet is its signature
# names the recogniser finds through a pattern and not through its list, and the words of the commodities
EXTRA_NAMES = ("Apple", "Amazon", "Meta", "Intel", "Oracle",
               "Visa", "Mastercard", "MicroStrategy", "Strategy", "Circle", "Citi", "Citigroup", "Disney", "Merck", "Ford",
               "GM", "General Motors", "Generali", "Leonardo", "oil", "crude", "Brent", "WTI", "silver", "natural gas",
               "dollar", "euro", "yen", "pound", "sterling", "S&P", "Dow", "Dow Jones", "Wall Street")


def asset_names() -> re.Pattern:
    """The names under which the recogniser of UGT finds an asset, to take them out of the titles: a topic
    is what happens, not to whom."""
    sys.path.insert(0, str(ROOT.parent / "worker-nlp" / "src"))
    from nlp.companies import COMPANY_NAMES
    from nlp.ticker_ner import TickerNER
    ner = TickerNER()
    names = {n for v in COMPANY_NAMES.values() for n in v} | set(COMPANY_NAMES) | set(ner.aliases) | set(ner.whitelist) | set(EXTRA_NAMES)
    ordered = sorted(names, key=len, reverse=True)
    return re.compile(r"(?<!\w)(?:" + "|".join(map(re.escape, ordered)) + r")(?:'s)?(?!\w)", re.I)


def topic_documents(series: dict) -> tuple[list[dict], list[str], list[list[int]], int]:
    """Episodes of news of the series of the topics, the distinct titles of their first hours (names of
    the assets and signature of the outlet taken out) and, for each episode, which of them are its own."""
    v = dict(MAIN, **TOPIC_SERIES)
    titles = titles_by_hour(v["time"], v["panel"])
    eps = analyse(series, v, titles)
    strip = asset_names()
    outlet_of: dict[str, str] = {}
    with gzip.open(config.work("smwa2") / "news_kept.jsonl.gz", "rt", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                r = json.loads(line)
                outlet_of.setdefault(r["t"], r["o"])
    raw: list[list[str]] = [[t for h in range(e["start"], e["start"] + smwa2.WORD_HOURS) for t in titles.get((e["asset"], h), [])] for e in eps]
    cleaned = {t: " ".join(strip.sub(" ", t).lower().split()) for mine in raw for t in mine}
    # the signature of an outlet: words it puts in at least a fifth of its titles ("- BNN Bloomberg")
    per_outlet: dict[str, list[set[str]]] = {}
    for t, clean in cleaned.items():
        per_outlet.setdefault(outlet_of.get(t, ""), []).append(set(TOPIC_WORD.findall(clean)))
    signature = {}
    for o, sets in per_outlet.items():
        if len(sets) >= SIGNATURE_MIN:
            df = Counter(w for ws in sets for w in ws)
            signature[o] = {w for w, n in df.items() if n >= SIGNATURE_SHARE * len(sets)}
    docs: list[str] = []
    index: dict[str, int] = {}
    members: list[list[int]] = []
    for mine_raw in raw:
        mine = []
        for t in mine_raw:
            sig = signature.get(outlet_of.get(t, ""), ())
            clean = " ".join(w for w in TOPIC_WORD.findall(cleaned[t]) if w not in sig)
            if len(clean) < 12:
                continue
            if clean not in index:
                index[clean] = len(docs)
                docs.append(clean)
            mine.append(index[clean])
        members.append(mine)
    return eps, docs, members, sum(1 for x in signature.values() if x)


def topic_model(docs: list[str]):
    """BERTopic with the embedding the library documents for when no language model is at hand."""
    from bertopic import BERTopic
    from hdbscan import HDBSCAN
    from sklearn.decomposition import TruncatedSVD
    from sklearn.feature_extraction.text import CountVectorizer, TfidfVectorizer
    from sklearn.pipeline import make_pipeline
    from umap import UMAP

    c = TOPIC_CONFIG
    embed = make_pipeline(TfidfVectorizer(stop_words="english", ngram_range=(1, 2), min_df=c["tfidf_min_df"], max_df=c["tfidf_max_df"],
                                          sublinear_tf=True), TruncatedSVD(c["svd"], random_state=c["seed"]))
    model = BERTopic(embedding_model=embed,
                     umap_model=UMAP(n_neighbors=c["umap_neighbors"], n_components=c["umap_components"], min_dist=0.0, metric="cosine",
                                     random_state=c["seed"]),
                     hdbscan_model=HDBSCAN(min_cluster_size=c["min_cluster_size"], metric="euclidean", cluster_selection_method="eom",
                                           prediction_data=True),
                     vectorizer_model=CountVectorizer(stop_words="english", ngram_range=(1, 2), min_df=c["words_min_df"]),
                     top_n_words=c["top_n_words"], calculate_probabilities=False, verbose=False)
    assigned, _ = model.fit_transform(docs)
    return model, assigned


def cmd_topics(args) -> None:
    c = TOPIC_CONFIG
    series = load_series()
    v = dict(MAIN, **TOPIC_SERIES)
    eps, docs, members, signed = topic_documents(series)
    log(f"episodi di notizie: {len(eps)}; titoli distinti delle prime {smwa2.WORD_HOURS} ore: {len(docs)}; "
        f"testate con una firma tolta dai titoli: {signed}")
    model, assigned = topic_model(docs)
    sizes = Counter(assigned)
    log(f"temi: {len([k for k in sizes if k >= 0])}; titoli fuori da ogni tema: {sizes.get(-1, 0)} di {len(docs)}")

    # an episode takes the topic of most of its titles, when at least half of them have one
    of_episode = []
    for mine in members:
        got = Counter(assigned[d] for d in mine if assigned[d] >= 0)
        if not got or 2 * sum(got.values()) < len(mine):
            of_episode.append(-1)
        else:
            top = max(got.values())
            of_episode.append(min(k for k, n in got.items() if n == top))
    vocab = model.vectorizer_model.get_feature_names_out()
    weights = model.c_tf_idf_.tocsr()
    first = 1 if -1 in sizes else 0                     # the first row of the matrix is the titles outside every topic

    def vector_of(k: int) -> list[list]:
        row = weights.getrow(k + first)
        order = sorted(zip(row.data.tolist(), row.indices.tolist()), reverse=True)[:TOPIC_VECTOR]
        return [[str(vocab[i]), round(x, 5)] for x, i in order if x > 0]

    rows = []
    for k in sorted(x for x in sizes if x >= 0):
        mine = [e for e, t in zip(eps, of_episode) if t == k]
        off = [e for e in mine if not e["cal"]]
        st = summary(off)
        types = Counter(e["type"] for e in mine)
        rows.append({"id": int(k), "words": [[w, round(float(x), 5)] for w, x in model.get_topic(k) if w][:c["top_n_words"]],
                     "vector": vector_of(k),
                     "titles": int(sizes[k]), "episodes": len(mine), "off_calendar": len(off), "on_calendar": len(mine) - len(off),
                     "types": {t: types.get(t, 0) for t in smwa2.TYPES}, "social": st["share"]["social"], "moved": st["moved"]["social"],
                     "moved_max": st["moved_max_social"], "news": st["share"]["news"], "moved_news": st["moved"]["news"],
                     "lead_median": st["lead_median"], "judged": st["judged"], "passes": st["passes"]})
    rows.sort(key=lambda r: -r["episodes"])
    # the nightly step has no library: how often do the words alone give a title the topic the library gave it?
    index_ = smwa2.topic_index(rows)
    guess = [smwa2.topic_of(d, index_) for d in docs]
    inside = [(g, a) for g, a in zip(guess, assigned) if a >= 0]
    outside = [g for g, a in zip(guess, assigned) if a < 0]
    by_words = {"titles_with_topic": len(inside), "same_topic": sum(1 for g, a in inside if g == a),
                "other_topic": sum(1 for g, a in inside if g is not None and g != a),
                "no_topic": sum(1 for g, a in inside if g is None),
                "titles_outside": len(outside), "outside_given_a_topic": sum(1 for g in outside if g is not None)}
    log(f"tema dalle sole parole: stesso tema {by_words['same_topic']} di {len(inside)}, altro tema {by_words['other_topic']}, "
        f"nessuno {by_words['no_topic']}; titoli fuori tema a cui ne viene dato uno: {by_words['outside_given_a_topic']} di {len(outside)}")
    none = [e for e, t in zip(eps, of_episode) if t < 0]
    st = summary([e for e in none if not e["cal"]])
    out = {"generated": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"), "period": [START, END], "series": v["time"], "config": c,
           "library": "BERTopic", "signature": {"min_titles": SIGNATURE_MIN, "share": SIGNATURE_SHARE,
                                                "outlets": signed},
           "episodes": len(eps), "titles": len(docs), "titles_outside": int(sizes.get(-1, 0)),
           "episodes_outside": len(none), "outside": {"social": st["share"]["social"], "moved": st["moved"]["social"], "n": st["n"]},
           "by_words": by_words,
           "topics": rows}
    write_json(config.RESULTS / "smwa2" / "topics.json", out)
    for r in rows[:12]:
        log(f"  tema {r['id']}: {r['episodes']} episodi, {r['titles']} titoli; messaggi prima {r['social']} contro {r['moved']} "
            f"(max {r['moved_max']}); parole: {', '.join(w for w, _ in r['words'][:6])}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("social")
    p.add_argument("--jobs", type=int, default=2)
    p = sub.add_parser("news")
    p.add_argument("--jobs", type=int, default=2)
    p.add_argument("--start")
    p.add_argument("--end")
    p.add_argument("--reverse", action="store_true")
    sub.add_parser("series")
    sub.add_parser("study")
    p = sub.add_parser("words")
    p.add_argument("--jobs", type=int, default=2)
    sub.add_parser("topics")
    args = ap.parse_args()
    {"social": cmd_social, "news": cmd_news, "series": cmd_series, "study": cmd_study, "words": cmd_words,
     "topics": cmd_topics}[args.cmd](args)


if __name__ == "__main__":
    main()
