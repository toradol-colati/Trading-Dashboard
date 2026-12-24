"""The author of a judgement in a title. Titles written for the tests, on the model of the ones read."""
import unittest

from xn import authors, na2
from xn.names import Matcher

UNIVERSE = {t: list(na2.universe()[t]) for t in ("GS", "MS", "JPM", "BAC", "C", "WFC", "UBS", "BLK", "MCO", "SPGI", "AAPL", "TSLA", "XOM", "NVDA", "COIN")}
MATCHER = Matcher(UNIVERSE)
JUDGES = authors.judges(UNIVERSE)


def only_author(title: str) -> list[str]:
    return sorted(authors.author_only(title, MATCHER.locate(title), JUDGES))


class Judges(unittest.TestCase):
    def test_who_gives_judgements_for_a_living(self):
        self.assertEqual(sorted(JUDGES), ["BAC", "BLK", "C", "GS", "JPM", "MCO", "MS", "SPGI", "UBS", "WFC"])
        self.assertEqual(authors.judges({"x": "Goldman Sachs Group Inc/The", "y": ["Apple Inc", "Apple"], "z": ["DEUTSCHE BANK AG"]}), {"x", "z"})
        # every name of the list is a company that the list of NA 2 knows
        known = {authors.clean_name(n) for names in na2.universe().values() for n in names}
        self.assertLessEqual(authors.JUDGE_NAMES, known)


class Author(unittest.TestCase):
    def test_the_name_closes_the_title(self):
        self.assertEqual(only_author("Oil to reach 100 dollars by summer, Goldman Sachs says"), ["GS"])
        self.assertEqual(only_author("Rally in small caps has further to run, Morgan Stanley's Rossi Says - BNN Bloomberg"), ["MS"])
        self.assertEqual(only_author("Small caps are too cheap to ignore: JPMorgan"), ["JPM"])
        self.assertEqual(only_author("Lira to slide after the vote - Wells Fargo"), ["WFC"])
        self.assertEqual(only_author("Copper deficit will last for years, says Citigroup"), ["C"])
        self.assertEqual(only_author("Bonds offer more ways to win: Morgan Stanley's Rossi"), ["MS"])
        self.assertEqual(only_author("Emerging markets lag in digital payments: BlackRock CEO"), ["BLK"])

    def test_the_name_then_an_opinion(self):
        self.assertEqual(only_author("Goldman Sachs sees oil prices climbing as supply falls short"), ["GS"])
        self.assertEqual(only_author("Morgan Stanley Strategist Rossi Sees Near-Term Stock Rally"), ["MS"])
        self.assertEqual(only_author("JPMorgan Says Buy Emerging-Market Debt as Inflation Slows"), ["JPM"])
        self.assertEqual(only_author("Bulls hang on as Bank of America says market angst is overblown"), ["BAC"])
        self.assertEqual(only_author("BlackRock Warns High Rates Will Stymie Bonds Next Year"), ["BLK"])
        self.assertEqual(only_author("Citigroup analysts expect copper to rebound"), ["C"])
        self.assertEqual(only_author("Morgan Stanley Bullish on Asian Growth Stocks as Conditions Ease"), ["MS"])
        self.assertEqual(only_author("BlackRock turns bearish on credit"), ["BLK"])
        self.assertEqual(only_author("Morgan Stanley, Goldman Sachs Strategists See More Losses for Stocks"), ["GS", "MS"])

    def test_a_rating_and_a_forecast_on_others(self):
        self.assertEqual(only_author("Morgan Stanley upgrades Tesla on robotaxi hopes"), ["MS"])
        self.assertEqual(only_author("Moody's downgrades Coinbase, citing regulatory charges"), ["MCO"])
        self.assertEqual(only_author("Goldman Sachs raises price target on Apple to 250 dollars"), ["GS"])
        self.assertEqual(only_author("JPMorgan Cuts Nvidia to Neutral After Rally"), ["JPM"])
        self.assertEqual(only_author("Goldman Sachs cuts U.S. GDP growth forecast for next year"), ["GS"])
        self.assertEqual(only_author("Morgan Stanley Cuts Targets for Chinese Stock Markets"), ["MS"])
        self.assertEqual(only_author("Exxon price target raised to 130 dollars at Wells Fargo"), ["WFC"])
        self.assertEqual(only_author("Tesla downgraded by UBS"), ["UBS"])
        self.assertEqual(only_author("Apple receives a buy rating from Citigroup"), ["C"])

    def test_the_subject_of_the_news_stays(self):
        for title in ("Goldman Sachs to buy an asset manager in 2 billion dollar deal", "JPMorgan sued by former trader in New York",
                      "Morgan Stanley downgraded to Neutral by UBS", "Goldman Sachs Raises Dividend", "Goldman Sachs cuts forecast",
                      "BlackRock Raises 4 Billion Dollars for Infrastructure", "Bank of America price target raised to 50 dollars",
                      "Fund told her to cut Goldman Sachs from her resume", "Founder says JPMorgan documents will clear her",
                      "JPMorgan Said to Seal Deal for Payments Firm", "Morgan Stanley CEO to step down next year"):
            self.assertEqual(only_author(title), ["UBS"] if title.endswith("by UBS") else [], title)

    def test_a_judge_that_speaks_of_itself(self):
        for title in ("Goldman Sachs says it will cut 3,000 jobs", "JPMorgan sees record trading revenue this quarter", "Goldman Sachs Warns Staff of Lower Bonuses",
                      "Wells Fargo says no losses from the fund's collapse", "Morgan Stanley CEO Rossi expects bank to name a successor within a year",
                      "Layoffs are coming, Goldman Sachs says", "Citigroup says the lawsuit has no merit", "JPMorgan expects to hire 500 bankers",
                      "Bank of America sees higher expenses next year"):
            self.assertEqual(only_author(title), [], title)
        # "it's time" is not the bank
        self.assertEqual(only_author("Municipal bonds are cheap as Citigroup says it's time to buy"), ["C"])

    def test_author_in_one_place_and_subject_in_another(self):
        self.assertEqual(only_author("Goldman Sachs shares fall after profit miss, Goldman Sachs says"), [])
        self.assertEqual(only_author("UBS wealth assets at risk after the merger, JPMorgan says"), ["JPM"])
        self.assertEqual(only_author("Morgan Stanley downgrades Goldman Sachs"), ["MS"])

    def test_only_the_judges(self):
        self.assertEqual(only_author("Demand for chips will double, Nvidia says"), [])
        self.assertEqual(only_author("Apple sees record iPhone demand"), [])
        self.assertEqual(authors.author_only("Oil to reach 100 dollars, Goldman Sachs says", [], JUDGES), set())
        self.assertEqual(authors.author_only("", [("GS", 0, 0)], JUDGES), set())

    def test_the_name_of_the_outlet_at_the_end_is_not_the_sentence(self):
        self.assertEqual(only_author("Stocks can live with rising yields, JPMorgan Says - BNN Bloomberg"), ["JPM"])
        self.assertEqual(only_author("Stocks can live with rising yields, JPMorgan Says | MarketScreener"), ["JPM"])
        # but a bank after a dash is the author
        self.assertEqual(only_author("Turkey to keep rates on hold in May and beyond - Morgan Stanley"), ["MS"])


if __name__ == "__main__":
    unittest.main()
