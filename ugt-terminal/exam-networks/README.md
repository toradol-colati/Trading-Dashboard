# Exam networks

Seven projects for two courses, Network Analysis (NA 1-4) and Social Media and Web Analytics
(SMWA 1-3), that run inside UGT on its own news and positions. The section "Progetti d'esame"
of the interface shows them next to the two forecasting projects of `exam-projects/`
(addresses `#/esami/na/<n>/<tab>` and `#/esami/smwa/<n>/<tab>`). The section is read-only
towards the markets: it places no orders and it does not change the ranking of the News page.

| project | question | data |
|---|---|---|
| NA 3 | what falls if a token loses value: who holds it, who is hit at the second round, and whether the map would have told before two past crises | DefiLlama (protocols, stablecoins), links written by hand |
| NA 4 | which outlets publish the same texts, and how much of a "widely covered" story is one text | GDELT article lists, UGT news |
| SMWA 1 | whose forecasts read on social networks came true, and how much a record is worth | forecasts entered by hand, daily prices; StockTwits 2008-2022 for the rule |

(The other four are added to this table as they enter the service.)

## How it runs

One container (`exam-networks` in `docker-compose.yml`), no open port. `xn/runner.py` is the
scheduler: each project is a list of steps, a step is a Python module (`xn/steps/`) run as a
separate process with a time limit and its own log. Network analysis is done in R with igraph
(`r/`), called by the steps; Python only collects, cleans and writes the files the page reads.

* daily steps at 02:30 UTC, weekly downloads on Sunday at 02:30 UTC; a step that has never run
  starts at once;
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
address: it is read from the environment variable `SEC_USER_AGENT`, set only in the `.env`
file of the server and never written in this repository; without it the steps that read the
SEC stop with a message that says so.

Daily prices go through `xn/prices.py`: Yahoo for shares, funds, indices and currencies,
DefiLlama for tokens, one file per series in the cache. When a source refuses, the last valid
series is used and the page shows the date it stops at; after a refusal the other symbols of
the same run are asked once, without retries.

## Checks

```
python3 -m unittest discover -s tests -t .     # Python, no network
for f in tests/test_*.R; do Rscript "$f"; done # R: planted structures recovered, worked examples
```

Both run when the image is built: a failing test stops the build. Tests use small files written
by hand in the format of the real sources, never copies of real articles. Results that cannot
be recomputed on the server (long histories, hand checks) are in `results/` as summary tables
only: the repository is public, so it holds no market data, no article text and nothing about
positions.

Per-project notes, with definitions, data dictionary and how to reproduce the numbers:
`docs/na3.md`, `docs/na4.md`, `docs/smwa1.md`.
