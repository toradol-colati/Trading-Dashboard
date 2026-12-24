# SMWA 1 - Who got it right

**Question.** Does the record of an author on a social network say who will be right next, and
from how many forecasts on? UGT keeps a register of the forecasts read on social networks and
scores each author at the deadline; the weight given to a record comes from a public collection
of labelled messages.

## Data

* **StockTwits 2008-2022** (public bucket `stocktwits-nyu`, files `symbol_sentiments`, 34 files,
  4.6 GB; paper "Comprehensive records of a financial social media platform"): for every message
  an author id, the symbols named, the label chosen by the author (bullish or bearish) and the day,
  without the time. 98,526,256 labelled messages name one symbol; one forecast per author, symbol
  and day leaves 43,061,126 forecasts of 956,406 authors (483,175 days with both labels dropped),
  86% bullish. The study uses the 700 most named symbols (31,100,166 forecasts).
* **Prices.** Tokens: DefiLlama coins chart, daily, the price at 00:00 UTC is the close of the day
  before. Shares, funds, indices: Yahoo (the study uses closes adjusted for splits only; the
  register uses closes adjusted for splits and dividends).
* **Register.** Forecasts entered by hand in the page: author, where, asset, direction, days,
  optional source, link and note (`exam-input/forecasts.json`, written only by the API).

Nothing of the collection enters the repository: `results/smwa1/history.json` holds counts,
correlations and quantiles, no author and no message.

## Rule of the study (`tools/smwa1_history.py`, constants at the top)

Fixed before any outcome was computed (commit `cad4935`):

* a forecast is a labelled message that names one symbol; one per author, symbol and day;
* entry at the close of the first session after the day of the message (the files give no time,
  so nothing the author knew can be inside the return);
* outcome after 1, 5 (main) and 20 sessions; right when the return in excess of the benchmark has
  the sign of the label (SPY for shares and funds, bitcoin for the other tokens, no benchmark for
  SPY, bitcoin, currencies, futures and indices). A symbol whose benchmark is missing has no outcome;
* an author is rated with at least 30 forecasts with an outcome on at least 10 different days;
* persistence: authors with at least 60 forecasts, first half against second half in order of time
  (rank correlation; hit rate in the second half of the best fifth of the first half).

Checks added after a first pass on the tokens alone, before any share price was available
(commit `533fcd8` and the following one; the first pass showed a split-half correlation of 0.19
that came from repeating one call while its outcome lasts):

* **pause**: the second half starts after the return windows of the first are closed
  (8, 13, 34 calendar days for 1, 5, 20 sessions);
* **history moved in time**: everything an author wrote keeps symbols, labels and distances in
  days and moves as a whole by 30-365 days, forward or backward. What is left is the persistence
  of repeating a call; skill is what the real record has more. 500 runs on the main horizon, 100
  on the others;
* **curve of the minimum record**: first N forecasts against the next N (N = 5 ... 200), with the
  pause, each row against its moved histories; a row is beyond repetition only below 5% divided
  by the number of rows;
* **net of the label**: hit minus the hit rate, in that month, of everybody with the same label
  on the same kind of asset; **net of the crowd**: hit minus the hit rate of the other authors on
  the same symbol in the same week;
* **weight of a record**: the rate after is predicted as the average after plus n / (n + k) times
  the distance of the author from the average before; k is fitted on a random half of the authors
  and judged on the other half (log loss), 21 times: median k;
* **traits** of the first half (share of bullish labels, share of forecasts on the most named
  symbol, share of forecasts that repeat symbol and label of the one before, forecasts a day)
  against the hits of the second half, also net of the label.

Token series are cleaned of holes and swaps of the source (a fall of more than 80% taken back
within a week, or the reverse); three series are cut where their identifier changed meaning.

## Results on 24 December 2026: tokens only

Yahoo refused the development machine (HTTP 429), so shares and funds have no price yet: 39
symbols, 2,756,076 forecasts (6% of the collection, from late 2019). Numbers at 5 sessions:

