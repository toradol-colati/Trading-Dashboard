# SMWA 2 - News that is new, or already old

**Question.** When the financial press starts writing about an asset, had StockTwits already
been talking about it, and about the same thing? If so, by how many hours, and for which kinds
of news? UGT gives a news item a freshness that falls to zero in 48 hours from its publication:
the study asks whether that clock should start earlier for some kinds of news.

## Data

* **Messages.** Public collection of StockTwits that accompanies "Comprehensive records of a
  financial social media platform" (bucket `stocktwits-nyu`). Table `feature_wo_messages` (248
  files, 31 GB): id, time and symbols of each message. Table `msg_info` (66 files, 14 GB): three
  "important words" for each message, present for about a third of them. No message text and no
  author is read.
* **Titles.** Article lists of GDELT (`gdeltv3/gal`), 1,005 days read through `xn/gdelt.py`.
  Only the financial press: 156 candidate sites classified by hand in
  `xn/data/smwa2_outlets.csv` (by the AI assistant that built the project, once, with no second
  reader); classes finance and crypto are kept (110 sites), press releases, chains that
  republish agency copy and stories written by a program are left out.
* **Assets.** Titles are tagged with the recogniser of UGT itself (`worker-nlp`), plus oil, silver
  and natural gas read from the words of the commodities section: 123 assets (6 macro, 11
  crypto, 4 commodities, 102 companies). Messages: the StockTwits symbols listed in `xn/smwa2.py`.

Period: February 2021 (first month in which GDELT reports a time of the article different from
the time of reading) to August 2023 (last whole month of the collection); the 63 days before are
read for the usual levels of the messages and of time B below. Declared times exist from February
2021 only, so the usual levels of time A come from the period itself and its bursts are looked for
from 15 March 2021. 30,682,125 (message, asset) rows; 779,911 titles read once, 570,353
from kept outlets, 134,903 with a declared time.

## Design, fixed before any lead was computed

It is written in the docstring of `tools/smwa2_build.py`, with the date of each later addition.

* **Time of a title.** A, "declared": the time GDELT reports for the article, for the outlets
  whose clock passes a check (51 of 110). B, "read": the time of the GDELT file in which the
  title first appears; late by construction, shown to say how much of a lead is that delay.
* **Burst.** An hour with at least 5 titles (or messages) and at least 3 times the usual count
  of that hour of the week (median of the 8 weeks before, at least 6 of them in the data). Burst
  hours at most 6 hours apart are one episode, which starts at its first hour.
* **Lead.** Hours between the start of an episode of news and the start of the nearest episode
  of messages on the same asset, within 24 hours before or after. Classes: messages first, same
  hour, news first, a burst of messages already running, none. A median lead is one of the leads
  observed: with an even number of pairs, the lower of the two in the middle.
* **Yardstick.** The same pairing with the start of the news moved by 1 to 8 weeks, back and
  forward (16 copies, same hour of the week). A row passes when the observed share of "messages
  first" is above all 16 copies; it is judged from 30 episodes.
* **On the calendar.** An episode whose titles name, in at least half of the cases, an event with
  a known date (results, central bank meeting, data release). The rule uses the others.
* **Rule for today's news.** By type, from time A and the episodes off the calendar. A type gets
  a correction only if it passes on the whole period and in both halves (split 16 May 2022);
  the correction is net share x median lead, in hours, added to the age of the news.

Three additions, each made before the numbers it governs were computed and dated in the docstring:

1. **Panel of outlets** (after the monthly counts per outlet, before any burst). GDELT does not
   read the same outlets throughout: Reuters is read until the end of 2021 and again from March
   2023, Benzinga leaves for a year and a half and comes back five times larger, CNBC, Barron's
   and Kitco appear in 2023. An outlet that enters looks like a burst for the eight weeks the
   usual level takes to follow it. Each series uses the outlets read in every month (at least 10
   titles) with no month above 3 times their median month or below a third: 13 outlets for time
   A (83,046 titles), 27 for time B (263,158). All kept outlets are two rows of the sensitivity.
2. **Same thing** (before reading any word of a paired burst): numbers of the comparison of
   words, below.
3. **Topics** (after the first results, before any topic): built on the episodes of time B,
   because time A gives 85 episodes in all.

## Results

**Main rule** (time A, panel): 85 episodes of news in two and a half years, 83 off the calendar.

| off the calendar | episodes | messages first | at moved times (mean, highest) | news first | median lead |
|---|---|---|---|---|---|
| all | 83 | 46% | 27%, 37% | 14% | 13 h |
| equities | 52 | 46% | 25%, 40% | 8% | 13 h |
| commodities | 27 | 44% | 30%, 48% | 26% | 14 h |
| crypto | 4 | - | - | - | - |
| macro | 0 | - | - | - | - |

Equities pass on the whole period; their halves have 26 episodes each, under the 30 asked.
**By the rule fixed before, no type gets a correction.**

**Sensitivity** (all types, off the calendar). The excess of "messages first" holds with ratio 5
(43% against 17%), floor 3 (1,569 episodes, 37% against 29%), the other definition of a burst, the
peak hour, time B (2,237 episodes, 38% against 31%), a window of 48 hours, messages with at most
three symbols, all kept outlets. It does not hold with ratio 2 (40% against 37%) and **with a
window of 12 hours (20% against 19%)**: the excess is made of leads between 12 and 24 hours.
Time A is thin and its outlets are mostly commentary, which writes the next morning about the
evening before.

