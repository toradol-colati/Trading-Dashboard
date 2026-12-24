"""The positions of the portfolio as the NA 1 steps read them: the ones entered by hand in the page and
the ones UGT reads from the brokers."""
from __future__ import annotations

from . import config, funds, inputs
from .util import read_json


def _feed_kind(p: dict) -> str:
    klass = str(p.get("asset_class") or "").lower()
    if klass == "crypto":
        return "crypto"
    if "etf" in klass or "fund" in klass or funds.twin_of(str(p.get("symbol") or "")):
        return "etf"
    return "stock" if klass in ("equity", "stock", "stocks", "equities", "share", "shares") else "other"


def load() -> list[dict]:
    """{symbol, kind (etf, stock, crypto, other), quantity, value_eur, broker, name, isin, origin}.
    origin: "mano" for a position entered in the page, "broker" for one read by UGT from a broker."""
    out = []
    for p in inputs.items("positions"):
        if not p.get("symbol"):
            continue
        out.append({"symbol": str(p["symbol"]).upper(), "kind": p.get("kind") or "other", "quantity": p.get("quantity"),
                    "value_eur": p.get("value_eur"), "broker": p.get("broker") or "", "name": p.get("name") or "",
                    "isin": p.get("isin") or "", "origin": "mano"})
    try:
        feed = read_json(config.work("feed") / "portfolio.json", None) or {}
    except ValueError:
        feed = {}
    for p in feed.get("items", []):
        if p.get("symbol") and (p.get("quantity") or 0) > 0:
            out.append({"symbol": str(p["symbol"]).upper(), "kind": _feed_kind(p), "quantity": float(p["quantity"]), "value_eur": None,
                        "broker": p.get("broker_label") or p.get("broker_code") or "", "name": "", "isin": "", "origin": "broker"})
    return out


def fund_symbols() -> list[dict]:
    """Funds to open: the ETF positions and the candidates of the Versamento tab. {symbol, isin, why}"""
    seen: dict[str, dict] = {}
    for p in load():
        if p["kind"] == "etf":
            seen.setdefault(funds.base_symbol(p["symbol"]), {"symbol": p["symbol"], "isin": p["isin"], "why": "posizione"})
    for c in inputs.items("candidates"):
        if c.get("symbol"):
            seen.setdefault(funds.base_symbol(c["symbol"]), {"symbol": str(c["symbol"]).upper(), "isin": "", "why": "candidato"})
    return list(seen.values())
