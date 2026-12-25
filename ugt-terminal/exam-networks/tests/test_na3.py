"""NA 3 on hand-built data: the builder of the network, the two steps from the answers of the source to
the tabs, and a scenario whose numbers are computed by hand below.

The network of the scenario (millions of dollars):
    sky-lending  holds USDC 600 and ETH 400, and owes 800 of DAI
    pool-x       holds DAI 300 and USDC 100, plus 100 not broken down
    vault-y      holds SDAI 200
    bridge-z     holds USDC 1000 (a bridge: listed, not summed)
    DAI is created at par from USDC, SDAI from DAI (rows of xn/data/na3_links.csv)
USDC loses 25%. Collateral of DAI: 450 + 400 = 850, more than the 800 owed, so the debt alone would hold;
but DAI is created at par from USDC and follows it to 0.75, and SDAI follows DAI.
    direct    sky-lending 150, pool-x 25                      = 175
    indirect  pool-x 300 x 25% = 75, vault-y 200 x 25% = 50    = 125
    all three lose at least 5% of their value; no debt is left uncovered.
With DebtRank the margin of DAI goes from 200 to 50, so DAI is worth 0.25: indirect = 225 + 150 = 375.
"""
import shutil
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

from tests.support import DataCase
from xn import config, defi, na3
from xn import na3_pages as pages
from xn.steps import na3_daily, na3_map
from xn.util import StepError, read_json

M = 1e6
NOW = datetime.now(timezone.utc)
TS = int(NOW.timestamp()) - 3600
FILLERS = ["BTC", "SOL", "LINK", "AAVE", "UNI", "ARB", "OP", "LDO"]


def proto(slug, category, tvl, **kw):
    return {"slug": slug, "name": kw.pop("name", slug.replace("-", " ").title()), "category": category, "tvl": tvl * M, "chains": ["Ethereum"],
            "listedAt": 1600000000, **kw}


def detail(tokens, tvl, ts=TS):
    return {"tokensInUsd": [{"date": ts - 86400, "tokens": {"OLD": 1.0}}, {"date": ts, "tokens": {k: v * M for k, v in tokens.items()}}],
            "tvl": [{"date": ts - 86400, "totalLiquidityUSD": 1.0}, {"date": ts, "totalLiquidityUSD": tvl * M}]}


def coin(i, symbol, price, circulating=100.0, mechanism="fiat-backed", name=None):
    return {"id": str(i), "symbol": symbol, "name": name or symbol + " Dollar", "peg": "peggedUSD", "mechanism": mechanism, "gecko": symbol.lower(),
            "circulating": circulating * M, "price": price}


def source():
    """The answers of DefiLlama: list of protocols, details by slug, stablecoins."""
    rows = [proto("sky-lending", "CDP", 1000), proto("pool-x", "Dexs", 500), proto("vault-y", "Yield", 200), proto("bridge-z", "Bridge", 1000),
            proto("exchange-q", "CEX", 9000), proto("fog", "Dexs", 300, misrepresentedTokens=True)]
    details = {"sky-lending": detail({"USDC": 600, "WETH": 400}, 1000), "pool-x": detail({"DAI": 300, "USDC": 100, "DUST": 0.05}, 500),
               "vault-y": detail({"SDAI": 200}, 200), "bridge-z": detail({"USDC": 1000}, 1000), "fog": detail({"USDT": 300}, 300)}
    for i, sym in enumerate(FILLERS):                       # protocols far from USDC, so that the measures of the network have something to measure
        slug = f"filler-{i}"
        rows.append(proto(slug, "Lending" if i % 2 else "Yield", 50 + 10 * i))
        details[slug] = detail({sym: 30 + 10 * i, FILLERS[(i + 1) % len(FILLERS)]: 15, "ETH": 5}, 50 + 10 * i)
    stables = [coin(1, "USDC", 1.0, 60000), coin(2, "DAI", 0.99, 800, "crypto-backed", "Dai"), coin(3, "XUSD", 0.97, 80, "crypto-backed"),
               coin(4, "USDT", 0.9995, 150000)] + [coin(10 + k, f"S{k}", 1.0) for k in range(10)]
    stables.append({**coin(30, "EURX", 1.1), "peg": "peggedEUR"})
    stables.append(coin(31, "GONE", None))
    return rows, details, stables


