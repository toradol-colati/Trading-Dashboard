# NA 3 - What falls if a stablecoin falls

**Question.** A token loses part of its value. Which protocols hold it, and how much of their
value goes with it? Which other tokens fall because they are a claim on those protocols, or are
created at par from the first one? What of this is among the positions entered in UGT? And
would the map have told, before two crises of the past, who was going to be hit?

## Data

* **DefiLlama, list of the protocols** (`api.llama.fi/protocols`, public): value, category, the
  token that stands for the value of a protocol (`assetToken`), the stablecoins it issues
  (`stablecoins`), a flag for compositions written in a unit of account
  (`misrepresentedTokens`).
* **DefiLlama, one protocol** (`api.llama.fi/protocol/<slug>`): `tokensInUsd`, the dollars of
  every token the protocol holds, by token symbol, day by day since 2019. The weekly step
  `na3_map` reads the last point of the 300 largest protocols (exchanges and chains excluded)
  and of the issuers named in the table of the links: one request a protocol, about one a
  second. An answer can weigh tens of megabytes (Curve: 75): it is reduced to the last point
  and deleted.
* **DefiLlama, stablecoins** (`stablecoins.llama.fi/stablecoins`, `/stablecoinprices`): symbol,
  peg, mechanism, dollars in circulation and price of 491 coins, and their daily prices. Read by
  the daily step `na3_daily`.
* **Links written by hand** (`xn/data/na3_links.csv`, 74 rows): what the source does not say.
  Each row has a kind, the dates between which it holds, a note and the document it comes from.
* **Positions of UGT** (API `/api/exam/feed/portfolio`, and the positions entered by hand in
  the section): only to show which of them are tokens of the map.

## Network

Nodes are protocols and tokens. Three kinds of link, read in the direction a loss travels:

| link | from | to | weight |
|---|---|---|---|
| holding | token | protocol that holds it | dollars held; as a share of the value of the protocol when protocols of different size are compared |
| claim | protocol | token it issues | a *share* of the value of the protocol, or a *debt* backed by it (dollars in circulation) |
| creation at par | token | token created by delivering the first one at par | none: the second cannot be worth more than the first |

Holdings come from the source. Claims come from the table written by hand, then from
`assetToken` (a share), then from `stablecoins` (a debt, with the dollars in circulation); a
token has one issuer, and a symbol named by several protocols is dropped and listed. Creation
at par comes only from the table.

## Cleaning (`xn/na3.py`)

* Symbols in upper case; the names of one asset are merged (`WETH` into `ETH`, a bridged
  `USDC.E` into `USDC`, ...: rows of kind `alias`), and the page of a token says what was merged.
* A composition is not used when the source flags it as written in a unit of account, when no
  token is published, when the tokens add up to more than twice the declared total, or when
  its last point is more than 3 days old. The protocol stays in the map with its value, but it
  neither loses nor passes losses: the simulated damage is understated for that part, and the
  page lists these protocols.
* A holding under 100,000 dollars goes into "other", the part of a protocol that never loses.
* A protocol does not hold the token it issues: the source counts the value of some protocols
  in their own token.
* A symbol used by several stablecoins goes to one of them only when it makes at least 90% of
  the dollars in circulation under that symbol; otherwise the token is not treated as a
  stablecoin, and the page says which coins share the symbol.
* Bridges stay in the network, because they pass losses to whoever holds the tokens they
  issue, but their losses are left out of every total of the damage: the same value shows again
  on the chain of arrival. The description of the map counts them (on 24 December 2026, 44.5 of
  the 177.6 billion dollars).
* A map is published only when it is whole: the protocols that could not be read are at most
  1% of the value of the selection and the positions are at least 500. Until then the pages
  keep the previous map, with its date.

## Propagation (`r/na3_lib.R`, function `na3_clear`)

Every token has a value `x`, 1 before the scenario. The tokens of the scenario are fixed at
1 minus their loss. Then, until nothing changes:

