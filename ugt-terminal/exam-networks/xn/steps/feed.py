"""Reads from the UGT API what the projects need: the news archive of the last weeks, the
positions known to UGT and the news ranking of the last days. The API refuses when UGT is in
mock mode, and so does this step: invented data never enter the projects."""
from __future__ import annotations

import urllib.parse
from datetime import timedelta

from .. import config
from ..http import HttpError, fetch_json
from ..util import StepError, day, finish, iso, log, now, parse_ts, run_step, write_json, write_jsonl

STEP = "feed"
WINDOW_DAYS = 60
RANKING_DAYS = 7


def api(path: str, **params) -> dict:
    url = f"{config.API}{path}"
    if params:
        url += "?" + urllib.parse.urlencode(params)
    try:
        body = fetch_json(url, timeout=60, retries=2)
    except HttpError as e:
        if e.status == 503:
            raise StepError("la UGT è in modalità mock o il database non risponde: nessun dato reale da leggere")
        raise StepError(f"API della UGT non raggiungibile ({e})")
    if not isinstance(body, (dict, list)):
        raise StepError(f"risposta inattesa da {path}")
    return body


def fetch_news(since: str) -> list[dict]:
    rows: dict[str, dict] = {}
    cursor: dict | None = None
    for _ in range(500):
        params = {"since": since, "limit": 1000}
        if cursor:
            params.update(cursor)
        body = api("/api/exam/feed/news", **params)
        if body.get("mode") != "live":
            raise StepError("la UGT non dichiara dati reali per le notizie")
        for r in body.get("items", []):
            if not r.get("id") or not r.get("title") or parse_ts(r.get("first_seen")) is None:
                continue
            rows[r["id"]] = {
                "id": r["id"], "source": str(r.get("source_code") or "").upper(), "url": r.get("url"),
                "title": str(r["title"]).strip(), "body": r.get("body") or "",
                "published_at": r.get("published_at"), "ingested_at": r.get("ingested_at"),
                "first_seen": r["first_seen"], "tickers": [str(t).upper() for t in (r.get("tickers") or [])],
            }
        cursor = body.get("next")
        if not cursor:
            return list(rows.values())
    raise StepError("archivio delle notizie più lungo del previsto: lettura interrotta")


def main() -> None:
    t = now()
    out = config.work("feed")
    news = fetch_news(day(t - timedelta(days=WINDOW_DAYS)))
    news.sort(key=lambda r: (r["first_seen"], r["id"]))
    write_jsonl(out / "news.jsonl", news)
    log(f"notizie lette: {len(news)}")

    portfolio = api("/api/exam/feed/portfolio")
    if portfolio.get("mode") != "live":
        raise StepError("la UGT non dichiara dati reali per le posizioni")
    write_json(out / "portfolio.json", {"fetched": iso(t), "items": portfolio.get("items", [])})

    # ranking of the News page for the last days: NA 4 shows how it would change
    days = sorted({day(parse_ts(r["first_seen"])) for r in news})[-RANKING_DAYS:]
    ranked = []
    for d in days:
        body = api("/api/news/intelligence", day=d, limit=250)
        if body.get("mode") != "live":
            raise StepError("la pagina News della UGT è in modalità mock")
        write_json(out / f"intelligence-{d}.json", {"day": d, "all_selected": body.get("all_selected", []),
                                                    "sections": body.get("sections", [])})
        ranked.append(d)
    watch = api("/api/news/intelligence", limit=10).get("watchlist", [])
    write_json(out / "watchlist.json", {"tickers": [str(x).upper() for x in watch]})

    last = news[-1]["first_seen"][:10] if news else None
    write_json(out / "meta.json", {
        "fetched": iso(t), "articles": len(news), "window_days": WINDOW_DAYS,
        "first": news[0]["first_seen"] if news else None, "last": news[-1]["first_seen"] if news else None,
        "ranking_days": ranked, "positions": len(portfolio.get("items", [])),
    })
    finish(STEP, f"{len(news)} notizie degli ultimi {WINDOW_DAYS} giorni, {len(portfolio.get('items', []))} posizioni dai broker",
           data_through=last)


if __name__ == "__main__":
    run_step(STEP, main)
