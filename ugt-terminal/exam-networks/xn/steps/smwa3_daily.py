"""SMWA 3 - coordinated pumps: the archive of the announced pumps, and for the tokens followed the
signs read on the minute prices of the last 30 days.

Followed are the tokens of the news watchlist, the crypto positions (read from the brokers or entered
by hand) and the tokens added by hand in the page. For each of them the step looks for the pair
traded on Binance (against USDT, FDUSD, USDC, then BTC), reads the minute prices of the last days from
the public archive of the exchange and the last hours from its market data API, and lists the sudden
jumps: the minutes in which price and volume pass the two thresholds chosen by the study
(tools/smwa3_build.py, results/smwa3/study.json), with the same code the study used (xn/pumps.py).

The archive of the pumps and the study are part of the package: the tabs Gruppi and Verifica and the
pages of the tokens of the archive are the same every night.
"""
from __future__ import annotations

import time
from datetime import datetime, timedelta

import numpy as np

from .. import binance, config, inputs, pumps, shared
from .. import blocks as B
from .. import smwa3_pages as pages
from ..http import HttpError
from ..util import UTC, StepError, day as day_of, finish, fmt_num, iso, log, now, read_kept, run_step, write_json, times

STEP = "smwa3_daily"
DAYS = 30                                   # days in which the sudden jumps are listed
QUOTES = ("USDT", "FDUSD", "USDC", "BTC")   # the pair of a token: the first of these that Binance trades
DOLLAR = ("USDT", "FDUSD", "USDC")          # quotes worth one dollar
RECHECK_DAYS = 7                            # a token without a pair is looked for again after a week
MAX_TOKENS = 60
BUDGET = 900                                # seconds for the downloads: the first night of many tokens does not fit in one run
QUIET_HOURS = 3                 # hours without a single row after which a pair is said to be silent


# ------------------------------------------------------------------------------------------
# the tokens followed
# ------------------------------------------------------------------------------------------
def token_of(symbol) -> str:
    """BTC, btc-usd, BTC/USDT -> BTC."""
    s = str(symbol or "").strip().upper()
    for sep in ("-", "/", ":", " "):
        s = s.split(sep)[0]
    return pumps.token_key(s)


def followed() -> list[dict]:
    """Tokens to follow and why, in the order: watchlist, positions, added by hand."""
    out: dict[str, list[str]] = {}

    def add(symbol, why: str) -> None:
        k = token_of(symbol)
        if 2 <= len(k) <= 15 and why not in out.setdefault(k, []):
            out[k].append(why)

    for t in shared.values("watchlist.json", "tickers"):
        add(t, "watchlist")
    for p in shared.table("portfolio.json", "items"):
        if str(p.get("asset_class") or "").lower() == "crypto" and (p.get("quantity") or 0) > 0:
            add(p.get("symbol"), "posizione")
    for p in inputs.items("positions"):
        if p.get("kind") == "crypto":
            add(p.get("symbol"), "posizione")
    for p in inputs.items("tokens"):
        add(p.get("symbol"), "aggiunto a mano")
    return [{"token": k, "origin": v} for k, v in out.items()][:MAX_TOKENS]


