"""The step that reads news and positions from the UGT API: what it keeps, what it refuses, and that
a reading that fails half-way leaves the files of the last complete one."""
from __future__ import annotations

import json
import urllib.parse
from unittest import mock

from xn import config
from xn.http import HttpError
from xn.steps import feed
from xn.util import StepError, read_json, read_jsonl

from .support import DataCase

NEWS, PORTFOLIO, RANKING = "/api/exam/feed/news", "/api/exam/feed/portfolio", "/api/news/intelligence"


def article(n: int, day: str = "2026-12-20", **more) -> dict:
    row = {"id": f"id-{n}", "source_code": "wsj", "url": f"https://example.org/{n}", "title": f" Title {n} ", "body": "text",
           "published_at": f"{day}T10:00:00.000000Z", "ingested_at": f"{day}T10:05:00.000000Z", "first_seen": f"{day}T10:00:00.000000Z",
           "tickers": ["aapl"]}
    row.update(more)
    return row


class World(DataCase):
    def setUp(self):
        super().setUp()
        self.asked: list[tuple[str, dict]] = []
        self.pages = [{"mode": "live", "items": [article(1), article(2, "2026-12-21")], "next": {"after_ts": "t", "after_id": "i"}},
                      {"mode": "live", "items": [article(3, "2026-12-22"), {"id": "no-title"}, "not a row", article(1)], "next": None}]
        self.portfolio = {"mode": "live", "items": [{"symbol": "AAPL", "quantity": 3.0, "currency": "USD", "broker_label": "Broker"}]}
        self.ranking = {"mode": "live", "watchlist": ["btc", "spx"], "all_selected": [{"id": "id-1"}], "sections": [{"id": "macro"}]}
        self.patch = mock.patch.object(feed, "fetch", self.fetch)
        self.patch.start()

    def tearDown(self):
        self.patch.stop()
        super().tearDown()

    def fetch(self, url: str, **kw) -> bytes:
        parts = urllib.parse.urlsplit(url)
        params = dict(urllib.parse.parse_qsl(parts.query))
        self.asked.append((parts.path, params))
        answer = self.answer(parts.path, params)
        if isinstance(answer, Exception):
            raise answer
        return answer if isinstance(answer, bytes) else json.dumps(answer).encode()

    def answer(self, path: str, params: dict):
        if path == NEWS:
            return self.pages[1 if "after_id" in params else 0]
        return self.portfolio if path == PORTFOLIO else self.ranking

    def files(self) -> list[str]:
        return sorted(p.name for p in config.work("feed").iterdir())

    def test_a_complete_reading(self):
        feed.main()
        news = list(read_jsonl(config.work("feed") / "news.jsonl"))
        self.assertEqual([(r["id"], r["source"], r["title"], r["tickers"]) for r in news],
                         [("id-1", "WSJ", "Title 1", ["AAPL"]), ("id-2", "WSJ", "Title 2", ["AAPL"]), ("id-3", "WSJ", "Title 3", ["AAPL"])])
        self.assertEqual([p for p, q in self.asked if p == NEWS and "after_id" in q], [NEWS])            # the second page, asked with the mark of the first
        meta = read_json(config.work("feed") / "meta.json")
        self.assertEqual((meta["articles"], meta["positions"], meta["ranking_days"]), (3, 1, ["2026-12-20", "2026-12-21", "2026-12-22"]))
        self.assertEqual(read_json(config.work("feed") / "watchlist.json"), {"tickers": ["BTC", "SPX"]})
        self.assertEqual(read_json(config.work("feed") / "intelligence-2026-12-21.json")["all_selected"], [{"id": "id-1"}])
        self.assertEqual(read_json(config.work("feed") / "portfolio.json")["items"][0]["symbol"], "AAPL")
        result = read_json(config.DATA / "work" / "_results" / "feed.json")
        self.assertEqual((result["message"], result["data_through"]), ("3 notizie degli ultimi 60 giorni, 1 posizione dai broker", "2026-12-22"))

    def test_mock_data_never_enter(self):
        for said, answer in (("le notizie", self.pages[0]), ("le posizioni", self.portfolio), ("modalità mock", self.ranking)):
            answer["mode"] = "mock"
            with self.assertRaisesRegex(StepError, said):
                feed.main()
            answer["mode"] = "live"
            self.assertEqual(self.files(), [], said)                  # news read before the refusal are not written either
        with mock.patch.object(self, "answer", lambda path, params: HttpError(503, "http://api:3001" + path, "mock_mode")):
            with self.assertRaisesRegex(StepError, "modalità mock o il database non risponde"):
                feed.main()
        self.assertEqual(self.files(), [])

    def test_a_reading_that_fails_half_way_leaves_the_last_complete_one(self):
        feed.main()
        before = {name: (config.work("feed") / name).read_bytes() for name in self.files()}
        self.pages[1]["items"].append(article(4, "2026-12-23"))
        real = self.answer
        for broken in (HttpError(500, "http://api:3001/x", "boom"), HttpError(0, "http://api:3001/x", "non raggiungibile (timed out)"),
                       b"<html>Bad gateway</html>", [1, 2], {"mode": "live"}, {"mode": "live", "watchlist": "none", "all_selected": 5, "sections": None}):
            with mock.patch.object(self, "answer", lambda path, params, broken=broken: broken if path == RANKING else real(path, params)):
                with self.assertRaises(StepError):
                    feed.main()
            self.assertEqual({name: (config.work("feed") / name).read_bytes() for name in self.files()}, before)
        feed.main()
        self.assertEqual(read_json(config.work("feed") / "meta.json")["articles"], 4)

    def test_what_went_wrong_is_said(self):
        cases = ((HttpError(404, "http://api:3001/x", "Not Found"), "non conosce /api/exam/feed/news: non è alla versione di questo servizio"),
                 (HttpError(500, "http://api:3001/x", "boom"), r"ha risposto con un errore a /api/exam/feed/news \(HTTP 500"),
                 (HttpError(0, "http://api:3001/x", "non raggiungibile (timed out)"), "API della UGT non raggiungibile"),
                 (b"<html>", "risposta illeggibile da /api/exam/feed/news"),
                 ([], "risposta inattesa da /api/exam/feed/news"),
                 ({"mode": "live", "items": "many"}, "manca l'elenco «items»"),
                 ({"mode": "live", "items": [], "next": "soon"}, "pagina successiva"))
        for broken, said in cases:
            with mock.patch.object(self, "answer", lambda path, params, broken=broken: broken):
                with self.assertRaisesRegex(StepError, said):
                    feed.main()

    def test_rows_in_an_odd_shape_are_read_as_far_as_they_go(self):
        self.pages = [{"mode": "live", "items": [article(1, tickers="AAPL", body=None), article(2, first_seen="yesterday"), article(3, id=77)], "next": None}]
        self.portfolio["items"].append("not a position")
        feed.main()
        news = list(read_jsonl(config.work("feed") / "news.jsonl"))
        self.assertEqual([(r["id"], r["tickers"], r["body"]) for r in news], [("77", ["AAPL"], "text"), ("id-1", [], "")])
        self.assertEqual(read_json(config.work("feed") / "meta.json")["positions"], 1)
