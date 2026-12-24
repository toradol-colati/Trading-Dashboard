# Tables of this folder and where they come from

The tables called "written by hand" here and in `docs/` (`na1_universe.csv`, `na1_twins.csv`,
`na2_universe.csv`, `sic_groups.csv`, `na3_links.csv`, `smwa2_outlets.csv`) were written by the AI
assistant that built these projects. No second person compared them row by row with a source: the
first run on the server says which tickers the SEC does not know, the dated rows of `na3_links.csv`
carry the document they come from, and the rest is to be read before it is relied on.

`na3_links.csv` is written by hand (docs/na3.md). The two tables of SMWA 3 are derived from
published archives by `tools/smwa3_build.py` (docs/smwa3.md); no text of any message and no name
of any person is in them. `smwa2_outlets.csv` is a classification written by hand (docs/smwa2.md).

## Tables of NA 1

`na1_universe.csv`: 64 equity ETFs registered in the United States, chosen by hand among the
largest, with the market each one is sold as (the term of comparison of the families found in the
network). Tickers only.

`na1_twins.csv`: for the ETFs sold in Europe, the fund of the United States that follows the same
index or a close one, written by hand from the names of the indices published by the issuers; the
rows with `exact = 0` carry a note that says what differs.

`na1_market.csv`: the value of the float of the MSCI ACWI IMI index at one date, as published by
MSCI on the page of the index (one number, with its date).

`ugt_companies.csv`: the names under which the companies recognised by UGT appear in the reports of
the funds, written by `tools/na1_companies.py` from the list of the recogniser of UGT.

`common_words.txt`: the words written in small letters at least five times in the titles of the
financial outlets read for SMWA 2 (article lists of the GDELT Project; single words, no title).

Read when the service runs and never stored in this repository: the N-PORT reports of the funds
(SEC EDGAR, `www.sec.gov`, public), the codes of OpenFIGI (`api.openfigi.com`), daily prices (Yahoo
Finance). The two published figures used by the QQQ check are quoted with source and date in
`xn/steps/na1_daily.py`.

## Tables of NA 2

`na2_universe.csv`: 343 large listed companies, written by hand: ticker, name, other names under
which a report or a title can call the company (separated by "|"). With the companies recognised by
UGT it is the list of the companies a link can name (docs/na2.md). Tickers and names only; the
first run on the server says which tickers the SEC does not know.

`sic_groups.csv`: 72 major groups of the Standard Industrial Classification of the United States
(the first two digits of the code the SEC gives to who files), with a short name in Italian written
by hand after the title of each group. A group that is not in the table is written with the
description the SEC gives to its companies.

Used to write and to measure the rules, and not stored in this repository: EDGAR-CORPUS (Lefteris
Loukas, Manos Fergadiotis, Ion Androutsopoulos and Prodromos Malakasiotis, "EDGAR-CORPUS: Billions
of Tokens Make The World Go Round", Workshop on Economics and Natural Language Processing
(ECONLP), 2021, 13-18, doi:10.18653/v1/2021.econlp-1.2; archive on Zenodo,
doi:10.5281/zenodo.5589195, licence Creative Commons Attribution 4.0 International). From the
annual reports of fiscal year 2020, `results/na2/check.json` keeps counts and, for each link read
by hand, the company that filed, the company named, the kind, the verdict and its reason: no
sentence of a report. `results/na2/names.json` and `results/na2/authors.json` are counts on the
titles of the article lists of the GDELT Project: no title.

Read when the service runs and never stored in this repository: the annual reports of the companies
(SEC EDGAR, `www.sec.gov` and `data.sec.gov`, public) and two years of daily prices (Yahoo Finance).
One sentence of a report is shown in the page next to the link read from it, with the address of
the report; it is kept in the data volume of the server only.

## smwa2_outlets.csv

The sites of the financial press among those read by GDELT, with the class given by hand to each
(finance, crypto: kept by the study; press, mirror, auto, other: left out). Site names only.

The summaries of SMWA 2 in `results/smwa2/` are counts and shares computed by `tools/smwa2_build.py`
from two public sources: the StockTwits collection (bucket `stocktwits-nyu`: ids, times, symbols and
"important words" of the messages; no text and no author is read) and the article lists of the GDELT
Project (`gdeltv3/gal`). `topics.json` holds words and pairs of words with their weights, never a
title. The summary of SMWA 1 in `results/smwa1/` comes from the same collection (table
`symbol_sentiments`: day, symbol, label and a number in place of the author).

