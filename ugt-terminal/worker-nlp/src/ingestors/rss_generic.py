import asyncio
import time
from typing import Any, Dict, List, Optional

import aiohttp
import feedparser
import structlog

logger = structlog.get_logger()


class RSSGenericIngestor:
    def __init__(self, feeds: List[Dict[str, Any]]):
        self.feeds = feeds

    async def fetch_latest(self) -> List[Dict[str, Any]]:
        tasks = [self.fetch_feed(config) for config in self.feeds]
        results = await asyncio.gather(*tasks, return_exceptions=True)

        articles: List[Dict[str, Any]] = []
        for i, result in enumerate(results):
            if isinstance(result, list):
                articles.extend(result)
            elif isinstance(result, BaseException):
                feed_name = self.feeds[i].get("name", "?") if i < len(self.feeds) else "?"
                logger.warning("rss_feed_failed", feed=feed_name, error=str(result))
        return articles

    async def fetch_feed(self, config: Dict[str, Any]) -> List[Dict[str, Any]]:
        timeout = aiohttp.ClientTimeout(total=25)
        feed_name = config.get("name", "?")
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.get(config["url"]) as resp:
                if resp.status >= 400:
                    logger.warning(
                        "rss_http_error",
                        feed=feed_name,
                        url=config["url"],
                        status=resp.status,
                    )
                    return []
                xml = await resp.text()

        feed = feedparser.parse(xml)
        if feed.bozo and getattr(feed, "bozo_exception", None):
            logger.warning(
                "rss_parse_warning",
                feed=feed_name,
                url=config["url"],
                error=str(feed.bozo_exception),
            )
        articles = []
        for entry in self._select_entries(feed.entries, config.get("max_items")):
            published_parsed = getattr(entry, 'published_parsed', None)
            published_at = entry.get('published') or entry.get('updated')
            if not published_at and published_parsed:
                published_at = time.strftime('%Y-%m-%dT%H:%M:%SZ', published_parsed)

            body = entry.get("summary") or entry.get("description") or ""
            if not body and config.get("paywalled"):
                # An empty body triggers the browser fallback, useless on a paywall.
                body = entry.get("title") or ""

            articles.append({
                "external_id": entry.get("id") or entry.get("link") or entry.get("title"),
                "source_code": config['name'].upper(),
                "class": config.get('class', 'tradfi'),
                "url": entry.get("link"),
                "title": entry.get("title"),
                "body": body,
                "published_at": published_at,
            })

        return articles

    @staticmethod
    def _select_entries(entries: List[Any], max_items: Optional[int]) -> List[Any]:
        """Most recent `max_items` entries without repeats. Every entry goes
        through the NLP models at each poll, so long feeds need a cap."""
        if not max_items:
            return entries
        unique = {entry.get("id") or entry.get("link"): entry for entry in entries}
        epoch = time.gmtime(0)
        recent = sorted(
            unique.values(),
            key=lambda entry: tuple(entry.get("published_parsed") or epoch),
            reverse=True,
        )
        return recent[:max_items]
