"""NA 1: names of issuers, look-through of a portfolio, overlap, candidates, news."""
import unittest

from xn import na1
from xn.na1 import Composition, Holding

L = {"AAPL": "HWUPKR0MPOU8FGXBT394", "MSFT": "INR2EJN1ERAN0W5ZP974", "GOOG": "5493006MHB84DD0ZWV18", "MRK": "4YV9Y5M8S0BRK1RP0397"}


def fund_a() -> Composition:
    """As the SEC gives it: LEI and CUSIP for every line, the two classes of Alphabet apart."""
    return Composition("AAA", "Fund A", "sec", "2026-09-30", holdings=[
        Holding("Apple Inc", 0.07, lei=L["AAPL"], cusip="037833100", isin="US0378331005", ticker="AAPL", country="US"),
        Holding("Microsoft Corp", 0.06, lei=L["MSFT"], cusip="594918104", ticker="MSFT", country="US"),
        Holding("Alphabet Inc Class A", 0.02, lei=L["GOOG"], cusip="02079K305", ticker="GOOGL", country="US"),
        Holding("Alphabet Inc Class C", 0.018, lei=L["GOOG"], cusip="02079K107", ticker="GOOG", country="US"),
        Holding("Merck & Co Inc", 0.01, lei=L["MRK"], cusip="58933Y105", ticker="MRK", country="US"),
        Holding("BlackRock Cash Funds Treasury", 0.005, equity=False),
        Holding("S&P500 EMINI FUT", 0.001, cusip="000000000", lei="N/A", equity=False),
    ])


def fund_b() -> Composition:
    """As the file of an issuer gives it: names in capitals, an ISIN at most."""
    return Composition("BBB", "Fund B", "file", "2026-12-19", holdings=[
        Holding("APPLE INC", 0.05, isin="US0378331005", country="US"),
        Holding("MICROSOFT CORP", 0.04, country="US"),
        Holding("ALPHABET INC-CL A", 0.014, country="US"),
        Holding("ALPHABET INC CLASS C", 0.012, country="US"),
        Holding("MERCK KGAA", 0.002, country="DE"),
        Holding("NESTLE SA-REG", 0.01, country="CH"),
        Holding("USD CASH", 0.003, equity=False),
    ])


def positions() -> list[dict]:
    return [
        {"symbol": "AAA", "kind": "etf", "value": 10000.0, "broker": "Uno"},
        {"symbol": "BBB", "kind": "etf", "value": 5000.0, "broker": "Due"},
        {"symbol": "AAPL", "kind": "stock", "value": 1000.0, "broker": "Uno"},
        {"symbol": "BTC", "kind": "crypto", "value": 2000.0, "broker": "Tre"},
        {"symbol": "CCC", "kind": "etf", "value": 1000.0, "broker": "Due"},
        {"symbol": "ENEL.MI", "kind": "stock", "value": None, "broker": "Uno"},
    ]


def look():
    return na1.look_through(positions(), {"AAA": fund_a(), "BBB": fund_b()})


