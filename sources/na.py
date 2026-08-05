import logging
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

from sources.base import BaseSource, register_source

logger = logging.getLogger(__name__)


@register_source("NA")
class NaSource(BaseSource):
    HOME_URL = "https://noticiasargentinas.com/"

    def fetch_html(self, url: str = None) -> str | None:
        url = url or self.HOME_URL
        try:
            headers = {
                "User-Agent": (
                    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                    "KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
                ),
            }
            resp = requests.get(url, headers=headers, timeout=30)
            resp.raise_for_status()
            return resp.text
        except Exception as e:
            logger.warning("[NA] Error fetching %s: %s", url, e)
            return None

    def scrape(self) -> list[dict]:
        html = self.fetch_html()
        if not html:
            return []
        soup = BeautifulSoup(html, "lxml")
        articles = []

        for item in soup.select("div.item"):
            a_tag = item.find("a")
            if not a_tag:
                continue
            href = a_tag.get("href", "")
            if not href or not href.startswith("/"):
                continue

            title = a_tag.get_text(strip=True)
            if not title:
                continue

            full_url = urljoin(self.HOME_URL, href)
            path_parts = href.strip("/").split("/")
            category = path_parts[0] if path_parts else ""

            articles.append(self.normalize({
                "title": title,
                "url": full_url,
                "category": category,
            }))

        logger.info("[NA] Found %d articles", len(articles))
        return articles
