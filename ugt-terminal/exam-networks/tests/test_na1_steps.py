"""NA 1, the two steps from the reports to the pages, on a portfolio small enough to check by hand.

Funds (weights of the reports):  IVV   Apple 40, Nvidia 30, Alphabet C 10 + A 9, Linde 10, cash 1
                                 QQQ   Apple 50, Nvidia 40, Tesla 9.5, cash 0.5
                                 URTH  Apple 50, Nestle 30, Toyota 19, cash 1
Positions (euro):  CSPX.MI 10,000 (as IVV)   EQQQ.MI 10 x 400 = 4,000 (as QQQ)   AAPL 5 x 200 $ / 1.25 = 800
                   BTC 1,200   SGLD.MI 1,000 (gold)   ABCD.MI 500 (file of the issuer)   XXXX.MI 500 (nothing)   total 18,000
"""
import json
from datetime import timedelta
from unittest import mock

from tests.support import DataCase, assert_blocks
from tests.test_prices import chart, spark_body
from tests.test_sec import ATOM, ENTRY, nport
from xn import config, figi, http, prices
from xn.steps import na1_daily, na1_funds
from xn.util import Waiting, day, iso, now, read_json, write_json, write_jsonl

APPLE = {"name": "Apple Inc", "lei": "HWUPKR0MPOU8FGXBT394", "cusip": "037833100", "ids": {"isin": "US0378331005"}}
NVDA = {"name": "NVIDIA Corp", "cusip": "67066G104", "ids": {"isin": "US67066G1040"}}
GOOG_C = {"name": "Alphabet Inc", "title": "Alphabet Inc Class C", "cusip": "02079K107"}
GOOG_A = {"name": "Alphabet Inc", "title": "Alphabet Inc Class A", "cusip": "02079K305"}
LINDE = {"name": "Linde PLC", "cusip": "G54950103", "country": "IE"}
TESLA = {"name": "Tesla Inc", "cusip": "88160R101"}
NESTLE = {"name": "Nestle SA", "ids": {"isin": "CH0038863350"}, "country": "CH"}
TOYOTA = {"name": "Toyota Motor Corp", "ids": {"isin": "JP3633400001"}, "country": "JP"}
CASH = {"name": "Cash Fund", "asset": "STIV", "issuer": "RF"}


def lines(*rows) -> list[dict]:
    return [dict(spec, balance=100, value=1000 * pct, pct=pct) for spec, pct in rows]


IVV = lines((APPLE, 40.0), (NVDA, 30.0), (GOOG_C, 10.0), (GOOG_A, 9.0), (LINDE, 10.0), (CASH, 1.0))
QQQ = lines((APPLE, 50.0), (NVDA, 40.0), (TESLA, 9.5), (CASH, 0.5))
URTH = lines((APPLE, 50.0), (NESTLE, 30.0), (TOYOTA, 19.0), (CASH, 1.0))
FUNDS = {"IVV": ("S000004310", IVV), "QQQ": ("S000101292", QQQ), "URTH": ("S000035394", URTH)}
TICKERS = {"037833100": "AAPL", "67066G104": "NVDA", "02079K107": "GOOG", "02079K305": "GOOGL", "G54950103": "LIN", "88160R101": "TSLA"}
ISSUER_FILE = "Bezeichnung;ISIN;Gewichtung\nSAP SE;DE0007164600;60,0 %\nApple Inc;US0378331005;39,0 %\nCash;;1,0 %\n"