class Names(unittest.TestCase):
    def test_the_company_behind_a_security(self):
        for raw, want in (("Alphabet Inc Class A", "ALPHABET"), ("ALPHABET INC-CL C", "ALPHABET"), ("Apple Inc.", "APPLE"),
                          ("PROCTER & GAMBLE CO/THE", "PROCTER GAMBLE"), ("Procter and Gamble Co", "PROCTER GAMBLE"),
                          ("AT&T INC", "AT&T"), ("S&P Global Inc", "S&P GLOBAL"), ("Coca-Cola Co/The", "COCA COLA"),
                          ("BERKSHIRE HATHAWAY INC-CL B", "BERKSHIRE HATHAWAY"), ("Visa Inc Class A Shares", "VISA"),
                          ("MASTERCARD INC - A", "MASTERCARD"), ("NOVO NORDISK A/S-B", "NOVO NORDISK"), ("NESTLE SA-REG", "NESTLE"),
                          ("McDonald's Corp", "MCDONALDS"), ("U.S. Bancorp", "US BANCORP"), ("The Home Depot, Inc.", "HOME DEPOT"),
                          ("Bank of New York Mellon Corp/The", "BANK OF NEW YORK MELLON"), ("3M Co", "3M"),
                          ("Costco Wholesale Corp", "COSTCO WHOLESALE"), ("TJX Companies Inc", "TJX"), ("", "")):
            self.assertEqual(na1.clean_name(raw), want, raw)

    def test_a_name_never_becomes_empty(self):
        self.assertEqual(na1.clean_name("Group Inc"), "GROUP")
        self.assertEqual(na1.clean_name("A"), "A")

    def test_the_name_on_the_page(self):
        for raw, want in (("PROCTER & GAMBLE CO/THE", "Procter & Gamble"), ("ALPHABET INC-CL A", "Alphabet"), ("AT&T INC", "AT&T"),
                          ("Apple Inc.", "Apple"), ("Meta Platforms Inc Class A", "Meta Platforms"), ("IBM CORP", "IBM"),
                          ("BANK OF NEW YORK MELLON CORP/THE", "Bank of New York Mellon"), ("3M CO", "3M"),
                          ("BANCA MONTE DEI PASCHI DI SIENA", "Banca Monte dei Paschi di Siena"), ("DI CORP", "DI"),
                          ("COCA-COLA CO/THE", "Coca-Cola"), ("Coca-Cola Co/The", "Coca-Cola"), ("T-MOBILE US INC", "T-Mobile US"),
                          ("BRISTOL-MYERS SQUIBB CO", "Bristol-Myers Squibb"), ("BERKSHIRE HATHAWAY INC-CL B", "Berkshire Hathaway"),
                          ("NOVO NORDISK A/S-B", "Novo Nordisk"), ("Take-Two Interactive Software Inc", "Take-Two Interactive Software")):
            self.assertEqual(na1.display_name(raw), want, raw)

    def test_codes_that_are_placeholders_are_not_identifiers(self):
        h = Holding("Some Future", 0.01, lei="N/A", cusip="000000000", isin="")
        self.assertEqual(h.identifiers(), [("N", "SOME FUTURE")])
        self.assertEqual(Holding("", 0.01).identifiers(), [])

    def test_homonyms_keep_the_country(self):
        us, de = Holding("Merck & Co Inc", 0.01, country="US"), Holding("MERCK KGAA", 0.01, country="DE")
        self.assertEqual(us.identifiers(), [("N", "MERCK|US")])
        self.assertEqual(de.identifiers(), [("N", "MERCK|DE")])


class Display(unittest.TestCase):
    def test_capitals_of_the_report_and_capitals_of_the_name(self):
        d = na1.display_name
        self.assertEqual(d("PROCTER & GAMBLE CO/THE"), "Procter & Gamble")
        self.assertEqual(d("ELI LILLY AND CO"), "Eli Lilly")                    # a short word is a name, not a code
        self.assertEqual((d("RIO TINTO PLC"), d("LAM RESEARCH CORP")), ("Rio Tinto", "Lam Research"))
        self.assertEqual((d("UBS GROUP AG"), d("IBM"), d("AT&T INC"), d("3M CO")), ("UBS", "IBM", "AT&T", "3M"))
        self.assertEqual((d("HSBC HOLDINGS PLC"), d("ASML HOLDING NV")), ("HSBC", "ASML"))  # no vowel; the list of acronyms
        self.assertEqual((d("ASML Holding NV"), d("Nvidia Corp")), ("ASML", "Nvidia"))      # as the report writes it


