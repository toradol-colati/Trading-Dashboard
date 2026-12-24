"""Company names in titles: what is found alone, what needs a word about companies, what is left out."""
import unittest

from xn import names

COMPANIES = {
    "linde": "Linde PLC", "union": "Union Pacific Corp", "booking": "Booking Holdings Inc", "target": "Target Corp",
    "williams": "Williams Cos Inc/The", "siemens": "Siemens AG", "siemens_energy": "Siemens Energy AG", "kla": "KLA Corp",
    "3m": "3M Co", "lowes": "Lowe's Cos Inc", "marsh": "Marsh & McLennan Cos Inc", "dow": "Dow Inc", "storage": "Public Storage",
    "novartis": "NOVARTIS AG-REG", "bny": "Bank of New York Mellon Corp/The", "astra": "AstraZeneca PLC", "hsbc": "HSBC Holdings PLC",
    "now": "NOW Inc", "toyota": "Toyota Motor Corp", "marriott": "Marriott International Inc/MD", "sherwin": "Sherwin-Williams Co/The",
    "c_brands": "Constellation Brands Inc", "c_energy": "Constellation Energy Corp", "boston": "Boston Scientific Corp",
}


class Names(unittest.TestCase):
    def setUp(self):
        self.m = names.Matcher(COMPANIES)

    def test_forms(self):
        self.assertEqual(names.long_form("Booking Holdings Inc"), "Booking Holdings")
        self.assertEqual(names.long_form("Home Depot Inc/The"), "Home Depot")
        self.assertEqual(names.long_form("NOVARTIS AG-REG"), "NOVARTIS AG-REG")           # joined words are left as they are
        self.assertEqual(dict(names.phrases("Booking Holdings Inc")), {("booking", "holdings"): "free", ("booking",): "context"})
        self.assertEqual(dict(names.phrases("Linde PLC")), {("linde",): "free"})
        self.assertEqual(dict(names.phrases("KLA Corp")), {("kla",): "caps"})
        self.assertEqual(dict(names.phrases("3M Co")), {("3m",): "context"})
        self.assertEqual(dict(names.phrases("Public Storage")), {("public", "storage"): "context"})
        self.assertEqual(dict(names.phrases("NOW Inc")), {("now",): "context"})

    def test_found_alone(self):
        for title, want in (("Linde wins hydrogen contract in Texas", ["linde"]),
                            ("Why Linde's margins keep growing", ["linde"]),
                            ("Union Pacific and Norfolk Southern talk merger", ["union"]),
                            ("UNION PACIFIC TO CUT JOBS", ["union"]),
                            ("Booking Holdings beats estimates", ["booking"]),
                            ("FDA approves AstraZeneca drug; Novartis follows", ["astra", "novartis"]),
                            ("KLA and HSBC lead gainers", ["kla", "hsbc"]),
                            ("Lowe's cuts outlook as Marsh & McLennan grows", ["lowes", "marsh"]),
                            ("Bank of New York Mellon names new chief", ["bny"]),
                            ("Linde, Linde and again Linde", ["linde"])):
            self.assertEqual(self.m.find(title), want, title)

    def test_only_with_a_word_about_companies(self):
        for title, want in (("Analysts lift price Target for Nvidia", []), ("Target shares fall after earnings", ["target"]),
                            ("Target's CEO steps down", ["target"]), ("Fed's Williams sees rates on hold", []),
                            ("Williams stock jumps on pipeline deal", ["williams"]), ("Williams Cos. jumps on pipeline deal", ["williams"]),
                            ("Dow falls 300 points", []), ("3 Dow Stocks to Buy", []), ("Dow Inc cuts dividend", ["dow"]), ("Startup raises $3M seed round", []), ("3M shares slide", ["3m"]),
                            ("City rules on public storage of chemicals", []), ("Public Storage earnings top views", ["storage"]),
                            ("Booking a flight got pricier", []), ("What to buy NOW", []), ("NOW Inc. reports quarter", ["now"])):
            self.assertEqual(self.m.find(title), want, title)

    def test_small_letters_and_longer_names(self):
        self.assertEqual(self.m.find("the union pacific coast highway reopens"), [])
        self.assertEqual(self.m.find("Why kla matters"), [])                               # an acronym only in capitals
        self.assertEqual(self.m.find("Siemens Energy shares plunge on wind turbine woes"), ["siemens_energy"])
        self.assertEqual(self.m.find("Siemens to buy software firm"), ["siemens"])
        self.assertEqual(self.m.find(""), [])
        self.assertEqual(self.m.find(None), [])

    def test_titles_in_capitals_and_common_phrases(self):
        m = names.Matcher({"barclays": "Barclays PLC", "best": "Best Buy Co Inc", "block": "Block Inc", "kla": "KLA Corp"})
        self.assertEqual(m.find("OSSIAM SHILLER BARCLAYS CAPE US SECTOR VALUE TR - Ossiam"), [])   # the name of an index
        self.assertEqual(m.find("BARCLAYS SHARES FALL"), ["barclays"])
        self.assertEqual(m.find("Barclays Gamesa wins order"), [])                         # the first word of another name
        self.assertEqual(m.find("Barclays, Gamesa win orders"), ["barclays"])
        self.assertEqual(m.find("Barclays Sees Oil Rally"), ["barclays"])
        self.assertEqual(m.find("Barclays to cut jobs"), ["barclays"])
        self.assertEqual(m.find("Which Is the Best Buy Now?"), [])
        self.assertEqual(m.find("Best Buy shares slide"), ["best"])
        self.assertEqual(m.find("Regulators May Block Deal With Rival"), [])
        self.assertEqual(m.find("Block stock jumps"), ["block"])

    def test_the_name_proper_alone(self):
        self.assertEqual(dict(names.phrases("Toyota Motor Corp")), {("toyota", "motor"): "free", ("toyota",): "free"})
        self.assertEqual(self.m.find("Toyota recalls a million cars"), ["toyota"])
        self.assertEqual(self.m.find("Marriott International lifts forecast; Marriott's CEO upbeat"), ["marriott"])
        self.assertEqual(self.m.find("Marriott Vacations slumps"), [])                    # another company: the first word is not enough
        self.assertEqual(self.m.find("Sherwin-Williams raises prices"), ["sherwin"])
        self.assertEqual(self.m.find("Boston mayor unveils budget"), [])                  # Boston Scientific is not Boston
        self.assertEqual(self.m.find("Boston Scientific wins approval"), ["boston"])
        # two companies with the same first word: only the full name tells them apart
        self.assertEqual(self.m.find("Constellation hits record"), [])
        self.assertEqual(self.m.find("Constellation Energy hits record"), ["c_energy"])

    def test_the_rest_of_another_name(self):
        m = names.Matcher({"tencent": "Tencent Holdings Ltd", "tme": "Tencent Music Entertainment Group",
                           "samsung": "Samsung Electronics Co Ltd", "sdi": "Samsung SDI Co Ltd", "block": "Block Inc",
                           "hrb": "H&R Block Inc", "siemens": "Siemens AG", "motorola": "Motorola Solutions Inc"})
        self.assertEqual(m.find("Tencent, Alibaba spared from blacklist"), ["tencent"])
        self.assertEqual(m.find("Movers: Tencent Music Enter Gr (NYSE:TME)"), [])          # the other company, abbreviated
        self.assertEqual(m.find("Tencent Music Entertainment Group reports"), ["tme"])
        self.assertEqual(m.find("Samsung SDI shares fall"), ["sdi"])
        self.assertEqual(m.find("Samsung OLED panels for the new phone"), ["samsung"])     # capitals alone say nothing
        self.assertEqual(m.find("Top players: H&R Block, Inc., PayPal"), ["hrb"])
        self.assertEqual(m.find("Block, Inc. buys Tidal"), ["block"])
        self.assertEqual(m.find("Key players: Honeywell, Siemens Ag, ABB"), ["siemens"])   # a legal form after the name
        self.assertEqual(m.find("Apple, Motorola may enter foldable market"), [])          # the phones are of another company
        self.assertEqual(m.find("Motorola Solutions wins contract"), ["motorola"])

    def test_a_short_name_shared_by_two_goes_to_the_much_larger(self):
        pair = {"motor": "Toyota Motor Corp", "industries": "Toyota Industries Corp"}
        title = "Toyota recalls a million cars"
        self.assertEqual(names.Matcher(pair).find(title), [])
        self.assertEqual(names.Matcher(pair, {"motor": 9.0, "industries": 1.0}).find(title), ["motor"])
        self.assertEqual(names.Matcher(pair, {"motor": 3.0, "industries": 1.0}).find(title), [])
        self.assertEqual(names.Matcher(pair, {"motor": 0.0, "industries": 0.0}).find(title), [])
        self.assertEqual(names.Matcher(pair, {"motor": 9.0}).find(title), ["motor"])            # the other is not in any fund
        self.assertEqual(names.Matcher(pair, {"motor": 9.0, "industries": 1.0}).find("Toyota Industries shares jump"), ["industries"])
        # a company that owns the word as its whole name keeps it, whatever the sizes
        m = names.Matcher({"siemens": "Siemens AG", "energy": "Siemens Energy AG"}, {"siemens": 1.0, "energy": 50.0})
        self.assertEqual(m.find("Siemens to buy software firm"), ["siemens"])

    def test_tickers_exchanges_verbs_and_places(self):
        m = names.Matcher({"idex": "IDEX Corp", "asx": "ASX Ltd", "ubs": "UBS Group AG", "gms": "GMS Inc", "post": "Post Holdings Inc",
                           "sia": "Singapore Airlines Ltd", "powell": "Powell Industries Inc", "bancorp": "The Bancorp Inc",
                           "hood": "Robinhood Markets Inc"})
        self.assertEqual(m.find("Ideanomics, Inc. (NASDAQ:IDEX) Expected to Earn"), [])          # the ticker of another company
        self.assertEqual(m.find("IDEX to buy a pump maker"), ["idex"])
        self.assertEqual(m.find("NOVONIX Limited (ASX:NVX) Commences Trading"), [])              # an exchange
        self.assertEqual(m.find("ASX Ltd names new chief"), ["asx"])
        self.assertEqual(m.find("UBS: oil will reach $100"), ["ubs"])
        self.assertEqual(m.find("Bank stocks today $UBS $CS"), [])
        self.assertEqual(m.find("Better Batteries Are the Key to Ford and GM\u2019s EV Future"), [])
        self.assertEqual(m.find("Incyte Expected to Post Earnings of $0.50 Per Share"), [])
        self.assertEqual(m.find("Post Holdings lifts outlook; Post shares gain"), ["post"])
        self.assertEqual(m.find("Singapore fuel oil inventories rebound"), [])
        self.assertEqual(m.find("Singapore Airlines orders 20 jets"), ["sia"])
        self.assertEqual(m.find("Gold gains before Powell testimony"), [])
        self.assertEqual(m.find("Powell Industries wins order"), ["powell"])
        self.assertEqual(m.find("Zions Bancorp falls 5%"), [])                                    # a word that closes many names
        self.assertEqual(m.find("Robinhood adds crypto transfers"), ["hood"])

    def test_a_sentence_of_a_report(self):
        m = names.Matcher({"aapl": ["Apple Inc", "APPLE"], "tgt": "Target Corp", "amzn": ["Amazon.com Inc", "Amazon", "Amazon Web Services", "AWS"],
                           "wmb": "Williams Cos Inc/The", "tsm": ["Taiwan Semiconductor Manufacturing Co Ltd", "TSMC"]})
        text = "Sales to Apple and Target accounted for 31% of revenue; we host our platform on Amazon Web Services and buy wafers from TSMC."
        self.assertEqual(m.find(text), ["amzn"])                                                # as a title: only the name that is safe
        found = m.locate(text, prose=True)
        self.assertEqual([k for k, _, _ in found], ["aapl", "tgt", "amzn", "tsm"])
        self.assertEqual([text[a:b] for _, a, b in found], ["Apple", "Target", "Amazon Web Services", "TSMC"])
        self.assertEqual(m.locate("Target markets include retailers; Mr. Williams joined the board.", prose=True), [])   # first word; a surname
        self.assertEqual([k for k, _, _ in m.locate("We use AWS and the cloud of Amazon.", prose=True)], ["amzn", "amzn"])

    def test_affiliates_that_no_fund_holds(self):
        m = names.Matcher({"tcehy": "Tencent Holdings Ltd", "sams": "Samsung Electronics Co Ltd", "tm": "Toyota Motor Corp"})
        self.assertEqual(m.find("Tencent Music Entertainment Group tops revenue estimates"), [])
        self.assertEqual(m.find("Samsung SDI, Stellantis agree battery deal"), [])
        self.assertEqual(m.find("Toyota Industries shares jump on buyout"), [])
        self.assertEqual(m.find("Tencent and Samsung shares rise as Toyota recalls hybrids"), ["tcehy", "sams", "tm"])
        own = names.Matcher({"tme": "Tencent Music Entertainment Group ADR", "tcehy": "Tencent Holdings Ltd"})
        self.assertEqual(own.find("Tencent Music Entertainment Group tops revenue estimates"), ["tme"])

    def test_names_that_are_phrases_of_the_language(self):
        m = names.Matcher({"reg": "Renewable Energy Group Inc", "smart": "SMART Global Holdings Inc", "newgold": "New Gold Inc",
                           "ess": "Extra Space Storage Inc", "jnj": "Johnson & Johnson", "ko": "Coca-Cola Co/The"})
        self.assertEqual(m.find("Big Tech Is Spending Billions On Renewable Energy"), [])
        self.assertEqual(m.find("Chevron to buy Renewable Energy Group"), ["reg"])
        self.assertEqual(m.find("Vendors: RF-SMART, Global Cash Card, Skyward"), [])                # two names of a list
        self.assertEqual(m.find("SMART Global Holdings beats estimates"), ["smart"])
        self.assertEqual(m.find("Erdene Announces New Gold Discovery"), [])
        self.assertEqual(m.find("New Gold shares jump on output"), ["newgold"])
        self.assertEqual(m.find("Extra Space Storage to buy a rival"), ["ess"])
        self.assertEqual(m.find("Johnson & Johnson and Coca-Cola raise dividends"), ["jnj", "ko"])
        for hyphen in ("\u2010", "\u2011"):                # the two typographic hyphens are read as the plain one
            self.assertEqual(m.find(f"Coca{hyphen}Cola raises prices again"), ["ko"])
        self.assertEqual(names.Matcher({"ko": "Coca\u2011Cola Co"}).find("Coca-Cola raises prices again"), ["ko"])
        m = names.Matcher({"use": "US Energy Corp", "grc": "Gold Resource Corp", "lly": "ELI LILLY AND CO"})
        self.assertEqual(m.find("Shares fall after the US Energy Department cancels the talks"), [])
        self.assertEqual(m.find("Miner Files Report on its Updated Gold Resource Estimate"), [])
        self.assertEqual(m.find("Gold Resource Corporation Declares Monthly Dividend"), ["grc"])
        self.assertEqual(m.find("Eli Lilly to buy a biotech for $2 billion"), ["lly"])                # no "and" left at the end

    def test_small_companies_only_by_their_full_name(self):
        companies = {"etsy": "Etsy Inc", "linde": "Linde PLC", "union": "Union Pacific Corp", "target": "Target Corp"}
        m = names.Matcher(companies, short={"linde"})
        self.assertEqual(m.find("Linde and Etsy lead gainers"), ["linde"])
        self.assertEqual(m.find("Union Pacific and Target shares fall"), ["union"])
        self.assertTrue(m.recognisable("union"))
        self.assertFalse(m.recognisable("etsy"))
        # a small company does not take a name away from a large one
        pair = {"de": "Siemens AG", "in": "Siemens Ltd"}
        self.assertEqual(names.Matcher(pair).find("Siemens to buy software firm"), [])
        self.assertEqual(names.Matcher(pair, short={"de"}).find("Siemens to buy software firm"), ["de"])
        self.assertEqual(names.Matcher(pair, size={"de": 12.0, "in": 1.0}).find("Siemens to buy software firm"), ["de"])
        self.assertEqual(names.Matcher(pair, size={"de": 2.0, "in": 1.0}).find("Siemens to buy software firm"), [])

    def test_which_companies_can_be_found_alone(self):
        self.assertTrue(self.m.recognisable("linde"))
        self.assertTrue(self.m.recognisable("booking"))        # through "Booking Holdings"
        self.assertFalse(self.m.recognisable("target"))
        self.assertFalse(self.m.recognisable("3m"))


if __name__ == "__main__":
    unittest.main()
