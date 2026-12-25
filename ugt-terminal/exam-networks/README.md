# Exam networks

Seven projects for two courses, Network Analysis (NA 1-4) and Social Media and Web Analytics
(SMWA 1-3), that run inside UGT on its own news and positions. The section "Progetti d'esame"
of the interface shows them next to the two forecasting projects of `exam-projects/`
(addresses `#/esami/na/<n>/<tab>` and `#/esami/smwa/<n>/<tab>`). The section is read-only
towards the markets: it places no orders and it does not change the ranking of the News page.

| project | question | data |
|---|---|---|
| NA 1 | how much of the portfolio is in each company once every ETF is opened, how much of it a news item reaches, what a new fund adds; and, on 64 funds, which are the same thing under different names, which companies everybody holds, what forced sales would cost | SEC N-PORT reports of the funds, files of the issuers, OpenFIGI, daily prices; UGT news and positions |
| NA 2 | which companies are tied to the one in the news as customers, suppliers or competitors, who says so and in which sentence, how much of the portfolio sits in them; and whether tied companies move together on the market | annual reports filed with the SEC (10-K, 20-F), links added by hand, daily prices; UGT news and the portfolio opened by NA 1 |
| NA 3 | what falls if a token loses value: who holds it, who is hit at the second round, and whether the map would have told before two past crises | DefiLlama (protocols, stablecoins), links written by hand |
| NA 4 | which outlets publish the same texts, and how much of a "widely covered" story is one text | GDELT article lists, UGT news |
| SMWA 1 | whose forecasts read on social networks came true, and how much a record is worth | forecasts entered by hand, daily prices; StockTwits 2008-2022 for the rule |
| SMWA 2 | when the press starts writing about an asset, whether StockTwits was already talking about the same thing, by type of news and by topic | StockTwits 2021-2023 (times, symbols, important words), GDELT article lists of the financial press; UGT news for today |
| SMWA 3 | whether a token was the target of organised pumps, which groups announce together, and what the signs of a pump look like on the prices of the tokens followed today | announcements of 43 Telegram groups 2017-2023 (PumpSense), promotion campaigns on BitcoinTalk, minute prices of Binance |

## How it runs

One container (`exam-networks` in `docker-compose.yml`), no open port. `xn/runner.py` is the
scheduler: each project is a list of steps, a step is a Python module (`xn/steps/`) run as a
separate process with a time limit and its own log. Network analysis is done in R with igraph
(`r/`), called by the steps; Python only collects, cleans and writes the files the page reads.

* daily steps at 02:30 UTC, weekly downloads on Sunday at 02:30 UTC; a step that has never run
  starts at once; a step can also have no time of its own and run only after the steps it
  reads (the network of funds of NA 1). The test on prices of NA 2 starts every night and after
  the reports are read, and keeps its result while the links are the same and the prices less
  than six days old;
* two lanes: weekly downloads never delay a recalculation after a value entered in the page,
  which starts within seconds;
* a failed step is retried with growing pauses; meanwhile the page keeps the last valid
  result, with its date and the reason of the failure. Nothing is ever filled with invented
  data: when UGT is in mock mode the first step refuses to read it.

Volumes: `exam-net-data` (results, caches, logs; the API mounts it read-only) and
`exam-input` (what is entered by hand in the page: written only by the API, read-only here).

Files for the page are in `/data/out/<project>/`: `tab-<name>.json` holds the blocks of a tab
(numbers, tables, texts, bars, series, networks: see `xn/blocks.py` and
`ui/src/exam/net/types.ts`). Network coordinates are computed in R; the page only draws them.
`/data/status.json` holds the state of every step.

## Outside sources

All requests go through `xn/http.py` (retries, pause between requests per host, cache on disk).
The client identifies itself with a generic name. The SEC asks automated clients for a contact
address. It is typed once in the page (NA 1, tab Controllo): the API keeps it in the volume of
the inputs and gives back only its first letter and its domain; the history of the inputs
records that it changed, not what it is; the service puts it in the requests to the SEC and
nowhere else (`xn.http.sec_user_agent`). The environment variable `SEC_USER_AGENT` of the
`.env` file of the server is the other way to give it. The address is never written in this
repository. Without it the steps that read the SEC stop with a message that says so, and the
two that read it first (`na1_funds`, `na2_links`) run again as soon as it is typed.

Daily prices go through `xn/prices.py`: Yahoo for shares, funds, indices and currencies,
DefiLlama for tokens, one file per series in the cache. When a source refuses, the last valid
series is used and the page shows the date it stops at; after a refusal the other symbols of
the same run are asked once, without retries.
Yahoo offers no interface for programs: the service reads the addresses its own pages use,
under its own name and never under the name of a browser. If Yahoo stops answering to that
name, shares, funds and indices lose their prices and the pages say so.

