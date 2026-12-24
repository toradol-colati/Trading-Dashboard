#!/usr/bin/env python3
"""Sample for the hand check of the copy rule of NA 4 (results/na4/handcheck.json).

    python3 tools/na4_handcheck.py <day> [--seed 1] [--groups 50] [--articles 40]

Prints two lists to be read by a person:
  A. groups drawn at random, ten for each class of size, with up to five articles each: is every
     article the same text as the first one? (precision)
  B. articles drawn at random, each with the articles of other outlets that look like it under a
     looser and different rule (half of the headline words in common, or eight consecutive words of
     the opening in common anywhere): are they the same text, and did the rule put them in the same
     group? (recall)
A field equal to the one of the first article is printed as "=". The verdicts are written by hand
in results/na4/handcheck.json; this script only draws and prints the sample, so the same seed
gives the same sample.
"""
from __future__ import annotations

import argparse
import random
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from xn.copies import jaccard, norm, opening_key, strip_site, title_key  # noqa: E402
from xn.steps import na4_outlets as step  # noqa: E402

CLASSES = ((2, 2), (3, 4), (5, 9), (10, 29), (30, 10 ** 9))


def cut(s: str, n: int) -> str:
    s = " ".join(s.split())
    return s if len(s) <= n else s[:n] + "…"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("day")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--groups", type=int, default=50)
    ap.add_argument("--articles", type=int, default=40)
    a = ap.parse_args()
    rnd = random.Random(a.seed)

    b = step.read_batch(a.day, keep_text=True)
    groups, bad, _, _ = step.groups_of(b)
    T = b.texts
    print(f"# {a.day}: {len(b.sites)} articoli con una chiave, {len(groups)} gruppi; seme {a.seed}")

    print("\n## A. Gruppi")
    per = max(1, a.groups // len(CLASSES))
    for lo, hi in CLASSES:
        pool = [g for g in groups if lo <= len(g[0]) <= hi]
        for first, idx, start in rnd.sample(pool, min(per, len(pool))):
            members = sorted(first.values(), key=lambda i: (b.crawl[i], i))
            lead = members[0]
            shown = [lead] + rnd.sample(members[1:], min(4, len(members) - 1))
            gid = f"{a.day}@{start:05.2f}h/{b.site_names[b.sites[lead]]}"
            print(f"\n[{gid}] testate {len(first)}")
            for i in shown:
                title, desc, author, _ = T[i]
                same_t = i != lead and b.tks[i] and b.tks[i] == b.tks[lead]
                same_o = i != lead and b.oks[i] and b.oks[i] == b.oks[lead]
                print(f"  - {b.site_names[b.sites[i]]} | {b.wires[i] or '-'} | T: {'=' if same_t else cut(title, 110)} | O: {'=' if same_o else cut(desc, 150)}")

    print("\n## B. Articoli e loro possibili copie")
    in_group: dict[int, int] = {}
    for k, (first, idx, _) in enumerate(groups):
        for i in idx:
            in_group[i] = k
    main_idx = [i for i in range(len(b.sites)) if 0 <= b.crawl[i] < 24 and len(norm(T[i][1]).split()) >= 20]
    half = a.articles // 2
    grouped = [i for i in main_idx if i in in_group]
    alone = [i for i in main_idx if i not in in_group]
    queries = rnd.sample(grouped, min(half, len(grouped))) + rnd.sample(alone, min(a.articles - half, len(alone)))

    def tokens(i: int) -> set[str]:
        return set(norm(strip_site(T[i][0], b.outlet_names.get(b.sites[i]), b.site_names[b.sites[i]])).split())

    def shingles(i: int) -> set[tuple]:
        w = norm(T[i][1]).split()
        return {tuple(w[j:j + 8]) for j in range(len(w) - 7)}

    q_tok = {i: tokens(i) for i in queries}
    q_sh = {i: shingles(i) for i in queries}
    all_sh: dict[tuple, list[int]] = defaultdict(list)
    for q, sh in q_sh.items():
        for s in sh:
            all_sh[s].append(q)
    cands: dict[int, dict[int, str]] = defaultdict(dict)
    for j in range(len(b.sites)):
        tj = None
        w = norm(T[j][1]).split()
        hit = set()
        for x in range(len(w) - 7):
            for q in all_sh.get(tuple(w[x:x + 8]), ()):
                hit.add(q)
        for q in queries:
            if q == j or b.sites[q] == b.sites[j]:
                continue
            why = ""
            if q in hit:
                why = "attacco"
            else:
                if tj is None:
                    tj = tokens(j)
                if len(q_tok[q]) >= 5 and jaccard(q_tok[q], tj) >= 0.5:
                    why = "titolo"
            if why:
                cands[q][j] = why
    for q in queries:
        title, desc, author, _ = T[q]
        print(f"\n[{b.site_names[b.sites[q]]}] {'in un gruppo' if q in in_group else 'senza gruppo'} | T: {cut(title, 110)} | O: {cut(desc, 150)}")
        c = cands.get(q, {})
        if not c:
            print("  (nessun articolo simile su altre testate)")
            continue
        seen_sites = set()
        items = []
        for j, why in sorted(c.items(), key=lambda kv: (b.crawl[kv[0]], kv[0])):
            if b.sites[j] in seen_sites:
                continue
            seen_sites.add(b.sites[j])
            items.append((j, why))
        same = sum(1 for j, _ in items if in_group.get(j) is not None and in_group.get(j) == in_group.get(q))
        print(f"  simili su {len(items)} testate, {same} nello stesso gruppo")
        for j, why in rnd.sample(items, min(4, len(items))):
            together = in_group.get(j) is not None and in_group.get(j) == in_group.get(q)
            tk_same = title_key(T[j][0], b.outlet_names.get(b.sites[j]), b.site_names[b.sites[j]]) == title_key(title, b.outlet_names.get(b.sites[q]), b.site_names[b.sites[q]])
            ok_same = opening_key(T[j][1]) == opening_key(desc) != ""
            print(f"  - {'INSIEME' if together else 'SEPARATI'} ({why}) {b.site_names[b.sites[j]]} | T: {'=' if tk_same else cut(T[j][0], 110)} | O: {'=' if ok_same else cut(T[j][1], 150)}")


if __name__ == "__main__":
    main()
