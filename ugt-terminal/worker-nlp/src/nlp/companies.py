"""Listed companies recognised by TickerNER, by name and by explicit ticker.

To add a company, put its ticker and the names used in headlines in
COMPANY_NAMES. If a name is also a common word or a surname (Visa, Ford,
Circle...), use COMPANY_PATTERNS and require some context instead: a missed
article is better than a wrong tag.
"""
from typing import Dict, List

# Names are matched as whole words, written as here or in full upper case.
COMPANY_NAMES: Dict[str, List[str]] = {
    # Technology and semiconductors
    "NVDA": ["Nvidia"],
    "MSFT": ["Microsoft", "MSFT"],
    "GOOGL": ["Alphabet", "Google", "YouTube", "GOOGL"],
    "AMZN": ["Amazon.com", "Amazon Web Services", "AMZN"],
    "META": ["Meta Platforms", "Facebook", "Instagram", "WhatsApp"],
    "TSLA": ["Tesla"],
    "AVGO": ["Broadcom"],
    "TSM": ["TSMC", "Taiwan Semiconductor"],
    "ASML": ["ASML"],
    "AMD": ["AMD", "Advanced Micro Devices"],
    "QCOM": ["Qualcomm"],
    "MU": ["Micron Technology", "Micron"],
    "TXN": ["Texas Instruments"],
    "AMAT": ["Applied Materials"],
    "LRCX": ["Lam Research"],
    "ARM": ["Arm Holdings"],
    "SMCI": ["Super Micro Computer", "Super Micro", "Supermicro"],
    "DELL": ["Dell Technologies", "Dell"],
    "IBM": ["IBM"],
    "CSCO": ["Cisco"],
    "CRM": ["Salesforce"],
    "ADBE": ["Adobe"],
    "NOW": ["ServiceNow"],
    "INTU": ["Intuit"],
    "PLTR": ["Palantir"],
    "PANW": ["Palo Alto Networks"],
    "CRWD": ["CrowdStrike"],
    "NFLX": ["Netflix"],
    "UBER": ["Uber"],
    "ABNB": ["Airbnb"],
    "SHOP": ["Shopify"],
    "SPOT": ["Spotify"],
    "BABA": ["Alibaba"],
    "SAP": ["SAP"],
    # Crypto-linked stocks
    "COIN": ["Coinbase"],
    "MSTR": ["MicroStrategy", "MSTR"],
    "HOOD": ["Robinhood"],
    "MARA": ["MARA Holdings", "Marathon Digital"],
    "RIOT": ["Riot Platforms"],
    # Finance
    "JPM": ["JPMorgan Chase", "JPMorgan", "JP Morgan", "J.P. Morgan"],
    "GS": ["Goldman Sachs", "Goldman"],
    "MS": ["Morgan Stanley"],
    "BAC": ["Bank of America", "BofA"],
    "C": ["Citigroup", "Citibank"],
    "WFC": ["Wells Fargo"],
    "BLK": ["BlackRock"],
    "BX": ["Blackstone"],
    "SCHW": ["Charles Schwab"],
    "BRK.B": ["Berkshire Hathaway"],
    "MA": ["Mastercard", "MasterCard"],
    "AXP": ["American Express"],
    "PYPL": ["PayPal"],
    # Health
    "LLY": ["Eli Lilly"],
    "NVO": ["Novo Nordisk"],
    "JNJ": ["Johnson & Johnson", "J&J"],
    "UNH": ["UnitedHealth"],
    "PFE": ["Pfizer"],
    "MRNA": ["Moderna"],
    "ABBV": ["AbbVie"],
    "AMGN": ["Amgen"],
    "GILD": ["Gilead Sciences"],
    "BMY": ["Bristol Myers Squibb", "Bristol-Myers Squibb"],
    "TMO": ["Thermo Fisher"],
    # Consumer
    "WMT": ["Walmart"],
    "COST": ["Costco"],
    "HD": ["Home Depot"],
    "NKE": ["Nike"],
    "MCD": ["McDonald's", "McDonalds"],
    "SBUX": ["Starbucks"],
    "KO": ["Coca-Cola", "Coca Cola"],
    "PEP": ["PepsiCo"],
    "PG": ["Procter & Gamble", "P&G"],
    "PM": ["Philip Morris"],
    "DIS": ["Walt Disney"],
    "CMCSA": ["Comcast"],
    "T": ["AT&T"],
    "VZ": ["Verizon"],
    "TMUS": ["T-Mobile US"],
    # Energy and industry
    "XOM": ["Exxon Mobil", "ExxonMobil", "Exxon"],
    "CVX": ["Chevron"],
    "COP": ["ConocoPhillips"],
    "BA": ["Boeing"],
    "LMT": ["Lockheed Martin", "Lockheed"],
    "RTX": ["RTX Corp", "Raytheon"],
    "GE": ["GE Aerospace"],
    "GEV": ["GE Vernova"],
    "CAT": ["Caterpillar Inc"],
    "DE": ["John Deere", "Deere & Co"],
    "HON": ["Honeywell"],
    "GM": ["General Motors"],
    "F": ["Ford Motor"],
    "UPS": ["United Parcel Service"],
    "FDX": ["FedEx"],
    # Italian and Milan-listed companies (Il Sole 24 Ore)
    "UCG": ["UniCredit", "Unicredit"],
    "ISP": ["Intesa Sanpaolo"],
    "BAMI": ["Banco BPM", "Banco Bpm"],
    "BMPS": ["Monte dei Paschi"],
    "ENEL": ["Enel"],
    "ENI": ["Eni"],
    "STLA": ["Stellantis"],
    "RACE": ["Ferrari"],
    "STM": ["STMicroelectronics", "Stmicroelectronics"],
    "PRY": ["Prysmian"],
    "PST": ["Poste Italiane"],
    "TIT": ["Telecom Italia"],
}

