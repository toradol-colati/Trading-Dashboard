"""NA 1 - the network of funds (tab Rete): which funds are the same thing under different names, which
companies everybody holds, what a fund loses when the others must sell.

Every night, after the portfolio has been opened (step na1_daily):
  1. the reports of the funds of the list and of the funds the portfolio and the candidates are read
     through are looked for at the SEC. A report already on disk is not asked again: the first night reads
     some seven hundred reports (minutes to an hour), the following ones only the new;
  2. the ends of quarter with enough reports are chosen and, for each, the fund - company network is
     written for R (work/na1/study/);
  3. r/na1_funds.R confirms the links, finds the families, measures crowding and forced sales;
  4. the tab is written from those numbers (xn/na1_pages.py).

Design, constants and limits: xn/na1_study.py. A fund that cannot be read stays in the page with the
reason. With fewer than MIN_FUNDS funds read there is no network to speak of: the step fails, says why and
the page keeps what it had.
"""
from __future__ import annotations

import csv
import gzip
import io
from array import array
from datetime import date, timedelta

from .. import blocks as B
from .. import config, na1, prices, rscript, sec
from .. import na1_pages as pages
from .. import na1_study as S
from ..util import StepError, finish, fmt_num, il_day, il_pct, iso, log, now, read_json, read_kept, run_step, write_bytes_atomic, write_json, times

STEP = "na1_study"
MIN_FUNDS = 10
MANY_SECURITIES = 25         # an issuer with more securities than this is probably several issuers under one wrong code


def wanted() -> list[dict]:
    """Funds to read, the list written by hand first: {ticker, group, listed, mine}. mine: the positions
    and the candidates that are read through the fund ({symbol, why, share of the portfolio})."""
    out = {t: {"ticker": t, "group": g, "listed": True, "mine": []} for t, g in S.universe().items()}
    body = read_json(config.work("na1") / "exposure.json", None) or {}
    for f in body.get("funds", []):
        if not f.get("us"):
            continue
        row = out.setdefault(f["us"], {"ticker": f["us"], "group": "", "listed": False, "mine": []})
        row["mine"].append({"symbol": f["symbol"], "why": f.get("why") or "", "share": f.get("share")})
    return list(out.values())


def compact(r: sec.Report, ticker: str, registry: na1.Issuers, numbers: dict[tuple[str, str], int]) -> dict:
    """What is kept of a report: date, net assets, flow of the quarter and, for every share, the number of
    its first identifier and its weight (ten thousand lines of a world fund become two arrays)."""
    ids, weights = array("l"), array("d")
    for h in sec.composition(r, ticker).holdings:
        if not h.equity or not h.weight > 0:
            continue
        found = h.identifiers()
        if not found:
            continue
        registry.add(h, h.weight)
        ids.append(numbers.setdefault(found[0], len(numbers)))
        weights.append(h.weight)
    return {"as_of": r.as_of, "filed": r.filed, "assets": r.net_assets if r.net_assets and r.net_assets > 0 else None,
            "flow": sec.quarter_flow(r), "lines": len(r.lines), "ids": ids, "weights": weights}


def read_reports(rows: list[dict]) -> tuple[na1.Issuers, dict[tuple[str, str], int]]:
    """Reads the reports of every fund. A row gets `reports` (the most recent first) and `name`, or `error`."""
    registry = na1.Issuers()
    numbers: dict[tuple[str, str], int] = {}
    seen: dict[str, str] = {}
    for row in rows:
        try:
            reports = sec.latest(row["ticker"], S.REPORTS)
        except sec.SecError as e:
            row["error"] = str(e)
            log(f"{row['ticker']}: {e}")
            continue
        same = reports[0].series or reports[0].registrant
        if same and same in seen:
            row["error"] = f"alla SEC è lo stesso fondo di {seen[same]}"
            log(f"{row['ticker']}: {row['error']}")
            continue
        seen[same] = row["ticker"]
        row["name"] = reports[0].series_name or reports[0].registrant
        row["reports"] = [compact(r, row["ticker"], registry, numbers) for r in reports]
        log(f"{row['ticker']}: {len(reports)} rendiconti dal {reports[-1].as_of} al {reports[0].as_of}, {len(row['reports'][0]['ids'])} azioni nell'ultimo")
    return registry, numbers


