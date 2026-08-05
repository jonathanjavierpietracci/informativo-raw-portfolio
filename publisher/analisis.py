#!/usr/bin/env python3
"""
analisis.py — Funciones de análisis de texto para MEPT.

Extraídas de formatear_investigacion.py para facilitar testing y reuso.
Todas son funciones puras: toman strings, devuelven datos.
"""

import re
from collections import Counter

from logging_config import get_logger

logger = get_logger(__name__)


def get_all_text(thread: list[dict], ocr_map: dict[str, str] | None = None) -> str:
    """Texto completo de todos los tweets + OCR."""
    t = " ".join(tw.get("text", "") for tw in thread)
    if ocr_map:
        t += " " + " ".join(ocr_map.values())
    return t


def detect_topic(all_text: str) -> str:
    """Detecta el tema principal del hilo (primer nombre propio relevante)."""
    candidates = re.findall(r'\b([A-Z][a-záéíóú]+(?:[A-Z][a-záéíóú]+)+)\b', all_text)
    counts = Counter(candidates)
    for word, _ in counts.most_common(5):
        if word not in ("Blender", "LinkedIn", "Cale", "Twitter"):
            return word
    if counts:
        return counts.most_common(1)[0][0]
    return ""


def detect_orgs(all_text: str) -> list[str]:
    """Detecta organizaciones/empresas mencionadas."""
    orgs = set()
    for m in re.finditer(r'\b([A-Z][a-záéíóú]+(?:[A-Z][a-záéíóú]+)+)\b', all_text):
        orgs.add(m.group(1))
    skip = {"Blender", "LinkedIn", "Twitter", "YouTube", "Gmail", "Google",
            "Cuenta", "Seguidor", "Post", "People", "Media", "Home"}
    return [o for o in orgs if o not in skip][:5]


def detect_people(all_text: str) -> list[tuple[str, str]]:
    """Detecta personas mencionadas con su contexto. Retorna [(nombre, contexto)]."""
    people = []
    patterns = [
        r'([A-Z][a-záéíóú]+ [A-Z][a-záéíóú]+)[,;]\s*([^,.]+)',
        r'([A-Z][a-záéíóú]+ [A-Z][a-záéíóú]+)\s*(?:, | – |—)([^,.]+)',
    ]
    for pat in patterns:
        for m in re.finditer(pat, all_text):
            name = m.group(1).strip()
            context = m.group(2).strip()[:80]
            if len(name) > 5 and name not in [p[0] for p in people]:
                people.append((name, context))
    return people[:8]


def detect_numbers(all_text: str) -> list[str]:
    """Detecta cifras clave (cantidades, montos)."""
    nums = []
    patterns = [
        r'al\s+menos\s+(\d+)\s*(compañeros?|trabajadores?|empleados?|personas?)',
        r'(\d+)\s*(millones|mil)\s*(de\s*)?(pesos|dólares|USD)',
        r'\$(\d+[\d.,]*)',
    ]
    for pat in patterns:
        for m in re.finditer(pat, all_text, re.IGNORECASE):
            nums.append(m.group(0).strip()[:80])
    return nums[:5]


def detect_claims(all_text: str) -> list[str]:
    """Detecta afirmaciones clave (eventos, acciones)."""
    claims = []
    sentences = re.split(r'(?<=[.!?])\s+', all_text)
    trigger_words = [
        'despid', 'vendió', 'compró', 'anunció', 'denunció',
        'quedó', 'ofreció', 'registró', 'canceló', 'despidieron',
        'comunicado', 'búsqueda', 'directiva', 'contratación',
    ]
    for sent in sentences:
        sent_lower = sent.lower()
        if any(w in sent_lower for w in trigger_words):
            clean = sent.strip()[:200]
            if clean not in claims:
                claims.append(clean)
    return claims[:6]


def extract_urls_from_text(text: str) -> list[tuple[str, str]]:
    """Extrae (dominio, url) de un texto."""
    urls = []
    for m in re.finditer(r'(https?://[^\s]+)', text):
        url = m.group(1).rstrip(".,;")
        domain = re.sub(r'https?://(?:www\.)?', '', url).split('/')[0]
        domain = domain.replace('x.com', 'X/Twitter')
        urls.append((domain, url))
    return urls
