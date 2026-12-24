# SMWA 3 - Real enthusiasm or coordinated push

**Question.** When a small token jumps, is it a crowd that discovered it or a group that agreed
on the minute? UGT keeps a registry of the pumps announced by Telegram groups, checks it against
the minute prices, and reads on the tokens followed today the footprint those pumps left.

## Data

* **Announcements.** Archive that accompanies Mahrous and Di Pietro, "PumpSense: Real-Time
  Detection and Target Extraction of Crypto Pump-and-Dumps on Telegram", IEEE ICBC 2026 (Zenodo,
  doi 10.5281/zenodo.19616802, MIT licence): 283,017 messages of 43 Telegram groups, from June
  2017 to April 2023, each labelled by the authors as a pump announcement or not, with exchange,
  pair and a note. 2,246 are labelled as announcements. Only group, time, exchange, pair and note
  are read; the text of the messages is in the same files and is never read into anything.
* **Promotion campaigns.** Zilius, Spiliotopoulos, van Moorsel, "A Dataset of Coordinated
  Cryptocurrency-Related Social Media Campaigns", ICWSM 2023 (Zenodo, doi
  10.5281/zenodo.7813450, CC BY 4.0): 15,869 campaign threads of BitcoinTalk, 2016-2022. Of each
  campaign are kept dates, counts, what is paid and the names of the tokens; no user name.
* **Prices.** Public archive of Binance, one file of minute rows per spot pair and day
  (`xn/binance.py`); the last hours, for the tokens followed, from its market data API.

Both archives are large zips (1.9 and 7.5 GB) read through byte ranges: only the tables needed
are downloaded. The repository holds two tables (`xn/data/smwa3_pumps.csv`,
`xn/data/smwa3_bounties.csv`), the summary `results/smwa3/study.json`, and the references with
the licence notices in `xn/data/SOURCES.md`. A list of about 1,100 confirmed pumps named in the
plan (La Morgia et al.) is published only as a code repository and was not used.

## Clocks of the groups (`xn/pumps.py`: `vote`, `clock`)

The time of a message is written without a zone and it is not UTC: it is the clock of whoever
exported the group, a whole number of hours ahead. Grouping announcements before correcting it
turns one pump announced by two groups into two pumps an hour apart.

For each announcement on Binance the shift between -14 and +14 hours is looked for at which the
five-minute volume of the pair is highest. The announcement votes when that volume is at least
twice the second best and the price rises at least 5% (854 clear votes on 1,032 announcements).
The clock of a group in a year is the hour voted by at least four announcements out of five,
with at least three votes; with too few votes in a year, the nearest year or all the years of
the group. 27 groups get a clock from the prices. An announcement of a group without one takes
the hour of a pump of the same pair, already placed, that falls a whole number of hours away
(19 announcements); 138 announcements stay with the day only.

Hours found: UTC+2 for 1,274 announcements, UTC+3 for 704, UTC+1 for 40.

## Registry (`tools/smwa3_build.py registry`, `xn/data/smwa3_pumps.csv`)

Of 2,246 labelled announcements, 84 are cancelled pumps, 3 are not pumps for the authors' own
note, 3 name no coin (two labels needed repair: one pair written the other way round, one made
of two currencies of account). After the clock, the announcements of the same pair on the same
exchange within ten minutes are one pump: **1,387 pumps of 596 tokens**, 1,249 with the hour.
Binance 529, YoBit 431, Cryptopia 189, Bittrex 92, KuCoin 56, Hotbit 45. 934 are announced by
one group only, the most crowded by 11; 251 pairs are pumped more than once (RDN/BTC 25 times).
Of the pumps with the hour, 83% start on the hour and 9% on the half hour.

Columns: `id`, `day`, `time` (UTC, empty without a clock), `clock`, `exchange`, `base`, `quote`,
`groups`, `flags` (early, late, futures), and for the pumps checked `jump`, `volume`, `shown`,
`peak`, `peak_minutes`, `after_30`; `unchecked` says why the others have no numbers.

## Check: are the announced pumps in the prices?

Design written in the tool before computing (docstring of `tools/smwa3_build.py`).

* Pumps on Binance, spot: 529, less 21 on futures, 28 without a usable clock, 4 without prices:
  **476**. All quoted in BTC.
* The hour of an announcement never comes from its own pump: the clock of the group is found
  again without the announcements of the same pair within a day.
* Two numbers at the announced minute: the jump (highest price of the five minutes that follow
  against the price two minutes before) and the multiple of the volume (the same five minutes
  against the usual five minutes of the pair between 25 hours and 1 hour before).
