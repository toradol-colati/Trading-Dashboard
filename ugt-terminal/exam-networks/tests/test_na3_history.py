"""NA 3, the check on the two crises: the analysis (tools/na3_history.py) on a past built by hand, whose
numbers are computed below, and the blocks of the tab Verifica made from its result. The tool is not
part of the image of the service: there its tests are skipped, the ones of the page are not.

March 2023 (millions of dollars). USDC loses 12% at its lowest hour inside the window.
    sky-lending  holds USDC 600 and ETH 400, owes 800 of DAI; DAI is created at par from USDC
    x-issuer     holds USDC 50 and USDT 50, owes 100 of XUSD (the source names it as its stablecoin)
    pool-x, holder-y hold DAI, XUSD, YUSD and VUSD, so that these are tokens of the map
  DAI   with creation at par follows USDC: 12%. Without: collateral 928 against 800, nothing lost;
        DebtRank: margin from 200 to 128, 36%; pro rata: 928/1000, 7.2%
  XUSD  collateral 94 against a debt of 100: 6% under every rule
  YUSD, VUSD: no link, nothing predicted
  observed: DAI 10%, XUSD 5%, VUSD 3%, YUSD 0%; ZUSD starts at 0.90 (off its peg), WUSD has no prices
  mean error of the map (0.02 + 0.01 + 0.03 + 0) / 4 = 1.5 points; "all fall like USDC" 7.5; "none falls" 4.5

May 2022. UST loses 80% in the week, LUNA 99.99%.
    anchor    (Terra) holds UST 800 and LUNA 200: loses 84.0% in the model, 98% of its value in fact
    holder-a  holds UST 50 of 100: 40% in the model, all at the first round; -60% in fact
    holder-b  holds aUST 20 of 100 (created at par from UST): 16%, all at the second round; -30% in fact
    eleven protocols with ETH alone: nothing in the model; from -5% to -35% in fact
"""
import sys
import unittest
from pathlib import Path

from tests.support import DataCase
from xn import config, defi
from xn import na3_pages as pages
from xn.util import write_json

TOOLS = Path(__file__).resolve().parent.parent / "tools"
if (TOOLS / "na3_history.py").exists():
    sys.path.insert(0, str(TOOLS))
    import na3_history as H
else:
    H = None

M = 1e6
D23, D22, D22W, D22T = "2023-03-10", "2022-05-07", "2022-05-14", "2022-05-21"


def meta(slug, category="Lending", chains=("Ethereum",), listed=1600000000, **kw):
    return {"slug": slug, "name": slug.replace("-", " ").title(), "category": category, "parent": "", "tvl": 0.0, "chains": list(chains),
            "listed": listed, "misrepresented": False, "asset_token": None, "stablecoins": [], **kw}


def snap(day, tokens, tvl):
    return {"t": defi.day_ts(day), "tvl": tvl * M if tvl is not None else None, "tokens": {k: v * M for k, v in tokens.items()}, "small": 0.0}


def coin(i, symbol, name, gecko, at, mechanism="crypto-backed"):
    return {"id": str(i), "symbol": symbol, "name": name, "peg": "peggedUSD", "mechanism": mechanism, "gecko": gecko, "circulating": 1.0, "price": 1.0,
            "at": {d: v * M for d, v in at.items()}}


def hourly(low_at=None, low=1.0, level=1.0, early=None):
    """73 points from the time of the map, two minutes before each hour as the source gives them."""
    t0 = defi.day_ts(D23)
    rows = [[t0 + 3600 * i - 120, level] for i in range(73)]
    if low_at is not None:
        rows[low_at][1] = low
    if early is not None:
        rows[10][1] = early                      # a low before the window opens (10:00 of the first day): it must not count
    return rows


