"""Reads from the UGT API what the projects need: the news archive of the last weeks, the
positions known to UGT and the news ranking of the last days. The API refuses when UGT is in
mock mode, and so does this step: invented data never enter the projects.

Everything is read first and written at the end: a reading that fails half-way leaves on disk
the files of the last complete one, all of the same moment."""
from __future__ import annotations

import json
import urllib.parse
from datetime import timedelta

from .. import config
from ..http import HttpError, fetch
from ..util import StepError, day, finish, iso, log, now, parse_ts, run_step, write_json, write_jsonl, times

STEP = "feed"
WINDOW_DAYS = 60
RANKING_DAYS = 7


def api(path: str, **params) -> dict:
    url = f"{config.API}{path}"
    if params:
        url += "?" + urllib.parse.urlencode(params)
    try:
        raw = fetch(url, timeout=60, retries=2)
    except HttpError as e:
        if e.status == 503:
            raise StepError("la UGT è in modalità mock o il database non risponde: nessun dato reale da leggere")
        if e.status == 404:
            raise StepError(f"l'API della UGT non conosce {path}: non è alla versione di questo servizio")
        if e.status:
            raise StepError(f"l'API della UGT ha risposto con un errore a {path} ({e})")
        raise StepError(f"API della UGT {e.detail or 'non raggiungibile'}")
    try:
        body = json.loads(raw)
    except ValueError:
        raise StepError(f"risposta illeggibile da {path}")
    if not isinstance(body, dict):
        raise StepError(f"risposta inattesa da {path}")
    return body


def rows_of(body: dict, key: str, path: str) -> list:
    """The list under a key of an answer. Anything else is the answer of another version of the API."""
    rows = body.get(key)
    if not isinstance(rows, list):
        raise StepError(f"risposta inattesa da {path}: manca l'elenco «{key}»")
    return rows


def fetch_news(since: str) -> list[dict]:
    path = "/api/exam/feed/news"
    rows: dict[str, dict] = {}
    cursor: dict | None = None
    for _ in range(500):
        params = {"since": since, "limit": 1000}
        if cursor:
            params.update(cursor)
        body = api(path, **params)
        if body.get("mode") != "live":
            raise StepError("la UGT non dichiara dati reali per le notizie")
        for r in rows_of(body, "items", path):
            if not isinstance(r, dict) or not r.get("id") or not r.get("title") or parse_ts(r.get("first_seen")) is None:
                continue
            tickers = r.get("tickers") if isinstance(r.get("tickers"), list) else []
            rows[str(r["id"])] = {
                "id": str(r["id"]), "source": str(r.get("source_code") or "").upper(), "url": r.get("url"),
                "title": str(r["title"]).strip(), "body": r.get("body") if isinstance(r.get("body"), str) else "",
                "published_at": r.get("published_at"), "ingested_at": r.get("ingested_at"),
                "first_seen": r["first_seen"], "tickers": [str(t).upper() for t in tickers],
            }
        cursor = body.get("next")
        if not cursor:
            return list(rows.values())
        if not isinstance(cursor, dict):
            raise StepError(f"risposta inattesa da {path}: il segno della pagina successiva non è leggibile")
    raise StepError("archivio delle notizie più lungo del previsto: lettura interrotta")


def main() -> None:
    t = now()
    news = fetch_news(day(t - timedelta(days=WINDOW_DAYS)))
    news.sort(key=lambda r: (r["first_seen"], r["id"]))
    log(f"notizie lette: {len(news)}")

    portfolio = api("/api/exam/feed/portfolio")
    if portfolio.get("mode") != "live":
        raise StepError("la UGT non dichiara dati reali per le posizioni")
    positions = [p for p in rows_of(portfolio, "items", "/api/exam/feed/portfolio") if isinstance(p, dict)]

    # ranking of the News page for the last days: NA 4 shows how it would change
    path = "/api/news/intelligence"
    days = sorted({day(parse_ts(r["first_seen"])) for r in news})[-RANKING_DAYS:]
    ranked = {}
    for d in days:
        body = api(path, day=d, limit=250)
        if body.get("mode") != "live":
            raise StepError("la pagina News della UGT è in modalità mock")
        ranked[d] = {"day": d, "all_selected": [x for x in rows_of(body, "all_selected", path) if isinstance(x, dict)],
                     "sections": [x for x in rows_of(body, "sections", path) if isinstance(x, dict)]}
    watch = api(path, limit=10)
    if watch.get("mode") != "live":
        raise StepError("la pagina News della UGT è in modalità mock")
    watchlist = [str(x).upper() for x in rows_of(watch, "watchlist", path) if isinstance(x, str)]

    # everything was read: now it is written
    out = config.work("feed")
    write_jsonl(out / "news.jsonl", news)
    write_json(out / "portfolio.json", {"fetched": iso(t), "items": positions})
    for d, body in ranked.items():
        write_json(out / f"intelligence-{d}.json", body)
    write_json(out / "watchlist.json", {"tickers": watchlist})
    last = news[-1]["first_seen"][:10] if news else None
    write_json(out / "meta.json", {
        "fetched": iso(t), "articles": len(news), "window_days": WINDOW_DAYS,
        "first": news[0]["first_seen"] if news else None, "last": news[-1]["first_seen"] if news else None,
        "ranking_days": sorted(ranked), "positions": len(positions),
    })
    finish(STEP, f"{times(len(news), 'notizia', 'notizie')} degli ultimi {WINDOW_DAYS} giorni, "
                 f"{times(len(positions), 'posizione', 'posizioni')} dai broker",
           data_through=last)


if __name__ == "__main__":
    run_step(STEP, main)
