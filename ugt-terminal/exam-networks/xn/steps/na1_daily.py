"""NA 1 - what the portfolio really holds, and how much of it a news item touches.

Every night, and whenever a position, a candidate, a file or a setting changes:
  1. the positions get a value in euro (the one written by hand, or quantity times the last price);
  2. the composition of every ETF (read by the step na1_funds) is brought to today, moving each weight with
     the price of its share since the date of the report;
  3. the funds are opened and added to the shares held directly: true exposure to every company, with the
     path it comes from, and a warning for the concentration that the list of positions does not show;
  4. the news of the last day are ordered by the share of the portfolio they touch;
  5. each candidate fund is compared with what is already there.

The order of the News page of UGT is not changed: the tab shows what it would add.
"""
from __future__ import annotations

from datetime import timedelta

from .. import blocks as B
from .. import config, figi, funds, inputs, na1, na2, news, positions, prices
from .. import na1_pages as pages
from ..names import Matcher
from ..subjects import Reader
from ..util import StepError, day as day_of, finish, il_day, il_pct, iso, log, now, read_json, run_step, write_json, times

STEP = "na1_daily"
ALERT_DEFAULT = 5.0            # percent of the portfolio above which a company is flagged
CONTRIBUTION_DEFAULT = 1000.0
MAX_SYMBOLS = 1500             # shares whose price is read to move the weights, the heaviest first
STALE_DAYS = 5
INDEX_TAGS = {"SPX": "S&P 500", "NDX": "Nasdaq-100", "NASDAQ": "Nasdaq-100"}
NEWS_DAYS = 7
# Share of the portfolio from which a company is searched in the titles with its one-word name too. Below it a
# company is searched with its full name only: measured on a million titles with the names of a fund on the whole
# United States market, the one-word names of small companies are other things more often than not, and a news
# item that moves two ten-thousandths of the portfolio changes nothing in the order of the page.
SHORT_NAME_FLOOR = 0.0002
# What others publish on QQQ and the S&P 500, and how far from it the two reports may be. Figures and limits
# written here before any report was read; the limits are wide because dates differ and weights move.
#   share    part of QQQ in shares that the S&P 500 fund holds too: "only about 5% of Invesco QQQ's holdings"
#            are not in the S&P 500 fund (Morningstar, "Should you own both QQQ and VOO?", 24 February 2025)
#   overlap  common part of the two portfolios, sum of the smaller weights: 51.7%, with 86 holdings in common
#            (stockanalysis.com, fund holdings overlap QQQ / VOO, holdings of November 2026)
PUBLISHED = {"share": 0.95, "share_limit": 0.03, "share_source": "Morningstar, febbraio 2025",
             "overlap": 0.517, "overlap_limit": 0.05, "common": 86, "overlap_source": "stockanalysis.com, novembre 2026"}


# ------------------------------------------------------------------------------------------
# value of the positions
# ------------------------------------------------------------------------------------------
def yahoo_symbol(p: dict) -> str:
    """Symbol to ask the price for: as typed when it names the exchange (SWDA.MI), otherwise the listing
    of the table of twins, otherwise the symbol itself (a United States listing)."""
    if "." in p["symbol"]:
        return p["symbol"]
    twin = funds.twin_of(p["symbol"], p.get("isin"))
    return twin["yahoo"] if twin and twin.get("yahoo") else p["symbol"]


def price_of(p: dict) -> tuple[float, str, str, bool]:
    """(last close, currency, day, stale) of a position. Raises PriceError."""
    start = day_of(now() - timedelta(days=400))
    if p["kind"] == "crypto":
        key = p["symbol"].split("-")[0].split("/")[0].upper()
        if not (key in prices.TOKEN_IDS or prices.UGT_ASSETS.get(key, ("", ""))[0] == "llama"):
            raise prices.PriceError("token senza una fonte di prezzo: inserire il valore in euro")
        s = prices.get(key, start=start)
    else:
        s = prices.yahoo(yahoo_symbol(p), start=start)
    if not s.dates:
        raise prices.PriceError("nessun prezzo")
    old = s.dates[-1] < day_of(now() - timedelta(days=STALE_DAYS))
    return s.close[-1], s.currency or ("USD" if p["kind"] == "crypto" else ""), s.dates[-1], bool(s.stale or old)


