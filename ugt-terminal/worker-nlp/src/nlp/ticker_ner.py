import re
from typing import Dict, List

from .companies import COMPANY_NAMES, COMPANY_PATTERNS, COMPANY_SYMBOLS

EXCHANGES = r'NASDAQ|Nasdaq|NYSE|Nyse|NYSEARCA|AMEX|BIT|Borsa Italiana'


class TickerNER:
    def __init__(self):
        # Whitelist: aligned with dashboard watchlist + common majors / indices
        self.whitelist = {
            "BTC", "ETH", "SOL", "SUI", "XRP", "BNB", "ADA", "DOGE", "AVAX", "DOT", "LINK",
            "SPX", "NDX", "NASDAQ", "TSLA", "AAPL", "NVDA",
            "DXY", "EURUSD", "GOLD",
            "EUR", "USD", "JPY", "GBP",
        }
        # Regex for cashtags: $BTC, $ETH
        self.cashtag_regex = re.compile(r'\$([A-Z]{2,6})\b')
        # Simple alias map (whole words, case-insensitive)
        self.aliases = {
            "bitcoin": "BTC",
            "bitcoins": "BTC",
            "ether": "ETH",
            "ethereum": "ETH",
            "solana": "SOL",
            "sui": "SUI",
            "nasdaq": "NASDAQ",
            "s&p 500": "SPX",
            "s&p500": "SPX",
            "sp500": "SPX",
            "dollar index": "DXY",
            "euro/dollar": "EURUSD",
            "eur/usd": "EURUSD",
            "gold": "GOLD",
            "xau": "GOLD",
            "xauusd": "GOLD",
        }
        self.alias_regex = self._any_of(self.aliases)

        # Companies, by name. Case matters: "Nvidia" or "NVIDIA", never "visa".
        self.company_names: Dict[str, str] = {}
        for symbol, names in COMPANY_NAMES.items():
            for name in names:
                self.company_names[name] = symbol
                self.company_names[name.upper()] = symbol
        self.company_regex = self._any_of(self.company_names)
        self.company_patterns = [
            (re.compile(pattern), symbol)
            for symbol, patterns in COMPANY_PATTERNS.items()
            for pattern in patterns
        ]
        # Companies, by explicit ticker: $COST, (COST), NASDAQ: COST. A bare
        # word is not enough, since many tickers are words (COST, NOW, CAT).
        self.company_ticker_regex = re.compile(
            r'(?<!\w)\$(?P<cashtag>[A-Z]{1,5}(?:\.[A-Z])?)(?!\w)'
            r'|\((?P<bare>[A-Z]{3,5})\)'
            rf'|\b(?:{EXCHANGES}): ?(?P<listed>[A-Z]{{1,5}}(?:\.[A-Z])?)(?!\w)'
        )

    @staticmethod
    def _any_of(names) -> re.Pattern:
        # Longest first, so "JPMorgan Chase" wins over "JPMorgan".
        ordered = sorted(names, key=len, reverse=True)
        return re.compile(r'(?<!\w)(?:' + '|'.join(map(re.escape, ordered)) + r')(?!\w)')

    def extract(self, text: str) -> List[str]:
        """Symbols mentioned in the text: watchlist assets first, then
        companies, each in order of appearance."""
        found: Dict[str, None] = {}  # insertion-ordered set

        # 1. Cashtags
        for tag in self.cashtag_regex.findall(text.upper()):
            if tag in self.whitelist:
                found[tag] = None

        # 2. Whitelist lookup (exact matches)
        for word in re.findall(r'\b[A-Z]{2,6}\b', text.upper()):
            if word in self.whitelist:
                found[word] = None

        # 3. Aliases (case-insensitive)
        for alias in self.alias_regex.findall(text.lower()):
            found[self.aliases[alias]] = None

        # 4. Companies
        for symbol in self._companies(text):
            found[symbol] = None

        return list(found)

    def _companies(self, text: str) -> List[str]:
        text = text.replace('\u2019', "'")
        hits = [
            (match.start(), self.company_names[match.group()])
            for match in self.company_regex.finditer(text)
        ]
        for pattern, symbol in self.company_patterns:
            hits.extend((match.start(), symbol) for match in pattern.finditer(text))
        for match in self.company_ticker_regex.finditer(text):
            symbol = match.group(match.lastgroup)
            if symbol in COMPANY_SYMBOLS:
                hits.append((match.start(), symbol))
        return [symbol for _, symbol in sorted(hits)]
