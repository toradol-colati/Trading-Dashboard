"""NA 2: the rules that read customers, suppliers and competitors in the sentences of an annual report.

The sentences are written for the tests on the model of the ones met while the rules were developed on the
reports of 2020 (docs/na2.md): each case is a way of writing that the rules read well or a trap they fell into.
"""
import csv
import unittest

from xn import funds, na2, names
from xn.na1 import clean_name

COMPANIES = {
    "AAPL": ["Apple Inc"], "AMZN": ["Amazon.com Inc", "Amazon", "Amazon Web Services", "AWS"], "GOOGL": ["Alphabet Inc", "Google", "Google Cloud"],
    "MSFT": ["Microsoft Corp", "Microsoft Azure"], "WMT": ["Walmart Inc", "Wal-Mart"], "TGT": ["Target Corp"], "KR": ["Kroger Co"],
    "COST": ["Costco Wholesale Corp", "Costco"], "PEP": ["PepsiCo Inc"], "TSM": ["Taiwan Semiconductor Manufacturing Co Ltd", "TSMC"],
    "SSNLF": ["Samsung Electronics Co Ltd", "Samsung"], "SONY": ["Sony Group Corp", "Sony"], "INTC": ["Intel Corp"],
    "AMD": ["Advanced Micro Devices Inc", "AMD"], "AVGO": ["Broadcom Inc"], "CSCO": ["Cisco Systems Inc", "Cisco"],
    "V": ["Visa Inc"], "MA": ["Mastercard Inc", "MasterCard"], "AXP": ["American Express Co"], "BA": ["Boeing Co"], "AIR": ["Airbus SE"],
    "GM": ["General Motors Co", "GM"], "F": ["Ford Motor Co", "Ford"], "TM": ["Toyota Motor Corp", "Toyota"], "PCAR": ["PACCAR Inc"],
    "UNP": ["Union Pacific Corp", "Union Pacific Railroad"], "UPS": ["United Parcel Service Inc", "UPS"], "IBM": ["International Business Machines Corp", "IBM"],
    "PFE": ["Pfizer Inc"], "SNY": ["Sanofi"], "GILD": ["Gilead Sciences Inc", "Gilead"], "BLK": ["BlackRock Inc"], "VOW": ["Volkswagen AG", "Volkswagen"],
    "ABT": ["Abbott Laboratories", "Abbott"], "CAH": ["Cardinal Health Inc"], "META": ["Meta Platforms Inc", "Facebook"], "NVDA": ["NVIDIA Corp", "Nvidia"],
    "MSTR": ["Strategy Inc", "MicroStrategy"], "DAL": ["Delta Air Lines Inc"], "ADBE": ["Adobe Inc"], "UNH": ["UnitedHealth Group Inc", "UnitedHealthcare"],
}
MATCHER = names.Matcher(COMPANIES)


def found(sentence: str, source: str = "XYZ", **more) -> list[tuple[str, str]]:
    return sorted((link.target, link.kind) for link in na2.links_in(sentence, source, MATCHER, **more))


class Sentences(unittest.TestCase):
    def test_a_full_stop_after_an_abbreviation_does_not_end_the_sentence(self):
        text = "Sales to Walmart Inc. and its affiliates were 15% of net sales. The U.S. market grew. See No. 5 below.\n\nA new paragraph."
        self.assertEqual(na2.sentences(text), ["Sales to Walmart Inc. and its affiliates were 15% of net sales.", "The U.S. market grew.",
                                               "See No. 5 below.", "A new paragraph."])

    def test_the_lines_of_a_paragraph_are_joined_and_empty_text_gives_nothing(self):
        self.assertEqual(na2.sentences("We rely on\nTSMC for wafers."), ["We rely on TSMC for wafers."])
        self.assertEqual(na2.sentences(""), [])
        self.assertEqual(na2.sentences(None), [])


