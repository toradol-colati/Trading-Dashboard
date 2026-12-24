"""Citations of a news brand as a source, and the rule for articles about economy and markets."""
import unittest

from xn import cites


class Citations(unittest.TestCase):
    def brands(self, text):
        return sorted(b for b, _ in cites.find(text))

    def test_reporting_context_is_required(self):
        self.assertEqual(self.brands("The deal is worth 3 billion dollars, according to the Financial Times."), ["Financial Times"])
        self.assertEqual(self.brands("Talks have stalled, Reuters reported on Tuesday, citing two people."), ["Reuters"])
        self.assertEqual(self.brands("Secondo il Sole 24 Ore la trattativa è ferma."), ["Il Sole 24 Ore"])
        self.assertEqual(self.brands("Come riporta La Repubblica, il piano prevede tre fasi."), ["la Repubblica"])
        self.assertEqual(self.brands("The minister told the BBC that the pipeline would be completed."), ["BBC"])
        self.assertEqual(self.brands("The note, first reported by The New York Times and obtained by CNN, arrives late."), ["New York Times"])

    def test_bare_names_are_not_citations(self):
        for text in ("BBC Radio 2 announces its Christmas schedule", "Forbes list of the richest people is out",
                     "Bloomberg Terminal subscriptions rise", "The Guardian angel of the village", "He works at Reuters in London",
                     "Il Corriere dello Sport apre con il derby"):
            self.assertEqual(self.brands(text), [], text)

    def test_each_brand_once(self):
        t = "According to Bloomberg the bid failed. Bloomberg reported the same on Monday, and according to Reuters talks go on."
        self.assertEqual(self.brands(t), ["Bloomberg", "Reuters"])

    def test_own_site(self):
        self.assertTrue(cites.own_site("www.ft.com", "Financial Times"))
        self.assertTrue(cites.own_site("bbc.co.uk", "BBC"))
        self.assertFalse(cites.own_site("notft.com", "Financial Times"))


class Finance(unittest.TestCase):
    def test_strong_terms(self):
        for t in ("Wall Street closes higher on Monday", "Bitcoin falls below a round number", "La Bce lascia i tassi fermi",
                  "The Fed holds rates steady", "Piazza Affari chiude in rialzo"):
            self.assertTrue(cites.is_finance(t), t)

    def test_generic_words_need_company(self):
        self.assertFalse(cites.is_finance("Singer shares a throwback clip of her first performance"))
        self.assertFalse(cites.is_finance("He was fed up with the long wait"))
        self.assertFalse(cites.is_finance("La squadra batte i rivali nel derby"))
        self.assertTrue(cites.is_finance("Oil and gold rise as the dollar weakens"))
        self.assertTrue(cites.is_finance("Bank shares lead the market lower"))


if __name__ == "__main__":
    unittest.main()
