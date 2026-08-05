"""Custom scraper for CASAROSADA (Casa Rosada — Últimas Noticias).

Usa RSS para descubrimiento (título, link, fecha) y luego fetches
la página del artículo para extraer el preview, porque el feed RSS
tiene el <description> casi siempre vacío (<p></p>).

Solo fetchea previews para artículos de los últimos N días
(CASAROSADA_PREVIEW_DAYS, default 3) para limitar requests.
"""

import logging
import re
from datetime import datetime, timezone
from xml.etree import ElementTree

import requests
from bs4 import BeautifulSoup

from sources.base import BaseSource, register_source
from sources.rss_generic import _parse_rss, _parse_date
from config import USER_AGENT
import preview_utils

logger = logging.getLogger(__name__)

# Solo fetch preview para artículos de los últimos N días
CASAROSADA_PREVIEW_DAYS = 3


@register_source("CASAROSADA")
class CasaRosadaSource(BaseSource):
    """Casa Rosada — RSS + preview enrichment inline."""

    RSS_URL = "https://www.casarosada.gob.ar/informacion/ultimas-noticias?format=feed&type=rss"

    def _fetch_rss(self) -> list[dict] | None:
        """Fetch y parsea el feed RSS."""
        try:
            resp = requests.get(
                self.RSS_URL,
                headers={"User-Agent": USER_AGENT},
                timeout=30,
            )
            resp.raise_for_status()
        except Exception as e:
            logger.warning("[CASAROSADA] Error fetching RSS: %s", e)
            return None

        try:
            root = ElementTree.fromstring(resp.content)
        except Exception as e:
            logger.warning("[CASAROSADA] Error parsing XML: %s", e)
            return None

        tag = _strip_ns(root.tag)
        if tag == "rss":
            return _parse_rss(root)
        elif tag == "feed":
            # Atom — improbable para Casa Rosada, pero por si acaso
            from sources.rss_generic import _parse_atom
            return _parse_atom(root)
        else:
            logger.warning("[CASAROSADA] Unknown feed format: %s", tag)
            return None

    def _fetch_preview(self, url: str) -> str:
        """Fetch página del artículo y extrae preview."""
        try:
            resp = requests.get(
                url,
                headers={"User-Agent": USER_AGENT},
                timeout=15,
            )
            resp.raise_for_status()
        except Exception as e:
            logger.debug("[CASAROSADA] Error fetching %s: %s", url, e)
            return ""

        preview = preview_utils.extract_preview_from_html(resp.text, url)
        return preview[:500]

    def _is_recent(self, published_at: str) -> bool:
        """¿El artículo es de los últimos CASAROSADA_PREVIEW_DAYS días?"""
        if not published_at:
            return False
        try:
            pub = datetime.strptime(published_at[:10], "%Y-%m-%d")
            now = datetime.now()
            return (now - pub).days < CASAROSADA_PREVIEW_DAYS
        except ValueError:
            return False

    def scrape(self) -> list[dict]:
        rss_items = self._fetch_rss()
        if not rss_items:
            return []

        articles = []
        seen: set[str] = set()

        for item in rss_items:
            title = (item.get("title") or "").strip()
            link = (item.get("link") or "").strip()
            if not title or not link:
                continue
            if link in seen:
                continue
            seen.add(link)

            preview = (item.get("preview") or "").strip()
            published = (item.get("published_at") or "").strip()
            author = (item.get("author") or "").strip()
            category = (item.get("category") or "").strip()

            # Si el preview está vacío y el artículo es reciente:
            # fetchear la página para obtener preview
            if not preview and self._is_recent(published):
                fetched = self._fetch_preview(link)
                if fetched:
                    preview = fetched
                    logger.debug(
                        "[CASAROSADA] Preview fetched for: %s (%d chars)",
                        title[:50], len(preview),
                    )
                else:
                    logger.debug(
                        "[CASAROSADA] No preview for: %s", title[:50],
                    )

            articles.append(self.normalize({
                "title": title,
                "url": link,
                "preview": preview,
                "category": category,
                "author": author,
                "published_at": published,
            }))

        logger.info(
            "[CASAROSADA] %d articles (%d con preview)",
            len(articles),
            sum(1 for a in articles if a.get("preview")),
        )
        return articles


def _strip_ns(tag: str) -> str:
    if "}" in tag:
        return tag.split("}", 1)[1]
    return tag
