"""NA 1, the network of funds: from the reports to the tab Rete on a world small enough to compute again
here, with plain arithmetic, what R computes.

Companies. Forty of the United States, U01..U40, worth 400, 390, ... 10 billions; thirty of the rest of the
world, X01..X30, worth 150, 145, ... 5 billions. The whole market is worth 10,525 billions.
Funds. Each one holds its companies in proportion to their value, 99% of its assets (1% is cash).

    VT    all the seventy            60     VTI   U01-U40   500     VXUS  X01-X30   100
    BIG1  U01-U20                   400     BIG2  U01-U20   300     IVV   U01-U20   600 (not in the list: the portfolio is read through it)
    GRO   U01-U10 (+1% Tiny Float)  100     VAL   U11-U20    80 (five reports only)
    SML1  U21-U40                    50     SML2  U21-U40    30
    INT1  X01-X30                    90     INT2  X01-X15    70     EMK   X16-X30    40
    NOPE  the SEC does not list it          DUPE  listed with the series of BIG1

Tiny Float is in VTI and VT with the weight of a company worth half a billion, and GRO holds a billion of it:
more than all its shares, so its size is wrong and it must leave the count of the forced sales.
SML1 and EMK close their quarters one month before the others. The last report of BIG2 was filed twice: the
amended one is the right one.
"""
import itertools
import json
import shutil
import unittest
from datetime import date, timedelta
from unittest import mock

from tests.support import DataCase, assert_blocks
from tests.test_prices import chart
from tests.test_sec import ATOM, ENTRY, nport
from xn import config, http, prices
from xn import na1_study as S
from xn.steps import na1_study
from xn.util import StepError, fmt_num, now, write_json

BN = 1e9
US = {f"U{n:02d}": (41 - n) * 10 * BN for n in range(1, 41)}
XX = {f"X{n:02d}": (31 - n) * 5 * BN for n in range(1, 31)}
VALUE = {**US, **XX}
WORLD = sum(VALUE.values())
TINY, TINY_VALUE = "TINY", 0.5 * BN


def us(a: int, b: int) -> list[str]:
    return [f"U{n:02d}" for n in range(a, b + 1)]


def xx(a: int, b: int) -> list[str]:
    return [f"X{n:02d}" for n in range(a, b + 1)]


FUNDS = {      # ticker: (companies, net assets in billions, market written by hand)
    "VT": (us(1, 40) + xx(1, 30), 60, "Mondo"), "VTI": (us(1, 40), 500, "Stati Uniti"), "VXUS": (xx(1, 30), 100, "Resto del mondo"),
    "BIG1": (us(1, 20), 400, "Stati Uniti"), "BIG2": (us(1, 20), 300, "Stati Uniti"), "IVV": (us(1, 20), 600, None),
    "GRO": (us(1, 10), 100, "Stati Uniti"), "VAL": (us(11, 20), 80, "Stati Uniti"),
    "SML1": (us(21, 40), 50, "Stati Uniti"), "SML2": (us(21, 40), 30, "Stati Uniti"),
    "INT1": (xx(1, 30), 90, "Resto del mondo"), "INT2": (xx(1, 15), 70, "Resto del mondo"), "EMK": (xx(16, 30), 40, "Resto del mondo"),
}
EARLY = ("SML1", "EMK")            # quarters closed one month before
YOUNG = {"VAL": 5}                 # reports the fund has
UNIVERSE = [t for t, (_, _, g) in FUNDS.items() if g] + ["NOPE", "DUPE"]
OUTFLOW_FUND = "EMK"               # gave back 15% of its assets in its last quarter


def weights(ticker: str) -> dict[str, float]:
    """Share of the net assets in every company."""
    names, _, _ = FUNDS[ticker]
    total = sum(VALUE[c] for c in names)
    w = {c: 0.99 * VALUE[c] / total for c in names}
    if ticker in ("VT", "VTI"):                      # the size the two funds give to Tiny Float: half a billion
        w[TINY] = w["U01"] * TINY_VALUE / VALUE["U01"]
    if ticker == "GRO":
        w = {c: x * 0.98 / 0.99 for c, x in w.items()}
        w[TINY] = 0.01
    return w


