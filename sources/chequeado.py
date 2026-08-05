import logging
import re
from datetime import datetime

import feedparser

from sources.base import BaseSource, register_source

logger = logging.getLogger(__name__)


def _extract_claim_and_verdict(title: str, preview: str) -> tuple[str, str]:
    """Extrae declaración y veredicto de un título de Chequeado."""
    text = f"{title} {preview}"

    verdict = ""
    verdict_patterns = [
        (r"(?:es\s+)?falso|falsa", "Falso"),
        (r"verdader[oa]", "Verdadero"),
        (r"engaños[oa]|falaz", "Engañoso"),
        (r"(?:es\s+)?ciert[oa]", "Cierto"),
        (r"apresurad[oa]|exagerad[oa]", "Apresurado"),
        (r"discutible|debatible", "Discutible"),
        (r"insostenible|sin\s+sustento", "Insostenible"),
        (r"no\s+es\s+(?:lo\s+que\s+)?dice|no\s+es\s+así", "Falso"),
    ]
    for pattern, label in verdict_patterns:
        if re.search(pattern, text, re.I):
            verdict = label
            break

    claim = ""
    claim_match = re.search(
        r'[""]([^""]+)[""]|«([^»]+)»|“([^”]+)”',
        title,
    )
    if claim_match:
        claim = next(g for g in claim_match.groups() if g)

    return claim, verdict


@register_source("CHEQUEADO")
class ChequeadoSource(BaseSource):
    RSS_URL = "https://chequeado.com/feed/"

    def scrape(self) -> list[dict]:
        try:
            parsed = feedparser.parse(self.RSS_URL)
        except Exception as e:
            logger.warning("[CHEQUEADO] Error fetching RSS: %s", e)
            return []

        if parsed.bozo and not parsed.entries:
            logger.warning("[CHEQUEADO] RSS parse error: %s", parsed.bozo_exception)
            return []

        articles = []
        seen = set()

        for entry in parsed.entries:
            title = (entry.get("title") or "").strip()
            link = (entry.get("link") or "").strip()

            if not title or not link:
                continue
            if link in seen:
                continue
            seen.add(link)

            preview = ""
            desc = entry.get("description") or ""
            # Fallback a content:encoded si description está vacío
            if not desc and hasattr(entry, "content") and entry.content:
                desc = entry.content[0].get("value", "") if isinstance(entry.content, list) else ""
            if desc:
                clean = re.sub(r"<[^>]+>", "", desc)
                preview = clean.strip()[:500]

            published = ""
            pub_date = entry.get("published_parsed") or entry.get("updated_parsed")
            if pub_date:
                try:
                    published = datetime(*pub_date[:6]).strftime("%Y-%m-%d %H:%M:%S")
                except Exception:
                    published = entry.get("published", "")

            author = ""
            if hasattr(entry, "author") and entry.author:
                author = entry.author

            category = ""
            if hasattr(entry, "tags") and entry.tags:
                category = entry.tags[0].get("term", "")

            claim, verdict = _extract_claim_and_verdict(title, preview)

            article = self.normalize({
                "title": title,
                "url": link,
                "preview": preview,
                "category": category,
                "author": author,
                "published_at": published,
            })
            article["_factcheck_claim"] = claim
            article["_factcheck_verdict"] = verdict
            articles.append(article)

        logger.info("[CHEQUEADO] Found %d articles", len(articles))
        return articles