class Registry(unittest.TestCase):
    def test_same_issuer_across_sources(self):
        reg = na1.Issuers()
        a, b = fund_a(), fund_b()
        for c in (a, b):
            for h in c.holdings:
                if h.equity:
                    reg.add(h, h.weight)
        key = reg.key
        self.assertEqual(key(a.holdings[0]), key(b.holdings[0]))            # Apple: by ISIN and by name
        self.assertEqual(key(a.holdings[1]), key(b.holdings[1]))            # Microsoft: by name only
        self.assertEqual(len({key(a.holdings[2]), key(a.holdings[3]), key(b.holdings[2]), key(b.holdings[3])}), 1)   # Alphabet, four lines
        self.assertNotEqual(key(a.holdings[4]), key(b.holdings[4]))         # Merck of the United States, Merck of Germany
        self.assertEqual(reg.name(key(a.holdings[2])), "Alphabet")
        self.assertEqual(reg.ticker_list(key(b.holdings[2])), ["GOOGL", "GOOG"])
        self.assertEqual(reg.by_ticker()["MSFT"], key(b.holdings[1]))
        self.assertEqual(reg.by_name()["NESTLE"], key(b.holdings[5]))

    def test_same_name_and_different_lei_are_two_companies(self):
        reg = na1.Issuers()
        finland = Holding("Orion Oyj", 0.01, lei="74370029VAHCXDR7B745", isin="FI0009014377", country="FI")
        korea = Holding("Orion Corp", 0.01, lei="9884009DV2MZ6XVDM631", isin="KR7271560005", country="KR")
        korea_again = Holding("ORION CORP", 0.02, isin="KR7271560005", country="KR")        # no LEI: found by the ISIN
        by_name_only = Holding("Orion Corporation", 0.03)
        for h in (finland, korea, korea_again, by_name_only):
            reg.add(h, h.weight)
        self.assertNotEqual(reg.key(finland), reg.key(korea))
        self.assertEqual(reg.key(korea_again), reg.key(korea))
        self.assertEqual(reg.key(by_name_only), reg.key(finland))          # the name belongs to the first company that carried it
        self.assertEqual(reg.homonyms, {"ORION"})
        # the same company reported with and without the LEI, and the two classes of one LEI, are still one
        a = Holding("Alphabet Inc Class A", 0.02, lei=L["GOOG"], cusip="02079K305")
        c = Holding("Alphabet Inc Class C", 0.02, cusip="02079K107")
        reg.add(a)
        reg.add(c)
        self.assertEqual(reg.key(a), reg.key(c))
        # a security reported under two LEIs is one issuer, and its name does not split afterwards
        x = Holding("Twin Listed PLC", 0.01, lei="AAAAAAAAAAAAAAAAAAA1", isin="GB00B0000001")
        y = Holding("Twin Listed PLC", 0.01, lei="AAAAAAAAAAAAAAAAAAA2", isin="GB00B0000001")
        reg.add(x)
        reg.add(y)
        self.assertEqual(reg.key(x), reg.key(y))
        self.assertNotIn("TWIN LISTED", reg.homonyms)
        # a dual-listed company: two legal entities, two LEIs, two shares, one issuer
        plc = Holding("Rio Tinto PLC", 0.01, lei="213800YOEO5OQ72G2R82", isin="GB0007188757", country="GB")
        ltd = Holding("Rio Tinto Ltd", 0.01, lei="529900X2VMAQT2OBJB65", isin="AU000000RIO1", country="AU")
        reg.add(plc)
        reg.add(ltd)
        self.assertEqual(reg.key(plc), reg.key(ltd))
        self.assertNotIn("RIO TINTO", reg.homonyms)

    def test_identifiers_of_an_issuer_for_another_registry(self):
        reg = na1.Issuers()
        a = fund_a()
        for h in a.holdings + fund_b().holdings:
            if h.equity:
                reg.add(h, h.weight)
        m = reg.members()
        apple = reg.key(a.holdings[0])
        self.assertEqual(m[apple], ["L|" + L["AAPL"], "I|US0378331005", "C|037833100", "N|APPLE"])
        self.assertEqual(sorted(i for ids in m.values() for i in ids), sorted("|".join(i) for i in reg.parent))    # every identifier once
        self.assertEqual(reg.key_of(("C", "037833100")), apple)
        self.assertEqual(reg.key_of(("N", "MERCK|DE")), reg.key(fund_b().holdings[4]))
        self.assertIsNone(reg.key_of(("C", "999999999")))

    def test_weights_of_a_fund_by_issuer(self):
        reg = na1.Issuers()
        a = fund_a()
        for h in a.holdings:
            if h.equity:
                reg.add(h)
        w = na1.fund_weights(a, reg)
        self.assertEqual(len(w), 4)
        self.assertAlmostEqual(w[reg.key(a.holdings[2])], 0.038)
        self.assertAlmostEqual(sum(w.values()), 0.178)
        self.assertAlmostEqual(a.opened, 0.178)


