"""Formatting helpers of the pages."""
import unittest

from datetime import datetime, timezone

from tests.support import slips
from xn.util import NBSP, cap, fmt_day, fmt_num, fmt_pct, fmt_usd, i_num, il_day, il_pct, num_of, times


class Days(unittest.TestCase):
    def test_a_day_as_a_sentence_writes_it(self):
        self.assertEqual(fmt_day("2026-12-24"), "24 dicembre 2026")
        self.assertEqual(fmt_day("2026-03-08"), "8 marzo 2026")
        self.assertEqual(fmt_day("2026-01-01"), "1° gennaio 2026")
        self.assertEqual(fmt_day("2026-12-24T07:59:00Z"), "24 dicembre 2026")
        self.assertEqual(fmt_day("2026-12-24 07:59"), "24 dicembre 2026")
        self.assertEqual(fmt_day(datetime(2026, 12, 24, 23, 30, tzinfo=timezone.utc)), "24 dicembre 2026")

    def test_what_is_not_a_day_is_not_invented(self):
        for odd in (None, "", "2026", "2026-13-01", "2026-12-40", "ieri", "24/12/2026"):
            self.assertEqual(fmt_day(odd), "n.d.", odd)
            self.assertEqual(il_day(odd, "di"), "n.d.", odd)

    def test_article_follows_the_sound_of_the_day(self):
        self.assertEqual(il_day("2026-12-24"), "il 24 dicembre 2026")
        self.assertEqual(il_day("2026-03-08"), "l'8 marzo 2026")
        self.assertEqual(il_day("2026-09-11"), "l'11 settembre 2026")
        self.assertEqual(il_day("2026-01-01"), "il 1° gennaio 2026")              # il primo
        self.assertEqual(il_day("2026-05-18"), "il 18 maggio 2026")
        self.assertEqual(il_day("2026-05-10"), "il 10 maggio 2026")

    def test_prepositions(self):
        self.assertEqual(il_day("2026-12-24", "di"), "del 24 dicembre 2026")
        self.assertEqual(il_day("2026-03-08", "di"), "dell'8 marzo 2026")
        self.assertEqual(il_day("2026-09-11", "a"), "all'11 settembre 2026")
        self.assertEqual(il_day("2026-09-30", "a"), "al 30 settembre 2026")
        self.assertEqual(il_day("2026-03-08", "da"), "dall'8 marzo 2026")
        self.assertEqual(il_day("2026-01-01", "da"), "dal 1° gennaio 2026")
        self.assertEqual(il_day("2026-03-08", "entro"), "entro l'8 marzo 2026")


class Counts(unittest.TestCase):
    def test_the_plural_article_before_a_count(self):
        self.assertEqual(i_num(58), "i 58")
        self.assertEqual(i_num(83), "gli 83")
        self.assertEqual(i_num(8, "di"), "degli 8")
        self.assertEqual(i_num(11, "su"), "sugli 11")
        self.assertEqual(i_num(420, "di"), "dei 420")
        self.assertEqual(i_num(8431, "in"), "negli 8.431")
        self.assertEqual(i_num(11200, "a"), "agli 11.200")
        self.assertEqual(i_num(1100, "da"), "dai 1.100")
        self.assertEqual(i_num(42, "tra"), "tra i 42")
        self.assertEqual(i_num(80, "per"), "per gli 80")
        self.assertEqual(cap(i_num(83, "di")), "Degli 83")

    def test_a_count_with_its_noun(self):
        self.assertEqual(times(1, "voce", "voci"), "1 voce")
        self.assertEqual(times(0, "voce", "voci"), "0 voci")
        self.assertEqual(times(1200, "testata", "testate"), "1.200 testate")


class Signs(unittest.TestCase):
    def test_the_minus_of_the_pages(self):
        self.assertEqual(fmt_num(-13.1, 1), "\u221213,1")
        self.assertEqual(fmt_num(-1234567), "\u22121.234.567")
        self.assertEqual(fmt_pct(-0.124, 1), "\u221212,4%")
        self.assertEqual(fmt_usd(-1.2e6), "\u22121,2 mln" + NBSP + "$")
        self.assertEqual(fmt_usd(-820), "\u2212820" + NBSP + "$")

    def test_no_minus_before_a_zero(self):
        self.assertEqual(fmt_num(-0.04, 1), "0,0")
        self.assertEqual(fmt_num(-0.0), "0")
        self.assertEqual(fmt_pct(-0.0004, 1), "0,0%")
        self.assertEqual(fmt_num(0.04, 1), "0,0")


