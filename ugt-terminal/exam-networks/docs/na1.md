# NA 1 - How much of the portfolio a news item touches

**Question.** A portfolio is made of a few ETFs and some shares held directly. Opening every
ETF into the companies it holds: how much of the portfolio is in each company, whatever the fund
and the broker it sits in? How much of it does a news item reach? What does a new fund add to
what is already there? And, on the funds themselves: which funds are the same thing under
different names, which companies does everybody hold, and what does a fund lose when the others
must sell?

## Data

* **SEC EDGAR, form N-PORT** (`www.sec.gov`, public; the SEC asks every client to declare a
  contact: an address typed in the tab Controllo, or the environment variable
  `SEC_USER_AGENT` of the server, never written in the repository). A fund registered in the United States reports every holding each month; the
  report of the last month of each quarter becomes public sixty days after the end of the
  quarter. For every line: issuer (name, LEI), CUSIP, ISIN, shares, value in dollars, share of
  the net assets; for the fund: net assets, monthly returns, monthly sales and redemptions of
  its own shares. Route: ticker -> series (lists `company_tickers_mf.json`,
  `company_tickers.json`) -> list of the filings -> `primary_doc.xml`. A report never changes
  once filed: it is kept on disk as read (a few hundred kilobytes instead of thirty megabytes).
* **Table of twins** (`xn/data/na1_twins.csv`, written by hand): the ETFs sold in Europe are
  not registered at the SEC. Each row gives the United States fund that follows the same index
  (`exact = 1`) or a close one (`exact = 0`, with a note that says what differs), or says that
  the fund holds no companies (gold).
* **Files of the issuers**: for a fund without a twin, the file of holdings published by the
  issuer (CSV or Excel) is uploaded in the tab Controllo; `xn/funds.py` finds the header row and
  the columns of name, ISIN and weight by itself, in four languages.
* **OpenFIGI** (`api.openfigi.com`, public, ten codes a request): CUSIP -> ticker, to ask a
  price for every United States share.
* **Yahoo Finance** (`query1.finance.yahoo.com`): closes of the positions, of the shares inside
  the funds (batch endpoint, twenty symbols a request) and of the funds, to bring the weights of
  a report to today; the exchange rate; the price of VT to move the value of the world market.
* **UGT**: news with the tickers it recognises, and the positions read from the brokers (step
  `feed`); the positions, the candidate funds and two settings entered by hand in the section.
* **Lists written by hand**: `xn/data/na1_universe.csv`, 64 large equity ETFs registered in
  the United States with the market each one is sold as; `xn/data/na1_market.csv`, the value of
  the float of the MSCI ACWI IMI index at one date; `xn/data/ugt_companies.csv`, the names under
  which the hundred companies recognised by UGT appear in the reports (written by
  `tools/na1_companies.py`; a test fails when UGT gains a company that is not there).

## From securities to companies (`xn/na1.py`)

Two securities belong to the same issuer when they share the LEI, the ISIN, the CUSIP or the
cleaned name (upper case, no punctuation, without the closing words that are not part of the
name: legal form, share class). Alphabet A and C are one company; the report of a fund and the
file of an issuer that writes names in capitals meet on the ISIN or on the name.

The name joins two groups only when it cannot be wrong. Two groups that carry different LEIs
are different companies with the same name (First Bancorp of Puerto Rico and of North Carolina;
Orion of Finland, of Korea and of Texas): they stay apart and the name belongs to the first.
Merck and Siemens, whose homonyms are large, keep the country in the name. Four companies
listed twice with two legal entities (Rio Tinto, Carnival, Investec, Ninety One) are the
exception written in `DUAL_LISTED`: two LEIs, one issuer.

## Opening the portfolio (`xn/steps/na1_funds.py`, `xn/steps/na1_daily.py`)

1. Every position gets a value in euro: the one entered by hand, or quantity times the last
   close, converted with the exchange rate of the day.
