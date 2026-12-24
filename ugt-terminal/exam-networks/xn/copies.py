"""Recognising copies of the same release among news articles (NA 4).

Two articles are copies when they carry the same text, not when they cover the same fact:
    - same headline, once the name of the site and the typography are removed (at least
      MIN_TITLE_TOKENS words), or
    - same opening of the text (first OPENING_TOKENS words after byline and dateline), or
    - almost the same headline (Jaccard similarity of the word sets at least NEAR, used on small
      archives only, where every pair can be compared).
Site-wide descriptions, repeated under many different headlines of one site, are not text of the
article and are ignored.

The rule is checked by hand on 50 groups and against a truth built without using it (see
results/na4/handcheck.json and the tab Verifica)."""
from __future__ import annotations

import hashlib
import re
import unicodedata
from collections import defaultdict
from typing import Iterable

MIN_TITLE_TOKENS = 5
MIN_TITLE_CHARS = 25
OPENING_TOKENS = 14
NEAR = 0.8

_APOS = str.maketrans("", "", "'’‘`´ʼ")
_NON_ALNUM = re.compile(r"[^a-z0-9 ]+")
_SPACES = re.compile(r"\s+")
_SEGMENT = re.compile(r"\s+[|\-–—•·»:]\s+|\s+\|\s*|\s*\|\s+")
_ELLIPSIS = re.compile(r"(\.\.\.|…)\s*$")

# Signature of an agency or of a press-release distributor at the start of the text or in the
# author field. The text of the article starts after it.
WIRES: dict[str, str] = {
    "Reuters": r"\(reuters\)|\bthomson reuters\b|^reuters$|\breuters (staff|news)\b",
    "AP": r"\(ap\)|\bassociated press\b|^ap$|\bap news\b",
    "AFP": r"\(afp\)|\bagence france[- ]presse\b|^afp$",
    "Bloomberg": r"\(bloomberg\)|\bbloomberg news\b",
    "CNN Newsource": r"\(cnn\)|\bcnn newsource\b",
    "Canadian Press": r"\bthe canadian press\b",
    "PA Media": r"\bpa media\b|^press association$|\bpa news agency\b",
    "Xinhua": r"\(xinhua\)|^xinhua$|\bxinhua news agency\b",
    "PTI": r"\(pti\)|^pti$|\bpress trust of india\b",
    "IANS": r"\(ians\)|^ians$",
    "ANI": r"\(ani\)|^ani$|\basian news international\b",
    "Yonhap": r"\(yonhap\)|^yonhap$",
    "Bernama": r"\(bernama\)|^bernama$",
    "Tribune": r"\btribune (?:news service|content agency)\b",
    "ANSA": r"\(ansa\)|\bagenzia ansa\b|^ansa$|^redazione ansa$",
    "Adnkronos": r"\(adnkronos\)|^adnkronos$",
    "Italpress": r"\(italpress\)|\bagenzia di stampa italpress\b|^italpress$",
    "AGI": r"\(agi\)|^agi$",
    "Radiocor": r"\bradiocor\b",
    # press releases and sponsored texts handed out to the sites
    "Comunicati": r"pr ?newswire|business ?wire|globe ?newswire|newsfile corp|accesswire|ein ?presswire|/cnw/|\bnewswire\b"
                  r"|\bbrandpoint\b|\(bpt\)|\bstatepoint\b|\(family features\)|\(napsi\)",
}
_WIRE_RX = {k: re.compile(v, re.I) for k, v in WIRES.items()}
# "... NEW YORK (AP) — text", "WASHINGTON, Dec 22 (Reuters) - text", "ROMA (ANSA) - text", "/PRNewswire/ -- text"
_DATELINE = re.compile(
    r"^.{0,160}?(?:\((?:AP|Reuters|AFP|Bloomberg|CNN|Xinhua|PTI|IANS|ANI|Yonhap|Bernama|ANSA|Adnkronos|Italpress|AGI|LaPresse|BPT|Family Features|NAPSI)\)"
    r"|/\s*(?:PRNewswire|CNW|EINPresswire\.com)\s*/"
    r"|\((?:BUSINESS WIRE|GLOBE NEWSWIRE|Newsfile Corp\.[^)]*|ACCESSWIRE|ACCESS Newswire)\))\s*[-–—:]*\s*", re.I | re.S)


