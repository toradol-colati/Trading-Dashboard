"""Compositions of funds: files of the issuers in their real layouts, twins, storage."""
import io
import unittest
from unittest import mock
import zipfile

from tests.support import DataCase
from xn import funds
from xn.na1 import Composition, Holding
from xn.util import StepError

# As downloaded from the US site of iShares: lines of text above, quoted numbers, a line of small print below.
ISHARES_US = '''iShares Core S&P 500 ETF
Fund Holdings as of,"Dec 19, 2026"
Inception Date,"May 15, 2000"
Shares Outstanding,"1,050,400,000.00"
Stock,"-"
Bond,"-"
Cash,"-"
Other,"-"
\xa0
Ticker,Name,Sector,Asset Class,Market Value,Weight (%),Notional Value,Quantity,Price,Location,Exchange,Currency,FX Rate,Market Currency,Accrual Date
"AAPL","APPLE INC","Information Technology","Equity","49,840,000,000.00","7.12","49,840,000,000.00","204,430,000.00","243.80","United States","NASDAQ","USD","1.00","USD","-"
"MSFT","MICROSOFT CORP","Information Technology","Equity","43,400,000,000.00","6.20","43,400,000,000.00","99,000,000.00","438.40","United States","NASDAQ","USD","1.00","USD","-"
"GOOGL","ALPHABET INC CLASS A","Communication","Equity","14,000,000,000.00","2.00","14,000,000,000.00","73,000,000.00","191.80","United States","NASDAQ","USD","1.00","USD","-"
"BRKB","BERKSHIRE HATHAWAY INC CLASS B","Financials","Equity","11,900,000,000.00","1.70","11,900,000,000.00","26,000,000.00","457.70","United States","New York Stock Exchange Inc.","USD","1.00","USD","-"
"USD","USD CASH","Cash and/or Derivatives","Cash","700,000,000.00","0.10","700,000,000.00","700,000,000.00","100.00","United States","-","USD","1.00","USD","Jan 01, 2000"
"ESH7","S&P500 EMINI MAR 27","Cash and/or Derivatives","Futures","0.00","0.00","1,200,000,000.00","4,000.00","6,000.00","-","Chicago Mercantile Exchange","USD","1.00","USD","-"
"OTHER","REST OF THE INDEX","Various","Equity","580,160,000,000.00","82.88","580,160,000,000.00","1.00","1.00","United States","-","USD","1.00","USD","-"
\xa0
"The content contained herein is owned or licensed by BlackRock and/or its third-party information providers."
'''

# As downloaded from the Italian site: Italian headers, decimal comma, dots for the thousands.
ISHARES_IT = '''Composizione del fondo al,"19/dic/2026"
Data di lancio,"25/set/2009"
\xa0
Ticker dell'emittente,Nome,Settore,Asset Class,Valore di mercato,Ponderazione (%),Valore nozionale,Nominale,Prezzo,Area Geografica,Cambio,Valuta di mercato
"NVDA","NVIDIA CORP","IT","Azionario","5.290.000.000,00","5,29","5.290.000.000,00","39.000.000","135,60","Stati Uniti","NASDAQ","USD"
"ASML","ASML HOLDING NV","IT","Azionario","610.000.000,00","0,61","610.000.000,00","900.000","677,80","Paesi Bassi","Euronext Amsterdam","EUR"
"NESN","NESTLE SA","Beni di consumo","Azionario","450.000.000,00","0,45","450.000.000,00","5.400.000","83,30","Svizzera","SIX Swiss Exchange","CHF"
"EUR","EUR CASH","Liquidità e/o derivati","Liquidità","50.000.000,00","0,05","50.000.000,00","50.000.000","100,00","Unione Europea","-","EUR"
"ALTRO","RESTO DELL'INDICE","Vari","Azionario","93.600.000.000,00","93,60","93.600.000.000,00","1","1,00","Stati Uniti","-","USD"
'''


def xlsx(rows: list[list]) -> bytes:
    """A small Excel file written the way spreadsheet programs do: strings in a shared table, numbers in the cells."""
    shared: list[str] = []
    out = []
    for r, row in enumerate(rows, 1):
        cells = []
        for c, v in enumerate(row):
            ref = f"{chr(65 + c)}{r}"
            if v is None:
                continue
            if isinstance(v, str):
                if v not in shared:
                    shared.append(v)
                cells.append(f'<c r="{ref}" t="s"><v>{shared.index(v)}</v></c>')
            else:
                cells.append(f'<c r="{ref}"><v>{v}</v></c>')
        out.append(f'<row r="{r}">{"".join(cells)}</row>')
    ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
    sheet = f'<?xml version="1.0"?><worksheet {ns}><sheetData>{"".join(out)}</sheetData></worksheet>'
    strings = f'<?xml version="1.0"?><sst {ns}>' + "".join(f"<si><t>{s.replace('&', '&amp;')}</t></si>" for s in shared) + "</sst>"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("xl/sharedStrings.xml", strings)
        z.writestr("xl/worksheets/sheet1.xml", sheet)
    return buf.getvalue()