2. For each fund the composition is looked for in the uploaded file, in the report of the twin
   and in the report of the fund itself; with more than one, the most recent portfolio wins. A
   fund without any stays closed and the page says why.
3. The weights of a report are brought to today: each share with a price moves with its own
   return since the date of the report, the rest of the fund with what is left of the return of
   the fund (`refresh_weights`; when less than 2% of the fund has no price, the rest stays
   where it was).
4. True exposure to a company = what is held directly + position x weight, summed over the
   funds. Every euro is in one place only: in a company, or in the table of what is not opened
   (cash and derivatives of each fund, funds without a composition, crypto, gold).
5. A company at or above the threshold (5% of the portfolio by default) is flagged; the flag
   says when the direct position alone would not show it.
6. A news item reaches the companies it names, by the tickers of UGT or, for the companies UGT
   does not recognise, by the name in the title (`xn/names.py`); a news item on an index (S&P
   500, Nasdaq-100) reaches the whole fund that follows it. A bank, a rating agency or a large
   manager that the title names only as the author of a judgement on something else is not a
   company of that news (`xn/subjects.py`, the same reading as NA 2; rule and measure in
   `docs/na2.md`). The share of the portfolio reached counts every euro once. The order of the
   News page of UGT is not changed: the tab shows what it would add.
7. A candidate fund is compared with the portfolio: common part (sum of the smaller weights),
   weight of the fund in companies not yet held, concentration before and after a contribution.

## Checks of the daily part

* **Does a report rebuild the return of its fund?** The weights of a report, with the prices
  of every holding in the next one (value / shares; splits recognised), must give the return the
  fund states for the quarter, within one point. The tolerance was fixed before any report was
  read: the rebuilt return has no dividends (about 0.3 points a quarter for the S&P 500), and
  one point is narrow enough to catch a wrong fund, a wrong column or a wrong scale.
* **QQQ against the S&P 500.** From the two reports: share of QQQ in companies that are also
  in the S&P 500 fund, and common part of the two portfolios. Published figures, and the limits
  within which the count must fall, written in `xn/steps/na1_daily.py` before any report was
  read: about 95% (Morningstar, 24 February 2025; limit 3 points) and 51.7% with 86 holdings in
  common (stockanalysis.com, holdings of November 2026; limit 5 points). The tab says in red
  when the count is outside.
* **Names in the titles.** The matcher was run on the titles of the financial outlets collected
  for SMWA 2 (1,003,407 titles, 2021-2023), and samples of what it recognised were read by hand.
  - With the names of 230 large companies: 43,670 recognitions, 227 companies found. Of 400
    drawn at random, 10 were wrong (2.5%): five were a listed affiliate that carries the name
    of its parent (Samsung SDI, Tencent Music, Vodafone Idea, Hitachi Construction Machinery,
    Hitachi Chemical), the others a person (twice), a product, a name inside a longer one
    (twice). In another 24 (6%) the name is right but the company is the author of a judgement,
    not the subject ("Goldman Sachs says...").
  - With a list as long as a fund on a whole market (the 4,578 companies listed in the United
    States of the public table of the package investpy) and every company searched also by its
    first word: 404,926 recognitions, and the one-word names of small companies were mostly
    something else (Powell Industries was the chairman of the Federal Reserve 1,729 times;
    Carolina Financial the state; Post Holdings the verb of "Expected to Post Earnings").
  The rules of `xn/names.py` come from these two readings: the longer name wins and the rest of
  another name after a one-word name rejects it; a name shared by several companies goes to the
  one at least five times larger in the portfolio, otherwise to nobody; the name of one word is
  used only for the companies that weigh at least 0.02% of the portfolio (`SHORT_NAME_FLOOR`),
  the others are searched with their full name; names that are phrases of the language (Best
  Buy, New Gold, Renewable Energy Group without Group) need a word about companies after them.
  With the final rules and both lists together (4,608 names, the one-word name only for the
  230): 176,349 recognitions, 2,601 companies found. Of 300 drawn at random in the run before
  the last corrections, 5 were wrong (1.7%); three of them were then corrected (an affiliate
  that no fund holds, "US Energy Department", "Gold Resource Estimate"), two are of a kind that
  remains (see Limits). Each rule has its case in `tests/test_names.py`. The final rules were
  read once more on a sample never seen, for NA 2 and with its list of 379 large companies:
  of 300 recognitions none names something else, 2 are doubtful (`docs/na2.md`). With the long
  list of the names of a fund they were not read again.