def line(company: str, pct: float, net: float) -> dict:
    spec = {"name": "Tiny Float Inc" if company == TINY else f"{'Usco' if company[0] == 'U' else 'Xeno'} {company} {'Inc' if company[0] == 'U' else 'SA'}",
            "balance": 1000, "value": pct / 100 * net, "pct": pct, "country": "US" if company[0] in "UT" else "FR"}
    if company[0] == "X":
        spec["ids"] = {"isin": f"XX00000000{company[1:]}"}
    else:
        spec["cusip"] = "T0000000A" if company == TINY else f"U{company[1:]}00000A"
    return spec


def month_end(d: date) -> date:
    return (d.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)


class Study(DataCase):
    def setUp(self):
        super().setUp()
        self._ua = config.SEC_USER_AGENT
        config.SEC_USER_AGENT = "UGT exam-networks prova@example.org"
        self.quarters = S.quarter_ends(now().date(), 9)                   # the most recent first
        self.latest = self.quarters[0]
        self.docs: dict[str, bytes] = {}                                  # folder of a filing -> document
        self.lists: dict[str, str] = {}                                   # series -> list of filings
        self.series = {t: f"S0000{n:05d}" for n, t in enumerate(FUNDS)}
        for n, ticker in enumerate(FUNDS):
            entries = []
            _, bn, _ = FUNDS[ticker]
            net = bn * BN
            for q, end in enumerate(self.quarters[:YOUNG.get(ticker, 9)]):
                as_of = date.fromisoformat(end)
                if ticker in EARLY:
                    as_of = month_end(as_of.replace(day=1) - timedelta(days=1))
                filed = (as_of + timedelta(days=58)).isoformat()
                rows = [line(c, 100 * w, net) for c, w in weights(ticker).items()] + [{"name": "Cash Fund", "balance": 1, "value": 0.01 * net, "pct": 1.0,
                                                                                         "asset": "STIV", "issuer": "RF"}]
                flows = ((2.0, 0.0, 1.0), (30e6, 1e6, 11e6), (5e6, 0.0, 45e6))
                if ticker == OUTFLOW_FUND and q == 0:
                    flows = ((0.0, 0.0, 0.05 * net),) * 3
                acc = f"0001752724-26-{n:03d}{q:03d}"
                if ticker == "BIG2" and q == 0:                           # a first filing with half the lines, then the amended one
                    self.docs[acc.replace("-", "")] = nport(as_of.isoformat(), rows[:10], net=net, series=self.series[ticker], name=f"{ticker} Index Fund")
                    entries.append(("NPORT-P", acc, filed))
                    acc, filed = f"0001752724-26-{n:03d}9{q:02d}", (as_of + timedelta(days=75)).isoformat()
                    entries.append(("NPORT-P/A", acc, filed))
                else:
                    entries.append(("NPORT-P", acc, filed))
                self.docs[acc.replace("-", "")] = nport(as_of.isoformat(), rows, net=net, series=self.series[ticker], flows=flows, name=f"{ticker} Index Fund")
            self.lists[self.series[ticker]] = ATOM.format(entries="".join(ENTRY.format(form=f, acc=a, filed=d, folder=a.replace("-", "")) for f, a, d in entries))
        # the portfolio as the daily step leaves it: 60% in the S&P fund, a share held directly, one unknown to every fund
        w = weights("IVV")
        issuers = [{"name": f"Usco {c}", "share": 0.6 * x + (0.1 if c == "U01" else 0.0), "ids": [f"C|U{c[1:]}00000A", f"N|USCO {c}"]} for c, x in w.items()]
        issuers += [{"name": "Xeno X01", "share": 0.05, "ids": ["I|XX0000000001"]}, {"name": "Enel", "share": 0.04, "ids": ["I|IT0003128367", "N|ENEL"]}]
        self.portfolio = {c: e["share"] for c, e in zip(list(w) + ["X01"], issuers)}
        write_json(config.work("na1") / "exposure.json", {"total": 10000.0, "issuers": issuers, "funds": [
            {"symbol": "CSPX.MI", "why": "posizione", "us": "IVV", "value": 6000.0, "share": 0.6},
            {"symbol": "SWDA", "why": "candidato", "us": "VT", "value": None, "share": None},
            {"symbol": "ABCD.MI", "why": "posizione", "us": None, "value": 500.0, "share": 0.05}]}, digits=None)
        first = date.fromisoformat(self.quarters[-1]) - timedelta(days=20)
        before = date.fromisoformat(self.latest) - timedelta(days=3)
        self.vt = chart([first.isoformat(), before.isoformat(), self.latest, now().date().isoformat()], [80.0, 80.0, 100.0, 100.0])
        self.patches = [
            mock.patch.object(http, "fetch", self.sec), mock.patch.object(prices, "fetch_json", self.yahoo),
            mock.patch.object(S, "universe", lambda: {t: (FUNDS[t][2] if t in FUNDS else "Stati Uniti") for t in UNIVERSE}),
            mock.patch.object(S, "market", lambda: {"date": self.latest, "index": "Indice di prova", "cap": WORLD, "source": "prova"}),
        ]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        config.SEC_USER_AGENT = self._ua
        super().tearDown()

    def sec(self, url, **kw):
        if "company_tickers_mf.json" in url:
            rows = [[1100663, s, "C0000", t] for t, s in self.series.items()] + [[1100663, self.series["BIG1"], "C0001", "DUPE"]]
            return json.dumps({"fields": ["cik", "seriesId", "classId", "symbol"], "data": rows}).encode()
        if "company_tickers.json" in url:
            return json.dumps({"0": {"cik_str": 320193, "ticker": "AAPL", "title": "Apple Inc."}}).encode()
        for series, body in self.lists.items():
            if f"CIK={series}&" in url:
                return body.encode()
        folder = url.rsplit("/", 2)[-2]
        if folder in self.docs:
            return self.docs[folder]
        raise http.HttpError(404, url)

    def yahoo(self, url, **kw):
        if "/chart/VT?" in url:
            return self.vt
        return {"chart": {"error": {"code": "Not Found"}, "result": None}}

    # -------- the same numbers, with plain arithmetic
    def expected(self, at: str | None = None):
        """Fall of every price and loss of every fund when all the funds give back a tenth of their assets
        and sell (main rule). Tiny Float is out of the count."""
        w = {t: weights(t) for t in FUNDS}
        a = {t: FUNDS[t][1] * BN for t in FUNDS}
        fall = {c: S.OUTFLOW * S.MULTIPLIER * sum(a[t] * w[t].get(c, 0.0) for t in FUNDS) / VALUE[c] for c in VALUE}
        loss = {t: sum(x * fall[c] for c, x in w[t].items() if c in fall) for t in FUNDS}
        own = {t: S.OUTFLOW * S.MULTIPLIER * a[t] * sum(x * x / VALUE[c] for c, x in w[t].items() if c in VALUE) for t in FUNDS}
        return w, a, fall, loss, own

    @unittest.skipUnless(shutil.which(config.RSCRIPT), "Rscript non disponibile")
    def test_from_the_reports_to_the_page(self):
        na1_study.main()
        tab = self.tab("na1", "rete")
        assert_blocks(self, tab["blocks"])
        self.assertEqual(tab["data_through"], self.latest)
        study = json.loads((config.work("na1") / "study" / "study.json").read_text())
        r = study["r"]
        w, a, fall, loss, own = self.expected()

        # who is in the network and who is not, with the reason
        self.assertEqual(self.kpi(tab, "Fondi in rete"), "13")
        self.assertEqual((r["facts"]["funds"], r["facts"]["issuers"], r["facts"]["dates"]), (13, 71, 8))
        rows = {x["fund"]: x for x in self.table(tab, "I fondi della rete")["rows"]}
        self.assertEqual(set(rows), set(FUNDS) | {"NOPE", "DUPE"})
        self.assertIn("non elenca", rows["NOPE"]["_detail"][0]["text"])
        self.assertEqual(rows["DUPE"]["_detail"][0]["text"], "alla SEC è lo stesso fondo di BIG1")
        self.assertEqual((rows["NOPE"]["_tone"], rows["DUPE"]["_tone"]), ("bad", "bad"))
        self.assertEqual(rows["IVV"]["market"], "portafoglio")            # not in the list written by hand: read for the portfolio
        self.assertEqual((rows["BIG1"]["issuers"], rows["VT"]["issuers"], rows["GRO"]["issuers"]), (20, 71, 11))
        self.assertAlmostEqual(rows["VTI"]["assets"], 500 * BN)
        self.assertEqual(rows["BIG1"]["name"], "BIG1 Index Fund")
        # the amended report of BIG2 replaced the first one; a fund that closes its quarters a month before is in, with its date
        self.assertEqual(rows["BIG2"]["issuers"], 20)
        early = month_end(date.fromisoformat(self.latest).replace(day=1) - timedelta(days=1)).isoformat()
        self.assertEqual((rows["SML1"]["as_of"], rows["BIG1"]["as_of"]), (early, self.latest))

        # pairs: the common part is the sum of the smaller weights
        pairs = {(x["a"], x["b"]): x for x in self.table(tab, "Le coppie di fondi")["rows"]}
        self.assertAlmostEqual(pairs[("BIG1", "BIG2")]["overlap"], 99.0, places=6)
        self.assertEqual(pairs[("BIG1", "BIG2")]["shared"], 20)
        by_hand = 100 * sum(min(x, w["VTI"][c]) for c, x in w["BIG1"].items())
        self.assertAlmostEqual(pairs[("BIG1", "VTI")]["overlap"], round(by_hand, 2), places=6)
        self.assertNotIn(("BIG1", "INT1"), pairs)                         # nothing in common: not in the table
        self.assertEqual(pairs[("BIG1", "BIG2")]["keep"]["label"], "confermato")
        kept = {k for k, x in pairs.items() if x["keep"]["label"] == "confermato"}
        self.assertEqual(len(kept), r["facts"]["kept"])
        abroad = {"VXUS", "INT1", "INT2", "EMK"}
        self.assertFalse([k for k in kept if "VT" not in k and (k[0] in abroad) != (k[1] in abroad)])      # no link across the two markets
        self.assertTrue({("BIG1", "IVV"), ("BIG2", "IVV"), ("SML1", "SML2"), ("INT1", "VXUS")} <= kept, kept)             # the funds with the same companies
        # the two markets fall into different families, and the twins into the same one
        fam = {f: x["family"] for f, x in rows.items() if x.get("family")}
        self.assertEqual(fam["BIG1"], fam["BIG2"])
        self.assertEqual(fam["INT1"], fam["VXUS"])
        self.assertNotEqual(fam["BIG1"], fam["INT1"])
        net = self.blocks(tab, "network")[0]
        self.assertEqual(len(net["nodes"]), 13)
        self.assertEqual(len(net["edges"]), r["facts"]["kept"])

        # forced sales, against the arithmetic above
        self.assertEqual(r["facts"]["dropped"], [str(next(k for k, v in study["issuers"].items() if v == "Tiny Float"))])
        total = sum(a.values())
        average = 100 * sum(a[t] * loss[t] for t in FUNDS) / total
        self.assertEqual(self.kpi(tab, "Se tutti rendono il 10%"), f"−{fmt_num(average, 2)}%")
        for t in ("IVV", "GRO", "EMK", "VT"):
            self.assertAlmostEqual(rows[t]["exposed"], 100 * (loss[t] - own[t]), places=3, msg=t)
        others = sum(a[k] for k in FUNDS if k != "VTI")
        system = 100 * sum(a[k] * sum(x * S.OUTFLOW * S.MULTIPLIER * a["VTI"] * w["VTI"].get(c, 0.0) / VALUE[c] for c, x in w[k].items() if c in VALUE)
                           for k in FUNDS if k != "VTI") / others
        self.assertAlmostEqual(rows["VTI"]["system"], system, places=3)
        crowd = {x["name"]: x for x in self.table(tab, "Le società in mano a tutti")["rows"]}
        self.assertAlmostEqual(crowd["Usco U01"]["fall"], 100 * fall["U01"], places=3)
        self.assertAlmostEqual(crowd["Usco U01"]["owned"], 100 * fall["U01"] / (S.OUTFLOW * S.MULTIPLIER), places=2)
        self.assertEqual(crowd["Usco U01"]["funds"], 6)                   # VT, VTI, BIG1, BIG2, IVV, GRO
        self.assertIsNone(crowd["Tiny Float"]["fall"])
        self.assertAlmostEqual(crowd["Usco U01"]["mine"], 100 * self.portfolio["U01"], places=2)
        text = " ".join(x for b in self.blocks(tab, "text") for x in b["paragraphs"])
        self.assertIn("1 società ha una grandezza incoerente", text)

        # the portfolio: what the network knows of it, what it resembles, what it loses
        mine = {x["fund"]: x for x in self.table(tab, "I fondi del portafoglio")["rows"]}
        self.assertEqual(set(mine), {"IVV", "VT"})
        self.assertEqual((mine["IVV"]["what"], mine["VT"]["what"]), ("CSPX.MI", "SWDA (candidato)"))
        self.assertAlmostEqual(mine["IVV"]["share"], 60.0)
        self.assertIn("BIG", mine["IVV"]["twin"])                         # one of its two twins, 99% in common
        self.assertIn("99,0%", mine["IVV"]["twin"])
        port = sum(x * fall[c] for c, x in self.portfolio.items())
        self.assertIn(f"il portafoglio perde il {fmt_num(100 * port, 2)}%", text)
        self.assertIn("Enel (4,0%)", text)
        self.assertAlmostEqual(r["facts"]["portfolio_matched"], sum(self.portfolio.values()))
        self.assertIn("somiglia soprattutto a IVV", text)

        # the dates: eight ends of quarter; the young fund is missing from the oldest; the value of the market moved with the price
        dates = self.table(tab, "Una rete per ogni fine trimestre")["rows"]
        self.assertEqual([d["date"] for d in dates], sorted(self.quarters[:8]))
        self.assertEqual([d["funds"] for d in dates], [12, 12, 12, 13, 13, 13, 13, 13])
        self.assertAlmostEqual(dates[-1]["all"], average, delta=0.001)
        self.assertAlmostEqual(dates[-2]["all"], average / 0.8, delta=0.001)             # same network, market worth 80% of today
        self.assertEqual(len(self.blocks(tab, "series")[0]["x"]), 8)

        # flows: the quarter of the fund that gave back 15%
        self.assertIn("l'uscita più grande è il 15,0% (EMK", text)
        self.assertIn("quelli con un'uscita di almeno il 10% sono 1;", text)
        res = self.result("na1_study")
        self.assertIn("13 fondi in rete", res["message"])
        self.assertIn(f"dell'{fmt_num(average, 2)}%" if fmt_num(average, 2)[0] in "18" else f"del {fmt_num(average, 2)}%", res["message"])
        self.assertTrue(any(x.startswith("NOPE:") for x in res["warnings"]))
        self.assertTrue(any("grandezza incoerente" in x for x in res["warnings"]))

    @unittest.skipUnless(shutil.which(config.RSCRIPT), "Rscript non disponibile")
    def test_without_the_price_of_the_world_fund_the_page_says_so_and_gives_an_order(self):
        self.vt = {"chart": {"error": {"code": "Not Found"}, "result": None}}
        na1_study.main()
        tab = self.tab("na1", "rete")
        assert_blocks(self, tab["blocks"])
        self.assertEqual(self.kpi(tab, "Se tutti rendono il 10%"), "n.d.")
        notices = [b["text"] for b in self.blocks(tab, "notice")]
        self.assertTrue(any("Le perdite non sono in percentuale" in n for n in notices), notices)
        rows = {x["fund"]: x for x in self.table(tab, "I fondi della rete")["rows"]}
        self.assertEqual(max(x["exposed"] for x in rows.values() if x.get("exposed") is not None), 100.0)
        _, _, _, loss, own = self.expected()
        order = sorted(FUNDS, key=lambda t: -(loss[t] - own[t]))
        # without the value of the market Tiny Float stays in the count: the order is checked on funds that do not hold it
        clean = [t for t in order if t not in ("VT", "VTI", "GRO")]
        self.assertEqual(sorted(clean, key=lambda t: -rows[t]["exposed"])[:3], clean[:3])
        self.assertTrue(any("perdite in percentuale non calcolate" in x for x in self.result("na1_study")["warnings"]))

    def test_too_few_funds_or_no_contact_stop_the_step_and_leave_the_page(self):
        with mock.patch.object(S, "universe", lambda: {"NOPE": "Stati Uniti", "VTI": "Stati Uniti"}):
            with self.assertRaisesRegex(StepError, "solo 3 fondi con un rendiconto su 4"):      # VTI, and IVV and VT of the portfolio
                na1_study.main()
        self.assertFalse((config.out("na1") / "tab-rete.json").exists())
        config.SEC_USER_AGENT = ""
        with self.assertRaisesRegex(StepError, "scheda Controllo di NA 1"):
            na1_study.main()


