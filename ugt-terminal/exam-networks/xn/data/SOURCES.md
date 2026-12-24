# Tables of this folder and where they come from

`na3_links.csv` is written by hand (docs/na3.md). The two tables of SMWA 3 are derived from
published archives by `tools/smwa3_build.py` (docs/smwa3.md); no text of any message and no name
of any person is in them. `smwa2_outlets.csv` is a classification written by hand (docs/smwa2.md).

## smwa2_outlets.csv

The sites of the financial press among those read by GDELT, with the class given by hand to each
(finance, crypto: kept by the study; press, mirror, auto, other: left out). Site names only.

The summaries of SMWA 2 in `results/smwa2/` are counts and shares computed by `tools/smwa2_build.py`
from two public sources: the StockTwits collection that accompanies "Comprehensive records of a
financial social media platform" (bucket `stocktwits-nyu`: ids, times, symbols and "important
words" of the messages; no text and no author is read) and the article lists of the GDELT Project
(`gdeltv3/gal`; the GDELT Project asks to be cited as the source). `topics.json` holds words and
pairs of words with their weights, never a title.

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
