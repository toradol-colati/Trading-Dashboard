import pytest

from src.ingestors.rss_generic import RSSGenericIngestor
from src.nlp.ticker_ner import TickerNER

ner = TickerNER()


@pytest.mark.parametrize("text, expected", [
    ("Nvidia crolla dopo i conti", ["NVDA"]),
    ("NVIDIA and TSMC expand in Arizona", ["NVDA", "TSM"]),
    ("Apple\u2019s App Store faces a new rival", ["AAPL"]),
    ("Goldman Sachs cuts its S&P 500 target", ["SPX", "GS"]),
    ("JPMorgan Chase raises dividend", ["JPM"]),
    ("Visa and Mastercard settle", ["V", "MA"]),
    ("Costco (NASDAQ: COST) beats estimates", ["NASDAQ", "COST"]),
    ("Berkshire Hathaway (NYSE: BRK.B) trims stake", ["BRK.B"]),
    ("$MSFT and $T in focus", ["MSFT", "T"]),
    ("Michael Saylor's Strategy buys more bitcoin", ["BTC", "MSTR"]),
    ("UniCredit e Generali in rialzo", ["UCG", "G"]),
    ("Sui network halts for two hours", ["SUI"]),
    ("Bitcoin, Solana and Sui rally", ["SUI", "BTC", "SOL"]),
    ("SUI, SOL and LINK slide", ["SUI", "SOL", "LINK"]),
    ("$sui leads gains", ["SUI"]),
    ("TSLA, AAPL and NVDA lead", ["TSLA", "AAPL", "NVDA"]),
])
def test_recognised(text, expected):
    assert ner.extract(text) == expected


@pytest.mark.parametrize("text", [
    "Whether the two sides work together is unclear",  # contains "ether"
    "Tether files a lawsuit",                          # "ether", "sui"
    "Goldsboro suitcase maker in pursuit of growth",   # "gold", "sui"
    "Dazi, l'effetto sui mercati europei",
    "Sui mutui arriva una stretta",
    "Click the link to connect the dot",
    "Apple pie prices rise",
    "Fires spread in the Amazon rainforest",
    "Travel visa rules change for students",
    "The Oracle of Omaha retires",
    "US Intel officials warn of attacks",
    "Our long-term strategy does not change",
    "Stati Generali della natalità",
    "What it will cost now",
    "A cat, a target and a gap",
])
def test_not_recognised(text):
    assert ner.extract(text) == []


FEED = """<?xml version="1.0"?><rss version="2.0"><channel><title>t</title>
<item><title>Old</title><guid>1</guid><link>https://x/1</link><description>a</description>
<pubDate>Mon, 21 Dec 2026 10:00:00 GMT</pubDate></item>
<item><title>New</title><guid>3</guid><link>https://x/3</link><description></description>
<pubDate>Wed, 23 Dec 2026 10:00:00 GMT</pubDate></item>
<item><title>Mid</title><guid>2</guid><link>https://x/2</link><description>b</description>
<pubDate>Tue, 22 Dec 2026 10:00:00 GMT</pubDate></item>
<item><title>New</title><guid>3</guid><link>https://x/3</link><description></description>
<pubDate>Wed, 23 Dec 2026 10:00:00 GMT</pubDate></item>
</channel></rss>"""


class _Response:
    status = 200

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def text(self):
        return FEED


async def _fetch(monkeypatch, **options):
    monkeypatch.setattr("aiohttp.ClientSession.get", lambda self, url: _Response())
    config = {"name": "Test", "url": "https://x/rss", **options}
    return await RSSGenericIngestor([config]).fetch_latest()


@pytest.mark.asyncio
async def test_feed_cap_keeps_most_recent_without_repeats(monkeypatch):
    articles = await _fetch(monkeypatch, max_items=2, paywalled=True)
    assert [a["external_id"] for a in articles] == ["3", "2"]
    assert articles[0]["body"] == "New"


@pytest.mark.asyncio
async def test_feed_without_options_is_unchanged(monkeypatch):
    articles = await _fetch(monkeypatch)
    assert [a["external_id"] for a in articles] == ["1", "3", "2", "3"]
    assert articles[1]["body"] == ""
