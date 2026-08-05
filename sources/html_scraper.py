import re
import logging
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

from sources.base import BaseSource, register_source
from config import USER_AGENT

logger = logging.getLogger(__name__)


@register_source([
    "CLARIN", "PAGINA12", "LANACION", "AMBITO", "PERFIL", "ELDESTAPE",
    "ELDIARIOAR", "EUROPAPRESS", "NODAL", "TIEMPOAR", "CRONICA",
    "BAENEGOCIOS", "INFONEWS", "LACIUDAD",
    # Fase 1 (Junio 2026) — sin RSS, necesitan HTML scraper
    "MUNDOGREMIAL", "PROGRESSIVEINTL",
    # Fase Agencias Globales HTML scraping (Junio 2026)
    "TELEPUBLICA_SUR", "PANAPRESS", "ANADOLU",
    # Julio 2026 — Medios alternativos latinoamericanos
    "REBELION",

])
class HtmlScraperSource(BaseSource):
    def __init__(self, source_key: str, config: dict):
        super().__init__(source_key, config)

    def fetch_html(self, url: str) -> str | None:
        try:
            headers = {
                "User-Agent": USER_AGENT,
            }
            headers.update(self.config.get("extra_headers", {}))
            resp = requests.get(url, headers=headers, timeout=self.config.get("timeout", 30))
            resp.raise_for_status()
            return resp.text
        except Exception as e:
            logger.warning("[%s] Error fetching %s: %s", self.source_key, url, e)
            return None

    def extract_articles(self, html: str, base_url: str) -> list[dict]:
        soup = BeautifulSoup(html, "lxml")
        articles = []

        article_selectors = self.config.get("article_selector", "article").split(", ")
        title_sel = self.config.get("title_selector", "h1, h2, h3")
        link_sel = self.config.get("link_selector", "a[href]")
        preview_sel = self.config.get("preview_selector", "p")
        time_sel = self.config.get("time_selector", "")
        cat_sel = self.config.get("category_selector", "")

        candidates = []
        for sel in article_selectors:
            sel = sel.strip()
            if not sel:
                continue
            found = soup.select(sel)
            if found:
                candidates.extend(found)

        if not candidates:
            candidates = soup.select("article") or soup.find_all("article")

        seen_urls = set()
        for tag in candidates:
            title_el = tag.select_one(title_sel) if title_sel else tag.find(["h1", "h2", "h3"])
            link_el = tag.select_one(link_sel) if link_sel else tag.find("a")

            if not title_el and not link_el:
                continue

            title = ""
            if title_el:
                title = title_el.get_text(strip=True)
            if not title and link_el:
                title = link_el.get_text(strip=True)

            href = ""
            if link_el and link_el.name == "a":
                href = link_el.get("href", "")
            elif link_el:
                a_tag = link_el.find("a")
                if a_tag:
                    href = a_tag.get("href", "")

            if not href or href.startswith("#") or href.startswith("javascript:"):
                continue

            full_url = urljoin(base_url, href)
            if not full_url.startswith("http"):
                continue

            skip_patterns = [
                r"/(tag|author|category|search|login|register|subscribe)/",
                r"#comments",
                r"/cdn-cgi/",
                r"\.(pdf|jpg|png|gif|css|js)(\?|$)",
            ]
            if any(re.search(p, full_url, re.I) for p in skip_patterns):
                continue

            if full_url in seen_urls:
                continue
            seen_urls.add(full_url)

            preview = ""
            if preview_sel:
                preview_el = tag.select_one(preview_sel) if ", " not in preview_sel else tag.find("p")
                if preview_el:
                    preview = preview_el.get_text(strip=True)

            published_at = ""
            if time_sel:
                time_el = tag.select_one(time_sel) if ", " not in time_sel else tag.find("time")
                if time_el:
                    published_at = (
                        time_el.get("datetime")
                        or time_el.get("pubdate")
                        or time_el.get("content")
                        or time_el.get_text(strip=True)
                    )

            category = ""
            if cat_sel:
                cat_el = tag.select_one(cat_sel) if ", " not in cat_sel else None
                if cat_el:
                    category = cat_el.get_text(strip=True)

            articles.append({
                "title": title,
                "url": full_url,
                "preview": preview,
                "category": category,
                "author": "",
                "published_at": published_at,
            })

        return articles

    def scrape(self) -> list[dict]:
        url = self.config["url"]
        logger.info("[%s] Scraping %s", self.source_key, url)
        html = self.fetch_html(url)
        if not html:
            return []

        raw = self.extract_articles(html, url)
        normalized = [self.normalize(a) for a in raw]
        valid = [a for a in normalized if a["title"] and a["url"]]
        logger.info("[%s] Found %d articles (%d valid)", self.source_key, len(raw), len(valid))
        return valid