class Customers(unittest.TestCase):
    def test_sales_to(self):
        self.assertEqual(found("Sales to Walmart Inc. and its affiliates represent approximately 15% of our total sales."), [("WMT", "customer")])
        self.assertEqual(found("Net sales to the Company's largest customer, Walmart Inc. and its affiliates, were 25% of net sales."),
                         [("WMT", "customer")])

    def test_a_list_opened_by_the_noun(self):
        self.assertEqual(found("Our top customers include, among others, Sony, Microsoft and Costco."),
                         [("COST", "customer"), ("MSFT", "customer"), ("SONY", "customer")])
        self.assertEqual(found("The principal customers of our heavy-duty truck engines include truck makers such as PACCAR Inc. and Navistar."),
                         [("PCAR", "customer")])
        self.assertEqual(found("Many of our retail customers, including Walmart and Target, reduced their orders."),
                         [("TGT", "customer"), ("WMT", "customer")])

    def test_the_words_after_the_name(self):
        self.assertEqual(found("Costco and Walmart are significant customers, representing approximately 23% of annual revenue."),
                         [("COST", "customer"), ("WMT", "customer")])
        self.assertEqual(found("Walmart Inc. accounted for 18.7% of our consolidated sales."), [("WMT", "customer")])
        self.assertEqual(found("Along the same lines, Amazon, one of our largest retail customers, closed six warehouses."), [("AMZN", "customer")])
        self.assertEqual(found("In 2020, Apple, Samsung and Sony accounted for approximately 31%, 22% and 15% of our total revenues, respectively."),
                         [("AAPL", "customer"), ("SONY", "customer"), ("SSNLF", "customer")])

    def test_a_noun_closed_by_a_comma_opens_only_the_list_right_after_it(self):
        self.assertEqual(found("Our largest customers, Walmart and Target, accounted for 31% and 22% of net sales."),
                         [("TGT", "customer"), ("WMT", "customer")])
        self.assertEqual(found("Push notifications matter more and more to our customers, as both Apple and Google manage power more strictly."), [])
        self.assertEqual(found("We rely on Amazon Web Services to deliver our platform to our customers, and any disruption in service from "
                               "Amazon Web Services would harm our business."), [("AMZN", "supplier")])

    def test_we_sell_to(self):
        self.assertEqual(found("We sell our engines to makers of farm equipment, including Kubota and Toyota."), [("TM", "customer")])
        self.assertEqual(found("We have been an engine supplier to PACCAR for 76 years."), [("PCAR", "customer")])
        self.assertEqual(found("We are entitled to receive royalty revenue from Pfizer on the sales of the product."), [("PFE", "customer")])

    def test_who_depends_on_a_company_for_its_revenue_sells_to_it(self):
        self.assertEqual(found("If we become too dependent on Volkswagen for our revenue, our business could be harmed."), [("VOW", "customer")])
        self.assertEqual(found("Our revenues are substantially dependent on Boeing and Airbus."), [("AIR", "customer"), ("BA", "customer")])

    def test_what_is_sold_is_not_who_buys(self):
        # a dealer of those brands: they are its suppliers, and the sentence does not say it
        self.assertEqual(found("The group derives a significant portion of its revenue from the Toyota/Lexus, General Motors and Ford/Lincoln brands."), [])
        self.assertEqual(found("When buying a phone, our customers have options among the latest in Apple, Samsung and other smartphones."), [])
        self.assertEqual(found("To meet these customer requirements, the industry uses servers from IBM."), [])

    def test_a_channel_is_not_a_customer(self):
        self.assertEqual(found("We market and sell these scanners through distributors and directly to end users via Amazon."), [])
        self.assertEqual(found("We provide health cover to our staff through a network of carriers including UnitedHealthcare."), [])
        self.assertEqual(found("Our customers may also reach us through social media websites, including Facebook."), [])

    def test_a_noun_that_is_not_the_subject_of_the_verb_after_it(self):
        self.assertEqual(found("Debit cards issued to our customers are part of global payment networks (such as Visa)."), [])
        self.assertEqual(found("Our customers are large retailers (such as Walmart)."), [("WMT", "customer")])

    def test_a_to_that_belongs_to_the_word_before_it(self):
        self.assertEqual(found("We provide over 100 connectors to enterprise applications such as IBM and Cisco."), [])
        self.assertEqual(found("We provide services related to Microsoft products."), [])
        self.assertEqual(found("We provide access to our platform to retailers such as Walmart."), [("WMT", "customer")])

    def test_the_sale_of_a_business_is_not_a_customer(self):
        self.assertEqual(found("Following our 2017 sale to Cardinal Health of all the assets of that business, we have no such revenue."), [])
        self.assertEqual(found("In April 2018, we sold our research programme to Gilead."), [])


