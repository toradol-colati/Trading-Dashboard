"""Who is named in a title as the author of a judgement, not as the subject of the news.

"Oil to reach 100 dollars, Goldman Sachs says" names a bank and says nothing about it. For what a news
does to a portfolio, or to the companies linked to the one in the news, author and subject are different
things. The companies that give judgements on others for a living are few (banks with a research desk,
rating agencies, large asset managers: JUDGE_NAMES): only for them, a place where the name is followed by
a verb of opinion on something else, or closes the title after a colon or a comma, is the place of an
author. A judge is left out of a title only when every place where it is named is of this kind, and the
title has no word about the affairs of the judge itself (its staff, its bonuses, its trading revenue).

Measured on the titles of the outlets UGT reads, on a half never used to write the rules: docs/na2.md.
"""
from __future__ import annotations

import re
from typing import Iterable

from .na1 import clean_name

JUDGE_NAMES = frozenset({
    "GOLDMAN SACHS", "MORGAN STANLEY", "JPMORGAN CHASE", "BANK OF AMERICA", "CITIGROUP", "WELLS FARGO", "UBS", "DEUTSCHE BANK", "BARCLAYS",
    "HSBC", "BNP PARIBAS", "TRUIST FINANCIAL", "ROYAL BANK OF CANADA", "MITSUBISHI UFJ FINANCIAL", "BANCO SANTANDER", "MOODYS", "S&P GLOBAL",
    "BLACKROCK", "CHARLES SCHWAB"})

# between the name and the verb: another name of a list ("Morgan Stanley, Goldman strategists see"), the possessive,
# a role, the name of a person ("Morgan Stanley's Wilson", "Citi analyst")
_WHO = (r"(?:,\s+[A-Z][\w.&'\u2019-]*(?:\s+[A-Z][\w.&'\u2019-]*)?)?(?:['\u2019]s)?"
        r"(?:\s+(?:[A-Z][\w.'\u2019-]*|(?i:analysts?|strategists?|economists?|team|chief|research|exec(?:utive)?s?|ceo|cio|cfo|head|boss|quants?)))" + "{0,3}?")
_OPINION = r"(?i:says?|sees?|warns?|expects?|predicts?|forecasts?|believes?|thinks?|reckons?|estimates?|recommends?|favou?rs?|prefers?|flags?|touts?|urges?|advises?|doubts?)"
_RATES = r"(?i:upgrades?|downgrades?|reiterates?|reaffirms?)"
_MOVES = r"(?i:initiates?|maintains?|raises?|cuts?|lowers?|boosts?|lifts?|trims?|slashes?|hikes?|starts?|resumes?|keeps?|sticks?)"
_GRADE = r"(?:buy|sell|hold|neutral|overweight|underweight|outperform|underperform|equal[- ]weight|market[- ]perform)"
_STANCE = r"(?i:bullish|bearish|overweight|underweight|upbeat|cautious|optimistic|pessimistic|positive|negative)"

# the name, then what it says
_SAYS = re.compile(r"^" + _WHO + r"\s+" + _OPINION + r"\b(?P<rest>.*)$", re.S)
_RATING = re.compile(r"^" + _WHO + r"\s+" + _RATES + r"\b(?P<rest>.*)$", re.S)
_MOVE = re.compile(r"^" + _WHO + r"\s+" + _MOVES + r"\b(?P<rest>.*)$", re.S)
_LEANS = re.compile(r"^" + _WHO + r"\s+(?:(?i:is|turns?|stays?|remains?|gets?|grows?)\s+)?(?:(?i:more|less|still)\s+)?" + _STANCE + r"\s+(?i:on|about|towards?|over)\b")
# the name closes the title: "..., Goldman Sachs says", "...: JPMorgan", "..., says JPMorgan", "... at Wells Fargo"
_SAYS_END = re.compile(r"^" + _WHO + r"\s+(?i:says?|said|warns?|finds?|estimates?|predicts?)\s*\.?$")
_NAME_END = re.compile(r"^(?:['\u2019]s)?(?:\s+(?i:group|& co(?:mpany)?\.?|securities|research|analysts?|strategists?|economists?|ceo|cio|cfo|chief|chairman|"
                       r"president|executive|exec))*(?:\s+[A-Z][\w.'\u2019-]*){0,2}\s*\.?$")
