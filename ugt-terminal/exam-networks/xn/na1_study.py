"""NA 1, the network of funds (tab Rete): which funds are the same thing under different names, which
companies everybody holds, what a fund loses when the others must sell.

Design, fixed before any report was read (constants here; method in r/na1_lib.R; docs/na1.md).

  * Funds: the list written by hand in xn/data/na1_universe.csv (large equity funds registered in the
    United States, chosen by size so as to cover each market, with the market each one is sold as),
    plus the funds through which the portfolio and the candidates are read. A fund that the SEC does not
    list, or that has no report, stays in the table of the page with the reason.
  * Dates: the last eight ends of calendar quarter for which at least four fifths of the funds have a
    report. A fund enters a date with its last report of the hundred days before (funds close their
    quarters in different months): inside one network the portfolios can be up to three months apart.
  * Network: fund - company, weighted with the share of the net assets of the fund (the share classes
    of a company are added up). Two funds: overlap = sum of the smaller weights. The link between two
    funds is confirmed when they hold more companies in common than a random network with the same
    number of companies for each fund and of funds for each company would give (Benjamini-Hochberg at
    1% over all pairs); the same test on networks drawn from the random model says how often it errs.
  * Families: communities (Louvain) of the confirmed links weighted with the overlap, compared with the
    markets written by hand in the list.
  * Crowding: for each company, how many funds hold it and which share of the money of all the funds.
  * Forced sales (Greenwood, Landier, Thesmar 2015; Fricke, Fricke 2021). A fund that must give back a
    share f of its assets sells that slice of every holding. The sale of a company, divided by the value
    of all its shares on the market, is the share of the float put on sale; the price falls by M times
    that share. f = 10% (next to it the page shows the largest quarterly outflow these funds really
    had). M = 1 is the main rule: about what index inclusions show for a single share (Shleifer 1986;
    Chang, Hong, Liskovich 2015). M = 5 is the severe estimate: what Gabaix and Koijen (2021) find for
    the whole market. The size of a company comes from its weight in the funds that buy a whole market
    in proportion to the float (VTI, VXUS, VT, brought to one unit); the value of the whole market in
    dollars from the float of the MSCI ACWI IMI index (xn/data/na1_market.csv), moved to the date of the
    report with the price of VT. Without that price the page shows the order of the funds, not prices.

Limits known before starting. The funds of the list are chosen by hand: the random model and the
families depend on the list. Index funds exchange shares in kind with their dealers and are not forced
sellers in the way a bank is: the rule says what the price would do if the shares given back were sold,
which nobody has checked on an episode. One round only: no further sales caused by the first fall.
"""
from __future__ import annotations

import random
import csv
from datetime import date, timedelta
from pathlib import Path

from .util import il_day

DATA = Path(__file__).resolve().parent / "data"
UNIVERSE = DATA / "na1_universe.csv"
MARKET = DATA / "na1_market.csv"

REPORTS = 11             # reports read for each fund: eight quarters, and room for amended ones
DATES = 8                # ends of quarter shown
WINDOW_DAYS = 100        # a report counts for an end of quarter when it is at most this old
MIN_COVERAGE = 0.8       # an end of quarter is used when this share of the funds has a report for it
ALPHA = 0.01             # level of the test on the links (Benjamini-Hochberg)
RUNS = 20                # networks drawn from the random model
STICKS = ("VTI", "VXUS", "VT")       # funds that buy a whole market in proportion to the float, the most complete first
BASE = "VT"              # the one that covers every market: its weights are the unit of size
OUTFLOW = 0.10           # share of the assets a fund must give back, in the scenario
MULTIPLIER = 1.0         # price fall for each 1% of the float put on sale: main rule
MULTIPLIER_SEVERE = 5.0  # severe estimate


def universe() -> dict[str, str]:
    """Ticker -> market the fund is sold as, in the order of the list written by hand."""
    with open(UNIVERSE, newline="", encoding="utf-8") as f:
        return {r["ticker"].strip().upper(): r["group"].strip() for r in csv.DictReader(f) if r.get("ticker")}


