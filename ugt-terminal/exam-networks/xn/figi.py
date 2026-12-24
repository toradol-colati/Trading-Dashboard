"""OpenFIGI: from the CUSIP of a security to its ticker on the United States exchanges.

The public mapping service takes ten identifiers a request and twenty-five requests a minute without a
key. A ticker found is kept for good (cache/figi/cusip.json); a CUSIP the service does not know is asked
again after a month. Only the code of the security is sent: nothing about who asks.
"""
from __future__ import annotations

from datetime import timedelta

from . import config
from .http import HttpError, post_json
from .util import day, log, now, read_kept, write_json

URL = "https://api.openfigi.com/v3/mapping"
BATCH = 10
RETRY_UNKNOWN_DAYS = 30
SHARE_TYPES = ("Common Stock", "REIT", "ADR", "Depositary Receipt", "NY Reg Shrs", "Ltd Part", "MLP", "Tracking Stk", "Unit")


def _store():
    return config.cache("figi") / "cusip.json"


def _pick(data: list[dict]) -> str:
    """Ticker of the listing to keep among the ones returned for a CUSIP: a share, on the US composite."""
    best = ""
    for d in data or []:
        t = str(d.get("ticker") or "").strip().upper()
        if not t or " " in t:
            continue
        if d.get("exchCode") == "US" and (d.get("securityType") in SHARE_TYPES or d.get("marketSector") == "Equity"):
            return t
        best = best or t
    return best


def tickers(cusips: list[str], max_requests: int = 200) -> dict[str, str]:
    """CUSIP -> ticker ("" when unknown) for the codes given. Asks the service only for the ones never
    seen, at most `max_requests` requests a run: the rest waits for the next run."""
    known = read_kept(_store(), None)
    known = known if isinstance(known, dict) else {}
    today = day(now())
    retry_before = day(now() - timedelta(days=RETRY_UNKNOWN_DAYS))
    wanted = []
    for c in dict.fromkeys(c for c in cusips if len(c) == 9 and c.isalnum() and set(c) != {"0"}):
        hit = known.get(c)
        if hit is None or (not hit[0] and hit[1] < retry_before):
            wanted.append(c)
    asked = 0
    for i in range(0, len(wanted), BATCH):
        if asked >= max_requests:
            log(f"OpenFIGI: {len(wanted) - i} codici rimandati alla prossima esecuzione")
            break
        part = wanted[i:i + BATCH]
        try:
            body = post_json(URL, [{"idType": "ID_CUSIP", "idValue": c, "exchCode": "US"} for c in part], timeout=60, retries=3, pause=20.0, growth=2.0)
        except HttpError as e:
            log(f"OpenFIGI non risponde ({e}): {len(wanted) - i} codici senza ticker per ora")
            break
        asked += 1
        if not isinstance(body, list) or len(body) != len(part):
            log("OpenFIGI: risposta in un formato inatteso, lettura interrotta")
            break
        for c, item in zip(part, body):
            known[c] = [_pick(item.get("data") if isinstance(item, dict) else None), today]
        if asked % 20 == 0:
            write_json(_store(), known, digits=None)
    if asked:
        write_json(_store(), known, digits=None)
    return {c: known[c][0] for c in cusips if c in known}


def yahoo_symbol(ticker: str) -> str:
    """BRK/B (OpenFIGI) -> BRK-B (Yahoo)."""
    return ticker.replace("/", "-").replace(".", "-")
