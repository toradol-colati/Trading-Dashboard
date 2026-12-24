"""NA 1 - what is inside every fund: the composition of the ETFs of the portfolio and of the candidates.

For each fund the step looks, in this order, for: the file of holdings uploaded in the Controllo tab; the
report to the SEC of the United States fund that follows the same index, when the fund is European (table
xn/data/na1_twins.csv); the report to the SEC of the fund itself, when it is registered there. With more
than one source, the most recent portfolio wins. A fund that has none stays closed and the page says why.

Two more things are done here because they need the same reports: the tickers of the United States shares
(OpenFIGI, from the CUSIP), with which the daily step moves the weights with the prices, and the check that
the weights of a report, with the prices of the next one, give back the return the fund states.

IVV and QQQ are always read: the Controllo tab compares their overlap with the published figure.
"""
from __future__ import annotations

from .. import config, figi, funds, inputs, positions, sec
from ..na1 import Composition
from ..util import StepError, Waiting, finish, iso, log, now, run_step, write_json, times

STEP = "na1_funds"
ALWAYS = ("IVV", "QQQ")
REPORTS = 2                      # the last two reports: the check rebuilds the return between them
MAX_FUNDS = 60


def uploads() -> dict[str, dict]:
    """Last file uploaded for each fund, by the base symbol."""
    out: dict[str, dict] = {}
    for f in inputs.items("files"):
        if f.get("purpose") == "na1_holdings" and f.get("target"):
            base = funds.base_symbol(f["target"])
            if base not in out or str(f.get("created_at") or "") > str(out[base].get("created_at") or ""):
                out[base] = f
    return out


def from_file(base: str, item: dict) -> Composition:
    name = str(item.get("filename") or "")
    comp = funds.composition_from_rows(funds.read_rows(inputs.file_bytes(item), name or str(item.get("stored") or "")), base)
    comp.as_of = comp.as_of or str(item.get("created_at") or "")[:10]
    comp.filed = str(item.get("created_at") or "")[:10]
    comp.name = str(item.get("filename") or "")
    return comp


def from_sec(base: str, us: str, twin: dict | None) -> tuple[Composition, dict | None]:
    reports = sec.latest(us, REPORTS)
    comp = sec.composition(reports[0], base)
    if twin:
        comp.source, comp.of, comp.index, comp.exact = "twin", us, twin["index"], twin["exact"]
    check = None
    if len(reports) > 1:
        check = sec.rebuilt_return(reports[1], reports[0])
        check.update({"from": reports[1].as_of, "to": reports[0].as_of})
    sec.save_summary(us, reports)
    return comp, check


def open_fund(symbol: str, isin: str, files: dict[str, dict]) -> dict:
    """One row of the summary: what was found for a fund and, when found, the composition (key comp)."""
    base = funds.base_symbol(symbol)
    twin = funds.twin_of(symbol, isin)
    row: dict = {"symbol": symbol, "base": base, "errors": [], "comp": None, "check": None}
    if twin and twin["asset"]:
        row.update({"asset": twin["asset"], "name": twin["name"]})
        return row                                     # gold and the like: no companies inside
    if not funds.storable(base):                       # "^GSPC", "BTC=F": the ticker of an index or of a future, not of a fund
        row["errors"].append("la sigla non è quella di un fondo (lettere, cifre e trattino): la posizione va inserita con un altro tipo")
        return row
    found: list[Composition] = []
    if base in files:
        try:
            found.append(from_file(base, files[base]))
        except (StepError, OSError, ValueError) as e:
            row["errors"].append(f"file caricato non leggibile: {e}")
    try:
        comp, row["check"] = from_sec(base, twin["twin"] if twin else base, twin)
        found.append(comp)
    except sec.SecError as e:
        if not (twin is None and "non elenca" in str(e)):
            row["errors"].append(str(e))
        elif not found:
            row["errors"].append("non è un fondo registrato negli Stati Uniti e non ha un gemello in tabella: "
                                 "serve il file dei titoli pubblicato dall'emittente (scheda Controllo)")
    if found:
        row["comp"] = max(found, key=lambda c: c.as_of)
        if twin and not row["comp"].index:
            row["comp"].index = twin["index"]
    return row


