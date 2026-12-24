"""SMWA 3: the nightly step on a hand-built market, and the pages written from the study of the package.

The market: AAA trades against USDT, flat at 1.00 with 1,000 dollars a minute, and on 2026-12-20 at
17:00 UTC it is pushed to 1.50 for three minutes with a hundred times the volume, then falls back.
BBB trades only against BTC (BTC flat at 50,000 dollars). CCC has no pair. The pages of the archive
are those of the package: the registry of the pumps and the study are read as they are.
"""
import json
import unittest
from datetime import datetime, timezone
from unittest import mock

from xn import binance, config, pumps
from xn import smwa3_pages as pages
from xn.http import HttpError
from xn.steps import smwa3_daily as step
from xn.util import StepError

from .support import DataCase, assert_blocks

NOW = datetime(2026, 12, 24, 2, 30, tzinfo=timezone.utc)
PUSH = "2026-12-20"


def ts(day: str) -> int:
    return int(datetime.fromisoformat(day).replace(tzinfo=timezone.utc).timestamp())


def flat(day: str, price: float, usd: float) -> list:
    t0 = ts(day)
    return [(t0 + 60 * k, price, price, price, price, usd / price, usd, 5) for k in range(1440)]


def aaa(day: str) -> list:
    rows = flat(day, 1.0, 1000.0)
    if day == PUSH:
        t0 = ts(day)
        for k in range(1020, 1023):                         # 17:00, 17:01, 17:02
            rows[k] = (t0 + 60 * k, 1.0 if k == 1020 else 1.5, 1.5, 1.0 if k == 1020 else 1.5, 1.5, 80000.0, 100000.0, 400)
        rows[1023] = (t0 + 60 * 1023, 1.5, 1.5, 1.0, 1.0, 80000.0, 100000.0, 400)
    return rows


MARKET = {"AAAUSDT": aaa, "BBBBTC": lambda d: flat(d, 0.0001, 0.02), "BTCUSDT": lambda d: flat(d, 50000.0, 1e6),
          "RDNUSDT": lambda d: flat(d, 2.0, 500.0)}


class Market:
    """What the step is given in place of the exchange."""

    def __init__(self, published_to: str = "2026-12-22", broken: tuple = (), live_fails: bool = False, silent: tuple = ()):
        self.published_to, self.broken, self.live_fails, self.silent = published_to, broken, live_fails, silent
        self.asked: list[tuple[str, str]] = []
        self.live_asked: list[str] = []
        self.months_asked: list[str] = []

    def minutes(self, pair, day):
        self.asked.append((pair, day))
        if pair in self.broken:
            raise HttpError(503, "https://archive.invalid/" + pair)
        if pair not in MARKET or day > self.published_to:
            return None
        return MARKET[pair](day)

    day_rows = minutes

    def months(self, pair):
        self.months_asked.append(pair)
        return ["2026-01", "2026-02"]

    def live(self, pair, start, end=None):
        self.live_asked.append(pair)
        if self.live_fails:
            raise HttpError(451, "https://api.invalid/klines")
        if pair in self.silent:
            return []
        stop = int(NOW.timestamp())
        price = MARKET[pair]("2026-12-23")[0][4]
        return [(t, price, price, price, price, 1.0, price, 5) for t in range(start, stop, 60)]

    def patch(self):
        return mock.patch.multiple(binance, minutes=self.minutes, day_rows=self.day_rows, months=self.months, live=self.live)