def valued(pos: list[dict]) -> list[dict]:
    out = []
    for p in pos:
        v = dict(p, value=None, how="", why="", shown_kind=p["kind"])
        if p.get("value_eur"):
            v["value"], v["how"] = float(p["value_eur"]), "valore inserito a mano"
        elif p.get("quantity") and p["kind"] in ("etf", "stock", "crypto"):
            try:
                price, cur, when, stale = price_of(p)
                factor, _ = prices.to_eur(cur)
                v["value"] = float(p["quantity"]) * price * factor
                v["how"] = f"{pages.fmt_num(p['quantity'], 4 if p['quantity'] < 100 else 0)} × {pages.fmt_num(price, 2)} {cur} {il_day(when, 'di')}" + (" (prezzo vecchio)" if stale else "")
            except prices.PriceError as e:
                v["why"] = f"senza prezzo: {e}"
        else:
            v["why"] = "senza prezzo: inserire il valore in euro"
        out.append(v)
    return out


# ------------------------------------------------------------------------------------------
# weights of the reports brought to today
# ------------------------------------------------------------------------------------------
def refresh(comps: dict[str, na1.Composition]) -> tuple[dict[str, na1.Composition], dict[str, dict], str]:
    """Moves the weights of the funds read from a report with the prices since its date. Returns the new
    compositions, a note for each fund and a sentence for the page."""
    old = [c for c in comps.values() if c.source in ("sec", "twin") and c.as_of]
    if not old:
        return comps, {}, ""
    weight: dict[str, float] = {}
    for c in old:
        for h in c.holdings:
            if h.equity and h.ticker and h.weight > 0:
                weight[h.ticker.upper()] = max(weight.get(h.ticker.upper(), 0.0), h.weight)
    wanted = sorted(weight, key=lambda k: -weight[k])[:MAX_SYMBOLS]
    fund_symbols = {(c.of or c.fund).upper() for c in old}
    oldest = min(c.as_of for c in old)
    span = "6mo" if oldest >= day_of(now() - timedelta(days=170)) else "1y"
    series, note = prices.spark([figi.yahoo_symbol(t) for t in wanted] + sorted(fund_symbols), span=span)
    if not series:
        why = f" ({note['error']})" if note.get("error") else ""
        return comps, {}, f"I pesi sono quelli della data di ogni rendiconto: i prezzi di oggi non sono disponibili{why}."
    out = dict(comps)
    notes: dict[str, dict] = {}
    last_day = ""
    for sym, c in comps.items():
        if c not in old:
            continue
        returns: dict[str, float] = {}
        for h in c.holdings:
            s = series.get(figi.yahoo_symbol(h.ticker.upper())) if h.equity and h.ticker else None
            base = s.value(c.as_of, adjusted=False) if s else None
            if s and base:
                returns[h.ticker.upper()] = s.close[-1] / base - 1
                last_day = max(last_day, s.dates[-1])
        fs = series.get((c.of or c.fund).upper())
        fbase = fs.value(c.as_of, adjusted=False) if fs else None
        new, n = na1.refresh_weights(c, returns, fs.close[-1] / fbase - 1 if fs and fbase else None)
        n["day"] = last_day
        out[sym], notes[c.fund] = new, n
    return out, notes, (f"I pesi dei rendiconti sono portati {il_day(last_day, 'a')}: ogni titolo con un prezzo si è mosso con il suo, "
                        "il resto del fondo con quello che rimane del rendimento del fondo.")