# ------------------------------------------------------------------------------------------
# the pair of a token and its prices
# ------------------------------------------------------------------------------------------
def last_days(t: datetime, n: int) -> list[str]:
    """The n days before the day of t, the oldest first."""
    d0 = t.astimezone(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    return [day_of(d0 - timedelta(days=k)) for k in range(n, 0, -1)]


def find_pair(token: str, days: list[str], known: dict) -> dict:
    """The pair Binance trades for a token: {pair, listed, checked}. A pair found is kept while the
    archive goes on publishing it; a token without one is looked for again after RECHECK_DAYS."""
    stamp = days[-1]
    old = known.get(token) or {}
    recent = (days[-2], days[-3])                       # yesterday may not be published yet

    def trades(pair: str) -> bool:
        return any(binance.minutes(pair, d) is not None for d in recent)

    if old.get("pair") and trades(old["pair"]):
        return old
    if not old.get("pair") and old.get("checked") and old["checked"] > days[-1 - RECHECK_DAYS]:
        return old
    for q in QUOTES:
        pair = token + q
        if token == q or not binance.PAIR.match(pair):
            continue
        if trades(pair):
            months = binance.months(pair)
            return {"pair": pair, "listed": months[0] if months else None, "checked": stamp}
    return {"pair": None, "listed": None, "checked": stamp}


def dollars(quote: str, days: list[str]) -> dict[str, float] | None:
    """Value in dollars of one unit of the quote currency, by day; None when it cannot be read."""
    if quote in DOLLAR:
        return {d: 1.0 for d in days}
    out = {}
    for d in days:
        rows = binance.day_rows(quote + "USDT", d)
        if rows:
            out[d] = rows[-1][4]
    return out or None


_live_down: list[str] = []                  # the reason, once the market data API has failed in this run


def read_token(pair: str, days: list[str], s: dict) -> dict:
    """Minute prices of the last days of a pair and what they show: {first, last, episodes, strongest, usd, live_error}."""
    jump_min, volume_min = pages.thresholds(s)
    rows: list = []
    by_day: dict[str, float] = {}
    for d in days:
        r = binance.minutes(pair, d)
        if r:
            rows += r
            by_day[d] = sum(x[6] for x in r)
    live_error = _live_down[0] if _live_down else None
    start_live = rows[-1][0] + 60 if rows else int(datetime.fromisoformat(days[-2]).replace(tzinfo=UTC).timestamp())
    quiet = False
    if live_error is None:
        try:
            got = binance.live(pair, start_live)
            rows += got
            # a pair that trades has a row for every minute, also without exchanges: hours with no row at all
            # are a suspended pair, or an answer that is not the one expected
            quiet = not got and now().timestamp() - start_live > QUIET_HOURS * 3600
        except (HttpError, StepError) as e:           # an API that does not answer is not asked again for the other tokens
            live_error = str(e)
            _live_down.append(live_error)
    if not rows:
        return {"first": None, "last": None, "episodes": [], "strongest": None, "usd": None, "live_error": live_error, "quiet": quiet}
    start = int(datetime.fromisoformat(days[0]).replace(tzinfo=UTC).timestamp())
    last = rows[-1][0]
    g = pumps.Minutes(rows, start, last + 60)
    first = min(len(g), pumps.BASE_FROM)
    episodes = pumps.episodes(g, jump_min, volume_min, first=first)
    jump, mult = g.footprint()
    strongest = None
    if len(g) > first and np.isfinite(jump[first:]).any():
        k = first + int(np.nanargmax(jump[first:]))
        strongest = {"time": g.time(k), "jump": float(jump[k]), "volume": float(mult[k])}
    usd = None
    quote = binance.split(pair)[1]
    rate = dollars(quote, [d for d in days if d in by_day][-DAYS:])
    if rate:
        v = sorted(by_day[d] * rate[d] for d in by_day if d in rate)
        if len(v) >= 10:
            usd = v[len(v) // 2] if len(v) % 2 else (v[len(v) // 2 - 1] + v[len(v) // 2]) / 2
    return {"first": g.time(first), "last": last, "episodes": episodes, "strongest": strongest, "usd": usd, "live_error": live_error,
            "quiet": quiet}


# ------------------------------------------------------------------------------------------
# tabs
# ------------------------------------------------------------------------------------------
def tab_cerca(a: pages.Archive, s: dict, tokens: list[dict]) -> tuple[list[dict], dict]:
    src = s["source"]
    out = [pages.archive_kpis(a, s, tokens),
           B.notice(f"L'archivio copre {fmt_num(src['groups'])} gruppi Telegram dal {src['first'][:4]} al {src['last'][:4]}: un token assente non è per questo "
                    f"pulito. Il confronto è sulla sola sigla: su exchange diversi, o ad anni di distanza, la stessa sigla può indicare monete diverse.")]
    return out, pages.picker(a, tokens)


def tab_segni(a: pages.Archive, s: dict, tokens: list[dict]) -> list[dict]:
    out = []
    failed = [t for t in tokens if t.get("error")]
    if failed:
        out.append(B.notice(f"Prezzi non letti per {', '.join(t['token'] for t in failed)}: {failed[0]['error']}.", "error"))
    errors = sorted({t["live_error"] for t in tokens if t.get("live_error")})
    if errors:
        out.append(B.notice(f"Le ultime ore non sono state lette per {fmt_num(sum(1 for t in tokens if t.get('live_error')))} token: {errors[0]}. "
                            f"I prezzi arrivano fino all'ultimo giorno pubblicato nell'archivio di Binance.", "warn"))
    quiet = [t["token"] for t in tokens if t.get("quiet")]
    if quiet:
        out.append(B.notice(f"Binance non riporta scambi nelle ultime ore per {', '.join(quiet)}: la coppia può essere sospesa. "
                            f"I prezzi arrivano fino all'ultimo giorno pubblicato nell'archivio.", "warn"))
    out.append(pages.followed_table(tokens, a, s))
    none = [t["token"] for t in tokens if not t.get("pair") and not t.get("error")]
    if none:
        out.append(B.text(None, [f"Senza una coppia su Binance tra {', '.join(QUOTES)}: {', '.join(none)}. Per queste sigle i prezzi non sono letti."]))
    return out + pages.signs_blocks(s)


def main() -> None:
    t = now()
    s = pages.study()
    if s is None:
        raise StepError("manca lo studio sui pump dell'archivio (results/smwa3/study.json): l'immagine del servizio va ricostruita")
    a = pages.Archive()
    if not a.pumps:
        raise StepError("manca il registro dei pump (xn/data/smwa3_pumps.csv): l'immagine del servizio va ricostruita")
    days = last_days(t, DAYS + 2)
    state_path = config.work("smwa3") / "pairs.json"
    known = read_kept(state_path, None) or {}
    tokens = followed()
    started = time.monotonic()
    for tok in tokens:
        old = known.get(tok["token"]) or {}
        tok.update(pair=old.get("pair"), listed=old.get("listed"), episodes=[], strongest=None, usd=None, first=None, last=None,
                   live_error=None, quiet=False, error=None)
        if time.monotonic() - started > BUDGET:
            tok["error"] = "tempo dell'esecuzione esaurito, i prezzi saranno letti alla prossima"
            continue
        try:                                           # one token that cannot be read does not stop the others
            info = find_pair(tok["token"], days, known)
            known[tok["token"]] = info
            tok.update(pair=info["pair"], listed=info["listed"])
            if info["pair"]:
                tok.update(read_token(info["pair"], days, s))
                log(f"{tok['token']}: {info['pair']}, salti improvvisi {len(tok['episodes'])}, prezzi fino a {pages.utc(tok['last']) if tok['last'] else 'n.d.'}")
            else:
                log(f"{tok['token']}: nessuna coppia su Binance")
        except (HttpError, StepError) as e:
            tok["error"] = str(e)
            log(f"{tok['token']}: prezzi non letti ({e})")
    write_json(state_path, known)

    by_token = {tok["token"]: tok for tok in tokens}
    stamp = iso(t)
    keys = set(a.by_token) | set(by_token)
    for key in keys:
        B.write_data("smwa3", f"token-{key}", {"generated": stamp, "blocks": pages.token_blocks(key, a, s, by_token.get(key))})
    keep = {f"token-{key}.json" for key in keys}
    for p in config.out("smwa3").glob("token-*.json"):         # tokens no longer followed: their page would stay at its last day
        if p.name not in keep:
            p.unlink(missing_ok=True)
    last = max((tok["last"] for tok in tokens if tok.get("last")), default=None)
    through = pages.utc(last)[:10] if last else None
    versions = {"inputs_version": {k: inputs.version(k) for k in ("tokens", "positions")}}
    blocks, picker = tab_cerca(a, s, tokens)
    B.write_tab("smwa3", "cerca", blocks, data_through=through, extra={"picker": picker, **versions})
    B.write_tab("smwa3", "segni", tab_segni(a, s, tokens), data_through=through, extra=versions)
    B.write_tab("smwa3", "gruppi", pages.groups_blocks(s), data_through=s["source"]["last"])
    B.write_tab("smwa3", "verifica", pages.check_blocks(s), data_through=s["source"]["last"])

    read = [tok for tok in tokens if tok.get("pair") and tok.get("last") and not tok.get("error")]
    failed = [tok for tok in tokens if tok.get("error")]
    jumps = sum(len(tok["episodes"]) for tok in read)
    in_archive = [tok["token"] for tok in tokens if a.by_token.get(tok["token"])]
    if not read and (failed or any(tok.get("pair") for tok in tokens)):          # the tabs of the archive are written all the same
        raise StepError("nessun prezzo letto da Binance per i token seguiti" + (f": {failed[0]['error']}" if failed else ""))
    msg = (f"{times(len(tokens), 'token seguito', 'token seguiti')}, {times(len(read), 'letto', 'letti')} su Binance: "
           + ("nessun salto improvviso" if not jumps else "1 salto improvviso" if jumps == 1 else f"{fmt_num(jumps)} salti improvvisi")
           + f" negli ultimi {DAYS} giorni; "
           + (f"in archivio {', '.join(in_archive[:4])}" if in_archive else "nessuno nell'archivio dei pump")) if tokens else \
        f"nessun token seguito; archivio di {fmt_num(len(a.pumps))} pump consultabile"
    warnings = []
    if failed:
        warnings.append(f"prezzi non letti per {', '.join(tok['token'] for tok in failed[:6])}: {failed[0]['error']}")
    errors = [tok for tok in read if tok.get("live_error")]
    if errors:
        warnings.append(f"ultime ore non lette per {fmt_num(len(errors))} token ({errors[0]['live_error']})")
    quiet = [tok["token"] for tok in read if tok.get("quiet")]
    if quiet:
        warnings.append(f"nessuno scambio riportato da Binance nelle ultime ore per {', '.join(quiet[:6])}")
    finish(STEP, msg, data_through=through, warnings=warnings)


if __name__ == "__main__":
    run_step(STEP, main)
