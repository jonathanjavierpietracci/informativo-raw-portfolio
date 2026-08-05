#!/usr/bin/env python3
"""
sources.py — Fetch, extraer y filtrar fuentes externas.

Pipeline:
  1. Extraer URLs de textos (tweets, OCR, transcripciones)
  2. Fetch cada URL (requests + bs4)
  3. Extraer contenido relevante (título, párrafos principales)
  4. Determinar si agrega contexto vs. el thread
  5. Si agrega → devolver resumen; si no → descartar

Criterios de relevancia:
  - Contiene entidades/claims NO mencionados en el thread → relevante
  - Especulación sin datos → descartar
  - Paywall o contenido inaccesible → descartar (con advertencia)
  - Redundante (misma info que el thread) → descartar
"""

import re
import sys

import requests
from bs4 import BeautifulSoup

from logging_config import get_logger

logger = get_logger(__name__)

# ── Config ──────────────────────────────────────────────────────────
REQUEST_TIMEOUT = 15
MAX_SOURCE_CHARS = 3000      # máx caracteres por fuente
MAX_SOURCES = 5               # máx fuentes a incluir
USER_AGENT = "Mozilla/5.0 (X11; Linux x86_64) sources.py/1.0"
SKIP_DOMAINS = {              # dominios que no vale la pena fetchear
    "x.com", "twitter.com", "t.co", "instagram.com", "facebook.com",
    "youtube.com", "youtu.be", "tiktok.com", "linkedin.com",
    "pinterest.com", "reddit.com",
}
# Palabras que indican contenido de pago
PAYWALL_INDICATORS = [
    "suscribite", "suscripción", "membership", "subscribite",
    "acceso ilimitado", "acceso exclusivo", "plan premium",
    "suscríbete", "suscripción requerida",
]
# Mínimo de caracteres de contenido real para considerar que se pudo leer
MIN_CONTENT_CHARS = 100


# ═══════════════════════════════════════════════════════════════════
#  EXTRACCIÓN DE URLs
# ═══════════════════════════════════════════════════════════════════

def extract_urls(text: str) -> list[str]:
    """
    Extrae todas las URLs de un texto.
    Filtra x.com (son tweets del thread, no fuentes externas).
    """
    urls = set()
    for m in re.finditer(r'(https?://\S+)', text):
        url = m.group(1).rstrip(".,;\"'<>()[]")
        domain = re.sub(r'https?://(?:www\.)?', '', url).split('/')[0].lower()
        if domain not in SKIP_DOMAINS:
            urls.add(url)
    return list(urls)


def extract_all_urls(*texts: str) -> list[str]:
    """Extrae URLs de múltiples textos combinados."""
    combined = " ".join(texts)
    return extract_urls(combined)


# ═══════════════════════════════════════════════════════════════════
#  FETCH Y PARSEO
# ═══════════════════════════════════════════════════════════════════