* a protocol is worth `A = sum of (dollars held x value of the token) + other`;
* with `D` its debt in circulation and `unseen = max(0, D - A0)` the collateral the source does
  not see (assumed intact), what is left after the debt is `cushion = max(0, A + unseen - D)`;
* a *share* token is worth `cushion / cushion before the scenario`;
* a *debt* token is worth, according to the rule:
  `clearing` (Eisenberg and Noe) `min(1, (A + unseen) / D)`: nothing is lost while the
  collateral covers the debt;
  `debtrank` (Battiston et al.; Bardoscia et al.) `cushion / cushion before`: the loss follows
  the margin used up, so a thin margin brings it quickly to 100%;
  `prorata` `(A + unseen) / (A0 + unseen)`: like a share of the collateral;
* a token created at par is worth no more than the token it is created from.

Values start from 1 and only go down, so the point reached is the greatest fixed point: no
loss that the accounts do not impose. Rounds: 0 the tokens of the scenario, 1 the protocols
that hold them, 2 the tokens that depend on those protocols or tokens and the protocols that
hold them, and so on. Uncovered debt is `sum of max(0, D - (A + unseen))` at the end.

The pages show `clearing` with creation at par ("a conti fatti") and, next to it, `debtrank`
("stima severa"), which is an upper reading of the same accounts and not a market price.

### Worked example (`tests/test_na3.R`, 29 checks)

```
MAKER holds USDC 60 and ETH 90; it owes 100 of DAI, which is created at par from USDC
POOL  holds DAI 50 and USDC 50; LP is a share of it
VAULT holds LP 40 and ETH 10;   VLT is a share of it
LEND  holds ETH 80 and DAI 20
```

USDC loses 20%. MAKER is left with 138, more than the 100 it owes. Without creation at par:
`clearing` leaves DAI at 1, LP is worth 90/100, VLT 46/50, and the protocols lose 8%, 10%, 8%,
0%; `debtrank` brings the cushion from 50 to 38 and DAI to 0.76; `prorata` gives 138/150 = 0.92.
With creation at par DAI follows USDC to 0.80: POOL loses 20 (10 of them at the second round),
VAULT 8, LEND 4. With USDC at zero MAKER is left with 90 against a debt of 100: DAI is worth
0.90 and 10 of debt are uncovered.

## Measures (`r/na3_contagion.R map`)

* Description: density, number of tokens per protocol and of protocols per token, concentration
  (HHI, share of the first token), share of the 10 most held tokens and of the stablecoins,
  by category.
* The graph of dependence (the three links above, directed): PageRank on the reversed graph,
  so that importance flows back to where the risk starts; betweenness; nodes reached;
  strongly connected components, which are the circular chains.
* Table of the damage: every token held for at least a million dollars loses 25%. Direct loss,
  loss at the second round, protocols that lose at least 5% of their value, tokens marked
  down, uncovered debt, with both rules.
* Does centrality tell the damage? Rank correlation of each measure with the total loss, with
  the loss at the second round (only among the tokens that have one) and with the number of
  protocols over 5%; the most central token against a token taken at random.
* Communities: Louvain on the bipartite network of the holdings (weight: share of the value of
  the protocol), fixed seed; agreement with the categories of the source (NMI).
* Similarity of portfolios: cosine between the vectors of the shares of two protocols.

**Against chance.** Tokens are swapped in pairs among the positions, 10 swaps a position: every
protocol keeps its number of tokens and its amounts, every token its number of holders, only
who holds what changes. 100 shuffled networks give mean and standard deviation of modularity
and of the mean similarity (with 20 the z of two nearly equal maps differed by half).

**Robustness.** The table of the damage is computed again on seven variants: the 200 and the
100 largest protocols, positions of at least a million, without bridges, without creation at
par, with `debtrank`, with `prorata`. For each: rank correlation with the reference, how many
of the first ten tokens stay, size of the second round against the reference.

## Map of 24 December 2026

