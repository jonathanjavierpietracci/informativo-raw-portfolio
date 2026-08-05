import logging
import re
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

from sources.base import BaseSource, register_source

logger = logging.getLogger(__name__)


@register_source("EFE")
class EfeSource(BaseSource):
    HOME_URL = "https://efe.com/"
    NEWS_URL = "https://efe.com/ultimas-noticias/"

    def fetch_html(self, url: str) -> str | None:
        try:
            headers = {
                "User-Agent": (
                    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                    "KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36"
                ),
                "Accept-Language": "es,en;q=0.9",
            }
            resp = requests.get(url, headers=headers, timeout=30)
            resp.raise_for_status()
            return resp.text
        except Exception as e:
            logger.warning("[EFE] Error fetching %s: %s", url, e)
            return None

    def scrape(self) -> list[dict]:
        html = self.fetch_html(self.NEWS_URL)
        if not html:
            html = self.fetch_html(self.HOME_URL)
        if not html:
            return []

        soup = BeautifulSoup(html, "lxml")
        articles = []
        seen = set()

        # Pattern: /{category}/{year}-{month}-{day}/{slug}
        for a_tag in soup.find_all("a", href=re.compile(r"/\w+/\d{4}-\d{2}-\d{2}/")):
            href = a_tag.get("href", "").strip()
            title = a_tag.get_text(strip=True)
            if not title or not href or href in seen:
                continue
            if len(title) < 15:
                continue

            seen.add(href)
            full_url = href if href.startswith("http") else urljoin(self.HOME_URL, href)

            path_parts = urlparse(href).path.strip("/").split("/")
            category = path_parts[0] if path_parts else ""

            articles.append(self.normalize({
                "title": title,
                "url": full_url,
                "category": category,
            }))

        if not articles:
            for a_tag in soup.find_all("a", href=re.compile(r"/(?!feed|wp-)")):
                href = a_tag.get("href", "").strip()
                title = a_tag.get_text(strip=True)
                if not title or not href or href in seen:
                    continue
                if len(title) < 15:
                    continue
                if not re.search(r"/\d{4}/\d{2}/\d{2}/", href):
                    continue
                seen.add(href)
                full_url = href if href.startswith("http") else urljoin(self.HOME_URL, href)
                articles.append(self.normalize({
                    "title": title,
                    "url": full_url,
                }))

        logger.info("[EFE] Found %d articles", len(articles))
        return articles