_BEFORE_SAID = re.compile(r"(?:[:\u2013\u2014]|\s-|(?i:\bsays|\baccording to|\bper))\s*$")
_BEFORE_RATED = re.compile(r"(?i:\b(?:at|by|from)(?:\s+analysts\s+at)?(?:\s+the)?)\s*$")
_CLAUSE = re.compile(r"[,;:]\s*$")

# what makes a verb of the list a judgement on others
_HARD = re.compile(r"(?i)\b(?:price targets?|target prices?|ratings?|coverage|to\s+['\u2018\u2019\"]?" + _GRADE + r")\b|\bPT\b")
_SOFT = re.compile(r"(?i)^(?P<between>.*?)\b(?:forecasts?|estimates?|outlook|view|call|targets?)\b(?P<about>\s+(?:for|on|of)\s+\w)?")
_RATED = re.compile(r"(?i)\b(?:price targets?|target prices?|ratings?|coverage|upgraded|downgraded|initiated|reiterated|" + _GRADE + r")\b|\bPT\b")
# the judge speaks of itself
_SELF = re.compile(r"^\s+(?:(?i:that)\s+)?(?!(?i:it['\u2019]s|it is)\s+(?i:time)\b)"
                   r"(?i:it|its|it['\u2019]s|he|she|they|will|would|plans?|to|no|not|(?:the\s+)?(?:bank|firm|company|lender)|staff|employees|workers|"
                   r"bankers|traders|clients|customers)\b(?!['\u2019]|s\b)")
_OWN = re.compile(r"(?i)\b(?:bonus(?:es)?|staff|employees|workers|headcount|layoffs?|job cuts?|jobs|hiring|branch(?:es)?|dividend|buyback|its own|"
                  r"(?:trading|banking|fee|quarterly|record|net interest|its) (?:revenue|profit|income)|net interest income|loan loss(?:es)?|"
                  r"successor|headquarters|expenses|lawsuits?|suit|sued|sues|court|trial|claims that|allegations?|accus\w+|consent order|settle\w*|fine[sd]?|"
                  r"penalt\w+|probe|investigation|whistleblower|misconduct|victims?)\b")
_OUTLET = re.compile(r"\s*(?:\s-|\s[|\u2013\u2014]|-\s)\s*[^|\u2013\u2014:,]{2,40}$")


def judges(companies: dict[str, Iterable[str] | str]) -> set[str]:
    """Keys of the companies of a list that give judgements on others for a living."""
    out = set()
    for key, names in companies.items():
        if any(clean_name(n) in JUDGE_NAMES for n in ([names] if isinstance(names, str) else names)):
            out.add(key)
    return out


def _author(head: str, tail: str, whole: str) -> bool:
    """True when the name between head and tail stands where an author stands."""
    m = _SAYS.match(tail)
    if m and not _SELF.match(m.group("rest")):
        return True
    m = _RATING.match(tail)
    if m and not _SELF.match(m.group("rest")):
        return True
    m = _MOVE.match(tail)
    if m and not _SELF.match(m.group("rest")):
        rest = m.group("rest")
        soft = _SOFT.match(rest)
        if _HARD.search(rest) or (soft and (soft.group("between").strip() or soft.group("about"))):      # "cuts forecast" alone is its own forecast
            return True
    if _LEANS.match(tail):
        return True
    if _SAYS_END.match(tail) and (not head.strip() or _CLAUSE.search(head)):
        return True
    if _NAME_END.match(tail):
        if _BEFORE_SAID.search(head) or (_BEFORE_RATED.search(head) and _RATED.search(whole)):
            return True
    return False


def author_only(title: str, spans: list[tuple[str, int, int]], judge_keys: set[str]) -> set[str]:
    """The judges that the title names only as authors. spans: what Matcher.locate found in the title."""
    text = str(title or "")
    mine = [(k, a, b) for k, a, b in spans if k in judge_keys]
    if not mine:
        return set()
    m = _OUTLET.search(text)
    if m and all(b <= m.start() for _, _, b in spans):       # the name of the outlet at the end is not part of the sentence
        text = text[:m.start()]
    if _OWN.search(text):
        return set()
    verdict: dict[str, bool] = {}
    for key, a, b in mine:
        verdict[key] = verdict.get(key, True) and _author(text[:a], text[b:], text)
    return {k for k, v in verdict.items() if v}
