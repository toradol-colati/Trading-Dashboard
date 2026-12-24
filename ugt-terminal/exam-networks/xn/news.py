"""News archive of UGT as fetched by the `feed` step (work/feed/news.jsonl).

The time that orders the articles is `first_seen`: the earlier of publication and collection.
The publication time alone cannot be trusted, because the collector rewrites it when a feed
serves the same article again."""
from __future__ import annotations

from datetime import datetime, timedelta

from . import config
from .util import StepError, now, parse_ts, read_json, read_jsonl

# source codes of the UGT collector (worker-nlp) and the names shown in the pages
SOURCE_LABEL = {
    "COINTELEGRAPH": "Cointelegraph", "COINDESK": "CoinDesk", "THEBLOCK": "The Block", "WSJ": "WSJ",
    "BLOOMBERG": "Bloomberg", "FINANCIALTIMES": "Financial Times", "ILSOLE24ORE": "Il Sole 24 Ore",
    "CRYPTOPANIC": "CryptoPanic", "REUTERS": "Reuters",
}


def label(source: str) -> str:
    return SOURCE_LABEL.get(source, source if len(source) <= 5 else source.title())


def meta() -> dict:
    m = read_json(config.work("feed") / "meta.json", None)
    if not isinstance(m, dict):
        raise StepError("archivio delle notizie non ancora letto dalla UGT (passo «Notizie e posizioni»)")
    return m


def load(days: int | None = None, end: datetime | None = None) -> list[dict]:
    """Articles ordered by first_seen. Each has: id, source, url, title, body, published_at,
    ingested_at, first_seen (datetime), tickers (list)."""
    meta()
    end = end or now()
    start = end - timedelta(days=days) if days else None
    rows = []
    for r in read_jsonl(config.work("feed") / "news.jsonl"):
        t = parse_ts(r.get("first_seen"))
        if t is None or (start and t < start) or t > end + timedelta(hours=1):
            continue
        r["first_seen"] = t
        rows.append(r)
    rows.sort(key=lambda r: (r["first_seen"], r["id"]))
    return rows
