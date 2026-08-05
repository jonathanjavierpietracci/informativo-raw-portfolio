"""Custom scraper for SENADO (Senado — Gacetillas de Prensa) con paginación.

Scrapea páginas 1..MAX_PAGES de /prensa/eventos?page=N
y agrega los artículos deduplicando por URL.
"""

import logging
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

from sources.base import BaseSource, register_source
from config import USER_AGENT

logger = logging.getLogger(__name__)

MAX_PAGES = 5  # ~50 artículos, suficiente para ventana de 48h


@register_source("SENADO")
class SenadoSource(BaseSource):
    """Senado — Gacetillas de Prensa con paginación (hasta MAX_PAGES)."""

    BASE_URL = "https://www.senado.gob.ar/prensa/eventos"

    def fetch_html(self, url: str) -> str | None:
        try:
            resp = requests.get(
                url,
                headers={"User-Agent": USER_AGENT},
                timeout=30,
            )
            resp.raise_for_status()
            return resp.text
        except Exception as e:
            logger.warning("[SENADO] Error fetching %s: %s", url, e)
            return None

    def extract_page(self, html: str) -> list[dict]:
        """Extrae artículos de una página de /prensa/eventos."""
        soup = BeautifulSoup(html, "lxml")
        articles = []

        for row in soup.select(".tab-pane.active .row"):
            link_el = row.select_one("h1 a")
            if not link_el:
                continue

            title = link_el.get_text(strip=True)
            href = link_el.get("href", "")
            if not href or href.startswith("#"):
                continue

            full_url = urljoin(self.BASE_URL, href)

            preview_el = row.select_one("div[style*='text-align']")
            preview = preview_el.get_text(strip=True) if preview_el else ""

            date_el = row.select_one(".meta-data")
            published_at = date_el.get_text(strip=True) if date_el else ""

            articles.append({
                "title": title,
                "url": full_url,
                "preview": preview,
                "category": "",
                "author": "",
                "published_at": published_at,
            })

        return articles

    def scrape(self) -> list[dict]:
        all_articles = []
        seen_urls: set[str] = set()

        for page in range(1, MAX_PAGES + 1):
            url = self.BASE_URL if page == 1 else f"{self.BASE_URL}?page={page}"
            html = self.fetch_html(url)
            if not html:
                break

            page_articles = self.extract_page(html)
            if not page_articles:
                logger.info("[SENADO] Page %d: vacía, deteniendo", page)
                break

            new_count = 0
            for a in page_articles:
                if a["url"] not in seen_urls:
                    seen_urls.add(a["url"])
                    all_articles.append(a)
                    new_count += 1

            logger.info(
                "[SENADO] Page %d: %d articles (%d new, %d total)",
                page, len(page_articles), new_count, len(all_articles),
            )

            # Menos de 8 artículos → última página (las páginas completas
            # tienen 10; si trae menos, ya no hay más contenido relevante)
            if len(page_articles) < 8:
                break

        valid = [self.normalize(a) for a in all_articles if a["title"] and a["url"]]
        logger.info("[SENADO] Total: %d raw → %d válidos", len(all_articles), len(valid))
        return valid