class LookThrough(unittest.TestCase):
    def test_true_exposure(self):
        lk = look()
        self.assertEqual(lk["total"], 19000.0)
        by = {e["name"]: e for e in lk["issuers"]}
        apple = by["Apple"]
        self.assertAlmostEqual(apple["value"], 1000 + 700 + 250)
        self.assertAlmostEqual(apple["direct"], 1000)
        self.assertAlmostEqual(apple["indirect"], 950)
        self.assertAlmostEqual(apple["share"], 1950 / 19000)
        self.assertEqual([(p["symbol"], p["broker"], p["via"]) for p in apple["paths"]],
                         [("AAPL", "Uno", None), ("AAA", "Uno", "AAA"), ("BBB", "Due", "BBB")])
        self.assertAlmostEqual(by["Alphabet"]["value"], 380 + 130)
        self.assertAlmostEqual(by["Microsoft"]["value"], 600 + 200)
        self.assertEqual(lk["issuers"][0]["name"], "Apple")                 # largest first
        merck = sorted(e["value"] for e in lk["issuers"] if e["name"].startswith("Merck"))
        self.assertEqual([round(x, 6) for x in merck], [10.0, 100.0])

    def test_what_is_not_opened_is_shown(self):
        lk = look()
        un = {(u["symbol"], u["why"]): u["value"] for u in lk["unopened"]}
        self.assertAlmostEqual(un[("CCC", "senza composizione")], 1000)
        self.assertAlmostEqual(un[("AAA", "liquidità, derivati e titoli non abbinati")], 10000 * (1 - 0.178))
        self.assertAlmostEqual(un[("BBB", "liquidità, derivati e titoli non abbinati")], 5000 * (1 - 0.128))
        self.assertEqual([o["symbol"] for o in lk["other"]], ["BTC"])
        self.assertEqual([p["symbol"] for p in lk["unvalued"]], ["ENEL.MI"])
        parts = sum(e["value"] for e in lk["issuers"]) + sum(u["value"] for u in lk["unopened"]) + sum(o["value"] for o in lk["other"])
        self.assertAlmostEqual(parts, lk["total"])                          # every euro is somewhere, once
        self.assertAlmostEqual(lk["opened_share"], lk["equity"] / 19000)

    def test_a_share_held_directly_and_unknown_to_the_funds(self):
        lk = na1.look_through([{"symbol": "ENEL.MI", "kind": "stock", "value": 500.0, "broker": "Uno", "name": "Enel SpA"},
                               {"symbol": "AAA", "kind": "etf", "value": 500.0, "broker": "Uno"}], {"AAA": fund_a()})
        by = {e["name"]: e for e in lk["issuers"]}
        self.assertAlmostEqual(by["Enel"]["value"], 500)
        self.assertEqual(by["Enel"]["indirect"], 0)

    def test_empty_portfolio(self):
        lk = na1.look_through([], {})
        self.assertEqual((lk["total"], lk["issuers"], lk["opened_share"]), (0, [], 0.0))
        self.assertEqual(na1.alerts(lk, 0.05), [])

    def test_alerts(self):
        lk = look()
        got = na1.alerts(lk, 0.10)
        self.assertEqual([a["name"] for a in got], ["Apple"])
        self.assertTrue(got[0]["hidden"])                                   # 5.3% held directly, 10.3% in all
        self.assertEqual(got[0]["funds"], 2)
        self.assertEqual([a["hidden"] for a in na1.alerts(lk, 0.05)], [False])
        self.assertEqual(na1.alerts(lk, 0.5), [])


