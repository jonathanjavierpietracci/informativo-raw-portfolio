#!/usr/bin/env python3
"""Helper para /pasquin y /disponibles: filtra, clasifica y estructura artículos.

Usage:
  python3 pasquin_data.py --limit 15                         # Últimas 15
  python3 pasquin_data.py --ids 4509,4507                    # IDs específicos
  python3 pasquin_data.py --limit 15 --json                  # JSON para agente
  python3 pasquin_data.py --limit 15 --enrich                # + enriquecer previews
  python3 pasquin_data.py --limit 15 --section-names generic # LOCALES en vez de ZONA OESTE
"""

import argparse
import json
import os
import re
import sqlite3
import sys
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "publisher"))

from config import DB_PATH, SOURCES, USER_AGENT
from storage.sqlite_store import SqliteStore
from filter_engine import (
    es_farandula, es_lifestyle, es_soft_news, es_publinota, es_clickbait,
    es_deporte_importante, es_geopolitica,
    es_femicidio, tiene_cobertura_suficiente,
    cobertura_multifuente,
    es_evento_cultural_relevante, es_junk_title, es_horoscopo, es_clima_forecast,
    es_posible_ia, es_propaganda,
    update_source_confidence,
    _extraer_terminos_clave, DEPORTE_ARG_PATTERNS,
    tier_de_fuente, max_por_fuente,
    grupo_economico, max_por_grupo,
    TIER_CABLES, TIER_CABLES_ES, TIER_CABLES_EN,
    TIER_COMUNITARIAS, TIER_ZO, TIER_MAINSTREAM,
    TIER_INFOBAE, TIER_SECUNDARIAS, TIER_FACTCHECK,
    NON_ARGENTINE_SOURCES,
    SQL_URL_EXCLUDE, MIN_PREVIEW_LEN,
    JUNK_LIST_PATTERN,
    detectar_blindspots,
)

# ── Constantes ──────────────────────────────────────────────────────────────

FUENTES_LOCALES = TIER_ZO | TIER_COMUNITARIAS

ZONA_OESTE_SOURCES = TIER_ZO

NON_ARGENTINE_SOURCES = NON_ARGENTINE_SOURCES  # from filter_engine

WEEKDAYS_ES = [
    "lunes", "martes", "miercoles", "jueves", "viernes", "sabado", "domingo",
]
MONTHS_ES = [
    "", "enero", "febrero", "marzo", "abril", "mayo", "junio",
    "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre",
]

# CLIMA se obtiene del SMN via clima_smn.py, no de noticias.
# Los artículos meteorológicos que sean noticia (ej. "alerta en Córdoba")
# se clasifican como NACIONALES o GENERAL según contexto.

RELIGION_PATTERNS = re.compile(
    r"(beatificación|vaticano|"
    r"pontífice|arzobispo|cardenal|basílica|"
    r"iglesia\s+católica|santoral|"
    r"león\s+1[4x]|papa\s+león|"
    r"\bpapa\b(?!\s+león))",
    re.I,
)

ZONA_OESTE_PARTIDOS = {
    "Moron", "Ituzaingo", "Merlo", "Hurlingham", "Castelar", "Haedo",
    "Villa Tesei", "Libertad", "El Palomar", "Ramos Mejia", "San Justo",
    "La Tablada", "Lomas del Mirador", "Villa Luzuriaga", "Rafael Castillo",
    "Gonzalez Catan", "Isidro Casanova", "Ciudad Evita", "Tapiales",
    "Aldo Bonzi",
}

PAISES_RELEVANTES = re.compile(
    r"(argentina|brasil|chile|uruguay|per[úu]|bolivia|paraguay|"
    r"venezuela|colombia|ecuador|m[ée]xico|cuba|"
    r"eeuu|estados unidos|united states|\busa\b|"
    r"rusia|russia|ucrania|ukraine|china|"
    r"\biran\b|israel|palestina|\bgaza\b|"
    r"europa|europe|uni[óo]n europea|european union|otan|\bnato\b|"
    r"latinoam[ée]rica|am[ée]rica latina|latin america|"
    r"\bonu\b|united nations|\bfmi\b|banco mundial|world bank)",
    re.I,
)

ZONA_OESTE_KEYWORDS = re.compile(
    r"(mor[óo]n|ituzaing[óo]|merlo|hurlingham|"
    r"castelar|haedo|villa sarmiento|el palomar|"
    r"villa tesei|william c\. morris|libertad|"
    r"ramos mej[ií]a|san justo|la tablada|"
    r"lomas del mirador|villa luzuriaga|"
    r"rafael castillo|gonz[áa]lez cat[áa]n|"
    r"isidro casanova|ciudad evita|tapiales|aldo bonzi|"
    r"moreno|paso del rey|la reja|"
    r"tres de febrero|caseros|ciudadela|"
    r"general rodr[ií]guez|marcos paz|"
    r"pontevedra|san antonio de padua|"
    r"zona oeste|conurbano oeste)",
    re.I,
)

PROVINCIAL_AMBA_KEYWORDS = re.compile(
    r"(provincia de buenos aires|gobierno bonaerense|"
    r"\bkicillof\b|amba|conurbano|"
    r"la plata|ruta provincial|"
    r"colectivo|tren\b(?!\s+de\s+aragua)|subte|"
    r"general paz|riccheri|panamericana|"
    r"au7|avenida|transporte público|"
    r"administraci[óo]n general de puertos|"
    r"ceamse|absa|aysa|"
    r"\bprovincia\b(?!\s+unidos)|provincial|bonaerense)",
    re.I,
)

CIENCIA_DUDOSA_PATTERNS = re.compile(
    r"(spacex|nasa|bitcoin|cripto|blockchain|"
    r"inteligencia\s+artificial.*\b(nueva|revolucion|increíble|inesperado)\b)",
    re.I,
)

from publisher.formatear_utils import SECTION_ORDER, SECTION_EMOJIS

SECTION_NAMES_MAP = {
    "specific": {
        "NACIONALES": "NACIONALES",
        "PROVINCIAL_AMBA": "PROVINCIAL / AMBA",
        "INTERNACIONALES": "INTERNACIONALES",
        "ZONA OESTE": "ZONA OESTE",
        "DEPORTES": "DEPORTES",
        "VERIFICACION": "VERIFICACION",
        "GENERAL": "GENERAL",
    },
    "generic": {
        "NACIONALES": "NACIONALES",
        "PROVINCIAL_AMBA": "PROVINCIAL",
        "INTERNACIONALES": "INTERNACIONALES",
        "ZONA OESTE": "LOCALES",
        "DEPORTES": "DEPORTES",
        "VERIFICACION": "VERIFICACION",
        "GENERAL": "GENERAL",
    },
}

# ── Funciones de filtrado y clasificación ───────────────────────────────────

def formato_fecha_es(dt: datetime) -> str:
    wd = WEEKDAYS_ES[dt.weekday()]
    return f"{wd}, {dt.day} de {MONTHS_ES[dt.month]} de {dt.year}"


def _texto_articulo(articulo: dict) -> str:
    t = (articulo.get("title") or "").strip()
    p = (articulo.get("preview") or "").strip()
    return f"{t} {p}"


def es_religion(articulo: dict) -> bool:
    return bool(RELIGION_PATTERNS.search(_texto_articulo(articulo)))


def es_ciencia_dudosa(articulo: dict) -> bool:
    if not CIENCIA_DUDOSA_PATTERNS.search(_texto_articulo(articulo)):
        return False
    source = articulo.get("source", "").upper()
    if source in TIER_CABLES or source in TIER_MAINSTREAM:
        return False
    if source in TIER_COMUNITARIAS:
        return False
    return True


