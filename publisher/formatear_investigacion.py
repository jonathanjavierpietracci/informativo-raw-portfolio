#!/usr/bin/env python3
"""
formatear_investigacion.py — Genera formato "Me Enteré por Twitter".

Toma URLs de tweets (investigación via api.fxtwitter.com) y produce texto
listo para Telegram en el formato:

📋 Me Enteré por Twitter · InformativoRaw
[TEMA]

[Lead + contexto + hallazgos + fuentes]

—
InformativoRaw
🔗 t.me/INFORMATIVORAW

Uso:
    python3 formatear_investigacion.py URL [URL2 ...]
    python3 formatear_investigacion.py URL --output telegram.txt
    python3 formatear_investigacion.py URL --send    # enviar a Telegram
"""

import sys
import os
import json
import re

# Asegurar que el directorio publisher/ esté primero en el path
_publisher_dir = os.path.dirname(os.path.abspath(__file__))
if _publisher_dir not in sys.path:
    sys.path.insert(0, _publisher_dir)

# ── Imports locales ────────────────────────────────────────────────
from fxtwitter import fetch_thread as _fetch_thread
from fxtwitter import fetch_tweet as _fetch_tweet
from fxtwitter import extract_tweet_id
from fxtwitter import normalize_tweet as _normalize_tweet
from ocr import ocr
from media import process_linked_tweets, download_image
from fetch_sources import process_sources

# ── Análisis de texto (extraído a analisis.py) ──────────────────────
from analisis import (
    get_all_text,
    detect_topic,
    detect_orgs,
    detect_people,
    detect_numbers,
    detect_claims,
    extract_urls_from_text,
)
# Alias privados para compatibilidad con _build_* y tests
_get_all_text = get_all_text
_detect_topic = detect_topic
_detect_orgs = detect_orgs
_detect_people = detect_people
_detect_numbers = detect_numbers
_detect_claims = detect_claims
_extract_urls_from_text = extract_urls_from_text

from logging_config import get_logger

logger = get_logger(__name__)

# ── Config ──────────────────────────────────────────────────────────
TELEGRAM_MAX = 4096  # chars max por mensaje
TELEGRAM_CHAT_FILE = os.path.join(os.path.dirname(__file__), "chat_id.txt")

# ═══════════════════════════════════════════════════════════════════
#  FETCH DE HILO COMPLETO (API v2)
# ═══════════════════════════════════════════════════════════════════

def get_thread(seed_id: str) -> list[dict]:
    """
    Obtiene el hilo COMPLETO via API v2 /2/thread/:id.
    Devuelve lista de tweets normalizados en orden cronológico.
    """
    data = _fetch_thread(seed_id)
    if not data or data.get("code") != 200:
        # Fallback: intentar status individual
        data = _fetch_tweet(seed_id)
        if not data or data.get("code") != 200:
            return []
        status = data.get("status")
        if not status:
            return []
        return [_normalize_tweet(status)]

    # Thread completo: status principal + thread array
    status = data.get("status")
    thread = data.get("thread") or []

    all_tweets = []
    if status:
        all_tweets.append(_normalize_tweet(status))
    for tw in thread:
        all_tweets.append(_normalize_tweet(tw))

    # Deduplicar por ID y ordenar cronológico
    seen = set()
    unique = []
    for tw in all_tweets:
        if tw["id"] not in seen:
            seen.add(tw["id"])
            unique.append(tw)
    unique.sort(key=lambda x: int(x["id"]))
    return unique


# ═══════════════════════════════════════════════════════════════════
#  DESCARGA Y OCR
# ═══════════════════════════════════════════════════════════════════

def ocr_images(images: list[str]) -> dict[str, str]:
    """Descarga imágenes y corre OCR. Devuelve dict {url: texto}."""
    result = {}
    if not images:
        return result
    for img_url in images:
        local = download_image(img_url)
        if local:
            try:
                texto = ocr(local)
                if texto.strip():
                    result[img_url] = texto.strip()
            except Exception:
                logger.warning("OCR falló para %s", img_url[-60:])
            finally:
                if os.path.exists(local):
                    os.remove(local)
                    try:
                        os.rmdir(os.path.dirname(local))
                    except OSError:
                        pass  # directorio no vacío o no eliminable, OK
    return result


# ═══════════════════════════════════════════════════════════════════
#  FORMATO "ME ENTERÉ POR TWITTER"
# ═══════════════════════════════════════════════════════════════════


def summarize_tweet_text(text: str, max_len: int = 200) -> str:
    """Acorta texto de tweet para usar en el informe."""
    if len(text) <= max_len:
        return text.replace("\n", " ").strip()
    return text.replace("\n", " ")[:max_len].rsplit(" ", 1)[0] + "..."


def _build_lead(thread: list[dict], all_text: str) -> str:
    """Lead genérico: quién + qué + dónde."""
    handle = thread[0].get("author_handle", "?")
    n = len(thread)
    all_lower = all_text.lower()
    
    sentence = f"El usuario @{handle} destapó con un hilo de {n} tweets"
    
    # Detectar tema
    topic = _detect_topic(all_text)
    
    # Reunir temas de múltiples fuentes
    temas = []
    claims = _detect_claims(all_lower)
    
    # De claims
    if claims:
        if any("despid" in c for c in claims):
            temas.append("el despido de trabajadores")
        if any("vend" in c or "compr" in c or "qued" in c or "ofreci" in c or "canal" in c for c in claims):
            temas.append("movimientos corporativos")
        if any("directiva" in c or "director" in c or "gerente" in c for c in claims):
            temas.append("cambios en la directiva")
    
    # Del texto completo
    if "búsqueda" in all_lower or "buscamos" in all_lower or "linkedin" in all_lower:
        temas.append("búsquedas laborales")
    if "marca" in all_lower or "inpi" in all_lower or "registro" in all_lower:
        temas.append("registro de marcas")
    
    # Construir tema_str
    tema_str = ""
    if temas:
        if len(temas) == 1:
            tema_str = f" que revela {temas[0]}"
        else:
            tema_str = " que revela " + ", ".join(temas[:-1]) + " y " + temas[-1]
    
    # Contexto geográfico/empresarial
    orgs = _detect_orgs(all_text)
    context_str = ""
    if topic:
        context_str = f" en {topic}"
    elif orgs:
        context_str = f" en {orgs[0]}"
    
    sentence += f"{tema_str}{context_str}."
    return sentence


