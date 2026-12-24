"""DefiLlama: which protocol holds which token, and what the stablecoins are worth.

`/protocols` lists every protocol with its value today; `/protocol/<slug>` gives, day by day
since 2019, the dollars of each token a protocol holds (`tokensInUsd`, by token symbol). The
second answer can weigh tens of megabytes (Curve: 75), so a file is downloaded, reduced to the
days asked and deleted. Nothing here knows about contagion: see r/na3_contagion.R.
"""
from __future__ import annotations

import bisect
import json
import re
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from . import config
from .http import HttpError, cached_json, download
from .util import StepError

API = "https://api.llama.fi"
STABLES = "https://stablecoins.llama.fi"
COINS = "https://coins.llama.fi"
DAY = 86400
# Not protocols that hold tokens under a contract with rules: custody of an exchange, and the
# native coins of a chain counted as its own "protocol".
EXCLUDED_CATEGORIES = {"CEX", "Chain"}
MAX_DETAIL_BYTES = 400_000_000


def day_ts(day: str) -> int:
    return int(datetime.fromisoformat(day).replace(tzinfo=timezone.utc).timestamp())


def ts_day(ts: float) -> str:
    return datetime.fromtimestamp(int(ts), timezone.utc).date().isoformat()


def protocols(max_age_hours: float = 20) -> list[dict]:
    rows = cached_json(f"{API}/protocols", "llama", max_age_hours, timeout=120)
    if not isinstance(rows, list) or len(rows) < 1000:
        raise StepError("DefiLlama: elenco dei protocolli incompleto o in un formato inatteso")
    return rows


def meta(p: dict) -> dict:
    """What the list says of a protocol, with the fields that tie it to the tokens it issues."""
    asset = p.get("assetToken")
    return {"slug": p.get("slug"), "name": p.get("name"), "category": p.get("category") or "", "parent": (p.get("parentProtocol") or "").replace("parent#", ""),
            "tvl": float(p.get("tvl") or 0.0), "chains": list(p.get("chains") or [])[:40], "listed": int(p.get("listedAt") or 0),
            "misrepresented": bool(p.get("misrepresentedTokens")), "asset_token": asset if isinstance(asset, str) and asset.strip() not in ("", "-") else None,
            "stablecoins": [str(x) for x in (p.get("stablecoins") or []) if x]}


# The name of a protocol becomes part of an address and of a file name: letters, digits and the few signs the
# source uses ("synthetix-v1+v2", "dinero-(pxeth)", "yay!"), never a separator of folders.
SLUG = re.compile(r"[A-Za-z0-9][A-Za-z0-9._+!()\[\]~@=,'&-]{0,99}")


def select(rows: Iterable[dict], top: int, also: Iterable[str] = ()) -> list[dict]:
    """The `top` protocols by value today that hold tokens under rules of their own, plus the named ones."""
    usable = [meta(p) for p in rows if isinstance(p.get("slug"), str) and SLUG.fullmatch(p["slug"])
              and (p.get("category") or "") not in EXCLUDED_CATEGORIES]
    usable.sort(key=lambda m: (-m["tvl"], m["slug"]))
    chosen = {m["slug"]: m for m in usable[:top]}
    wanted = set(also)
    for m in usable:
        if m["slug"] in wanted:
            chosen.setdefault(m["slug"], m)
    return list(chosen.values())


def _closest(dates: list[int], target: int, tolerance: int) -> int | None:
    """Position of the point closest to `target`, if within `tolerance` seconds."""
    if not dates:
        return None
    i = bisect.bisect_left(dates, target)
    best = min((j for j in (i - 1, i) if 0 <= j < len(dates)), key=lambda j: abs(dates[j] - target))
    return best if abs(dates[best] - target) <= tolerance else None


def _token_rows(detail: dict) -> list[dict]:
    rows = [r for r in detail.get("tokensInUsd") or [] if isinstance(r, dict) and isinstance(r.get("tokens"), dict) and r.get("date") is not None]
    rows.sort(key=lambda r: int(r["date"]))
    return rows