* Yardstick: the same two numbers for the same pair with the minute moved by 3 to 12 hours,
  before and after (9,471 moved times). A pump shows when both pass the 99th percentile of the
  moved times: jump over 3.7%, volume over 14.4 times. 0.14% of the moved times pass both.

**407 of 476 show, 85.5%** (the plan asked for 8 in 10): 72% in 2018, 79% in 2019, 94% in 2020,
99% in 2021, 77% in 2022 (13 pumps). Median jump of those that show 19.4%, volume 539 times.

The 69 that do not show (table added after the first run): 24 have no jump within twelve hours
before or after; 16 have it a whole number of hours away (the clock is wrong for that
announcement); 15 within ten minutes (announcement repeated late); 14 elsewhere. One group,
Binance Trading 360, has 23 of them.

**The buyer** (407 pumps). In the hour before the announcement the price had already risen 2%
or more in 37% of the pumps, against 8% of the moved times. The top comes in the first minute
in half of the cases and within two minutes in 79%: +20.8% in the median. Who buys at the close
of the announcement minute has, in the median, -2.9% after 5 minutes (72% lose), -7.1% after 30
(87%), -8.3% after 60 (91%), -13.1% after a day (92%); one minute later, -6.0% after 30 (89%).
Whether a pump shows is known five minutes after the purchase: on all the 476 checked pumps,
those that do not show included, the median after 30 minutes is -5.5% and 85% lose.

**The crowd.** One group: 246 pumps, 78% show, median jump 10%. Two or three: 169, 91%, 20%.
Four or more: 61, all show, 43%. Rank correlation between groups and jump 0.41.

## Finding a pump without knowing the hour

The day of each pump and four control days of the same pair (7, 14, 21, 28 days before, dropped
when another registered pump of the pair is within a day: 1,746 days) are read minute by minute
on a grid of 25 pairs of thresholds. An episode is a run of minutes above both, closer than an
hour; a pump is found when its minute falls inside one, with ten minutes of slack.

Rule of choice, fixed before: most pumps found with at most one false episode every 100 control
days, on the pumps before 2021; then read on the later ones.

| jump 20%, volume 20 times | pumps | found | control days | false episodes | per 100 days |
|---|---|---|---|---|---|
| before 2021 (choice) | 361 | 35% | 1,362 | 13 | 1.0 |
| from 2021 (check) | 115 | 81% | 384 | 14 | 3.6 |

The cap does not hold out of sample. Lower thresholds find more and raise false episodes with
them (5% and 10 times: 83% found, 25 per 100 days); the whole grid is in the tab Verifica.

**Signs on an episode** (`pumps.signs`), 218 pump episodes against 27 control episodes:

| sign | pumps | other sudden jumps |
|---|---|---|
| starts within a minute of the hour or half hour | 92% | 30% (10% by chance) |
| at least half of the jump given back within the hour | 98% | 93% |
| price already up 2% in the hour before | 36% | 63% |

Only the round hour separates. The jump given back is what any sudden jump does; the run-up is
more frequent in the other jumps than in the pumps. With 27 control episodes these shares are
rough, and part of the control episodes at the round hour are with every likelihood pumps of
groups the archive does not cover.

## Size of the pairs (`tools/smwa3_build.py sizes`)

The size of a pair is its median daily volume in dollars over the calendar month before the
pump (volume in BTC times the price of BTC of each day), for the 476 checked pumps. "Small" is
under the 90th percentile of the pairs pumped before 2021: 572,259 dollars a day. Before 2021
the median pumped pair trades 197,689 dollars a day (361 pumps, 90% under the limit by
construction); after, 334,198 dollars (115 pumps, 67% under the limit). The yardstick is every
BTC-quoted pair of Binance in the same 54 months (175 pairs in a median month, 26,136 monthly
files tried): 48% of them are under the limit too. The fixed limit therefore separates little.
What the numbers do say is where the groups choose: the announced pair is, in the median, more
traded than only 16% of the BTC pairs of its month. Pumps that show at the announced minute and
pumps that do not have about the same size (225,648 and 254,520 dollars).

## Network of the groups (`r/smwa3_lib.R`, `r/smwa3_groups.R`)

Nodes: the 34 groups with at least one pump with the hour. Two groups share a pump when both
announce it. A link is kept when the shared pumps are more than chance gives two groups with
that activity in the same days: among the days in which both are active, each pump is drawn
without replacement (hypergeometric test, level 1% divided by the 412 pairs tested).

