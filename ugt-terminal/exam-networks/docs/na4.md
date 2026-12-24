# NA 4 - Which outlets copy which

**Question.** UGT's News page raises the score of a story with the number of articles that
tell it. How many of those articles are the same text published again, and which outlets move
together because they publish the same texts?

## Data

* **GDELT article lists** (`gdeltv3/gal`, one file every 15 minutes, public): for every article
  read by GDELT the time of the read, address, site, outlet name, headline, description (in most
  pages the opening sentence), language, author field. Only English and Italian. The weekly step
  `na4_outlets` reads the last complete days (7 at the first run, then the new ones; 14 kept: on 14 days the network step peaks at 1.8 GB of memory).
  One day is about 180 of the 192 files, 130 MB and 430,000 articles (490,000 on a working day,
  310,000 at the weekend); raw files are deleted after use.
* **UGT news archive** (API `/api/exam/feed/news`): the daily step `na4_copies` applies the same
  rule to the articles UGT has collected in the last 14 days and to the ranking of the News
  page of the last 7.

Paywalled outlets (Financial Times, Wall Street Journal, Bloomberg) are not read by GDELT as
sites: they appear only when another outlet names them as its source.

## Rule for "same text"

Two articles of different outlets are the same text when, after lower-casing and removing
punctuation, the site name at the end of the headline, the dateline and the agency signature:

* the headlines are equal (at least 5 words and 25 characters), or
* the first 14 words of the opening are equal.

An opening repeated under three or more different headlines of one site is a site description
and is ignored. Each outlet counts once per text (its first article). A text belongs to the day
of its first read; copies read up to 12 hours after the end of that day are counted, and the
previous day is read too, so that a late copy never starts a new group. For UGT news, where
titles are rewritten more often, headlines with at least 8 words in 10 in common also count.

A text is attributed to an agency when at least one copy carries its signature in the opening
or in the author field (`xn/copies.py`, list `WIRES`).

## Networks

| network | nodes | link | direction | weight |
|---|---|---|---|---|
| agency-outlet | agencies and outlets | the outlet published a text of the agency | agency to outlet | number of texts |
| outlet-outlet | outlets with at least 20 articles | the two outlets published the same text more often than chance | none | number of texts in common |
| citations | news brands and outlets | the outlet names the brand as its source | outlet to brand | number of articles |

**Validation of the outlet-outlet links.** Groups of copies are split in classes by number of
outlets (2, 3-4, 5-9, 10-29, 30 or more). Inside a class, with N groups, an outlet in ka of
them and another in kb, the number of groups in common under random choice is hypergeometric:
the link is kept when the probability of at least the observed number is below 0.01 divided by
the number of possible tests (pairs of outlets times classes). Classes keep a text copied by
600 outlets from validating every pair at once. The result is reported also with the less
severe false discovery rate.

## Measures (`r/na4_outlets.R`)

Degree, strength, core number, PageRank, betweenness (paths up to 4 links), transitivity,
assortativity by degree, components, mean distance; hubs and authorities and concentration
(HHI) on the agency-outlet network; communities with Louvain on the Jaccard weight, compared
with Infomap and label propagation.

*Independent voices.* A community is one voice; an outlet outside the communities is a voice
of its own. For every text: outlets that published it and voices among them.

*Who comes first.* Only where the page declares its time (about 4 copies in 10) and GDELT's
read order does not contradict it. For every outlet: times first against the expected number
if order were random (1/m in a group of m timed copies).

## Comparisons and robustness

* against chance: memberships shuffled among the groups of the same day (group sizes and
  number of groups per outlet preserved), then the same validation; transitivity and
  modularity against 10 rewired networks with the same degrees;
* rule: headline only, opening only; copies within 6, 12, 24 hours; without agency texts;
  first half of the period against the second; false discovery rate instead of Bonferroni.
  For each variant: rank correlation of the outlets and of the agencies with the reference,
  share of the top 100 in common, links confirmed, agreement of the communities (NMI).

## Hand check (`results/na4/handcheck.json`)

`python3 tools/na4_handcheck.py 2026-12-22 --seed 1` draws the sample again from the public
files: 50 groups (10 per class), then 40 articles with their look-alikes under a looser rule.
Read on 24 December 2026: 149 of 152 articles are the same text as the first of their group
(49 groups of 50 without errors); all 53 pairs judged the same text were found, one synonym
rewrite was missed, 3 pairs could not be judged from headline and opening. The reading was made
once, by the AI assistant that wrote the rule; a second reading by another person was not made
(the command above draws the same sample).

## Output

`out/na4/tab-copie.json` (UGT news: groups, ranking as it is and counting voices, who leads),
`tab-fonti.json` (agencies, cited brands, outlets), `tab-rete.json` (networks, communities,
most copied texts), `tab-verifica.json` (data of the period, tests, robustness, hand check).

Working files, per day, in `work/na4/days/` (gzip CSV):

| file | columns |
|---|---|
| `<day>.groups` | `gid` group, `n_sites` outlets, `wire` agency or empty, `fin` 1 if economy and markets, `lang`, `start` hours from 00:00 UTC of the first read, `title` |
| `<day>.members` | `gid`, `site`, `t` hours of the read, `declared` 1 if the page declares its time, `signed` 1 if it carries the agency signature, `lag` hours after the first read, `g_title`, `g_opening` keys of the two rules |
| `<day>.sites` | `site`, `outlet` name, `articles`, `fin_articles`, `in_groups`, `fin_in_groups` |
| `<day>.cites` | `site`, `brand` cited, `n` articles, `n_fin` of which economy and markets |

`work/na4/outlets_r.json` is the full result of the R script; `communities.csv` (site,
community) is read by the daily step to count voices.

## Limits

Only headline and opening are available, not the full text: a synonym rewrite is not
recognised. GDELT reads a page some time after it is published and declares the page's own
time for fewer than half of the copies, so direction is certain only for agency texts. The
share of copies depends on which sites GDELT reads.

The hand check is on the rule used for GDELT. The wider rule used for UGT news (headlines with
8 words in 10 in common) was not read by hand: the tab Copie shows how the count changes with
7 and 9 words in 10 and with equal headlines only. In the table of who comes first among the
sources of UGT, a source is first by chance once in m in a story of m sources: the column
"Per caso" gives that count next to the observed one. The ranking "counting voices" is the
score of the News page computed again with another count; whether that order is better was
not measured.

## To reproduce

`python3 -m xn.runner --once na4_outlets` downloads the days, runs `r/na4_outlets.R` and writes
the tabs (about 2 minutes per day on 4 cores). The R script
alone: `Rscript r/na4_outlets.R <data>/work/na4`. Random steps use fixed seeds.
