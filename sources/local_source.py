import logging
import re
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

from sources.base import BaseSource, register_source
from config import USER_AGENT
import preview_utils

logger = logging.getLogger(__name__)

MAX_PREVIEW_LEN = 500


@register_source(["UNMEDIO", "VIVIELOESTE", "ZOESTE", "OESTENOTI", "PRIMPLANO", "ZONANORTE"])
class LocalSource(BaseSource):
    def __init__(self, source_key: str, config: dict):
        super().__init__(source_key, config)
        self.home_url = config["url"].rstrip("/")

    def fetch_html(self) -> str | None:
        try:
            headers = {
                "User-Agent": USER_AGENT,
            }
            headers.update(self.config.get("extra_headers", {}))
            resp = requests.get(self.home_url, headers=headers, timeout=30)
            resp.raise_for_status()
            return resp.text
        except Exception as e:
            logger.warning("[%s] Error fetching: %s", self.source_key, e)
            return None

    def scrape(self) -> list[dict]:
        html = self.fetch_html()
        if not html:
            return []
        soup = BeautifulSoup(html, "lxml")
        articles = []
        seen = set()
        min_title_len = self.config.get("min_title_len", 15)
        max_preview_enrichment = self.config.get("max_preview_enrichment", 20)  # Opción B: limitar a 20 primeros

        # Strategy 1: WordPress entry-title links
        for a in soup.select(".entry-title a, .post-title a, h1.entry-title a"):
            self._add_if_valid(a, articles, seen, min_title_len, max_preview_enrichment)

        # Strategy 2: <article> headings with links
        for art in soup.find_all("article"):
            for heading in art.find_all(["h1", "h2", "h3", "h4"]):
                a = heading.find("a") or (heading if heading.name == "a" else None)
                if a:
                    self._add_if_valid(a, articles, seen, min_title_len, max_preview_enrichment)

        # Strategy 3: h2/h3 with links (non-empty)
        for heading in soup.find_all(["h2", "h3"]):
            a = heading.find("a")
            if a:
                self._add_if_valid(a, articles, seen, min_title_len, max_preview_enrichment)

        # Strategy 4: date-pattern links
        for a in soup.find_all("a", href=re.compile(r"/\d{4}/\d{2}/\d{2}/|/\d{6}/")):
            self._add_if_valid(a, articles, seen, min_title_len, max_preview_enrichment)

        # Strategy 5: Generic long text links (last resort)
        if not articles:
            for a in soup.find_all("a", href=True):
                title = a.get_text(strip=True)
                href = a["href"].strip()
                if len(title) >= min_title_len and href.startswith("http") and href not in seen:
                    skip = bool(re.search(r"(tag|author|category|search|login|register)", href, re.I))
                    if not skip:
                        seen.add(href)
                        articles.append(self.normalize({
                            "title": title,
                            "url": href,
                        }))

        logger.info("[%s] Found %d articles (%d unique)", self.source_key, len(articles), len(seen))
        return articles

    def _extract_preview_from_url(self, url: str, timeout: int = 10) -> str:
        return preview_utils.fetch_and_enrich(url, timeout=timeout)

    def _add_if_valid(self, a_tag, articles, seen, min_title_len, max_preview_enrichment):
        href = a_tag.get("href", "").strip()
        title = a_tag.get_text(strip=True)
        if not title or not href or len(title) < min_title_len:
            return
        if href.startswith("#") or href.startswith("javascript:"):
            return
        full_url = urljoin(self.home_url, href)
        if full_url in seen:
            return
        seen.add(full_url)
        
        # Opción B: Enriquecer preview automáticamente (solo para los primeros N artículos)
        preview = ""
        if len(articles) < max_preview_enrichment:
            preview = self._extract_preview_from_url(full_url, timeout=self.config.get("preview_timeout", 10))
        
        articles.append(self.normalize({
            "title": title,
            "url": full_url,
            "preview": preview,
        }))