def _tvl_rows(detail: dict) -> list[tuple[int, float]]:
    return sorted(((int(r["date"]), float(r.get("totalLiquidityUSD") or 0.0)) for r in detail.get("tvl") or []
                   if isinstance(r, dict) and r.get("date") is not None), key=lambda x: x[0])


def _holdings(row: dict | None, min_usd: float) -> tuple[dict[str, float], float]:
    """Dollars by token symbol (upper case) of one point; what is under `min_usd` is summed apart."""
    tokens: dict[str, float] = {}
    small = 0.0
    for sym, usd in ((row or {}).get("tokens") or {}).items():
        try:
            v = float(usd)
        except (TypeError, ValueError):
            continue
        if not (v == v) or v <= 0 or v == float("inf"):           # NaN, nothing, or a broken price
            continue
        if v < min_usd:
            small += v
        else:
            key = " ".join(str(sym).split()).upper()
            tokens[key] = tokens.get(key, 0.0) + v
    return {k: round(v, 2) for k, v in sorted(tokens.items(), key=lambda kv: (-kv[1], kv[0]))}, round(small, 2)


def latest(detail: dict, min_usd: float = 1000.0) -> dict | None:
    """The last point of a protocol: {"t", "tvl", "tokens": {symbol: dollars}, "small"}; None without points.
    tvl is the total declared by DefiLlama at the point closest in time (within 36 hours), when there is one."""
    rows, tvl = _token_rows(detail), _tvl_rows(detail)
    if not rows and not tvl:
        return None
    t = int(rows[-1]["date"]) if rows else tvl[-1][0]
    j = _closest([x for x, _ in tvl], t, 36 * 3600)
    tokens, small = _holdings(rows[-1] if rows else None, min_usd)
    return {"t": t, "tvl": tvl[j][1] if j is not None else None, "tokens": tokens, "small": small}


def extract(detail: dict, days: Iterable[str], windows: Iterable[tuple[str, str]] = (), min_usd: float = 1000.0) -> dict:
    """Reduces the answer of /protocol/<slug> to the days asked.

    snapshots[day] = {"t": time of the point, "tvl": total, "tokens": {symbol: dollars}, "small"} for each
    day with a point within 36 hours of its 00:00 UTC; tokens under `min_usd` are summed in "small".
    series = [[day, tvl], ...] inside the windows (one total a day)."""
    rows, tvl = _token_rows(detail), _tvl_rows(detail)
    dates = [int(r["date"]) for r in rows]
    tvl_dates = [t for t, _ in tvl]
    first = min(dates[:1] + tvl_dates[:1], default=None)
    last = max(dates[-1:] + tvl_dates[-1:], default=None)
    out: dict[str, Any] = {"snapshots": {}, "series": [], "first": ts_day(first) if first else None, "last": ts_day(last) if last else None}
    for d in days:
        target = day_ts(d)
        i = _closest(dates, target, 36 * 3600)
        j = _closest(tvl_dates, target, 36 * 3600)
        if i is None and j is None:
            continue
        tokens, small = _holdings(rows[i] if i is not None else None, min_usd)
        out["snapshots"][d] = {"t": dates[i] if i is not None else tvl_dates[j], "tvl": tvl[j][1] if j is not None else None,
                               "tokens": tokens, "small": small}
    for a, b in windows:
        lo, hi = bisect.bisect_left(tvl_dates, day_ts(a)), bisect.bisect_right(tvl_dates, day_ts(b) + DAY - 1)
        seen = set()
        for t, v in tvl[lo:hi]:
            d = ts_day(t)
            if d not in seen:                           # one point a day (the first)
                seen.add(d)
                out["series"].append([d, round(v, 2)])
    return out


def fetch_detail(slug: str, tmp_dir: Path | None = None) -> dict:
    """Downloads /protocol/<slug> to a temporary file, parses it and deletes it."""
    if not isinstance(slug, str) or not SLUG.fullmatch(slug):
        raise HttpError(0, f"{API}/protocol/", "nome di protocollo inatteso")
    tmp_dir = tmp_dir or config.cache("llama-detail")
    path = tmp_dir / f"{slug}.json"
    try:
        download(f"{API}/protocol/{slug}", path, timeout=300, max_bytes=MAX_DETAIL_BYTES, compress=True)
        with open(path, "rb") as f:
            body = json.load(f)
    except json.JSONDecodeError:
        raise HttpError(0, f"{API}/protocol/{slug}", "risposta non in formato JSON") from None
    finally:
        path.unlink(missing_ok=True)
    if not isinstance(body, dict) or "tokensInUsd" not in body and "tvl" not in body:
        raise HttpError(0, f"{API}/protocol/{slug}", "formato inatteso")
    return body


