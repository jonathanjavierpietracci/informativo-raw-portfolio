import logging
import re
from datetime import datetime, timedelta
from xml.etree import ElementTree

import requests

from sources.base import BaseSource, register_source

logger = logging.getLogger(__name__)

# Google News RSS search for Reuters articles in Spanish (Latin America)
GOOGLE_NEWS_RSS = (
    "https://news.google.com/rss/search?"
    "q=site:reuters.com&hl=es-419&gl=AR&ceid=AR:es"
)

# ── Constants for various locales ────────────────────────────────────
RSS_LOCALES = {
    "es-419": {
        "url": "https://news.google.com/rss/search?q=site:reuters.com&hl=es-419&gl=AR&ceid=AR:es",
        "lang": "es-419",
    },
    "en-US": {
        "url": "https://news.google.com/rss/search?q=site:reuters.com&hl=en-US&gl=US&ceid=US:en",
        "lang": "en",
    },
}

NS = {
    "dc": "http://purl.org/dc/elements/1.1/",
}


@register_source("REUTERS")
class ReutersGoogleSource(BaseSource):
    """Reuters scraper via Google News RSS proxy.

    Reuters bloquea scraping directo con DataDome. Esta clase usa el RSS
    de Google News filtrado a site:reuters.com como proxy para obtener
    titulares, previews y fechas de artículos de Reuters.

    Las URLs obtenidas son URLs de Google News (redirect a reuters.com).
    """

    # Patrones de artículos genéricos/junk a excluir
    JUNK_TITLE_PATTERNS = re.compile(
        r"^(global market headlines|breaking stock market|"
        r"market news|wall street|stock market today|"
        r"market summary|market wrap|morning bid|"
        r"video:|watch:|podcast:)"
        r".*reuters",
        re.I,
    )

    # Antigüedad máxima: 7 días
    MAX_AGE_DAYS = 7

    def scrape(self) -> list[dict]:
        locale_key = self.config.get("locale", "es-419")
        locale_config = RSS_LOCALES.get(locale_key, RSS_LOCALES["es-419"])
        rss_url = locale_config["url"]
        cutoff = datetime.now() - timedelta(days=self.MAX_AGE_DAYS)

        headers = {
            "User-Agent": (
                "Mozilla/5.0 (X11; Linux x86_64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/120.0.0.0 Safari/537.36"
            ),
        }

        try:
            resp = requests.get(rss_url, headers=headers, timeout=30)
            resp.raise_for_status()
        except Exception as e:
            logger.warning("[REUTERS] Error fetching Google News RSS: %s", e)
            return []

        try:
            root = ElementTree.fromstring(resp.content)
        except Exception as e:
            logger.warning("[REUTERS] Error parsing XML: %s", e)
            return []

        channel = root.find("channel")
        if channel is None:
            logger.warning("[REUTERS] No <channel> in RSS")
            return []

        articles = []
        seen = set()

        for item in channel.findall("item"):
            title = _text(item, "title")
            link = _text(item, "link")
            description_raw = _text(item, "description") or ""
            pub_str = _text(item, "pubDate")

            if not title or not link:
                continue

            # ── Filtro de título limpio ──
            title_clean = (
                title
                .replace(" - Reuters", "")
                .replace(" – Reuters", "")
                .replace("&amp;", "&")
                .strip()
            )

            if self.JUNK_TITLE_PATTERNS.match(title_clean):
                continue

            # ── Preview limpio ──
            preview = re.sub(r"<[^>]+>", "", description_raw).strip()
            # Sacar el "&nbsp;&nbsp;Reuters" que agrega Google News
            preview = re.sub(r"\s*&nbsp;\s*Reuters$", "", preview, flags=re.I).strip()
            preview = re.sub(r"\s+", " ", preview)[:500]
            if not preview:
                preview = title_clean[:200]

            # ── Link ──
            link_clean = link.strip()
            if link_clean in seen:
                continue
            seen.add(link_clean)

            # ── Fecha y filtro de antigüedad ──
            published = _parse_date(pub_str)
            if published:
                try:
                    pub_dt = datetime.strptime(published, "%Y-%m-%d %H:%M:%S")
                    if pub_dt < cutoff:
                        continue
                except ValueError:
                    pass  # si no se puede parsear, no filtrar

            articles.append(self.normalize({
                "title": title_clean,
                "url": link_clean,
                "preview": preview,
                "category": "",
                "author": "",
                "published_at": published,
            }))

        logger.info("[REUTERS] Found %d articles via Google News RSS", len(articles))
        return articles


def _text(parent: ElementTree.Element, tag: str) -> str:
    """Helper: devuelve text content de un hijo, o ''."""
    el = parent.find(tag)
    if el is not None and el.text:
        return el.text.strip()
    return ""


def _parse_date(date_str: str) -> str:
    """Parsea fecha RSS y devuelve YYYY-MM-DD HH:MM:SS."""
    if not date_str:
        return ""
    for fmt in (
        "%a, %d %b %Y %H:%M:%S %z",
        "%a, %d %b %Y %H:%M:%S %Z",
        "%Y-%m-%dT%H:%M:%S%z",
        "%Y-%m-%dT%H:%M:%SZ",
        "%Y-%m-%dT%H:%M:%S",
        "%Y-%m-%d %H:%M:%S",
    ):
        try:
            dt = datetime.strptime(date_str.strip(), fmt)
            return dt.strftime("%Y-%m-%d %H:%M:%S")
        except ValueError:
            continue
    return date_str[:19]