def _cruzar_con_factchecks(articulo: dict) -> list[dict]:
    """Busca fact-checks de Chequeado que matcheen con este artículo.
    Requiere al menos 2 keywords coincidentes para reducir falsos positivos."""
    terminos = _extraer_terminos_clave(articulo.get("title", ""))
    if len(terminos) < 2:
        return []

    try:
        with sqlite3.connect(DB_PATH) as conn:
            conn.row_factory = sqlite3.Row
            # CASE WHEN suma explícitamente 1 por cada término que matchea
            casos = " + ".join(
                "(CASE WHEN title LIKE ? OR claim LIKE ? THEN 1 ELSE 0 END)"
                for _ in terminos
            )
            params = []
            for t in terminos:
                params.extend([f"%{t}%", f"%{t}%"])
            cur = conn.execute(
                f"SELECT * FROM factchecks WHERE ({casos}) >= 2 ORDER BY scraped_at DESC LIMIT 3",
                params,
            )
            return [dict(row) for row in cur.fetchall()]
    except Exception:
        return []


def es_articulo_valido(articulo: dict, check_femicidio: bool = True) -> bool:
    titulo = (articulo.get("title") or "").strip()
    preview = (articulo.get("preview") or "").strip()
    source = articulo.get("source", "").upper()

    # ── Filtros de título ──
    if es_junk_title(articulo):
        return False

    # ── Filtro de astrología/horóscopo (issue #5) ──
    if es_horoscopo(articulo):
        return False

    # ── Filtro de pronóstico del clima (issue #6) ──
    if es_clima_forecast(articulo):
        return False

    if not preview and JUNK_LIST_PATTERN.search(titulo):
        return False

    # ── Filtro de idioma: solo español (excepto cables internacionales) ──
    if source not in ZONA_OESTE_SOURCES and source not in TIER_FACTCHECK \
       and source not in TIER_CABLES_ES:
        texto = f"{titulo} {preview}"
        if not re.search(
            r"[ñáéíóúü¿¡]|"
            r"\b(?:del|los|las|con|para|por|que|como|pero|"
            r"más|sin|entre|sobre|tras|durante|mediante|"
            r"gobierno|presidente|ministr[oa]|aumento|jubilad[oa]|"
            r"argentina|argentino|naci[óo]n|pa[ií]s|buenos\s+aires|"
            r"\w+ción\b|\w+dad\b|\w+miento\b|\w+mente\b)",
            texto, re.I):
            return False

    # ── Filtro de relevancia para fuentes internacionales ──
    if source in (TIER_CABLES - {"NA"}) | TIER_SECUNDARIAS:
        texto = f"{titulo} {preview}"
        if not PAISES_RELEVANTES.search(texto) and not es_geopolitica(articulo):
            return False

    # ── Filtro Europa Press: solo política/conflicto ──
    if source == "EUROPAPRESS":
        cls = _parse_classification(articulo)
        categoria = (cls.get("topic", {}).get("categoria") or "").lower()
        if not any(k in categoria for k in ["politica", "geopolitica", "conflicto"]):
            # Fallback por contenido si no hay clasificación IPTC
            if not PAISES_RELEVANTES.search(texto) and not es_geopolitica(articulo):
                return False

    # ── Lifestyle (cocina, belleza, bienestar) — excepto ZO ──
    if source not in TIER_ZO and es_lifestyle(articulo):
        return False

    # ── Soft news / interés humano blando (actos escolares, egresados) ──
    if es_soft_news(articulo):
        return False

    # ── Publi-notas ──
    if es_publinota(articulo):
        return False

    # ── Clickbait / noticias de servicio ──
    if es_clickbait(articulo) and source not in TIER_CABLES \
       and source not in TIER_MAINSTREAM:
        return False

    # ── Farándula ──
    if es_farandula(articulo):
        return False

    # ── Religión / vaticano ──
    if es_religion(articulo) and source not in TIER_CABLES \
       and source not in TIER_MAINSTREAM:
        return False

    # ── Ciencia dudosa (fuente única no agencia) ──
    if es_ciencia_dudosa(articulo):
        return False

    # ── Detección de IA: descarte automático si ≥ 0.6 (excepto ZO) ──
    if source not in TIER_ZO:
        ia_score = es_posible_ia(articulo)
        if ia_score >= 0.6:
            return False
        if ia_score >= 0.3:
            articulo["_posible_ia"] = ia_score

    # ── Detección de propaganda: marca, no descarta ──
    tecnicas = es_propaganda(articulo)
    if tecnicas:
        articulo["_propaganda"] = tecnicas

    # ── Chequeado cross-reference ──
    factchecks = _cruzar_con_factchecks(articulo)
    for fc in factchecks:
        verdict = (fc.get("verdict") or "").lower()
        if verdict in ("falso", "insostenible"):
            articulo["_desmentido"] = fc
            break
        articulo["_chequeado_ref"] = fc

    # ── Cobertura multi-fuente (fuentes de baja confianza) ──
    pasa_cobertura, fuentes_extra = cobertura_multifuente(articulo)
    if not pasa_cobertura:
        return False
    if fuentes_extra:
        articulo["_cobertura_extra"] = fuentes_extra

    # ── Femicidio: solo pasa si cobertura suficiente (≥4 medios) ──
    if es_femicidio(articulo) and check_femicidio:
        if not tiene_cobertura_suficiente(articulo, min_medios=4):
            return False
        articulo["_femicidio"] = True

    # ── Eventos culturales: solo artistas relevantes (excepto ZO) ──
    if source not in TIER_ZO:
        categoria = (articulo.get("category") or "").lower()
        texto = _texto_articulo(articulo)
        es_cultural = any(k in texto for k in [
            "concierto", "show", "recital", "festival", "toca", "banda",
            "música", "artista", "cantante",
        ])
        if es_cultural and not es_evento_cultural_relevante(articulo):
            return False

    # ── Deportes: solo si hay importancia argentina (excepto ZO) ──
    if source not in TIER_ZO and ("deporte" in categoria
       or any(k in texto for k in [
            "fútbol", "deporte", "partido", "campeón", "gol",
        ])
       or DEPORTE_ARG_PATTERNS.search(texto)):
        if not es_deporte_importante(articulo):
            return False
        articulo["_deporte"] = True

    # ── Preview mínimo (excepto FACTCHECK, cables, mainstream, ZO y comunitarias) ──
    if source not in TIER_FACTCHECK \
       and source not in TIER_CABLES \
       and source not in TIER_MAINSTREAM and source not in TIER_ZO \
       and source not in TIER_COMUNITARIAS:
         if len(preview) < MIN_PREVIEW_LEN:
             return False

    # ── Preview ínfimo incluso tras enrich: artículo sin sustancia ──
    if len(preview) < 30 and source not in TIER_CABLES \
       and source not in TIER_MAINSTREAM and source not in TIER_ZO \
       and source not in TIER_COMUNITARIAS \
       and source not in TIER_FACTCHECK:
         return False

    return True


def _parse_classification(articulo: dict) -> dict:
    raw = articulo.get("classification", "{}")
    if isinstance(raw, dict):
        return raw
    if not raw or raw.strip() == "{}":
        return {}
    try:
        return json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return {}


