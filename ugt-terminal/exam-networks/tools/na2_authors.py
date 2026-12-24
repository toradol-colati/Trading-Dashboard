#!/usr/bin/env python3
"""NA 2: the companies of the list in the titles. Two measures:
  * how often the words that the matcher takes for a company are that company (names, names-score);
  * how often a bank named in a title is the author of the news and not its subject, and how well the rule
    of xn/authors.py tells the two apart (counts, sample, score).

Computed once, away from the UGT server, on the titles that tools/smwa2_build.py news collected from
GDELT (work/smwa2/news, one file a day from 2020-11-30 to 2023-08-31). No title goes to the repository:
`names` and `sample` print the titles to read on the terminal, the two `score` commands write only counts.

    python3 tools/na2_authors.py names                        # counts, and the 300 recognitions read
    python3 tools/na2_authors.py names-score 0 2              # wrong, doubtful
    python3 tools/na2_authors.py counts                       # titles, names, judges, verdicts of the rule in each half
    python3 tools/na2_authors.py sample test author           # the 100 titles read, drawn with the seed below
    python3 tools/na2_authors.py score 92 100 80 100          # author right, author read, subject right, subject read

Protocol of the names.
  * Titles: every outlet of the collection (the financial outlets of xn/data/smwa2_outlets.csv), one file
    every three in order of day.
  * Names: the list of NA 2 (xn.na2.universe) with the matcher of the titles (xn.names.Matcher.locate).
  * Measure: 400 recognitions drawn with seed 11, the first 300 read with their title. Wrong = the words
    name something else. Doubtful = they name a fund or a subsidiary that carries the name of the company.
    A bank named as the author of a judgement is that bank: it is counted by the second measure.

Protocol of the authors, fixed before the second half was read.
  * Outlets: the ones UGT reads that GDELT reads as sites: reuters.com, bloomberg.com and bnnbloomberg.ca
    (which republishes Bloomberg), cointelegraph.com. Their titles are the sentences the rule will meet.
  * Names: the list of NA 2 (xn.na2.universe) with the matcher of the titles (xn.names.Matcher.locate).
    Judges: xn.authors.JUDGE_NAMES.
  * Halves: the files in order of day, even places for writing the rule, odd places for the measure. The
    rule was written reading three draws of the first half and frozen before any title of the second was
    drawn.
  * Measure: on the second half, 100 verdicts "author" and 100 verdicts "subject" drawn with seed 2026
    (one draw per judge named in a title), each read with its title. Strict reading: "author" is right
    only if the title says nothing about the affairs of the judge itself (its results, its staff, its
    lawsuits, a mandate it won); "subject" is right unless the judge is there only as the source of a
    view on something else. A doubt counts as wrong.
  * Nothing is changed in the rule after the reading: the errors found are its limits (docs/na2.md).
"""
from __future__ import annotations

import argparse
import glob
import gzip
import json
import random
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from xn import authors, config, na2  # noqa: E402
from xn.names import Matcher  # noqa: E402
from xn.util import iso, now, write_json  # noqa: E402

OUTLETS = ("reuters.com", "bloomberg.com", "bnnbloomberg.ca", "cointelegraph.com")
SEED = 2026
READ = 100                    # verdicts of each kind read on the second half
RESULT = Path(__file__).resolve().parent.parent / "results" / "na2" / "authors.json"
NAMES_EVERY = 3               # one file every three
NAMES_SEED = 11
NAMES_DRAWN, NAMES_READ = 400, 300
NAMES_RESULT = RESULT.with_name("names.json")


def _files() -> list[str]:
    files = sorted(glob.glob(str(config.work("smwa2") / "news" / "*.jsonl.gz")))
    if not files:
        raise SystemExit("nessun titolo raccolto: prima tools/smwa2_build.py news")
    return files


def recognitions() -> tuple[dict, list[tuple[str, str, str]]]:
    """Counts, and every recognition as (company, words taken for it, title), in the order of the files."""
    matcher = Matcher({t: list(n) for t, n in na2.universe().items()})
    files = _files()[::NAMES_EVERY]
    hits: list[tuple[str, str, str]] = []
    titles = 0
    for path in files:
        with gzip.open(path, "rt", encoding="utf-8") as f:
            for line in f:
                t = json.loads(line)["t"]
                titles += 1
                hits += [(key, t[a:b], t) for key, a, b in matcher.locate(t)]
    return {"from": Path(files[0]).name[:10], "to": Path(files[-1]).name[:10], "titles": titles, "recognitions": len(hits),
            "companies": len({h[0] for h in hits}), "forms": len({(h[0], h[1].lower()) for h in hits})}, hits