301 protocols (38 of them without a usable composition), 1,282 tokens, 3,053 holdings, 177.6
billion dollars, of which 156.8 in identified tokens; stablecoins are 28% of them. Density 0.9%. The
median protocol holds 4 tokens and keeps 82% of its value in the first; 46% of the protocols
keep at least 90% in one token. 67% of the tokens are held by one protocol only; the 10 most
held make 74% of the value. Portfolios are more alike than chance: mean similarity 0.109
against 0.055 (z = 10.5). Louvain finds 49 communities with modularity 0.776, *lower* than in
the shuffled networks (0.848, z = -13.2): a few tokens held by everybody tie the groups
together. Agreement of the communities with the categories of the source: NMI 0.47. One
circular chain: DAI and USDS, each created at par from the other.

With a loss of 25% (`clearing`, creation at par, bridges out of the totals):

| token | direct loss | second round | protocols over 5% | tokens marked down |
|---|---|---|---|---|
| ETH | 10.14 bn | 2.67 bn | 47 | 20 |
| USDC | 3.05 bn | 0.59 bn | 58 | 14 |
| BTC | 0.45 bn | 2.43 bn | 27 | 20 |
| STETH | 1.52 bn | 0.04 bn | 7 | 9 |

Rank correlation with the total damage: dollars held 0.77, PageRank 0.71, sum of the shares
0.71, number of holders 0.44, betweenness 0.33; with the second round alone PageRank does best
(0.84) and betweenness worst (-0.11). The ranking of the tokens holds on every variant (rank
correlation 0.93 to 1.00, 9 or 10 of the first ten); the size of the second round does not:
0.35 times the reference without creation at par, 1.38 times with `debtrank`. It is the least
certain part of the result. A token taken at random does 55 million dollars of damage, the most
held one (ETH) 12.8 billion.

## Every day (`xn/steps/na3_daily.py`)

The price of every dollar stablecoin with at least 50 million dollars in circulation is read,
now and day by day for 90 days. A coin 0.5% under its peg is watched, 2% under is an alarm; a
coin without a price is listed as such and raises nothing. For the coins away from the peg the
map is asked what would fall if the price stayed there (at most five scenarios, and one
sentence instead of the tables when the effect is negligible). The tab Scenario is written
here too: the positions of UGT that are tokens of the map, the table of the damage and the
choice of a token, whose scenarios at 10, 25, 50 and 100% were computed by the weekly step.

## Would the map have told? (`tools/na3_history.py`, `results/na3/history.json`)

The map is rebuilt as it was on the eve of two crises, with what the source publishes for those
days; the token at the origin loses what it really lost; the result is compared with what
happened to the others. Day of the map, protocols, size of the loss, measures and terms of
comparison were written in the tool before looking at the outcomes.

**USDC, March 2023.** Map of 10 March 2023: the 300 largest protocols of that day plus the
issuers of the table (302 protocols, 832 tokens held, 2,166 holdings, 77.3 billion dollars, 79% of
it with a usable composition). USDC loses 12.4%, its lowest hourly price between 18:00 of 10
March and the end of 12 March (0.8767 on 11 March at 07:57 UTC). Compared: the other dollar
stablecoins with at least 10 million in circulation that day, within 5% of the peg and with
hourly prices: 24 (7 left out for lack of prices, 6 already off the peg). Observed fall: lowest
hourly price of the window against the price at the time of the map. Mean absolute error, in
percentage points:

| rule | all (24) | not known (15) | with a link (11) | rank correlation |
|---|---|---|---|---|
| `clearing`, creation at par | 6.1 | 7.2 | 4.7 | 0.12 |
| `clearing` | 7.4 | 7.8 | 7.5 | 0.07 |
| `debtrank`, creation at par | 13.8 | 19.3 | 21.5 | 0.09 |
| `debtrank` | 14.4 | 19.5 | 22.8 | 0.13 |
| `prorata`, creation at par | 6.2 | 7.4 | 5.0 | 0.12 |
| `prorata` | 7.3 | 8.0 | 7.4 | 0.12 |
| no map: all fall like USDC | 5.1 | 4.7 | 4.3 | |
| no map: none falls | 7.6 | 8.2 | 8.1 | |