class Files(unittest.TestCase):
    def test_ishares_us(self):
        c = funds.composition_from_rows(funds.read_rows(ISHARES_US.encode("utf-8"), "IVV_holdings.csv"), "IVV")
        self.assertEqual((c.fund, c.source, c.as_of), ("IVV", "file", "2026-12-19"))
        self.assertEqual(len(c.holdings), 7)
        apple = c.holdings[0]
        self.assertEqual((apple.name, apple.ticker, apple.country, apple.equity), ("APPLE INC", "AAPL", "US", True))
        self.assertAlmostEqual(apple.weight, 0.0712)
        self.assertEqual([h.equity for h in c.holdings], [True, True, True, True, False, False, True])
        self.assertAlmostEqual(c.opened, 0.999)                       # everything but the cash

    def test_ishares_italian_site(self):
        c = funds.composition_from_rows(funds.read_rows(ISHARES_IT.encode("utf-8")), "SWDA")
        self.assertEqual(c.as_of, "2026-12-19")
        self.assertAlmostEqual(c.holdings[0].weight, 0.0529)
        self.assertEqual([h.country for h in c.holdings[:3]], ["US", "NL", "CH"])
        self.assertEqual([h.equity for h in c.holdings], [True, True, True, False, True])

    def test_excel_with_isin_and_fractions(self):
        data = xlsx([["Xtrackers MSCI World UCITS ETF"], ["Holdings as of 2026-12-18"], [],
                     ["Name", "ISIN", "Country", "Currency", "Type of Security", "Weighting"],
                     ["APPLE INC", "US0378331005", "United States", "USD", "Equity", 0.0495],
                     ["Procter & Gamble Co", "US7427181091", "United States", "USD", "Equity", 0.0061],
                     ["EUR/USD FORWARD", None, None, "EUR", "Forward", 0.0001],
                     ["REST", None, "Japan", "JPY", "Equity", 0.9443]])
        c = funds.composition_from_rows(funds.read_rows(data, "holdings.xlsx"), "XDWD")
        self.assertEqual(c.as_of, "2026-12-18")
        self.assertEqual((c.holdings[0].isin, c.holdings[1].name), ("US0378331005", "Procter & Gamble Co"))
        self.assertAlmostEqual(c.holdings[1].weight, 0.0061)          # already fractions: not divided by 100
        self.assertFalse(c.holdings[2].equity)
        self.assertEqual(c.holdings[3].country, "JP")

    def test_semicolons_and_no_kind_column(self):
        text = "Bezeichnung;ISIN;Gewichtung\nSAP SE;DE0007164600;55,5 %\nSIEMENS AG;DE0007236101;44,0 %\nCash;;0,5 %\n"
        c = funds.composition_from_rows(funds.read_rows(text.encode("cp1252")), "DAX")
        self.assertEqual([round(h.weight, 4) for h in c.holdings], [0.555, 0.44, 0.005])
        self.assertEqual([h.equity for h in c.holdings], [True, True, False])     # no column says it: the name does

    def test_files_that_cannot_be_read(self):
        with self.assertRaises(StepError):
            funds.composition_from_rows([["a", "b"], ["1", "2"]], "X")            # no header
        with self.assertRaises(StepError):
            funds.composition_from_rows([["Name", "Weight"], ["A", "300"], ["B", "200"]], "X")   # neither percent nor fractions
        with self.assertRaises(StepError):
            funds.composition_from_rows([["Name", "Weight"], ["A", ""]], "X")     # no weight
        with self.assertRaises(StepError):
            funds.read_rows(b"PK\x03\x04 not really a zip", "x.xlsx")

    def test_an_odd_or_hostile_file_is_refused_in_words_and_costs_nothing(self):
        ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'

        def book(sheet: str, strings: str = "<si><t>Name</t></si><si><t>Weight (%)</t></si><si><t>Apple</t></si>") -> bytes:
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
                z.writestr("xl/sharedStrings.xml", f'<?xml version="1.0"?><sst {ns}>{strings}</sst>')
                z.writestr("xl/worksheets/sheet1.xml", f'<?xml version="1.0"?><worksheet {ns}><sheetData>{sheet}</sheetData></worksheet>')
            return buf.getvalue()

        # cells far to the right (a stray note, or a reference no spreadsheet writes) do not widen the table
        far = ('<row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c><c r="XFD1"><v>9</v></c><c r="ZZZZZZZZZZ1"><v>9</v></c></row>'
               '<row r="2"><c r="A2" t="s"><v>2</v></c><c r="B2"><v>100</v></c><c r="XFD2"><v>9</v></c></row>')
        rows = funds.read_rows(book(far), "holdings.xlsx")
        self.assertEqual(rows, [["Name", "Weight (%)"], ["Apple", "100"]])
        # a string index that is not a number, or outside the table, is an empty cell
        odd = '<row r="1"><c r="A1" t="s"><v>x</v></c><c r="B1" t="s"><v>99</v></c><c r="C1" t="s"><v>-1</v></c><c r="D1" t="s"><v>2</v></c></row>'
        self.assertEqual(funds.read_rows(book(odd), "h.xlsx"), [["", "", "", "Apple"]])
        # a part that opens into far more than a sheet holds is not opened (a few kilobytes can hide gigabytes)
        with mock.patch.object(funds, "MAX_PART_BYTES", 2000):
            with self.assertRaisesRegex(StepError, "troppo grande una volta aperto"):
                funds.read_rows(book('<row r="1"><c r="A1"><v>1</v></c></row>' * 100), "h.xlsx")
            self.assertEqual(funds.read_rows(book('<row r="1"><c r="A1"><v>1</v></c></row>'), "h.xlsx"), [["1"]])
        # entities that multiply inside the file are refused by the reader of XML (here a kilobyte that would become 27 MB)
        bomb = ('<?xml version="1.0"?><!DOCTYPE s [<!ENTITY a "' + "x" * 1000 + '">' +
                "".join(f'<!ENTITY {chr(98 + i)} "{("&" + chr(97 + i) + ";") * 30}">' for i in range(3)) +
                f']><worksheet {ns}><sheetData><row r="1"><c r="A1" t="inlineStr"><is><t>&d;</t></is></c></row></sheetData></worksheet>')
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("xl/worksheets/sheet1.xml", bomb)
        with self.assertRaisesRegex(StepError, "illeggibile"):
            funds.read_rows(buf.getvalue(), "h.xlsx")
        # an archive with nothing inside, a text with a field longer than any table has
        with self.assertRaisesRegex(StepError, "senza fogli"):
            funds.read_rows(b"PK\x05\x06" + b"\x00" * 18, "h.xlsx")
        with self.assertRaisesRegex(StepError, "illeggibile"):
            funds.read_rows(('Name,Weight\n"' + "a" * 200_000 + '",1\n').encode(), "h.csv")
        wide = funds.read_rows((",".join(["x"] * 5000) + "\n").encode(), "h.csv")
        self.assertEqual(len(wide[0]), funds.MAX_COLS)

    def test_numbers(self):
        for raw, want in (("7.12", 7.12), ("7,12", 7.12), ("1,234.56", 1234.56), ("1.234,56", 1234.56), ("12,345,678", 12345678.0),
                          ("0,123", 0.123), ("5 %", 5.0), ("(1.5)", -1.5), ("-", None), ("", None), ("n/a", None), ("abc", None),
                          ("1\u202f234,5", 1234.5)):
            self.assertEqual(funds.parse_number(raw), want, raw)

    def test_dates_above_the_table(self):
        for line, want in (("Fund Holdings as of Dec 19, 2026", "2026-12-19"), ("Holdings as of 19/Dec/2026", "2026-12-19"),
                           ("Composizione del fondo al 19/dic/2026", "2026-12-19"), ("Stand: 31.12.2026", "2026-12-31"),
                           ("as of 12/19/2026", "2026-12-19"), ("Data: 2026-12-19", "2026-12-19"), ("no date here", "")):
            self.assertEqual(funds.find_date([[line]], 1), want, line)