def clasificar_articulo(articulo: dict) -> str:
    source = articulo.get("source", "").upper()
    texto = _texto_articulo(articulo)

    # ── 1. Flags de contenido directo (universales) ──
    if articulo.get("_deporte"):
        return "DEPORTES"

    if source in TIER_FACTCHECK:
        return "VERIFICACION"

    # ── 2. Contenido: clasificar por texto, no por fuente ──

    if source in ZONA_OESTE_SOURCES and ZONA_OESTE_KEYWORDS.search(texto):
        return "ZONA OESTE"

    # 2b. Nacional: menciones a entidades argentinas específicas
    if re.search(r"(argentina|argentino|gobierno nacional|casa rosada|"
                 r"congreso de la naci[óo]n|presupuesto nacional|"
                 r"ley de bases|dnu\b|banco central|"
                 r"indec\b|paro nacional|"
                 r"presidente\s+argentino|presidente\s+de\s+argentina|"
                 r"inflaci[óo]n|d[óo]lar|tipo de cambio)", texto, re.I):
        return "NACIONALES"

    # 2d. Internacional (incluye geopolítica)
    if PAISES_RELEVANTES.search(texto) or es_geopolitica(articulo):
        return "INTERNACIONALES"

    # 2c. Provincial / AMBA
    if PROVINCIAL_AMBA_KEYWORDS.search(texto):
        return "PROVINCIAL_AMBA"

    # ── 3. Clasificación por IPTC / geodatos (fallback) ──
    cls = _parse_classification(articulo)
    categoria = (cls.get("topic", {}).get("categoria") or "").lower()

    if "geopolítica" in categoria and es_geopolitica(articulo):
        return "INTERNACIONALES"

    geo = cls.get("geo", {})
    partido = (geo.get("partido") or geo.get("localidad") or "").strip()

    if partido in ZONA_OESTE_PARTIDOS:
        return "ZONA OESTE"

    # ── 4. Fallback por fuente (solo si el contenido no clasificó) ──
    if source in ZONA_OESTE_SOURCES:
        if ZONA_OESTE_KEYWORDS.search(texto):
            return "ZONA OESTE"
        # Fuente ZO sin contenido ZO → PROVINCIAL_AMBA
        if PROVINCIAL_AMBA_KEYWORDS.search(texto):
            return "PROVINCIAL_AMBA"

    if source == "NA":
        return "NACIONALES"

    if source in TIER_CABLES:
        return "INTERNACIONALES"

    if source in NON_ARGENTINE_SOURCES:
        return "INTERNACIONALES"

    if source in SOURCES:
        return "NACIONALES"

    return "GENERAL"


# ── Enriquecimiento de previews ────────────────────────────────────────────

def enrich_articles_previews(articles: list[dict], timeout: int = 15) -> list[dict]:
    """Corre preview_enricher.py en artículos con preview < 100 caracteres."""
    needs_enrich = [
        a for a in articles
        if not (a.get("preview") or "").strip()
        or len((a.get("preview") or "").strip()) < 100
    ]
    if not needs_enrich:
        return articles

    ids_to_enrich = [a["id"] for a in needs_enrich]

    try:
        import preview_enricher
        preview_enricher.DB_PATH = DB_PATH
        enriched = preview_enricher.enrich_articles(ids_to_enrich, timeout=timeout)
    except Exception as e:
        print(f"  ⚠ Enrichment falló: {e}", file=sys.stderr)
        return articles

    enriched_map = {aid: text for aid, text in enriched.items()}
    ok = 0
    fail = 0
    for a in articles:
        aid = a["id"]
        if aid in enriched_map and enriched_map[aid]:
            a["preview"] = enriched_map[aid]
            ok += 1
        elif aid in enriched_map:
            fail += 1

    if needs_enrich:
        print(f"  ℹ Enrich: {ok}/{len(ids_to_enrich)} ok, {fail} fallaron", file=sys.stderr)
        if fail > 0:
            fallaron = [f"ID {a['id']} ({a.get('source','?')})" for a in needs_enrich
                        if enriched_map.get(a['id'], "") == ""]
            if fallaron:
                print(f"     Sin preview: {', '.join(fallaron)}", file=sys.stderr)

    return articles


# ── Dry-run / Expand / Review ──────────────────────────────────────────

SECCION_NOMBRES = {
    "NACIONALES": "NACIONALES",
    "PROVINCIAL_AMBA": "PROVINCIAL / AMBA",
    "INTERNACIONALES": "INTERNACIONALES",
    "ZONA OESTE": "ZONA OESTE",
    "DEPORTES": "DEPORTES",
    "VERIFICACION": "VERIFICACION",
    "GENERAL": "GENERAL",
}


def _do_expand(aid: int):
    """Muestra detalle completo de un artículo: DB + fetch URL para el body."""
    arts = fetch_articles_by_ids([aid])
    if not arts:
        print(f"❌ Artículo ID {aid} no encontrado.", file=sys.stderr)
        sys.exit(1)
    a = arts[0]
    sec = clasificar_articulo(a)
    cls = _parse_classification(a)
    categoria = cls.get("topic", {}).get("categoria", "")
    subcategoria = cls.get("topic", {}).get("subcategoria", "")

    print(f"{'─' * 56}")
    print(f"📖 EXPANDIR — Artículo ID {aid}")
    print(f"{'─' * 56}")
    print(f"  ID:       {a['id']}")
    print(f"  Fuente:   {a.get('source', '?')}")
    print(f"  Fecha:    {a.get('published_at') or a.get('scraped_at', '?')}")
    print(f"  URL:      {a.get('url', '?')}")
    print(f"  IPTC:     {categoria}{' > ' + subcategoria if subcategoria else ''}")
    print(f"  Sección:  {SECTION_EMOJIS.get(sec, '')} {sec}")
    print(f"  Título:   {a.get('title', '').strip()}")
    preview = (a.get("preview") or "").strip()
    if preview:
        print(f"{'─' * 56}")
        print(f"  COPETE:")
        print(f"  {preview}")
    print(f"{'─' * 56}")
    print(f"  CUERPO COMPLETO (fetch desde URL):")

    try:
        headers = {
            "User-Agent": USER_AGENT
        }
        resp = requests.get(a["url"], headers=headers, timeout=15)
        resp.raise_for_status()
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(resp.text, "html.parser")
        for tag in soup(["script", "style", "nav", "footer", "header", "aside"]):
            tag.decompose()
        body = soup.find("article") or soup.find("main") or soup.find("body")
        if body:
            textos = body.get_text(separator="\n", strip=True)
        else:
            textos = soup.get_text(separator="\n", strip=True)
        lineas = [l.strip() for l in textos.split("\n") if l.strip()]
        print(f"  {lineas[0][:200]}" if lineas else "  (sin contenido)")
        if len(lineas) > 1:
            print(f"  {lineas[1][:200]}" if len(lineas) > 1 else "")
        if len(lineas) > 2:
            print(f"  {lineas[2][:200]}" if len(lineas) > 2 else "")
        if len(lineas) > 3:
            print(f"  … ({len(lineas)} líneas totales)")
    except Exception as e:
        print(f"  ⚠ No se pudo obtener el cuerpo: {e}")

    print(f"{'─' * 56}")