"Not known": the hand-written links were compiled knowing how DAI, FRAX, MIM, GUSD, USDP,
LUSD, TUSD, USDT and USDD had ended; those coins are flagged and counted apart.

The map does better than "none falls" and worse than "all fall like USDC": in those days
nearly every dollar built on chain fell, also where the map knows no link (11 coins lost at
least 5% without a link that passes the loss: DOLA, PAI, TOR, ALUSD, MIM, USX, USDm, USD+, GUSD,
YUSD, USDP). DAI and FRAX are predicted at 12.4% against 11.3% and 12.1% observed, but only
with the creation at par, a link written after seeing that without it the fall of DAI was not
predicted: for the known coins the comparison describes, it does not prove. The cleanest
comparison is on the coins not known whose link is declared by the source, where the
prediction comes from the composition of the collateral alone: OUSD 7.4% predicted and 10.3%
observed, RSV 8.4% and 5.1%, USX 0% and 11.6%, UUSD 0% and 0.9%. `debtrank` puts OUSD and RSV
at 100%: it is an upper reading, as the pages say.

**Terra, May 2022.** Map of 7 May 2022: every protocol with at least 10 million dollars that
day and listed before it (422 protocols, 420 with an outcome; 879 tokens held, 2,732 holdings,
209.3 billion dollars, 71% of it with a usable composition). UST loses 87.6% and LUNA 100%,
what they lost between 7 and 14 May. Outcome: change of the value of the protocol between the
same days (median -33%: the whole market fell). Criteria: the loss predicted by the map, its
first round alone, the same with `debtrank`, with UST alone, and the size of the protocol.

| criterion | rank correlation | AUC, worst tenth | flagged and among the worst | AUC outside Terra (408) | AUC without UST or LUNA (362) |
|---|---|---|---|---|---|
| loss predicted by the map | 0.15 | 0.65 | 16 of 38 | 0.62 | 0.50 |
| first round only | 0.21 | 0.64 | 13 of 24 | 0.61 | 0.49 |
| `debtrank` | 0.03 | 0.61 | 16 of 38 | 0.58 | 0.46 |
| UST alone | 0.19 | 0.63 | 13 of 23 | 0.63 | 0.52 |
| size (the small first) | -0.12 | 0.47 | | 0.48 | 0.49 |

Flagged: predicted loss of at least 5%; worst: the 42 protocols with the largest fall. Of the
38 flagged, 16 are among the worst (3.8 expected by chance), and the 12 protocols with a
predicted loss over 70% lost between 55% and 100%. The ranking does better than size, weakly.
Nearly all of it comes from the first round, which is an accounting identity: who held UST or
LUNA lost with them. Among the 362 protocols that held neither, the map does not tell who fell
(AUC 0.50). The second round alone reaches 12 protocols: 9 through STETH, which is an error of
the model (the source gives Lido one balance sheet, with the ETH and the LUNA staked through
it together, while stETH was backed by the ETH alone), and 3 through aUST, the receipt of the
deposits in UST (Rhino.fi -56%, DAO Maker Vesting -64%, Annex +30%). At two weeks the AUC of the
map is 0.65.

**Declared.** A first run on a partial collection was looked at before the complete one. After
it: two name variants of Terra tokens entered the table of the links (`STADER-LUNAX`,
`BONDED-LUNA`), the chain name `Terra2` was added, each daily price is read at the nearest
day, and the token through which the second round arrives was added to the output. No measure
fixed in advance changed. The history of the source carries the symbols, the categories, the
flags and the lists of chains of today: a protocol born on Terra that later moved elsewhere,
like Anchor, counts as outside Terra.

