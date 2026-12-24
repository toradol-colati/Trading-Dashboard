"""SMWA 2: is a news item new, or has it already been around on social networks for hours?

Two hourly series for each asset UGT recognises: titles of the financial press (GDELT) and messages of
StockTwits. A burst is an hour far above what is usual at that hour of the week; the lead is the distance
between the start of a burst of news and the start of the nearest burst of messages on the same asset.
The same functions serve the study of the history (tools/smwa2_build.py) and the nightly step.
"""
from __future__ import annotations

import math
import re
from bisect import bisect_left
from collections import Counter
from statistics import median
from typing import Iterable, Mapping, Sequence

# ------------------------------------------------------------------------------------------
# assets and types
# ------------------------------------------------------------------------------------------
CRYPTO = ("BTC", "ETH", "SOL", "SUI", "XRP", "BNB", "ADA", "DOGE", "AVAX", "DOT", "LINK")
MACRO = ("SPX", "NDX", "DXY", "EURUSD", "JPY", "GBP")
COMMODITY = ("GOLD", "OIL", "SILVER", "NATGAS")
# Tags of the recogniser of UGT that mean the same asset.
MERGE = {"NASDAQ": "NDX", "USD": "DXY", "EUR": "EURUSD"}
# The recogniser has a tag for gold only. The other commodities are the words of the commodities
# section of UGT (api/src/config/news-intelligence.ts), read in the title.
COMMODITY_WORDS = {
    "OIL": re.compile(r"\b(?:oil|crude|brent)\b", re.I),
    "SILVER": re.compile(r"\bsilver\b", re.I),
    "NATGAS": re.compile(r"\bnatural gas\b", re.I),
}
TYPES = ("macro", "cripto", "materie prime", "azioni")
TYPE_LABEL = {"macro": "Macro", "cripto": "Cripto", "materie prime": "Materie prime", "azioni": "Azioni"}

# Symbols of StockTwits counted for an asset. Shares: the ticker itself, unless listed here.
SOCIAL = {
    **{c: (f"{c}.X",) for c in CRYPTO},
    "SPX": ("SPY", "SPX", "ES_F"),
    "NDX": ("QQQ", "NDX", "NQ_F"),
    "DXY": ("DXY", "UUP", "DX_F"),
    "EURUSD": ("EURUSD",),
    "JPY": ("USDJPY",),
    "GBP": ("GBPUSD",),
    "GOLD": ("GLD", "GC_F", "XAUUSD"),
    "OIL": ("USO", "CL_F"),
    "SILVER": ("SLV", "SI_F"),
    "NATGAS": ("UNG", "NG_F"),
    "GOOGL": ("GOOGL", "GOOG"),
    "BRK.B": ("BRK.B", "BRK.A"),
}
# Recognised by UGT but listed in Milan only: no messages on StockTwits, out of the study.
NOT_ON_STOCKTWITS = ("UCG", "ISP", "BAMI", "BMPS", "ENEL", "ENI", "PRY", "PST", "TIT", "G", "LDO")


def asset_of(tag: str) -> str:
    """Asset of the study for a tag of UGT."""
    t = str(tag or "").upper()
    return MERGE.get(t, t)


def asset_type(asset: str) -> str:
    a = asset_of(asset)
    if a in CRYPTO:
        return "cripto"
    if a in MACRO:
        return "macro"
    if a in COMMODITY:
        return "materie prime"
    return "azioni"


def social_symbols(asset: str) -> tuple[str, ...]:
    return SOCIAL.get(asset, (asset,))


def commodity_assets(title: str) -> list[str]:
    """Commodities named in a title for which the recogniser has no tag."""
    return [a for a, rx in COMMODITY_WORDS.items() if rx.search(title or "")]


def assets_of(tags: Iterable[str], title: str = "") -> list[str]:
    """Assets of a news item, in the order of the tags, each once; then the commodities read in the title."""
    out: dict[str, None] = {}
    for t in tags or ():
        a = asset_of(t)
        if a and a not in NOT_ON_STOCKTWITS:
            out[a] = None
    for a in commodity_assets(title):
        out[a] = None
    return list(out)


# A burst of news is "on the calendar" when its titles are about something whose date was known:
# results of a quarter, a meeting of a central bank, a data release. Messages before such news are
# waiting for it, not telling it.
CALENDAR = re.compile(
    r"\b(?:earnings|results|quarter(?:ly)?|q[1-4]|eps|revenues?|guidance|fomc|"
    r"fed (?:meeting|decision|minutes)|rate (?:decision|hike|cut)|cpi|"
    r"inflation (?:data|report|reading|figures)|jobs report|payrolls|nonfarm|non-farm|gdp|"
    r"ecb (?:meeting|decision)|opec\+? meeting)\b", re.I)


def on_calendar(titles: Sequence[str]) -> bool:
    """At least half of the titles name an event with a known date."""
    titles = [t for t in titles if t]
    if not titles:
        return False
    return 2 * sum(1 for t in titles if CALENDAR.search(t)) >= len(titles)


