import logging
import re
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

from sources.base import BaseSource, register_source
import preview_utils

logger = logging.getLogger(__name__)


@register_source("ANRED")
class AnredSource(BaseSource):
    HOME_URL = "https://www.anred.org/"

    def fetch_html(self) -> str | None:
        try:
            headers = {
                "User-Agent": (
                    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                    "KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
                ),
            }
            resp = requests.get(self.HOME_URL, headers=headers, timeout=30)
            resp.raise_for_status()
            return resp.text
        except Exception as e:
            logger.warning("[ANRED] Error fetching: %s", e)
            return None

    def scrape(self) -> list[dict]:
        html = self.fetch_html()
        if not html:
            return []
        soup = BeautifulSoup(html, "lxml")
        articles = []
        seen = set()

        for card in soup.find_all("div", class_="article-card"):
            link = card.find("a", href=True)
            if not link:
                continue
            title = link.get_text(strip=True) or link.get("alt") or ""
            href = link["href"].strip()
            if not title or len(title) < 10:
                continue
            full_url = urljoin(self.HOME_URL, href)
            if full_url in seen:
                continue
            seen.add(full_url)
            articles.append(self.normalize({
                "title": title,
                "url": full_url,
                "preview": "",
            }))

        logger.info("[ANRED] Found %d articles", len(articles))

        # Live preview enrichment + date extraction for first 15 articles
        max_enrich = self.config.get("max_preview_enrichment", 15)
        preview_timeout = self.config.get("preview_timeout", 10)
        for i, a in enumerate(articles):
            if i >= max_enrich:
                break
            url = a["url"]
            if not a.get("preview") or not a.get("published_at"):
                logger.info("[ANRED] Fetching article page: %s", a["title"][:60])
                try:
                    headers = {
                        "User-Agent": (
                            "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                            "KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
                        ),
                    }
                    resp = requests.get(url, headers=headers, timeout=preview_timeout)
                    resp.raise_for_status()
                    article_html = resp.text
                    # Extract preview
                    if not a.get("preview"):
                        preview = preview_utils.extract_preview_from_html(article_html, url)
                        if preview:
                            a["preview"] = preview
                    # Extract published_at
                    if not a.get("published_at"):
                        pub_date = self._extract_date(article_html)
                        if pub_date:
                            a["published_at"] = pub_date
                except Exception as e:
                    logger.warning("[ANRED] Error fetching %s: %s", url, e)

        return articles

    @staticmethod
    def _extract_date(html: str) -> str:
        """Extract published date from ANRED article page HTML.
        Returns ISO date string (YYYY-MM-DD) or empty string."""
        soup = BeautifulSoup(html, "lxml")
        # Look for <div class="date text-muted">DD/MM/YYYY</div>
        date_div = soup.find("div", class_="date text-muted")
        if date_div:
            txt = date_div.get_text(strip=True)
            match = re.match(r"(\d{2})/(\d{2})/(\d{4})", txt)
            if match:
                day, month, year = match.groups()
                return f"{year}-{month}-{day}"
        return ""