Minute prices of the Binance spot pairs go through `xn/binance.py`: the public archive of the
exchange (one file per pair and day, kept once downloaded) and, for the hours the archive does
not hold yet, its market data API (no key; `XN_BINANCE_API=off` turns that reading off).

## Operation

Times and memory were measured on the development data in December 2026 (peak of a step with
everything it starts, R included). The steps that read the SEC and Yahoo could be measured only
on files written for the tests: their first real run is the one on the server.

| step | time | memory |
|---|---|---|
| `feed`, `na1_funds`, `na1_daily`, `na2_daily`, `na4_copies`, `smwa1_daily`, `smwa2_daily` | about 1 s each | 35-50 MB |
| `na2_links` with the reports already read | under 1 s (the first run reads about 300 annual reports: one or two hours) | 40 MB |
| `smwa3_daily` | 2 s | 80 MB |
| `na3_daily` | 2 s | 170 MB |
| `na3_map` (weekly) | 25-30 s | 400 MB |
| `na4_outlets` (weekly) | 50 s on 8 days of GDELT | 1.3 GB on 8 days, 1.8 GB on the 14 it keeps |

* Memory. One light and one heavy step run at a time, so the worst moment is about 2 GB. The
  server gives the container 3 GB (`mem_limit`, in the override file of the server). R uses two
  threads, every step runs at low priority. A fund report of 67 MB and 100,000 lines is read in
  3.4 s with 25 MB above the size of the document; a register of 20,000 forecasts is read in
  about a second.
* Disk, what stays the same size: the GDELT files (a day and a half of raw files, 175-200 MB, and
  14 day tables), two maps of NA 3 (25 MB), one file of prices per series, the results for the
  page (17 MB), the logs (1 MB and one older file per step: 28 MB at most).
* Disk, what grows and is never deleted: minute prices of the followed tokens (one file per pair
  and day: 15-40 MB a year per token), the reports of the SEC as compressed text (about 300
  annual reports and 250 fund reports a year: some tens of MB, estimated from the size of single
  files), the daily copy of the News ranking (`work/feed`, 50 kB a day), the files uploaded in
  the page (700 kB each at most; a replaced file stays) and the history of what was typed. At
  the present size of the lists this is well under 1 GB a year.
* `cache/` can be emptied with the service stopped: everything in it is downloaded again (the
  reports of the SEC at the price of a first run). `work/feed` and the volume of the inputs hold
  the only things that exist nowhere else.
* Start. The service removes the temporary files an interruption left behind (older than a
  day), forgets the state of steps that no longer exist and runs again the steps it was stopped
  in. A step removes the page of a token that is no longer followed.
* A night without network. A host is left alone after two requests without an answer: the night
  costs about two minutes per unreachable host, every step ends with its reason and the page
  keeps the last valid results.
* Health. `/data/status.json` is rewritten every minute; the health check of the compose file
  and the page call the service stopped when the file is older than five minutes.
* What is typed. The API takes changes only from the UGT page (same origin), 120 a minute, and
  holds 300 positions, 20,000 forecasts, 30 candidates, 40 tokens and 40 files. An uploaded
  file is read with limits (200 columns; a part of an Excel file is opened only if it is under
  40 MB once decompressed; the XML reader refuses entities that multiply). A name that comes
  from outside (a ticker, the code of a filing, the name of a protocol) becomes part of a path
  only if it matches a strict pattern.

## Checks

```
python3 -m unittest discover -s tests -t .     # Python, no network
for f in tests/test_*.R; do Rscript "$f"; done # R: planted structures recovered, worked examples
```

Both run when the image is built: a failing test stops the build. Tests use small files written
by hand in the format of the real sources, never copies of real articles. Results that cannot
be recomputed on the server (long histories, hand checks) are in `results/` as summary tables
only: the repository is public, so it holds no price series, no article or message text, no
name of any person and nothing about positions. `xn/data/` holds the tables the service needs
when it runs (the links of NA 3 written by hand; for SMWA 3 the registry of the announced
pumps and the table of the campaigns; for NA 1 the list of funds, the table of twins and the
lists of words of the name matcher; for NA 2 the list of companies and the names of the
sectors), with sources and licences in `xn/data/SOURCES.md`.

Per-project notes, with definitions, data dictionary and how to reproduce the numbers:
`docs/na1.md`, `docs/na2.md`, `docs/na3.md`, `docs/na4.md`, `docs/smwa1.md`, `docs/smwa2.md`,
`docs/smwa3.md`.