def fetch_page(url: str) -> str | None:
    """
    Descarga una página web.
    Retorna el HTML crudo o None si falla.

    Flujo:
      1. GET con User-Agent estándar.
      2. Si status != 200 → None.
      3. Limpia elementos de navegación (nav, footer, header, aside) del HTML
         para evitar falsos positivos por "suscribite" en menús.
      4. Revisa indicadores de paywall en texto visible (primeros 2000 chars).
      5. Si hay paywall → cae en paywall_bypass.fetch_paywalled() (cascada de
         técnicas: Googlebot UA, JSON-LD, Next.js, AMP, 12ft, Playwright).
         - cronista.com → Googlebot UA (artículo completo).
         - perfil.com   → AMP (artículo completo).
      6. Si bypass funciona, envuelve el texto en HTML mínimo para parse_content().
      7. Si bypass falla → None.
    """
    try:
        resp = requests.get(
            url,
            timeout=REQUEST_TIMEOUT,
            headers={"User-Agent": USER_AGENT},
            allow_redirects=True,
        )
        if resp.status_code != 200:
            return None
        # Detectar paywall
        text_lower = resp.text.lower()
        soup = BeautifulSoup(resp.text, "lxml")
        # Limpiar navegación antes de revisar paywall (nav/footer tienen "suscribite")
        for tag in soup.find_all(["nav", "footer", "header", "aside", "script", "style"]):
            tag.decompose()
        visible = soup.get_text(separator=" ", strip=True).lower()
        if any(pw in visible[:2000] for pw in PAYWALL_INDICATORS):
            logger.info("Paywall detectado en %s, intentando bypass...", url[:60])
            try:
                from paywall_bypass import fetch_paywalled
                text = fetch_paywalled(url)
                if text:
                    logger.info("Bypass exitoso para %s (%d chars)", url[:60], len(text))
                    # Envolver en HTML mínimo para parse_content()
                    return f"<html><body><article><p>{text}</p></article></body></html>"
            except Exception as e:
                logger.debug("Bypass falló para %s: %s", url[:60], e)
            return None
        return resp.text
    except requests.RequestException:
        return None


# Etiquetas y clases que indican navegación/no contenido
NAV_TAGS = {"nav", "footer", "header", "aside", "menu", "menuitem",
            "sidebar", "script", "style", "noscript", "iframe"}
NAV_CLASSES = re.compile(
    r'(nav|menu|footer|header|sidebar|breadcrumb|share|social|'
    r'related|recommended|widget|comment|ad-|banner|cookie|popup)',
    re.I,
)
# Palabras que suelen aparecer en navegación (no en contenido)
NAV_WORDS = {
    "suscribite", "suscríbete", "seguinos", "compartir en",
    "twittear", "compartir en facebook", "compartir en twitter",
    "ingresar", "registrarse", "iniciar sesión", "cerrar sesión",
    "publicidad", "contenido exclusivo", "más leídas",
    "más populares", "últimas noticias", "noticias destacadas",
    "todos los comentarios", "publicá tu comentario",
    "seguí leyendo", "también te puede interesar",
}


def _clean_soup(soup: BeautifulSoup) -> BeautifulSoup:
    """Elimina elementos de navegación del árbol."""
    for tag in soup.find_all(True):
        if not hasattr(tag, 'attrs') or tag.attrs is None:
            continue
        # Por etiqueta
        if tag.name in NAV_TAGS:
            tag.decompose()
            continue
        # Por clase
        classes = tag.attrs.get("class")
        if classes:
            classes_str = " ".join(classes)
            if NAV_CLASSES.search(classes_str):
                tag.decompose()
                continue
        # Por id
        tid = tag.attrs.get("id")
        if tid and NAV_CLASSES.search(tid):
            tag.decompose()
            continue
    return soup


def _is_nav_text(text: str) -> bool:
    """Determina si un texto parece navegación (corto + palabras clave)."""
    lower = text.lower()
    # Solo filtrar si es corto Y contiene palabras de navegación
    return len(text) < 80 and any(nw in lower for nw in NAV_WORDS)


def _get_article_text(soup: BeautifulSoup) -> str:
    """Extrae el texto del artículo, priorizando contenedores semánticos."""
    # Intentar con <article> primero
    article = soup.find("article")
    if article:
        texts = []
        for p in article.find_all(["p", "h2", "h3"]):
            t = p.get_text(strip=True)
            if len(t) > 40 and not _is_nav_text(t):
                texts.append(t)
        result = " ".join(texts)
        if len(result) > MIN_CONTENT_CHARS:
            return result
    
    # Fallback: divs con clases de contenido
    for selector in [
        '[itemprop="articleBody"]',
        '[class*="article-body"]',
        '[class*="content"]',
        '[class*="entry-content"]',
        '[class*="post-content"]',
        "main",
    ]:
        container = soup.select_one(selector)
        if container:
            texts = []
            for p in container.find_all(["p", "h2", "h3"]):
                t = p.get_text(strip=True)
                if len(t) > 40 and not _is_nav_text(t):
                    texts.append(t)
            result = " ".join(texts)
            if len(result) > MIN_CONTENT_CHARS:
                return result
    
    # Último recurso: todos los p del body
    texts = []
    for p in soup.find_all("p"):
        t = p.get_text(strip=True)
        if len(t) > 40 and not _is_nav_text(t):
            texts.append(t)
    return " ".join(texts)