# ------------------------------------------------------------------------------------------
# panel of outlets
# ------------------------------------------------------------------------------------------
PANEL_MIN = 10             # titles an outlet must have in every month of the series
PANEL_BAND = 3.0           # no month above this multiple of its median month, or below that fraction of it


def stable_panel(counts: dict[str, dict[str, int]], months: Sequence[str], floor: int = PANEL_MIN, band: float = PANEL_BAND) -> list[str]:
    """Outlets read in every month, at a level that never changes by more than the factor that defines a
    burst: at least `floor` titles in each month, no month above `band` times the median month or below
    the median divided by `band`. An outlet that the collection starts or stops reading, or reads five
    times as much from one month to the next, would otherwise look like a burst of news. The largest first."""
    keep = []
    for outlet, c in counts.items():
        v = [int(c.get(m, 0)) for m in months]
        if not v:
            continue
        mid = float(median(v))
        if min(v) >= floor and max(v) <= band * mid and min(v) >= mid / band:
            keep.append((-sum(v), outlet))
    return [o for _, o in sorted(keep)]


# ------------------------------------------------------------------------------------------
# bursts
# ------------------------------------------------------------------------------------------
WEEK = 168                 # hours
BASE_WEEKS = 8             # the usual level of an hour: median of the same hour of the week, eight weeks back
BASE_MIN = 6               # of which at least six inside the data
RATIO = 3.0                # burst: at least three times the usual level ...
FLOOR = 5                  # ... and at least five titles (or messages) in the hour
MERGE_GAP = 6              # burst hours at most six hours apart are one episode
WINDOW = 24                # a burst of messages is looked for within a day, before or after


def baseline(counts: Sequence[float], t: int, lo: int = 0) -> float | None:
    """Usual level at hour t: median of the counts at the same hour of the eight weeks before. None when
    fewer than six of those hours are inside the series (lo = first valid index)."""
    vals = [counts[t - WEEK * j] for j in range(1, BASE_WEEKS + 1) if t - WEEK * j >= lo]
    if len(vals) < BASE_MIN:
        return None
    return float(median(vals))


def burst_hours(counts: Sequence[float], ratio: float = RATIO, floor: float = FLOOR, lo: int = 0,
                rule: str = "ratio") -> list[int]:
    """Hours far above the usual. rule "ratio": count >= max(floor, ratio x max(usual, 1)). rule "z":
    count >= max(floor, usual + ratio x spread), spread = the larger of 1.4826 x MAD of the eight values
    and the square root of max(usual, 1) (what a Poisson count would give)."""
    out = []
    for t in range(lo + WEEK * BASE_MIN, len(counts)):
        x = counts[t]
        if x < floor:
            continue
        vals = [counts[t - WEEK * j] for j in range(1, BASE_WEEKS + 1) if t - WEEK * j >= lo]
        if len(vals) < BASE_MIN:
            continue
        m = float(median(vals))
        if rule == "z":
            mad = float(median(abs(v - m) for v in vals))
            need = m + ratio * max(1.4826 * mad, max(m, 1.0) ** 0.5)
        else:
            need = ratio * max(m, 1.0)
        if x >= need:
            out.append(t)
    return out


def episodes(hours: Sequence[int], counts: Sequence[float], gap: int = MERGE_GAP) -> list[dict]:
    """Burst hours joined into episodes: start (first hour), end (last burst hour), peak (hour with the
    highest count, the earliest among equals), hours (number of burst hours)."""
    out: list[dict] = []
    for t in hours:
        if out and t - out[-1]["end"] <= gap:
            e = out[-1]
            e["end"] = t
            e["hours"] += 1
            if counts[t] > counts[e["peak"]]:
                e["peak"] = t
        else:
            out.append({"start": t, "end": t, "peak": t, "hours": 1})
    return out


def pair(news_start: int, social: Sequence[dict], starts: Sequence[int] | None = None, window: int = WINDOW,
         key: str = "start") -> dict:
    """The burst of messages nearest to the start of a burst of news, within the window on either side
    (the earlier one when two are equally near). lead = hours by which the messages come first (negative:
    the news comes first). When no burst starts inside the window but one that started earlier is still
    going on (its last burst hour is within six hours before the news), running is True."""
    if starts is None:
        starts = [e[key] for e in social]
    i = bisect_left(starts, news_start - window)
    best = None
    while i < len(starts) and starts[i] <= news_start + window:
        d = news_start - starts[i]
        if best is None or abs(d) < abs(best[0]):
            best = (d, i)
        i += 1
    if best is not None:
        return {"lead": best[0], "match": best[1], "running": False}
    j = bisect_left(starts, news_start - window) - 1
    running = j >= 0 and social[j]["end"] >= news_start - MERGE_GAP
    return {"lead": None, "match": j if running else None, "running": bool(running)}


def lead_class(p: dict) -> str:
    if p["lead"] is None:
        return "running" if p["running"] else "none"
    if p["lead"] >= 1:
        return "social"
    if p["lead"] == 0:
        return "same"
    return "news"


CLASSES = ("social", "same", "news", "running", "none")


