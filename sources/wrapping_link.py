import logging
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

from sources.base import BaseSource, register_source

logger = logging.getLogger(__name__)


@register_source(["INFOBAE", "LETRAP", "ANDIGITAL"])
class WrappingLinkSource(BaseSource):
    """
    For sites where <a class="..."> wraps the article container
    (e.g. Infobae's a.story-card-ctn, Letra P's a.news-article).
    The <a> IS the container — href comes from the <a> itself,
    title comes from a heading (h2/h3) inside it.

    Optional: si se configura preview_selector, extrae el preview
    del elemento dentro del wrapper (ej: p.story-card-summary).
    """

    def scrape(self) -> list[dict]:
        url = self.config["url"]
        wrapper_sel = self.config.get("wrapper_selector", "a[class*=article]")
        title_sel = self.config.get("title_selector", "h2, h3, h4")
        preview_sel = self.config.get("preview_selector", "")  # opcional
        min_len = self.config.get("min_title_len", 10)

        try:
            headers = {
                "User-Agent": (
                    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                    "KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
                ),
            }
            headers.update(self.config.get("extra_headers", {}))
            resp = requests.get(url, headers=headers, timeout=self.config.get("timeout", 30))
            resp.raise_for_status()
        except Exception as e:
            logger.warning("[%s] Error fetching: %s", self.source_key, e)
            return []

        soup = BeautifulSoup(resp.text, "lxml")
        articles = []
        seen = set()

        for wrapper in soup.select(wrapper_sel):
            href = wrapper.get("href", "").strip()
            if not href or href.startswith("#") or href.startswith("javascript:"):
                continue
            full_url = urljoin(url, href)
            if not full_url.startswith("http"):
                continue

            title_el = wrapper.select_one(title_sel) if title_sel else wrapper.find(["h2", "h3", "h4"])
            title = title_el.get_text(strip=True) if title_el else ""
            if not title or len(title) < min_len:
                continue

            if full_url in seen:
                continue
            seen.add(full_url)

            # Preview opcional: si hay preview_selector configurado
            preview = ""
            if preview_sel:
                preview_el = wrapper.select_one(preview_sel)
                if preview_el:
                    preview = preview_el.get_text(strip=True)

            articles.append(self.normalize({
                "title": title,
                "url": full_url,
                "preview": preview,
            }))

        logger.info("[%s] Found %d articles", self.source_key, len(articles))
        return articles
