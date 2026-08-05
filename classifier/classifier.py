import json
import logging

from classifier.geo import classify_geo
from classifier.topic import classify_topic

logger = logging.getLogger(__name__)


def classify_article(article: dict) -> str:
    title = article.get("title", "")
    preview = article.get("preview", "")
    source = article.get("source", "")

    geo = classify_geo(title, preview, source)
    topic = classify_topic(title, preview)

    classification = {"geo": geo, "topic": topic}
    return json.dumps(classification, ensure_ascii=False)