class Twins(unittest.TestCase):
    def test_by_symbol_and_by_isin(self):
        self.assertEqual(funds.twin_of("SWDA.MI")["twin"], "URTH")
        self.assertEqual(funds.twin_of("swda")["index"], "MSCI World")
        self.assertEqual(funds.twin_of("QUALSIASI", "IE00B5BMR087")["twin"], "IVV")
        self.assertIsNone(funds.twin_of("IVV"))
        self.assertFalse(funds.twin_of("VWCE.DE")["exact"])
        self.assertTrue(funds.twin_of("VWCE")["note"])                # a twin on a close index says what differs
        self.assertEqual(funds.twin_of("SGLD")["asset"], "GOLD")

    def test_the_table_is_coherent(self):
        rows = list(funds.twins().values())
        for r in rows:
            self.assertRegex(r["isin"], r"^[A-Z]{2}[A-Z0-9]{9}[0-9]$")
            self.assertTrue(r["twin"] or r["asset"], r["symbol"])
            self.assertTrue(r["exact"] or r["note"], r["symbol"])
            self.assertRegex(r["yahoo"], r"^[A-Z0-9]+\.[A-Z]{1,2}$")
        by_isin: dict[str, set] = {}
        for r in rows:
            by_isin.setdefault(r["isin"], set()).add((r["twin"], r["index"]))
        self.assertTrue(all(len(v) == 1 for v in by_isin.values()))    # one fund, one twin


