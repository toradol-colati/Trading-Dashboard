"""SMWA 3, the registry of the pumps (tools/smwa3_build.py) on announcements and prices written by hand.
The tool is not part of the image of the service: there these tests are skipped.

The market: every pair trades at 100 with 10 of volume a minute; a push takes three minutes to 130 with
5,000 of volume each, then the price stays at 104. So at the minute of a push the jump is 30% and the
volume 15,020 / 50 = 300.4 times the usual; who buys at the close of that minute (130) is at -20% later.

Four groups. Alfa writes with a clock two hours ahead of UTC, Beta three hours ahead.
    Binance  twelve pumps at 17:00:00 UTC (eight in June 2020, four in March 2021), each on its own pair.
             Alfa announces all of them three seconds late, Beta the first six five seconds late.
             P13: Alfa announces it seven minutes after the push. NODATA: a pair without prices.
             FUT: announced by Beta with the note "futures".
    Yobit    four pumps at 18:30 UTC in July 2020, announced by Alfa (one second late) and by Gamma, which
             never announces on Binance: its clock (two hours ahead) comes from the announcements in common.
             Delta, five hours ahead, announces the first of them ten seconds late, and a pair nobody else names.
    Two rows are not pumps: one cancelled, one marked "not pump" by the authors of the archive.
"""
import csv
import io
import sys
import unittest
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

from xn import pumps

TOOLS = Path(__file__).resolve().parent.parent / "tools"
if (TOOLS / "smwa3_build.py").exists():
    sys.path.insert(0, str(TOOLS))
    import smwa3_build as B
else:
    B = None

UTC = timezone.utc


def ts(text: str) -> int:
    return int(datetime.fromisoformat(text).replace(tzinfo=UTC).timestamp())


def stamp(t: int) -> str:
    return datetime.fromtimestamp(t, UTC).strftime("%Y-%m-%dT%H:%M:%S")


PUSHES = {f"P{k + 1:02d}BTC": ts(f"2020-06-{1 + 2 * k:02d}T17:00:00") for k in range(8)}
PUSHES.update({f"P{k + 9:02d}BTC": ts(f"2021-03-{1 + 2 * k:02d}T17:00:00") for k in range(4)})
PUSHES["P13BTC"] = ts("2021-03-09T17:00:00")
YOBIT = [ts(f"2020-07-0{k}T18:30:00") for k in (1, 2, 3, 4)]


def market(symbol: str, start: int, end: int) -> pumps.Minutes:
    if symbol not in PUSHES:
        return pumps.Minutes([], start, end)
    T, rows = PUSHES[symbol], []
    for t in range(start, end, 60):
        if t < T:
            rows.append((t, 100.0, 100.0, 100.0, 100.0, 0.1, 10.0, 3))
        elif t < T + 180:
            k = (t - T) // 60
            rows.append((t, 100.0 if k == 0 else 130.0, 130.0, 100.0 if k == 0 else 104.0, 130.0 if k < 2 else 104.0, 40.0, 5000.0, 200))
        else:
            rows.append((t, 104.0, 104.0, 104.0, 104.0, 0.1, 10.0, 3))
    return pumps.Minutes(rows, start, end)


def announcements() -> list[dict]:
    row = lambda group, t, exchange, base, quote="BTC", flags=(): {"group": group, "date": stamp(t), "exchange": exchange,  # noqa: E731
                                                                  "base": base, "quote": quote, "flags": list(flags)}
    rows = []
    for k in range(12):
        T = PUSHES[f"P{k + 1:02d}BTC"]
        rows.append(row("Alfa", T + 2 * 3600 + 3, "binance", f"P{k + 1:02d}"))
        if k < 6:
            rows.append(row("Beta", T + 3 * 3600 + 5, "binance", f"P{k + 1:02d}"))
    rows.append(row("Alfa", PUSHES["P13BTC"] + 2 * 3600 + 420, "binance", "P13"))
    rows.append(row("Alfa", ts("2021-03-11T17:00:00") + 2 * 3600 + 3, "binance", "NODATA", quote=""))       # read as a BTC pair
    rows.append(row("Beta", ts("2021-03-13T20:00:00"), "binance", "FUT", "USDT", ["futures"]))
    for k, T in enumerate(YOBIT, 1):
        rows.append(row("Alfa", T + 2 * 3600 + 1, "yobit", f"Y{k}"))
        rows.append(row("Gamma", T + 2 * 3600, "yobit", f"Y{k}"))
    rows.append(row("Delta", YOBIT[0] + 5 * 3600 + 10, "yobit", "Y1"))
    rows.append(row("Delta", ts("2020-07-10T12:00:00"), "yobit", "Z9"))
    rows.append(row("Alfa", ts("2020-08-01T19:00:00"), "binance", "", "", ["cancelled"]))
    rows.append(row("Beta", ts("2020-08-02T20:00:00"), "binance", "HOLD", "BTC", ["not_pump"]))
    return rows