def norm(text: str | None) -> str:
    """Lower case, no accents, no punctuation, single spaces."""
    if not text:
        return ""
    t = unicodedata.normalize("NFKD", text.translate(_APOS)).encode("ascii", "ignore").decode().lower()
    return _SPACES.sub(" ", _NON_ALNUM.sub(" ", t)).strip()


def strip_site(title: str, outlet: str | None = None, domain: str | None = None) -> str:
    """Headline without the name of the site added before or after it ("... | The Motley Fool",
    "... - AOL"). A segment is removed when it is the name of the outlet, or when it is a short
    tail of at most 3 words without digits and what remains is still a headline."""
    parts = [p.strip() for p in _SEGMENT.split(title) if p and p.strip()]
    if len(parts) < 2:
        return title.strip()
    names = {norm(outlet)} if outlet else set()
    if domain:
        label = domain.lower().removeprefix("www.").split(".")[0]
        names.add(label)
    names.discard("")

    def is_site(seg: str, tail: bool) -> bool:
        n = norm(seg)
        if not n:
            return True
        squeezed = n.replace(" ", "")
        if any(n == x or squeezed == x.replace(" ", "") or (len(x) >= 4 and (x in n or squeezed in x.replace(" ", ""))) for x in names):
            return True
        return tail and len(n.split()) <= 3 and not any(c.isdigit() for c in n)

    def long_enough(ps: list[str]) -> bool:
        return len(norm(" ".join(ps)).split()) >= MIN_TITLE_TOKENS + 1

    while len(parts) > 1 and is_site(parts[-1], True) and long_enough(parts[:-1]):
        parts.pop()
    while len(parts) > 1 and is_site(parts[0], False) and long_enough(parts[1:]):
        parts.pop(0)
    return " - ".join(parts)


def title_key(title: str, outlet: str | None = None, domain: str | None = None) -> str:
    """Normalised headline, or "" when too short to identify a text ("Obituaries", "Weather")."""
    t = norm(_ELLIPSIS.sub("", strip_site(title or "", outlet, domain)))
    return t if len(t) >= MIN_TITLE_CHARS and len(t.split()) >= MIN_TITLE_TOKENS else ""


def opening_key(text: str | None) -> str:
    """First words of the text after byline and dateline, or "" when the text is too short."""
    if not text:
        return ""
    toks = norm(_DATELINE.sub("", text, count=1)).split()
    return " ".join(toks[:OPENING_TOKENS]) if len(toks) >= OPENING_TOKENS else ""


def wire_of(text: str | None, author: str | None = None) -> str | None:
    """Agency (or "Comunicati") that signs the article, from the start of the text or the author."""
    head = (text or "")[:220]
    a = (author or "").strip()
    for name, rx in _WIRE_RX.items():
        if (a and rx.search(a)) or rx.search(head):
            return name
    return None


def h64(s: str) -> int:
    return int.from_bytes(hashlib.blake2b(s.encode("utf-8"), digest_size=8).digest(), "big")


def jaccard(a: set, b: set) -> float:
    if not a or not b:
        return 0.0
    inter = len(a & b)
    return inter / (len(a) + len(b) - inter)


class UnionFind:
    def __init__(self, n: int):
        self.p = list(range(n))

    def find(self, i: int) -> int:
        p = self.p
        while p[i] != i:
            p[i] = p[p[i]]
            i = p[i]
        return i

    def union(self, i: int, j: int) -> None:
        a, b = self.find(i), self.find(j)
        if a != b:
            self.p[max(a, b)] = min(a, b)