def stablecoins(max_age_hours: float = 20) -> list[dict]:
    """The stablecoins followed by DefiLlama: id, symbol, name, peg, mechanism, dollars in circulation, price."""
    body = cached_json(f"{STABLES}/stablecoins?includePrices=true", "llama", max_age_hours, timeout=120)
    rows = (body or {}).get("peggedAssets")
    if not isinstance(rows, list) or len(rows) < 50:
        raise StepError("DefiLlama: elenco delle stablecoin incompleto o in un formato inatteso")
    out = []
    for p in rows:
        peg = p.get("pegType") or ""
        circ = (p.get("circulating") or {}).get(peg)
        price = p.get("price")
        out.append({"id": str(p.get("id")), "symbol": str(p.get("symbol") or "").strip(), "name": str(p.get("name") or "").strip(), "peg": peg,
                    "mechanism": (p.get("pegMechanism") or "").replace("crytpo", "crypto"), "gecko": p.get("gecko_id") or "",
                    "circulating": float(circ) if isinstance(circ, (int, float)) else None,
                    "price": float(price) if isinstance(price, (int, float)) and price > 0 else None})
    return out


def stable_prices(max_age_hours: float = 20) -> tuple[list[str], dict[str, list[float | None]]]:
    """Daily prices (00:00 UTC) of the stablecoins by gecko id: days, and one list per coin aligned to them."""
    rows = cached_json(f"{STABLES}/stablecoinprices", "llama", max_age_hours, timeout=180)
    if not isinstance(rows, list) or len(rows) < 100:
        raise StepError("DefiLlama: storia dei prezzi delle stablecoin incompleta o in un formato inatteso")
    rows = sorted((r for r in rows if isinstance(r, dict) and int(r.get("date") or 0) > 1_500_000_000 and isinstance(r.get("prices"), dict)),
                  key=lambda r: int(r["date"]))
    days = [ts_day(int(r["date"])) for r in rows]
    coins = sorted({k for r in rows for k in r["prices"]})
    series: dict[str, list[float | None]] = {}
    for c in coins:
        series[c] = [(float(r["prices"][c]) if isinstance(r["prices"].get(c), (int, float)) and r["prices"][c] > 0 else None) for r in rows]
    return days, series


def stable_history(coin_id: str, max_age_hours: float = 24 * 30) -> list[tuple[str, float]]:
    """Units in circulation of one stablecoin, day by day (00:00 UTC): [(day, units), ...]."""
    rows = cached_json(f"{STABLES}/stablecoincharts/all?stablecoin={urllib.parse.quote(str(coin_id))}", "llama", max_age_hours, timeout=120)
    out = []
    for r in rows if isinstance(rows, list) else []:
        values = [v for v in ((r or {}).get("totalCirculating") or {}).values() if isinstance(v, (int, float))]
        if r.get("date") and values:
            out.append((ts_day(int(r["date"])), float(values[0])))
    return out


def chart(coin: str, start: int, span: int, period: str = "1h", max_age_hours: float = 24 * 30) -> list[tuple[int, float]]:
    """Prices of one coin of the DefiLlama coins API (such as coingecko:dai): `span` points from the
    time `start`, one per `period`, as [(time, dollars), ...]. The source allows 500 points a request."""
    url = f"{COINS}/chart/{urllib.parse.quote(coin, safe=':')}?start={int(start)}&span={int(span)}&period={period}"
    body = cached_json(url, "llama", max_age_hours, timeout=60)
    c = ((body or {}).get("coins") or {}).get(coin) or {}
    out = []
    for p in c.get("prices") or []:
        try:
            ts, price = int(p["timestamp"]), float(p["price"])
        except (KeyError, TypeError, ValueError):
            continue
        if price > 0:
            out.append((ts, price))
    return sorted(out)
