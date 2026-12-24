"""Rule that recognises copies of the same text (xn/copies.py), on hand-built articles written
in the formats met in the data: site names around the headline, bylines and datelines of the
agencies, curly apostrophes, site-wide descriptions."""
import unittest
from datetime import datetime, timedelta, timezone

from xn import copies

T0 = datetime(2026, 12, 22, 8, 0, tzinfo=timezone.utc)
OPEN = ("Shares of the fictional lender Example Bank fell eleven percent on Tuesday after the company "
        "warned that loan losses would rise in the coming year.")


def art(site, title, text="", minutes=0, outlet=None):
    return {"site": site, "title": title, "text": text, "time": None if minutes is None else T0 + timedelta(minutes=minutes), "outlet": outlet}


class Keys(unittest.TestCase):
    def test_site_name_is_removed_from_the_headline(self):
        base = copies.title_key("Example Bank shares slide after warning on loan losses")
        for title, outlet, site in [
            ("Example Bank shares slide after warning on loan losses | The Daily Sample", "The Daily Sample", "dailysample.com"),
            ("Example Bank shares slide after warning on loan losses - AOL", "AOL", "aol.com"),
            ("The Daily Sample | Example Bank shares slide after warning on loan losses", "The Daily Sample", "dailysample.com"),
            ("Example Bank shares slide after warning on loan losses – Sample News Network", None, "samplenews.net"),
        ]:
            self.assertEqual(copies.title_key(title, outlet, site), base, title)

    def test_a_dash_inside_the_headline_is_kept(self):
        a = copies.title_key("Stocks slide - Example index drops 300 points in late trading")
        self.assertIn("example index drops 300 points", a)
        self.assertIn("stocks slide", a)

    def test_typography_does_not_matter(self):
        self.assertEqual(copies.title_key("Example Bank’s shares slide after this week’s warning"),
                         copies.title_key("Example Bank's shares slide after this week's warning"))
        self.assertEqual(copies.title_key("Example Bank shares slide after warning on loan losses…"),
                         copies.title_key("EXAMPLE BANK SHARES SLIDE AFTER WARNING ON LOAN LOSSES"))

    def test_short_headlines_identify_nothing(self):
        for t in ("Obituaries", "Weather forecast", "Letters to the editor", "Sports | The Daily Sample"):
            self.assertEqual(copies.title_key(t, "The Daily Sample", "dailysample.com"), "", t)

    def test_opening_skips_byline_and_dateline(self):
        base = copies.opening_key(OPEN)
        self.assertTrue(base)
        for prefix in ("NEW YORK (AP) — ", "LONDON, Dec 22 (Reuters) - ", "ROMA (ANSA) - ", "By A. Writer, NEW YORK (AP) — ",
                       "SAMPLEVILLE, Dec. 22, 2026 /PRNewswire/ -- ", "(261222) -- BEIJING, Dec. 22, 2026 (Xinhua) -- "):
            self.assertEqual(copies.opening_key(prefix + OPEN), base, prefix)

    def test_short_openings_identify_nothing(self):
        self.assertEqual(copies.opening_key("Read the latest news and analysis."), "")
        self.assertEqual(copies.opening_key(None), "")

    def test_summary_that_repeats_the_headline_adds_nothing(self):
        title = "Example Bank shares slide after warning on loan losses in the coming year"
        tk, ok = copies.keys_of(title, title + " and more words to make the text long enough here", None, "x.com")
        self.assertTrue(tk)
        self.assertEqual(ok, "")


class Wires(unittest.TestCase):
    def test_signatures(self):
        cases = [("NEW YORK (AP) — " + OPEN, "", "AP"), (OPEN, "Thomson Reuters", "Reuters"), ("LONDON (Reuters) - " + OPEN, "", "Reuters"),
                 ("ROMA (ANSA) - " + OPEN, "", "ANSA"), (OPEN, "Redazione ANSA", "ANSA"), ("Milano, 22 dic. (Adnkronos) - " + OPEN, "", "Adnkronos"),
                 ("SAMPLEVILLE, Dec. 22, 2026 /PRNewswire/ -- " + OPEN, "", "Comunicati"), (OPEN, "A. Writer, The Canadian Press", "Canadian Press"),
                 ("New Delhi, Dec 22 (PTI) " + OPEN, "", "PTI"), ("(BPT) - " + OPEN, "Brandpoint (BPT)", "Comunicati"),
                 (OPEN, "A. Writer", None), ("The AP reported that " + OPEN, "", None)]
        for text, author, want in cases:
            self.assertEqual(copies.wire_of(text, author), want, (text[:40], author))


