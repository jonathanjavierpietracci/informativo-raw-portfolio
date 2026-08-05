import logging
import re
from datetime import datetime
from xml.etree import ElementTree

import requests

from sources.base import BaseSource, register_source

logger = logging.getLogger(__name__)

# Namespaces comunes en RSS/Atom
NS = {
    "dc": "http://purl.org/dc/elements/1.1/",
    "content": "http://purl.org/rss/1.0/modules/content/",
    "atom": "http://www.w3.org/2005/Atom",
}


@register_source([
    "BBCMUNDO", "FRANCE24", "DW", "ALJAZEERA", "TASS",
    "GUARDIAN", "KYODO", "ANSA", "DIPLOMAT", "MIDDLEEASTEYE",
    "RT", "SPUTNIK", "LAVACA", "ANSOL", "ELMEGAFONO", "TIERRAVIVA",
    "ELRESALTADOR", "ANTICIPOS",
    # Fase 1 (Junio 2026)
    "IPS_EN", "IPS_NOTICIAS", "INFOGREMIALES", "LATFEM",
    # Fase Agencias Globales (Junio 2026)
    "BLOOMBERG_MARKETS", "BLOOMBERG_ECONOMICS", "CGTN", "YONHAP", "UPI",
    # Alternativas periodismo independiente
    "DEMOCRACYNOW", "GLOBALVOICES", "THEGRAYZONE", "CONSORTIUMNEWS", "MINTPRESS",
    # Fase 3 (Junio 2026) — switcheado de HTML scraper a RSS
    "ITUZAINGODIGITAL",
    # Migrado de HTML scraper custom a RSS (Junio 2026)
    "DIOESTE",
    # Julio 2026 — Medios alternativos latinoamericanos
    "RESUMENLAT",
    # Julio 2026 — Agenda política institucional
    "DIPUTADOS_NOV", "DIPUTADOS_DIP",
])
class RssGenericSource(BaseSource):
    """Scraper genérico para fuentes RSS (RSS 2.0 y Atom).

    Config esperada:
        rss_url: str — URL del feed
        extra_headers: dict — headers HTTP extra (opcional)
    """

    def scrape(self) -> list[dict]:
        rss_url = self.config.get("rss_url", "")
        if not rss_url:
            logger.warning("[%s] No rss_url configured", self.source_key)
            return []

        headers = {
            "User-Agent": (
                "Mozilla/5.0 (X11; Linux x86_64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/120.0.0.0 Safari/537.36"
            ),
        }
        extra = self.config.get("extra_headers", {})
        if isinstance(extra, dict):
            headers.update(extra)

        try:
            resp = requests.get(rss_url, headers=headers, timeout=30)
            resp.raise_for_status()
        except Exception as e:
            logger.warning("[%s] Error fetching RSS: %s", self.source_key, e)
            return []

        try:
            root = ElementTree.fromstring(resp.content)
        except Exception as e:
            logger.warning("[%s] Error parsing XML: %s", self.source_key, e)
            return []

        articles = []
        seen = set()

        # Detectar si es RSS 2.0 o Atom por el tag raíz
        tag = _strip_ns(root.tag)
        if tag == "rss":
            items = _parse_rss(root)
        elif tag == "feed":
            items = _parse_atom(root)
        else:
            logger.warning("[%s] Unknown feed format: %s", self.source_key, tag)
            return []

        for item in items:
            title = (item.get("title") or "").strip()
            link = (item.get("link") or "").strip()
            if not title or not link:
                continue
            if link in seen:
                continue
            seen.add(link)

            preview = (item.get("preview") or "").strip()[:500]
            published = (item.get("published_at") or "").strip()
            author = (item.get("author") or "").strip()
            category = (item.get("category") or "").strip()

            articles.append(self.normalize({
                "title": title,
                "url": link,
                "preview": preview,
                "category": category,
                "author": author,
                "published_at": published,
            }))

        logger.info("[%s] Found %d articles", self.source_key, len(articles))
        return articles


def _strip_ns(tag: str) -> str:
    """Saca el namespace del tag: '{http://...}tag' -> 'tag'"""
    if "}" in tag:
        return tag.split("}", 1)[1]
    return tag


def _parse_date(date_str: str) -> str:
    """Intenta parsear fecha RSS/Atom y devolver YYYY-MM-DD HH:MM:SS."""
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


def _parse_rss(root: ElementTree.Element) -> list[dict]:
    """Parsea RSS 2.0: <rss><channel><item>...</item></channel></rss>"""
    channel = root.find("channel")
    if channel is None:
        return []
    items = []
    for item in channel.findall("item"):
        title = _text(item, "title")
        link = _text(item, "link")
        preview_raw = _text(item, "description") or ""
        preview = re.sub(r"<[^>]+>", "", preview_raw).strip()
        pub = item.find("pubDate")
        pub_str = pub.text if pub is not None else ""
        published = _parse_date(pub_str)
        author = _text(item, "dc:author", NS) or ""
        cat_el = item.find("category")
        category = cat_el.text.strip() if cat_el is not None and cat_el.text else ""
        items.append({
            "title": title,
            "link": link,
            "preview": preview,
            "published_at": published,
            "author": author,
            "category": category,
        })
    return items


def _parse_atom(root: ElementTree.Element) -> list[dict]:
    """Parsea Atom: <feed><entry>...</entry></feed>"""
    entries = []
    for entry in root.findall("atom:entry", NS) or root.findall("entry"):
        title = _text(entry, "atom:title", NS) or _text(entry, "title") or ""
        link_el = entry.find("atom:link", NS)
        if link_el is None:
            link_el = entry.find("link")
        link = ""
        if link_el is not None:
            link = link_el.get("href", "") or link_el.text or ""
        preview_raw = (
            _text(entry, "atom:summary", NS)
            or _text(entry, "summary")
            or _text(entry, "atom:content", NS)
            or _text(entry, "content")
            or ""
        )
        preview = re.sub(r"<[^>]+>", "", preview_raw).strip()
        published = (
            _text(entry, "atom:published", NS)
            or _text(entry, "published")
            or _text(entry, "atom:updated", NS)
            or _text(entry, "updated")
            or ""
        )
        published = _parse_date(published)
        author_el = entry.find("atom:author", NS)
        if author_el is None:
            author_el = entry.find("author")
        author = ""
        if author_el is not None:
            author = (
                _text(author_el, "atom:name", NS)
                or _text(author_el, "name")
                or ""
            )
        cat_el = entry.find("atom:category", NS)
        if cat_el is None:
            cat_el = entry.find("category")
        category = cat_el.get("term", "") if cat_el is not None else ""
        entries.append({
            "title": title,
            "link": link,
            "preview": preview,
            "published_at": published,
            "author": author,
            "category": category,
        })
    return entries


def _text(parent: ElementTree.Element, tag: str, ns: dict | None = None) -> str:
    """Helper: devuelve text content de un hijo, o ''."""
    el = parent.find(tag, ns) if ns else parent.find(tag)
    if el is not None and el.text:
        return el.text.strip()
    return ""