def _build_context(thread: list[dict], all_text: str) -> str:
    """Párrafo de contexto: actores, estructura de poder."""
    all_lower = all_text.lower()
    people = _detect_people(all_text)
    
    paragraphs = []
    
    # Personas detectadas
    if people:
        lines = ["**🗂️ Los actores**", ""]
        for name, context in people[:5]:
            # Limpiar contexto: cortar en el primer signo de puntuación fuerte
            ctx = re.split(r'[.?!\n]', context)[0].strip()
            # Quitar emojis
            ctx = re.sub(r'[^\x00-\x7FáéíóúñÁÉÍÓÚÑ\s\w,;:]', '', ctx).strip()
            if ctx:
                lines.append(f"• **{name}** — {ctx}")
        if len(lines) > 2:
            paragraphs.append("\n".join(lines))
    
    # Claims contextuales (quién es dueño, qué pasó)
    for claim in _detect_claims(all_lower):
        if any(w in claim.lower() for w in ["vendió", "compró", "quedó", "dueño",
                                              "accionista", "fundador", "fundó"]):
            clean = re.sub(r'[^\x00-\x7FáéíóúñÁÉÍÓÚÑ\s\w,;:.$%]', '', claim).strip()
            # Limpiar numeración tipo "1) " o "1. " al inicio
            clean = re.sub(r'^\d+[)\.]\s*', '', clean).strip()
            if clean and len(clean) > 20:
                paragraphs.append(f"**📋 Contexto**\n\n{clean.capitalize()}")
            break
    
    return "\n\n".join(paragraphs) if paragraphs else ""


def _build_findings(thread: list[dict], all_text: str) -> str:
    """Párrafo de hallazgos principales:
    Detecta temas y construye párrafos narrativos para cada uno."""
    all_lower = all_text.lower()
    numbers = _detect_numbers(all_text)
    paragraphs = []
    
    # Buscar tweets relevantes por tema
    def find_tweet(*keywords):
        """Encuentra el primer tweet que contiene todas las keywords."""
        for tw in thread:
            txt = tw.get("text", "").lower()
            if all(k.lower() in txt for k in keywords):
                return tw["text"]
        return None
    
    # ── Tema: dueños / estructura de propiedad ──
    if any(w in all_lower for w in ["dueño", "vendió", "accionista", "fundador"]):
        tw = find_tweet("dueño") or find_tweet("vendió") or find_tweet("accionista")
        if tw:
            clean = re.sub(r'^\d+[)\.]\s*', '', tw).strip()
            clean = re.sub(r'[^\x00-\x7FáéíóúñÁÉÍÓÚÑ\s\w,;:.$/%()]', '', clean)
            if len(clean) > 160:
                clean = clean[:160].rsplit(' ', 1)[0] + '...'
            paragraphs.append(f"**🏢 Estructura de propiedad**\n\n{clean}")
    
    # ── Tema: nueva directiva ──
    if any(w in all_lower for w in ["directiva", "gerente", "director", "cfo"]):
        tw = find_tweet("directiva") or find_tweet("gerente")
        if tw:
            clean = re.sub(r'^\d+[)\.]\s*', '', tw).strip()
            clean = re.sub(r'[^\x00-\x7FáéíóúñÁÉÍÓÚÑ\s\w,;:.$/%()]', '', clean)
            if len(clean) > 200:
                clean = clean[:200].rsplit(' ', 1)[0] + '...'
            paragraphs.append(f"**👥 Nueva directiva**\n\n{clean}")
    
    # ── Tema: despidos / conflicto laboral ──
    if any(w in all_lower for w in ["despido", "comunicado", "trabajador"]):
        tw = find_tweet("comunicado") or find_tweet("despido")
        numbers_text = " ".join(numbers) if numbers else ""
        if tw:
            clean = re.sub(r'[^\x00-\x7FáéíóúñÁÉÍÓÚÑ\s\w,;:.$/%()]', '', tw).strip()
            if len(clean) > 300:
                clean = clean[:300].rsplit(' ', 1)[0] + '...'
            para = f"**⚡ Conflicto laboral**\n\n{clean}"
            if numbers_text and "al menos" in numbers_text.lower():
                para += f"\n\n📊 {numbers_text}"
            paragraphs.append(para)
    
    # ── Tema: Canal de la Ciudad / medios ──
    if any(w in all_lower for w in ["canal de la ciudad", "50 millones", "canon"]):
        tw = find_tweet("canal", "ciudad") or find_tweet("50", "millones")
        if tw:
            clean = re.sub(r'[^\x00-\x7FáéíóúñÁÉÍÓÚÑ\s\w,;:.$/%()]', '', tw).strip()
            if len(clean) > 160:
                clean = clean[:160].rsplit(' ', 1)[0] + '...'
            paragraphs.append(f"**📺 Expansión mediática**\n\n{clean}")
    
    return "\n\n".join(paragraphs) if paragraphs else ""


def _build_sources(thread: list[dict],
                   source_data: dict | None = None) -> str:
    """Lista de fuentes del hilo + externas."""
    handle = thread[0].get("author_handle", "?")
    
    lines = ["**📎 Fuentes**", ""]
    lines.append(f"• **Hilo original** de @{handle} ({len(thread)} tweets):")
    lines.append(f"  {thread[0]['url']}")
    lines.append("")
    
    # URLs de todos los tweets (externas al hilo)
    all_urls: list[tuple[str, str]] = []
    seen_urls: set[str] = set()
    for tw in thread:
        urls = _extract_urls_from_text(tw.get("text", ""))
        for domain, url in urls:
            if url not in seen_urls and domain != "X/Twitter":
                seen_urls.add(url)
                all_urls.append((domain, url))
    
    for domain, url in all_urls[:10]:
        lines.append(f"• {domain}")
        lines.append(f"  {url}")
        lines.append("")
    
    # Fuentes externas descartadas (sin acceso o irrelevantes)
    if source_data and source_data.get("skipped"):
        n_blocked = sum(1 for s in source_data["skipped"]
                        if "paywall" in s["reason"] or "acceder" in s["reason"])
        n_irrelevant = sum(1 for s in source_data["skipped"]
                           if "contexto" in s["reason"])
        if n_blocked:
            lines.append(f"  *({n_blocked} fuente(s) no accesible(s) — paywall/bloqueo)*")
        if n_irrelevant:
            lines.append(f"  *({n_irrelevant} fuente(s) descartada(s) — no agregan contexto)*")
        lines.append("")
    
    return "\n".join(lines)