class Suppliers(unittest.TestCase):
    def test_rely_and_depend(self):
        self.assertEqual(found("We rely on Taiwan Semiconductor Manufacturing Company Limited to manufacture substantially all of our wafers."),
                         [("TSM", "supplier")])
        self.assertEqual(found("We rely on Google Cloud and Amazon Web Services, or AWS, for the vast majority of our computing."),
                         [("AMZN", "supplier"), ("GOOGL", "supplier")])
        self.assertEqual(found("We depend in part on Microsoft to design its operating system to run on our products."), [("MSFT", "supplier")])
        self.assertEqual(found("Our platform relies on third parties maintaining open marketplaces, including the Apple App Store and Google Play."),
                         [("AAPL", "supplier"), ("GOOGL", "supplier")])
        self.assertEqual(found("We are dependent upon Intel and AMD as suppliers of processors and Microsoft for various software products."),
                         [("AMD", "supplier"), ("INTC", "supplier"), ("MSFT", "supplier")])

    def test_the_subject_must_be_who_writes(self):
        self.assertEqual(found("Each research term is dependent on the timing of Gilead exercising its options."), [])
        self.assertEqual(found("The venture was dependent upon us or Intel for additional cash."), [])
        self.assertEqual(found("Consumers purchase our products from retailers such as Walmart."), [])

    def test_purchases(self):
        self.assertEqual(found("We purchase substantially all of our wafers from TSMC."), [("TSM", "supplier")])
        self.assertEqual(found("The Company sources branded and generic drugs from Cardinal Health."), [("CAH", "supplier")])
        self.assertEqual(found("We have licensed our core intellectual property from Pfizer."), [("PFE", "supplier")])

    def test_what_was_done_once_or_is_not_done_is_not_a_link_of_today(self):
        self.assertEqual(found("We rely on collaborators, such as Pfizer, to develop our product candidates."), [("PFE", "supplier")])
        self.assertEqual(found("We have previously relied on collaborators, such as Pfizer, to develop our product candidates."), [])
        self.assertEqual(found("We do not depend on Intel for any component."), [])
        self.assertEqual(found("We no longer purchase wafers from TSMC."), [])

    def test_the_source_of_a_figure_is_not_a_supplier(self):
        self.assertEqual(found("Traffic on the internet keeps growing, as shown in the graph below (sourced from Cisco in 2019)."), [])
        self.assertEqual(found("Routers sourced from Cisco are installed in each of our data centres."), [("CSCO", "supplier")])
        self.assertEqual(found("The segment holds run-off insurance business initially sourced from Cisco."), [])

    def test_made_or_hosted_by(self):
        self.assertEqual(found("Our products are manufactured by Samsung and our platform is hosted by Amazon Web Services."),
                         [("AMZN", "supplier"), ("SSNLF", "supplier")])
        # the products of others
        self.assertEqual(found("Alternative devices include sensors manufactured by Abbott."), [])
        self.assertEqual(found("Products for that console are required to be manufactured by Sony approved manufacturers."), [])

    def test_a_list_of_suppliers(self):
        self.assertEqual(found("In fiscal 2020 our 20 largest suppliers accounted for 79% of the merchandise we purchased, with five suppliers - Apple, "
                               "Samsung, Hewlett-Packard, Sony and LG - representing 56%."),
                         [("AAPL", "supplier"), ("SONY", "supplier"), ("SSNLF", "supplier")])
        self.assertEqual(found("We also depend upon our key suppliers, including our merchant silicon vendors such as Broadcom and Intel."),
                         [("AVGO", "supplier"), ("INTC", "supplier")])
        self.assertEqual(found("The suppliers of those components include makers of processors such as Intel and of memory such as Samsung."),
                         [("INTC", "supplier"), ("SSNLF", "supplier")])

    def test_the_words_after_the_name(self):
        self.assertEqual(found("TSMC manufactures substantially all of our wafers, and Samsung supplies memory to us."),
                         [("SSNLF", "supplier"), ("TSM", "supplier")])
        self.assertEqual(found("We have integrations with Stripe, Twilio, third-party offerings such as Google Maps and AWS, and a variety of other vendors."),
                         [("AMZN", "supplier"), ("GOOGL", "supplier")])
        self.assertEqual(found("IBM provides us with mainframe support and Microsoft provides us with information technology services."),
                         [("IBM", "supplier"), ("MSFT", "supplier")])
        # information is not a supply
        self.assertEqual(found("Cisco provides us with updated annual cost estimates for the site."), [])
        # the subject of "provide" is the partnerships, not the companies
        self.assertEqual(found("Our collaboration with Pfizer provides us with access to many potential combination drugs."), [])
        self.assertEqual(found("Our results depend in part on our ability to execute on existing collaborations, including those with Pfizer and Sanofi."), [])
        self.assertEqual(found("Our agreement with Walmart, our largest customer, expires in 2022."), [("WMT", "customer")])
        self.assertEqual(found("Our partnerships, including with Pfizer, Sanofi and Gilead, provide us with the ability to move faster."), [])

    def test_a_supplier_named_alone_is_ours_when_the_sentence_speaks_of_us(self):
        self.assertEqual(found("Our physical infrastructure is built on products from the vendor Cisco."), [("CSCO", "supplier")])
        self.assertEqual(found("Presently, the market is dominated by one supplier, Cisco, which offers a broader range of products than we do."), [])
        self.assertEqual(found("In that market the supplier Cisco offers a broader range of products than we do."), [])

    def test_the_vendors_of_a_market_are_not_ours(self):
        self.assertEqual(found("Our marketing staff regularly meets with other key industry suppliers such as Intel and AMD."), [])
        self.assertEqual(found("Only two vendors have instruments approved for sale in the United States - Abbott and Ortho."), [])
        self.assertEqual(found("Our sales force leverages our relationships with technology vendors such as IBM and Cisco."), [])
        self.assertEqual(found("Customers may also reach our products through certain cloud providers such as Amazon Web Services and Microsoft Azure."), [])