class Measures(unittest.TestCase):
    def test_effective_number(self):
        self.assertAlmostEqual(na1.effective_number([1, 1, 1, 1]), 4.0)
        self.assertAlmostEqual(na1.effective_number([3, 1]), 1 / (0.75 ** 2 + 0.25 ** 2))
        self.assertEqual(na1.effective_number([]), 0.0)
        self.assertEqual(na1.effective_number([0, -1]), 0.0)

    def test_overlap(self):
        self.assertAlmostEqual(na1.overlap({"a": 1, "b": 1}, {"a": 2, "b": 2}), 1.0)       # same weights, different size
        self.assertAlmostEqual(na1.overlap({"a": 1}, {"b": 1}), 0.0)
        self.assertAlmostEqual(na1.overlap({"a": 0.6, "b": 0.4}, {"a": 0.2, "c": 0.8}), 0.2)
        self.assertEqual(na1.overlap({}, {"a": 1}), 0.0)

    def test_candidate(self):
        lk = look()
        cand = Composition("DDD", "Fund D", "sec", "2026-09-30", holdings=[
            Holding("Apple Inc", 0.5, lei=L["AAPL"], country="US"), Holding("Toyota Motor Corp", 0.5, isin="JP3633400001", country="JP")])
        eff = na1.candidate_effect(lk, cand, 1000.0)
        self.assertEqual(eff["new_issuers"], 1)
        self.assertAlmostEqual(eff["new_weight"], 0.5)
        self.assertAlmostEqual(eff["top_after"]["share"], (1950 + 500) / 20000)
        self.assertEqual(eff["top_after"]["name"], "Apple")
        self.assertAlmostEqual(eff["top_before"], 1950 / 19000)
        equity = lk["equity"]
        self.assertAlmostEqual(eff["overlap"], min(0.5, 1950 / equity))     # Apple is the only common name
        before = [1950, 800, 510, 100, 10, 50]                              # Apple, Microsoft, Alphabet, the two Mercks, Nestle
        after = [2450, 800, 510, 100, 10, 50, 500]
        self.assertAlmostEqual(eff["effective_before"], sum(before) ** 2 / sum(x * x for x in before))
        self.assertAlmostEqual(eff["effective_after"], sum(after) ** 2 / sum(x * x for x in after))
        self.assertEqual([m["name"] for m in eff["moves"]], ["Apple", "Toyota Motor"])
        self.assertAlmostEqual(eff["moves"][1]["share_before"], 0.0)

    def test_news(self):
        lk = look()
        apple = next(e["key"] for e in lk["issuers"] if e["name"] == "Apple")
        t = na1.touched(lk, [apple, apple], ["btc"])
        self.assertAlmostEqual(t["value"], 1950 + 2000)
        self.assertAlmostEqual(t["share"], 3950 / 19000)
        self.assertAlmostEqual(t["direct"], 3000)
        self.assertEqual(t["names"], ["Apple", "BTC"])
        self.assertEqual(na1.touched(lk, ["N|NOBODY"])["share"], 0.0)

    def test_news_on_an_index_reaches_the_whole_fund_and_counts_every_euro_once(self):
        lk = look()
        apple = next(e["key"] for e in lk["issuers"] if e["name"] == "Apple")
        fund = na1.touched(lk, [], whole=[1])                    # the second position, fund BBB
        self.assertAlmostEqual(fund["value"], 5000.0)             # companies, cash and unmatched lines: the whole position
        both = na1.touched(lk, [apple], whole=[1])
        # Apple everywhere (1950) and the rest of fund BBB (5000 less the 250 of Apple already counted)
        self.assertAlmostEqual(both["value"], 1950 + 5000 - 250)
        self.assertEqual(both["names"], ["Apple"])
        gold = na1.look_through([{"symbol": "SGLD", "kind": "other", "value": 500.0, "tag": "gold"},
                                 {"symbol": "BTC", "kind": "crypto", "value": 500.0}], {})
        self.assertAlmostEqual(na1.touched(gold, [], ["GOLD"])["share"], 0.5)
        self.assertEqual(na1.touched(gold, [], ["SGLD"])["share"], 0.0)       # reached by what it holds, not by its code