def parse_content(html: str, url: str) -> dict:
    """
    Extrae título, autor, fecha y contenido principal de un HTML.
    
    Returns:
        dict con keys: title, author, date, paragraphs, all_text
    """
    soup = BeautifulSoup(html, "lxml")
    _clean_soup(soup)
    
    # Título
    title = ""
    for tag in ["h1", "title", "h2"]:
        el = soup.find(tag)
        if el and el.get_text(strip=True):
            title = el.get_text(strip=True)
            if len(title) > 150:
                title = title[:150]
            break
    
    # Autor (meta tags)
    author = ""
    for meta_name in ["author", "byl", "article:author"]:
        meta = soup.find("meta", attrs={"name": meta_name}) or \
               soup.find("meta", attrs={"property": meta_name})
        if meta and meta.get("content"):
            author = meta["content"].strip()
            break
    
    # Fecha
    date = ""
    for meta_name in ["date", "article:published_time", "published_date"]:
        meta = soup.find("meta", attrs={"name": meta_name}) or \
               soup.find("meta", attrs={"property": meta_name})
        if meta and meta.get("content"):
            date = meta["content"][:10]
            break
    
    # Contenido principal
    all_text = _get_article_text(soup)
    
    # Si no hay suficiente contenido, fallback a body text plano
    if len(all_text) < MIN_CONTENT_CHARS:
        all_text = soup.get_text(separator=" ", strip=True)
        all_text = re.sub(r'\s+', ' ', all_text).strip()
    
    # Reponer espacios entre palabras pegadas (bugs de HTML concatenado)
    all_text = re.sub(r'(?<=\s)de([A-ZÁÉÍÓÚ])', r'de \1', all_text)
    all_text = re.sub(r'(?<=\s)del([A-ZÁÉÍÓÚ])', r'del \1', all_text)
    all_text = re.sub(r'(?<=\s)en([A-ZÁÉÍÓÚ])', r'en \1', all_text)
    all_text = re.sub(r'([a-zñáéíóú])de([A-ZÁÉÍÓÚ])', r'\1 de \2', all_text)
    all_text = re.sub(r'([a-zñáéíóú])del([A-ZÁÉÍÓÚ])', r'\1 del \2', all_text)
    all_text = re.sub(r'([a-zñáéíóú])en([A-ZÁÉÍÓÚ])', r'\1 en \2', all_text)
    
    # Limitar tamaño
    all_text = all_text[:MAX_SOURCE_CHARS]
    
    return {
        "title": title,
        "author": author,
        "date": date,
        "all_text": all_text,
        "url": url,
    }


# ═══════════════════════════════════════════════════════════════════
#  RELEVANCIA: el source agrega contexto?
# ═══════════════════════════════════════════════════════════════════

def _extract_entities(text: str) -> set[str]:
    """Extrae entidades relevantes (nombres propios, organizaciones, cifras)."""
    entities = set()
    # Nombres propios compuestos (dos mayúsculas seguidas)
    for m in re.finditer(r'\b([A-Z][a-záéíóú]+ [A-Z][a-záéíóú]+)\b', text):
        entities.add(m.group(1))
    # Organizaciones (siglas en mayúsculas)
    for m in re.finditer(r'\b([A-Z]{2,})\b', text):
        if len(m.group(1)) >= 2:
            entities.add(m.group(1))
    # URLs
    for m in re.finditer(r'(https?://\S+)', text):
        entities.add(m.group(1))
    return entities


