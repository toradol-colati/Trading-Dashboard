# NA 2 - The news on A that moves B

**Question.** A news item names one company. Which other companies does it concern, because
they sell to it, buy from it or compete with it? The annual report of a listed company names
some of its customers, suppliers and competitors: read in all the reports, these statements
make a network. For a news item on A the section shows the companies tied to A, who states the
tie and in which sentence, and how much of the portfolio sits in them. Three things are then
asked of the network itself: is the reading right, do tied companies move together on the
market, and what shape do the statements have (who is named by many, whether competition is
mutual, whether two reports confirm each other, whether the groups the network forms are the
sectors).

## Data

* **SEC EDGAR, annual reports** (`www.sec.gov`, `data.sec.gov`, public; the SEC asks every
  client for a contact: the address typed in the tab Controllo of NA 1, or the environment
  variable `SEC_USER_AGENT` of the server, never written in the repository). Form 10-K, 20-F for a foreign company. Route: ticker -> registrant (the
  list of tickers published by the SEC) -> list of its filings -> main document of the most
  recent annual report, a page of HTML turned into text (`xn/edgar.py`). Amended reports are
  skipped; a 40-F (Canada) is a cover and is not read. A report never changes once filed: its
  text stays on disk.
* **List of companies** (`xn.na2.universe`): `xn/data/na2_universe.csv`, 343 large listed
  companies written by hand (ticker, name, other names), plus the companies UGT recognises:
  379 in all. A link is read only when the company named is in the list. A company of the list
  that files no annual report with the SEC (most foreign ones) can only be named by others.
* **Files of links**: a table `source, target, type[, note]` uploaded in the tab Legami adds
  links that no report states (`xn/links.py`).
* **UGT**: the news with the tickers it recognises (step `feed`); the portfolio opened into
  companies by NA 1 (`work/na1/exposure.json`).
* **Yahoo Finance** (`query1.finance.yahoo.com`): two years of daily closes of the companies
  of the list traded in the United States, for the test on prices.
* **EDGAR-CORPUS** (Loukas, Fergadiotis, Androutsopoulos, Malakasiotis, "EDGAR-CORPUS: Billions
  of Tokens Make The World Go Round", Workshop on Economics and Natural Language Processing
  2021; Zenodo, doi:10.5281/zenodo.5589195, CC BY 4.0): the annual reports of every year
  already cut into their items. The reports of fiscal year 2020 (6,955) were used to write the
  rules and to measure them. The service does not read it when it runs.
* **Titles of the financial press** (article lists of the GDELT Project, collected for SMWA 2):
  for the two measures on the names in the titles. No title is in the repository.

## Reading a report (`xn/na2.py`)

A link is written "A -> B, kind": A files the report, B is a company it names.

| kind | what the sentence must say | example of wording |
|---|---|---|
| customer | A sells to B, or B pays A | sales to B accounted for 12% of net revenue |
| supplier | A buys from B, or relies on B for something B does | we rely on B to manufacture our wafers |
| competitor | A competes with B | our competitors include B and C |