class Dates(unittest.TestCase):
    def test_ends_of_quarter(self):
        self.assertEqual(S.quarter_ends(date(2026, 12, 24), 3), ["2026-09-30", "2026-06-30", "2026-03-31"])
        self.assertEqual(S.quarter_ends(date(2026, 12, 31), 2), ["2026-12-31", "2026-09-30"])
        self.assertEqual(S.quarter_ends(date(2027, 1, 1), 2), ["2026-12-31", "2026-09-30"])

    def test_the_report_of_a_date(self):
        reports = ["2026-09-30", "2026-08-31", "2026-06-30", "2026-05-31"]
        self.assertEqual(S.pick(reports, "2026-09-30"), "2026-09-30")
        self.assertEqual(S.pick(reports[1:], "2026-09-30"), "2026-08-31")         # a month before: still inside the hundred days
        self.assertEqual(S.pick(reports[2:], "2026-09-30"), "2026-06-30")         # 92 days
        self.assertIsNone(S.pick(reports[3:], "2026-09-30"))                      # 122 days: too old
        self.assertIsNone(S.pick(["2026-10-31"], "2026-09-30"))                   # never a report after the date

    def test_dates_with_enough_funds(self):
        full = ["2026-09-30", "2026-06-30", "2026-03-31", "2025-12-31"]
        by_fund = {f"F{n}": full for n in range(8)} | {"G1": full[:2], "G2": full[:1]}
        # ten funds: the last two dates have 10 and 9 reports, the older ones 8 = four fifths, still enough
        self.assertEqual(S.choose_dates(by_fund, date(2026, 12, 24)), sorted(full))
        by_fund["G3"] = full[:1]
        self.assertEqual(S.choose_dates(by_fund, date(2026, 12, 24)), ["2026-06-30", "2026-09-30"])     # 8 of 11 is not enough
        self.assertEqual(S.choose_dates(by_fund, date(2026, 12, 24), n=1), ["2026-09-30"])
        self.assertEqual(S.choose_dates({}, date(2026, 12, 24)), [])

    def test_agreement_between_families_and_markets(self):
        family = {"A": 1, "B": 1, "C": 1, "D": 2, "E": 2, "F": 0, "G": 2}
        market = {"A": "usa", "B": "usa", "C": "mondo", "D": "europa", "E": "europa", "F": "usa", "G": ""}
        self.assertEqual(S.purity(family, market), (4, 5))                        # F has no family, G no market
        # by chance: the five markets (usa, usa, mondo, europa, europa) dealt over a family of three and one of two.
        # By hand, on the ten pairs of markets the family of two can get: the two usa or the two europa (1 way each:
        # 2 funds agree there and 2 in the other family, 4); one usa and one europa (4 ways: 1 + 1 = 2); mondo with
        # a usa or with a europa (4 ways: 1 + 2 = 3). Mean (4 + 4 + 4 x 2 + 4 x 3) / 10 = 2.8
        funds = ["A", "B", "C", "D", "E"]
        ways = set(itertools.permutations([market[f] for f in funds]))
        self.assertEqual(len(ways), 30)
        exact = sum(S.purity(family, dict(zip(funds, w)))[0] for w in ways) / len(ways)
        self.assertAlmostEqual(exact, 2.8)
        self.assertAlmostEqual(S.purity_by_chance(family, market, runs=20000), exact, delta=0.03)
        self.assertEqual(S.purity_by_chance(family, market), S.purity_by_chance(family, market))          # the same seed, the same answer
        self.assertEqual(S.purity_by_chance({"A": 1, "B": 1}, {"A": "usa", "B": "usa"}), 2.0)              # one market only: always all
        self.assertIsNone(S.purity_by_chance({"F": 0}, {"F": "usa"}))
        self.assertEqual(S.purity_by_chance({"A": 1, "B": 2}, {"A": "usa", "B": "mondo"}), 2.0)            # families of one fund agree by construction

    def test_value_of_the_market_at_a_date(self):
        table = {"date": "2026-11-30", "index": "x", "cap": 100.0, "source": ""}
        s = prices.Series("VT", "yahoo", dates=["2026-09-30", "2026-11-28", "2026-12-01"], close=[90.0, 120.0, 130.0], adj=[1.0, 1.0, 1.0])
        self.assertAlmostEqual(S.cap_at("2026-09-30", table, s)[0], 75.0)         # the session before the 30th of November closed at 120
        self.assertEqual(S.cap_at("2026-09-29", table, s)[0], None)
        self.assertIn("manca il prezzo", S.cap_at("2026-09-29", table, s)[1])
        self.assertIsNone(S.cap_at("2026-09-30", None, s)[0])
        self.assertIsNone(S.cap_at("2026-09-30", table, None)[0])

    def test_the_lists_written_by_hand_are_well_formed(self):
        u = S.universe()
        self.assertGreaterEqual(len(u), 60)
        self.assertTrue(all(t.isalnum() and t == t.upper() and g for t, g in u.items()))
        self.assertTrue(set(S.STICKS) <= set(u) and S.BASE in S.STICKS)
        m = S.market()
        self.assertTrue(m["cap"] > 5e13 and m["index"] and m["source"])


if __name__ == "__main__":
    unittest.main()