# Regular expressions, case-sensitive, for names that are also something else.
COMPANY_PATTERNS: Dict[str, List[str]] = {
    "AAPL": [
        r"(?<!Big )(?<!Fiona )\bApple\b"
        r"(?! (?:[Pp]ies?|[Cc]iders?|[Jj]uice|[Tt]rees?|[Oo]rchards?|[Gg]rowers?|"
        r"[Hh]arvest|[Cc]rop|[Vv]alley|[Bb]lossom|[Ff]estival|[Cc]risp|[Ss]auce|[Ff]arm(?:s|ers?)?)\b)",
    ],
    "AMZN": [
        r"\bAmazon\b(?!\.com)"
        r"(?! (?:[Rr]ain ?[Ff]orests?|[Rr]iver|[Bb]asin|[Ff]orests?|[Jj]ungle|[Rr]egion|"
        r"[Dd]eforestation|[Tt]ribes?|[Dd]elta|[Ff]ires?|[Ss]ummit|[Ff]und)\b)",
    ],
    "META": [r"(?<![-\w])Meta(?=(?:'s)?(?: |,|:|;|\.|$))(?! [Aa]nalys[ie]s\b)"],
    "INTC": [
        r"(?<!US )(?<!U\.S\. )(?<!UK )(?<!Israeli )\bIntel\b"
        r"(?! (?:[Aa]genc|[Oo]fficial|[Cc]hief|[Cc]ommittee|[Cc]ommunity|[Bb]rief|[Ss]haring|[Aa]ward))",
    ],
    "ORCL": [
        r"(?<![Tt]he )(?<![Pp]rice )(?<![Dd]ata )(?<![Cc]hainlink )(?<![Bb]lockchain )(?<!DeFi )\bOracle\b"
        r"(?! (?:of|[Nn]etworks?|[Pp]roviders?|[Pp]roblem|[Aa]ttacks?|[Ee]xploit|[Mm]anipulation|"
        r"[Ss]ervices?|[Ff]eeds?)\b)",
    ],
    "V": [
        r"\bVisa(?= Inc\b| and Mastercard\b| e Mastercard\b|, Mastercard\b|/Mastercard\b)",
        r"\bMastercard(?:,| and| e) Visa\b",
        r"\bVisa(?= (?:stock|shares|earnings|Stock|Shares|Earnings)\b)",
    ],
    "MSTR": [
        r"\bStrategy(?= Inc\b)",
        r"(?s)\bStrategy\b(?=.*\b(?:Saylor|STRC|MSTR|MicroStrategy)\b)",
        r"\bSaylor's Strategy\b",
    ],
    "CRCL": [
        r"\bCircle Internet\b",
        r"\b(?:[Ss]tablecoin|USDC) [Ii]ssuer Circle\b",
        r"\bCircle(?= (?:stock|shares|Stock|Shares)\b)",
        r"(?s)\bCircle\b(?=.*\bUSDC\b)",
    ],
    "C": [r"\bCiti\b(?! (?:Field|Bike|Open)\b)"],
    "DIS": [r"(?<!Norton )\bDisney\b"],
    "MRK": [r"\bMerck\b(?! KGaA\b)"],
    "F": [
        r"\bFord(?= (?:recalls?|Recalls?|stock|shares|Stock|Shares|CEO|F-150|EVs?)\b)",
        r"\bFord(?=(?:,| and) GM\b)",
        r"\bGM(?:,| and) Ford\b",
    ],
    "GM": [
        r"\bGM(?= (?:recalls?|Recalls?|stock|shares|Stock|Shares|CEO|EVs?)\b)",
        r"\bGM(?=(?:,| and) Ford\b)",
        r"\bFord(?:,| and) GM\b",
    ],
    "G": [
        r"(?<![Ss]tati )(?<![Ee]lezioni )(?<![Aa]ffari )(?<![Dd]irettori )(?<![Ss]egretari )"
        r"(?<![Ss]ervizi )(?<![Cc]ondizioni )\bGenerali\b",
    ],
    "LDO": [r"\bLeonardo (?:S\.p\.A|SpA|Spa)\b"],
}

COMPANY_SYMBOLS = frozenset(COMPANY_NAMES) | frozenset(COMPANY_PATTERNS)