The collection accompanies Xingji Li, Nasser Alansari and Aaron Kaufman, "StockTwits: Comprehensive
records of a financial social media platform from 2008 to 2022", Journal of Quantitative
Description: Digital Media, 2025, doi:10.51685/jqd.2025.020 (the article is under the licence
Creative Commons Attribution-NonCommercial-NoDerivatives). The readme of the collection says it is
there to replicate the paper and gives no licence for the data: nothing of it is copied here, only
counts and shares computed on it.

## smwa3_pumps.csv

Derived from the archive that accompanies Ahmed Mahrous and Roberto Di Pietro, "PumpSense:
Real-Time Detection and Target Extraction of Crypto Pump-and-Dumps on Telegram", 2026 IEEE
International Conference on Blockchain and Cryptocurrency (ICBC), doi:10.1109/ICBC67748.2026.11575494;
archive on Zenodo, doi:10.5281/zenodo.19616802. Taken from it: for the messages the authors labelled as pump
announcements, the group, the time, the exchange, the pair and their note. Added here: the time in
UTC (the clock of each group is found from the prices), the grouping of the announcements of
several groups into one pump, and for the pumps on Binance the jump of the price and the multiple
of the volume at the announced minute, from the public archive of Binance.

The archive is under the MIT licence:

    MIT License

    Copyright (c) 2026 Ahmed Mahrous

    Permission is hereby granted, free of charge, to any person obtaining a copy
    of this software and associated documentation files (the "Software"), to deal
    in the Software without restriction, including without limitation the rights
    to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
    copies of the Software, and to permit persons to whom the Software is
    furnished to do so, subject to the following conditions:

    The above copyright notice and this permission notice shall be included in all
    copies or substantial portions of the Software.

    THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
    IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
    FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
    AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
    LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
    OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
    SOFTWARE.

## smwa3_bounties.csv

Derived from Karolis Zilius, Tasos Spiliotopoulos and Aad van Moorsel, "A Dataset of Coordinated
Cryptocurrency-Related Social Media Campaigns", Proceedings of the International AAAI Conference on
Web and Social Media 17(1), 2023, 1112-1121, doi:10.1609/icwsm.v17i1.22219; archive on Zenodo,
doi:10.5281/zenodo.7813450, licence Creative Commons Attribution 4.0 International
(https://creativecommons.org/licenses/by/4.0/). Changes made: of
each campaign thread only the number, the dates of the first and last post, the category, the
counts of replies, views, registrations and reports, the kinds of work paid and the names of the
tokens are kept; the names are brought to upper case without punctuation, and the ones that appear
in more than five campaigns are dropped as common words. Users, titles and texts are not read.

## Sources read while the service runs

Nothing of these is stored in this repository, except what the last column says.

| source | what is read | what the source asks, and what the service does | kept here |
|---|---|---|---|
| SEC EDGAR (`www.sec.gov`, `data.sec.gov`) | N-PORT reports of the funds, annual reports, lists of who files | public filings; programs must declare a contact and stay under ten requests a second: the address typed in the page is declared, and a step sends at most four requests a second (two steps can run at a time) | nothing |
| OpenFIGI (`api.openfigi.com`) | the ticker of a CUSIP | free without a key up to ten codes a request and twenty-five requests a minute: one request every 2.6 seconds, a code found is never asked again | nothing |
| DefiLlama (`api.llama.fi` and its sister hosts) | protocols and what they hold, prices of tokens, stablecoins | public API without a key: one request a second per host | the summary of the check on two past crises (`results/na3/`) |
| The GDELT Project (`data.gdeltproject.org`) | article lists (GAL files): title, opening, site, language, time | free for any use with a citation and a link to https://www.gdeltproject.org/: the pages of NA 2, NA 4 and SMWA 2 carry both | counts, single words, names of sites; no title |
| Yahoo Finance (`query1.finance.yahoo.com`) | daily closes of shares, funds, indices and currencies | it offers no interface for programs: the addresses its own pages use are read, for personal use, one series a request or twenty when many are asked, with pauses, under the name of the service and never under the name of a browser; when it refuses, the pages keep the last valid series and say where it stops | nothing |
| Binance (`data.binance.vision`, market data API) | minute prices of the spot pairs | public archive of the exchange, no key | for each pump, the jump of the price and the multiple of the volume at the announced minute (`smwa3_pumps.csv`) |
| MSCI | one published number: the value of the float of an index at a date | quoted with source and date | that number (`na1_market.csv`) |
| UGT | news and positions, through its own API inside the compose network | - | nothing: no article, no position |