def _do_dry_run(articles: list[dict], raw_count: int):
    """Muestra lista de candidatos agrupada por sección."""
    agrupados: dict[str, list[dict]] = {}
    for a in articles:
        sec = clasificar_articulo(a)
        agrupados.setdefault(sec, []).append(a)

    total_filtrados = len(articles)
    print(f"{'─' * 50}")
    print(f"📋 DRY RUN — {total_filtrados} artículos candidatos (de {raw_count} raw)")
    print(f"{'─' * 50}")

    for sec in SECTION_ORDER:
        if sec not in agrupados:
            continue
        arts = agrupados[sec]
        emoji = SECTION_EMOJIS.get(sec, "")
        nombre = SECCION_NOMBRES.get(sec, sec)
        print(f"\n{emoji} {nombre} ({len(arts)})")
        print(f"{'─' * 40}")
        for a in arts:
            aid = a["id"]
            source = a.get("source", "?")
            cls = _parse_classification(a)
            cat = cls.get("topic", {}).get("categoria", "")
            titulo = (a.get("title") or "").strip()[:95]
            preview = (a.get("preview") or "").strip()
            advertencias = []
            if not preview or len(preview) < 30:
                advertencias.append("⚠ preview_corto")
            print(f"  ID {aid:<5} {source:<12} {cat:<14} {titulo}")
            if preview:
                print(f"        ↓ {preview[:120]}")
            if advertencias:
                print(f"        {' '.join(advertencias)}")
        print()

    print(f"{'─' * 50}")
    ids_str = ",".join(str(a["id"]) for a in articles)
    print(f"📝 Para generar con selección manual:")
    print(f"   python3 pasquin_data.py --ids {ids_str} --enrich | formatear_pasquin.py")
    print(f"\n📝 Para expandir un artículo:")
    print(f"   python3 pasquin_data.py --expand ID")
    print(f"\n📝 Para modo interactivo:")
    print(f"   python3 pasquin_data.py --review --limit {len(articles)}")
    print(f"{'─' * 50}")


def _do_review(articles: list[dict]) -> list[int]:
    """Modo interactivo: pregunta artículo por artículo. Lee de stdin, escribe a stderr."""
    agrupados: dict[str, list[dict]] = {}
    for a in articles:
        sec = clasificar_articulo(a)
        agrupados.setdefault(sec, []).append(a)

    seleccionados: list[int] = []

    print("", file=sys.stderr)
    print("📋 REVISIÓN — Seleccioná los artículos a incluir:", file=sys.stderr)
    print("   [y] sí    [N] no    [q] salir", file=sys.stderr)
    print("", file=sys.stderr)

    for sec in SECTION_ORDER:
        if sec not in agrupados:
            continue
        arts = agrupados[sec]
        emoji = SECTION_EMOJIS.get(sec, "")
        nombre = SECCION_NOMBRES.get(sec, sec)
        print(f"\n{emoji} {nombre} ({len(arts)})", file=sys.stderr)

        for a in arts:
            aid = a["id"]
            source = a.get("source", "?")
            titulo = (a.get("title") or "").strip()[:90]
            preview = (a.get("preview") or "").strip()
            print(f"\n  ID {aid} | {source} | {titulo}", file=sys.stderr)
            if preview:
                print(f"  ↓ {preview[:150]}", file=sys.stderr)
            respuesta = input("  ¿Incluir? [y/N/q] ").strip().lower()
            if respuesta == "q":
                print("  → Revisión cancelada.", file=sys.stderr)
                break
            if respuesta == "y":
                seleccionados.append(aid)
                print("  → ✓ Incluido", file=sys.stderr)
            else:
                print("  → ✗ Omitido", file=sys.stderr)
        else:
            continue
        break

    print(f"\n✓ Seleccionados: {len(seleccionados)} artículos", file=sys.stderr)
    return seleccionados


# ── Acceso a datos ──────────────────────────────────────────────────────────