def write_network(work, rows: list[dict], dates: list[str], registry: na1.Issuers, numbers: dict[tuple[str, str], int]) -> tuple[dict[str, int], dict[str, dict]]:
    """holdings.csv.gz and funds.csv for R. Returns the number given to every issuer (by its key) and, for
    the last date, the report used for each fund."""
    key = [""] * len(numbers)
    for ident, n in numbers.items():
        key[n] = registry.key_of(ident) or ""
    issuer_no: dict[str, int] = {}
    holdings = io.StringIO()
    hw = csv.writer(holdings, lineterminator="\n")
    hw.writerow(["date", "fund", "issuer", "w"])
    funds = io.StringIO()
    fw = csv.writer(funds, lineterminator="\n")
    fw.writerow(["date", "fund", "assets"])
    last: dict[str, dict] = {}
    for d in dates:
        for row in rows:
            by_date = {x["as_of"]: x for x in row.get("reports") or [] if x["assets"]}
            chosen = S.pick(list(by_date), d)
            if chosen is None:
                continue
            x = by_date[chosen]
            acc: dict[int, float] = {}
            for n, w in zip(x["ids"], x["weights"]):
                k = issuer_no.setdefault(key[n], len(issuer_no))
                acc[k] = acc.get(k, 0.0) + w
            if not acc:
                continue
            for k, w in acc.items():
                hw.writerow([d, row["ticker"], k, f"{w:.10g}"])
            fw.writerow([d, row["ticker"], f"{x['assets']:.2f}"])
            if d == dates[-1]:
                last[row["ticker"]] = x
    write_bytes_atomic(work / "holdings.csv.gz", gzip.compress(holdings.getvalue().encode("utf-8"), 6))
    write_bytes_atomic(work / "funds.csv", funds.getvalue().encode("utf-8"))
    return issuer_no, last


def write_portfolio(work, registry: na1.Issuers, issuer_no: dict[str, int]) -> dict | None:
    """portfolio.csv for R: share of the whole portfolio in every company of the network. The companies of
    the portfolio come from the step na1_daily with all their identifiers: the first one that the reports
    know says which company of the network it is. Returns what was found, or None without a portfolio."""
    path = work / "portfolio.csv"
    body = read_json(config.work("na1") / "exposure.json", None) or {}
    issuers = body.get("issuers") or []
    if not issuers:
        path.unlink(missing_ok=True)
        return None
    x: dict[int, float] = {}
    missing = []
    for e in issuers:
        k = None
        for ident in e.get("ids") or []:
            kind, _, value = ident.partition("|")
            found = registry.key_of((kind, value))
            if found is not None and found in issuer_no:
                k = issuer_no[found]
                break
        if k is None:
            missing.append(e)
        else:
            x[k] = x.get(k, 0.0) + float(e["share"])
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\n")
    w.writerow(["issuer", "x"])
    for k, v in x.items():
        w.writerow([k, f"{v:.10g}"])
    write_bytes_atomic(path, out.getvalue().encode("utf-8"))
    missing.sort(key=lambda e: -e["share"])
    return {"total": body.get("total"), "equity": sum(float(e["share"]) for e in issuers), "companies": len(issuers),
            "found": len(issuers) - len(missing), "missing": [{"name": e["name"], "share": e["share"]} for e in missing[:8]],
            "missing_share": sum(float(e["share"]) for e in missing)}