def market() -> dict | None:
    """Last row of the table of the value of the whole market: {date, index, cap (dollars), source}."""
    with open(MARKET, newline="", encoding="utf-8") as f:
        rows = [r for r in csv.DictReader(f) if r.get("date")]
    if not rows:
        return None
    r = max(rows, key=lambda x: x["date"])
    return {"date": r["date"], "index": r["index"], "cap": float(r["float_cap_usd"]), "source": r["source"]}


def quarter_ends(today: date, n: int) -> list[str]:
    """The last n ends of calendar quarter not after today, the most recent first."""
    out = []
    y, q = today.year, (today.month - 1) // 3 + 1
    while len(out) < n:
        end = date(y, 3 * q, 1)
        end = (end.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)      # last day of the month
        if end <= today:
            out.append(end.isoformat())
        y, q = (y - 1, 4) if q == 1 else (y, q - 1)
    return out


def pick(as_ofs: list[str], target: str, window: int = WINDOW_DAYS) -> str | None:
    """Date of the report to use for an end of quarter: the last one not after it and at most `window`
    days before."""
    first = (date.fromisoformat(target) - timedelta(days=window)).isoformat()
    ok = [d for d in as_ofs if first <= d <= target]
    return max(ok) if ok else None


def choose_dates(by_fund: dict[str, list[str]], today: date, n: int = DATES, coverage: float = MIN_COVERAGE) -> list[str]:
    """Ends of quarter for which enough funds have a report, the oldest first. by_fund: dates of the
    reports of each fund that has any."""
    if not by_fund:
        return []
    need = coverage * len(by_fund)
    good = [q for q in quarter_ends(today, n + 4) if sum(1 for d in by_fund.values() if pick(d, q)) >= need]
    return sorted(good[:n])


def purity(family: dict[str, int], group: dict[str, str]) -> tuple[int, int]:
    """How well the families found agree with the markets written by hand: funds whose market is the most
    frequent one of their family, and funds counted (those with a family and a market)."""
    by_family: dict[int, list[str]] = {}
    for fund, k in family.items():
        if k and group.get(fund):
            by_family.setdefault(k, []).append(group[fund])
    agree = total = 0
    for members in by_family.values():
        total += len(members)
        agree += max(members.count(g) for g in set(members))
    return agree, total


def purity_by_chance(family: dict[str, int], group: dict[str, str], runs: int = 2000, seed: int = 1) -> float | None:
    """The count of purity when families and markets have nothing to do with each other: the markets are
    dealt again at random among the funds counted (the families keep their sizes, each market its number of
    funds); mean over the runs. A family of two funds already gives one fund of two by construction, so the
    count alone says little. None when no fund is counted."""
    counted = sorted(f for f, k in family.items() if k and group.get(f))
    if not counted:
        return None
    markets = [group[f] for f in counted]
    rnd = random.Random(seed)
    total = 0
    for _ in range(runs):
        rnd.shuffle(markets)
        total += purity(family, dict(zip(counted, markets)))[0]
    return total / runs


def cap_at(day: str, table: dict | None, closes) -> tuple[float | None, str]:
    """Value in dollars of the whole market at a day: the figure of the table moved with the price of the
    world fund between the two dates. closes: series of prices (xn.prices.Series) or None.
    Returns (value or None, sentence that says why it is missing)."""
    if table is None:
        return None, "manca la tabella con il valore del mercato mondiale"
    if closes is None:
        return None, "manca il prezzo del fondo mondiale"
    a, b = closes.value(table["date"], adjusted=False), closes.value(day, adjusted=False)
    if not a or not b:
        return None, f"manca il prezzo del fondo mondiale {il_day(table['date'], 'a')} o {il_day(day, 'a')}"
    return table["cap"] * b / a, ""
