import logging
import re
from datetime import datetime

import feedparser

from sources.base import BaseSource, register_source

logger = logging.getLogger(__name__)


@register_source("PRENSALATINA")
class PrensaLatinaSource(BaseSource):
    RSS_URL = "https://www.prensa-latina.cu/feed/"

    def scrape(self) -> list[dict]:
        try:
            parsed = feedparser.parse(self.RSS_URL)
        except Exception as e:
            logger.warning("[PRENSALATINA] Error fetching RSS: %s", e)
            return []

        if parsed.bozo and not parsed.entries:
            logger.warning("[PRENSALATINA] RSS parse error: %s", parsed.bozo_exception)
            return []

        articles = []
        seen = set()

        for entry in parsed.entries:
            title = (entry.get("title") or "").strip()
            link = (entry.get("link") or "").strip()

            if not title or not link:
                continue
            if link in seen:
                continue
            seen.add(link)

            preview = ""
            desc = entry.get("description") or ""
            if desc:
                clean = re.sub(r"<[^>]+>", "", desc)
                preview = clean.strip()[:500]

            published = ""
            pub_date = entry.get("published_parsed") or entry.get("updated_parsed")
            if pub_date:
                try:
                    published = datetime(*pub_date[:6]).strftime("%Y-%m-%d %H:%M:%S")
                except Exception:
                    published = entry.get("published", "")

            author = ""
            if hasattr(entry, "author") and entry.author:
                author = entry.author
            elif hasattr(entry, "dc_creator"):
                author = entry.dc_creator

            category = ""
            if hasattr(entry, "tags") and entry.tags:
                category = entry.tags[0].get("term", "")

            articles.append(self.normalize({
                "title": title,
                "url": link,
                "preview": preview,
                "category": category,
                "author": author,
                "published_at": published,
            }))

        logger.info("[PRENSALATINA] Found %d articles", len(articles))
        return articles
