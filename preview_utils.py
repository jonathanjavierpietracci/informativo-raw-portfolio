#!/usr/bin/env python3
"""
preview_utils.py — Lógica compartida de extracción de previews/copetes en vivo.
"""

import logging
import re
import requests
from bs4 import BeautifulSoup
from config import USER_AGENT

logger = logging.getLogger(__name__)

MAX_PREVIEW_LEN = 500
DEFAULT_TIMEOUT = 10

# USER_AGENT = ... (borrada)

BOILERPLATES = [
    # Páginas de suscripción/JS required
    "con una sola suscripción podés tener todo",
    "para disfrutar los contenidos de",
    "es necesario que actives javascript",
    "necesitas activar javascript",
    "you need to enable javascript",
    # Infobae
    "agrega infobae a tus medios preferidos",
    # Offline / sin conexión
    "no disponible sin conexión",
    "add * to your favorite sources",
]

def _es_boilerplate(text: str) -> bool:
    t = text.lower().strip()
    return any(bp in t for bp in BOILERPLATES) or ("agrega" in t and "tus medios" in t) or ("tus medios preferidos" in t)


def _primer_parrafo_valido(soup, container=None) -> str:
    """Busca el primer <p> con texto significativo, saltando boilerplate."""
    source = container.find_all("p") if container else soup.find_all("p")
    for p in source:
        text = p.get_text(separator=" ", strip=True)
        if len(text) > 20 and not _es_boilerplate(text):
            return text[:MAX_PREVIEW_LEN]
    return ""


def extract_preview_from_html(html: str, url: str) -> str:
    """Extrae el primer párrafo significativo de HTML con 7 estrategias progresivas."""
    try:
        soup = BeautifulSoup(html, "html.parser")
        
        # Eliminar scripts, styles, nav, etc.
        for tag in soup(["script", "style", "nav", "footer", "aside"]):
            tag.decompose()
        
        # Estrategia 1: Buscar <p> con clase "lead", "excerpt", "summary"
        for p in soup.find_all("p", class_=True):
            classes = p.get("class", [])
            if any(c in " ".join(classes).lower() for c in ["lead", "excerpt", "summary", "lede"]):
                text = p.get_text(separator=" ", strip=True)
                if len(text) > 20 and not _es_boilerplate(text):
                    return text[:MAX_PREVIEW_LEN]
        
        # Estrategia 2: Primer párrafo después de título
        for tag in soup.find_all(["h1", "h2"]):
            next_p = tag.find_next("p")
            if next_p:
                text = next_p.get_text(separator=" ", strip=True)
                if len(text) > 20 and not _es_boilerplate(text):
                    return text[:MAX_PREVIEW_LEN]
        
        # Estrategia 3: Primer <p> no vacío dentro de <article>
        article = soup.find("article") or soup.find(class_="post-content") or soup.find(class_="entry-content")
        if article:
            result = _primer_parrafo_valido(soup, article)
            if result:
                return result
        
        # Estrategia 4: Cualquier <p> no vacío (saltando boilerplate)
        result = _primer_parrafo_valido(soup)
        if result:
            return result

        # Estrategia 5: Open Graph description (og:description es más confiable
        # que meta description porque los CMS no lo reemplazan con mensajes de
        # paywall/bloqueo como hacen con meta[name="description"])
        og_desc = soup.find("meta", attrs={"property": "og:description"})
        if og_desc and og_desc.get("content"):
            text = og_desc.get("content").strip()
            if len(text) > 20 and not _es_boilerplate(text):
                return text[:MAX_PREVIEW_LEN]

        # Estrategia 6: Twitter description
        tw_desc = soup.find("meta", attrs={"name": "twitter:description"})
        if tw_desc and tw_desc.get("content"):
            text = tw_desc.get("content").strip()
            if len(text) > 20 and not _es_boilerplate(text):
                return text[:MAX_PREVIEW_LEN]

        # Estrategia 7: Meta description (último recurso entre los meta tags
        # porque en sitios con paywall suele ser reemplazado por mensaje de
        # suscripción o "active JavaScript")
        meta_desc = soup.find("meta", attrs={"name": "description"})
        if meta_desc and meta_desc.get("content"):
            text = meta_desc.get("content").strip()
            if len(text) > 20 and not _es_boilerplate(text):
                return text[:MAX_PREVIEW_LEN]

        return ""
    except Exception as e:
        logger.warning(f"Error extrayendo preview de {url}: {e}")
        return ""


def fetch_and_enrich(url: str, timeout: int = DEFAULT_TIMEOUT) -> str:
    """Fetch URL y extrae preview. Retorna string vacío si falla."""
    try:
        headers = {
            "User-Agent": USER_AGENT,
        }
        resp = requests.get(url, headers=headers, timeout=timeout)
        resp.raise_for_status()
        return extract_preview_from_html(resp.text, url)
    except requests.exceptions.RequestException as e:
        logger.warning(f"Error fetching {url}: {e}")
        return ""
    except Exception as e:
        logger.warning(f"Unexpected error processing {url}: {e}")
        return ""