## The network of funds (`xn/na1_study.py`, `r/na1_lib.R`, `r/na1_funds.R`)

Design and constants were fixed in the docstring of `xn/na1_study.py` before any report was
read.

* **Nodes and links.** Bipartite network: funds on one side, companies on the other; a link
  weighs the share of the net assets of the fund invested in the company. Funds: the 64 of the
  list, plus those through which the portfolio and the candidates are read.
* **Dates.** The last eight ends of calendar quarter for which at least four fifths of the funds
  have a report; a fund enters a date with its last report of the hundred days before (funds
  close their quarters in different months).
* **Overlap** of two funds: sum, company by company, of the smaller weight.
* **Confirmed link.** Random model: the most random bipartite network among those in which, on
  average, every fund holds as many companies as it really does and every company is held by as
  many funds (Bipartite Configuration Model: Saracco, Di Clemente, Gabrielli, Squartini 2015).
  For each pair of funds the number of companies in common is compared with its distribution in
  the model, a sum of independent binomials computed exactly (characteristic function and
  Fourier transform); the link is confirmed with Benjamini-Hochberg at 1% over all pairs
  (Saracco et al. 2017; on portfolios of funds, Gualdi et al. 2016). The same test on twenty
  networks drawn from the model, where no link is true, says how often it errs.
* **Families.** Louvain communities of the confirmed links weighted with the overlap, compared
  with the markets written by hand in the list (how many funds sit in a family whose most
  frequent market is theirs, next to the same count with the markets dealt at random among the
  same funds, 2,000 times: in a small family the most frequent market is somebody's by
  construction) and, between consecutive dates, with the normalised mutual information.
* **Crowding.** For each company: how many funds hold it, which share of the money of all the
  funds it gathers, which share of its float the funds of the network hold.
* **Forced sales** (Greenwood, Landier, Thesmar 2015; Fricke and Fricke 2021). A fund that must
  give back a share f = 10% of its assets sells that slice of every holding; the sale of a
  company, divided by the value of all its shares on the market, is the share of the float put
  on sale; the price falls by M times that share. M = 1 is the main rule (what index inclusions
  show for a single share: Shleifer 1986; Chang, Hong, Liskovich 2015), M = 5 the severe estimate
  (what Gabaix and Koijen 2021 find for the whole market). The size of a company comes from its
  weight in the funds that buy a whole market in proportion to the float (VTI, VXUS, VT, brought
  to the unit of VT with the median ratio on the companies in common); the value of the whole
  market from the float of the MSCI ACWI IMI index, moved to the date of the reports with the
  price of VT. With H the dollars of each company held by all the funds, the loss of the average
  dollar when all sell is f M sum(H^2 / size) / (total assets x value of the market). One round
  only. A company of which the funds would hold more than the whole float has a wrong size and
  leaves the count; the page says how many. Next to the scenario the page shows the quarterly
  flows the funds really had, from the same reports.

### Worked examples

`tests/test_na1.R` (53 checks): overlap, the random model against cases with a known
answer (equal degrees give one half; a company of all the funds; expected degrees equal to the
true ones on an arbitrary network), the sum of binomials against `pbinom` and against the list
of all cases, confirmed links on eight funds built in two groups, families, crowding, sizes,
forced sales on two funds and two companies (cross losses 136, 240, 120, 400), the whole script
on three dates and four hundred companies, the exclusion of the companies with an incoherent
size.

