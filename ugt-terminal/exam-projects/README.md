# Exam projects

Two university projects that run inside UGT on the same data: `bayesian/` (Bayesian
Econometrics) and, later, `pbf/` (Predictive Business and Finance). Both forecast the
one-day-ahead density of the daily return of the nine assets of the news watchlist and are
scored with the same rules (`common/scoring.R`). The section "Progetti d'esame" of the UGT
interface (button ESAMI in the header, address `#/esami`) shows the results; it is read-only
and places no orders.

## Data (`data/`)

`collect.py` (Python standard library) downloads 5-minute closing prices:

| assets | history | last days |
|---|---|---|
| BTC, ETH, SOL, SUI | Binance public archive | Binance daily files, REST API |
| SPX, NASDAQ, DXY, EURUSD, GOLD | HistData 1-minute bars (zip per year, per month in the current year) | Dukascopy 1-minute candles (one file per day) |

Dukascopy throttles series of requests after a few files, so it serves only the days not yet
published by HistData. Each UTC day comes from one source, recorded in
`raw/<ASSET>/manifest.csv`. Index, dollar index, currency and gold quotes are broker/CFD
quotes, not exchange data. HistData documents its times as EST without daylight saving, but
they are UTC-5 only in the European winter and UTC-4 in the European summer (checked against
Dukascopy, whose candles HistData reproduces exactly); `collect.py` converts them to UTC
accordingly. Market data are never committed: the repository is public.

`build_daily.R` turns the bars into `daily/<ASSET>.csv` (date, close, r, rv, nbars):

* trading day: the UTC day for crypto; the day ending at 17:00 New York time (daylight saving
  included) for the other assets, so Sunday evening belongs to Monday;
* `r` = close-to-close log return in percent; `rv` = sum of the squared 5-minute returns;
  the first 5-minute return of a day starts from the previous close, so Monday's `rv` includes
  the weekend gap and the 5-minute returns add up exactly to `r`;
* a day with less than half the usual bars is merged into the next day;
* the 5-minute return across a change of source is set to zero;
* isolated bad ticks are dropped (rule Q4 of Barndorff-Nielsen, Hansen, Lunde and Shephard,
  2009: more than 10 mean absolute deviations from the median of the 50 surrounding closes);
* bars before the `start` of `assets.csv` are ignored. DXY starts on 2019-01-01 because the
  HistData file of the dollar index holds the Dow Jones index until 14 December 2018.

```
python3 data/collect.py --root DIR [--assets BTC,SPX] [--from 2018-01-01] [--pause 3]
cd data && Rscript build_daily.R DIR
```

## Common evaluation

Window: from 1 January 2021, or from the 501st day of the asset if later (SOL, SUI).
A model gives, for each day, its predictive density of `r` as a mixture of normal or Student t
components (`common/scoring.R`), scored by log score, CRPS, PIT and value at risk at 1% and 5%.
Forecasts of log RV given as location, scale and degrees of freedom are turned into such a
mixture by `mix_logrv()`. The Bayesian evaluation reads the PBF forecasts, if present, from
`pbf/output/forecasts_logrv.csv` (columns asset, model, date, m, s, df: forecast of log RV of
that date made the day before).

## Bayesian project (`bayesian/R/`)

Run from `bayesian/R` with `EXAM_DATA=DIR` (folder with `assets.csv` and `daily/`):

| script | content |
|---|---|
| `1_regression.R` | conjugate Normal-Inverse-Gamma regression of log RV: sequential, rolling, OLS comparison, prior sensitivity |
| `2_tests.R` | Bayes factors: day-of-week effect (fractional BF), value-at-risk coverage with local and non-local priors |
| `3a_jpr_simulation.R` | replication of the sampling experiment of Jacquier, Polson and Rossi (1994) |
| `3b_sv_assets.R` | SV and SV-t on the nine assets: full-sample posterior, out-of-sample forecasts |
| `3c_jpr_checks.R` | checks of 3a where the posterior of delta is wide: chains started at the truth, long chains, posterior on a grid with a particle-filter likelihood (after 3a, about 40 minutes on 4 cores) |
| `4_evaluation.R` | common scores, value-at-risk tests of every model (regressions, HAR-t: Student t return scaled by the regression forecast, SV, SV-t), Bayesian model averaging |
| `5_decision.R` | weekly two-action decision on the accumulation plan |
| `daily.R` | daily update of all of the above, then `export_ugt.R` (files of the UGT page) |

Tables go to `bayesian/output/`, figures to `bayesian/figures/` (both rebuilt, not committed).
`bayesian/results/` keeps the table of `3a_jpr_simulation.R` and the means published by JPR: the
experiment takes hours and the daily service does not rerun it, so the UGT page reads this copy.

## On the server

The `exam-projects` service of `docker-compose.yml` runs `pipeline.sh` at start and then every
day at 00:30 UTC, on the volume `exam-data` (raw data, daily series, outputs, logs). The API
reads that volume read-only (`/api/exam/bayesian/summary`, `/api/exam/bayesian/asset/<ASSET>`,
`/api/exam/status`). The page shows the time and outcome of the last run, so a failed run is
visible, and labels each model's value-at-risk coverage from the Bayes factor with the non-local
prior (Part 2). The first run rebuilds the history and the out-of-sample replay, which takes a few
hours on the server; later runs take minutes. A day that a source does not serve (network error,
file not yet published) is skipped and retried at the next run. When it is filled in, the series
changes from that day on, so the saved SV and SV-t forecasts are recomputed from the
re-estimation before it (kept as they were, they would be paired with the wrong days from there
on). Their state after each block of days is kept in `bayesian/output/part3_progress/`: a run
interrupted by a power cut resumes from there instead of starting again.

The section has one tab per project. Bayesian: overview of the next-day forecasts, detail of each
asset (charts of the evaluation window, value-at-risk test path, model weights, posterior), model
comparison across assets, weekly decision with an adjustable loss ratio, replication of JPR. The
PBF tab lists `pbf/output/ugt/summary.json` when it exists (same format: `assets` with
`data_through` and `models` with `model`, `sd`, `var1`, `var5`, `logscore`, `days`); until then it
says that the project has no results. The section is loaded only when opened and is isolated
from the dashboard: an error in it is shown in place and leaves the rest of UGT untouched.

```
cd ~/ugt/trading-dashboard/ugt-terminal && git pull && docker compose up -d --build exam-projects api ui
```