def world(folder: Path) -> None:
    p = folder / "p"
    p.mkdir(parents=True)
    files = {
        "sky-lending": (meta("sky-lending", "CDP"), {D23: snap(D23, {"USDC": 600, "WETH": 400}, 1000)}),
        "pool-x": (meta("pool-x", "Dexs"), {D23: snap(D23, {"DAI": 300, "USDC": 100}, 500)}),
        "x-issuer": (meta("x-issuer", "CDP", stablecoins=["X Dollar"]), {D23: snap(D23, {"USDC": 50, "USDT": 50}, 100)}),
        "holder-y": (meta("holder-y", "Yield"), {D23: snap(D23, {"XUSD": 20, "YUSD": 30, "VUSD": 10, "ETH": 40}, 100)}),
        "anchor": (meta("anchor", chains=("Terra",)), {D22: snap(D22, {"USTC": 800, "LUNC": 200}, 1000), D22W: snap(D22W, {}, 20), D22T: snap(D22T, {}, 10)}),
        "holder-a": (meta("holder-a"), {D22: snap(D22, {"UST": 50, "ETH": 50}, 100), D22W: snap(D22W, {}, 40), D22T: snap(D22T, {}, 35)}),
        "holder-b": (meta("holder-b", chains=("Ethereum", "BSC")), {D22: snap(D22, {"AUST": 20, "ETH": 80}, 100), D22W: snap(D22W, {}, 70)}),
        "tiny": (meta("tiny"), {D22: snap(D22, {"UST": 5}, 5), D22W: snap(D22W, {}, 1)}),                      # under 10 million: not in the universe
        "late": (meta("late", listed=defi.day_ts("2022-06-01")), {D22: snap(D22, {"UST": 50}, 50), D22W: snap(D22W, {}, 1)}),   # listed after the crisis
        "gone": (meta("gone"), {D22: snap(D22, {"ETH": 50}, 50)}),                                            # no value a week later
    }
    for k in range(11):
        v = 100 + 10 * k
        files[f"calm-{k:02d}"] = (meta(f"calm-{k:02d}"), {D22: snap(D22, {"ETH": v}, v), D22W: snap(D22W, {}, v * (0.95 - 0.03 * k)),
                                                          D22T: snap(D22T, {}, v * 0.9)})
    for slug, (m, snaps) in files.items():
        write_json(p / f"{slug}.json", {"slug": slug, "meta": m, "snapshots": snaps, "series": [], "first": "2021-01-01", "last": "2023-12-31"})
    both = {D23: 1, D22: 1}
    coins = [coin(2, "USDC", "USD Coin", "usd-coin", {d: 40000 for d in both}, "fiat-backed"), coin(5, "DAI", "Dai", "dai", {d: 800 for d in both}),
             coin(30, "XUSD", "X Dollar", "x-dollar", {D23: 100}), coin(31, "YUSD", "Y Dollar", "y-dollar", {D23: 50}),
             coin(32, "VUSD", "V Dollar", "v-dollar", {D23: 20}), coin(33, "ZUSD", "Z Dollar", "z-dollar", {D23: 30}),
             coin(34, "WUSD", "W Dollar", "w-dollar", {D23: 40}), coin(35, "TINY", "Tiny Dollar", "tiny-dollar", {D23: 5}),
             coin(36, "UST", "TerraUSD", "terrausd", {D22: 18000}, "algorithmic")]
    write_json(folder / "stables.json", {"coins": coins, "errors": []})
    t7, t14 = defi.day_ts(D22), defi.day_ts(D22W)
    write_json(folder / "prices.json", {
        "usdc_window": {"2": hourly(32, 0.88, early=0.5), "5": hourly(33, 0.90), "30": hourly(40, 0.95), "31": hourly(), "32": hourly(50, 0.97),
                        "33": hourly(level=0.90), "35": hourly(20, 0.5)},
        "terra": {"UST": [[t7 - 60, 1.0], [t7 + 86400, 0.9], [t14 - 30, 0.2]], "LUNA": [[t7, 100.0], [t14 + 20, 0.01]]}, "errors": []}, digits=8)