def level(dates: list[str]) -> tuple[dict[str, float], str]:
    """Value in dollars of the whole market at every date, and the reason why it is missing where it is."""
    table = S.market()
    closes, why = None, ""
    if table is not None:
        first = min(dates[0], table["date"])
        try:
            closes = prices.yahoo(S.BASE, start=(date.fromisoformat(first) - timedelta(days=10)).isoformat())
        except prices.PriceError as e:
            why = str(e)
    caps: dict[str, float] = {}
    for d in dates:
        cap, reason = S.cap_at(d, table, closes)
        if cap:
            caps[d] = cap
        else:
            why = why or reason
    return caps, why


def quantile(values: list[float], q: float) -> float:
    v = sorted(values)
    pos = q * (len(v) - 1)
    lo = int(pos)
    hi = min(lo + 1, len(v) - 1)
    return v[lo] + (v[hi] - v[lo]) * (pos - lo)


def flow_stats(rows: list[dict]) -> dict | None:
    """Net flows of a quarter, as a share of the net assets, in all the reports read: how far from what
    happened the outflow of the scenario is."""
    flows = sorted((x["flow"], row["ticker"], x["as_of"]) for row in rows for x in row.get("reports") or [] if x["flow"] is not None)
    if not flows:
        return None
    values = [f for f, _, _ in flows]
    return {"n": len(flows), "funds": len({t for _, t, _ in flows}), "worst": {"flow": flows[0][0], "fund": flows[0][1], "as_of": flows[0][2]},
            "over": sum(1 for v in values if v <= -S.OUTFLOW), "out": sum(1 for v in values if v < 0),
            "median": quantile(values, 0.5), "p05": quantile(values, 0.05)}


def crowded_codes(registry: na1.Issuers) -> list[dict]:
    """Issuers that gather too many securities to be one company: the sign of a code used by a fund for
    lines that have nothing to do with each other."""
    out = []
    for key, ids in registry.members().items():
        n = sum(1 for i in ids if i[0] in "IC")
        if n > MANY_SECURITIES:
            out.append({"name": registry.name(key), "securities": n})
    return sorted(out, key=lambda r: -r["securities"])