class Competitors(unittest.TestCase):
    def test_lists(self):
        self.assertEqual(found("Our primary competitors are Lenovo Group Limited, Dell Inc., Apple Inc., Microsoft Corporation, and Samsung Electronics Co., Ltd."),
                         [("AAPL", "competitor"), ("MSFT", "competitor"), ("SSNLF", "competitor")])
        self.assertEqual(found("Our direct competitors include Family Dollar, Big Lots, 99 Cents Only and various local, independent operators, as well as "
                               "Walmart, Target, Kroger, Aldi and Lidl, among others."),
                         [("KR", "competitor"), ("TGT", "competitor"), ("WMT", "competitor")])
        self.assertEqual(found("We face aggressive international competitors who are intent on increasing their market share, such as Airbus."),
                         [("AIR", "competitor")])
        self.assertEqual(found("The primary rail competitor in the Western region of the United States is the Union Pacific Railroad Company."),
                         [("UNP", "competitor")])

    def test_compete_with(self):
        self.assertEqual(found("We compete with larger, more established companies such as Amazon, Facebook and Google."),
                         [("AMZN", "competitor"), ("GOOGL", "competitor"), ("META", "competitor")])
        self.assertEqual(found("Competition in refrigeration includes multinational companies, including Samsung and Daikin."), [("SSNLF", "competitor")])
        self.assertEqual(found("The club competes with other membership-only warehouse clubs, the largest of which is Costco, as well as with discounters."),
                         [("COST", "competitor")])

    def test_the_words_after_the_name(self):
        self.assertEqual(found("Walmart, Target, Kroger, and Amazon are among our significant general merchandise retail competitors."),
                         [("AMZN", "competitor"), ("KR", "competitor"), ("TGT", "competitor"), ("WMT", "competitor")])
        self.assertEqual(found("In many of the countries in which we do business, PepsiCo, Inc., is a primary competitor."), [("PEP", "competitor")])
        self.assertEqual(found("Cloud providers, such as Alphabet Inc. (GCP), Amazon.com, Inc. (AWS), and Microsoft Corporation (Azure), have offerings "
                               "that compete with certain of our products."),
                         [("AMZN", "competitor"), ("GOOGL", "competitor"), ("MSFT", "competitor")])

    def test_the_tail_of_a_list_of_competitors_is_not_a_list_of_suppliers(self):
        self.assertEqual(found("Our storage systems primarily face competition from IBM, Cisco and other enterprise storage vendors in the markets we serve."),
                         [("CSCO", "competitor"), ("IBM", "competitor")])

    def test_a_noun_governed_by_the_competition_is_a_competitor(self):
        self.assertEqual(found("In that market our subsidiary competes with other network security vendors including Cisco, DarkTrace and ExtraHop."),
                         [("CSCO", "competitor")])

    def test_the_competitors_of_someone_else(self):
        self.assertEqual(found("The partnership limits our ability to provide our platforms to airlines and companies that compete with Airbus."), [])
        self.assertEqual(found("Our card business competes with issuers of Visa and MasterCard credit cards."), [])

    def test_the_competition_to_hire_people_is_not_a_link(self):
        self.assertEqual(found("We face intense competition for employees from Google, Microsoft and Amazon."), [])