class Groups(unittest.TestCase):
    def test_same_headline_or_same_opening(self):
        arts = [
            art("a.com", "Example Bank shares slide after warning on loan losses", "NEW YORK (AP) — " + OPEN, 0),
            art("b.com", "Example Bank shares slide after warning on loan losses | B News", "", 20, "B News"),
            art("c.com", "Lender tumbles as bad loans mount", OPEN, 45),                      # other headline, same text
            art("d.com", "Example Bank names a new chief financial officer after review", "A different text about the appointment of the new "
                "finance chief that shares nothing with the others at all today.", 50),
        ]
        self.assertEqual(copies.group(arts), [[0, 1, 2]])

    def test_same_fact_in_other_words_is_not_a_copy(self):
        arts = [
            art("a.com", "Example Bank shares slide after warning on loan losses", OPEN),
            art("b.com", "Example Bank stock drops 11% as it flags rising bad loans",
                "The bank told investors on Tuesday that provisions for bad loans will climb next year, sending the stock sharply lower in New York."),
        ]
        self.assertEqual(copies.group(arts), [])
        self.assertEqual(copies.group(arts, near=0.8), [])

    def test_almost_equal_headlines_only_when_asked(self):
        arts = [
            art("a.com", "Example Bank shares slide after stark warning on loan losses for next year"),
            art("b.com", "Example Bank shares slide after warning on loan losses for next year"),
        ]
        self.assertEqual(copies.group(arts), [])
        self.assertEqual(copies.group(arts, near=0.8), [[0, 1]])

    def test_site_wide_description_is_ignored(self):
        boiler = "The Daily Sample brings you breaking news, sport, weather and entertainment from the whole Sample Valley every single day."
        arts = [art("a.com", f"Completely different headline number {w} about the town council", boiler, i) for i, w in
                enumerate(["one", "two", "three", "four"])]
        arts.append(art("b.com", "Unrelated story on the regional football final this weekend", boiler, 9))
        self.assertEqual(copies.group(arts), [])

    def test_time_window(self):
        arts = [art("a.com", "Example Bank shares slide after warning on loan losses", "", 0),
                art("b.com", "Example Bank shares slide after warning on loan losses", "", 60 * 72)]
        self.assertEqual(copies.group(arts, window_hours=48), [])
        self.assertEqual(copies.group(arts, window_hours=96), [[0, 1]])
        self.assertEqual(copies.group(arts), [[0, 1]])

    def test_an_article_without_a_time_does_not_switch_the_window_off(self):
        same = "Example Bank shares slide after warning on loan losses"
        arts = [art("a.com", same, "", 0), art("b.com", same, "", 60 * 72), art("c.com", same, "", None)]
        # it joins the last article with its headline; the two with a time stay as far apart as they are
        self.assertEqual(copies.group(arts, window_hours=48), [[1, 2]])
        self.assertEqual(copies.group(arts, window_hours=96), [[0, 1, 2]])

    def test_group_through_an_article_in_between(self):
        # the first and the last share neither headline nor opening, the middle one shares one key with each
        other = ("Regulators said the review of the fictional lender would continue into the new year and "
                 "that no decision had been taken on penalties so far.")
        arts = [art("a.com", "Example Bank shares slide after warning on loan losses", OPEN, 0),
                art("b.com", "Lender tumbles as bad loans mount across its retail book", OPEN, 5),
                art("c.com", "Lender tumbles as bad loans mount across its retail book", other, 9)]
        self.assertEqual(copies.group(arts), [[0, 1, 2]])


if __name__ == "__main__":
    unittest.main()
