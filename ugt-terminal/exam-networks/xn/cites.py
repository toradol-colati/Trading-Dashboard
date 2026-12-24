"""Two text rules shared by the projects that read the news of other outlets:
which news brand a text cites as its source, and whether a text is about economy and markets.

A citation is counted only in a context of reporting ("according to the Financial Times",
"Reuters reported", "secondo Il Sole 24 Ore"): the bare name of a brand is not enough, because
names such as BBC or Forbes appear in the news for other reasons.
"""
from __future__ import annotations

import re

# brand -> (how the brand is written, sites of the brand itself: never counted as citations)
BRANDS: dict[str, tuple[str, tuple[str, ...]]] = {
    "Reuters": (r"Reuters", ("reuters.com",)),
    "AP": (r"Associated Press|AP", ("apnews.com",)),
    "AFP": (r"AFP|Agence France[- ]Presse", ("afp.com",)),
    "Bloomberg": (r"Bloomberg(?: News| Television| TV)?", ("bloomberg.com",)),
    "WSJ": (r"Wall Street Journal|WSJ", ("wsj.com",)),
    "Financial Times": (r"Financial Times|FT", ("ft.com",)),
    "New York Times": (r"New York Times|NYT", ("nytimes.com",)),
    "Washington Post": (r"Washington Post", ("washingtonpost.com",)),
    "CNBC": (r"CNBC", ("cnbc.com",)),
    "BBC": (r"BBC(?: News)?", ("bbc.com", "bbc.co.uk")),
    "CNN": (r"CNN", ("cnn.com",)),
    "The Guardian": (r"Guardian", ("theguardian.com",)),
    "The Economist": (r"Economist", ("economist.com",)),
    "Politico": (r"Politico", ("politico.com", "politico.eu")),
    "Axios": (r"Axios", ("axios.com",)),
    "Forbes": (r"Forbes", ("forbes.com",)),
    "Business Insider": (r"Business Insider", ("businessinsider.com",)),
    "MarketWatch": (r"MarketWatch", ("marketwatch.com",)),
    "Barron's": (r"Barron['’]?s", ("barrons.com",)),
    "Nikkei": (r"Nikkei(?: Asia)?", ("asia.nikkei.com", "nikkei.com")),
    "Fox News": (r"Fox News|Fox Business", ("foxnews.com", "foxbusiness.com")),
    "ANSA": (r"ANSA", ("ansa.it",)),
    "Il Sole 24 Ore": (r"Sole ?24 ?Ore|Radiocor", ("ilsole24ore.com",)),
    "Corriere della Sera": (r"Corriere della Sera|Corriere", ("corriere.it",)),
    "la Repubblica": (r"Repubblica", ("repubblica.it",)),
    "Milano Finanza": (r"Milano Finanza", ("milanofinanza.it",)),
    "CoinDesk": (r"CoinDesk", ("coindesk.com",)),
    "Cointelegraph": (r"Cointelegraph", ("cointelegraph.com",)),
    "The Block": (r"The Block", ("theblock.co",)),
    "Decrypt": (r"Decrypt", ("decrypt.co",)),
    "Blockworks": (r"Blockworks", ("blockworks.co",)),
    "TechCrunch": (r"TechCrunch", ("techcrunch.com",)),
    "The Information": (r"The Information", ("theinformation.com",)),
}
# the sources read by UGT, by the name used above
UGT_SOURCES = {"FINANCIALTIMES": "Financial Times", "WSJ": "WSJ", "BLOOMBERG": "Bloomberg", "ILSOLE24ORE": "Il Sole 24 Ore",
               "COINDESK": "CoinDesk", "COINTELEGRAPH": "Cointelegraph", "THEBLOCK": "The Block"}

_NAMES = list(BRANDS)
_ANY = re.compile("|".join(f"(?P<b{i}>\\b(?:{BRANDS[k][0]})\\b)" for i, k in enumerate(_NAMES)))
# words of reporting right before the name ...
_BEFORE = re.compile(
    r"(?:according to|reported by|as reported by|first reported by|reports? (?:by|from|in)|told|cited by|citing|"
    r"secondo(?: quanto (?:riporta(?:to da)?|riferisce|scrive|rivela(?:to da)?))?|come (?:riporta(?:to da)?|scrive|riferisce|rivela(?:to da)?)|"
    r"lo (?:scrive|riporta|riferisce|rivela)|(?:interview|intervista) (?:with|to|a|al|alla|con))"
    r"\s+(?:the\s+|il\s+|la\s+|l['’]|al\s+|alla\s+)?$", re.I)
# ... or right after it
_AFTER = re.compile(r"\s+(?:reported|reports|is reporting|has reported|first reported|wrote|writes|scrive|riporta|riferisce|ha riportato|"
                    r"ha scritto|rivela|ha rivelato)\b", re.I)


def find(text: str) -> list[tuple[str, tuple[int, int]]]:
    """Brands cited as a source in the text, once each, with the position of the citation."""
    out: dict[str, tuple[int, int]] = {}
    for m in _ANY.finditer(text):
        brand = _NAMES[int(m.lastgroup[1:])]
        if brand in out:
            continue
        pre = _BEFORE.search(text[max(0, m.start() - 48):m.start()])
        if pre:
            out[brand] = (max(0, m.start() - 48) + pre.start(), m.end())
            continue
        post = _AFTER.match(text, m.end())
        if post:
            out[brand] = (m.start(), post.end())
    return list(out.items())


def own_site(site: str, brand: str) -> bool:
    return any(site == d or site.endswith("." + d) for d in BRANDS[brand][1])


# Economy, markets and crypto: one strong term, or two different generic terms.
_STRONG = re.compile(
    r"\b(?:wall street|nasdaq|s&p ?500|dow jones|ftse|stock markets?|stock exchange|share prices?|shareholders?|earnings|ipo|merger|acquisition|"
    r"takeover|buyout|investors?|inflation|interest rates?|rate cut|rate hike|central banks?|federal reserve|ecb|recession|gdp|tariffs?|"
    r"bitcoin|ethereum|crypto\w*|stablecoins?|blockchain|etfs?|hedge funds?|private equity|treasury yields?|bond yields?|bond markets?|"
    r"oil prices?|crude oil|brent|opec|gold prices?|forex|"
    r"piazza affari|borsa|borse|bce|inflazione|pil|recessione|dazi|criptovalut\w+|azionist\w+|titoli di stato|btp|spread|tassi di interesse|"
    r"utili|fatturato|obbligazion\w+|investitori)\b", re.I)
_TICKERS = re.compile(r"\bFed\b|\bSEC\b|\bBTC\b|\bETH\b")
_WEAK = re.compile(
    r"\b(?:stocks?|shares|markets?|banks?|banking|profits?|revenues?|dollar|euro|oil|gold|trade|deal|funds?|bonds?|yields?|rates|currency|prices|"
    r"economy|economic|mercat[oi]|banc[ah]e?|ricavi|azioni|titoli|prezzi|economia|tassi|petrolio|oro)\b", re.I)


def is_finance(text: str) -> bool:
    if _STRONG.search(text) or _TICKERS.search(text):
        return True
    return len({m.group(0).lower() for m in _WEAK.finditer(text)}) >= 2