# ═══════════════════════════════════════════════════════════════════
#  HELPERS PARA NARRATIVA CRONOLÓGICA
# ═══════════════════════════════════════════════════════════════════

_URL_REGEX = re.compile(r'https?://\S+')


def _extract_x_urls(text: str) -> list[str]:
    """Extrae URLs de X/Twitter de un texto."""
    return list(set(
        m.group(0).rstrip(".,;\"'<>()[]") for m in _URL_REGEX.finditer(text)
        if 'x.com/' in m.group(0) or 'twitter.com/' in m.group(0)
    ))


def _extract_web_urls(text: str) -> list[str]:
    """Extrae URLs web (no X/Twitter) de un texto."""
    return list(set(
        m.group(0).rstrip(".,;\"'<>()[]") for m in _URL_REGEX.finditer(text)
        if not ('x.com/' in m.group(0) or 'twitter.com/' in m.group(0) or 't.co/' in m.group(0))
    ))


def _is_continuation(text: str, prev_text: str = "") -> bool:
    """
    Determina si un tweet es continuación del anterior.
    Criterios: solo URLs, empieza con número, Nº, o es muy corto.
    """
    t = text.strip()
    if not t:
        return True
    # Solo URLs (tipo T9 que es solo un link)
    urls = _URL_REGEX.findall(t)
    non_url = _URL_REGEX.sub('', t).strip()
    if not non_url:
        return True
    # Solo URLs + texto mínimo
    if non_url and len(non_url) < 20:
        return True
    # Empieza con "2)", "3)" etc (continuación de lista numerada)
    if re.match(r'^\d+[)\.]\s', t):
        return True
    # Empieza con "Retomamos", "Volviendo", "Más sobre" (continuación temática)
    if re.match(r'^(Retomamos|Volviendo|Más\s+(sobre|de)|Y si viene)', t, re.I):
        return False  # Estos son nuevos beats temáticos
    # Muy corto y no es intro
    if len(t) < 60 and prev_text:
        return True
    # Texto sustantivo (>100 chars) = nuevo beat
    if len(t) > 100:
        return False
    return False


def _clean_for_narrative(text: str) -> str:
    """
    Limpia un tweet para la narrativa: quita URLs sueltas,
    numeración, y acorta si es muy largo.
    """
    t = text.strip()
    # Quitar URLs (se muestran aparte)
    t = _URL_REGEX.sub('', t).strip()
    # Quitar numeración al inicio tipo "1) ", "2. "
    t = re.sub(r'^\d+[)\.]\s*', '', t).strip()
    # Quitar saltos de línea múltiples
    t = re.sub(r'\n{2,}', '\n', t)
    # Limpiar emojis raros pero mantener sentido
    t = re.sub(r'[^\x00-\x7FáéíóúñÁÉÍÓÚÑ\s\w,;:¡!¿?()\-"\'$%]', '', t)
    # Acortar si muy largo
    if len(t) > 250:
        t = t[:250].rsplit(' ', 1)[0] + '...'
    return t.strip()


def _summarize_ocr(ocr_text: str, max_len: int = 150) -> str:
    """Extrae la oración más informativa del OCR."""
    if not ocr_text:
        return ""
    # Buscar primera oración con contenido sustantivo (>30 chars)
    sentences = re.split(r'(?<=[.!?])\s+', ocr_text.strip())
    for s in sentences:
        s = s.strip()
        # Saltar líneas de navegación (menú, header)
        if any(w in s.lower() for w in ["home", "buscar", "secciones", "suscribite"]):
            continue
        if len(s) > 30:
            if len(s) > max_len:
                s = s[:max_len].rsplit(' ', 1)[0] + '...'
            return s
    # Fallback: primeros caracteres
    first = ocr_text.strip()[:max_len]
    if len(ocr_text) > max_len:
        first = first.rsplit(' ', 1)[0] + '...'
    return first


def _get_quote_from_transcription(transcription_text: str, max_len: int = 250) -> str:
    """Extrae la cita más relevante de una transcripción."""
    text = transcription_text
    if "\n" in text:
        text = text.split("\n", 1)[1]  # quitar header
    sentences = re.split(r'(?<=[.!?])\s+', text.strip())
    # Buscar primera oración que no sea saludo
    skip_words = ["hola", "bueno", "amigos", "compatriotas", "enemigos",
                  "voy a", "vamos a", "buen día", "buenas"]
    for s in sentences:
        s = s.strip()
        s_lower = s.lower()
        if any(s_lower.startswith(w) for w in skip_words):
            continue
        if len(s) > 20:
            if len(s) > max_len:
                s = s[:max_len].rsplit(' ', 1)[0] + '...'
            return s
    # Fallback
    if sentences:
        s = sentences[0].strip()[:max_len]
        return s
    return ""


def _get_quote_from_linked(linked_text: str, max_len: int = 150) -> str:
    """Extrae el texto relevante de un linked tweet."""
    if "] " in linked_text:
        text = linked_text.split("] ", 1)[1]
    else:
        text = linked_text
    text = _URL_REGEX.sub('', text).strip()
    if len(text) > max_len:
        text = text[:max_len].rsplit(' ', 1)[0] + '...'
    return text


def _build_cronica_lead(thread: list[dict], all_text: str) -> str:
    """Lead descriptivo para el hilo comentado."""
    handle = thread[0].get("author_handle", "?")
    n = len(thread)
    all_lower = all_text.lower()
    
    topic = _detect_topic(all_text)
    
    # Detectar temas combinados
    temas = []
    if any(w in all_lower for w in ["despid", "echar", "comunicado"]):
        temas.append("despidos masivos")
    if any(w in all_lower for w in ["vendió", "compró", "dueño", "accionista"]):
        temas.append("movimientos corporativos")
    if any(w in all_lower for w in ["directiva", "gerente", "director"]):
        temas.append("cambios en la directiva")
    if any(w in all_lower for w in ["canal de la ciudad", "50 millones", "canon"]):
        temas.append("llegada a la TV")
    if any(w in all_lower for w in ["marca", "inpi", "registro"]):
        temas.append("registro de marcas")
    
    if temas:
        temas_str = ", ".join(temas[:-1]) + " y " + temas[-1] if len(temas) > 1 else temas[0]
    else:
        temas_str = "la interna"
    
    if topic:
        return (f"El usuario @{handle} destapó con un hilo de {n} tweets "
                f"la historia detrás de {topic}: {temas_str}.")
    return (f"El usuario @{handle} destapó con un hilo de {n} tweets "
            f"una investigación que revela {temas_str}.")