@unittest.skipUnless(H, "tools/ is not in the image of the service")
class Helpers(unittest.TestCase):
    def test_ranks_spearman(self):
        self.assertEqual(H.ranks([3.0, 1.0, 2.0, 2.0, 5.0]), [4.0, 1.0, 2.5, 2.5, 5.0])
        self.assertAlmostEqual(H.spearman([1, 2, 3, 4, 5], [2, 4, 6, 8, 100]), 1.0)
        self.assertAlmostEqual(H.spearman([1, 2, 3, 4], [9, 7, 5, 1]), -1.0)
        self.assertAlmostEqual(H.spearman([0.12, 0.06, 0.0, 0.0], [0.10, 0.05, 0.03, 0.0]), 4.5 / 22.5 ** 0.5)
        self.assertIsNone(H.spearman([1, 1, 1, 1], [1, 2, 3, 4]))           # one side does not vary
        self.assertIsNone(H.spearman([1, 2, 3], [1, 2, 3]))                 # too few pairs to say anything

    def test_auc_and_error(self):
        self.assertEqual(H.auc([0.9, 0.8, 0.1, 0.2], [True, True, False, False]), 1.0)
        self.assertEqual(H.auc([0.1, 0.2, 0.9, 0.8], [True, True, False, False]), 0.0)
        self.assertEqual(H.auc([0.5, 0.5, 0.5, 0.5], [True, False, False, False]), 0.5)
        self.assertAlmostEqual(H.auc([0.0] * 11 + [0.16], [True] + [False] * 11), 5 / 11)
        self.assertIsNone(H.auc([1, 2], [False, False]))
        self.assertAlmostEqual(H.mae([0.12, 0.06, 0.0, 0.0], [0.10, 0.05, 0.03, 0.0]), 0.015)
        self.assertIsNone(H.mae([], []))