class Refresh(unittest.TestCase):
    def comp(self) -> Composition:
        return Composition("AAA", "Fund A", "sec", "2026-09-30", holdings=[
            Holding("Apple Inc", 0.50, ticker="AAPL"), Holding("Nvidia Corp", 0.30, ticker="NVDA"),
            Holding("Nestle SA", 0.18, country="CH"), Holding("Cash", 0.02, equity=False)])

    def test_every_share_moves_with_its_price_and_the_rest_with_what_is_left(self):
        c, note = na1.refresh_weights(self.comp(), {"AAPL": 0.10, "NVDA": 0.50, "XXX": 9.0}, 0.21)
        # priced part: 0.50 * 1.10 + 0.30 * 1.50 = 1.00; the fund is worth 1.21: the other 0.20 is now 0.21 (+5%)
        self.assertAlmostEqual(note["priced"], 0.80)
        self.assertAlmostEqual(note["rebuilt"], 0.25)
        self.assertAlmostEqual(note["rest_return"], 0.05)
        self.assertAlmostEqual(note["gap"], 0.21 - 0.25)
        w = [h.weight for h in c.holdings]
        self.assertAlmostEqual(w[0], 0.55 / 1.21)
        self.assertAlmostEqual(w[1], 0.45 / 1.21)
        self.assertAlmostEqual(w[2], 0.18 * 1.05 / 1.21)
        self.assertAlmostEqual(sum(w), 1.0)
        self.assertEqual((c.as_of, c.source, c.holdings[3].equity), ("2026-09-30", "sec", False))
        self.assertAlmostEqual(self.comp().holdings[0].weight, 0.50)             # the report itself is not touched

    def test_without_the_return_of_the_fund_the_rest_moves_like_the_priced_part(self):
        c, note = na1.refresh_weights(self.comp(), {"AAPL": 0.10, "NVDA": 0.50}, None)
        self.assertIsNone(note["gap"])
        self.assertAlmostEqual(note["rest_return"], 0.25)
        self.assertAlmostEqual(sum(h.weight for h in c.holdings), 1.0)
        self.assertAlmostEqual(c.holdings[2].weight, 0.18)                        # moved like the average: same weight as before

    def test_no_prices_no_change_and_absurd_returns_are_ignored(self):
        c, note = na1.refresh_weights(self.comp(), {}, None)
        self.assertEqual([h.weight for h in c.holdings], [0.50, 0.30, 0.18, 0.02])
        self.assertEqual((note["priced"], note["rebuilt"]), (0, None))
        c, note = na1.refresh_weights(self.comp(), {"AAPL": 25.0, "NVDA": -0.99}, None)
        self.assertEqual(note["priced"], 0)

    def test_a_fund_almost_all_priced_leaves_the_rest_where_it_was(self):
        comp = Composition("AAA", holdings=[Holding("Apple Inc", 0.99, ticker="AAPL"), Holding("Cash", 0.01, equity=False)])
        c, note = na1.refresh_weights(comp, {"AAPL": 0.10}, 0.05)                 # a gap the cash cannot explain
        self.assertEqual(note["rest_return"], 0.0)
        self.assertAlmostEqual(note["gap"], 0.05 - 0.10)


class Written(unittest.TestCase):
    """Numbers of a sentence that must add up as they are written."""

    def test_two_parts_add_up_to_the_total_as_written(self):
        from xn.na1_pages import two_parts
        from xn.util import num_of
        self.assertEqual(two_parts(0.1054, 0.0536, 0.0518), ("5,3%", "5,2%"))        # 10,5: not 5,4 and 5,2
        self.assertEqual(two_parts(0.086, 0.036, 0.050), ("3,6%", "5,0%"))
        self.assertEqual(two_parts(0.2, 0.2, 0.0), ("20,0%", "0,0%"))
        self.assertEqual(two_parts(0.3333, 0.1111, 0.2222), ("11,1%", "22,2%"))
        self.assertEqual(two_parts(0.1046, 0.0524, 0.0522), ("5,3%", "5,2%"))        # 10,5 again: the part nearer to the next tenth goes up
        for total, a in ((0.1054, 0.0536), (0.0999, 0.04995), (0.25, 0.125), (0.07777, 0.00001), (0.5, 0.25001)):
            x, y = two_parts(total, a, total - a)
            self.assertAlmostEqual(num_of(x[:-1]) + num_of(y[:-1]), float(f"{100 * total:.1f}"), places=6, msg=(total, a))


if __name__ == "__main__":
    unittest.main()