def main() -> None:
    work = config.work("na1") / "study"
    work.mkdir(parents=True, exist_ok=True)
    rows = wanted()
    registry, numbers = read_reports(rows)        # without the contact for the SEC this stops here, with the reason
    read = [r for r in rows if r.get("reports")]
    failed = [r for r in rows if r.get("error")]
    if len(read) < MIN_FUNDS:
        why = f": {failed[0]['error']}" if failed else ""
        raise StepError(f"solo {times(len(read), 'fondo', 'fondi')} con un rendiconto su {len(rows)}, ne servono almeno {MIN_FUNDS}{why}")
    by_fund = {r["ticker"]: [x["as_of"] for x in r["reports"] if x["assets"]] for r in read}
    dates = S.choose_dates({k: v for k, v in by_fund.items() if v}, now().date())
    if not dates:
        raise StepError("nessuna fine trimestre per cui almeno quattro fondi su cinque hanno un rendiconto")
    issuer_no, last = write_network(work, rows, dates, registry, numbers)
    if len(last) < MIN_FUNDS:
        raise StepError(f"solo {times(len(last), 'fondo', 'fondi')} con un rendiconto {il_day(dates[-1], 'a')}")
    portfolio = write_portfolio(work, registry, issuer_no)
    caps, no_level = level(dates)
    write_json(work / "spec.json", {"alpha": S.ALPHA, "runs": S.RUNS, "sticks": list(S.STICKS), "base": S.BASE, "caps": caps}, digits=None)
    (work / "study_r.json").unlink(missing_ok=True)
    log(f"rete: {len(dates)} date dal {dates[0]} al {dates[-1]}, {len(last)} fondi all'ultima, {len(issuer_no)} società in tutto")
    rscript.run("calcolo della rete dei fondi", "na1_funds.R", work)
    res = read_kept(work / "study_r.json", None)
    if not isinstance(res, dict) or not res.get("funds"):
        raise StepError("calcolo della rete dei fondi: lo script R non ha scritto risultati")

    name = {str(n): registry.name(k) for k, n in issuer_no.items()}
    used = {str(c["issuer"]) for c in res.get("crowd") or []} | {str(t["issuer"]) for f in res.get("families") or [] for t in f.get("top") or []}
    used |= {str(i) for i in res["facts"].get("dropped") or []}
    group = {r["ticker"]: r["group"] for r in rows}
    family = {f["fund"]: int(f["family"]) for f in res["funds"]}
    agree, counted = S.purity(family, group)
    funds = []
    for row in rows:
        x = last.get(row["ticker"])
        dated = by_fund.get(row["ticker"]) or []
        funds.append({"ticker": row["ticker"], "name": row.get("name") or "", "group": row["group"], "listed": row["listed"], "mine": row["mine"],
                      "error": row.get("error") or (None if x else f"nessun rendiconto nei {S.WINDOW_DAYS} giorni prima {il_day(dates[-1], 'di')}"
                                                    + (f" (l'ultimo è {il_day(max(dated), 'di')})" if dated else "")),
                      "as_of": x["as_of"] if x else None, "filed": x["filed"] if x else None, "lines": x["lines"] if x else None,
                      "reports": len(row.get("reports") or []), "flow": x["flow"] if x else None})
    many = crowded_codes(registry)
    study = {
        "generated": iso(now()),
        "params": {"reports": S.REPORTS, "dates": S.DATES, "window": S.WINDOW_DAYS, "coverage": S.MIN_COVERAGE, "alpha": S.ALPHA, "runs": S.RUNS,
                   "outflow": S.OUTFLOW, "m": S.MULTIPLIER, "m_severe": S.MULTIPLIER_SEVERE, "base": S.BASE, "sticks": list(S.STICKS)},
        "r": res, "issuers": {k: v for k, v in name.items() if k in used}, "funds": funds,
        "level": {"caps": caps, "why": no_level, "table": S.market()},
        "flows": flow_stats(rows), "purity": {"agree": agree, "counted": counted, "chance": S.purity_by_chance(family, group)},
        "portfolio": portfolio, "diagnostics": {"homonyms": len(registry.homonyms), "many": many[:5]},
    }
    write_json(work / "study.json", study, digits=10)
    B.write_tab("na1", "rete", pages.network_blocks(study), data_through=dates[-1])

    f = res["facts"]
    cap = caps.get(dates[-1])
    all_sell = next((d.get("all") for d in res["dates"] if d["date"] == dates[-1]), None)
    message = (f"{times(f['funds'], 'fondo', 'fondi')} in rete {il_day(dates[-1], 'a')}, {fmt_num(f['issuers'])} società; "
               f"{times(f['kept'], 'legame confermato', 'legami confermati')} su {times(f['pairs'], 'coppia', 'coppie')}, "
               f"{times(f['families'], 'famiglia', 'famiglie')}")
    if cap and all_sell is not None:
        message += f"; se tutti rendono {il_pct(S.OUTFLOW)} i prezzi scendono in media {il_pct(S.OUTFLOW * S.MULTIPLIER * all_sell / cap, 2, 'di')}"
    warnings = [f"{r['ticker']}: {r['error']}" for r in funds if r["error"]][:12]
    if no_level:
        warnings.append(f"perdite in percentuale non calcolate: {no_level}")
    if not f.get("has_pressure"):
        warnings.append(f"manca il rendiconto di {S.BASE}, il fondo che dà la grandezza delle società: vendite forzate non calcolate")
    if f.get("dropped"):
        warnings.append(f"{len(f['dropped'])} società con una grandezza incoerente escluse dal conto delle vendite")
    warnings += [f"{m['name']}: {m['securities']} titoli sotto lo stesso emittente, da controllare" for m in many[:3]]
    finish(STEP, message, data_through=dates[-1], warnings=warnings)


if __name__ == "__main__":
    run_step(STEP, main)