def cmd_names(args) -> None:
    n, hits = recognitions()
    print(json.dumps(n, indent=1))
    random.seed(NAMES_SEED)
    for i, (key, words, title) in enumerate(random.sample(hits, min(len(hits), NAMES_DRAWN))[:NAMES_READ]):
        print(f"{i:3d} {key:6s}| {words} | {title}")


def cmd_names_score(args) -> None:
    n, _ = recognitions()
    write_json(NAMES_RESULT, {"generated": iso(now()), "every": NAMES_EVERY, "seed": NAMES_SEED, **n,
                              "read": NAMES_READ, "wrong": args.wrong, "doubtful": args.doubtful}, digits=None)
    print(NAMES_RESULT.read_text(encoding="utf-8"))


def verdicts() -> tuple[Counter, dict[str, dict[str, list[tuple[str, str]]]], tuple[str, str]]:
    """Counts, and for each half the verdicts as (judge, title), in the order of the files."""
    universe = {t: list(n) for t, n in na2.universe().items()}
    matcher = Matcher(universe)
    judges = authors.judges(universe)
    files = _files()
    n: Counter = Counter()
    out = {half: {"author": [], "subject": []} for half in ("dev", "test")}
    for i, path in enumerate(files):
        half = "dev" if i % 2 == 0 else "test"
        with gzip.open(path, "rt", encoding="utf-8") as f:
            for line in f:
                r = json.loads(line)
                if r.get("o") not in OUTLETS:
                    continue
                n["titles"] += 1
                spans = matcher.locate(r["t"])
                named = {k for k, _, _ in spans}
                n["titles_with_a_company"] += bool(named)
                if not named & judges:
                    continue
                n["titles_with_a_judge"] += 1
                only = authors.author_only(r["t"], spans, judges)
                n["titles_with_only_authors"] += named <= only
                for k in sorted(named & judges):
                    out[half]["author" if k in only else "subject"].append((k, r["t"]))
    span = (Path(files[0]).name[:10], Path(files[-1]).name[:10])
    return n, out, span


def cmd_counts(args) -> None:
    n, out, span = verdicts()
    print(json.dumps({"from": span[0], "to": span[1], **n, **{h: {k: len(v) for k, v in d.items()} for h, d in out.items()}}, indent=1))


def cmd_sample(args) -> None:
    _, out, _ = verdicts()
    random.seed(SEED if args.half == "test" else args.seed)
    n = READ if args.half == "test" else args.n
    drawn = {v: random.sample(out[args.half][v], min(n, len(out[args.half][v]))) for v in ("author", "subject")}      # always in this order
    for i, (k, t) in enumerate(drawn[args.verdict]):
        print(f"{i:3d} {k:6s}| {t}")


def cmd_score(args) -> None:
    n, out, span = verdicts()
    test = {k: len(v) for k, v in out["test"].items()}
    right_a, right_s = args.author_right / args.author_read, args.subject_right / args.subject_read
    # among the places where a judge is named: how many are of an author, how many of those the rule takes away
    authors_all = test["author"] * right_a + test["subject"] * (1 - right_s)
    write_json(RESULT, {
        "generated": iso(now()), "outlets": list(OUTLETS), "from": span[0], "to": span[1], "seed": SEED, **n,
        "dev": {k: len(v) for k, v in out["dev"].items()}, "test": test,
        "read": {"author": {"judged": args.author_read, "right": args.author_right}, "subject": {"judged": args.subject_read, "right": args.subject_right}},
        "estimate": {"author_share": authors_all / sum(test.values()), "taken_away": test["author"] * right_a / authors_all,
                     "left_among_kept": 1 - right_s, "subjects_lost": test["author"] * (1 - right_a) / (sum(test.values()) - authors_all)},
    }, digits=4)
    print(RESULT.read_text(encoding="utf-8"))


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("counts").set_defaults(fn=cmd_counts)
    sub.add_parser("names").set_defaults(fn=cmd_names)
    s = sub.add_parser("names-score")
    s.add_argument("wrong", type=int)
    s.add_argument("doubtful", type=int)
    s.set_defaults(fn=cmd_names_score)
    s = sub.add_parser("sample")
    s.add_argument("half", choices=("dev", "test"))
    s.add_argument("verdict", choices=("author", "subject"))
    s.add_argument("n", type=int, nargs="?", default=100)
    s.add_argument("--seed", type=int, default=1)
    s.set_defaults(fn=cmd_sample)
    s = sub.add_parser("score")
    for name in ("author_right", "author_read", "subject_right", "subject_read"):
        s.add_argument(name, type=int)
    s.set_defaults(fn=cmd_score)
    args = p.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