class Patched(DataCase):
    """The two steps with the source replaced by the fixture."""

    def setUp(self):
        super().setUp()
        self.rows, self.details, self.stables = source()
        self.calls = []
        self._saved = (defi.protocols, defi.fetch_detail, defi.stablecoins, defi.stable_prices, na3_map.TOP, na3_map.MIN_HOLDINGS)
        defi.protocols = lambda max_age_hours=20: self.rows
        defi.fetch_detail = self._fetch
        defi.stablecoins = lambda max_age_hours=20: self.stables
        days = [(NOW - timedelta(days=k)).strftime("%Y-%m-%d") for k in range(99, -1, -1)]
        hist = {c["gecko"]: [c["price"]] * 100 for c in self.stables if c["price"]}
        hist["xusd"] = [1.0] * 60 + [0.9] + [0.97] * 39
        defi.stable_prices = lambda max_age_hours=20: (days, hist)
        na3_map.TOP, na3_map.MIN_HOLDINGS = 12, 10

    def tearDown(self):
        defi.protocols, defi.fetch_detail, defi.stablecoins, defi.stable_prices, na3_map.TOP, na3_map.MIN_HOLDINGS = self._saved
        super().tearDown()

    def _fetch(self, slug, tmp_dir=None):
        self.calls.append(slug)
        return self.details[slug]


