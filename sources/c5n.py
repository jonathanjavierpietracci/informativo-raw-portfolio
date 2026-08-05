import logging
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

from sources.base import BaseSource, register_source

logger = logging.getLogger(__name__)


@register_source("C5N")
class C5nSource(BaseSource):
    HOME_URL = "https://www.c5n.com/"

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
            logger.warning("[C5N] Error fetching: %s", e)
            return []

        soup = BeautifulSoup(resp.text, "lxml")
        articles = []
        seen = set()

        # C5N wraps each article in <a class="news-article"> that contains <article> with <h2>
        preview_sel = self.config.get("preview_selector", "")  # opcional

        for a_tag in soup.select("a.news-article"):
            href = a_tag.get("href", "").strip()
            if not href or not href.startswith("http"):
                if href.startswith("/"):
                    href = urljoin(self.HOME_URL, href)
                else:
                    continue

            h2 = a_tag.find("h2")
            title = h2.get_text(strip=True) if h2 else ""
            if not title or len(title) < 10:
                continue

            if href in seen:
                continue
            seen.add(href)

            # Preview opcional
            preview = ""
            if preview_sel:
                preview_el = a_tag.select_one(preview_sel)
                if preview_el:
                    preview = preview_el.get_text(strip=True)

            articles.append(self.normalize({
                "title": title,
                "url": href,
                "preview": preview,
            }))

        logger.info("[C5N] Found %d articles", len(articles))
        return articles