class Guards(unittest.TestCase):
    def test_words_that_tie_the_name_to_something_else(self):
        self.assertEqual(found("We provide card processing to some merchant customers under agreements we have with payment networks such as Mastercard."), [])
        self.assertEqual(found("Borrowed funds decreased, reflecting proceeds from the sale of our equity investment in BlackRock."), [])
        self.assertEqual(found("Revenue is recognised when the product is sold by Sanofi to third-party customers."), [])

    def test_sentences_about_something_else(self):
        self.assertEqual(found("We filed a lawsuit against our competitor Samsung for patent infringement."), [])
        self.assertEqual(found("Our peer group for the performance graph includes customers such as Apple and Microsoft."), [])
        self.assertEqual(found("Prior to joining us, he served as a director of our supplier Intel."), [])
        self.assertEqual(found("We will rely on Pfizer to satisfy its payment obligations under the separation agreements."), [])

    def test_words_that_turn_the_statement_round(self):
        self.assertEqual(found("Apple is not a customer of ours, unlike Samsung."), [])
        self.assertEqual(found("Excluding PACCAR, net sales to any single customer were less than 7% of net sales."), [])

    def test_two_readings(self):
        # the list hangs on "companies", not on "our customers": the sentence is about competition
        self.assertEqual(found("We may face competition from companies with platforms that solve the problems that our customers may face, such as "
                               "Facebook, Amazon and Google."), [])
        self.assertEqual(found("Our success depends on securing customers and on consumer demand, including the success of the Sony and Microsoft consoles."), [])

    def test_two_statements_in_one_sentence(self):
        self.assertEqual(found("We sell our products to mass merchandisers, such as Walmart and Target, and we compete with Amazon."),
                         [("AMZN", "competitor"), ("TGT", "customer"), ("WMT", "customer")])
        self.assertEqual(found("Our competitors include Walmart, which is also our largest customer."), [("WMT", "competitor"), ("WMT", "customer")])

    def test_the_company_that_writes_is_not_a_target(self):
        self.assertEqual(found("Our customers include Walmart and Target.", source="WMT"), [("TGT", "customer")])

    def test_a_table_glued_into_a_sentence_and_a_long_list_of_names_are_skipped(self):
        many = "Our competitors include " + ", ".join(n[0] for n in list(COMPANIES.values())[:14]) + "."
        self.assertEqual(found(many), [])
        self.assertEqual(found("Our customers include Walmart " + "and many others " * 60 + "."), [])


class NamesInASentence(unittest.TestCase):
    def test_a_word_of_the_language_with_a_capital_letter(self):
        self.assertEqual(found("Adobe Target lets our customers, such as Walmart, test their content.", source="ADBE"), [("WMT", "customer")])
        self.assertEqual(found("Our Growth Strategy We keep our existing customers, such as Walmart, happy."), [("WMT", "customer")])
        self.assertEqual(found("We compete with Delta Dental and other insurers."), [])

    def test_an_acronym_that_the_report_uses_for_something_else(self):
        report = ("Traditional solutions use Uninterruptible Power Supplies (\u201cUPS\u201d) to protect critical loads. Our customers include UPS and Walmart. "
                  "We develop treatments for age-related macular degeneration (AMD). Our competitors in dry AMD include Pfizer.")
        self.assertEqual(na2.own_acronyms(report, MATCHER), frozenset({"UPS", "AMD"}))
        self.assertEqual(sorted((link.target, link.kind) for link in na2.links_of(report, "XYZ", MATCHER)), [("PFE", "competitor"), ("WMT", "customer")])
        # defined after the name of the company, the acronym is the company
        report = "We ship with United Parcel Service (\u201cUPS\u201d). Our suppliers include UPS."
        self.assertEqual(na2.own_acronyms(report, MATCHER), frozenset())
        self.assertEqual([(link.target, link.kind) for link in na2.links_of(report, "XYZ", MATCHER)], [("UPS", "supplier")])