def fetch_articles_by_ids(ids: list[int]) -> list[dict]:
    placeholders = ",".join("?" * len(ids))
    with sqlite3.connect(DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        cur = conn.execute(
            f"SELECT * FROM articles WHERE id IN ({placeholders}) ORDER BY scraped_at DESC",
            ids,
        )
        return [dict(row) for row in cur.fetchall()]


COMMUNITY_SOURCES = TIER_COMUNITARIAS | TIER_ZO


def _seleccion_diversa(articles: list[dict], cupo: int) -> list[dict]:
    """Selecciona artículos diversiicando por grupo económico.
    
    En vez de round-robin por fuente individual, agrupa por grupo económico
    (Clarín, C5N, Perfil, etc.). Cada grupo tiene un cupo máximo (default 2,
    Infobae 1). Fuentes independientes son su propio grupo.
    
    Args:
        articles: Lista de artículos
        cupo: Máximo total a seleccionar
    Returns:
        Lista con diversidad de grupos
    """
    if cupo <= 0 or not articles:
        return []
    
    # 1. Agrupar por grupo económico
    por_grupo: dict[str, list[dict]] = {}
    for a in articles:
        grp = grupo_economico(a.get("source", "?"))
        por_grupo.setdefault(grp, []).append(a)
    
    # 2. Ordenar artículos dentro de cada grupo por calidad (preview length)
    for grp in por_grupo:
        por_grupo[grp].sort(key=lambda x: len(x.get("preview", "") or ""), reverse=True)
    
    # 3. Ordenar grupos por tier (mejor tier de cualquier fuente del grupo)
    def _mejor_tier(grp: str) -> int:
        srcs = {a.get("source", "?") for a in por_grupo[grp]}
        return min(tier_de_fuente(s) for s in srcs) if srcs else 9
    
    orden = sorted(por_grupo.keys(), key=lambda g: (_mejor_tier(g), g))
    
    # 4. Round-robin por grupo
    llevo: dict[str, int] = {}
    resultado: list[dict] = []
    
    while len(resultado) < cupo:
        hubo_avance = False
        for grp in orden:
            if len(resultado) >= cupo:
                break
            # Usar el primer source del grupo para determinar el límite
            src_ejemplo = por_grupo[grp][0].get("source", "?")
            max_g = max_por_grupo(src_ejemplo)
            if llevo.get(grp, 0) >= max_g:
                continue
            idx = llevo.get(grp, 0)
            if idx < len(por_grupo[grp]):
                resultado.append(por_grupo[grp][idx])
                llevo[grp] = idx + 1
                hubo_avance = True
        if not hubo_avance:
            break
    
    return resultado


def fetch_latest_articles(limit: int, exclude_ids: set[int] | None = None,
                          ref_date: str | None = None,
                          alt_first: bool = False) -> list[dict]:
    """Fetch latest articles, optionally using ref_date como referencia temporal
    (formato YYYY-MM-DD). Si no se pasa ref_date, usa la fecha actual.
    
    Args:
        alt_first: Si True, prioriza fuentes comunitarias/alternativas sobre cables mainstream.
    """
    store = SqliteStore(DB_PATH)
    exclude_set = exclude_ids or set()
    ref_date = ref_date or datetime.now().strftime("%Y-%m-%d")

    def _fetch_pool_for_sources(sources: set, pool_limit: int, days: int = 1) -> list[dict]:
        if not sources:
            return []
        with sqlite3.connect(DB_PATH) as conn:
            conn.row_factory = sqlite3.Row
            placeholders = ",".join("?" for _ in sources)
            query = f"""
                SELECT * FROM articles
                WHERE {SQL_URL_EXCLUDE}
                  AND DATE(scraped_at) >= DATE('{ref_date}', '-{days} day')
                  AND UPPER(source) IN ({placeholders})
                ORDER BY scraped_at DESC
                LIMIT ?
            """
            cur = conn.execute(query, [*sources, pool_limit])
            return [dict(row) for row in cur.fetchall()]

    # Fetch separado por grupo: cada grupo tiene su propio pool
    cables_es_raw = _fetch_pool_for_sources(TIER_CABLES_ES, max(limit, 10))
    mainstream_raw = _fetch_pool_for_sources(TIER_MAINSTREAM, limit * 3)
    cables_en_raw = _fetch_pool_for_sources(TIER_CABLES_EN, max(limit, 10))
    # Locales (ZO + comunitarias) con ventana 48h (publican menos frecuente)
    locales_raw = _fetch_pool_for_sources(FUENTES_LOCALES, limit * 3, days=2)
    factchecks_raw = _fetch_pool_for_sources(TIER_FACTCHECK, limit)
    infobae_raw = _fetch_pool_for_sources(TIER_INFOBAE, limit)
    secundarias_raw = _fetch_pool_for_sources(TIER_SECUNDARIAS, limit)

    if exclude_set:
        def _exclude(arts):
            return [a for a in arts if a["id"] not in exclude_set]
        cables_es_raw = _exclude(cables_es_raw)
        mainstream_raw = _exclude(mainstream_raw)
        cables_en_raw = _exclude(cables_en_raw)
        locales_raw = _exclude(locales_raw)
        factchecks_raw = _exclude(factchecks_raw)
        infobae_raw = _exclude(infobae_raw)
        secundarias_raw = _exclude(secundarias_raw)

    def validar_lista(arts, check_fem=False):
        return [a for a in arts if es_articulo_valido(a, check_femicidio=check_fem)]

    cables_es_v = validar_lista(cables_es_raw)
    mainstream_v = validar_lista(mainstream_raw)
    cables_en_v = validar_lista(cables_en_raw)
    locales_v = validar_lista(locales_raw)
    factchecks_v = validar_lista(factchecks_raw)
    infobae_v = validar_lista(infobae_raw)
    secundarias_v = validar_lista(secundarias_raw)

    result = []
    cupo_total = limit

    if alt_first:
        # ── Modo alternativo: comunitarias primero, después cables, después mainstream ──
        
        # 1. Locales (ZO + comunitarias) — prioridad ABSOLUTA, cupo generoso
        if locales_v:
            cupo_locales = min(8, len(locales_v), cupo_total)
            result.extend(_seleccion_diversa(locales_v, cupo=cupo_locales))
        
        # 2. Cables español (hasta 2)
        if len(result) < cupo_total and cables_es_v:
            cupo_cables_es = min(2, len(cables_es_v), cupo_total - len(result))
            result.extend(_seleccion_diversa(cables_es_v, cupo=cupo_cables_es))
        
        # 3. Mainstream argentino
        if len(result) < cupo_total and mainstream_v:
            cupo_main = min(len(mainstream_v), cupo_total - len(result))
            result.extend(_seleccion_diversa(mainstream_v, cupo=cupo_main))
        
        # 4. Fact-check (hasta 1)
        if len(result) < cupo_total and factchecks_v:
            result.append(factchecks_v[0])
        
        # 5. Cables inglés (hasta 1, solo relleno)
        if len(result) < cupo_total and cables_en_v:
            cupo_en = min(1, len(cables_en_v), cupo_total - len(result))
            result.extend(_seleccion_diversa(cables_en_v, cupo=cupo_en))
    
    else:
        # ── Modo normal: cables → locales → mainstream ──

        # 1. Cables español (prioridad máxima, hasta 3)
        cupo_cables_es = min(3, len(cables_es_v))
        result.extend(_seleccion_diversa(cables_es_v, cupo=cupo_cables_es))

        # 2. Locales (ZO + comunitarias) — prioridad antes que mainstream
        if len(result) < cupo_total and locales_v:
            cupo_locales = min(5, len(locales_v), max(2, cupo_total - len(result)))
            result.extend(_seleccion_diversa(locales_v, cupo=cupo_locales))

        # 3. Mainstream argentino
        cupo_main = min(len(mainstream_v), cupo_total - len(result))
        result.extend(_seleccion_diversa(mainstream_v, cupo=cupo_main))

        # 4. Fact-check (hasta 1)
        if len(result) < cupo_total and factchecks_v:
            result.append(factchecks_v[0])

        # 5. Infobae (máx 1)
        if len(result) < cupo_total and infobae_v:
            result.append(infobae_v[0])

        # 6. Cables inglés (hasta 2, solo relleno — prioridad menor)
        if len(result) < cupo_total and cables_en_v:
            cupo_en = min(2, len(cables_en_v), cupo_total - len(result))
            result.extend(_seleccion_diversa(cables_en_v, cupo=cupo_en))

        # 7. Secundarias (hasta 1)
        if len(result) < cupo_total and secundarias_v:
            cupo_sec = min(1, len(secundarias_v), cupo_total - len(result))
            result.extend(secundarias_v[:cupo_sec])

        # 8. Relleno con mainstream extra
        if len(result) < cupo_total:
            resto = [a for a in mainstream_v if a not in result]
            result.extend(_seleccion_diversa(resto, cupo=cupo_total - len(result)))

    # Clima: buscar uno si no hay
    clima_keywords = ["pronóstico", "pronostico", "smn", "servicio meteorológico", "pronóstico del tiempo", "clima en"]
    tiene_clima = any(
        any(kw in (a.get("title", "") + " " + a.get("preview", "")).lower()
            for kw in clima_keywords)
        for a in result
    )
    if not tiene_clima:
        clima_arts = store.get_articles(limit=300)
        for a in clima_arts:
            texto = (a.get("title", "") + " " + a.get("preview", "")).lower()
            if any(kw in texto for kw in clima_keywords):
                if a not in result:
                    if len(result) >= cupo_total:
                        result.pop()
                    result.append(a)
                break

    result.sort(key=lambda a: a.get("scraped_at", ""), reverse=True)
    return result[:cupo_total]


# ── Marcado de transparencia (tier label) ─────────────────────────────────────

TIER_LABELS = {
    1: "🏛️ Cable",
    2: "✅ Fact-check",
    3: "📢 Comunitaria",
    4: "📰 Mainstream",
    5: "🔹 Infobae",
    6: "🔸 Secundaria",
    9: "📌 General",
}


def get_tier_label(source_key: str) -> str:
    """Devuelve la etiqueta de transparencia para una fuente."""
    tier = tier_de_fuente(source_key)
    return TIER_LABELS.get(tier, "")


# ── Armado de estructura ────────────────────────────────────────────────────

def armar_sections(articles: list[dict], section_mode: str = "generic",
                   section_override: dict[str, str] | None = None) -> dict:
    """Arma secciones, aplicando override si se especifica.
    
    Args:
        articles: Lista de artículos.
        section_mode: Modo de nombres de sección.
        section_override: Dict {id_str: section_name} para forzar sección manual.
            Ej: {"58411": "NACIONALES", "58398": "NACIONALES"}
    """
    sections = {s: [] for s in SECTION_ORDER}
    sections["GENERAL"] = []

    for a in articles:
        aid = str(a["id"])
        if section_override and aid in section_override:
            sec = section_override[aid].upper().replace(" ", "_").replace("/", "_")
        else:
            sec = clasificar_articulo(a)
        if sec not in sections:
            sections[sec] = []
        sections[sec].append(a)

    return sections


def resumir_para_cadena(sections: dict) -> list[str]:
    prioridad = []
    for sec in ["NACIONALES", "PROVINCIAL_AMBA", "INTERNACIONALES", "ZONA OESTE", "DEPORTES", "VERIFICACION"]:
        prioridad.extend(sections.get(sec, []))

    headlines = []
    for a in prioridad:
        titulo = (a.get("title") or "").strip()
        partes = [p.strip() for p in titulo.split(":", 1) if p.strip()]
        hl = partes[0] if len(partes) > 1 else titulo
        hl = hl.strip().strip("\"'")
        if hl and 20 < len(hl) < 150:
            headlines.append(hl)
            if len(headlines) >= 4:
                break

    return headlines


def _do_coverage_report(articles: list[dict], as_json: bool = False):
    """Genera un reporte de cobertura cross-source.
    
    Muestra clusters de noticias ordenados por cantidad de fuentes,
    para que el usuario pueda ver qué temas tienen más cobertura
    y decidir qué incluir en el noticiero.
    """
    if not articles:
        msg = "No hay artículos para analizar."
        if as_json:
            print(json.dumps({"report_type": "coverage", "error": msg}))
        else:
            print(msg)
        return

    from dedup_engine import cluster_articles, merge_cluster
    clusters = cluster_articles(articles)
    merged = [merge_cluster(c) for c in clusters]

    multi = [m for m in merged if m.get("_merged") and m.get("_cluster_size", 1) > 1]
    single = [m for m in merged if not m.get("_merged")]

    multi.sort(key=lambda x: x["_cluster_size"], reverse=True)
    single.sort(key=lambda x: x.get("id", 0), reverse=True)

    if as_json:
        data = {
            "report_type": "coverage",
            "total_articles": len(articles),
            "total_clusters": len(merged),
            "multi_source": [
                {
                    "title": (m.get("title") or "").strip()[:120],
                    "cluster_size": m["_cluster_size"],
                    "sources": m.get("_cluster_sources", []),
                    "article_ids": m.get("_cluster_ids", []),
                }
                for m in multi
            ],
            "single_source": [
                {
                    "id": s.get("id"),
                    "title": (s.get("title") or "").strip()[:120],
                    "source": s.get("source", "?"),
                }
                for s in single
            ],
            "summary": {
                "multi_source_count": len(multi),
                "single_source_count": len(single),
                "max_cluster_size": max((m["_cluster_size"] for m in multi), default=0),
                "pct_multi_source": round(len(multi) / len(merged) * 100, 1) if merged else 0,
            },
        }
        print(json.dumps(data, ensure_ascii=False, indent=2))
        return

    print(f"\n{'=' * 60}")
    print(f"📊 REPORTE DE COBERTURA CROSS-SOURCE")
    print(f"{'=' * 60}")

    if multi:
        print(f"\n{'─' * 50}")
        print(f"🔥 TEMAS CON MÚLTIPLES FUENTES ({len(multi)})")
        print(f"{'─' * 50}")
        for i, m in enumerate(multi, 1):
            titulo = (m.get("title") or "").strip()[:90]
            n_articulos = m["_cluster_size"]
            n_sources = len(m.get("_cluster_sources", []))
            sources = ", ".join(m.get("_cluster_sources", []))
            ids = m.get("_cluster_ids", [])
            ids_str = ", ".join(str(i) for i in ids)
            print(f"\n  {i:>2}. 🔗 {n_articulos} artículos ({n_sources} fuentes):")
            print(f"      {titulo}")
            print(f"      Fuentes: {sources}")
            print(f"      IDs: {ids_str}")

    if single:
        print(f"\n{'─' * 50}")
        print(f"📌 TEMAS SIN COBERTURA CRUZADA ({len(single)})")
        print(f"{'─' * 50}")
        for i, s in enumerate(single[:15], 1):
            titulo = (s.get("title") or "").strip()[:90]
            source = s.get("source", "?")
            aid = s.get("id", "?")
            print(f"  {i:>2}. [{source:<12}] {titulo} (ID: {aid})")
        if len(single) > 15:
            print(f"  … y {len(single) - 15} más")

    print(f"\n{'=' * 60}")
    print(f"Total: {len(multi)} multifuente + {len(single)} fuente única = {len(merged)} grupos")
    print(f"{'=' * 60}")


def _do_quality_report(store: SqliteStore, hours: int = 72, as_json: bool = False):
    """Reporte de calidad de datos en la base.
    
    Muestra métricas sobre previews, clasificación, fuentes activas,
    y otros indicadores de salud del pipeline.
    """
    import sqlite3

    with sqlite3.connect(store.db_path) as conn:
        conn.row_factory = sqlite3.Row

        # Total en el período
        total = conn.execute(
            f"SELECT COUNT(*) as c FROM articles WHERE scraped_at >= datetime('now', '-{hours} hours')",
        ).fetchone()["c"]

        if total == 0:
            msg = "No hay artículos en las últimas %d horas." % hours
            if as_json:
                print(json.dumps({"report_type": "quality", "error": msg}))
            else:
                print(msg)
            return

        # Con preview bueno
        with_preview = conn.execute(
            f"SELECT COUNT(*) as c FROM articles WHERE scraped_at >= datetime('now', '-{hours} hours') AND preview != '' AND preview IS NOT NULL AND length(preview) > 50",
        ).fetchone()["c"]

        # Con clasificación
        classified = conn.execute(
            f"SELECT COUNT(*) as c FROM articles WHERE scraped_at >= datetime('now', '-{hours} hours') AND classification != '{{}}' AND classification != '' AND classification IS NOT NULL",
        ).fetchone()["c"]


        # Con author
        with_author = conn.execute(
            f"SELECT COUNT(*) as c FROM articles WHERE scraped_at >= datetime('now', '-{hours} hours') AND author != '' AND author IS NOT NULL",
        ).fetchone()["c"]

        # Fuentes únicas activas
        fuentes = conn.execute(
            f"SELECT source, COUNT(*) as cnt FROM articles WHERE scraped_at >= datetime('now', '-{hours} hours') GROUP BY source ORDER BY cnt DESC",
        ).fetchall()

        # Artículos por hora (tasa de scraping)
        por_hora = conn.execute(
            f"SELECT ROUND(COUNT(*) * 1.0 / {max(hours, 1)}, 1) as rate FROM articles WHERE scraped_at >= datetime('now', '-{hours} hours')",
        ).fetchone()["rate"]

    # Cobertura cross-source
    from dedup_engine import cluster_articles
    store_articles = store.get_articles(limit=300, fields="full", hours=hours)
    clusters = cluster_articles(store_articles) if store_articles else []
    multi_count = sum(1 for c in clusters if len(c) > 1)
    max_cluster = max((len(c) for c in clusters), default=0)

    pct_preview = with_preview / total if total > 0 else 0
    pct_class = classified / total if total > 0 else 0
    pct_author = with_author / total if total > 0 else 0
    pct_multi = multi_count / len(clusters) * 100 if clusters else 0

    if as_json:
        data = {
            "report_type": "quality",
            "period_hours": hours,
            "total_articles": total,
            "rate_per_hour": por_hora,
            "preview": {"with_preview": with_preview, "pct": round(pct_preview * 100, 1)},
            "classification": {"classified": classified, "pct": round(pct_class * 100, 1)},
            "author": {"with_author": with_author, "pct": round(pct_author * 100, 1)},
            "cross_source_coverage": {
                "multi_source_topics": multi_count,
                "single_source_topics": len(clusters) - multi_count,
                "max_cluster_size": max_cluster,
                "pct_multi_source": round(pct_multi, 1),
            },
            "top_sources": [
                {"source": row["source"], "count": row["cnt"], "pct": round(row["cnt"] / total * 100, 1)}
                for row in fuentes[:15]
            ],
        }
        print(json.dumps(data, ensure_ascii=False, indent=2))
        return

    print(f"\n{'=' * 60}")
    print(f"📈 REPORTE DE CALIDAD DE DATOS")
    print(f"{'=' * 60}")
    print(f"  Período:        últimas {hours} horas")
    print(f"  Total artículos: {total}")
    print(f"  Tasa:            {por_hora} arts/hora")
    print()

    # Barras de progreso visuales
    def bar(pct: float, width: int = 30) -> str:
        filled = int(pct * width)
        return "█" * filled + "░" * (width - filled)

    print(f"  📝 Preview:       {with_preview:>4}/{total} ({pct_preview*100:.0f}%)  {bar(pct_preview)}")
    print(f"  🏷️ Clasificación:  {classified:>4}/{total} ({pct_class*100:.0f}%)  {bar(pct_class)}")
    print(f"  ✍️ Autor:          {with_author:>4}/{total} ({pct_author*100:.0f}%)  {bar(pct_author)}")

    # Cobertura
    print(f"\n  🔗 Cobertura cruzada: {multi_count} temas con múltiples fuentes "
          f"(máx {max_cluster} fuentes, {pct_multi:.0f}% del total)")
    print(f"  📌 Temas fuente única: {len(clusters) - multi_count}")

    # Top fuentes
    print(f"\n  {'─' * 40}")
    print(f"  TOP 15 FUENTES ACTIVAS")
    print(f"  {'─' * 40}")
    for row in fuentes[:15]:
        source = row["source"]
        cnt = row["cnt"]
        pct = cnt / total * 100 if total > 0 else 0
        print(f"  {source:<20} {cnt:>4} art. ({pct:>5.1f}%)")

    if len(fuentes) > 15:
        print(f"  … y {len(fuentes) - 15} fuentes más")

    print(f"\n  {'=' * 60}")


def _nombre_seccion(sec: str, section_mode: str) -> str:
    return SECTION_NAMES_MAP.get(section_mode, SECTION_NAMES_MAP["generic"]).get(sec, sec)


# ── Output ──────────────────────────────────────────────────────────────────

def _articulo_to_dict(a: dict) -> dict:
    d = {
        "id": a["id"],
        "title": (a.get("title") or "").strip(),
        "preview": (a.get("preview") or "").strip(),
        "source": a.get("source", ""),
        "url": a.get("url", ""),
        "category": a.get("category", ""),
        "published_at": a.get("published_at", ""),
        "_section_key": "",
    }
    if a.get("_posible_ia"):
        d["_posible_ia"] = round(a["_posible_ia"], 2)
    if a.get("_propaganda"):
        d["_propaganda"] = a["_propaganda"]
    if a.get("_desmentido"):
        d["_desmentido"] = {
            "title": a["_desmentido"].get("title", ""),
            "verdict": a["_desmentido"].get("verdict", ""),
        }
    if a.get("_chequeado_ref"):
        d["_chequeado_ref"] = {
            "title": a["_chequeado_ref"].get("title", ""),
            "verdict": a["_chequeado_ref"].get("verdict", ""),
        }
    if a.get("_cobertura_extra"):
        d["_cobertura_extra"] = a["_cobertura_extra"]
    if a.get("_femicidio"):
        d["_femicidio"] = True
    if a.get("_note"):
        d["_note"] = True
    # ── Metadatos de deduplicación ──
    if a.get("_merged"):
        d["_merged"] = True
        d["_cluster_size"] = a["_cluster_size"]
        d["_cluster_sources"] = a.get("_cluster_sources", [])
        d["_cluster_ids"] = a.get("_cluster_ids", [])
    # ── Etiqueta de transparencia (V3) ──
    label = get_tier_label(a.get("source", ""))
    if label:
        d["_tier_label"] = label
    return d


def output_json(sections: dict, articles: list[dict], raw_count: int,
                filtered_count: int, date_str: str, section_mode: str = "generic",
                blindspots: list | None = None,
                alt_first: bool = False):
    data = {
        "date": date_str,
        "raw_count": raw_count,
        "filtered_count": filtered_count,
        "total_articles": len(articles),
        "section_mode": section_mode,
        "alt_first": alt_first,
        "sections": {},
    }
    if blindspots:
        data["_blindspots"] = blindspots
    for sec_name in SECTION_ORDER:
        sec_articles = sections.get(sec_name, [])
        if not sec_articles:
            continue
        display_name = _nombre_seccion(sec_name, section_mode)
        data["sections"][display_name] = [
            _articulo_to_dict(a)
            for a in sec_articles
        ]

    print(json.dumps(data, ensure_ascii=False, indent=2))


def output_human(sections: dict, articles: list[dict], raw_count: int,
                 filtered_count: int, date_str: str, section_mode: str = "generic",
                 blindspots: list | None = None):
    print(f"Fecha: {date_str}")
    print(f"Artículos: {len(articles)} ({raw_count} brutos, {filtered_count} filtrados)")
    print()
    for sec_name in SECTION_ORDER:
        sec_articles = sections.get(sec_name, [])
        if not sec_articles:
            continue
        display_name = _nombre_seccion(sec_name, section_mode)
        print(f"── {display_name} ({len(sec_articles)}) ──")
        for a in sec_articles:
            titulo = (a.get("title") or "").strip()
            if len(titulo) > 100:
                titulo = titulo[:97] + "..."
            markers = ""
            if a.get("_propaganda"):
                markers += " ⚠️"
            if a.get("_posible_ia"):
                markers += " 🤖"
            if a.get("_desmentido"):
                markers += " ❌"
            if a.get("_chequeado_ref"):
                markers += " ✅"
            if a.get("_merged") and a.get("_cluster_size", 1) > 1:
                sources = a.get("_cluster_sources", [])
                srcs = ", ".join(sources[:5])
                if len(sources) > 5:
                    srcs += f"…(+{len(sources)-5})"
                markers += f" 🔗({a['_cluster_size']}): {srcs}"
            print(f"  {a['id']:>5}  [{a.get('source',''):<12}] {titulo}{markers}")
        print()
    if blindspots:
        print(f"\n{'─' * 50}")
        print(f"🔍 BLINDSPOTS — {len(blindspots)} temas que mainstream no cubre")
        print(f"{'─' * 50}")
        for bs in blindspots[:5]:
            print(f"  • {bs.get('titulo', '')[:90]}")
            print(f"    Fuente: {bs.get('fuente_alternativa', '?')}")
        if len(blindspots) > 5:
            print(f"  … y {len(blindspots) - 5} más")
        print()

    print("IDs por sección:")
    for sec_name in SECTION_ORDER:
        sec_articles = sections.get(sec_name, [])
        if sec_articles:
            ids = [str(a["id"]) for a in sec_articles]
            display_name = _nombre_seccion(sec_name, section_mode)
            print(f"  {display_name}: {', '.join(ids)}")
        print()


# ── Main ────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="Helper de datos para pasquin")
    parser.add_argument("--limit", type=int, default=0,
                        help="Cantidad de artículos")
    parser.add_argument("--ids", type=str, default="",
                        help="IDs separados por coma")
    parser.add_argument("--json", action="store_true",
                        help="Output JSON estructurado")
    parser.add_argument("--enrich", action="store_true",
                        help="Enriquecer previews vacíos o cortos")
    parser.add_argument("--enrich-timeout", type=int, default=15,
                        help="Timeout por URL en enrichment (default: 15s)")
    parser.add_argument("--section-names", choices=["generic", "specific"],
                        default="specific",
                        help="'specific'=ZONA OESTE, 'generic'=LOCALES / PROVINCIAL")
    parser.add_argument("--exclude", type=str, default="",
                        help="IDs a excluir, separados por coma")
    parser.add_argument("--add", type=str, default="",
                        help="IDs a agregar además de la selección automática")
    parser.add_argument("--blindspot", action="store_true",
                        help="Detectar blindspots: temas en alternativas que mainstream ignora")
    parser.add_argument("--coverage", action="store_true",
                        help="Reporte de cobertura cross-source (muestra qué temas tienen más fuentes)")
    parser.add_argument("--coverage-hours", type=int, default=72,
                        help="Horas hacia atrás para el reporte de cobertura (default: 72)")
    parser.add_argument("--quality", action="store_true",
                        help="Reporte de calidad de datos (previews, clasificación, fuentes)")
    parser.add_argument("--quality-hours", type=int, default=72,
                        help="Horas hacia atrás para el reporte de calidad (default: 72)")
    parser.add_argument("--note", type=str, default="",
                        help="Nota editorial para insertar como item GENERAL")
    parser.add_argument("--feedback", choices=["discard", "keep", ""], default="",
                        help="Registra feedback para el sistema de confianza: discard=malo, keep=bueno")
    parser.add_argument("--dry-run", action="store_true",
                        help="Muestra lista de candidatos agrupada por sección sin generar output final")
    parser.add_argument("--expand", type=int, default=0,
                        help="Muestra detalle completo de un artículo por ID (DB + fetch URL)")
    parser.add_argument("--review", action="store_true",
                        help="Modo interactivo: pregunta artículo por artículo antes de incluir")
    parser.add_argument("--date", type=str, default="today",
                        help="Fecha en formato YYYY-MM-DD o 'today' (default: today)")
    parser.add_argument("--no-dedup", action="store_true",
                        help="Desactivar deduplicación: no agrupar artículos del mismo tema")
    parser.add_argument("--alt-first", action="store_true",
                        help="Priorizar fuentes comunitarias/alternativas sobre cables y mainstream")
    parser.add_argument("--section-override", type=str, default="",
                        help="Override manual de secciones. JSON: {\"id\": \"SECCION\", ...}. "
                             "Ej: '{\"58411\": \"NACIONALES\", \"58398\": \"NACIONALES\"}'")
    args = parser.parse_args()

    if args.date == "today":
        now = datetime.now()
    else:
        try:
            now = datetime.strptime(args.date, "%Y-%m-%d")
        except ValueError:
            print("❌ Fecha inválida. Usá el formato YYYY-MM-DD o 'today' para la fecha actual.", file=sys.stderr)
            sys.exit(1)
    date_str = formato_fecha_es(now)

    raw_articles = []

    exclude_set: set[int] = set()
    if args.exclude:
        exclude_set = {int(x.strip()) for x in args.exclude.split(",") if x.strip()}
        excluded_articles = fetch_articles_by_ids(list(exclude_set))
        for a in excluded_articles:
            source = a.get("source", "").upper()
            update_source_confidence(source, was_discarded=True)
            print(f"  📉 Confianza: {source} perdió un punto (artículo {a['id']} descartado)", file=sys.stderr)

    if args.feedback == "keep":
        if args.ids:
            kept = fetch_articles_by_ids([int(x.strip()) for x in args.ids.split(",") if x.strip()])
        else:
            kept = articles
        for a in kept:
            source = a.get("source", "").upper()
            update_source_confidence(source, was_discarded=False)
            print(f"  📈 Confianza: {source} ganó un punto (artículo {a['id']} retenido)", file=sys.stderr)

    if args.expand:
        _do_expand(args.expand)
        return

    if args.coverage:
        store = SqliteStore(DB_PATH)
        all_articles = store.get_articles(limit=200, fields="full", hours=args.coverage_hours)
        if not all_articles:
            msg = "No hay artículos en las últimas %d horas." % args.coverage_hours
            if args.json:
                print(json.dumps({"report_type": "coverage", "error": msg}))
            else:
                print(msg)
            return
        _do_coverage_report(all_articles, as_json=args.json)
        return

    if args.quality:
        store = SqliteStore(DB_PATH)
        _do_quality_report(store, hours=args.quality_hours, as_json=args.json)
        return

    if args.ids:
        ids = [int(x.strip()) for x in args.ids.split(",") if x.strip()]
        raw_articles = fetch_articles_by_ids(ids)
    elif args.limit > 0:
        limit = min(max(args.limit, 1), 30)
        raw_articles = fetch_latest_articles(limit, exclude_ids=exclude_set,
                                             ref_date=now.strftime("%Y-%m-%d"),
                                             alt_first=args.alt_first)
    else:
        parser.print_help()
        sys.exit(1)

    raw_count = len(raw_articles)

    # Enriquecer previews ANTES de validar (para que preview vacío no mate artículos)
    if args.enrich and raw_articles:
        before = sum(1 for a in raw_articles if (a.get("preview") or "").strip() and len((a.get("preview") or "").strip()) >= 100)
        raw_articles = enrich_articles_previews(raw_articles, timeout=args.enrich_timeout)
        after = sum(1 for a in raw_articles if (a.get("preview") or "").strip() and len((a.get("preview") or "").strip()) >= 100)
        enriched_count = after - before
        if enriched_count > 0:
            print(f"  ✓ Previews enriquecidos: {enriched_count}", file=sys.stderr)

    articles = [a for a in raw_articles if es_articulo_valido(a)]
    # Excluir artículos de secciones no deseadas (DEPORTES con falsos positivos)
    articles = [a for a in articles if clasificar_articulo(a) in SECTION_ORDER]
    if args.limit > 0 and not args.ids:
        articles = articles[:min(args.limit, 30)]

    # Agregar IDs específicos si se pidió
    if args.add:
        extra_ids = [int(x.strip()) for x in args.add.split(",") if x.strip()]
        if extra_ids:
            extra = fetch_articles_by_ids(extra_ids)
            for a in extra:
                if es_articulo_valido(a) and a not in articles:
                    sec = clasificar_articulo(a)
                    if sec in SECTION_ORDER:
                        articles.append(a)

    filtered_count = raw_count - len(articles)

    # Blindspot detection: temas cubiertos por alternativas pero no por mainstream
    blindspots = []
    if args.blindspot and raw_count > 0:
        try:
            blindspots = detectar_blindspots(raw_articles, horas=72)
            if blindspots:
                print(f"  🔍 Blindspots detectados: {len(blindspots)}", file=sys.stderr)
        except Exception as e:
            print(f"  ⚠ Blindspot detection falló: {e}", file=sys.stderr)

    if args.dry_run:
        _do_dry_run(articles, raw_count)
        return

    if args.review and not args.ids:
        selected_ids = _do_review(articles)
        if not selected_ids:
            print("❌ No se seleccionó ningún artículo.", file=sys.stderr)
            sys.exit(1)
        articles = fetch_articles_by_ids(selected_ids)
        raw_count = len(articles)
        filtered_count = 0

    # Nota editorial: crear artículo virtual en GENERAL
    if args.note:
        articles.append({
            "id": 0,
            "title": args.note,
            "preview": args.note,
            "source": "EDITORIAL",
            "url": "",
            "category": "",
            "published_at": "",
            "_note": True,
        })

    # ── Deduplicación: agrupar artículos del mismo tema ──────────────────
    if articles and not args.no_dedup:
        try:
            from dedup_engine import cluster_articles, merge_cluster
            antes = len(articles)
            clusters = cluster_articles(articles)
            articles = [merge_cluster(c) for c in clusters]
            despues = len(articles)
            ahorro = antes - despues
            if ahorro > 0:
                # Recalcular filtered_count para reflejar artículos fusionados
                fusionados = sum(1 for a in articles if a.get("_merged"))
                print(f"  🔗 Dedup: {antes} → {despues} artículos "
                      f"({fusionados} fusionados, {ahorro} menos)", file=sys.stderr)
        except Exception as e:
            print(f"  ⚠ Dedup falló: {e} (continuando sin agrupar)", file=sys.stderr)

    # Parsear section-override
    section_override: dict[str, str] | None = None
    if args.section_override:
        try:
            section_override = json.loads(args.section_override)
            if not isinstance(section_override, dict):
                print("⚠ --section-override debe ser un dict JSON. Ignorando.", file=sys.stderr)
                section_override = None
        except json.JSONDecodeError:
            print("⚠ --section-override: JSON inválido. Ignorando.", file=sys.stderr)

    sections = armar_sections(articles, section_mode=args.section_names,
                              section_override=section_override)

    if args.json:
        output_json(sections, articles, raw_count, filtered_count, date_str,
                    section_mode=args.section_names, blindspots=blindspots,
                    alt_first=args.alt_first)
    else:
        if not articles:
            print("No se encontraron artículos válidos.")
            sys.exit(1)
        output_human(sections, articles, raw_count, filtered_count, date_str,
                     section_mode=args.section_names, blindspots=blindspots)


if __name__ == "__main__":
    main()