**Same thing?** Words of the titles of the first two hours of the episode of news against the
important words of the messages of the first two hours of the paired burst. A word is three
letters or more, lower case, without the final s when it has five letters or more; a title or
message counts a word once; weight
(1 + log count) x log((1 + documents) / (1 + documents with the word)), documents = bursts and
episodes of the asset; cosine. A pair speaks of the same thing when it is more alike than 95% of
the same titles against bursts of messages of the asset more than 7 days away (at least 20).
By construction 5% of unrelated pairs pass; the pairs at the moved times give 6-8%.

| off the calendar | pairs judged | same thing | at moved times | episodes preceded by messages on the same thing | at moved times (mean, highest) | median lead of those pairs |
|---|---|---|---|---|---|---|
| time A, all | 32 | 25% | 8% | 9.6% | 1.8%, 6.1% | 13 h |
| time B, all | 716 | 23% | 6% | 7.3% | 1.6%, 2.1% | 4 h |
| time B, equities | 243 | 41% | 7% | 15.3% | 1.3%, 2.3% | 3 h |
| time B, crypto | 43 | 42% | 11% | 16.7% | 2.9%, 5.7% | 3 h |
| time B, commodities | 220 | 11% | 6% | 3.6% | 1.7%, 2.5% | 4 h |
| time B, macro | 210 | 10% | 6% | 2.7% | 1.6%, 2.1% | 10 h |

One episode of news in seven on a company, and one in six on a token, was preceded by a burst of
messages on the same thing; for macro and commodities almost none. With time B the median lead
of those pairs is 3-4 hours, and GDELT reads an article 2-3 hours after it is out (median of
the declared times): on the true clock little is left. The important words exist for 28% of
the messages of the bursts (10% to 41% by quarter); 34,306 of 42,585 bursts have at least one.

**Topics** (`results/smwa2/topics.json`). BERTopic on the 15,939 distinct titles of the first two
hours of the 2,328 episodes of time B. Names of the assets are taken out of the titles, and so
are the words an outlet puts in at least a fifth of its titles (its name at the end of a title:
in the first run three topics were named after an outlet). No pretrained language model can be
downloaded where this runs: the embedding is TF-IDF reduced to 100 dimensions, a configuration
the library documents; UMAP, HDBSCAN (smallest topic 40 titles) and c-TF-IDF as in the library,
seed 1. 124 topics, 14% of the titles outside every topic. An episode takes the topic of most
of its titles when at least half have one. 25 topics have 30 episodes off the calendar; 8 pass
(a topic with no lead at all passes once in 17, so one or two of 25 are expected by chance),
among them "musk, twitter, sells" (54% against 19%), "crypto, crash, sec" (51% against 26%),
"000, got, employees" (50% against 26%), "opec, output, meeting" (50% against 32%). The topic
of quarterly results has 19 of its 42 episodes on the calendar and too few off it to be judged.

**Topic of a title without the library** (`xn/smwa2.py topic_of`). The nightly step has no
BERTopic. It keeps the 200 heaviest words of each topic and gives a title the topic with the
highest cosine, when the title holds two words of it and the second nearest topic is at least
0.05 away. Chosen among table sizes of 20 to all words and several rules, for precision: on the
titles of the study it gives the topic of the library to 69%, another to 2%, none to 29%; of
the titles the library leaves outside every topic it gives one to 29%.

## Every night (`xn/steps/smwa2_daily.py`)

Tabs Regola and Temi are written from the package. Tab Oggi lists the news UGT collected in the
last 48 hours that name an asset of the study: type (from the first asset), nearest topic, the
historical share of its type ("episodes preceded by messages on the same thing", time B) and of
its topic, age, freshness as UGT computes it, and the corrected freshness for the types with a
correction (none today). The shares describe episodes of news of that type and topic, not the
single article.

## Output

`out/smwa2/tab-oggi.json`, `tab-regola.json`, `tab-temi.json`.

`results/smwa2/study.json`: `period`, `split`, `design`, `sources` (totals, months, outlets,
`panel`), `variants` (13 rows, `all` and `off` the calendar, by type), `main` (`all`, `off`, `on`,
`half1`, `half2`, `histogram`, `profile`), `assets`, `rule`, `words`.
`results/smwa2/topics.json`: `config`, `signature`, `by_words`, `topics` (`words` with weights,
`vector`, `titles`, `episodes`, `types`, shares observed and at the moved times).

## Limits

The time of a title is never earlier than its first publication, in either definition: every
lead is an upper bound. Time A is thin (13 outlets, two of which make most of it); time B is
wider and late by construction. GDELT reads the crypto press only in small part and does not
read the Financial Times, the Wall Street Journal, CoinDesk or The Block: the rule reaches the
feeds of UGT by analogy. A burst of messages can be the reaction to a price and not knowledge
of the news. The calendar rule is strict (half of the titles). The study ends in August 2023.
The table of types reads the type from the first asset of a news item.

## To reproduce

```
python3 tools/smwa2_build.py social      # 248 files, about 25 minutes with 2 jobs
python3 tools/smwa2_build.py news        # 1,005 days of GDELT, about 3 hours with 2 jobs
python3 tools/smwa2_build.py series      # 2 minutes
python3 tools/smwa2_build.py study       # 10 seconds
python3 tools/smwa2_build.py words       # 66 files, about 8 minutes with 3 jobs
python3 tools/smwa2_build.py topics      # needs bertopic; one minute
```

The tool is not in the image of the service: the service reads `results/smwa2/`.
