import re
import logging
from datetime import datetime

import requests
from bs4 import BeautifulSoup

from sources.base import BaseSource, register_source

logger = logging.getLogger(__name__)


@register_source("XINHUA")
class XinhuaSource(BaseSource):
    """Scraper HTML para Xinhua (english.news.cn).

    Xinhua abandonó su RSS (worldrss.xml devuelve artículos de 2017-2018).
    Extrae artículos de la homepage parseando URLs con patrón /YYYYMMDD/hex/c.html.
    """

    def scrape(self) -> list[dict]:
        url = self.config["url"]
        logger.info("[XINHUA] Scraping %s", url)

        try:
            headers = {
                "User-Agent": (
                    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                    "KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
                ),
            }
            resp = requests.get(url, headers=headers, timeout=30)
            resp.raise_for_status()
        except Exception as e:
            logger.warning("[XINHUA] Error fetching: %s", e)
            return []

        soup = BeautifulSoup(resp.text, "lxml")

        # Patrón: /YYYYMMDD/32-char-hex/c.html
        article_pattern = re.compile(r"/(20\d{6})/[a-f0-9]{32}/c\.html$")

        # Fase 1: recolectar TODOS los <a> que matcheen el patrón,
        # guardando el mejor título para cada URL.
        # Xinhua pone cada artículo en dos <a>: img (sin texto) + título (con texto).
        href_data: dict[str, dict] = {}

        for a_tag in soup.find_all("a", href=True):
            href = a_tag["href"].strip()
            match = article_pattern.search(href)
            if not match:
                continue

            full_url = href if href.startswith("http") else f"https://english.news.cn{href}"
            date_str = match.group(1)

            if full_url not in href_data:
                try:
                    published = datetime.strptime(date_str, "%Y%m%d").strftime("%Y-%m-%d %H:%M:%S")
                except ValueError:
                    published = ""
                href_data[full_url] = {"title": "", "published_at": published}

            title = a_tag.get_text(strip=True)
            if title and len(title) > 10 and len(title) > len(href_data[full_url]["title"]):
                href_data[full_url]["title"] = title

        # Fase 2: construir artículos solo con los que tienen título
        skip_keywords = ["about us", "contact us", "corrections", "download our app",
                         "sitemap", "terms of use", "privacy policy", "copyright"]
        articles = []
        for url, data in href_data.items():
            title = data["title"]
            if not title:
                continue
            # Normalizar whitespace y filtrar links de navegación/footer
            title_clean = " ".join(title.split())
            if any(kw in title_clean.lower() for kw in skip_keywords):
                continue
            articles.append(self.normalize({
                "title": title_clean,
                "url": url,
                "published_at": data["published_at"],
            }))

        logger.info("[XINHUA] Found %d articles", len(articles))
        return articles
