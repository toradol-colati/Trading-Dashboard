"""The companies a news item is about.

UGT tags a news item with the companies its recogniser finds in the title or in the summary; a longer list of
companies is searched in the title by name (xn.names). To be named is not to be the subject: a bank that a
title names only as the author of a judgement on something else (xn.authors) is not a company of that news.
One reading for the projects that ask what a news item touches (NA 1) and what is tied to it (NA 2), so that
the same title gives the same companies in both.
"""
from __future__ import annotations

from . import authors, funds
from .names import Matcher

# Found only through the tag of UGT: the name is a common word of the titles ("Strategy": the four recognitions
# read by hand were all something else), and the recogniser of UGT wants Saylor or MicroStrategy beside it.
TAG_ONLY = frozenset({"MSTR"})


class Reader:
    """Finds the companies of the list in the news of UGT."""

    def __init__(self, universe: dict[str, tuple[str, ...]]):
        self.matcher = Matcher({t: list(n) for t, n in universe.items()})
        self.tagged = set(funds.ugt_companies()) & set(universe)
        self.judges = authors.judges({t: list(n) for t, n in universe.items()})

    def companies(self, article: dict) -> tuple[set[str], set[str]]:
        """(companies the news is about, judges left out).

        UGT tags a company named in the title or in the summary. For a judge only the title counts: a bank
        named in a summary is the source of a view more often than not, and the rule that tells the two
        apart was measured on titles. In the title, a judge named only as an author is left out."""
        title = str(article.get("title") or "")
        spans = [s for s in self.matcher.locate(title) if s[0] not in TAG_ONLY]
        in_title = {k for k, _, _ in spans}
        by_tag = {str(t).upper() for t in article.get("tickers") or []} & self.tagged
        left_out = authors.author_only(title, spans, self.judges) | ((by_tag & self.judges) - in_title)
        return (by_tag | in_title) - left_out, left_out