# ------------------------------------------------------------------------------------------
# news
# ------------------------------------------------------------------------------------------
def judge_issuers(reader: Reader, universe: dict[str, tuple[str, ...]], registry: na1.Issuers) -> dict[str, str]:
    """Bank, agency or manager of the list of xn.subjects -> its issuer in the portfolio, found by the name of
    the issuer or by a name UGT knows it by."""
    ugt = funds.ugt_companies()
    out: dict[str, str] = {}
    for ticker in sorted(reader.judges):
        for name in [na1.clean_name(universe[ticker][0])] + list(ugt.get(ticker, ())):
            key = registry.find_name(name)
            if key:
                out[ticker] = key
                break
    return out


def news_rows(look: dict, vals: list[dict], comps: dict[str, na1.Composition]) -> tuple[list[dict], list[dict], dict]:
    try:
        articles = news.load(days=NEWS_DAYS)
    except StepError as e:
        return [], [], {"empty": str(e)}
    if not look["issuers"] and not look["other"]:
        return [], [], {"empty": "Nessuna posizione con un valore: non c'è un portafoglio da confrontare con le notizie."}
    registry: na1.Issuers = look["registry"]
    ugt = funds.ugt_keys(registry)
    tagged = set(ugt.values())
    share = {e["key"]: e["share"] for e in look["issuers"]}
    # the size that decides a shared short name is what the funds hold: a share bought directly says nothing
    # about how large its company is
    matcher = Matcher({k: registry.report_name(k) for k in share if k not in tagged},
                      size={e["key"]: e["indirect"] for e in look["issuers"]},
                      short={k for k, x in share.items() if x >= SHORT_NAME_FLOOR})
    whole_by_tag: dict[str, list[int]] = {}
    for n, p in enumerate(vals):
        c = comps.get(p["symbol"])
        for tag, index in INDEX_TAGS.items():
            if c is not None and c.index == index and p.get("value"):
                whole_by_tag.setdefault(tag, []).append(n)
    equity = sum(share.values())
    recognisable = sum(s for k, s in share.items() if k in tagged or matcher.recognisable(k)) / equity if equity else 0.0
    # a bank, an agency or a manager that the title names only as the author of a judgement on something else is
    # not a company of that news: the same reading as NA 2, with the list on which the rule was measured
    universe = na2.universe()
    reader = Reader(universe)
    judge = judge_issuers(reader, universe, registry)
    cutoff = now() - timedelta(hours=24)
    rows, count = [], {}
    read = authors_only = 0
    for a in articles:
        tags = [t.upper() for t in a.get("tickers") or []]
        by_tag = {ugt[t] for t in tags if t in ugt}
        by_name = set(matcher.find(a["title"])) - by_tag
        left_out = {judge[t] for t in reader.companies(a)[1] if t in judge} & (by_tag | by_name)
        by_tag, by_name = by_tag - left_out, by_name - left_out
        whole = [n for t in tags for n in whole_by_tag.get(t, [])]
        r = na1.touched(look, by_tag | by_name, tags, whole)
        recent = a["first_seen"] >= cutoff
        read += recent
        authors_only += bool(recent and any(share.get(k) for k in left_out))
        for k in by_tag | by_name:
            c = count.setdefault(k, [0, 0])
            c[1] += 1
            c[0] += recent
        if recent and r["value"] > 0:
            how = [x for x, on in (("etichette di UGT", by_tag or whole or any(e["tag"] in tags for e in look["other"])),
                                   ("nome nel titolo", by_name)) if on]
            rows.append({"share": r["share"], "direct": r["direct"], "indirect": r["indirect"], "title": a["title"], "url": a.get("url"),
                         "source": news.label(a["source"]), "when": iso(a["first_seen"]),
                         "names": r["names"] + [INDEX_TAGS[t] for t in dict.fromkeys(tags) if t in whole_by_tag], "by": " e ".join(how)})
    rows.sort(key=lambda r: -r["share"])
    names = [{"name": registry.name(k), "share": round(100 * share.get(k, 0.0), 2), "day": c[0], "week": c[1]}
             for k, c in count.items() if share.get(k)]
    names.sort(key=lambda r: (-r["week"], -r["share"]))
    return rows, names, {"read": read, "touching": len(rows), "top": rows[0]["share"] if rows else 0.0,
                         "top_title": rows[0]["title"][:60] if rows else "", "recognisable": recognisable,
                         "short_floor": SHORT_NAME_FLOOR, "authors_only": authors_only}