`python3 tools/na3_history.py collect` reads the history of 3,455 protocols (one request a
second, about an hour, resumable), `stables` the coins and their prices, `analyse` builds the
two maps and writes the results (3 seconds). The weekly step turns the results into the tab
Verifica (`xn/na3_pages.py`, `history_blocks`); `tests/test_na3_history.py` checks every number
on a past built by hand.

## Output

`out/na3/tab-scenario.json` (positions, table of the damage, choice of a token),
`token-<id>.json` (one per token held for at least a million dollars: what it is, and its four
scenarios), `tab-parita.json` (distance from the peg, days under it, scenarios of the coins
away from it), `tab-verifica.json` (the two crises, robustness, coverage, protocols without a
usable composition, links used, symbols shared, links dropped), `tab-rete.json` (figure,
description, centrality against damage, communities, circular chains).

Each map is a folder `work/na3/maps/<date-time>/`; `work/na3/current.json` names the one in
use and the last two are kept. Tables for R, gzip CSV:

| file | columns |
|---|---|
| `protocols` | `protocol` slug of the source, `name`, `category`, `tvl` dollars (tokens kept plus `other`), `other` dollars without a usable composition or under the threshold, `bridge` 1 for a bridge, `usable` 1 when the composition is used |
| `holdings` | `protocol`, `token`, `usd` dollars held |
| `claims` | `token`, `issuer` protocol, `type` share or debt, `debt` dollars in circulation (debt only) |
| `par` | `token`, `source` the token it is created from at par |
| `tokens` | `token`, `id` name usable in an address, `held` dollars held by the protocols, `holders` number of protocols, `stable` 1 for a stablecoin of the source, `mechanism`, `peg` |

`map.json` holds the same network with the notes of the cleaning, `map_r.json` the result of
the R script, `scenarios_r.json` the scenarios, `falls.json` which tokens drag which.

## Limits

The source sees what sits in the contracts: loans and reserves off chain are invisible, and a
stablecoin backed by a bank account has no link in the map. Tokens are recognised by their
symbol. A missing link means that the map does not know it, not that it does not exist: 38
protocols (13.9 billion dollars) have no usable composition, and a claim on one of them passes
no loss (the page marks it). Caps on creation at par are not modelled: a token that can be
created at par follows the other one in full. A protocol with several products is one balance
sheet: a loss on one of them also reaches the tokens backed by the others (the case of Lido in
May 2022, above). Market prices can fall more, or less, than the value of the collateral says:
in March 2023 the plain guess "all fall like USDC" had a smaller error than the map.

The dated rows of the hand-written links were read again against documents on 24 December 2026.
Corrected: the module of USDD (open from 3 August 2022 with USDT, USDC added in the same month,
TUSD on 6 September 2022; the table said 12 October and had no row for TUSD, nor for the module
with USDC that USDD has had on Ethereum since September 2025) and the modules of Maker with USDP
(voted on 16-19 August 2021, in use from September) and GUSD (executed on 29 November 2021). No
correction crosses the day of one of the two maps of the past: the check above gives the same
numbers, and the map of March 2023 has one link more (USDD from TUSD), which moves nothing.
Confirmed to the month only: the module of Maker with USDC (December 2020), those of GHO (voted
at the end of January 2024; in May 2024 each took at most 500,000 dollars, a cap the model
ignores) and the closing of the modules with USDP and GUSD (between November 2023 and January
2024). Not read again: the dates of FRAX, FEI, renBTC, USDS and BOLD, and the rows without dates,
which say how a token is made. Each row carries its source.

## To reproduce

`python3 -m xn.runner --once na3_map` downloads the protocols (about 6 minutes at the first
run, then only what changed), runs `r/na3_contagion.R` (map with 100 shuffles: 10 seconds;
2,600 scenarios: 20 seconds) and writes the tabs; `--once na3_daily` takes a few seconds. The R
script alone: `Rscript r/na3_contagion.R <folder of a map> map`, or `scenarios <list.json>
<results.json>`. Random steps use fixed seeds.