`tests/test_na1_study.py`: thirteen funds and seventy-one companies served by a false SEC, from
the reports to the page; the falls of the prices and the losses of the funds and of the
portfolio are computed again in the test with plain arithmetic and compared with what R gives.
`tests/test_na1_steps.py` does the same for the daily part on a portfolio of seven positions.

## Output

| tab | what it shows |
|---|---|
| Portafoglio | value, share opened into companies, true exposure by company with the paths it comes from, flags, the positions and how each is valued, what is not opened |
| Notizie | the news of the last 24 hours ordered by the share of the portfolio they reach, with the companies named and how they were recognised; the companies of the portfolio most named in the week |
| Prossimo versamento | each candidate and each fund held: common part with the portfolio, new companies, concentration and largest exposure after the contribution |
| Controllo | where the composition of each fund comes from, its date, the check on the return, the QQQ check, the companies of UGT not found, the upload of the files of the issuers |
| Rete | the network of funds, the funds of the portfolio in it, families, pairs, crowded companies, eight ends of quarter, forced sales, method and limits |

Steps: `na1_funds` (daily, and when positions, candidates or files change), `na1_daily` (after
the news feed and after `na1_funds`), `na1_study` (after `na1_daily`, heavy lane). Measured on a
list of the real size with false reports (64 funds, 11 reports each, 12,400 companies): two and
a half minutes the first night, a little more than one minute afterwards, 270 MB of memory.

## Limits

* The SEC could not be reached from the environment where the code was written: until the first
  run on the server, the route to the reports, the names of the fields of N-PORT and the size
  of the downloads are checked only against reports written by hand in the tests. The tab
  Controllo and the status of the steps say what the first real run finds.
* Reports are public sixty days after the end of the quarter: weights are brought to today
  with prices, but purchases and sales made by the fund since then are not seen.
* A European fund is read through a twin of the United States: the same index, not the same
  fund (sampling, cash, securities lending differ). Where the index is only close, the row says so.
* Names in the titles: a title that names a company with a word that is also a common word, a
  surname or a place is not recognised, by choice; nor is a small company named with one word
  only. What is recognised is wrong about twice in a hundred: the errors left are a listed
  subsidiary or a bottler with the name of the parent and common words after it (Coca-Cola
  Hellenic, Procter & Gamble Hygiene and Health Care), a small company whose whole name is
  inside the name of another that no fund holds (Range Resources and Silver Range Resources),
  a person with the surname of a company. To be named is not to be the subject: about six
  recognitions in a hundred were a bank or an agency quoted for its judgement on someone else;
  the rule of `xn/authors.py` takes away about six of ten of those and leaves the rest, and for
  every other company the distinction is not made (one named in passing counts as the subject).
* The samples of recognitions were read once, by the AI assistant that wrote the rules, and
  the rules were corrected on what the first readings showed: the rates above are of readings
  made while writing, except the last one. A second reading by another person was not made.
* The list of funds of the network is written by hand: the random model, the confirmed links
  and the families depend on who is in the list. Inside one network the portfolios can be up
  to three months apart.
* Index funds exchange their shares in kind with their dealers and are not forced sellers in
  the way a bank is. The rule says what a price would do if the shares given back were sold;
  it was not checked on an episode. The funds of the network are a part of the holders: the
  rest of the market does not sell here.
* The numbers describe a portfolio; they are not a recommendation to buy or to sell.
* From November 2027 the monthly reports become public: `REPORTS` in `xn/na1_study.py` then
  has to grow, or the eight dates will cover fewer quarters.

## To reproduce

```
SEC_USER_AGENT="<name> <contact>" python3 -m xn.steps.na1_funds     # or the address typed in the tab Controllo
python3 -m xn.steps.na1_daily
python3 -m xn.steps.na1_study          # runs r/na1_funds.R
python3 -m unittest tests.test_na1 tests.test_na1_steps tests.test_na1_study tests.test_sec tests.test_funds tests.test_figi tests.test_names
Rscript tests/test_na1.R
```
