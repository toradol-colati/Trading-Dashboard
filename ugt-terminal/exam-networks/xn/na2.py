"""NA 2 - who is a customer, a supplier or a competitor of whom, as the companies write it themselves.

The annual report of a listed company (form 10-K, 20-F for a foreign one) names some of the companies
it sells to, buys from and competes with. This module reads the text of a report sentence by sentence
and keeps the sentences where a rule that can be read here says which of the three it is.

A link is written "A -> B, kind": A is the company that files the report, B a company it names.
    customer    A sells to B, or B pays A   ("sales to B accounted for 12% of net revenue")
    supplier    A buys from B or relies on B for something B does ("we rely on B to manufacture our wafers")
    competitor  A competes with B           ("our competitors include B and C")
Read the other way a link says something about B as well: who names B as a customer is a supplier of B.
B is one of the companies of universe(): a table of large listed companies and the ones UGT recognises.

Rules. A cue is a group of words that states one of the three relations. There are two families.
  Before the name (BEFORE): words that open a list ("our competitors include", "customers such as") and
  words that end with a preposition whose object is the name ("sales to", "we rely on", "competes with").
  A name takes the nearest cue before it, if the name is within reach: 200 characters for a list that the
  cue opens itself or that starts right after it; 30 for a preposition, 140 when a word like "including"
  opens a list in between; the names of a list pass the cue to each other. A noun alone ("customers",
  "suppliers") counts only for the name right after it. Other words that tie a name to something
  (BLOCKERS: "agreement with", "investment in", "sold by") are searched in the same way and give no link:
  the name belongs to them, not to a cue farther back. When cues of two kinds reach a name and the nearest
  is not right before it (or a noun of another kind stands in between), the sentence can be read in two
  ways and the name gets no link.
  After the name (AFTER): "X is our largest customer", "X, a competitor,", "X accounted for 18% of net
  sales", "X manufactures ... for us", "X, Y and other vendors". Between the name and these words there
  can only be other names of the same list.
When both families speak the nearer wins, the cue before on a tie.
A sentence that speaks of something else in which a name can stand next to those words (a lawsuit, an
acquisition, the group of companies used to compare a share price or a salary, the competition to hire
people) is skipped whole (NOT_A_LINK); so is a name that only describes something else ("issuers of Visa
cards") or follows a word that turns the statement round ("unlike", "other than").

Every guard in this file answers a way of writing met while the rules were developed on half of the
annual reports of 2020; their precision was then measured by hand on the other half, never read before
(tools/na2_check.py, docs/na2.md).
"""
from __future__ import annotations

import csv
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from . import funds
from .na1 import clean_name

UNIVERSE = Path(__file__).resolve().parent / "data" / "na2_universe.csv"

KINDS = ("customer", "supplier", "competitor")
KIND_LABEL = {"customer": "cliente", "supplier": "fornitore", "competitor": "concorrente"}
MAX_SENTENCE = 900            # characters: longer "sentences" are tables or lists that the reading has glued
MAX_NAMES = 12                # a sentence that names more companies than this is a list of something else
REACH_LIST = 200              # characters from a cue that opens a list to a name of the list
REACH_PREP = 30               # from a cue that ends with a preposition to its object
REACH_OPENED = 140            # the same, when a word like "including" opens a list in between
CHAIN = 100                   # between two names of the same list
REACH_AFTER = 100             # from a name to the words after it that state the relation