def boilerplate_openings(items: Iterable[tuple[str, int, int]], limit: int = 3) -> set[int]:
    """Openings that are not text of an article: the same opening under `limit` or more different
    headlines of one site (a site-wide description). items: (site, title key hash, opening hash)."""
    seen: dict[tuple[str, int], set[int]] = defaultdict(set)
    bad: set[int] = set()
    for site, tk, ok in items:
        if not ok or ok in bad:
            continue
        s = seen[(site, ok)]
        s.add(tk)
        if len(s) >= limit:
            bad.add(ok)
    return bad


def keys_of(title: str | None, text: str | None, outlet: str | None = None, site: str | None = None) -> tuple[str, str]:
    """(headline key, opening key) of one article; "" for a key that cannot identify a text."""
    tk = title_key(title or "", outlet, site)
    ok = opening_key(text)
    # a summary that just repeats the headline adds no evidence
    if ok and tk and tk.startswith(" ".join(ok.split()[:8])):
        ok = ""
    return tk, ok


def group_by_keys(sites: list, tks: list[int], oks: list[int], times: list[float] | None = None,
                  window_hours: float | None = None) -> tuple[UnionFind, set[int]]:
    """Joins the articles that share a headline key or an opening key (0 means no key). Returns
    the union-find structure and the set of opening keys discarded as site-wide descriptions.
    times: hours on any common clock; with window_hours, articles farther apart are not joined
    directly (they can still end in one group through an article in between)."""
    n = len(sites)
    bad = boilerplate_openings(zip(sites, tks, oks))
    uf = UnionFind(n)
    for keys, skip in ((tks, None), (oks, bad)):
        bucket: dict[int, list[int]] = defaultdict(list)
        for i in range(n):
            k = keys[i]
            if not k or (skip is not None and k in skip):
                continue
            b = bucket[k]
            for j in reversed(b):
                if times is None or window_hours is None or abs(times[i] - times[j]) <= window_hours:
                    uf.union(i, j)
                    break
            b.append(i)
    return uf, bad


def group(articles: list[dict], *, near: float | None = None, window_hours: float | None = None) -> list[list[int]]:
    """Groups of copies, as lists of indices into `articles` (groups of one are not returned).

    Each article: site, title, text (opening of the body or summary), optional outlet and time
    (datetime). With `near`, almost equal headlines are joined too (every pair is compared: small
    archives only). With `window_hours`, two articles farther apart than that are not joined.
    """
    n = len(articles)
    keys = [keys_of(a.get("title"), a.get("text"), a.get("outlet"), a.get("site")) for a in articles]
    tks = [h64(k[0]) if k[0] else 0 for k in keys]
    oks = [h64(k[1]) if k[1] else 0 for k in keys]
    t0 = min((a["time"] for a in articles if a.get("time") is not None), default=None)
    times = None
    if t0 is not None and window_hours is not None:
        # an article without a time is treated as close to everything
        times = [((a["time"] - t0).total_seconds() / 3600 if a.get("time") is not None else float("nan")) for a in articles]
    uf, bad = group_by_keys([str(a.get("site")) for a in articles], tks, oks,
                            None if times is None or any(t != t for t in times) else times, window_hours)
    if near is not None:
        sets = [set(k[0].split()) if k[0] else set() for k in keys]
        order = sorted(range(n), key=lambda i: len(sets[i]))
        for x, i in enumerate(order):
            if len(sets[i]) < MIN_TITLE_TOKENS + 1:
                continue
            for j in order[x + 1:]:
                if len(sets[i]) < near * len(sets[j]):
                    break                      # sizes too different to reach the threshold
                if uf.find(i) == uf.find(j):
                    continue
                if times is not None and window_hours is not None and abs(times[i] - times[j]) > window_hours:
                    continue
                if jaccard(sets[i], sets[j]) >= near:
                    uf.union(i, j)
    comp: dict[int, list[int]] = defaultdict(list)
    for i in range(n):
        if tks[i] or (oks[i] and oks[i] not in bad):
            comp[uf.find(i)].append(i)
    return [sorted(v) for v in comp.values() if len(v) >= 2]
