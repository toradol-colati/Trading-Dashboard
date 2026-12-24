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
  reads (the network of funds of NA 1, the test on prices of NA 2);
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

Minute prices of the Binance spot pairs go through `xn/binance.py`: the public archive of the
exchange (one file per pair and day, kept once downloaded) and, for the hours the archive does
not hold yet, its market data API (no key; `XN_BINANCE_API=off` turns that reading off).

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
