import logging

from sources.base import register_source
from sources.html_scraper import HtmlScraperSource

logger = logging.getLogger(__name__)


@register_source("AFP")
class AfpSource(HtmlScraperSource):
    def scrape(self) -> list[dict]:
        logger.warning(
            "[AFP] AFP.com public pages do not expose a free news feed. "
            "Content is subscriber-only (news.afp.com). Skipping for now."
        )
        return []