def _extract_numbers(text: str) -> set[str]:
    """Extrae cifras relevantes."""
    nums = set()
    for m in re.finditer(r'\b(\d+[\d.,]*(?:\s*(?:millones|mil|USD|pesos|dólares|%))?)\b', text):
        nums.add(m.group(1).strip())
    return nums


def compute_relevance(source_text: str, thread_text: str) -> float:
    """
    Calcula qué tanto agrega una fuente vs. el thread.
    
    Retorna un score de 0 a 1:
      > 0.3 → relevante (agrega contexto)
      <= 0.3 → descartar (redundante o no aporta)
    
    Criterios:
      - Nuevas entidades (nombres, organizaciones) no mencionadas en el thread
      - Nuevas cifras no mencionadas
      - Baja superposición de bigramas (poco solapamiento textual)
    """
    if not source_text or len(source_text) < MIN_CONTENT_CHARS:
        return 0.0
    
    thread_lower = thread_text.lower()
    source_lower = source_text.lower()
    
    # 1. Entidades nuevas
    thread_entities = _extract_entities(thread_text)
    source_entities = _extract_entities(source_text)
    new_entities = source_entities - thread_entities
    entity_score = min(len(new_entities) / 5.0, 0.4)  # max 0.4
    
    # 2. Cifras nuevas
    thread_nums = _extract_numbers(thread_text)
    source_nums = _extract_numbers(source_text)
    new_nums = source_nums - thread_nums
    num_score = min(len(new_nums) / 3.0, 0.3)  # max 0.3
    
    # 3. Disimilitud textual (si es muy similar, no aporta)
    # Bigramas compartidos
    def bigrams(t):
        words = t.split()
        return set(zip(words, words[1:]))
    
    thread_bg = bigrams(thread_lower)
    source_bg = bigrams(source_lower)
    if thread_bg:
        overlap = len(thread_bg & source_bg) / len(thread_bg)
        disimilarity_score = max(0, 0.3 - overlap * 0.3)  # menos overlap = más score
    else:
        disimilarity_score = 0.0
    
    return min(entity_score + num_score + disimilarity_score, 1.0)


def is_useful(source_text: str, thread_text: str, threshold: float = 0.3) -> bool:
    """
    Determina si una fuente agrega contexto.
    
    Args:
        source_text: texto extraído de la fuente
        thread_text: texto combinado del hilo (tweets + OCR + transcripciones)
        threshold: mínimo score de relevancia
    
    Returns:
        True si la fuente agrega info útil
    """
    score = compute_relevance(source_text, thread_text)
    return score >= threshold


# ═══════════════════════════════════════════════════════════════════
#  ORQUESTADOR: procesar todas las fuentes
# ═══════════════════════════════════════════════════════════════════

