import logging
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

from sources.base import BaseSource, register_source

logger = logging.getLogger(__name__)


@register_source("FMENTRANSITO")
class FmTransitoSource(BaseSource):
    HOME_URL = "https://comunicacionsocial.org.ar/"

    def scrape(self) -> list[dict]:
        try:
            headers = {
                "User-Agent": (
                    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                    "KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
                ),
            }
            resp = requests.get(self.HOME_URL, headers=headers, timeout=30)
            resp.raise_for_status()
        except Exception as e:
            logger.warning("[FMENTRANSITO] Error fetching: %s", e)
            return []

        soup = BeautifulSoup(resp.text, "lxml")
        articles = []
        seen = set()

        for a_tag in soup.select("a.main-article-link"):
            href = a_tag.get("href", "").strip()
            if not href:
                continue
            if not href.startswith("http"):
                if href.startswith("/"):
                    href = urljoin(self.HOME_URL, href)
                else:
                    continue

            h4 = a_tag.find("h4", class_="post-title")
            title = h4.get_text(strip=True) if h4 else ""
            if not title or len(title) < 10:
                continue

            if href in seen:
                continue
            seen.add(href)

            articles.append(self.normalize({
                "title": title,
                "url": href,
                "preview": "",
            }))

        logger.info("[FMENTRANSITO] Found %d articles", len(articles))
        return articles