The text is read sentence by sentence. A cue is a group of words that states one of the three
relations, of two families. Before the name: words that open a list ("customers such as") or
end with a preposition whose object is the name ("sales to", "we rely on", "competes with"); a
name takes the nearest cue before it if it is within reach (200 characters for a list, 30 for
a preposition, 140 when a word like "including" opens a list in between; the names of a list
pass the cue to each other). After the name: "X is our largest customer", "X accounted for 18%
of net sales", "X manufactures ... for us". Words that tie a name to something else ("agreement
with", "investment in", "sold by") are searched in the same way and give no link. When cues of
two kinds reach a name and none is right before it, the name gets no link. A sentence about
something else in which a name can stand next to those words (a lawsuit, an acquisition, the
group of companies used to compare a share price or a salary, the competition to hire people)
is skipped whole, and so is a name that only describes something else ("issuers of Visa
cards") or follows a word that turns the statement round ("unlike", "other than").

The company named is found by its names (`xn/names.py`, prose mode); an acronym that the
report itself defines for something else is not the company.

A link has a direction, and says something about B as well: who names B as a customer is a
supplier of B. `xn.links.partners` reads every link both ways, so a company is tied to the
ones it names and to the ones that name it.

## How the rules were written and measured (`tools/na2_check.py`)

The protocol is in the docstring of the tool and was committed before any sentence of the test
half was read.

* **Two halves** of the reports of fiscal 2020. Development: more than 2,000 reports, from
  which samples of links were drawn and read while the rules were written. Test: never read.
* **Sample.** In the test half, two groups: the companies of the list (142 reports) and 600
  other companies drawn at random, smaller, to see whether the rules hold outside the reports
  they are used on. The rules state 562 links there. From each group 40 and 20 links per kind
  were drawn (all of them where fewer), each read in its sentence.
* **Judgement.** A link is right when the sentence says exactly that relation of that company.
  The sale of a business, an investment, a lawsuit, the customers or competitors of someone
  else, a relation given as ended, a homonym are wrong. A link in doubt is wrong.
* **Nothing was changed after the reading.** The number below is the precision of the rules in
  use; the errors found are their limits.

| reports of | kind | read | right | share | different sentences |
|---|---|---|---|---|---|
| companies of the list | customer | 28 | 24 | 86% | 24 |
| companies of the list | supplier | 40 | 34 | 85% | 26 |
| companies of the list | competitor | 40 | 40 | 100% | 29 |
| other companies | customer | 20 | 17 | 85% | 18 |
| other companies | supplier | 20 | 18 | 90% | 20 |
| other companies | competitor | 20 | 18 | 90% | 19 |
| all | | 168 | 151 | 90% | |

With a few tens of links per row each share has a margin of about ten points. Several links
can come from one sentence and then stand or fall together (last column).

The 17 errors, by kind of mistake: an item of a list of competitors read alone, where
"suppliers of ..." are the sellers of a market (three links, one sentence); a homonym (a brand
of the company that writes, an abbreviation, part of another company's name: three); a channel
read as a customer (advertising on a search engine, payment platforms: two); the maker of the
goods resold, or a payment service offered to customers, read as a customer (two); royalties
received read as a licence taken (one); a relation that holds only if an option is exercised
or a condition is met (two); reliance for information, the purchase of rights, the sales of a
brand that was sold (three); the competitors of another company (one). `results/na2/check.json`
keeps every judged link with its verdict and reason.

Two things were found afterwards, writing the command `reports`, and change nothing in the
table. The first group was recognised by name: three of its 142 reports are of a small
company with the cleaned name of a large one (Chase Corp, Target Group Inc., American
International Holdings Corp.); none of them states a link. One link of the first group was
drawn twice, from the two registrants of one report (United Airlines): the suppliers of that
group are 33 right of 39 different links. On the server a company is found by its ticker in
the list of the SEC, not by name.

What the measure does not give: how many links stated in a report the rules miss. The rules
were written to state little and be right; while they were developed each new draw of twenty
links still showed one to three new ways of being wrong for customers and suppliers.

## On the server (`xn/steps/na2_links.py`, weekly)

For each company of the list the most recent annual report is looked for, unless the one
already read is less than 300 days old; a new report is read once and its links stated; a
link that the report before already stated keeps the date since when it is known. A run reads
new reports for at most 150 minutes (the first run has some three hundred to read) and leaves
the rest to the next; after three companies in a row without an answer the SEC is left alone
until the next run. Without the contact no report is read: what is on disk stays in use and
the page says so.

The whole main document is read, not only the four items (business, risk factors, management
discussion, financial statements) on which the rules were measured: where the financial
statements stand changes from one company to another, and what the other items add is short.

A text shorter than 30,000 characters is marked «testo breve» in the tab Verifica. Of the 266
reports of 2020 read while the rules were written, half are longer than 292,000 characters and
8 are shorter than 30,000: none of the 8 states a link, while the shortest report above the
line that states some (IBM, 45,000 characters) states 13. A short text may be a document that
sends the reader to an exhibit, which is not read; the mark says that the missing links of
that company may be missing for this reason.

## The news of the day (`xn/steps/na2_daily.py`)

The step runs after the news feed, after the portfolio of NA 1, after a weekly reading and
whenever a file of links is uploaded.

* **Company of a news item.** The tags of UGT, for the companies UGT recognises, and the names
  of the list found in the title (`xn/names.py`). Strategy (MSTR) is taken only from the tag:
  its name is a common word of the titles.
* **Author or subject.** Banks, rating agencies and large asset managers (19 names,
  `xn.authors.JUDGE_NAMES`) are often named as the author of a judgement on something else
  ("Oil to reach 100 dollars, Goldman Sachs says"). One of them counts as a company of the news
  only if the title names it, and not only in a place where it is the author: followed by a
  verb of opinion on something else, or closing the title after a colon or a comma, with no
  word about its own affairs (`xn/authors.py`). The reading of a news item is in
  `xn/subjects.py`, used by NA 1 too: the same title gives the same companies in both.
* **Linked companies.** For each company of the news: its customers, suppliers and
  competitors, with who states each tie, in which report and with which sentence (one
  sentence, clipped, with the link to the report on the site of the SEC).
* **Share of the portfolio.** The share NA 1 computes for each linked company, ETFs opened. A
  company of the list is matched to an issuer of NA 1 by name; Merck and Siemens also by
  country. The "linked share" of a news item is the sum of those shares: how much portfolio
  sits in companies tied to the one in the news, not an estimate of what the news does to it.
  With a portfolio, only the linked companies held are shown.

The order of the News page of UGT is not changed: the tab shows what the links would add.

### Two measures on the titles (`tools/na2_authors.py`)

Both on the titles of financial outlets from November 2020 to August 2023; protocols in the
docstring of the tool, results in `results/na2/names.json` and `results/na2/authors.json`.

* **Are the words found in a title the company?** On 333,858 titles the names of the list are
  found 142,860 times, for 372 companies. Of 300 drawn at random and read: none names something
  else, 2 are doubtful (a fund or a subsidiary that carries the name).
* **Author or subject?** On the outlets UGT reads that GDELT follows as sites (Reuters,
  Bloomberg, BNN Bloomberg, Cointelegraph): 86,370 titles, 28,987 with a company of the list,
  5,158 of them (18%) with one of the 19 names. The rule was written on half of the days and
  frozen; on the other half 100 verdicts of each kind were read, a doubt counting as wrong:
  "author" is right 92 times in 100, "subject" 80 in 100. With the verdicts of the test half
  (671 author, 1,980 subject) this gives: one of those names is an author in 38% of its
  mentions; the rule takes away 61% of the author mentions; of the mentions kept 20% are still
  authors; 3.3% of the real subjects are lost. The rule was not changed after the reading.

## Do linked companies move together? (`xn/na2_study.py`, step `na2_study`)

The design was fixed in the docstring of `xn/na2_study.py` on 24 December 2026, before any
price was read. It runs after every weekly reading.

* **Panel.** Two years of daily closes (adjusted for splits) of the companies of the list
  traded in the United States; the codes of Borsa Italiana are left out, because Milan closes
  hours before New York. A company enters with a close on at least 90% of the days and a price
  that changed in at least 90% of the sessions.
* **Event.** Excess return = return minus the mean of the panel that day. A day is an event
  of A when the excess return of A is at least 3 standard deviations of its own.
* **Response.** Excess return of a linked company B on the same day and on the session after,
  signed by the event. Statistic: the mean response, by what B is for A (customer, supplier,
  competitor) and by horizon.
* **Comparison.** Each pair is redone 1,000 times with a random company in place of B on the
  same event: any company that no report ties to A; or one of the sector of B (major group of
  its SIC code) that no report ties to A, to tell a link from being in the same business.
* **Reading.** Twelve rows (three kinds, two horizons, two comparisons) read together: a row
  passes with a two-sided p below 0.05 / 12. A row with fewer than 30 pairs is not judged.

Related results on customers and suppliers: Cohen and Frazzini, "Economic Links and
Predictable Returns", The Journal of Finance 63(4), 2008; Menzly and Ozbas, "Market
Segmentation and Cross-predictability of Returns", The Journal of Finance 65(4), 2010. Both
work on monthly returns; here the question is narrower (the day of a large move and the
session after), because that is the horizon of the tab Notizie.

**Checked on made-up worlds** (`tests/test_na2_study.py`: 120 companies in four sectors, 500
sessions of independent noise, six shocks of 6% on forty companies). A partner that takes part
of the shock the same day is found that day and not the day after, and the reverse. With no
effect no row passes: over 150 such worlds, run once while the code was written, none of the
600 rows judged passed and a p below 0.05 came out in 3 to 6% of them. When a whole sector
moves with the company, the comparison with any company passes and the one within the sector
does not: that is what the second comparison is for.

No result on real prices exists yet: the place where the code was written cannot reach a source
of share prices. The first numbers are the ones of the server, shown in the tab Verifica.

## The network (`r/na2_lib.R`, `r/na2_links.R`, `xn/na2_net.py`)

Nodes: the companies with at least one link. A directed arc from who writes to who is named,
by kind; for the drawing and the groups, the undirected network of contacts, weighted with the
number of statements between two companies.

* **Most named**: for each kind, by how many companies a company is named.
* **Is competition mutual?** Among companies whose report was read: of the statements "A names
  B as a competitor", how many B returns. Compared with 100 random networks in which every
  company names and is named the same number of times (degree-preserving swaps of arcs: Maslov
  and Sneppen, "Specificity and Stability in Topology of Protein Networks", Science 296, 2002),
  and with 100 in which every company also names the same number of companies of each sector
  (two arcs exchange their targets only when the targets are of the same sector): among the few
  companies of one sector a statement is returned by chance more often, and the first
  comparison alone would count that as mutual competition.
* **Do two reports confirm each other?** A writes that B is its customer: does B, if its
  report was read, name A among its suppliers? Read from the supplier's side the pairs are the
  same, so a pair counts once; what differs is how many statements could be confirmed.
* **Groups and sectors.** Louvain communities of the contacts (Blondel, Guillaume, Lambiotte,
  Lefebvre, "Fast unfolding of communities in large networks", Journal of Statistical
  Mechanics 2008), compared with the sector the SEC gives to each company (major group of the
  SIC code) by normalised mutual information (Danon, Diaz-Guilera, Duch, Arenas, "Comparing
  community structure identification", Journal of Statistical Mechanics 2005). The term of
  comparison is the same measure on the communities of 100 random networks with the same
  degrees.
* **Drawing.** The large connected part with Kamada and Kawai ("An algorithm for drawing
  general undirected graphs", Information Processing Letters 31, 1989), the small parts in a
  grid at its side.

R is run again only when the links, the sectors or the scripts change.

**On the reports of fiscal 2020** (the command `reports` of `tools/na2_check.py` writes them
from the corpus as the weekly step keeps them; development and test half together): 266
companies of the list have a report, with 406 links (67 customers, 74 suppliers, 265
competitors) among 213 companies and 370 pairs; 184 companies are in one connected part.
Competition is returned 26 times in 202 (13%), against 1% in the random networks with the
same degrees (12 standard deviations) and 5% in those that also keep the sectors (5.5 standard
deviations); 114 of the 202 statements are between companies of one sector. Two pairs confirm each other (one writes that the other is a customer, the other
names it among its suppliers), out of 53 customers and 52 suppliers named that file a report:
a pair is the same seen from the two sides, so it is counted once. The 20 groups and the
sectors of 175 companies agree 0.61 on a scale from 0 to 1, against 0.34 in the random
networks (14 standard deviations). These are the numbers of five-year-old reports: the page shows the ones
of the reports read on the server.

## Output

| tab | what it shows |
|---|---|
| Legami | every link with its kind, since when it is known and the sentence it comes from; the files of links uploaded by hand and what was read in each |
| Notizie | the news of the last 24 hours on a company with links: the linked companies, what each is for the company of the news, who says so, the linked share of the portfolio; the companies most named in the week |
| Verifica | the hand check of the links with its errors, the two measures on the titles, the test on prices, the state of the report of every company of the list |
| Rete | the drawing, mutual competition, cross confirmations, groups against sectors, the most named companies |

Steps: `na2_links` (weekly, heavy lane, up to four hours), `na2_daily` (seconds: after the
feed, after NA 1, after a weekly reading, after an upload), `na2_study` (every night and after
a weekly reading: it keeps its result while the links are the same and the prices less than six
days old, so the links of an uploaded file enter the test the night after and the prices are
read once a week).

Tests: `tests/test_na2.py` (46: one case for every rule and guard), `tests/test_edgar.py`,
`tests/test_authors.py`, `tests/test_na2_steps.py` (a false SEC, from the reports to the four
tabs), `tests/test_na2_study.py`, `tests/test_na2.R` (34 checks on networks written by hand).
Sentences in the tests are written for the tests, not copied from reports.

## Limits

* The reading is right about nine times in ten, and less for customers and suppliers than for
  competitors; the kinds of error are listed above. What the rules miss is not measured.
* A report names few customers and suppliers: the accounting standard (ASC 280-10-50-42) asks
  a company to say when one customer makes a tenth of its revenue or more, not who it is.
  Competitors are named freely, and are two thirds of the links. The network is what
  companies choose to write, not the map of trade.
* Only companies of the list can be named, and only those that file with the SEC write.
  Samsung, TSMC or Nestle are named by others; what they say of others is read only where a
  20-F exists.
* The measure was made on reports of 2020 cut into items; the server reads the whole document
  of today's reports. The reader of the site of the SEC could not be tried from the place
  where the code was written: until the first run on the server it is checked only against
  pages written by hand in the tests.
* Tickers and names of the list were written by hand: the first run on the server says which
  ones the SEC does not know (tab Verifica).
* A link is as old as its report: up to a year, plus the time the weekly step takes to find
  the new one. A tie that ended is still shown until the next report omits it.
* Company of a news item: a company named only in the text and not recognised by UGT is not
  found; one named in passing counts as much as the subject; of the banks and agencies kept,
  one in five is still only the author of a judgement.
* The linked share adds the weights of all linked companies held, whatever the kind of tie and
  however weak. A company with many competitors has a large linked share by construction.
* The test on prices uses today's links on the two years before, takes a large move as a
  stand-in for a news item, and cannot say who moved first on the same day. Its panel is made
  of the companies of today's list that have prices for the whole period: a company that left
  the market in the two years, or was bought, is not in it.
* The readings by hand (links, names in the titles, author or subject) were made once, by the
  AI assistant that wrote the rules, with the verdict of the rules in view; a doubt counted as
  wrong. A second reading by another person was not made: `tools/na2_check.py sample` and
  `tools/na2_authors.py` draw the same samples again, and `results/na2/check.json` keeps the
  verdict given to every link.
* The numbers describe a portfolio and a network; they are not a recommendation to buy or to
  sell.

## To reproduce

```
SEC_USER_AGENT="<name> <contact>" python3 -m xn.steps.na2_links     # or the address typed in the tab Controllo of NA 1
python3 -m xn.steps.na2_daily          # runs r/na2_links.R
python3 -m xn.steps.na2_study
python3 -m unittest tests.test_na2 tests.test_edgar tests.test_authors tests.test_na2_steps tests.test_na2_study
Rscript tests/test_na2.R

# the hand check and the network of fiscal 2020, from EDGAR-CORPUS (2020.zip, 537 MB)
python3 tools/na2_check.py links 2020.zip <work dir>      # then sample, score: see the docstring
python3 tools/na2_check.py reports 2020.zip               # then the steps na2_links (no contact needed) and na2_daily
# the two measures on the titles (after tools/smwa2_build.py news)
python3 tools/na2_authors.py names
python3 tools/na2_authors.py counts
```