class Percentages(unittest.TestCase):
    def test_article_follows_the_sound_of_the_number(self):
        self.assertEqual(il_pct(0.46), "il 46%")
        self.assertEqual(il_pct(0.08), "l'8%")
        self.assertEqual(il_pct(0.11), "l'11%")
        self.assertEqual(il_pct(0.01), "l'1%")
        self.assertEqual(il_pct(0.853, 1), "l'85,3%")
        self.assertEqual(il_pct(0.18), "il 18%")              # diciotto
        self.assertEqual(il_pct(0.10), "il 10%")
        self.assertEqual(il_pct(1.0), "il 100%")
        self.assertEqual(il_pct(0.004, 1), "lo 0,4%")
        self.assertEqual(il_pct(0.0), "lo 0%")

    def test_the_article_is_chosen_on_the_number_as_written(self):
        self.assertEqual(il_pct(0.0796), "l'8%")              # written 8, not 7,96
        self.assertEqual(il_pct(0.0796, 1), "l'8,0%")
        self.assertEqual(il_pct(0.0749, 1), "il 7,5%")
        self.assertEqual(il_pct(0.0149), "l'1%")
        self.assertEqual(il_pct(0.0049), "lo 0%")

    def test_prepositions(self):
        self.assertEqual(il_pct(0.46, prep="in"), "nel 46%")
        self.assertEqual(il_pct(0.08, prep="in"), "nell'8%")
        self.assertEqual(il_pct(0.005, 1, prep="in"), "nello 0,5%")
        self.assertEqual(il_pct(0.8, prep="di"), "dell'80%")
        self.assertEqual(il_pct(0.25, prep="di"), "del 25%")
        self.assertEqual(il_pct(0.11, prep="a"), "all'11%")
        self.assertEqual(il_pct(0.3, prep="da"), "dal 30%")
        self.assertEqual(il_pct(0.3, prep="su"), "sul 30%")
        self.assertEqual(il_pct(0.27, prep="contro"), "contro il 27%")
        self.assertEqual(il_pct(0.08, prep="contro"), "contro l'8%")

    def test_missing_and_large_values(self):
        self.assertEqual(il_pct(None), "n.d.")
        self.assertEqual(il_pct(float("nan")), "n.d.")
        self.assertEqual(il_pct(12.5), "il 1.250%")       # milleduecentocinquanta
        self.assertEqual(il_pct(-0.08), "il −8%")                # meno otto

    def test_plain_formats(self):
        self.assertEqual(fmt_pct(0.4578), "46%")
        self.assertEqual(fmt_num(30682125), "30.682.125")
        self.assertEqual(fmt_num(1234.5, 1), "1.234,5")
        self.assertEqual(fmt_usd(3.05e9), "3,05 mld" + NBSP + "$")
        self.assertEqual(fmt_usd(45_300), "45 mila" + NBSP + "$")
        self.assertEqual(fmt_usd(1_234), "1.234" + NBSP + "$")

    def test_a_written_number_is_read_back(self):
        for x, digits in ((0, 0), (7, 0), (1234567, 0), (-1234.5, 1), (0.04, 2), (-0.04, 1), (999.999, 2), (1e9, 0)):
            self.assertEqual(num_of(fmt_num(x, digits)), round(x, digits) + 0.0, (x, digits))


class Slips(unittest.TestCase):
    """The check that every sentence of the pages goes through in the tests: it must see what it is there to see."""

    def test_what_the_pages_write_passes(self):
        for text in ("il 46%", "l'8%", "l'11%", "l'1%", "l'85,3%", "il 18%", "il 100%", "il 110%", "lo 0,4%", "lo 0%", "il 1.250%", "il −8%", "contro l'8%",
                     "i 58", "gli 83", "negli 8.431", "agli 11.200", "dai 1.100", "i 110", "gli 800 fondi", "sono gli 8. Poi", "1 voce", "1.001 notizie",
                     "30.682.125", "−13,1", "0,50 = a caso", "doi:10.5281/zenodo.5589195, licenza", "https://example.org/2026-01-02/a.1.5"):
            self.assertEqual(slips(text), [], text)

    def test_what_the_files_write_does_not(self):
        for text, slip in (("0.1%", "numero scritto con il punto decimale"), ("12.5 punti", "numero scritto con il punto decimale"),
                           ("0.00002346", "numero scritto con il punto decimale"), ("44\u202f252", "spazio al posto del punto tra le migliaia"),
                           ("il 8%", "articolo davanti alla percentuale"), ("il 1%", "articolo davanti alla percentuale"),
                           ("il 0,4%", "articolo davanti alla percentuale"), ("l'18%", "apostrofo davanti a un numero che non lo vuole"),
                           ("l'1.250%", "apostrofo davanti a un numero che non lo vuole"), ("i 8.431", "articolo plurale davanti a un numero"),
                           ("sono i 8.", "articolo plurale davanti a un numero"), ("gli 1.100", "articolo plurale davanti a un numero"),
                           ("gli 110", "articolo plurale davanti a un numero"), ("1 notizie", "plurale dopo 1"),
                           ("di 12,5%", "preposizione senza articolo davanti alla percentuale"), ("-5", "meno scritto con il trattino"),
                           ("2026-12-24", "data scritta come nei file"), ("None", "parola del programma")):
            self.assertIn(slip, slips(text), text)


if __name__ == "__main__":
    unittest.main()


class RScript(unittest.TestCase):
    """What the page says when a calculation in R does not finish."""

    def test_each_way_of_not_finishing_has_its_words(self):
        from unittest import mock

        from xn import config, rscript
        from xn.util import StepError
        with mock.patch.object(config, "RSCRIPT", "/nonexistent/Rscript"):
            with self.assertRaisesRegex(StepError, "calcolo di prova: R non è nell'immagine del servizio"):
                rscript.run("calcolo di prova", "lib.R")
        for code, said in ((-9, r"R è stato terminato dal sistema \(segnale 9; memoria esaurita\?\)"), (1, r"lo script R è fallito \(codice 1\)")):
            with mock.patch.object(rscript.subprocess, "run", return_value=mock.Mock(returncode=code)) as run:
                with self.assertRaisesRegex(StepError, "calcolo di prova: " + said):
                    rscript.run("calcolo di prova", "lib.R", 3, "x")
            self.assertEqual(run.call_args[0][0][1:], ["lib.R", "3", "x"])
        with mock.patch.object(rscript.subprocess, "run", return_value=mock.Mock(returncode=0)):
            rscript.run("calcolo di prova", "lib.R")