@lru_cache(maxsize=1)
def universe() -> dict[str, tuple[str, ...]]:
    """The companies that can be named in a link: ticker -> names, the name of the issuer first, then brands and
    other names under which a report writes it (Google, AWS, Hon Hai for Foxconn).

    The table xn/data/na2_universe.csv (large listed companies, written by hand) and the companies UGT recognises
    in the news (xn.funds.ugt_companies): a link is of use only between companies that a news item or the
    portfolio can bring up. A name that the table gives to a company is not given by UGT to another one."""
    out: dict[str, list[str]] = {}
    owner: dict[str, str] = {}                      # cleaned name -> ticker
    with open(UNIVERSE, encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            names = [row["name"].strip()] + [a.strip() for a in row["aliases"].split("|") if a.strip()]
            out[row["ticker"].strip()] = names
            for n in names:
                owner.setdefault(clean_name(n), row["ticker"].strip())
    for ticker, names in funds.ugt_companies().items():
        for n in names:
            n = n.partition("|")[0]                 # "MERCK|US": the country only tells two companies of that name apart
            c = clean_name(n)
            if owner.setdefault(c, ticker) == ticker and c not in {clean_name(x) for x in out.get(ticker, [])}:
                out.setdefault(ticker, []).append(n)
    return {t: tuple(n) for t, n in sorted(out.items()) if n}


# Words that end with a full stop without ending the sentence.
_ABBREVIATIONS = frozenset("""
    inc corp co ltd llc lp plc no nos mr mrs ms dr st jr sr vs etc bros cos u.s u.k e.g i.e n.v s.a a.g approx
    fig dept est ave jan feb mar apr jun jul aug sep sept oct nov dec n.a l.p s.p.a
""".split())
_END = re.compile(r"[.!?][\"\u201d')\]]*\s+(?=[\"\u201c(\[]?[A-Z0-9])")


def sentences(text: str) -> list[str]:
    """The sentences of a text, each on one line. A full stop after an abbreviation (Inc., U.S., No.) or
    after a single letter does not end a sentence."""
    out: list[str] = []
    for block in re.split(r"\n\s*\n|\n(?=\s*(?:[\u2022\u00b7*-]\s|\(?[a-z0-9]{1,3}[.)]\s))", str(text or "")):
        block = re.sub(r"\s+", " ", block).strip()
        if not block:
            continue
        start = 0
        for m in _END.finditer(block):
            piece = block[start:m.start() + 1]
            last = re.split(r"[\s(]", piece.rstrip(".!?"))[-1].lower().strip("\"'\u201c")
            if block[m.start()] == "." and (last in _ABBREVIATIONS or len(last) == 1 or re.fullmatch(r"(?:[a-z]\.)+[a-z]?", last + ".")):
                continue
            out.append(block[start:m.end()].strip())
            start = m.end()
        if block[start:].strip():
            out.append(block[start:].strip())
    return out


# ------------------------------------------------------------------------------------------
# the rules
# ------------------------------------------------------------------------------------------
_ADJ = (r"(?:largest|biggest|major|significant|principal|primary|key|main|important|top|leading|strategic|certain|other|"
        r"direct|sole|single|limited|third[- ]party|external|notable|current|existing|new|two|three|four|five|six|seven|"
        r"eight|nine|ten|\d+)")
_OUR = r"(?:our|the company's|company's|these|such)"
_OPEN = r"(?:such as|including|include[sd]?|like|consist(?:s|ed)? of|are|were|was|is)"       # opens a list
_WE = r"(?:we|the company|company)"
_ADV = r"(?:also|currently|primarily|principally|generally|heavily|substantially|significantly|solely|largely|mainly|directly)"

# (kind, reach, pattern). reach: "list", "prep" or "weak" (a noun alone: only for the name right after it,
# with nothing but a comma, a dash or a bracket in between, and only when no other cue reaches the name).
# a singular noun is the head of its phrase, not the description of another noun ("customer requirements")
_HEAD = (r"(?=\s*(?:[,.;:(\u2013\u2014-]|$|(?:is|was|of|in|for|and|or|that|who|which|accounted|represented|such|including|like|to|with)\b|"
         r"(?-i:[A-Z0-9])))")
_MID = r"(?:\s+(?!(?:with|to|of|for|from|in|on|by|at|and|or|that|which|who)\b)[\w-]+){0,3}?"        # "our merchant silicon vendors"
_OF = r"(?:\s+(?:of|for|in)\s+[^.;,]{0,60}?\s+(?:include[sd]?|are|were|was|is|consist(?:s|ed)? of)\b)"   # "customers of our engines include"
_SUBJECT = rf"(?:{_WE}|(?:our|the company's)(?:\s+[\w-]+){{1,3}}?)"                                     # we, our platform, the Company's operations
# "we provide connectors to X", "access to X", "services related to X": the "to" belongs to the word before it
_NOT_ITS_TO = "".join(rf"(?<!\b{w})" for w in """connector connectors connection connections access integration integrations link links
    interface interfaces exposure alternative alternatives addition related relating according pursuant due prior subject up respect
    compared similar relative ability order equivalent comparable complementary connected linked tied""".split())
_NOT_NOW = r"(?!(?:not|never|previously|formerly|historically|longer)\b)"                                   # "we have previously relied on"
BEFORE: list[tuple[str, str, str]] = [
    ("customer", "list", rf"\b(?:{_OUR}{_MID}|{_ADJ}(?:\s+{_ADJ})*)\s+(?:end[- ])?(?:customers\b|customer\b{_HEAD})"
                         rf"(?:{_OF}|\s*,|\s+{_OPEN}\b)?"),
    ("customer", "list", rf"\bcustomers?(?:{_OF}|\s+{_OPEN}\b)"),
    ("customer", "prep", r"\b(?:net\s+)?(?:sales|shipments)\s+(?:made\s+)?to\b"),              # "the sale to X" is the sale of a business
    ("customer", "tight", r"\b(?:revenues?|sales)\s+(?:attributable to|derived from|generated from|from)\b"),
    ("customer", "prep", rf"\b{_WE}\s+(?:{_ADV}\s+)?(?:sell|sells|supply|supplies|provide|provides|ship|ships|distributes?|licenses?|"
                         rf"delivers?|markets?)\b[^.;]{{0,80}}?{_NOT_ITS_TO}\s+to\b"),   # the present: "we sold X to" is the sale of a business
    ("customer", "prep", r"\b(?:suppliers?|vendors?)\s+to\b"),                   # "we are a supplier to X": X buys
    ("customer", "weak", r"\bcustomers?\b"),
    ("supplier", "list", rf"\b{_OUR}{_MID}\s+(?:(?:suppliers|vendors|foundries|contract manufacturers|subcontractors|licensors)\b|"
                         rf"(?:supplier|vendor|foundry|contract manufacturer|subcontractor|licensor)\b{_HEAD})(?:{_OF}|\s*,|\s+{_OPEN}\b)?"),
    ("supplier", "list", rf"\b{_ADJ}(?:\s+{_ADJ})*\s+(?:(?:suppliers|foundries|contract manufacturers|subcontractors|licensors)\b|"
                         rf"(?:supplier|foundry|contract manufacturer|subcontractor|licensor)\b{_HEAD})(?:{_OF}|\s*,|\s+{_OPEN}\b)?"),
    ("supplier", "list", rf"\b(?:suppliers?|foundr(?:y|ies)|contract manufacturers?|manufacturing partners?|subcontractors?)"
                         rf"(?:{_OF}|\s+{_OPEN}\b)"),
    ("supplier", "prep", rf"\b{_SUBJECT}\s+(?:{_NOT_NOW}[\w-]+\s+){{0,3}}?(?:rel(?:y|ies|ied)|depend(?:s|ed)?|(?:is|are|were|was|be|been|become|remain)\s+"
                         r"(?:[\w-]+\s+){0,2}?(?:dependent|reliant))(?:\s+[\w-]+){0,3}?\s+(?:up)?on\b"),
    ("supplier", "prep", r"\bour\s+(?:reliance|dependence)\s+(?:up)?on\b"),
    ("supplier", "prep", rf"\b{_SUBJECT}\s+(?:{_NOT_NOW}[\w-]+\s+){{0,3}}?(?:purchase[sd]?|buy|buys|bought|source[sd]?|procure[sd]?|"
                         r"license[sd]?|lease[sd]?)\b[^.;]{0,80}?\bfrom\b"),
    ("supplier", "prep", r"(?<![(])\b(?:purchased|sourced|procured|bought)\s+(?:[\w-]+\s+){0,2}?from\b(?!\s+us\b)"),
    ("supplier", "prep", r"\b(?:our|the company's)\s+purchases\s+(?:of\s+[^.;]{0,40}?\s+)?from\b|\bpurchase commitments\s+(?:from|with)\b"),
    ("supplier", "prep", r"\b(?:our|the company's)\b[^.;]{0,120}?\b(?:is|are|were|was|be|being)\s+(?:[\w-]+\s+)?(?:manufactured|fabricated|"
                         r"assembled|supplied|produced|hosted|packaged)\s+(?:for us\s+)?(?:[\w-]+\s+)?by\b"),
    ("supplier", "prep", rf"\b{_WE}\s+(?:[\w-]+\s+){{0,3}}?outsourc(?:e|es|ed|ing)\b[^.;]{{0,60}}?\bto\b"),
    ("supplier", "weak", r"\b(?:suppliers?|vendors?)\b"),
    ("competitor", "list", rf"\bcompetitors?\b(?:{_OF}|\s*,|\s+{_OPEN}\b)?"),
    ("competitor", "list", r"\b(?:rivals?|competing\s+(?:products?|services?|platforms?|offerings?|solutions?|technologies))\b"
                           r"(?:\s+(?:such as|including|include[sd]?|like|from|offered by|sold by|marketed by|are)\b)?"),
    ("competitor", "prep", r"\bcompet(?:e|es|ed|ing)\b(?:[^.;]{0,60}?\b(?:with|against)\b)?"),
    ("competitor", "prep", r"\bcompetition\b[^.;,]{0,40}?\b(?:from|with|includes?)\b"),
]
# Words that tie a name to something that is none of the three relations.
BLOCKERS: list[str] = [
    r"\bagreements?\s+(?:we have\s+|entered into\s+)?with\b",
    r"\b(?:partner(?:ship|ships|ed|ing|s)?|collaborat(?:ion|ions|e|es|ed|ing)|alliances?|relationships?|arrangements?|contracts?|"
    r"joint ventures?|integrations?)\s+with\b",
    r"\b(?:investments?|interests?|stakes?|ownership)\s+in\b",
    r"\b(?:acquired|owned|operated|issued|rated|sold|marketed|developed|made|offered|published|announced|led|managed|dominated|"
    r"controlled)\s+by\b",
    r"\b(?:similar to|compared (?:to|with)|relative to|shares of|securities of|stock of|notes of|ratings? (?:from|by|of)|according to|"
    r"data from|reports? (?:from|by))\b|\(\s*(?:as\s+)?sourced\s+from\b|\bsource:\s",
    r"\b(?:business|revenues?|loans|deposits|leads|traffic)\b[^.;]{0,40}?\bsourced\s+from\b",      # where the business comes from
    r"\bthose\s+with\b(?=\s+(?-i:[A-Z]))",                                                          # "collaborations, including those with X"
]
_BEFORE = [(kind, reach, re.compile(p, re.I)) for kind, reach, p in BEFORE] + [("", "prep", re.compile(p, re.I)) for p in BLOCKERS]
_LIST_OPENER = re.compile(r"\b(?:including|such as|like|namely|primarily|principally|particularly|notably|e\.g\.|of which (?:is|are)|"
                          r"which includes?|consisting of)\s|:\s|\s[\u2013\u2014-]\s", re.I)
# "competes with other security vendors including X": the noun is the one of the competitors
_GOVERNED = re.compile(r"\bcompet\w*\b[^.;]{0,70}\b(?:with|against|from)\b[^.;,]{0,60}$", re.I)
_OBJECT = re.compile(r"\b(?:to|for|by|with|from)\s+$", re.I)
_COPULA = re.compile(r"\b(?:is|are|was|were)$", re.I)
_OF_A_MARKET = re.compile(r"\b(?:industry|market|sector)\s+$", re.I)
_POSSESSIVE = re.compile(rf"^{_OUR}\b", re.I)
# "companies that compete with X": the competitors of X, not of who writes
_THIRD = re.compile(r"\b(?:companies|customers|clients|parties|entities|firms|businesses|airlines|retailers|manufacturers|others|those)\s+"
                    r"(?:that|which|who)\s+(?:may\s+|also\s+|could\s+|currently\s+)?$", re.I)
_MEANS = re.compile(r"\b(?:through|via|using|by means of|on behalf of)\b", re.I)
_ENDS_OPEN = re.compile(rf"\b{_OPEN}$", re.I)
_STARTS_OPEN = re.compile(rf"\s*(?:[:(\u2013\u2014-]|(?:{_OPEN}|namely|primarily|principally)\b)", re.I)
_JOINED = re.compile(r"[\s,]*(?:and|or|&|as well as)\b", re.I)
_TAIL = re.compile(r"\s*,?\s*(?:and|or)\s+(?:a (?:variety|number) of\s+|many\s+|several\s+|various\s+|numerous\s+)?other\b", re.I)
_US = re.compile(r"\b(?:we|our|us|the company(?:['\u2019]s)?)\b", re.I)
_TIGHT = re.compile(r"\s*(?:the\s+)?")
_ADJACENT = re.compile(r"[\s,:(\u2013\u2014-]*")

# What can stand between two names of one list.
# (a word is taken whole or not at all: without the lookahead a failed match would try every way to cut it)
_LIST = r"(?:[A-Z0-9][\w&.'\u2019\-]*(?![\w&.'\u2019\-])|[\s,/\u00ae\u2122]|and\b|or\b|&|the\b|as well as\b|its affiliates\b|\([^)]{0,40}\))*"
_NOUN = r"(?P<noun>customers?|suppliers?|vendors?|competitors?)"
_NO = r"(?!not\b|no\b|neither\b|never\b)"
_SHARE = r"(?:approximately\s+|about\s+|more than\s+|over\s+|nearly\s+|almost\s+)?\d+(?:\.\d+)?\s?%(?:\s*(?:,|and)\s*\d+(?:\.\d+)?\s?%)*"
# the noun closes the statement ("is our largest customer."), it does not describe something ("customer satisfaction")
_CLOSED = r"(?=\s*(?:[,.;:)]|$|(?:of|in|for|and|to|with|that|who|which|as)\b))"
_PLAIN_WORDS = r"(?:(?!\w+ing\b)[\w-]+\s+)"
# (kind or "" when the noun of the match says it, pattern anchored at the end of the list the name is in, True when
# the words must follow the list without a comma: a verb whose subject is the list)
# "X provides us with updated cost estimates", "with the right to": information or a right, not a supply
_NOT_A_SUPPLY = (r"(?!\s+with\s+(?:[\w-]+\s+){0,3}?(?:estimates?|information(?!\s+technology)|notices?|reports?|guidance|feedback|"
                 r"updates?|(?:the|an?)\s+(?:right|option|opportunity|ability|flexibility))\b)")
AFTER: list[tuple[str, str, bool]] = [
    ("", rf"\s*,?\s*(?:which\s+)?(?:is|are|was|were|remains?|remained|has been|have been|became|continue[sd]?\s+to\s+be)\s+{_NO}"
         rf"(?:also\s+|currently\s+|each\s+|both\s+)?(?:one of\s+|among\s+)?(?:our|the company's|its|a|an|the)?\s*{_PLAIN_WORDS}{{0,5}}?"
         rf"{_NOUN}\b{_CLOSED}", False),
    ("", rf"\s*,\s+(?:one of\s+)?(?:our|the company's|a|an)\s+{_PLAIN_WORDS}{{0,4}}?{_NOUN}\b{_CLOSED}", False),
    ("", rf"\s*,?\s*(?:and|or)\s+(?:a (?:variety|number) of\s+|many\s+|several\s+|various\s+|numerous\s+)?other\s+"
         rf"{_PLAIN_WORDS}{{0,3}}?{_NOUN}\b{_CLOSED}", False),
    ("customer", rf"\s*,?\s*(?:each\s+|individually\s+)?(?:accounted for|represented|comprised|constituted)\s+{_SHARE}\s+of\s+"
                 r"(?:[\w'\u2019-]+\s+){0,6}?(?:sales|revenues?)\b", False),
    ("supplier", rf"\s*,?\s*(?:each\s+|individually\s+)?(?:accounted for|represented|comprised|constituted)\s+{_SHARE}\s+of\s+"
                 r"(?:[\w'\u2019-]+\s+){0,6}?(?:purchases|cost of (?:goods sold|sales|revenues?)|merchandise|inventory)\b", False),
    ("supplier", r"\s+(?:also\s+|currently\s+)?(?:manufactures?|supplies|supply|provides?|hosts?|produces?|fabricates?|assembles?)\s+"
                 r"(?:(?:substantially\s+)?(?:all|most|some|certain|a majority|the majority)\s+of\s+)?"
                 rf"(?:us\b{_NOT_A_SUPPLY}|our\b|[^.;,]{{0,50}}?\b(?:for us|to us)\b)", True),
    ("competitor", r"\s*,?\s*(?:(?:also|each|all|both|currently|now)\s+)*(?:(?:have|has|offer|offers|sell|sells|provide|provides|market|"
                   r"markets)\s+(?:[\w-]+\s+){0,3}?(?:that|which)\s+)?compet(?:es|e|ed)\s+(?:directly\s+)?(?:with|against)\s+"
                   r"(?:us|our|(?:certain|some|many)\s+of\s+our)\b", False),
    ("customer", r"\s+(?:also\s+)?(?:purchases?|purchased|buys?|bought|licenses?)\b[^.;,]{0,60}?\bfrom us\b", True),
]
# the names of a list keep their capitals: only the words of the cue are read without looking at the case
_AFTER = [(kind, re.compile(rf"(?P<gap>{_LIST})(?P<cue>(?i:{p}))"), verb) for kind, p, verb in AFTER]
_KIND_OF_NOUN = {"customer": "customer", "supplier": "supplier", "vendor": "supplier", "competitor": "competitor"}

# The sentence speaks of something else.
NOT_A_LINK = re.compile(
    r"\bpeer group\b|\bindex\b|\bcomparator\b|\blawsuit|\blitigation\b|\bcomplaint\b|\bplaintiff|\bdefendant|\binfring|"
    r"\bpatent(?:s|ed)?\b|\bacquir(?:e|ed|es|ing)\b|\bacquisition\b|\bmerger\b|\bmerged\b|\bdivest|\bspin-?off\b|\bspun\b|\bformerly\b|"
    r"\bindemnif|\bseparation\b|\bcredit agreement\b|\bunderwriter|\btrustee\b|\bmember of the board\b|\bdirector of\b|\bserved as\b|"
    r"\bemployed by\b|\bprior to joining\b|\bofficer of\b|\bshareholder|\bstockholder|\bbeneficial owner|"
    r"\bmarketable securities\b|\brepurchase|\b(?:payment|performance)\s+obligations\b|"
    r"\bfor\s+(?:[\w-]+\s+){0,3}?(?:talent|employees|personnel|engineers|executives)\b", re.I)
# Before a name (or before the list it is in): words that turn the statement round, or make of the name the
# description of something else ("issuers of Visa and Mastercard cards").
_TURNED = re.compile(r"(?:\bunlike|\bformer|\bex-|\bnot\b[^,;]{0,30}|\bno longer\b[^,;]{0,30}|\bother than|\bexcept(?: for)?|\bexcluding|"
                     r"\b(?:issuers?|resellers?|sellers?|users?|holders?|owners?|licensees?|franchisees?|distributors?|retailers?)\s+of)\s+"
                     rf"{_LIST}$")


# "we depend on X for a large part of our revenue", "our revenues depend on X": X is a customer, not a supplier
_FOR_REVENUE = re.compile(rf"{_LIST}\s*for\s+(?:a\s+)?(?:[\w-]+\s+){{0,4}}?(?:of\s+)?(?:our|total|net)\s+(?:[\w-]+\s+){{0,2}}?(?:revenues?|sales)\b")
_RELY = re.compile(r"\b(?:rel(?:y|ies|ied)|depend|reliant|reliance)", re.I)
_REVENUE = re.compile(r"\b(?:revenues?|sales)\b", re.I)                     # "our revenues are dependent on X"
# After a name (or after the list it is in): the name describes someone else ("Microsoft approved manufacturers")...
_APPROVED = re.compile(rf"{_LIST}(?:[- ]?(?:approved|authorized|authorised|certified|designated|licensed))\b")
# ...or, for a customer, the things that are sold ("revenue from the Toyota, Ford and Honda brands": a dealer of them).
_GOODS = re.compile(rf"{_LIST}(?:[- ]?branded\b|\s*(?:brands?|products?|devices?|vehicles?|cards?|phones?|consoles?)\b)")


@dataclass(frozen=True)
class Link:
    source: str          # key of the company that writes
    target: str          # key of the company named
    kind: str            # customer, supplier, competitor: what the target is for the source
    sentence: str
    named: str           # the name as written in the sentence
    cue: str             # the words that state the relation


@dataclass(frozen=True)
class _Cue:
    start: int
    end: int
    kind: str            # "" for a blocker
    reach: str


def _cues(sentence: str) -> list[_Cue]:
    """The cues before a name and the blockers of a sentence, in order. A cue inside a longer one is dropped,
    whatever the kind: "competing products sold by" is one cue, not a cue and a blocker."""
    found = [_Cue(m.start(), m.end(), kind, reach) for kind, reach, pat in _BEFORE for m in pat.finditer(sentence)]
    found.sort(key=lambda c: (c.start, -(c.end - c.start), c.reach == "weak", c.kind == ""))
    kept: list[_Cue] = []
    for c in found:
        if kept and c.start < kept[-1].end and c.end <= kept[-1].end:
            continue
        back = sentence[max(0, c.start - 130):c.start]
        noun = c.kind in ("customer", "supplier") and c.reach in ("list", "weak") and not _POSSESSIVE.match(sentence[c.start:c.end])
        if noun and _GOVERNED.search(back):
            c = _Cue(c.start, c.end, "competitor", "list")        # "competes with other vendors including X"
        elif noun and c.kind == "supplier" and _OF_A_MARKET.search(back):
            c = _Cue(c.start, c.end, "", c.reach)                 # "key industry suppliers such as X"
        elif c.reach == "list" and _OBJECT.search(back) and _COPULA.search(sentence[c.start:c.end]):
            c = _Cue(c.start, c.end, c.kind, "weak")              # "cards issued to our customers are part of ..."
        elif noun and c.reach == "list" and any(k.kind == "competitor" for k in kept):
            c = _Cue(c.start, c.end, "", "list")                  # a list of kinds of competitors, too long to tell
        elif c.kind == "competitor" and c.reach == "prep" and _THIRD.search(back):
            c = _Cue(c.start, c.end, "", "prep")                  # "companies that compete with X"
        kept.append(c)
    return kept


def _reaches(sentence: str, cue: _Cue, start: int) -> bool:
    gap = sentence[cue.end:start]
    if ";" in gap:
        return False
    if cue.reach in ("weak", "tight"):               # the name right after: "five suppliers - X", "revenue from the X"
        return bool((_ADJACENT if cue.reach == "weak" else _TIGHT).fullmatch(gap))
    if cue.reach == "list":
        # the noun opens the list itself ("customers include") or the list starts right after it ("our largest
        # customers, X and Y", "our key customers, including X", "our end customer X"; not "our customers and X",
        # not "important to our customers, as both X and Y change their rules"). Between
        # "competitors" and the word that opens the list there can be more ("competitors who ..., such as X"):
        # the others are too often the subject of a sentence about something else ("our customers may also
        # reach us through social media, including X").
        opened = _ENDS_OPEN.search(sentence[cue.start:cue.end]) or _STARTS_OPEN.match(gap) \
            or (re.fullmatch(_LIST, gap) and not _JOINED.match(gap)) or (cue.kind == "competitor" and _LIST_OPENER.search(gap))
        return bool(opened) and len(gap) <= REACH_LIST
    if re.match(r"\s*us\b", gap):
        return False                                   # "dependent upon us or X"
    if _MEANS.search(gap):
        return False                                   # "we sell to end users via X", "to our staff through carriers including X"
    return len(gap) <= (REACH_OPENED if _LIST_OPENER.search(gap) else REACH_PREP)


def _before(sentence: str, cues: list[_Cue], start: int, last: tuple[_Cue, int] | None) -> _Cue | None:
    """The cue (or the blocker) that reaches the name starting at `start`: the nearest before it.
    last: the cue taken by the name before this one and where that name ended, to pass it along a list."""
    prior = [c for c in cues if c.end <= start]
    strong = [c for c in prior if c.reach != "weak"]
    if strong:
        cue = max(strong, key=lambda c: c.end)
        chained = bool(last and last[0] == cue and start - last[1] <= CHAIN and ";" not in sentence[last[1]:start])
        if chained or _reaches(sentence, cue, start):
            # another kind within reach, and this cue not right before the name: two readings
            others = {c.kind for c in strong if c.kind and c.kind != cue.kind and _reaches(sentence, c, start)}
            others |= {c.kind for c in prior if c.reach == "weak" and c.start >= cue.end and c.kind != cue.kind}
            attached = chained or re.fullmatch(_LIST, sentence[cue.end:start]) is not None
            return cue if not cue.kind or not others or attached else None
    if prior:
        cue = max(prior, key=lambda c: c.end)
        # a supplier named alone is ours when the sentence has spoken of us: "our systems are built on products from
        # premier vendors X and Y", not "the market is dominated by one supplier, X, with a broader range than ours"
        if cue.reach == "weak" and _reaches(sentence, cue, start) and (cue.kind != "supplier" or _US.search(sentence[:cue.start])):
            return cue
    return None


def _after(sentence: str, end: int) -> tuple[str, int, int, int, bool] | None:
    """(kind, start of the cue, end, characters between the name and the cue, whether the cue is a verb whose
    subject is the name) for the words after a name."""
    rest = sentence[end:end + REACH_AFTER + 160]
    best = None
    for kind, pat, verb in _AFTER:
        m = pat.match(rest)
        if not m or len(m.group("gap")) > REACH_AFTER or (verb and m.group("gap").rstrip().endswith(",")):
            continue
        if not kind:
            kind = _KIND_OF_NOUN[m.group("noun").lower().rstrip("s")]
        gap = len(m.group("gap").strip(" ,"))
        if best is None or gap < best[3]:
            best = (kind, end + m.start("cue"), end + m.end("cue"), gap, verb)
    return best


_DEFINED = re.compile(r"\(\s*(?:the\s+)?[\"\u201c]?([A-Z][A-Z&]{1,4})s?[\"\u201d]?\s*\)")


def own_acronyms(text: str, matcher) -> frozenset[str]:
    """The acronyms of companies that this report uses for something else: it defines them in brackets after
    words that are not the company ("Uninterruptible Power Supplies ("UPS")", "age-related macular degeneration
    (AMD)"). Returned as written in the report."""
    out: set[str] = set()
    for m in _DEFINED.finditer(str(text or "")):
        word = m.group(1)
        keys = {key for _, _, key in matcher.first.get(word.lower(), ()) if word.lower() in matcher.acronyms}
        if not keys:
            continue
        before = text[max(0, m.start() - 100):m.start()]
        named = [(k, b) for k, _, b in matcher.locate(before, prose=True) if k in keys]
        if not any(len(before) - b <= 3 for _, b in named):
            out.add(word)
    return frozenset(out)


def links_in(sentence: str, source: str, matcher, not_names: frozenset[str] = frozenset()) -> list[Link]:
    """The links one sentence states. matcher: xn.names.Matcher of the companies that can be named.
    not_names: words that in this report are not the name of a company (own_acronyms)."""
    if len(sentence) > MAX_SENTENCE or NOT_A_LINK.search(sentence):
        return []
    names = [(k, a, b) for k, a, b in matcher.locate(sentence, prose=True) if k != source and sentence[a:b] not in not_names]
    if not names or len({k for k, _, _ in names}) > MAX_NAMES:
        return []
    cues = _cues(sentence)
    out: dict[tuple[str, str], Link] = {}
    last: tuple[_Cue, int] | None = None
    for key, a, b in names:
        if _TURNED.search(sentence[max(0, a - 140):a]):
            last = None
            continue
        if _APPROVED.match(sentence, b):
            last = None
            continue
        before = _before(sentence, cues, a, last)
        last = (before, b) if before else None
        after = _after(sentence, b)
        if after and after[4] and before and not before.kind:
            after = None                               # "our collaboration with X provides us": the subject is the collaboration
        if after and before and before.kind and _TAIL.match(sentence, after[1]):
            after = None                               # "competition from X, Y and other vendors": the end of the same list
        kinds: list[tuple[str, str]] = []
        if before and before.kind and not (after and after[3] < len(sentence[before.end:a].strip(" ,"))):
            kinds.append((before.kind, sentence[before.start:before.end]))
        if after and (not kinds or (after[3] == 0 and after[0] != kinds[0][0])):
            kinds.append((after[0], sentence[after[1]:after[2]].strip(" ,")))
        for kind, cue in kinds:
            if kind == "supplier" and _RELY.search(cue) and (_FOR_REVENUE.match(sentence, b) or _REVENUE.search(cue)):
                kind = "customer"
            if kind == "customer" and _GOODS.match(sentence, b):
                continue
            out.setdefault((key, kind), Link(source, key, kind, sentence, sentence[a:b], cue))
    return list(out.values())


def links_of(text: str, source: str, matcher) -> list[Link]:
    """All the links of a report, each (target, kind) once: the first sentence that states it."""
    seen: dict[tuple[str, str], Link] = {}
    not_names = own_acronyms(text, matcher)
    for s in sentences(text):
        for link in links_in(s, source, matcher, not_names):
            seen.setdefault((link.target, link.kind), link)
    return list(seen.values())