def build_informe(
    thread: list[dict],
    ocr_map: dict[str, str] | None = None,
    source_data: dict | None = None,
    transcriptions: list[str] | None = None,
    linked_texts: list[str] | None = None,
) -> str:
    """
    Compila el texto en formato "Me Enteré por Twitter" listo para Telegram.
    Si excede TELEGRAM_MAX, devuelve múltiples partes separadas por
    ---PARTE---
    
    Args:
        thread: lista de tweets normalizados
        ocr_map: dict {url_imagen: texto_ocr}
        source_data: resultado de process_sources()
        transcriptions: lista de transcripciones de audio/video
        linked_texts: textos de tweets linkeados (de otros usuarios)
    """
    if not thread:
        return ""

    handle = thread[0].get("author_handle", "?")
    
    # Texto base: tweets
    all_text = _get_all_text(thread, ocr_map)
    
    # Agregar transcripciones
    if transcriptions:
        all_text += "\n" + "\n".join(transcriptions)
    
    # Agregar textos de tweets linkeados
    if linked_texts:
        all_text += "\n" + "\n".join(linked_texts)
    
    # Agregar texto de fuentes externas (si agregan contexto)
    if source_data and source_data.get("all_source_text"):
        all_text += "\n" + source_data["all_source_text"]

    lines: list[str] = []

    # ── Header ─────────────────────────────────────────────────────
    lines.append(f"📋 **Me Enteré por Twitter** · InformativoRaw")
    lines.append("")

    # ── Lead ────────────────────────────────────────────────────────
    lead = _build_lead(thread, all_text)
    lines.append(lead)
    lines.append("")
    lines.append("—")
    lines.append("")

    # ── Contexto ────────────────────────────────────────────────────
    context = _build_context(thread, all_text)
    if context:
        lines.append(context)
        lines.append("")
        lines.append("—")
        lines.append("")

    # ── Hallazgos ──────────────────────────────────────────────────
    findings = _build_findings(thread, all_text)
    if findings:
        lines.append(findings)
        lines.append("")
        lines.append("—")
        lines.append("")

    # ── Fuentes externas (enriquecimiento) ─────────────────────────
    if source_data and source_data.get("sources"):
        src_lines = ["**📰 Lo que aportan las fuentes**", ""]
        for s in source_data["sources"][:2]:  # max 2
            title = s.get("title", "") or s["url"]
            if len(title) > 70:
                title = title[:70] + "..."
            summary = (s.get("summary") or "")[:250]
            line = f"• **{title}**"
            if summary:
                line += f" — {summary}"
            src_lines.append(line)
            src_lines.append("")
        lines.append("\n".join(src_lines))
        lines.append("—")
        lines.append("")

    # ── Tweets linkeados ────────────────────────────────────────────
    if linked_texts or (transcriptions and any("Transcripción @" in t for t in transcriptions)):
        linked_section = _build_linked_section(linked_texts, transcriptions)
        if linked_section:
            lines.append(linked_section)
            lines.append("")
            lines.append("—")
            lines.append("")

    # ── Fuentes (todas las URLs) ────────────────────────────────────
    sources = _build_sources(thread, source_data)
    lines.append(sources)

    # ── FOOTER ─────────────────────────────────────────────────────
    lines.append("—")
    lines.append("")
    lines.append("📢 INFORMATIVORAW")
    lines.append("Información cruda para gente cocida")
    lines.append("")
    lines.append("🔗 Telegram: t.me/INFORMATIVORAW")
    lines.append("📱 WhatsApp: https://chat.whatsapp.com/INFORMATIVORAW")
    lines.append("")
    lines.append("Reproduzca esta información, compártala, reenvíela, "
                 "póngala a circular por todos los medios a su alcance.")
    lines.append("Nueve de cada diez están esperando este informativo.")
    lines.append("El terror se basa en la incomunicación. Rompa el aislamiento.")

    full_text = "\n".join(lines)

    # ── PARTIR si excede Telegram limit ───────────────────────────
    if len(full_text) <= TELEGRAM_MAX:
        return full_text

    parts = []
    current_lines = []
    current_len = 0
    for line in lines:
        line_len = len(line) + 1
        if current_len + line_len > TELEGRAM_MAX - 100 and current_lines:
            parts.append("\n".join(current_lines))
            current_lines = []
            current_len = 0
        current_lines.append(line)
        current_len += line_len
    if current_lines:
        parts.append("\n".join(current_lines))

    result_parts = []
    for i, part in enumerate(parts):
        if i == 0:
            result_parts.append(part)
        else:
            result_parts.append(
                f"📋 Me Enteré por Twitter ({i+1}/{len(parts)})\n\n{part}"
            )
    return "\n---PARTE---\n".join(result_parts)


# ═══════════════════════════════════════════════════════════════════
#  FORMATO "HILO COMENTADO" (narrativa cronológica)
# ═══════════════════════════════════════════════════════════════════

def _particionar_texto(lines: list[str]) -> str:
    """Aplica particionado Telegram a una lista de líneas."""
    full = "\n".join(lines)
    if len(full) <= TELEGRAM_MAX:
        return full
    
    parts = []
    current_lines = []
    current_len = 0
    for line in lines:
        line_len = len(line) + 1
        if current_len + line_len > TELEGRAM_MAX - 100 and current_lines:
            parts.append("\n".join(current_lines))
            current_lines = []
            current_len = 0
        current_lines.append(line)
        current_len += line_len
    if current_lines:
        parts.append("\n".join(current_lines))
    
    result = []
    for i, part in enumerate(parts):
        if i == 0:
            result.append(part)
        else:
            result.append(
                f"📋 Hilo Comentado ({i+1}/{len(parts)})\n\n{part}"
            )
    return "\n---PARTE---\n".join(result)


