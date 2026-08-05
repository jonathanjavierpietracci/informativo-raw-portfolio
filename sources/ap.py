import logging
import re
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

from sources.base import BaseSource, register_source

logger = logging.getLogger(__name__)


@register_source("AP")
class ApSource(BaseSource):
    HOME_URL = "https://apnews.com/"

    def fetch_html(self) -> str | None:
        try:
            headers = {
                "User-Agent": (
                    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                    "KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36"
                ),
            }
            resp = requests.get(self.HOME_URL, headers=headers, timeout=30)
            resp.raise_for_status()
            return resp.text
        except Exception as e:
            logger.warning("[AP] Error fetching: %s", e)
            return None

    def scrape(self) -> list[dict]:
        html = self.fetch_html()
        if not html:
            return []
        soup = BeautifulSoup(html, "lxml")
        articles = []
        seen = set()

        for a_tag in soup.find_all("a", href=re.compile(r"/article/")):
            href = a_tag.get("href", "").strip()
            title = a_tag.get_text(strip=True)
            if not title or not href or href in seen:
                continue
            if len(title) < 15:
                continue

            seen.add(href)
            full_url = href if href.startswith("http") else urljoin(self.HOME_URL, href)

            articles.append(self.normalize({
                "title": title,
                "url": full_url,
            }))

        logger.info("[AP] Found %d articles", len(articles))
        return articles