# ------------------------------------------------------------------------------------------
# do the news and the messages speak of the same thing?
# ------------------------------------------------------------------------------------------
WORD = re.compile(r"[a-z]{3,}")
WORD_HOURS = 2             # first hours of an episode whose titles (or messages) are read
OTHER_DAYS = 7             # a burst of messages is "at another date" from this many days away
OTHERS_MIN = 20            # bursts at other dates needed before a pair is judged
SAME_QUANTILE = 0.95       # a pair speaks of the same thing above this quantile of the other dates


def tokens(text: str) -> list[str]:
    """Words of at least three letters, lower case; the final s of a word of five letters or more is
    dropped (shares = share), nothing else is touched."""
    out = []
    for w in WORD.findall(text.lower()):
        if len(w) >= 5 and w.endswith("s") and not w.endswith("ss"):
            w = w[:-1]
        out.append(w)
    return out


def document(texts: Iterable[str]) -> Counter:
    """Words of a group of titles (or of messages): each text counts a word once."""
    doc: Counter = Counter()
    for t in texts:
        doc.update(set(tokens(t)))
    return doc


def rarity(docs: Iterable[Mapping[str, int]]) -> dict[str, float]:
    """Weight of each word: log((1 + documents) / (1 + documents with the word)). A word present in
    every document (the name of the asset) weighs nothing."""
    df: Counter = Counter()
    n = 0
    for d in docs:
        n += 1
        df.update(d.keys())
    return {w: math.log((1 + n) / (1 + c)) for w, c in df.items()}


def weighted(doc: Mapping[str, int], idf: Mapping[str, float]) -> dict[str, float]:
    out = {}
    for w, c in doc.items():
        x = (1.0 + math.log(c)) * idf.get(w, 0.0) if c > 0 else 0.0
        if x > 0:
            out[w] = x
    return out


def cosine(a: Mapping[str, float], b: Mapping[str, float]) -> float:
    if not a or not b:
        return 0.0
    if len(b) < len(a):
        a, b = b, a
    dot = sum(x * b.get(w, 0.0) for w, x in a.items())
    if dot <= 0:
        return 0.0
    return dot / math.sqrt(sum(x * x for x in a.values()) * sum(x * x for x in b.values()))


def quantile(values: Sequence[float], q: float) -> float:
    """Quantile with linear interpolation between the two nearest values (values sorted here)."""
    v = sorted(values)
    if not v:
        raise ValueError("no values")
    pos = q * (len(v) - 1)
    i = int(pos)
    j = min(i + 1, len(v) - 1)
    return v[i] + (v[j] - v[i]) * (pos - i)


def same_thing(sim: float, others: Sequence[float], q: float = SAME_QUANTILE, need: int = OTHERS_MIN) -> bool | None:
    """True when the pair is more alike than the quantile q of the same titles against bursts of messages
    at other dates; None when there are fewer than `need` of those (not judged)."""
    if len(others) < need:
        return None
    return sim > 0 and sim > quantile(others, q)


# ------------------------------------------------------------------------------------------
# topic of a title, from the table of the topics (results/smwa2/topics.json)
# ------------------------------------------------------------------------------------------
TOPIC_WORD = re.compile(r"\b\w\w+\b")    # a word as the library that built the topics counts it
TOPIC_NEED = 2                            # words of a topic a title must contain to be given to it
TOPIC_MARGIN = 0.05                       # ... and how far the nearest topic must be from the second nearest


def topic_index(topics: Iterable[Mapping]) -> list[tuple[int, dict[str, float], float]]:
    """(id, weight of each word, length of the vector) for each topic of the table; the words are those
    of `vector` (the two hundred heaviest words and pairs of words of the topic)."""
    out = []
    for t in topics:
        vec = {w: float(x) for w, x in (t.get("vector") or t["words"])}
        norm = math.sqrt(sum(x * x for x in vec.values()))
        if norm > 0:
            out.append((int(t["id"]), vec, norm))
    return out


def topic_of(title: str, index: Sequence[tuple[int, Mapping[str, float], float]], need: int = TOPIC_NEED,
             margin: float = TOPIC_MARGIN) -> int | None:
    """The topic nearest to the title, by the cosine between the words of the topic and the title (each
    word and each pair of adjacent words of the title once). None when the nearest topic has fewer than
    `need` different words in the title, or is not nearer than the second by at least `margin`: a
    title that fits two topics alike, or none well, is left without one."""
    toks = TOPIC_WORD.findall(title.lower())
    grams = set(toks) | {a + " " + b for a, b in zip(toks, toks[1:])}
    if not grams:
        return None
    length = math.sqrt(len(grams))
    best, best_score, second = None, 0.0, 0.0
    for k, vec, norm in index:
        score, single = 0.0, set()
        for g in grams:
            x = vec.get(g)
            if x:
                score += x
                single.update(g.split())
        if len(single) < need:
            continue
        score /= norm * length
        if score > best_score:
            best, best_score, second = k, score, best_score
        elif score > second:
            second = score
    return best if best is not None and best_score - second >= margin else None