def build_cronica(
    thread: list[dict],
    ocr_map: dict[str, str] | None = None,
    source_data: dict | None = None,
    transcriptions: list[str] | None = None,
    linked_texts: list[str] | None = None,
    linked_results: list[dict] | None = None,
) -> str:
    """
    Formato "Hilo Comentado": narrativa cronológica siguiendo
    el orden del thread, intercalando OCR, transcripciones y fuentes
    donde el autor las puso.
    """
    if not thread:
        return ""

    handle = thread[0].get("author_handle", "?")
    n = len(thread)

    # Texto combinado para lead
    all_text = _get_all_text(thread, ocr_map)
    if transcriptions:
        all_text += "\n" + "\n".join(transcriptions)
    if source_data and source_data.get("all_source_text"):
        all_text += "\n" + source_data["all_source_text"]

    # Indexar enrichments por URL exacta (de linked_results)
    enrichment_by_url: dict[str, dict] = {}
    for res in (linked_results or []):
        url_key = res.get("url", "").rstrip("/").split("?")[0]
        if not url_key:
            continue
        if res.get("transcription"):
            enrichment_by_url[url_key] = {
                "type": "transcription",
                "text": res["transcription"],
                "author": res.get("author", "?"),
            }
        elif res.get("text"):
            enrichment_by_url[url_key] = {
                "type": "linked",
                "text": res["text"],
                "author": res.get("author", "?"),
            }
    
    # Fallback: indexar por autor si no hay match por URL
    trans_by_author: dict[str, str] = {}
    linked_by_author: dict[str, str] = {}
    for res in (linked_results or []):
        author = res.get("author", "")
        if not author:
            continue
        if res.get("transcription") and author not in trans_by_author:
            trans_by_author[author] = res["transcription"]
        if res.get("text") and author not in linked_by_author:
            linked_by_author[author] = res["text"]

    sources_by_url: dict[str, dict] = {}
    if source_data:
        for s in source_data.get("sources", []):
            sources_by_url[s["url"].rstrip("/")] = s

    lines: list[str] = []

    # ── Header ──
    lines.append("📋 **Hilo Comentado** · InformativoRaw")
    lines.append("")

    # ── Lead ──
    lead = _build_cronica_lead(thread, all_text)
    lines.append(lead)
    lines.append("")
    lines.append("—")
    lines.append("")

    # ── Narrativa ──
    processed_urls: set[str] = set()
    last_was_continuation = False

    for i, tw in enumerate(thread):
        text = tw.get("text", "").strip()
        if not text:
            continue

        # Último tweet se muestra como cierre después
        if i == n - 1:
            continue

        # Detectar si es continuación
        if i == 0:
            lines.append(f"🧵 **@{handle}** arranca:")
            lines.append("")
            last_was_continuation = False
        elif _is_continuation(text, thread[i-1].get("text", "")):
            last_was_continuation = True
        else:
            if not last_was_continuation:
                lines.append("")
            lines.append(f"🧵 **@{handle}** sigue:")
            lines.append("")
            last_was_continuation = False

        # Tweet text (limpiado)
        clean = _clean_for_narrative(text)
        if clean:
            lines.append(clean)

        # ── Enrichment: OCR ──
        for img_url in tw.get("images", []):
            if img_url in (ocr_map or {}) and img_url not in processed_urls:
                ocr_short = _summarize_ocr(ocr_map[img_url])
                if ocr_short:
                    lines.append("")
                    lines.append(f"📷 {ocr_short}")
                processed_urls.add(img_url)

        # ── Enrichment: Linked X users ──
        for x_url in _extract_x_urls(text):
            m = re.search(r'/(\w+)/status/\d+', x_url)
            if not m:
                continue
            author = m.group(1)
            url_key = x_url.rstrip("/").split("?")[0]

            if url_key in processed_urls:
                continue
            processed_urls.add(url_key)

            # Buscar por URL exacta primero
            enrichment = enrichment_by_url.get(url_key)

            # Fallback: buscar por autor (para URLs con parámetros)
            if not enrichment:
                if author in trans_by_author:
                    enrichment = {"type": "transcription", "text": trans_by_author[author]}
                elif author in linked_by_author:
                    enrichment = {"type": "linked", "text": linked_by_author[author]}

            if enrichment:
                display_author = enrichment.get("author", author)
                if enrichment["type"] == "transcription":
                    quote = _get_quote_from_transcription(enrichment["text"])
                    if quote:
                        lines.append("")
                        lines.append(f"🎙️ **@{display_author}**: {quote}")
                else:
                    quote = _get_quote_from_linked(enrichment["text"])
                    if quote:
                        lines.append("")
                        lines.append(f"🐦 **@{display_author}**: {quote}")

        # ── Enrichment: Sources ──
        for web_url in _extract_web_urls(text):
            url_key = web_url.rstrip("/").split("?")[0]
            if url_key in processed_urls:
                continue
            for s_url, s_data in sources_by_url.items():
                if url_key in s_url or s_url in url_key:
                    title = s_data.get("title", "") or ""
                    summary = (s_data.get("summary") or "")[:200]
                    if summary:
                        lines.append("")
                        lines.append(f"📰 **{title}**")
                        lines.append(f"  {summary}")
                    processed_urls.add(url_key)
                    break

    # ── Cierre ──
    last_text = thread[-1].get("text", "")
    last_clean = _clean_for_narrative(last_text)
    if last_clean:
        lines.append("")
        lines.append("—")
        lines.append("")
        lines.append(f"🧵 **@{handle}** cierra:")
        lines.append("")
        lines.append(last_clean)

    # ── Enrichments del último tweet que no se procesaron ──
    last_tw = thread[-1]
    for img_url in last_tw.get("images", []):
        if img_url in (ocr_map or {}) and img_url not in processed_urls:
            ocr_short = _summarize_ocr(ocr_map[img_url])
            if ocr_short:
                lines.append("")
                lines.append(f"📷 {ocr_short}")
            processed_urls.add(img_url)
    for x_url in _extract_x_urls(last_tw.get("text", "")):
        m = re.search(r'/(\w+)/status/\d+', x_url)
        if m:
            author = m.group(1)
            url_key = x_url.rstrip("/").split("?")[0]
            if url_key not in processed_urls:
                enrichment = enrichment_by_url.get(url_key)
                if not enrichment:
                    if author in trans_by_author:
                        enrichment = {"type": "transcription", "text": trans_by_author[author]}
                    elif author in linked_by_author:
                        enrichment = {"type": "linked", "text": linked_by_author[author]}
                if enrichment:
                    display_author = enrichment.get("author", author)
                    if enrichment["type"] == "transcription":
                        quote = _get_quote_from_transcription(enrichment["text"])
                        if quote:
                            lines.append("")
                            lines.append(f"🎙️ **@{display_author}**: {quote}")
                    else:
                        quote = _get_quote_from_linked(enrichment["text"])
                        if quote:
                            lines.append("")
                            lines.append(f"🐦 **@{display_author}**: {quote}")

    # ── Fuentes externas no referenciadas en tweets ──
    unused_sources = [s for s_url, s in sources_by_url.items()
                      if s_url not in processed_urls and s.get("summary")]
    if unused_sources:
        lines.append("")
        lines.append("—")
        lines.append("")
        lines.append("📰 **Otras fuentes de contexto**")
        lines.append("")
        for s in unused_sources[:2]:
            title = s.get("title", "") or ""
            summary = (s.get("summary") or "")[:250]
            if summary:
                lines.append(f"• **{title}** — {summary}")
                lines.append("")

    # ── Fuentes ──
    lines.append("—")
    lines.append("")
    src = _build_sources(thread, source_data)
    lines.append(src)

    # ── Footer ──
    lines.append("—")
    lines.append("")
    lines.append("📢 INFORMATIVORAW")
    lines.append("Información cruda para gente cocida")
    lines.append("")
    lines.append("🔗 Telegram: t.me/INFORMATIVORAW")
    lines.append("📱 WhatsApp: https://chat.whatsapp.com/INFORMATIVORAW")
    lines.append("")
    lines.append("Reproduzca esta información, compártala, reenvíela, "
                 "póngala a circular por todos los medios a su alcance.")
    lines.append("Nueve de cada diez están esperando este informativo.")
    lines.append("El terror se basa en la incomunicación. Rompa el aislamiento.")

    return _particionar_texto(lines)