class Small(unittest.TestCase):
    def test_token_of(self):
        self.assertEqual([step.token_of(x) for x in ("btc-usd", "BTC/USDT", " pepe ", "X:SOL", None, "1000sats")],
                         ["BTC", "BTC", "PEPE", "X", "", "1000SATS"])

    def test_last_days(self):
        self.assertEqual(step.last_days(NOW, 3), ["2026-12-21", "2026-12-22", "2026-12-23"])
        self.assertEqual(step.last_days(datetime(2027, 1, 1, 0, 0, tzinfo=timezone.utc), 2), ["2026-12-30", "2026-12-31"])

    def test_find_pair(self):
        days = step.last_days(NOW, 32)
        m = Market()
        with m.patch():
            a = step.find_pair("AAA", days, {})
            self.assertEqual(a, {"pair": "AAAUSDT", "listed": "2026-01", "checked": "2026-12-23"})
            b = step.find_pair("BBB", days, {})
            self.assertEqual(b["pair"], "BBBBTC")                                   # USDT, FDUSD and USDC come first
            self.assertEqual([p for p, _ in m.asked if p.startswith("BBB")][:6], ["BBBUSDT"] * 2 + ["BBBFDUSD"] * 2 + ["BBBUSDC"] * 2)
            self.assertEqual(step.find_pair("CCC", days, {}), {"pair": None, "listed": None, "checked": "2026-12-23"})
            self.assertEqual(step.find_pair("BTC", days, {})["pair"], "BTCUSDT")     # never BTCBTC
            # a pair already known is kept while the archive publishes it: no listing is asked again
            m.months_asked.clear()
            self.assertIs(step.find_pair("AAA", days, {"AAA": a}), a)
            self.assertEqual(m.months_asked, [])
            # a pair that stopped trading is looked for again
            gone = {"pair": "AAABUSD", "listed": "2020-01", "checked": "2026-12-01"}
            self.assertEqual(step.find_pair("AAA", days, {"AAA": gone})["pair"], "AAAUSDT")
            # a token without a pair is not looked for again before a week
            m.asked.clear()
            recent = {"pair": None, "listed": None, "checked": "2026-12-17"}
            self.assertIs(step.find_pair("BBB", days, {"BBB": recent}), recent)
            self.assertEqual(m.asked, [])
            old = {"pair": None, "listed": None, "checked": "2026-12-16"}
            self.assertEqual(step.find_pair("BBB", days, {"BBB": old})["pair"], "BBBBTC")

    def test_dollars(self):
        days = ["2026-12-21", "2026-12-22", "2026-12-23"]
        with Market().patch():
            self.assertEqual(step.dollars("USDT", days), {d: 1.0 for d in days})
            self.assertEqual(step.dollars("BTC", days), {"2026-12-21": 50000.0, "2026-12-22": 50000.0})      # the last day is not published
            self.assertIsNone(step.dollars("XYZ", days))