@unittest.skipUnless(H, "tools/ is not in the image of the service")
class Study(DataCase):
    def setUp(self):
        super().setUp()
        world(config.work("na3") / "hist")
        self.h = H.analyse(self.tmp / "history.json")

    def test_usdc(self):
        u = self.h["usdc"]
        self.assertAlmostEqual(u["loss"], 0.12)                              # the lowest hour inside the window, not the earlier one
        self.assertEqual([r["symbol"] for r in u["rows"]], ["DAI", "XUSD", "VUSD", "YUSD"])
        self.assertEqual(u["left_out"], {"no_price": ["WUSD"], "off_peg": ["ZUSD"]})
        dai, xusd, vusd, yusd = u["rows"]
        self.assertAlmostEqual(dai["observed"], 0.10)
        for key, want in (("clearing+par", 0.12), ("clearing", 0.0), ("debtrank", 0.36), ("debtrank+par", 0.36), ("prorata", 0.072), ("prorata+par", 0.12)):
            self.assertAlmostEqual(dai["pred"][key], want, places=6, msg=key)
        self.assertTrue(dai["remembered"] and "sky-lending" in dai["link"] and "USDC" in dai["link"])
        for key in dai["pred"]:
            self.assertAlmostEqual(xusd["pred"][key], 0.06, places=6, msg=key)
        self.assertTrue(xusd["link"].startswith("debito: x-issuer") and not xusd["remembered"])
        # the link of DAI is written by hand, the one of XUSD is declared by the source; both issuers have a composition
        self.assertEqual((dai["origin"], dai["blind"], xusd["origin"][:5], xusd["blind"], vusd["origin"]), ("tabella", False, "fonte", False, None))
        self.assertEqual((vusd["link"], vusd["in_map"], vusd["pred"]["clearing+par"], yusd["observed"]), ("", True, 0.0, 0.0))
        main = next(r for r in u["rules"] if r["rule"] == "clearing" and r["par"])
        self.assertAlmostEqual(main["all"]["mae"], 0.015)
        self.assertAlmostEqual(main["all"]["spearman"], 4.5 / 22.5 ** 0.5)
        self.assertEqual((main["all"]["n"], main["fresh"]["n"], main["linked"]["n"]), (4, 3, 2))
        self.assertAlmostEqual(main["fresh"]["mae"], 0.04 / 3)
        self.assertAlmostEqual(main["linked"]["mae"], 0.015)
        self.assertAlmostEqual(u["benchmarks"]["all_fall"]["all"]["mae"], 0.075)
        self.assertAlmostEqual(u["benchmarks"]["none_falls"]["all"]["mae"], 0.045)
        self.assertEqual(u["coverage"]["protocols"], 4)

    def test_terra(self):
        t = self.h["terra"]
        self.assertEqual(t["shocks"], {"UST": 0.8, "LUNA": 0.9999})
        self.assertEqual((t["universe"], t["without_outcome"], t["terra_only"]), (15, 1, 1))     # tiny and late are out; gone has no outcome
        rows = {r["name"]: r for r in t["rows"]}
        self.assertAlmostEqual(rows["Anchor"]["model"], (800 * 0.8 + 200 * 0.9999) / 1000, places=6)
        self.assertAlmostEqual(rows["Anchor"]["change"], -0.98)
        self.assertEqual((round(rows["Holder A"]["model"], 6), round(rows["Holder A"]["first"], 6)), (0.4, 0.4))
        self.assertEqual((round(rows["Holder B"]["model"], 6), round(rows["Holder B"]["first"], 6), rows["Holder B"]["change2"]), (0.16, 0.0, None))
        m = t["measures"]
        self.assertEqual((m["all"]["model"]["n"], m["not_terra"]["model"]["n"], m["second_round"]["model"]["n"]), (14, 13, 12))
        self.assertEqual((m["all"]["model"]["auc"], m["all"]["model"]["flagged"], m["all"]["model"]["worst"]), (1.0, 3, 1))
        self.assertAlmostEqual(m["all"]["model"]["precision"], 1 / 3)
        self.assertEqual(m["all"]["model"]["recall"], 1.0)
        self.assertEqual(m["not_terra"]["model"]["auc"], 1.0)                 # outside Terra the worst is holder-a, the most exposed
        self.assertAlmostEqual(m["second_round"]["model"]["auc"], 5 / 11)      # the worst without UST is one the map knows nothing about
        self.assertEqual(m["second_round"]["first"]["flagged"], 0)
        self.assertEqual((t["second_round"]["exposed"], t["second_round"]["unexposed"]), (1, 11))
        self.assertAlmostEqual(t["second_round"]["exposed_median_change"], -0.3)
        # holder-b is reached only through the deposit receipt of UST
        self.assertEqual(t["second_round"]["channels"], {"AUST": 1})
        self.assertEqual([(x["name"], x["via"]) for x in t["second_round"]["names"]], [("Holder B", "AUST")])

    def test_page(self):
        blocks = pages.history_blocks(self.h)
        tab = {"blocks": blocks}
        self.assertEqual(self.kpi(tab, "USDC al minimo"), "−12.0%")
        self.assertEqual(self.kpi(tab, "Errore medio della mappa"), "1.5 punti")
        self.assertEqual(self.kpi(tab, "Errore senza mappa"), "7.5 e 4.5")
        self.assertEqual(self.kpi(tab, "Segnalati e finiti"), "1 su 3")
        coins = self.table(tab, "USDC, marzo 2023")
        self.assertEqual([(r["symbol"], round(r["obs"], 1), round(r["pred"], 1)) for r in coins["rows"]],
                         [("DAI", 10.0, 12.0), ("XUSD", 5.0, 6.0), ("VUSD", 3.0, 0.0), ("YUSD", 0.0, 0.0)])
        self.assertEqual([bool(r["known"]) for r in coins["rows"]], [True, False, False, False])
        self.assertIn("WUSD", coins["note"])
        self.assertIn("ZUSD", coins["note"])
        self.assertEqual(len(self.table(tab, "USDC: errore medio")["rows"]), 8)
        self.assertEqual(len(self.table(tab, "Terra, maggio 2022")["rows"]), 5)
        self.assertEqual(self.table(tab, "Terra: i protocolli")["rows"][0]["name"], "Anchor")
        texts = [b for b in blocks if b["type"] == "text"]
        self.assertTrue(all(b["paragraphs"] for b in texts))
        self.assertNotIn("n.d.", str(blocks))
        usdc, terra, _ = texts[-1]["paragraphs"]
        self.assertIn("XUSD prevista 6.0% e osservata 5.0%", usdc)             # the only coin with a link declared by the source
        self.assertNotIn("DAI prevista", usdc)
        self.assertIn("1 attraverso AUST", terra)
        self.assertIn("Holder B \u221230%", terra)
        self.assertNotIn("stETH", terra)


class Page(unittest.TestCase):
    def test_without_results(self):
        blocks = pages.history_blocks(None)
        self.assertEqual((len(blocks), blocks[0]["type"], blocks[0]["tone"]), (1, "notice", "warn"))
        self.assertEqual(pages.history_blocks({"usdc": None})[0]["type"], "notice")

    def test_results_in_the_repository(self):
        """The file the weekly step reads, when it is there, makes a page without holes."""
        path = config.RESULTS / "na3" / "history.json"
        if not path.exists():
            self.skipTest("results/na3/history.json not computed yet")
        from xn.util import read_json
        blocks = pages.history_blocks(read_json(path))
        self.assertGreaterEqual(len(blocks), 8)
        self.assertNotIn("n.d.", str(blocks))
        self.assertTrue(all(b["paragraphs"] for b in blocks if b["type"] == "text"))


if __name__ == "__main__":
    unittest.main()