def process_sources(
    thread_text: str,
    ocr_text: str = "",
    transcriptions: str = "",
    max_sources: int = MAX_SOURCES,
) -> dict:
    """
    Pipeline completo de fuentes externas.
    
    1. Extrae URLs de todos los textos
    2. Fetch cada URL
    3. Evalúa relevancia
    4. Devuelve las fuentes útiles
    
    Args:
        thread_text: texto de los tweets del hilo
        ocr_text: texto extraído de imágenes
        transcriptions: texto de transcripciones de audio/video
        max_sources: máximo de fuentes a incluir
    
    Returns:
        dict con:
          - sources: list[dict] — fuentes útiles con {title, url, summary, author, date, all_text}
          - skipped: list[str] — URLs descartadas con razón
          - all_source_text: str — todo el texto de fuentes útiles combinado
    """
    # Combinar textos para búsqueda de URLs
    combined = f"{thread_text}\n{ocr_text}\n{transcriptions}"
    urls = extract_all_urls(combined)
    
    if not urls:
        return {"sources": [], "skipped": [], "all_source_text": ""}
    
    # Deduplicar por dominio normalizado
    seen_domains = set()
    unique_urls = []
    for url in urls:
        domain = re.sub(r'https?://(?:www\.)?', '', url).split('/')[0]
        if domain not in seen_domains:
            seen_domains.add(domain)
            unique_urls.append(url)
    
    logger.info("%d fuente(s) externa(s) detectada(s)", len(unique_urls))
    
    sources = []
    skipped = []
    
    for url in unique_urls[:MAX_SOURCES * 2]:  # fetch hasta 2x por si algunas fallan
        logger.info("Fetching: %s...", url[:80])
        html = fetch_page(url)
        if not html:
            skipped.append({"url": url, "reason": "no se pudo acceder"})
            continue
        
        content = parse_content(html, url)
        if len(content["all_text"]) < MIN_CONTENT_CHARS:
            skipped.append({"url": url, "reason": "contenido insuficiente o paywall"})
            continue
        
        # Evaluar relevancia
        if not is_useful(content["all_text"], combined):
            skipped.append({"url": url, "reason": "no agrega contexto vs. el hilo"})
            continue
        
        # Resumir: primeras 2-3 oraciones sustantivas
        sentences = re.split(r'(?<=[.!?])\s+', content["all_text"])
        summary_sentences = []
        for s in sentences:
            s = s.strip()
            if len(s) > 30 and not any(nw in s.lower() for nw in NAV_WORDS):
                summary_sentences.append(s)
            if len(summary_sentences) >= 2:
                break
        summary = " ".join(summary_sentences) if summary_sentences else content["all_text"][:300]
        # Reponer espacios entre palabras pegadas (bugs de HTML)
        # Caso: "deÚltimo" → "de Último", "deBlender" → "de Blender"
        summary = re.sub(r'(?<=\s)de([A-ZÁÉÍÓÚ])', r'de \1', summary)
        summary = re.sub(r'(?<=\s)del([A-ZÁÉÍÓÚ])', r'del \1', summary)
        summary = re.sub(r'(?<=\s)en([A-ZÁÉÍÓÚ])', r'en \1', summary)
        summary = re.sub(r'([a-zñáéíóú])de([A-ZÁÉÍÓÚ])', r'\1 de \2', summary)
        summary = re.sub(r'([a-zñáéíóú])del([A-ZÁÉÍÓÚ])', r'\1 del \2', summary)
        summary = re.sub(r'([a-zñáéíóú])en([A-ZÁÉÍÓÚ])', r'\1 en \2', summary)
        if len(summary) > 450:
            summary = summary[:450].rsplit(". ", 1)[0] + "."
        
        sources.append({
            "title": content["title"],
            "url": content["url"],
            "author": content["author"],
            "date": content["date"],
            "summary": summary,
            "all_text": content["all_text"],
        })
        
        if len(sources) >= max_sources:
            break
    
    all_source_text = "\n".join(
        f"[Fuente: {s['title'] or s['url']}]\n{s['all_text']}"
        for s in sources
    )
    
    return {
        "sources": sources,
        "skipped": skipped,
        "all_source_text": all_source_text,
    }


# ═══════════════════════════════════════════════════════════════════
#  CLI
# ═══════════════════════════════════════════════════════════════════

def main():
    """CLI para pruebas."""
    if len(sys.argv) < 2:
        print("Uso: python3 sources.py <url> [url2 ...]")
        sys.exit(1)
    
    for url in sys.argv[1:]:
        print(f"\n{'='*60}")
        print(f"Procesando: {url}")
        print(f"{'='*60}")
        html = fetch_page(url)
        if not html:
            print("  No se pudo acceder")
            continue
        content = parse_content(html, url)
        print(f"  Título: {content['title']}")
        print(f"  Autor: {content['author']}")
        print(f"  Fecha: {content['date']}")
        print(f"  Texto ({len(content['all_text'])} chars):")
        print(f"  {content['all_text'][:500]}...")


if __name__ == "__main__":
    main()