class Builder(unittest.TestCase):
    def snaps(self):
        rows, details, stables = source()
        out = []
        for m in defi.select(rows, 20):
            last = defi.latest(details[m["slug"]])
            out.append({**m, **last})
        return out, stables

    def test_selection_leaves_exchanges_out(self):
        rows, _, _ = source()
        slugs = [m["slug"] for m in defi.select(rows, 3)]
        self.assertEqual(slugs, ["bridge-z", "sky-lending", "pool-x"])                     # by value; the exchange is not a protocol
        self.assertIn("vault-y", [m["slug"] for m in defi.select(rows, 3, also={"vault-y"})])
        # a name that could leave the folder of the service, or that is not a name, is not a protocol
        odd = [dict(rows[0], slug=s, tvl=9e12) for s in ("../../state", "a/b", ".hidden", "", None, 7, "x" * 101, "a b", "a%2Fb")]
        self.assertEqual([m["slug"] for m in defi.select(rows + odd, 3)], slugs)
        kept = [dict(rows[0], slug=s, tvl=9e12) for s in ("synthetix-v1+v2", "dinero-(pxeth)", "yay!", "3jane-lending")]
        self.assertEqual(sorted(m["slug"] for m in defi.select(rows + kept, 4)), sorted(k["slug"] for k in kept))
        with self.assertRaises(defi.HttpError):
            defi.fetch_detail("../../state")

    def test_latest_and_extract(self):
        # the last point one hour after midnight: whatever the hour of the test, it is the nearest to the 00:00 of its day
        midnight = int(NOW.replace(hour=0, minute=0, second=0, microsecond=0).timestamp())
        d = detail({"USDC": 600, "weth": 400, "DUST": 0.0005}, 1000, ts=midnight + 3600)
        last = defi.latest(d, min_usd=1000)
        self.assertEqual(last["tokens"], {"USDC": 600 * M, "WETH": 400 * M})
        self.assertEqual(last["small"], 500.0)
        self.assertEqual(last["tvl"], 1000 * M)
        day = NOW.strftime("%Y-%m-%d")
        ex = defi.extract(d, [day, "2019-01-01"], windows=[(day, day)])
        self.assertEqual(list(ex["snapshots"]), [day])                                    # no point near 2019: nothing invented
        self.assertEqual(ex["snapshots"][day]["tokens"]["USDC"], 600 * M)
        self.assertEqual(defi.latest({"tokensInUsd": [], "tvl": []}), None)

    def test_network(self):
        snaps, stables = self.snaps()
        net = na3.build(NOW.strftime("%Y-%m-%d"), snaps, stables)
        by = {p["slug"]: p for p in net.protocols}
        hold = {(h["protocol"], h["token"]): h["usd"] for h in net.holdings}
        self.assertEqual(hold[("sky-lending", "ETH")], 400 * M)                           # WETH is counted as ETH
        self.assertEqual(net.tokens["ETH"]["merged"], {"WETH": 400 * M})
        self.assertNotIn(("pool-x", "DUST"), hold)                                        # under the minimum: in the rest
        self.assertEqual(by["pool-x"]["other"], 100 * M)
        self.assertEqual(by["pool-x"]["tvl"], 500 * M)
        self.assertTrue(by["bridge-z"]["bridge"])
        self.assertFalse(by["fog"]["usable"])                                             # unit of account: no exposure is read from it
        self.assertNotIn(("fog", "USDT"), hold)
        claims = {c["token"]: c for c in net.claims}
        self.assertEqual((claims["DAI"]["issuer"], claims["DAI"]["type"], claims["DAI"]["debt"]), ("sky-lending", "debt", 800 * M))
        self.assertNotIn("USDS", claims)                                                  # no circulation known: the link is not used...
        self.assertTrue(any("USDS" in x for x in net.notes["dropped"]))                   # ...and it is said
        par = {(p["token"], p["source"]) for p in net.par}
        self.assertTrue({("DAI", "USDC"), ("SDAI", "DAI")} <= par)
        self.assertNotIn(("CDAI", "DAI"), par)                                            # nobody holds CDAI: the link has nothing to act on
        self.assertTrue(net.tokens["USDC"]["stable"])
        self.assertEqual(net.tokens["USDC"]["bridged"], 1000 * M)
        self.assertEqual(net.notes["unusable"][0]["slug"], "fog")

    def test_issuer_does_not_hold_its_own_token(self):
        snaps, stables = self.snaps()
        for s in snaps:
            if s["slug"] == "sky-lending":
                s["tokens"] = {**s["tokens"], "DAI": 250 * M}
                s["tvl"] = 1250 * M
        net = na3.build(NOW.strftime("%Y-%m-%d"), snaps, stables)
        self.assertNotIn(("sky-lending", "DAI"), {(h["protocol"], h["token"]) for h in net.holdings})
        p = next(p for p in net.protocols if p["slug"] == "sky-lending")
        self.assertTrue(any("emette" in f for f in p["flags"]))

    def test_composition_checks(self):
        snaps, stables = self.snaps()
        for s in snaps:
            if s["slug"] == "vault-y":
                s["tvl"] = 90 * M                                                        # tokens worth more than twice the declared total
            if s["slug"] == "pool-x":
                s["stale"] = "2026-01-01"
        net = na3.build(NOW.strftime("%Y-%m-%d"), snaps, stables)
        by = {p["slug"]: p for p in net.protocols}
        self.assertFalse(by["vault-y"]["usable"])
        self.assertFalse(by["pool-x"]["usable"])
        self.assertIn("2026-01-01", by["pool-x"]["flags"][0])

    def test_symbol_shared_by_several_coins(self):
        st = [coin(1, "USDX", 1.0, 50), coin(2, "USDX", 1.0, 60, name="Other USDX"), coin(3, "USDY", 1.0, 950), coin(4, "USDY", 1.0, 50, name="Small")]
        index, ambiguous = na3.stable_index(st)
        self.assertIn("USDX", ambiguous)                                                  # neither makes 90% of the symbol
        self.assertEqual(index["USDY"]["id"], "3")
        self.assertEqual(index["USDY"]["shared_with"], ["Small"])

    def test_links_table(self):
        links = na3.curated()
        self.assertGreater(len(links), 50)
        seen = set()
        for ln in links:
            key = (ln.token, ln.kind, ln.target, ln.start)
            self.assertNotIn(key, seen)
            seen.add(key)
            self.assertTrue(ln.note, f"{ln.token}: una riga senza nota")
            if ln.kind in ("share", "debt"):
                self.assertRegex(ln.target, r"^[a-z0-9][a-z0-9.-]*$")
            if ln.start and ln.end:
                self.assertLessEqual(ln.start, ln.end)
        al = na3.aliases(links)
        self.assertEqual(al["WETH"], "ETH")
        self.assertTrue(all(v not in al for v in al.values()))                            # chains of names are resolved to the end
        old = [ln for ln in links if ln.token == "DAI" and ln.target == "USDP"][0]
        self.assertTrue(old.valid("2023-03-10"))
        self.assertFalse(old.valid("2026-12-24"))

    def test_safe_ids(self):
        taken = set()
        self.assertEqual(na3.safe_id("USDC.E", taken), "USDC.E")
        self.assertEqual(na3.safe_id("usdc.e", taken), "usdc.e_2")                        # a file system may ignore the case
        self.assertEqual(na3.safe_id("A/B C", taken), "A_B_C")
        self.assertRegex(na3.safe_id("$$$", taken), r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")


@unittest.skipUnless(shutil.which(config.RSCRIPT), "Rscript non disponibile")
class Steps(Patched):
    def test_map_then_daily(self):
        na3_map.main()
        m = pages.current()
        self.assertIsNotNone(m)
        self.assertEqual(len(m.protocols), 12)                                            # the exchange is left out, the 12 largest are in
        self.assertEqual(self.result("na3_map")["warnings"], [])

        # the scenario of the header, from the file the page reads
        item = read_json(config.out("na3") / f"token-{m.tokens['USDC']['id']}.json")
        self.assertEqual([v["id"] for v in item["variants"]], ["10", "25", "50", "100"])
        self.assertEqual(item["default_variant"], "25")
        blocks = next(v for v in item["variants"] if v["id"] == "25")["blocks"]
        kpis = {k["label"]: k for b in blocks if b["type"] == "kpis" for k in b["items"]}
        self.assertEqual(kpis["Perdita diretta"]["value"], "175,0 mln\u00a0$")
        self.assertEqual(kpis["Perdita al secondo giro"]["value"], "125,0 mln\u00a0$")
        self.assertIn("stima severa: 375,0 mln", kpis["Perdita al secondo giro"]["sub"])
        self.assertEqual(kpis["Protocolli che perdono almeno il 5%"]["value"], 3)
        self.assertEqual(kpis["Debito non più coperto"]["value"], "0\u00a0$")
        tokens = {r["token"]: r for b in blocks if b["type"] == "table" and b["title"].startswith("Token") for r in b["rows"]}
        self.assertAlmostEqual(tokens["DAI"]["loss"], 25.0, places=6)
        self.assertAlmostEqual(tokens["DAI"]["alt"], 75.0, places=6)
        self.assertAlmostEqual(tokens["SDAI"]["loss"], 25.0, places=6)
        self.assertIn("si crea alla pari da USDC", tokens["DAI"]["why"])
        self.assertEqual(tokens["USDC"]["round"], 0)
        prot = {r["name"]: r for b in blocks if b["type"] == "table" and b["title"].startswith("Protocolli") for r in b["rows"]}
        self.assertAlmostEqual(prot["Pool X"]["loss"], 100 * M, delta=1)
        self.assertAlmostEqual(prot["Pool X"]["direct"], 25 * M, delta=1)
        self.assertAlmostEqual(prot["Pool X"]["share"], 20.0, places=6)
        self.assertAlmostEqual(prot["Vault Y"]["loss"], 50 * M, delta=1)
        self.assertEqual(prot["Vault Y"]["round"], 2)
        self.assertAlmostEqual(prot["Sky Lending"]["loss"], 150 * M, delta=1)
        self.assertEqual(prot["Bridge Z"]["bridge"]["label"], "ponte")                    # listed, and left out of the 175
        self.assertIn("USDC", prot["Pool X"]["_detail"][0]["text"])
        full = next(v for v in item["variants"] if v["id"] == "100")["blocks"]
        unpaid = next(k for b in full if b["type"] == "kpis" for k in b["items"] if k["label"].startswith("Debito"))
        self.assertEqual(unpaid["value"], "400,0 mln\u00a0$")                             # USDC at zero: collateral 400 against 800 owed

        rete, ver = self.tab("na3", "rete"), self.tab("na3", "verifica")
        self.assertEqual(self.kpi(rete, "Protocolli"), 12)
        self.assertEqual(len(self.blocks(rete, "network")), 1)
        self.assertTrue(any(r["name"] == "Fog" for r in self.table(ver, "Protocolli senza composizione")["rows"]))
        links = self.table(ver, "Legami tra token")["rows"]
        self.assertTrue(any(r["token"] == "DAI" and r["target"] == "Sky Lending" for r in links))

        # a second run inside the same day reads nothing again from the source
        n = len(self.calls)
        na3_map.main()
        self.assertEqual(len(self.calls), n)
        self.assertLessEqual(len(list(pages.maps_dir().iterdir())), na3_map.KEEP_MAPS)

        # daily: the peg table, the alarm, the scenario at today's price, the positions
        (config.INPUT / "positions.json").write_text(
            '{"version": 3, "items": [{"id": "1", "symbol": "sdai", "kind": "crypto", "quantity": 10},'
            '{"id": "2", "symbol": "WETH", "kind": "crypto", "value_eur": 500}, {"id": "3", "symbol": "VWCE", "kind": "etf", "quantity": 3},'
            '{"id": "4", "symbol": "NOPE", "kind": "crypto", "quantity": 1}, {"id": "5", "symbol": "DAI", "kind": "crypto", "quantity": 5, "deleted_at": "x"}]}',
            encoding="utf-8")
        na3_daily.main()
        par = self.tab("na3", "parita")
        self.assertEqual(self.kpi(par, "Stablecoin seguite"), 15)                         # the euro coin is not followed, the one without price is
        self.assertEqual(self.kpi(par, "In allarme"), 1)
        self.assertEqual(self.kpi(par, "In attenzione"), 1)
        self.assertEqual(self.kpi(par, "Senza prezzo"), 1)
        rows = {r["name"]: r for r in self.table(par, "Distanza dalla parità")["rows"]}
        self.assertEqual(rows["XUSD Dollar (XUSD)"]["state"]["label"], "allarme")
        self.assertAlmostEqual(rows["XUSD Dollar (XUSD)"]["low90"], 0.9)
        self.assertEqual(rows["XUSD Dollar (XUSD)"]["below"], 40)
        self.assertIsNone(rows["XUSD Dollar (XUSD)"]["held"])                             # not a token of the map
        self.assertEqual(rows["Dai (DAI)"]["state"]["label"], "attenzione")
        self.assertEqual(rows["GONE Dollar (GONE)"]["state"]["label"], "senza prezzo")
        self.assertEqual(rows["USDT Dollar (USDT)"]["state"]["label"], "in parità")
        titles = [b.get("title") for b in par["blocks"]]
        self.assertIn("Se DAI restasse a 0,9900", titles)
        self.assertTrue(any(t and t.startswith("Protocolli colpiti se DAI resta") for t in titles))   # DAI drags SDAI: worth its tables
        sc = self.tab("na3", "scenario")
        self.assertEqual(sc["picker"]["default"], m.tokens["USDC"]["id"])
        self.assertEqual(sc["inputs_version"], {"positions": 3})
        pos = {r["symbol"]: r for r in self.table(sc, "Posizioni in cripto")["rows"]}
        self.assertEqual(set(pos), {"SDAI", "WETH (contato come ETH)", "NOPE"})           # the fund and the removed position are not crypto positions
        self.assertEqual(pos["NOPE"]["what"], "non è tra i token della mappa")
        self.assertIn("DAI", pos["SDAI"]["depends"])
        falls = {c["label"] for c in pos["SDAI"]["falls"]}
        self.assertEqual(falls, {"USDC −25%", "DAI −25%"})
        self.assertIn("2 lontane dalla parità (XUSD, DAI)", self.result("na3_daily")["message"])

    def test_map_is_not_replaced_by_a_broken_one(self):
        na3_map.main()
        first = read_json(config.work("na3") / "current.json")
        self.rows = [r for r in self.rows if r["slug"] in ("sky-lending", "pool-x")]       # the source answers with almost nothing
        for p in na3_map.snap_dir().glob("*.json"):
            p.unlink()
        with self.assertRaises(StepError):
            na3_map.main()
        self.assertEqual(read_json(config.work("na3") / "current.json"), first)

    def test_missing_protocols(self):
        def fetch(slug, tmp_dir=None):
            if slug == "filler-7":
                raise defi.HttpError(503, "https://api.llama.fi/protocol/filler-7")
            return self.details[slug]
        defi.fetch_detail = fetch
        na3_map.time.sleep = lambda s: None
        try:
            with self.assertRaises(StepError):                                            # 120 of 3630 millions missing: more than 1%
                na3_map.main()
            na3_map.MAX_MISSING, old = 0.05, na3_map.MAX_MISSING
            try:
                na3_map.main()
            finally:
                na3_map.MAX_MISSING = old
        finally:
            import time
            na3_map.time.sleep = time.sleep
        self.assertIn("filler-7", self.result("na3_map")["warnings"][0])
        ver = self.tab("na3", "verifica")
        self.assertTrue(any(b["type"] == "notice" and "Filler 7" in b["text"] for b in ver["blocks"]))


class DailyWithoutMap(Patched):
    def test_tabs_say_the_map_is_missing(self):
        na3_daily.main()
        sc = self.tab("na3", "scenario")
        self.assertEqual(sc["blocks"][0]["type"], "notice")
        self.assertNotIn("picker", sc)
        par = self.tab("na3", "parita")
        self.assertEqual(self.kpi(par, "In allarme"), 1)
        self.assertIn("non ancora pronta", self.result("na3_daily")["message"])

    def test_short_list_is_refused(self):
        self.stables = self.stables[:5]
        with self.assertRaises(StepError):
            na3_daily.main()

    def test_states(self):
        self.assertEqual([na3_daily.state_of(p) for p in (None, 1.02, 0.9951, 0.995, 0.9801, 0.98, 0.5)],
                         ["none", "ok", "ok", "watch", "watch", "alarm", "alarm"])

    def test_a_residue_of_the_sums_is_not_an_effect(self):
        # read on the server on 25 December 2026: the uncovered debt of a scenario came back from R as 0.0000086
        # dollars, and the tab showed four figures of zero and their tables in place of the sentence
        def sc(**k):
            return {"results": [dict({"rule": pages.MAIN, "par": True, "direct": 574e3, "indirect": 0.0, "protocols_over": 0, "protocols_hit": 1,
                                      "unpaid": 0.0, "protocols": [{"share": 0.0004}]}, **k)]}
        self.assertFalse(na3_daily.matters(sc()))
        self.assertFalse(na3_daily.matters(sc(unpaid=8.6e-6)))
        self.assertFalse(na3_daily.matters(sc(indirect=0.4)))
        self.assertTrue(na3_daily.matters(sc(unpaid=1.0)))
        self.assertTrue(na3_daily.matters(sc(indirect=1500.0)))
        self.assertTrue(na3_daily.matters(sc(protocols_over=1)))
        self.assertEqual(na3_daily.small_effect(sc(unpaid=8.6e-6)),
                         "Effetto contenuto: perdita diretta di 574 mila\u00a0$, nessun protocollo perde più dello 0,1% del suo valore e nessun altro token "
                         "della mappa ne dipende.")
        # where the scenario is drawn (it matters for another reason) a debt of nothing is not written in red
        tone = lambda **k: {i["label"]: i.get("tone") for i in pages.scenario_blocks(   # noqa: E731
            mock.Mock(counted=10, bridges=[]), {"token": "X", "loss": 0.25, "results": [dict(sc(**k)["results"][0], tokens=[], protocols=[])]})[0]["items"]}
        self.assertEqual((tone(unpaid=8.6e-6)["Debito non più coperto"], tone(unpaid=2e6)["Debito non più coperto"]), (None, "bad"))
        self.assertEqual((tone(indirect=0.2)["Perdita al secondo giro"], tone(indirect=2e6)["Perdita al secondo giro"]), (None, "bad"))