| | |
|---|---|
| forecasts with an outcome, authors | 2,682,988 · 180,739 |
| right against the benchmark, plain direction | 44.3% · 46.2% |
| rated authors | 19,971 |
| first half against second half, 9,810 authors | rank correlation 0.174; best fifth +2.7 points (2.3 - 3.1) |
| with a pause of 13 days | 0.156; +2.5 points |
| net of the label | -0.017 (not different from chance) |
| histories moved in time, 500 runs | mean correlation 0.180, 95th percentile 0.197: the observed one is reached by 74% of the runs |
| curve, N = 5 ... 200 | no row beyond repetition (closest: N = 100, 1.8% of the runs, against a threshold of 0.7%) |
| weight of a record, plain direction | k = 786 (680 - 846): at 30 forecasts a record weighs 3.7% |
| weight, against the benchmark | k = 305 (283 - 353): 9.0% |
| traits that hold net of the label | more bullish labels and more repeated calls: fewer hits after (rank correlations -0.04 and -0.05) |

Reading: who was right tends to be right again, but no more than when each history is moved in
time. What lasts is the outcome of a repeated call, not a skill in choosing direction and moment.
The numbers hold for tokens; the tool recomputes everything when share prices are present.

## Register in UGT (`xn/steps/smwa1_daily.py`)

* **Entry** at the first close after the forecast: for a token the close of the UTC day in which
  it was said, otherwise the first session after that day. **Deadline**: day said + days.
  **Exit**: first close on or after the deadline, at least one session after the entry. Right
  when the price moved in the direction said. The session of the current UTC day is never used.
* **Only prices that came after the registration count.** `fixed_at` (set by the API) is the
  moment from which asset, direction and days stand as they are: the creation, or the last change
  of one of the three. A forecast registered when its entry price already existed is scored from
  the registration on, and the page also shows the outcome from the day it was said; when more
  than half of its horizon had gone it stays in the register, out of the score.
* **One point per call.** The point goes to the source when the author repeats one; the same
  call (who, asset, direction) within 7 days counts once.
* **Estimate.** Hit rate pulled towards a coin: (k / 2 + hits) / (k + n), with k from the study
  (plain direction, main horizon); 10%-90% interval and probability of being above 50% from the
  same Beta distribution. Under 30 closed forecasts the page writes "troppo poche".
* **Against holding.** Mean change in the direction said and mean change of the same assets in
  the same windows: equal for who always says up.

Assets: the tokens of `xn/prices.py` (`UGT_ASSETS`, `TOKEN_IDS`), SPX, NASDAQ, DXY, EURUSD, GOLD
as in UGT, any other symbol as a Yahoo symbol. An asset without prices is shown as such; if no
asset has a price the step fails.

## Output

`out/smwa1/tab-registro.json` (register and outcomes), `tab-autori.json` (score of authors and
sources), `tab-regola.json` (the study: rule, persistence, moved histories, curve, traits,
weight, data and limits).

`results/smwa1/history.json`: `rule`, `counts`, `horizons.<h>` with `forecasts`, `authors`, `hit`,
`hit_raw`, `by_sign`, `by_class`, `by_year`, `authors_rated`, `rated_hit_quantiles`,
`rated_above_coin`, `rated_below_coin`, `persistence` (also `_raw`, `_crowd`, `_stance`, `_gap`),
`placebo`, `curve`, `weight`, `weight_raw`, and `traits` on the main horizon.

## Limits

Delisted symbols have no free prices: the study covers the survivors. The same holds for the
tokens, which are the ones UGT follows today: a token that disappeared in the meantime is outside.
Share prices carry no dividends. The labels are 86% bullish and the tokens of the sample fell against bitcoin for most
of the period, so the average forecast is wrong more often than right. The authors of the
register are not those of StockTwits and their horizons are longer: the weight is the starting
point available, not a property of who will be registered. The collection ends in 2022. The
score of the register covers the forecasts registered: when only some of an author's forecasts are
entered, it measures those and not the author.

## To reproduce

```
python3 tools/smwa1_history.py collect     # 34 files, 4.6 GB, resumable
python3 tools/smwa1_history.py prices      # tokens from DefiLlama, shares from Yahoo, resumable
python3 tools/smwa1_history.py analyse     # about 8 minutes on the tokens; fixed seed
```

The tool is not in the image of the service (`.dockerignore`): the service reads only
`results/smwa1/history.json`.