# ═══════════════════════════════════════════════════════════════════
#  BUILD NARRATIVO — Artículo periodístico con flow de texto
# ═══════════════════════════════════════════════════════════════════

def build_narrativo(
    thread: list[dict],
    ocr_map: dict[str, str] | None = None,
    source_data: dict | None = None,
    transcriptions: list[str] | None = None,
    linked_texts: list[str] | None = None,
    linked_results: list[dict] | None = None,
) -> str:
    """
    Genera un artículo narrativo periodístico a partir de un hilo.
    
    A diferencia de build_cronica (scroll) y build_informe (secciones),
    este formato produce un artículo con flow de texto continuo:
      - Título principal
      - Lead contextual
      - Secciones temáticas con bold
      - Citas textuales de transcripciones intercaladas
      - Cierre con reflexión/pregunta abierta
      - Fuentes y footer
    """
    if not thread:
        return ""

    handle = thread[0].get("author_handle", "?")
    n = len(thread)

    # ── Texto completo para análisis ──
    all_text = " ".join(tw.get("text", "") for tw in thread)
    if ocr_map:
        all_text += " " + " ".join(ocr_map.values())
    if transcriptions:
        all_text += " " + " ".join(t.lower() for t in transcriptions)
    
    all_lower = all_text.lower()
    
    # ── Detectar tema principal ──
    TOPICS = {
        "despidos": ["despid", "echar", "desvincul", "cesante"],
        "corporativo": ["vendió", "compró", "dueño", "accionista", "ceo", "holding", "empresario"],
        "directiva": ["directiv", "gerente", "cfo", "presidente"],
        "tv": ["canal", "televis", "streaming", "pantalla"],
        "marcas": ["marca", "registro", "propiedad intelectual", "hagov"],
        "conflicto": ["conflicto", "golpe", "guerra", "crisis", "denunci"],
        "justicia": ["legal", "abogad", "juicio", "demanda", "cláusula"],
    }
    
    detected = []
    for topic_key, keywords in TOPICS.items():
        if any(kw in all_lower for kw in keywords):
            detected.append(topic_key)
    
    # ── Lead ──
    topic_map = {
        "despidos": "despidos masivos",
        "corporativo": "movimientos corporativos",
        "directiva": "cambios en la directiva",
        "tv": "llegada a la TV",
        "marcas": "registro de marcas",
        "conflicto": "un conflicto interno",
        "justicia": "batalla legal",
    }
    temas_str = ", ".join(topic_map.get(t, t) for t in detected[:4])
    if not temas_str:
        temas_str = "una historia que involucra múltiples aristas"
    
    lead = (
        f"**{handle.upper()} DESTAPÓ: {temas_str.upper()}**\n\n"
        f"*Un hilo de {n} tweets que conecta los puntos de una historia "
        f"que involucra {temas_str}. Esto es lo que se sabe.*\n\n"
        f"Lo que empezó como un hilo en X terminó revelando una trama "
        f"que conecta múltiples aristas. "
    )
    
    lines = [lead, "—", ""]
    
    # ── Indexar enrichments (reusar lógica de build_cronica) ──
    enrichment_by_url: dict[str, dict] = {}
    for res in (linked_results or []):
        url_key = res.get("url", "").rstrip("/").split("?")[0]
        if not url_key:
            continue
        if res.get("transcription"):
            enrichment_by_url[url_key] = {
                "type": "transcription",
                "text": res["transcription"],
                "author": res.get("author", "?"),
            }
        elif res.get("text"):
            enrichment_by_url[url_key] = {
                "type": "linked",
                "text": res["text"],
                "author": res.get("author", "?"),
            }
    
    trans_by_author: dict[str, str] = {}
    linked_by_author: dict[str, str] = {}
    for res in (linked_results or []):
        author = res.get("author", "")
        if not author:
            continue
        if res.get("transcription") and author not in trans_by_author:
            trans_by_author[author] = res["transcription"]
        if res.get("text") and author not in linked_by_author:
            linked_by_author[author] = res["text"]
    
    processed_urls: set[str] = set()
    
    # ── Cuerpo: tweets del thread como narrativa ──
    # Tomamos el texto limpio de cada tweet, sin URLs, formateado como párrafos
    for i, tw in enumerate(thread):
        text = tw.get("text", "")
        if not text.strip():
            continue
        text_clean = _URL_REGEX.sub('', text).strip()
        if not text_clean:
            continue
        
        # Detectar URLs para enrichments
        has_x_url = False
        for x_url in _extract_x_urls(text):
            url_key = x_url.rstrip("/").split("?")[0]
            if url_key in processed_urls:
                continue
            processed_urls.add(url_key)
            
            enrichment = enrichment_by_url.get(url_key)
            if not enrichment:
                m = re.search(r'/(\w+)/status/\d+', x_url)
                if m:
                    author = m.group(1)
                    if author in trans_by_author:
                        enrichment = {"type": "transcription", "text": trans_by_author[author]}
                    elif author in linked_by_author:
                        enrichment = {"type": "linked", "text": linked_by_author[author]}
            
            if enrichment:
                has_x_url = True
                display_author = enrichment.get("author", "?")
                if enrichment["type"] == "transcription":
                    quote = _get_quote_from_transcription(enrichment["text"])
                    if quote:
                        lines.append(text_clean)
                        lines.append("")
                        lines.append(f"*\"{quote}\"* — **@{display_author}**")
                        lines.append("")
                else:
                    quote = _get_quote_from_linked(enrichment["text"])
                    if quote:
                        lines.append(text_clean)
                        lines.append("")
                        lines.append(f"> {quote}")
                        lines.append("")
        
        if not has_x_url and text_clean:
            lines.append(text_clean)
            lines.append("")
    
    # ── Fuentes externas ──
    sources_by_url: dict[str, dict] = {}
    if source_data:
        for s in source_data.get("sources", []):
            url = s.get("url", "")
            if url:
                sources_by_url[url] = s
    
    if sources_by_url:
        lines.append("—")
        lines.append("")
        lines.append("**📎 Fuentes**")
        lines.append("")
        for s_url, s in sources_by_url.items():
            title = s.get("title", "").strip() or s_url
            summary = (s.get("summary") or "")[:200]
            lines.append(f"• **{title}**")
            if summary:
                lines.append(f"  {summary}")
            lines.append("")
    
    # ── Footer ──
    lines.append("—")
    lines.append("")
    lines.append("📢 INFORMATIVORAW")
    lines.append("Información cruda para gente cocida")
    lines.append("")
    lines.append("🔗 Telegram: t.me/INFORMATIVORAW")
    lines.append("📱 WhatsApp: https://chat.whatsapp.com/INFORMATIVORAW")
    lines.append("")
    lines.append("Reproduzca esta información, compártala, reenvíela, "
                 "póngala a circular por todos los medios a su alcance.")
    lines.append("Nueve de cada diez están esperando este informativo.")
    lines.append("El terror se basa en la incomunicación. Rompa el aislamiento.")
    
    return _particionar_texto(lines)