# ------------------------------------------------------------------------------------------
# candidates
# ------------------------------------------------------------------------------------------
CANDIDATE = "candidato:"     # key of a candidate fund among the compositions


def candidates() -> list[str]:
    return list(dict.fromkeys(funds.base_symbol(c["symbol"]) for c in inputs.items("candidates") if c.get("symbol")))


def effects(look: dict, comps: dict[str, na1.Composition], summary: dict[str, dict], amount: float) -> list[dict]:
    out = []
    held = {funds.base_symbol(s): c for s, c in comps.items() if not s.startswith(CANDIDATE)}
    seen = set()
    for base, is_held in [(b, False) for b in candidates()] + [(b, True) for b in held]:
        if base in seen:
            continue
        seen.add(base)
        comp = held.get(base) or comps.get(CANDIDATE + base)
        if comp is None or not comp.holdings:
            why = "; ".join((summary.get(base) or {}).get("errors") or []) or "composizione non ancora letta"
            out.append({"symbol": base, "held": is_held, "error": why})
            continue
        e = na1.candidate_effect(look, comp, amount)
        e.update({"symbol": base, "held": base in held, "open": pages.source_text(comp)})
        out.append(e)
    return out


# ------------------------------------------------------------------------------------------
# the portfolio as the step of the network of funds reads it
# ------------------------------------------------------------------------------------------
def exposure(look: dict, vals: list[dict], comps: dict[str, na1.Composition]) -> dict:
    """Every company of the portfolio with all its identifiers and its share of the whole portfolio, and
    the fund each ETF position and each candidate is read through. The step na1_study has a registry of
    its own (all the funds of its list): the identifiers are what the two have in common."""
    members = look["registry"].members()
    total = look["total"]
    held = []
    for sym, c in comps.items():
        us = (c.of or c.fund).upper() if c.source in ("sec", "twin") else None
        if sym.startswith(CANDIDATE):
            held.append({"symbol": sym[len(CANDIDATE):], "why": "candidato", "us": us, "value": None, "share": None})
            continue
        value = sum(v["value"] for v in vals if v["symbol"] == sym and v.get("value"))
        held.append({"symbol": sym, "why": "posizione", "us": us, "value": value, "share": value / total if total else 0.0})
    return {"generated": iso(now()), "total": total,
            "issuers": [{"name": e["name"], "share": e["share"], "ids": members.get(e["key"], [])} for e in look["issuers"]],
            "funds": held}


# ------------------------------------------------------------------------------------------
# checks
# ------------------------------------------------------------------------------------------
def overlap_check() -> dict | None:
    """QQQ against the S&P 500 fund, from the two reports: share of QQQ in companies that are also in the
    other, and common part of the two portfolios. Both are compared with what others publish."""
    qqq, ivv = funds.load("QQQ"), funds.load("IVV")
    if not qqq or not ivv:
        return None
    reg = na1.Issuers()
    for c in (qqq, ivv):
        for h in c.holdings:
            if h.equity and h.weight > 0:
                reg.add(h, h.weight)
    wq, wi = na1.fund_weights(qqq, reg), na1.fund_weights(ivv, reg)
    total = sum(wq.values())
    if not total:
        return None
    common = [k for k in wq if k in wi]
    share, both = sum(wq[k] for k in common) / total, na1.overlap(wq, wi)
    return {"share": share, "overlap": both, "common": len(common), "qqq_names": len(wq), "qqq_as_of": qqq.as_of, "ivv_as_of": ivv.as_of,
            "published": PUBLISHED, "share_ok": abs(share - PUBLISHED["share"]) <= PUBLISHED["share_limit"],
            "overlap_ok": abs(both - PUBLISHED["overlap"]) <= PUBLISHED["overlap_limit"]}