class Companies(unittest.TestCase):
    def test_table_follows_ugt(self):
        """Every company recognised by UGT has its names in the table, and the table has no other."""
        try:
            from tools import na1_companies
        except ModuleNotFoundError:                    # the image of the service carries no tools
            self.skipTest("strumenti non presenti (immagine del servizio)")
        if not na1_companies.WORKER.exists():
            self.skipTest("sorgente del riconoscitore della UGT non presente")
        self.assertEqual(dict(na1_companies.rows()), {k: ";".join(v) for k, v in funds.ugt_companies().items()},
                         "tabella non aggiornata: python3 tools/na1_companies.py")

    def test_names_of_the_reports_reach_the_ticker(self):
        # names as the funds write them in their reports to the SEC
        reports = {"AAPL": "Apple Inc", "AMZN": "Amazon.com Inc", "GOOGL": "Alphabet Inc", "HD": "Home Depot Inc/The",
                   "PG": "Procter & Gamble Co/The", "IBM": "International Business Machines Corp", "JNJ": "Johnson & Johnson",
                   "T": "AT&T Inc", "TMUS": "T-Mobile US Inc", "MCD": "McDonald's Corp", "KO": "Coca-Cola Co/The",
                   "BRK.B": "Berkshire Hathaway Inc", "GS": "Goldman Sachs Group Inc/The", "BMY": "Bristol-Myers Squibb Co",
                   "TSM": "Taiwan Semiconductor Manufacturing Co Ltd", "NVO": "Novo Nordisk A/S", "BABA": "Alibaba Group Holding Ltd",
                   "UCG": "UniCredit SpA", "G": "Generali", "BMPS": "Banca Monte dei Paschi di Siena SpA", "RACE": "Ferrari NV",
                   "CRWD": "CrowdStrike Holdings Inc", "ARM": "Arm Holdings PLC", "DE": "Deere & Co", "UNH": "UnitedHealth Group Inc",
                   "SCHW": "Charles Schwab Corp/The", "MSTR": "Strategy Inc", "XOM": "Exxon Mobil Corp", "V": "Visa Inc"}
        from xn.na1 import Issuers
        reg = Issuers()
        for name in reports.values():
            reg.add(Holding(name, 0.01, country="US"))
        reg.add(Holding("Merck & Co Inc", 0.01, country="US"))
        reg.add(Holding("Merck KGaA", 0.01, country="DE"))
        reg.add(Holding("Leonardo DRS Inc", 0.01, country="US"))
        keys = funds.ugt_keys(reg)
        for ticker, name in reports.items():
            self.assertEqual(reg.name(keys[ticker]), reg.name(reg.key(Holding(name, 0.01, country="US"))), ticker)
        self.assertEqual(reg.name(keys["MRK"]), "Merck")
        self.assertEqual(keys["MRK"], reg.key(Holding("Merck & Co Inc", 0.01, country="US")))
        self.assertNotIn("LDO", keys)                     # Leonardo DRS is another company
        self.assertNotIn("NVDA", keys)                    # not in this registry


class Store(DataCase):
    def test_round_trip(self):
        c = Composition("IVV", "iShares Core S&P 500 ETF", "sec", "2026-09-30", "2026-11-25", index="S&P 500", holdings=[
            Holding("Apple Inc", 0.0712345678, lei="HWUPKR0MPOU8FGXBT394", isin="US0378331005", cusip="037833100", ticker="AAPL", country="US"),
            Holding("Cash", 0.001, equity=False)])
        funds.save(c)
        back = funds.load("IVV")
        self.assertEqual(back, c)
        self.assertIsNone(funds.load("QQQ"))
        # a name that could leave the folder of the funds is never read and never written
        for odd in ("../x", "^GSPC", "", "a/b", ".hidden", "X" * 30):
            self.assertFalse(funds.storable(odd), odd)
            self.assertIsNone(funds.load(odd), odd)
            with self.assertRaises(ValueError):
                funds.save(Composition(odd, "x", "sec", "2026-09-30", "2026-11-25"))
        self.assertTrue(all(funds.storable(ok) for ok in ("IVV", "BRK.B", "BF-B", "0P0000X", "X" * 24)))


if __name__ == "__main__":
    unittest.main()