class Steps(DataCase):
    def setUp(self):
        super().setUp()
        self._ua = config.SEC_USER_AGENT
        config.SEC_USER_AGENT = "UGT exam-networks prova@example.org"
        self.closes: dict[str, tuple[list[str], list[float]]] = {}       # what the batch endpoint of Yahoo knows
        self.sec_down = False
        t = now()
        self.today = day(t)
        feed = config.work("feed")
        write_json(feed / "meta.json", {"fetched": iso(t), "articles": 6})
        write_json(feed / "portfolio.json", {"items": []})
        news = [("Nvidia beats estimates again", ["NVDA"], 1), ("Linde wins hydrogen contract in Texas", [], 2),
                ("S&P 500 slips as Apple falls", ["SPX", "AAPL"], 3), ("Bitcoin jumps above record", ["BTC"], 4),
                ("Gold hits a new high", ["GOLD"], 5), ("Rain expected over the weekend", [], 6),
                ("Nvidia unveils new chip", ["NVDA"], 60)]
        write_jsonl(feed / "news.jsonl", [{"id": f"id{n}", "source": "REUTERS", "url": f"https://example.org/{n}", "title": title, "body": "",
                                           "first_seen": iso(t - timedelta(hours=h)), "tickers": tags} for n, (title, tags, h) in enumerate(news)])
        self.inputs({"positions": [
            {"symbol": "CSPX.MI", "kind": "etf", "value_eur": 10000, "broker": "Directa"},
            {"symbol": "EQQQ.MI", "kind": "etf", "quantity": 10, "broker": "Directa"},
            {"symbol": "AAPL", "kind": "stock", "quantity": 5, "broker": "Degiro"},
            {"symbol": "BTC", "kind": "crypto", "value_eur": 1200, "broker": "Ledger"},
            {"symbol": "SGLD.MI", "kind": "etf", "value_eur": 1000, "broker": "Directa"},
            {"symbol": "ABCD.MI", "kind": "etf", "value_eur": 500, "broker": "Directa"},
            {"symbol": "XXXX.MI", "kind": "etf", "value_eur": 500, "broker": "Directa"},
        ], "candidates": [{"symbol": "SWDA"}, {"symbol": "ZZZZ"}]})
        (config.INPUT / "files").mkdir()
        (config.INPUT / "files" / "f1.csv").write_bytes(ISSUER_FILE.encode("utf-8"))
        (config.INPUT / "files.json").write_text(json.dumps({"version": 1, "items": [
            {"id": "f1", "purpose": "na1_holdings", "target": "ABCD.MI", "filename": "abcd_holdings.csv", "stored": "f1.csv", "created_at": "2026-12-20T10:00:00Z"}]}))
        (config.INPUT / "settings.json").write_text(json.dumps({"version": 1, "values": {"alert_pct": 20, "contribution_eur": 2000}}))
        self.patches = [mock.patch.object(http, "fetch", self.sec), mock.patch.object(figi, "post_json", self.figi),
                        mock.patch.object(prices, "fetch_json", self.yahoo)]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        config.SEC_USER_AGENT = self._ua
        super().tearDown()

    def inputs(self, lists: dict) -> None:
        for kind, items in lists.items():
            (config.INPUT / f"{kind}.json").write_text(json.dumps({"version": 2, "items": items}))

    # -------- the three sources, served from memory
    def sec(self, url, **kw):
        if self.sec_down:
            raise http.HttpError(503, url)
        if "company_tickers_mf.json" in url:
            return json.dumps({"fields": ["cik", "seriesId", "classId", "symbol"],
                               "data": [[1100663, s, "C0000", t] for t, (s, _) in FUNDS.items()]}).encode()
        if "company_tickers.json" in url:
            return json.dumps({"0": {"cik_str": 320193, "ticker": "AAPL", "title": "Apple Inc."}}).encode()
        for n, (ticker, (series, rows)) in enumerate(FUNDS.items()):
            new, old = f"0001752724-26-0003{n:02d}", f"0001752724-26-0001{n:02d}"
            if f"CIK={series}" in url:
                return ATOM.format(entries="".join(ENTRY.format(form="NPORT-P", acc=a, filed=d, folder=a.replace("-", ""))
                                                   for a, d in ((new, "2026-11-25"), (old, "2026-08-27")))).encode()
            if new.replace("-", "") in url:
                return nport("2026-09-30", rows, series=series, returns=("0.00", "0.00", "0.00"))
            if old.replace("-", "") in url:
                return nport("2026-06-30", rows, series=series)
        raise http.HttpError(404, url)

    def figi(self, url, payload, **kw):
        return [{"data": [{"ticker": TICKERS[j["idValue"]], "exchCode": "US", "marketSector": "Equity"}]} if j["idValue"] in TICKERS
                else {"warning": "No identifier found."} for j in payload]

    def yahoo(self, url, **kw):
        if "/v7/finance/spark" in url:
            asked = url.split("symbols=")[1].split("&")[0].split(",")
            return spark_body({s: self.closes[s] for s in asked if s in self.closes})
        symbol = url.split("/chart/")[1].split("?")[0]
        if symbol == "EQQQ.MI":
            body = chart([self.today], [400.0])
            body["chart"]["result"][0]["meta"]["currency"] = "EUR"
            return body
        if symbol == "AAPL":
            return chart([self.today], [200.0])
        if symbol == "EURUSD%3DX":
            return chart([self.today], [1.25], offset=0, open_hour=0)
        return {"chart": {"error": {"code": "Not Found"}, "result": None}}

    # -------- the night
    def test_a_night(self):
        na1_funds.main()
        r = self.result("na1_funds")
        self.assertIn("4 fondi aperti su 6", r["message"])                    # CSPX, EQQQ, ABCD, SWDA; not XXXX and ZZZZ
        self.assertIn("XXXX.MI", r["message"])
        self.assertTrue(any("non è un fondo registrato" in w for w in r["warnings"]))
        summary = {f["base"]: f for f in json.loads((config.work("na1") / "funds.json").read_text())["funds"]}
        self.assertEqual((summary["CSPX"]["source"], summary["CSPX"]["of"], summary["CSPX"]["index"]), ("twin", "IVV", "S&P 500"))
        self.assertEqual((summary["ABCD"]["source"], summary["ABCD"]["as_of"]), ("file", "2026-12-20"))
        self.assertEqual(summary["SGLD"]["asset"], "GOLD")
        self.assertAlmostEqual(summary["CSPX"]["opened"], 0.99)
        self.assertAlmostEqual(summary["CSPX"]["with_ticker"], 0.99)
        self.assertTrue(summary["IVV"]["check"]["within"])                    # same prices in the two reports, a stated return of zero
        self.assertEqual(summary["IVV"]["why"], "controllo")

        na1_daily.main()
        tab = self.tab("na1", "portafoglio")
        assert_blocks(self, tab["blocks"])
        self.assertEqual(self.kpi(tab, "Valore del portafoglio"), "18.000\u00a0€")
        exposure = {r["name"]: r for r in self.table(tab, "Esposizione vera")["rows"]}
        # Apple: 40% of 10,000 + 50% of 4,000 + 800 held directly + 39% of the 500 of the fund opened from the file
        self.assertAlmostEqual(exposure["Apple"]["value"], 4000 + 2000 + 800 + 195)
        self.assertAlmostEqual(exposure["Apple"]["share"], round(100 * 6995 / 18000, 3))
        self.assertAlmostEqual(exposure["Apple"]["direct"], round(100 * 800 / 18000, 3))
        self.assertEqual(exposure["Apple"]["funds"], 3)
        self.assertAlmostEqual(exposure["Alphabet"]["value"], 1900)           # two share classes, one company
        self.assertAlmostEqual(exposure["NVIDIA"]["value"], 3000 + 1600)
        self.assertEqual(len(exposure["Apple"]["_detail"]), 4)
        closed = {r["what"]: r for r in self.table(tab, "Cosa non è aperto")["rows"]}
        self.assertAlmostEqual(closed["XXXX.MI (Directa)"]["value"], 500)
        self.assertAlmostEqual(closed["SGLD.MI (Directa)"]["value"], 1000)
        self.assertAlmostEqual(closed["CSPX.MI (Directa)"]["value"], 100)     # the cash of the fund
        # every euro once: companies + what is not opened = the portfolio
        total = sum(r["value"] for r in exposure.values()) + sum(r["value"] for r in closed.values())
        self.assertAlmostEqual(total, 18000)
        notices = [b["text"] for b in self.blocks(tab, "notice")]
        self.assertEqual(len(notices), 2)                                     # Apple 38.9% and Nvidia 25.6% above the 20% asked
        self.assertIn("Guardando le sole posizioni non si vede", notices[0])  # Apple held directly is 4.4%
        pos = {r["symbol"]: r for r in self.table(tab, "Posizioni")["rows"]}
        self.assertAlmostEqual(pos["EQQQ.MI"]["value"], 4000)
        self.assertAlmostEqual(pos["AAPL"]["value"], 800)
        self.assertEqual(pos["CSPX.MI"]["open"], "IVV, stesso indice (S&P 500)")
        self.assertEqual(pos["SGLD.MI"]["open"], "oro: nessuna società dentro")
        self.assertEqual(pos["ABCD.MI"]["open"], "file dell'emittente")

        tab = self.tab("na1", "notizie")
        assert_blocks(self, tab["blocks"])
        news = {r["title"]["label"]: r for r in self.table(tab, "Notizie delle ultime 24 ore")["rows"]}
        self.assertEqual(len(news), 5)                                        # not the rain, not the one of 60 hours ago
        self.assertAlmostEqual(news["Nvidia beats estimates again"]["share"], round(100 * 4600 / 18000, 2))
        self.assertAlmostEqual(news["Linde wins hydrogen contract in Texas"]["share"], round(100 * 1000 / 18000, 2))     # found by name
        # the whole S&P 500 fund (10,000) and Apple everywhere else (2,000 + 800 + 195)
        self.assertAlmostEqual(news["S&P 500 slips as Apple falls"]["share"], round(100 * 12995 / 18000, 2))
        self.assertAlmostEqual(news["Bitcoin jumps above record"]["share"], round(100 * 1200 / 18000, 2))
        self.assertAlmostEqual(news["Gold hits a new high"]["share"], round(100 * 1000 / 18000, 2))
        self.assertEqual(self.table(tab, "Notizie delle ultime 24 ore")["rows"][0]["title"]["label"], "S&P 500 slips as Apple falls")
        self.assertEqual(self.kpi(tab, "Notizie delle ultime 24 ore"), "6")
        named = {r["name"]: r for r in self.table(tab, "Società del portafoglio più nominate")["rows"]}
        self.assertEqual((named["NVIDIA"]["day"], named["NVIDIA"]["week"]), (1, 2))

        tab = self.tab("na1", "versamento")
        assert_blocks(self, tab["blocks"])
        rows = {r["fund"]: r for r in self.blocks(tab, "table")[0]["rows"]}
        self.assertEqual(set(rows), {"SWDA", "ZZZZ", "CSPX", "EQQQ", "ABCD"})
        self.assertEqual(rows["SWDA"]["new"], 2)                              # Nestle and Toyota
        self.assertAlmostEqual(rows["SWDA"]["new_weight"], round(100 * 0.49 / 0.99, 1))
        self.assertEqual(rows["ZZZZ"]["_tone"], "bad")
        self.assertIn("2.000", self.blocks(tab, "table")[0]["title"])
        # Apple after 2,000 euro in the world fund: 6,995 + 1,000 of 20,000
        self.assertAlmostEqual(rows["SWDA"]["top"], round(100 * 7995 / 20000, 2))

        tab = self.tab("na1", "controllo")
        assert_blocks(self, tab["blocks"])
        rows = {r["fund"]: r for r in self.table(tab, "Da dove viene")["rows"]}
        self.assertEqual(rows["CSPX.MI"]["ok"]["label"], "torna")
        self.assertEqual(rows["XXXX.MI"]["_tone"], "bad")
        text = " ".join(p for b in self.blocks(tab, "text") for p in b["paragraphs"])
        self.assertIn("il 90,5% del peso di QQQ", text)                       # Apple and Nvidia of 99.5
        self.assertIn("2 società su 3", text)
        self.assertIn("hanno in comune il 70,7%", text)                       # Apple 40/99 and Nvidia 30/99, the smaller weights
        # far from the published figures (95% and 51.7%), as these two toy funds must be: the page says it in red
        notices = [b for b in tab["blocks"] if b["type"] == "notice"]
        self.assertEqual([(n["tone"], "NON coincide" in n["text"]) for n in notices], [("error", True)])
        self.assertIn("il 90,5% contro il 95% pubblicato", notices[0]["text"])
        self.assertIn("il 70,7% contro il 51,7% pubblicato", notices[0]["text"])
        self.assertIn("18.000", self.result("na1_daily")["message"])

    def test_weights_move_with_the_prices(self):
        na1_funds.main()
        base, last = "2026-09-30", self.today
        # since the report: Apple +10%, Nvidia +50%, the others flat; IVV (40 Apple, 30 Nvidia) up 19%
        self.closes = {"AAPL": ([base, last], [100.0, 110.0]), "NVDA": ([base, last], [100.0, 150.0]), "GOOG": ([base, last], [100.0, 100.0]),
                       "GOOGL": ([base, last], [100.0, 100.0]), "LIN": ([base, last], [100.0, 100.0]), "TSLA": ([base, last], [100.0, 100.0]),
                       "IVV": ([base, last], [100.0, 119.0]), "QQQ": ([base, last], [100.0, 125.0])}
        na1_daily.main()
        tab = self.tab("na1", "portafoglio")
        exposure = {r["name"]: r for r in self.table(tab, "Esposizione vera")["rows"]}
        # in the S&P 500 fund Nvidia is now 30 x 1.5 / 1.19 = 37.8% of 10,000; in the Nasdaq fund 40 x 1.5 / 1.25 = 48% of 4,000
        self.assertAlmostEqual(exposure["NVIDIA"]["value"], 10000 * 0.45 / 1.19 + 4000 * 0.60 / 1.25, places=6)
        rows = {r["fund"]: r for r in self.table(self.tab("na1", "controllo"), "Da dove viene")["rows"]}
        self.assertAlmostEqual(rows["CSPX.MI"]["priced"], 99.0)
        self.assertIn("portati al", " ".join(self.blocks(tab, "text")[0]["paragraphs"]))

    def test_no_positions_and_no_contact(self):
        self.inputs({"positions": [], "candidates": []})
        na1_funds.main()                                                      # only the two funds of the check
        na1_daily.main()
        for name in ("portafoglio", "notizie", "versamento", "controllo"):
            assert_blocks(self, self.tab("na1", name)["blocks"])
        self.assertEqual(self.result("na1_daily")["message"], "nessuna posizione inserita")
        config.SEC_USER_AGENT = ""
        for p in (config.DATA / "cache" / "sec").glob("*"):
            p.unlink()
        with self.assertRaisesRegex(Waiting, "scheda Controllo di NA 1"):
            na1_funds.main()

    def test_without_the_sec_the_file_of_the_issuer_still_opens_its_fund(self):
        config.SEC_USER_AGENT = ""
        na1_funds.main()
        r = self.result("na1_funds")
        self.assertIn("1 fondo aperto su 6", r["message"])
        self.assertIn("scheda Controllo di NA 1", r["warnings"][0])
        self.assertEqual(sum("contatto per la SEC" in w for w in r["warnings"]), 1)      # said once, not once for each fund
        na1_daily.main()
        exposure = {r["name"]: r for r in self.table(self.tab("na1", "portafoglio"), "Esposizione vera")["rows"]}
        self.assertAlmostEqual(exposure["SAP"]["value"], 300)
        self.assertAlmostEqual(exposure["Apple"]["value"], 800 + 195)        # held directly and inside the fund of the file

    def test_a_ticker_that_cannot_name_a_fund_is_said_and_stops_nothing(self):
        # an index typed as a fund, with a file uploaded for it: before, the file made the whole step fail
        self.inputs({"positions": [{"symbol": "^GSPC", "kind": "etf", "value_eur": 1000, "broker": "Directa"},
                                   {"symbol": "ABCD.MI", "kind": "etf", "value_eur": 500, "broker": "Directa"}], "candidates": []})
        (config.INPUT / "files.json").write_text(json.dumps({"version": 2, "items": [
            {"id": "f1", "purpose": "na1_holdings", "target": "ABCD.MI", "filename": "abcd_holdings.csv", "stored": "f1.csv", "created_at": "2026-12-20T10:00:00Z"},
            {"id": "f2", "purpose": "na1_holdings", "target": "^GSPC", "filename": "index.csv", "stored": "f1.csv", "created_at": "2026-12-21T10:00:00Z"}]}))
        na1_funds.main()
        rows = {f["symbol"]: f for f in read_json(config.work("na1") / "funds.json")["funds"]}
        self.assertIn("non è quella di un fondo", rows["^GSPC"]["errors"][0])
        self.assertIsNone(rows["^GSPC"]["source"])
        self.assertEqual(rows["ABCD.MI"]["source"], "file")
        na1_daily.main()
        for name in ("portafoglio", "controllo"):
            assert_blocks(self, self.tab("na1", name)["blocks"])

    def test_a_bank_that_only_signs_a_judgement_is_not_a_company_of_the_news(self):
        """The same reading as NA 2 (xn.subjects): a bank named as the author of a view, or tagged by UGT from
        the summary alone, is not touched; the same bank as the subject is."""
        config.SEC_USER_AGENT = ""                                           # only the fund of the file is opened
        held = "Bezeichnung;ISIN;Gewichtung\nGoldman Sachs Group Inc;US38141G1040;50,0 %\nDeutsche Bank AG;DE0005140008;30,0 %\nApple Inc;US0378331005;19,0 %\nCash;;1,0 %\n"
        (config.INPUT / "files" / "f1.csv").write_bytes(held.encode("utf-8"))
        t = now()
        news = [("Oil to reach 100 dollars, Goldman Sachs says", ["GS"], 1),          # author: UGT tags it, the title says who speaks
                ("Goldman Sachs to cut 3,000 jobs", ["GS"], 2),                       # subject
                ("Deutsche Bank upgrades Apple to buy", ["AAPL"], 3),                 # author found by name, Apple is the subject
                ("Tesla deliveries beat forecasts", ["TSLA", "GS"], 4),               # the bank is only in the summary
                ("Deutsche Bank shares fall after profit warning", [], 5)]            # subject, found by name
        write_jsonl(config.work("feed") / "news.jsonl", [
            {"id": f"id{n}", "source": "REUTERS", "url": f"https://example.org/{n}", "title": title, "body": "",
             "first_seen": iso(t - timedelta(hours=h)), "tickers": tags} for n, (title, tags, h) in enumerate(news)])
        na1_funds.main()
        na1_daily.main()
        tab = self.tab("na1", "notizie")
        assert_blocks(self, tab["blocks"])
        rows = {r["title"]["label"]: r for r in self.table(tab, "Notizie delle ultime 24 ore")["rows"]}
        self.assertEqual(set(rows), {"Goldman Sachs to cut 3,000 jobs", "Deutsche Bank upgrades Apple to buy", "Deutsche Bank shares fall after profit warning"})
        self.assertAlmostEqual(rows["Goldman Sachs to cut 3,000 jobs"]["share"], round(100 * 250 / 18000, 2))
        self.assertAlmostEqual(rows["Deutsche Bank shares fall after profit warning"]["share"], round(100 * 150 / 18000, 2))
        self.assertAlmostEqual(rows["Deutsche Bank upgrades Apple to buy"]["share"], round(100 * (800 + 95) / 18000, 2))      # Apple alone
        self.assertEqual(rows["Deutsche Bank upgrades Apple to buy"]["names"], ["Apple"])
        named = {r["name"]: r for r in self.table(tab, "Società del portafoglio più nominate")["rows"]}
        self.assertEqual({n: r["week"] for n, r in named.items()}, {"Goldman Sachs": 1, "Deutsche Bank": 1, "Apple": 1})
        text = " ".join(p for b in self.blocks(tab, "text") for p in b["paragraphs"])
        self.assertIn("ha tolto una società del portafoglio da 3 notizie", text)


if __name__ == "__main__":
    import unittest
    unittest.main()