def add_tickers(comps: list[Composition]) -> int:
    """Tickers of the United States shares, the heaviest first (the service answers ten codes a request)."""
    weight: dict[str, float] = {}
    for c in comps:
        for h in c.holdings:
            if h.equity and not h.ticker and len(h.cusip) == 9 and h.weight > 0:
                weight[h.cusip] = max(weight.get(h.cusip, 0.0), h.weight)
    known = figi.tickers(sorted(weight, key=lambda k: -weight[k]))
    n = 0
    for c in comps:
        for h in c.holdings:
            if h.equity and not h.ticker and known.get(h.cusip):
                h.ticker = known[h.cusip]
                n += 1
    return n


def main() -> None:
    wanted = positions.fund_symbols()
    for s in ALWAYS:
        if s not in {funds.base_symbol(w["symbol"]) for w in wanted}:
            wanted.append({"symbol": s, "isin": "", "why": "controllo"})
    if len(wanted) > MAX_FUNDS:
        raise StepError(f"troppi fondi da aprire ({len(wanted)}): il limite è {MAX_FUNDS}")
    files = uploads()
    rows = []
    contact_missing, waits = None, False
    for w in wanted:
        try:
            row = open_fund(w["symbol"], w["isin"], files)
        except StepError as e:                         # the contact for the SEC is missing: the same for every fund
            contact_missing, waits = str(e), isinstance(e, Waiting)
            row = {"symbol": w["symbol"], "base": funds.base_symbol(w["symbol"]), "errors": [str(e)], "comp": None, "check": None}
            if row["base"] in files:
                try:
                    row["comp"] = from_file(row["base"], files[row["base"]])
                except (StepError, OSError, ValueError) as e2:
                    row["errors"].append(f"file caricato non leggibile: {e2}")
        row["why"] = w["why"]
        rows.append(row)
        log(f"{w['symbol']}: " + (f"{row['comp'].source} {row['comp'].as_of}, {len(row['comp'].holdings)} righe" if row["comp"]
                                  else row.get("asset") or "; ".join(row["errors"]) or "chiuso"))
    comps = [r["comp"] for r in rows if r["comp"]]
    tickers = add_tickers([c for c in comps if c.source in ("sec", "twin")]) if comps else 0
    for c in comps:
        funds.save(c)
    summary = []
    for r in rows:
        c = r["comp"]
        summary.append({"symbol": r["symbol"], "base": r["base"], "why": r["why"], "asset": r.get("asset"), "errors": r["errors"],
                        "source": c.source if c else None, "of": c.of if c else None, "index": c.index if c else None,
                        "exact": c.exact if c else None, "as_of": c.as_of if c else None, "filed": c.filed if c else None,
                        "name": (c.name if c else r.get("name")) or "", "lines": len(c.holdings) if c else 0,
                        "opened": c.opened if c else 0.0, "with_ticker": sum(h.weight for h in c.holdings if h.equity and h.ticker) if c else 0.0,
                        "check": r["check"]})
    write_json(config.work("na1") / "funds.json", {"generated": iso(now()), "tolerance": sec.TOLERANCE, "funds": summary})
    opened = [r for r in rows if r["comp"] and r["why"] != "controllo"]
    asked = [r for r in rows if r["why"] != "controllo" and not r.get("asset")]
    closed = [r["symbol"] for r in asked if not r["comp"]]
    if contact_missing and not comps:
        raise (Waiting if waits else StepError)(contact_missing)
    last = max((c.as_of for c in comps), default=None)
    message = (f"{len(opened)} {'fondo aperto' if len(opened) == 1 else 'fondi aperti'} su {len(asked)}" if asked
               else "nessun fondo tra posizioni e candidati")
    if closed:
        message += f"; senza composizione: {', '.join(closed[:6])}"
    # the missing contact is said once, not once for each fund
    warnings = [f"{r['symbol']}: {e}" for r in rows for e in r["errors"] if e != contact_missing]
    if contact_missing:
        warnings.insert(0, contact_missing)
    finish(STEP, message + (f"; {times(tickers, 'titolo', 'titoli')} con il ticker" if tickers else ""), data_through=last, warnings=warnings[:20])


if __name__ == "__main__":
    run_step(STEP, main)