200 pairs of groups share at least one pump; **18 links** are kept, among 15 groups. With the
groups shuffled among the announcements of the same year (20 runs) 0.05 links are kept on
average, at most 1. Louvain on the shared pumps: 5 communities, modularity 0.57, 82% of the
shared pumps inside a community.

Inside a link, who writes first: Crypto Ninja Official before Alt the Way in 126 of 143 shared
pumps, by 2 seconds in the median; Binance Crypto Pumps before Binance Crypto Pump Signals in
71 of 71, by 22 seconds; Mega Signals Group before Hit Pump Angels in 29 of 29. Other pairs
write in the same second. A group that always follows by some seconds repeats the first; two
that write together are fed by the same hand. The archive says nothing of who that is.

19 groups have no kept link: with 43 groups collected, whoever announces with groups left out
looks alone.

## Campaigns on BitcoinTalk (`tools/smwa3_build.py bounties`, `xn/data/smwa3_bounties.csv`)

15,869 threads, 6,711 with token names, 6,411 kept; a name that appears in more than five
campaigns is a common word and is dropped (104 names). 7,699 names remain. Paid most often:
Twitter 2,283 campaigns, Telegram 1,684, Facebook 1,676, translations 1,439, signatures 1,294.
The page of a token lists the campaigns that name its symbol, with a link to the thread: the
match is on the name alone, and the same symbol is used by different projects (PEPE has a
campaign in 2021, two years before the coin of that name was listed).

Of the 596 tokens of the registry, 120 have at least one campaign with the same name, and in 85
of them the campaign starts before the first pump. With a match on the name alone this is a
lead to open from the page of the token, not evidence that paid promotion and pumps share a
hand.

## Every night (`xn/steps/smwa3_daily.py`)

Followed: the tokens of the news watchlist, the crypto positions (from the brokers or entered
by hand) and the tokens added in the tab Cerca (`exam-input/tokens.json`). For each the step
looks for the pair Binance trades (against USDT, FDUSD, USDC, then BTC), reads the minute prices
of the last 30 days (a day is downloaded once) and the last hours from the market data API, and
lists the sudden jumps with the thresholds chosen above and the three signs, with the same code
the study used. A token Binance does not trade is shown as such and looked for again after a
week. A token that cannot be read does not stop the others; if none is read the step fails,
after writing the tabs of the archive. Adding a token starts the step within seconds.

## Output

`out/smwa3/tab-cerca.json` (registry numbers, list of tokens), `token-<SYMBOL>.json` for every
token of the registry and every followed token (pumps announced, campaigns, sudden jumps of
the last 30 days), `tab-segni.json` (followed tokens today; the signs with their false alarms),
`tab-gruppi.json` (network, groups, links), `tab-verifica.json` (check, buyer, grid, clocks,
limits).

`results/smwa3/study.json`: `source`, `clocks`, `events`, `check` (with `by_year`, `misses`),
`buyer`, `crowd`, `scan` (`grid_before`, `grid_after`, `chosen`, `signs`, `episode`), `groups`,
`size`, `network` (`facts`, `groups`, `links`, `communities`), `bounties`.

## Limits

The registry covers 43 groups and stops in April 2023: a token that is not there is not clean,
and today's groups are not in it. Minute prices exist only for Binance: for the other
exchanges the registry says that a symbol was announced, nothing of what happened. The match
is on the symbol: on different exchanges, or years apart, a symbol can be another coin; the
page says so when the pumps precede the listing of today's pair.

Thresholds and signs come from small pairs quoted in BTC between 2018 and 2022. On the tokens
followed today, mostly large and quoted in dollars, a sudden jump is rare and is to be read as
an anomalous minute, not as proof of a hand behind it. The labels are those of the authors of
the archive: they were not checked message by message.

## To reproduce

```
python3 tools/smwa3_build.py rows        # 43 files read from the archive on Zenodo, about a minute
python3 tools/smwa3_build.py minutes     # 7,788 daily files of Binance, about 50 minutes
python3 tools/smwa3_build.py registry    # about a minute
python3 tools/smwa3_build.py sizes       # 26,136 monthly files, about an hour
python3 tools/smwa3_build.py network     # R
python3 tools/smwa3_build.py bounties    # one table of 311 MB read from the archive on Zenodo
```

The tool is not in the image of the service (`.dockerignore`): the service reads the two tables
and `results/smwa3/study.json`.