class Step(DataCase):
    def setUp(self):
        super().setUp()
        step._live_down.clear()
        self.now = mock.patch.object(step, "now", lambda: NOW)
        self.now.start()
        feed = config.work("feed")
        feed.mkdir(parents=True, exist_ok=True)
        (feed / "watchlist.json").write_text(json.dumps({"tickers": ["AAA", "bbb-usd", "SPX"]}))
        (feed / "portfolio.json").write_text(json.dumps({"items": [
            {"asset_class": "crypto", "symbol": "AAA", "quantity": 2}, {"asset_class": "crypto", "symbol": "SOLD", "quantity": 0},
            {"asset_class": "equity", "symbol": "ZZZ", "quantity": 1}]}))
        (config.INPUT / "positions.json").write_text(json.dumps({"version": 3, "items": [
            {"kind": "crypto", "symbol": "CCC"}, {"kind": "etf", "symbol": "VWCE"}, {"kind": "crypto", "symbol": "GONE", "deleted_at": "2026-12-01"}]}))
        (config.INPUT / "tokens.json").write_text(json.dumps({"version": 5, "items": [{"symbol": "RDN"}, {"symbol": "aaa"}]}))

    def tearDown(self):
        self.now.stop()
        super().tearDown()

    def token(self, key: str) -> dict:
        with open(config.DATA / "out" / "smwa3" / f"token-{key}.json", encoding="utf-8") as f:
            return json.load(f)

    def test_followed(self):
        self.assertEqual(step.followed(), [
            {"token": "AAA", "origin": ["watchlist", "posizione", "aggiunto a mano"]}, {"token": "BBB", "origin": ["watchlist"]},
            {"token": "SPX", "origin": ["watchlist"]}, {"token": "CCC", "origin": ["posizione"]}, {"token": "RDN", "origin": ["aggiunto a mano"]}])

    def test_the_page_of_a_token_no_longer_followed_is_removed(self):
        m = Market()
        with m.patch():
            step.main()
        folder = config.DATA / "out" / "smwa3"
        self.assertTrue((folder / "token-CCC.json").exists() and (folder / "token-RDN.json").exists())
        # CCC leaves the positions, RDN leaves the list written by hand: the first page goes, the second stays because the archive knows RDN
        (config.INPUT / "positions.json").write_text(json.dumps({"version": 4, "items": [{"kind": "etf", "symbol": "VWCE"}]}))
        (config.INPUT / "tokens.json").write_text(json.dumps({"version": 6, "items": [{"symbol": "aaa"}]}))
        with m.patch():
            step.main()
        self.assertFalse((folder / "token-CCC.json").exists())
        self.assertTrue((folder / "token-RDN.json").exists() and (folder / "token-AAA.json").exists())
        ids = {i["id"] for i in self.tab("smwa3", "cerca")["picker"]["items"]}
        self.assertEqual({p.name for p in folder.glob("token-*.json")}, {f"token-{i}.json" for i in ids})

    def test_a_night(self):
        m = Market()
        with m.patch():
            step.main()
        res = self.result("smwa3_daily")
        self.assertEqual(res["message"], "5 token seguiti, 3 letti su Binance: 1 salto improvviso negli ultimi 30 giorni; in archivio RDN")
        self.assertEqual(res["warnings"], [])
        self.assertEqual(res["data_through"], "2026-12-24")
        # tab Cerca: the picker lists the followed tokens first and opens on the one the archive knows
        cerca = self.tab("smwa3", "cerca")
        assert_blocks(self, cerca["blocks"])
        self.assertEqual(cerca["inputs_version"], {"tokens": 5, "positions": 3})
        items = cerca["picker"]["items"]
        self.assertEqual([i["id"] for i in items[:5]], ["AAA", "BBB", "SPX", "CCC", "RDN"])
        self.assertEqual(items[0]["sub"], "seguito · nessun pump")
        self.assertTrue(items[4]["sub"].startswith("seguito · ") and items[4]["sub"].endswith(" pump"))
        self.assertEqual(cerca["picker"]["default"], "RDN")
        self.assertEqual(len(items), len({i["id"] for i in items}))
        archive = pages.Archive()
        self.assertEqual(len(items), 4 + len(archive.by_token))                      # RDN is in both
        self.assertEqual(self.kpi(cerca, "Token seguiti"), "5")
        # every token of the picker has its page, and the name of the file is one the API serves
        for i in items:
            self.assertRegex("token-" + i["id"], r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")
            self.assertTrue((config.DATA / "out" / "smwa3" / f"token-{i['id']}.json").exists(), i["id"])
        # the pushed token: one sudden jump, at the round hour, given back within the hour, no run-up before
        page = self.token("AAA")
        assert_blocks(self, page["blocks"])
        jumps = self.table(page, "Salti improvvisi di AAAUSDT")
        self.assertEqual(len(jumps["rows"]), 1)
        row = jumps["rows"][0]
        self.assertEqual((row["when"], row["round"]["label"], row["signs"]), ("2026-12-20 17:00", "sì", "2 su 3"))
        self.assertAlmostEqual(row["jump"], 50.0)
        self.assertAlmostEqual(row["back"], 100.0)
        self.assertAlmostEqual(row["runup"], 0.0)
        self.assertAlmostEqual(row["volume"], 20.8)                                  # at the first of the minutes with the highest jump
        self.assertEqual(self.kpi(page, "Pump in archivio"), "0")
        # tab Segni: one line per followed token
        segni = self.tab("smwa3", "segni")
        assert_blocks(self, segni["blocks"])
        rows = {r["token"]: r for r in self.table(segni, "Token seguiti")["rows"]}
        self.assertEqual(list(rows), ["AAA", "BBB", "SPX", "CCC", "RDN"])
        self.assertEqual((rows["AAA"]["pair"], rows["AAA"]["episodes"], rows["AAA"]["from"]), ("AAAUSDT", 1, "watchlist, posizione, aggiunto a mano"))
        self.assertEqual(rows["AAA"]["through"], "2026-12-24 02:29")                 # the last hours come from the market data API
        self.assertAlmostEqual(rows["AAA"]["usd"], 1440 * 1000.0)
        self.assertEqual((rows["BBB"]["pair"], rows["BBB"]["episodes"]), ("BBBBTC", 0))
        self.assertAlmostEqual(rows["BBB"]["usd"], 1440 * 0.02 * 50000.0)           # BTC turned into dollars day by day
        self.assertEqual((rows["CCC"]["pair"], rows["CCC"]["episodes"], rows["CCC"]["usd"]), (None, None, None))
        self.assertEqual(rows["RDN"]["archive"], len(archive.by_token["RDN"]))
        self.assertIn("Senza una coppia su Binance tra USDT, FDUSD, USDC, BTC: SPX, CCC.", " ".join(p for b in self.blocks(segni, "text") for p in b["paragraphs"]))
        self.assertEqual(self.blocks(segni, "notice"), [])
        # a token without a pair says so in its page; a followed token of the archive shows both parts
        self.assertIn("non ha una coppia", self.blocks(self.token("CCC"), "notice")[0]["text"])
        rdn = self.token("RDN")
        assert_blocks(self, rdn["blocks"])
        self.assertEqual(len(self.table(rdn, "Pump annunciati")["rows"]), len(archive.by_token["RDN"]))
        self.assertEqual(self.table(rdn, "Salti improvvisi di RDNUSDT")["rows"], [])
        # the other two tabs come from the study of the package
        for tab in ("gruppi", "verifica"):
            assert_blocks(self, self.tab("smwa3", tab)["blocks"])
        # the pairs found are remembered, and the next night asks only for the days it does not have
        state = json.loads((config.work("smwa3") / "pairs.json").read_text())
        self.assertEqual({k: v["pair"] for k, v in state.items()}, {"AAA": "AAAUSDT", "BBB": "BBBBTC", "SPX": None, "CCC": None, "RDN": "RDNUSDT"})
        self.assertEqual(sorted(set(m.live_asked)), ["AAAUSDT", "BBBBTC", "RDNUSDT"])

    def test_live_reading_down(self):
        m = Market(live_fails=True)
        with m.patch():
            step.main()
        res = self.result("smwa3_daily")
        self.assertEqual(res["warnings"], ["ultime ore non lette per 3 token (HTTP 451 da api.invalid)"])
        self.assertEqual(res["data_through"], "2026-12-22")
        self.assertEqual(m.live_asked, ["AAAUSDT"])                                  # asked once, not once per token
        segni = self.tab("smwa3", "segni")
        self.assertIn("Le ultime ore non sono state lette per 3 token", self.blocks(segni, "notice")[0]["text"])
        self.assertIn("fino alle 23:59 UTC del 22 dicembre 2026", self.blocks(self.token("AAA"), "notice")[0]["text"])
        self.assertEqual(len(self.table(self.token("AAA"), "Salti improvvisi")["rows"]), 1)

    def test_a_pair_with_no_row_at_all_in_the_last_hours_is_said(self):
        m = Market(silent=("BBBBTC",))
        with m.patch():
            step.main()
        res = self.result("smwa3_daily")
        self.assertEqual(res["warnings"], ["nessuno scambio riportato da Binance nelle ultime ore per BBB"])
        self.assertIn("Binance non riporta scambi nelle ultime ore per BBB: la coppia può essere sospesa.", self.blocks(self.tab("smwa3", "segni"), "notice")[0]["text"])
        notes = [(n["tone"], n["text"]) for n in self.blocks(self.token("BBB"), "notice")]
        self.assertIn(("warn", "Binance non riporta scambi di BBBBTC dopo le 23:59 UTC del 22 dicembre 2026: la coppia può essere sospesa."), notes)
        self.assertFalse(any("non riporta scambi" in n["text"] for n in self.blocks(self.token("AAA"), "notice")))

    def test_one_token_that_cannot_be_read(self):
        m = Market(broken=("AAAUSDT",))
        with m.patch():
            step.main()
        res = self.result("smwa3_daily")
        self.assertTrue(res["message"].startswith("5 token seguiti, 2 letti su Binance: nessun salto improvviso"))
        self.assertEqual(res["warnings"], ["prezzi non letti per AAA: HTTP 503 da archive.invalid"])
        segni = self.tab("smwa3", "segni")
        note = self.blocks(segni, "notice")[0]
        self.assertEqual((note["tone"], note["text"]), ("error", "Prezzi non letti per AAA: HTTP 503 da archive.invalid."))
        rows = {r["token"]: r for r in self.table(segni, "Token seguiti")["rows"]}
        self.assertEqual((rows["AAA"]["episodes"], rows["BBB"]["episodes"]), (None, 0))
        self.assertEqual(self.blocks(self.token("AAA"), "notice")[0]["tone"], "error")
        self.assertNotIn("AAA", " ".join(p for b in self.blocks(segni, "text") for p in (b["paragraphs"] if b.get("title") is None else [])))

    def test_nothing_read_fails_and_the_archive_stays(self):
        m = Market(broken=("AAAUSDT", "BBBUSDT", "RDNUSDT", "SPXUSDT", "CCCUSDT"))
        with m.patch(), self.assertRaises(StepError) as e:
            step.main()
        self.assertIn("nessun prezzo letto da Binance", str(e.exception))
        self.assertIn("HTTP 503", str(e.exception))
        for tab in ("cerca", "segni", "gruppi", "verifica"):
            assert_blocks(self, self.tab("smwa3", tab)["blocks"])
        self.assertTrue(self.token("RDN")["blocks"])

    def test_time_budget(self):
        m = Market()
        with m.patch(), mock.patch.object(step, "BUDGET", -1):
            with self.assertRaises(StepError):
                step.main()
        segni = self.tab("smwa3", "segni")
        self.assertIn("tempo dell'esecuzione esaurito", self.blocks(segni, "notice")[0]["text"])
        self.assertEqual(m.asked, [])

    def test_no_token_followed(self):
        (config.work("feed") / "watchlist.json").write_text('{"tickers": []}')      # what the common step writes when there is none
        (config.work("feed") / "portfolio.json").write_text('{"items": []}')
        (config.INPUT / "positions.json").unlink()
        (config.INPUT / "tokens.json").unlink()
        m = Market()
        with m.patch():
            step.main()
        res = self.result("smwa3_daily")
        self.assertRegex(res["message"], r"^nessun token seguito; archivio di [\d\u202f]+ pump consultabile$")
        self.assertEqual(m.asked, [])
        cerca = self.tab("smwa3", "cerca")
        self.assertEqual(self.kpi(cerca, "Token seguiti"), "0")
        self.assertIsNotNone(cerca["picker"]["default"] or cerca["picker"]["items"])
        self.assertEqual(self.table(self.tab("smwa3", "segni"), "Token seguiti")["rows"], [])


class Package(unittest.TestCase):
    """The tables and the study the image carries."""

    def test_study_and_registry_agree(self):
        s = pages.study()
        self.assertIsNotNone(s, "results/smwa3/study.json")
        reg = pumps.registry()
        self.assertEqual(len(reg), s["events"]["all"])
        self.assertEqual(sum(1 for r in reg if r["time"]), s["events"]["timed"])
        checked = [r for r in reg if r["shown"] is not None]
        self.assertEqual((len(checked), sum(r["shown"] for r in checked)), (s["check"]["pumps"], s["check"]["shown"]))
        self.assertEqual(len({r["base"] for r in reg}), s["events"]["tokens"])
        self.assertEqual({r["unchecked"] for r in reg if r["shown"] is None} - {"exchange", "futures", "clock", "prices"}, set())
        self.assertTrue(all(r["unchecked"] == "" for r in checked))
        self.assertTrue(all(pumps.token_key(r["base"]) == r["base"] and r["base"] for r in reg))
        self.assertGreaterEqual(s["check"]["share"], 0.8)                            # the criterion of the plan
        jump, volume = pages.thresholds(s)
        self.assertTrue(0 < jump < 1 and volume > 1)

    def test_campaigns(self):
        rows = pumps.bounties()
        s = pages.study()
        self.assertEqual(len(rows), s["bounties"]["kept"])
        self.assertTrue(all(r["tokens"] and r["start"] <= r["end"] for r in rows))
        self.assertTrue(all(str(r["thread"]).isdigit() for r in rows))

    def test_pages(self):
        s = pages.study()
        for blocks in (pages.groups_blocks(s), pages.check_blocks(s), pages.signs_blocks(s)):
            assert_blocks(self, blocks)
        a = pages.Archive()
        other = next(k for k in a.tokens() if all(r["exchange"] != "binance" for r in a.by_token[k]))
        today = {"token": other, "pair": other + "USDT", "listed": "2026-01", "first": 0, "last": 86400, "episodes": [], "strongest": None,
                 "usd": 5e6, "live_error": None}
        blocks = pages.token_blocks(other, a, s, today)
        assert_blocks(self, blocks)
        warn = [b["text"] for b in blocks if b["type"] == "notice"]
        self.assertTrue(any("può trattarsi di un'altra moneta" in w for w in warn), warn)
        assert_blocks(self, pages.token_blocks("NEVERSEEN", a, s, None))


if __name__ == "__main__":
    unittest.main()