GROUPS = [{"group": g, "messages": 100, "labelled": n, "first": "2020-06-01", "last": "2021-03-13"}
          for g, n in (("Alfa", 19), ("Beta", 8), ("Gamma", 4), ("Delta", 2))]


@unittest.skipIf(B is None, "tools/ is not in the image of the service")
class Build(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = announcements()
        cls.events, cls.study = B.build(cls.rows, GROUPS, market)
        cls.table = B.registry_rows(cls.events)

    def event(self, exchange: str, pair: str) -> dict:
        return next(e for e in self.events if e["exchange"] == exchange and e["pair"] == pair)

    def test_what_is_read(self):
        s = self.study["source"]
        self.assertEqual((s["labelled"], s["cancelled"], s["not_pumps"], s["usable"], s["groups"]), (33, 1, 1, 31, 4))
        self.assertEqual((s["first"], s["last"]), ("2020-06-01", "2021-03-13"))

    def test_clocks(self):
        c = self.study["clocks"]
        self.assertEqual(c["clear_votes"], 18)                    # the late announcement and the pair without prices give no vote
        self.assertEqual((c["groups_from_prices"], c["groups_from_shared"], c["groups_without"]), (2, 1, 1))
        self.assertEqual(c["rows_by_way"], {"prezzi": 25, "annunci in comune": 4, "stesso pump": 1})
        self.assertEqual((c["rows_timed"], c["rows_untimed"]), (30, 1))
        self.assertEqual(c["hours"], {"2": 22, "3": 7, "5": 1})
        by = {g["group"]: g for g in self.study["groups"]}
        self.assertEqual(by["Alfa"]["clocks"], {"2": 18})
        self.assertEqual(by["Beta"]["clocks"], {"3": 7})          # 2021 has no vote of its own: the clock of 2020
        self.assertEqual((by["Gamma"]["clock_from"], by["Delta"]["clock_from"]), ("annunci in comune", "stesso pump"))

    def test_announcements_into_pumps(self):
        e = self.study["events"]
        self.assertEqual((e["all"], e["timed"]), (20, 19))
        self.assertEqual({x["exchange"]: x["pumps"] for x in e["by_exchange"]}, {"binance": 15, "yobit": 5})
        self.assertEqual((e["tokens"], e["one_group"], e["most_groups"]), (20, 10, 3))
        self.assertEqual(e["by_year"], [{"year": "2020", "pumps": 13}, {"year": "2021", "pumps": 7}])
        self.assertEqual(e["minute_of_hour"], {"pumps": 19, "hour": 14, "half": 4, "expected": 0.1})
        first = self.event("binance", "P01/BTC")                  # two clocks, one pump
        self.assertEqual(first["groups"], ["Alfa", "Beta"])
        self.assertEqual(first["time"], PUSHES["P01BTC"] + 3)
        self.assertEqual(first["first"], {"Alfa": PUSHES["P01BTC"] + 3, "Beta": PUSHES["P01BTC"] + 5})
        y1 = self.event("yobit", "Y1/BTC")
        self.assertEqual(y1["groups"], ["Alfa", "Delta", "Gamma"])
        self.assertEqual(y1["time"], YOBIT[0])
        self.assertEqual(self.event("yobit", "Z9/BTC")["clock"], "unknown")
        self.assertEqual(self.event("binance", "NODATA/BTC")["clock"], "ok")
        by = {g["group"]: g for g in self.study["groups"]}
        self.assertEqual([(by[g]["pumps"], by[g]["alone"]) for g in ("Alfa", "Beta", "Gamma", "Delta")], [(18, 8), (7, 1), (4, 0), (2, 1)])
        self.assertEqual(by["Alfa"]["exchanges"], {"binance": 14, "yobit": 4})
        self.assertEqual((by["Alfa"]["checked"], by["Alfa"]["shown"], by["Beta"]["checked"], by["Beta"]["shown"]), (13, 12, 6, 6))

    def test_check_against_the_prices(self):
        c = self.study["check"]
        self.assertEqual((c["binance"], c["futures"], c["left_out"]), (15, 1, {"senza prezzi": 1}))
        self.assertEqual((c["pumps"], c["shown"], c["misses"]), (13, 12, {"entro dieci minuti": 1}))     # the late one: seven minutes before
        self.assertAlmostEqual(c["share"], 12 / 13)
        self.assertEqual((c["jump_min"], c["volume_min"], c["moved_times"], c["moved_shown"]), (0.0, 1.0, 260, 0.0))
        self.assertEqual(c["by_year"], [{"key": "2020", "pumps": 8, "shown": 8}, {"key": "2021", "pumps": 5, "shown": 4}])
        self.assertEqual(c["by_flag"], [{"key": "nessuna nota", "pumps": 13, "shown": 12}])
        self.assertAlmostEqual(c["median_jump"], 0.30)
        self.assertAlmostEqual(c["median_volume"], 300.4)
        late = self.event("binance", "P13/BTC")
        self.assertEqual((late["shown"], late["where"]), (False, "entro dieci minuti"))
        self.assertAlmostEqual(late["jump"], 0.0)
        self.assertIsNone(self.event("binance", "FUT/USDT")["shown"])
        self.assertIsNone(self.event("yobit", "Y1/BTC")["shown"])

    def test_what_a_buyer_gets(self):
        b = self.study["buyer"]
        self.assertEqual(b["pumps"], 12)
        self.assertAlmostEqual(b["peak"], 0.30)
        self.assertEqual((b["peak_minutes"], b["peak_within_2"], b["runup"], b["runup_over"]), (0, 1.0, 0.0, 0.0))
        self.assertEqual([r["minutes"] for r in b["at_close"]], [5, 15, 30, 60, 1440])
        for r in b["at_close"] + b["one_minute_late"]:
            self.assertAlmostEqual(r["median"], 104 / 130 - 1)
            self.assertEqual((r["n"], r["losing"]), (12, 1.0))
        crowd = {r["groups"]: r for r in self.study["crowd"]["table"]}
        self.assertEqual((crowd["un gruppo"]["pumps"], crowd["due o tre"]["pumps"], crowd["quattro o più"]["pumps"]), (7, 6, 0))
        self.assertAlmostEqual(crowd["un gruppo"]["shown"], 6 / 7)
        self.assertEqual(crowd["due o tre"]["shown"], 1.0)

    def test_scan_and_signs(self):
        s = self.study["scan"]
        self.assertEqual((s["chosen"]["jump"], s["chosen"]["volume"]), (0.05, 10.0))      # all cells equal: the lowest thresholds
        self.assertEqual((s["chosen"]["before"]["pumps"], s["chosen"]["before"]["found"], s["chosen"]["before"]["control_days"]), (8, 1.0, 32))
        self.assertEqual((s["chosen"]["after"]["pumps"], s["chosen"]["after"]["found"], s["chosen"]["after"]["control_days"]), (5, 1.0, 20))
        self.assertEqual(s["chosen"]["all"]["false"], 0)
        self.assertEqual(len(s["grid_all"]), 25)
        self.assertTrue(all(c["found"] == 1.0 and c["false_rate"] == 0.0 for c in s["grid_all"]))
        signs = s["signs"]["all"]
        self.assertEqual((signs["pump_episodes"], signs["control_episodes"]), (13, 0))
        self.assertEqual(signs["round"], {"pumps": 1.0, "control": None})
        self.assertEqual(signs["back"], {"pumps": 1.0, "control": None})
        self.assertEqual(signs["runup"], {"pumps": 0.0, "control": None})
        self.assertEqual(signs["two_or_more"]["pumps"], 1.0)
        self.assertAlmostEqual(s["episode"]["back"], 26 / 30)

    def test_table_of_the_package(self):
        t = self.table
        self.assertEqual([r["id"] for r in t], list(range(1, 21)))
        self.assertEqual([r["day"] for r in t], sorted(r["day"] for r in t))
        first = t[0]
        self.assertEqual((first["day"], first["time"], first["clock"], first["exchange"], first["base"], first["quote"]),
                         ("2020-06-01", "2020-06-01T17:00:03Z", "ok", "binance", "P01", "BTC"))
        self.assertEqual((first["groups"], first["flags"], first["jump"], first["volume"], first["shown"]), ("Alfa;Beta", "", "0.3000", "300.4", 1))
        self.assertEqual((first["peak"], first["peak_minutes"], first["after_30"]), ("0.3000", 0, "-0.2000"))
        unknown = next(r for r in t if r["base"] == "Z9")
        self.assertEqual((unknown["day"], unknown["time"], unknown["clock"], unknown["shown"]), ("2020-07-10", "", "unknown", ""))
        fut = next(r for r in t if r["base"] == "FUT")
        self.assertEqual((fut["quote"], fut["flags"], fut["time"], fut["jump"], fut["unchecked"]), ("USDT", "futures", "2021-03-13T17:00:00Z", "", "futures"))
        nodata = next(r for r in t if r["base"] == "NODATA")
        self.assertEqual((nodata["quote"], nodata["shown"], nodata["unchecked"]), ("BTC", "", "prices"))
        self.assertEqual(first["unchecked"], "")
        self.assertEqual({r["unchecked"] for r in t if r["exchange"] != "binance"}, {"exchange"})
        self.assertEqual({r["unchecked"] for r in t if r["exchange"] == "binance" and r["shown"] == ""}, {"futures", "prices"})
        self.assertEqual({r["unchecked"] for r in t if r["shown"] != ""}, {""})
        self.assertEqual(set(t[0]), set(B.REGISTRY_COLUMNS))

    def test_a_binance_pump_without_the_hour_says_why(self):
        lone = {"group": "Epsilon", "date": "2020-09-09T18:00:00", "exchange": "binance", "base": "P01", "quote": "BTC", "flags": []}
        events, study = B.build(announcements() + [lone], GROUPS + [dict(GROUPS[0], group="Epsilon", labelled=1)], market)
        row = next(r for r in B.registry_rows(events) if r["groups"] == "Epsilon")
        self.assertEqual((row["day"], row["time"], row["clock"], row["shown"], row["unchecked"]), ("2020-09-09", "", "unknown", "", "clock"))
        self.assertEqual(study["check"]["pumps"], self.study["check"]["pumps"])          # the check itself does not change

    def test_where_a_pump_that_does_not_show_is(self):
        import numpy as np
        n = 2 * B.AROUND + 1
        def around(at=None, jump=0.3):
            j, v = np.zeros(n), np.ones(n)
            if at is not None:
                j[B.AROUND + at], v[B.AROUND + at] = jump, 100.0
            return j, v
        self.assertEqual(B.where_else(around(), 0.05, 10), "mai")
        self.assertEqual(B.where_else(around(-10), 0.05, 10), "entro dieci minuti")
        self.assertEqual(B.where_else(around(-11), 0.05, 10), "altrove")
        self.assertEqual(B.where_else(around(-57), 0.05, 10), "a ore intere di distanza")
        self.assertEqual(B.where_else(around(125), 0.05, 10), "a ore intere di distanza")
        self.assertEqual(B.where_else(around(150), 0.05, 10), "altrove")
        j, v = around(-150)
        j[B.AROUND + 3], v[B.AROUND + 3] = 0.06, 50.0             # weaker, but near: the nearest explanation wins
        self.assertEqual(B.where_else((j, v), 0.05, 10), "entro dieci minuti")
        j[B.AROUND + 3], j[B.AROUND + 60] = 0.0, 0.06
        v[B.AROUND + 60] = 50.0
        self.assertEqual(B.where_else((j, v), 0.05, 10), "a ore intere di distanza")
        self.assertEqual(B.where_else(around(5, jump=0.04), 0.05, 10), "mai")

    def test_months(self):
        self.assertEqual(B.month_before("2021-03-09"), "2021-02")
        self.assertEqual(B.month_before("2021-01-01"), "2020-12")

    def test_own_prices_never_set_the_hour(self):
        # a group with three votes loses its clock when one of them is the pump under check
        rows = [r for r in announcements() if r["group"] == "Alfa" and r["exchange"] == "binance" and r["base"] in ("P09", "P10", "P11")]
        votes = B.find_clocks(rows, market)
        self.assertEqual(len(votes["Alfa"]), 3)
        self.assertEqual(B.clock_of(votes, rows[0], False), 2)
        self.assertIsNone(B.clock_of(votes, rows[0], True))


@unittest.skipIf(B is None, "tools/ is not in the image of the service")
class Reading(unittest.TestCase):
    def test_notes_into_flags(self):
        self.assertEqual(B.flags_of("Cancelled due to market"), ["cancelled"])
        self.assertEqual(B.flags_of("VIP got it early; futures"), ["early", "futures"])
        self.assertEqual(B.flags_of(""), [])
        self.assertEqual(B.flags_of("not pump, buy & hold"), ["not_pump"])

    def test_coin_of_a_label(self):
        self.assertEqual(B.coin_of(" BNT/btc "), ("BNT", "BTC"))
        self.assertEqual(B.coin_of("xyz"), ("XYZ", ""))
        self.assertEqual(B.coin_of("btc/erc"), ("ERC", "BTC"))          # written the other way round
        self.assertEqual(B.coin_of("usdt/btc"), ("", ""))               # no coin: both are what coins are paid with
        self.assertEqual(B.coin_of("btc"), ("", ""))
        self.assertEqual(B.coin_of(""), ("", ""))
        self.assertEqual(B.coin_of("wbtc/btc"), ("WBTC", "BTC"))

    def test_rows_of_a_group_file(self):
        body = ("date,text,Pump,Exchange,Coin,Notes\r\n"
                "2021-03-07T19:00:03,the text of a message is never kept,1,Binance,bnt/btc,\r\n"
                "2021-03-07T19:05:00,another message,0,,,\r\n"
                "2021-03-08T19:00:00,third,1.0,YoBit,xyz,late\r\n"
                "bad date,fourth,1,Binance,abc/btc,\r\n")
        data = io.BytesIO()
        with zipfile.ZipFile(data, "w") as z:
            z.writestr("root/chat_data/Some Group/result11.csv", body)
            z.writestr("root/chat_data/Some Group/photo.jpg", b"x")
        rows, groups = B.read_rows(zipfile.ZipFile(data))
        self.assertEqual(rows, [
            {"group": "Some Group", "date": "2021-03-07T19:00:03", "exchange": "binance", "base": "BNT", "quote": "BTC", "flags": []},
            {"group": "Some Group", "date": "2021-03-08T19:00:00", "exchange": "yobit", "base": "XYZ", "quote": "", "flags": ["late"]}])
        self.assertEqual(groups, [{"group": "Some Group", "messages": 4, "labelled": 2, "first": "2021-03-07", "last": "2021-03-08"}])
        self.assertNotIn("text", rows[0])

    def test_zip_through_byte_ranges(self):
        data = io.BytesIO()
        with zipfile.ZipFile(data, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("big.bin", bytes(range(256)) * 4000)
            z.writestr("dir/small.txt", "ciao")
        blob = data.getvalue()
        asked = []

        def fake(url, first, last):
            asked.append((first, last))
            return blob[first:last + 1], len(blob)

        with mock.patch.object(B, "fetch_range", fake):
            z = B.open_zip("https://example.invalid/archive.zip", block=1024)
            self.assertEqual(z.read("dir/small.txt"), b"ciao")
        self.assertLess(sum(b - a + 1 for a, b in asked), len(blob))          # the big member was not downloaded
        self.assertTrue(all(b - a + 1 <= 1024 for a, b in asked))

    def test_campaigns(self):
        head = ["thread_id ", "page_id", "comment_id", "user_id", "username", "post_time ", "replies", "views", "categories", "title",
                "last_post_time", "reward_allocation", "token_names", "registration_comment_count", "participation_comment_count"]
        def line(thread, start, names, reward="", cat="Bounty"):
            return [str(thread), "0", "1", "77", "a person", start + " 10:00:00", "12", "340", cat, "a title", "2019-05-01 09:00:00", reward, names, "3", "40"]
        lines = [head, line(1, "2019-03-06", "WINDHAN, WHN", "ARTICLE: 65%, YOUTUBE: 35%"),
                 line(2, "2018-01-02", "Ethereum, $YBK ; 2020", "SIGNATURE: 25%, ARTICLE, BLOG: 25%, see the rules of this very long campaign: 1%"),
                 ["broken", "row"]]
        lines += [line(10 + k, "2018-02-0%d" % (k + 1), "ETHEREUM", cat="Bounty; ICO") for k in range(6)]     # a common word: six campaigns
        lines.append(line(20, "2018-03-01", ""))
        text = io.StringIO()
        csv.writer(text, delimiter="\t", quoting=csv.QUOTE_NONE, escapechar="\\", lineterminator="\n").writerows(lines)
        text.seek(0)
        rows, facts = B.read_bounties(text)
        self.assertEqual([r["thread"] for r in rows], ["2", "1"])
        self.assertEqual(rows[0], {"thread": "2", "start": "2018-01-02", "end": "2019-05-01", "tokens": "YBK2020", "category": "Bounty", "replies": 12,
                                   "views": 340, "registered": 3, "reports": 40, "reward": "SIGNATURE,ARTICLE,BLOG"})
        self.assertEqual((rows[1]["tokens"], rows[1]["reward"]), ("WINDHAN;WHN", "ARTICLE,YOUTUBE"))
        self.assertEqual((facts["threads"], facts["broken_rows"], facts["with_names"], facts["kept"], facts["common_names"]), (9, 1, 8, 2, 1))
        self.assertNotIn("a person", str(rows) + str(facts))
        self.assertNotIn("a title", str(rows) + str(facts))


if __name__ == "__main__":
    unittest.main()