def unknown_ugt() -> list[str]:
    """Companies of UGT listed in the United States whose name matches no issuer of the S&P 500 fund: a
    hint that the table of names needs one more spelling (some are simply not in the index)."""
    ivv = funds.load("IVV")
    if not ivv:
        return []
    reg = na1.Issuers()
    for h in ivv.holdings:
        if h.equity and h.weight > 0:
            reg.add(h, h.weight)
    found = funds.ugt_keys(reg)
    return sorted(t for t in funds.ugt_companies() if t not in found)


# ------------------------------------------------------------------------------------------
def main() -> None:
    t = now()
    settings = inputs.settings()
    threshold = float(settings.get("alert_pct") or ALERT_DEFAULT) / 100
    amount = float(settings.get("contribution_eur") or CONTRIBUTION_DEFAULT)
    body = read_json(config.work("na1") / "funds.json", None) or {}
    summary = {f["base"]: f for f in body.get("funds", [])}
    tolerance = float(body.get("tolerance") or 0.01)

    vals = valued(positions.load())
    comps: dict[str, na1.Composition] = {}
    for v in vals:
        if v["kind"] != "etf":
            continue
        twin = funds.twin_of(v["symbol"], v.get("isin"))
        if twin and twin["asset"]:
            v["kind"], v["tag"], v["open_note"] = "other", twin["asset"], "oro: nessuna società dentro"
            continue
        c = funds.load(funds.base_symbol(v["symbol"]))
        if c is not None:
            comps[v["symbol"]] = c
    for base in candidates():
        c = funds.load(base)
        if c is not None:
            comps[CANDIDATE + base] = c
    comps, updates, weights_note = refresh(comps)
    look = na1.look_through(vals, comps, funds.ugt_companies())
    write_json(config.work("na1") / "exposure.json", exposure(look, vals, comps), digits=None)      # before the candidates join the registry
    alerts = na1.alerts(look, threshold)
    stats = {"effective": na1.effective_number(e["value"] for e in look["issuers"]), "weights_note": weights_note}
    versions = {k: inputs.version(k) for k in ("positions", "candidates", "files", "settings")}
    through = day_of(t)

    B.write_tab("na1", "portafoglio", pages.portfolio_blocks(look, vals, comps, alerts, threshold, stats), data_through=through,
                extra={"inputs_version": versions})
    rows, names, nstats = news_rows(look, vals, comps)
    B.write_tab("na1", "notizie", pages.news_blocks(rows, names, nstats), data_through=through, extra={"inputs_version": versions})
    eff = effects(look, comps, summary, amount)
    B.write_tab("na1", "versamento", pages.contribution_blocks(eff, look, amount, stats), data_through=through, extra={"inputs_version": versions})

    frows = []
    for base, f in summary.items():
        c = funds.load(base) if f.get("as_of") else None
        frows.append(dict(f, open=pages.source_text(c) if c else None, update=updates.get(base)))
    checks = {"overlap": overlap_check(), "unknown_ugt": unknown_ugt(),
              "missing": None if body else "Le composizioni dei fondi non sono ancora state lette (passo «Composizione dei fondi (SEC, file caricati)»)."}
    B.write_tab("na1", "controllo", pages.check_blocks(frows, checks, tolerance), data_through=through, extra={"inputs_version": versions})

    unvalued = len(look["unvalued"])
    if not vals:
        message = "nessuna posizione inserita"
    else:
        top = look["issuers"][0] if look["issuers"] else None
        message = (f"{times(len(vals), 'posizione', 'posizioni')}, {pages.eur(look['total'])}; aperto in società {il_pct(look['opened_share'])}"
                   + (f"; prima società {top['name']} {pages.pct(top['share'])}" if top else "")
                   + (f"; {len(alerts)} sopra la soglia" if alerts else ""))
    warnings = [f"{p['symbol']}: {p['why']}" for p in look["unvalued"][:10]]
    if nstats.get("empty"):
        warnings.append(nstats["empty"])
    log(f"posizioni {len(vals)}, senza valore {unvalued}, fondi aperti {len(comps)}, notizie che toccano {len(rows)}")
    finish(STEP, message, data_through=through, warnings=warnings)


if __name__ == "__main__":
    run_step(STEP, main)