class Universe(unittest.TestCase):
    """The companies that can be named: the table written by hand and the ones UGT recognises in the news."""

    @classmethod
    def setUpClass(cls):
        with open(na2.UNIVERSE, encoding="utf-8", newline="") as f:
            cls.rows = list(csv.DictReader(f))
        cls.universe = na2.universe()
        cls.matcher = names.Matcher({t: list(n) for t, n in cls.universe.items()})

    def test_the_table_has_one_row_per_company_and_one_company_per_name(self):
        self.assertEqual(list(self.rows[0]), ["ticker", "name", "aliases"])
        self.assertGreater(len(self.rows), 300)
        tickers = [r["ticker"] for r in self.rows]
        self.assertEqual(len(tickers), len(set(tickers)))
        self.assertEqual(tickers, sorted(tickers))
        owner: dict[str, str] = {}
        for r in self.rows:
            self.assertRegex(r["ticker"], r"^[A-Z0-9.]{1,8}$")
            self.assertTrue(r["name"].strip())
            written = [r["name"]] + [a for a in r["aliases"].split("|") if a]
            self.assertEqual(len(written), len(set(written)), r["ticker"])    # "Apple" beside "Apple Inc" is not a repetition:
            #                                                                   it says that the short name is in use by itself
            for n in written:
                self.assertEqual(n, n.strip())
                self.assertEqual(owner.setdefault(clean_name(n), r["ticker"]), r["ticker"], n)

    def test_every_company_ugt_recognises_keeps_its_ticker_and_its_names(self):
        ugt = funds.ugt_companies()
        self.assertGreater(len(ugt), 100)
        for ticker, written in ugt.items():
            known = {clean_name(n) for n in self.universe[ticker]}
            for n in written:
                self.assertIn(clean_name(n.partition("|")[0]), known, ticker)
        for ticker, written in self.universe.items():
            self.assertTrue(all("|" not in n for n in written), ticker)

    def test_a_name_belongs_to_one_company(self):
        owner: dict[str, str] = {}
        for ticker, written in self.universe.items():
            for n in written:
                self.assertEqual(owner.setdefault(clean_name(n), ticker), ticker, n)

    def test_a_ticker_is_not_a_name_and_a_word_of_the_language_is_not_enough(self):
        one_word = {words[0]: (rule, key) for rows in self.matcher.first.values() for words, rule, key in rows if len(words) == 1}
        for letter in ("o", "b", "k", "t", "c", "v", "f", "on", "all", "key", "now", "it", "low", "cat", "hd"):
            self.assertNotIn(letter, one_word)
        common = names.common_words()
        self.assertEqual([w for w, (rule, _) in one_word.items() if rule == "free" and w in common], [])

    def test_names_met_in_the_reports(self):
        def named(sentence):
            return sorted({key for key, _, _ in self.matcher.locate(sentence, prose=True)})
        self.assertEqual(named("Our suppliers include Altria Group, Inc. (the parent company of Philip Morris USA, Inc.)."), ["MO"])
        self.assertEqual(named("We compete with Philip Morris International."), ["PM"])
        self.assertEqual(named("Our platform runs on Amazon Web Services and on Microsoft Azure."), ["AMZN", "MSFT"])
        self.assertEqual(named("Our customers include Fiat Chrysler, Hewlett-Packard and Wal-Mart."), ["HPQ", "STLA", "WMT"])
        self.assertEqual(named("Our products are made by Hon Hai Precision Industry and by TSMC."), ["HNHPF", "TSM"])


class Report(unittest.TestCase):
    def test_each_link_once_with_the_first_sentence_that_states_it(self):
        report = ("Our competitors include Amazon. We compete with Amazon in many markets.\n\n"
                  "Sales to Walmart were 12% of net sales. Walmart is our largest customer.")
        links = na2.links_of(report, "XYZ", MATCHER)
        self.assertEqual([(link.target, link.kind, link.sentence) for link in links],
                         [("AMZN", "competitor", "Our competitors include Amazon."), ("WMT", "customer", "Sales to Walmart were 12% of net sales.")])
        self.assertEqual([(link.named, link.cue) for link in links], [("Amazon", "competitors include"), ("Walmart", "Sales to")])
        self.assertEqual(links[0].source, "XYZ")

    def test_kinds_have_a_label(self):
        self.assertEqual(set(na2.KIND_LABEL), set(na2.KINDS))


if __name__ == "__main__":
    unittest.main()