# ═══════════════════════════════════════════════════════════════════
#  ENVÍO A TELEGRAM
# ═══════════════════════════════════════════════════════════════════

def _load_chat_id() -> str | None:
    """Intenta cargar chat_id: env var TELEGRAM_CHAT_ID → chat_id.txt."""
    cid = os.environ.get("TELEGRAM_CHAT_ID")
    if cid:
        return cid
    if os.path.exists(TELEGRAM_CHAT_FILE):
        return open(TELEGRAM_CHAT_FILE).read().strip()
    return None


def send_telegram(text: str) -> bool:
    """Envía texto a Telegram, partiendo si es necesario."""
    token = os.environ.get("TELEGRAM_TOKEN") or ""
    if not token:
        logger.error("TELEGRAM_TOKEN no configurado")
        return False
    chat_id = _load_chat_id()
    if not chat_id:
        logger.error("No hay chat_id: ni TELEGRAM_CHAT_ID env ni chat_id.txt")
        return False
    api_url = f"https://api.telegram.org/bot{token}/sendMessage"

    # Partir el texto en mensajes
    if "---PARTE---" in text:
        parts = text.split("---PARTE---")
    else:
        parts = [text]

    ctx = ssl.create_default_context()
    success = True

    for i, part in enumerate(parts):
        part = part.strip()
        if not part:
            continue
        payload = json.dumps({
            "chat_id": chat_id,
            "text": part,
            "parse_mode": "Markdown",
            "disable_web_page_preview": False,
        }).encode("utf-8")
        try:
            req = urllib.request.Request(
                api_url, data=payload,
                headers={"Content-Type": "application/json"}
            )
            with urllib.request.urlopen(req, timeout=30, context=ctx) as resp:
                resp_data = json.loads(resp.read().decode("utf-8"))
                if resp_data.get("ok"):
                    logger.info("Parte %d/%d enviada", i + 1, len(parts))
                else:
                    logger.error("Error Telegram: %s", resp_data)
                    success = False
        except Exception as e:
            logger.error("Error envío parte %d: %s", i + 1, e)
            success = False

    return success


# ═══════════════════════════════════════════════════════════════════
#  CLI
# ═══════════════════════════════════════════════════════════════════

def main():
    import argparse
    parser = argparse.ArgumentParser(
        description="Genera formato 'Me Enteré por Twitter' para Telegram"
    )
    parser.add_argument("url", nargs="+", help="URL(s) del tweet/hilo")
    parser.add_argument("--output", "-o", help="Guardar en archivo")
    parser.add_argument("--send", action="store_true",
                        help="Enviar a Telegram (requiere TELEGRAM_TOKEN env y chat_id.txt)")
    parser.add_argument("--no-media", action="store_true",
                        help="No procesar imágenes ni videos (OCR/whisper)")
    parser.add_argument("--no-sources", action="store_true",
                        help="No fetchear fuentes externas")
    parser.add_argument("--show-media", action="store_true",
                        help="Mostrar textos OCR y transcripciones en stderr")
    parser.add_argument("--formato", choices=["cronica", "informe", "narrativo"],
                        default="cronica",
                        help="Formato de salida: cronica (hilo comentado), informe (secciones) o narrativo (articulo)")
    parser.add_argument("--raw", action="store_true",
                        help="Output raw structured data (tweets, OCR, fuentes, transcriptions) instead of formatted article. Usar cuando el LLM va a redactar el articulo.")
    args = parser.parse_args()

    all_thread: list[dict] = []

    for url in args.url:
        tweet_id = extract_tweet_id(url)
        if not tweet_id:
            logger.warning("No se pudo extraer ID: %s", url)
            continue

        logger.info("Investigando: %s", url)
        thread = get_thread(tweet_id)
        if not thread:
            logger.warning("No se pudo obtener el tweet")
            continue

        logger.info("%d tweets en el hilo", len(thread))
        all_thread.extend(thread)

    if not all_thread:
        logger.warning("No se pudo investigar ninguna URL")
        sys.exit(1)

    # ── Procesar multimedia (OCR + transcripciones) ────────────────
    ocr_map: dict[str, str] = {}
    transcriptions: list[str] = []
    
    if not args.no_media:
        # Imágenes
        all_images = []
        for tw in all_thread:
            for img in tw.get("images", []):
                if img not in all_images:
                    all_images.append(img)
        
        if all_images:
            logger.info("Procesando %d imágenes (OCR)...", len(all_images))
            for img_url in all_images:
                local = download_image(img_url)
                if local:
                    texto = ocr(local)
                    if texto:
                        ocr_map[img_url] = texto
                        if args.show_media:
                            logger.info("OCR (%s): %s...", img_url[-40:], texto[:200])
                    try:
                        os.remove(local)
                        os.rmdir(os.path.dirname(local))
                    except OSError:
                        pass
            logger.info("%d textos extraídos de imágenes", len(ocr_map))
        
        # Videos
        videos_count = sum(1 for tw in all_thread if tw.get("videos"))
        if videos_count:
            logger.info("Procesando %d video(s) (whisper)...", videos_count)
            for i, tw in enumerate(all_thread):
                for v in tw.get("videos", []):
                    v_url = v.get("url", "")
                    if v_url:
                        from media import process_video  # lazy: whisper pesado
                        txt = process_video(v_url)
                        if txt:
                            transcriptions.append(f"[Transcripción video tweet {i}]\n{txt}")
                            if args.show_media:
                                logger.info("Transcripción: %s...", txt[:200])
            logger.info("%d transcripciones", len(transcriptions))

    # ── Tweets linkeados (de otros usuarios) ─────────────────────────
    # Siempre se procesan (solo son llamadas a API + posible whisper si hay video)
    linked_texts: list[str] = []
    
    # Extraer URLs de X/Twitter de todos los tweets
    all_thread_text = " ".join(tw.get("text", "") for tw in all_thread)
    x_urls = set()
    for m in re.finditer(r'https?://(x\.com|twitter\.com)/\w+/status/\d+', all_thread_text):
        url = m.group(0).rstrip(".,;")
        # No procesar URLs que son parte del hilo original
        is_thread_url = any(url.rstrip("/") == tw["url"].rstrip("/") for tw in all_thread)
        if not is_thread_url:
            x_urls.add(url)
    
    all_linked_results: list[dict] = []
    if x_urls:
        logger.info("Procesando %d tweet(s) linkeado(s) (de otros usuarios)...", len(x_urls))
        linked_results = process_linked_tweets(list(x_urls))
        all_linked_results = linked_results.get("results", [])
        
        for res in all_linked_results:
            if res["text"]:
                linked_texts.append(f"[@{res['author']}] {res['text']}")
            if res["transcription"]:
                transcriptions.append(
                    f"[Transcripción @{res['author']}]\n{res['transcription']}"
                )
                if args.show_media:
                    logger.info("Transcripción: %s...", res['transcription'][:200])
        
        if linked_results["transcriptions"]:
            logger.info("%d transcripción(es) de tweets linkeados", len(linked_results["transcriptions"]))

    # ── Fuentes externas ────────────────────────────────────────────
    source_data = None
    if not args.no_sources:
        logger.info("Buscando fuentes externas en el hilo...")
        
        # Texto combinado para extraer URLs
        all_text_for_urls = " ".join(tw.get("text", "") for tw in all_thread)
        if ocr_map:
            all_text_for_urls += " " + " ".join(ocr_map.values())
        if transcriptions:
            all_text_for_urls += " " + " ".join(transcriptions)
        
        source_data = process_sources(
            thread_text=" ".join(tw.get("text", "") for tw in all_thread),
            ocr_text=" ".join(ocr_map.values()) if ocr_map else "",
            transcriptions=" ".join(transcriptions) if transcriptions else "",
        )
        
        n_useful = len(source_data.get("sources", []))
        n_skipped = len(source_data.get("skipped", []))
        logger.info("%d fuente(s) útiles, %d descartada(s)", n_useful, n_skipped)

    # ── Generar informe ────────────────────────────────────────────
    formato = getattr(args, 'formato', 'cronica')

    if getattr(args, 'raw', False):
        # ── Raw dump para que el LLM redacte ─────────────────────────
        import json as _json
        print("=== RAW DATA ===")
        print(f"TWEETS: {len(all_thread)}")
        for i, tw in enumerate(all_thread):
            print(f"\n--- TWEET {i+1} ---")
            print(f"ID: {tw.get('id','')}")
            print(f"Autor: {tw.get('author',{}).get('screen_name','')}")
            print(f"Texto: {tw.get('text','')}")
            if tw.get('media'):
                print(f"Media: {_json.dumps(tw['media'], ensure_ascii=False)}")
        if ocr_map:
            print("\n=== OCR ===")
            for fname, txt in ocr_map.items():
                print(f"\n--- {fname} ---")
                print(txt[:500])
        if transcriptions:
            print("\n=== TRANSCRIPCIONES ===")
            for t in transcriptions:
                print(f"\n--- Transcripción ---")
                print(t[:500])
        if all_linked_results:
            print("\n=== LINKED TWEETS ===")
            for lr in all_linked_results:
                print(f"\n--- @{lr.get('display_author','')}: {lr.get('url','')} ---")
                print(f"Texto: {lr.get('text','')[:300]}")
                if lr.get('transcription'):
                    print(f"Transcripcion: {lr['transcription'][:300]}")
        if source_data.get('sources'):
            print("\n=== FUENTES ===")
            for s in source_data['sources']:
                print(f"\n--- {s.get('url','')} ---")
                print(f"Titulo: {s.get('title','')}")
                print(f"Relevancia: {s.get('relevance_score','')}")
                print(f"Contenido: {s.get('content','')[:500]}")
        print("\n=== END RAW DATA ===")
        return

    if formato == 'informe':
        logger.info("Generando formato 'Me Enteré por Twitter'...")
        informe = build_informe(
            thread=all_thread,
            ocr_map=ocr_map,
            source_data=source_data,
            transcriptions=transcriptions,
            linked_texts=linked_texts,
        )
    elif formato == 'narrativo':
        logger.info("Generando artículo narrativo...")
        informe = build_narrativo(
            thread=all_thread,
            ocr_map=ocr_map,
            source_data=source_data,
            transcriptions=transcriptions,
            linked_texts=linked_texts,
            linked_results=all_linked_results,
        )
    else:
        logger.info("Generando 'Hilo Comentado'...")
        informe = build_cronica(
            thread=all_thread,
            ocr_map=ocr_map,
            source_data=source_data,
            transcriptions=transcriptions,
            linked_texts=linked_texts,
            linked_results=all_linked_results,
        )

    # ── Output ──────────────────────────────────────────────────────
    if args.output:
        with open(args.output, "w", encoding="utf-8") as f:
            f.write(informe)
        logger.info("Guardado: %s", args.output)
    else:
        print("\n" + "=" * 60)
        print(informe)

    if args.send:
        logger.info("Enviando a Telegram...")
        if send_telegram(informe):
            logger.info("Enviado")
        else:
            logger.error("Error en el envío")
            sys.exit(1)


if __name__ == "__main__":
    main()
