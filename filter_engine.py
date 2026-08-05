import json
import os
import re
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

from config import DB_PATH

# ── Carga de keywords desde YAML (con fallback a hardcoded) ────────────

_KEYWORDS_CACHE = None


def cargar_keywords(ruta: str | None = None) -> dict:
    """Carga keywords desde filter_keywords.yaml con cache.
    
    Si no hay YAML o falla, devuelve dict vacío (se usan los hardcodeados).
    """
    global _KEYWORDS_CACHE
    if _KEYWORDS_CACHE is not None:
        return _KEYWORDS_CACHE
    
    if ruta is None:
        from config import FILTER_KEYWORDS_PATH
        ruta = FILTER_KEYWORDS_PATH
    
    try:
        import yaml
        with open(ruta) as f:
            _KEYWORDS_CACHE = yaml.safe_load(f) or {}
        return _KEYWORDS_CACHE
    except Exception:
        _KEYWORDS_CACHE = {}
        return {}


def recargar_keywords():
    """Recarga keywords en caliente (para usar sin reiniciar)."""
    global _KEYWORDS_CACHE
    _KEYWORDS_CACHE = None
    return cargar_keywords()


def get_credibility_threshold(source_key: str) -> float:
    """Devuelve el umbral de credibilidad (0-1) para una fuente.
    
    Un artículo DEBE tener credibility score >= este umbral para publicarse.
    El score se normaliza de escala 1-10 a 0-1 dividiendo por 10.
    """
    from config import CREDIBILITY_THRESHOLD
    s = source_key.upper()
    if s in TIER_CABLES:
        return CREDIBILITY_THRESHOLD.get("cables", 0.2)
    if s in TIER_FACTCHECK:
        return CREDIBILITY_THRESHOLD.get("factcheck", 0.2)
    if s in TIER_MAINSTREAM:
        return CREDIBILITY_THRESHOLD.get("mainstream", 0.4)
    if s in TIER_COMUNITARIAS:
        return CREDIBILITY_THRESHOLD.get("comunitarias", 0.3)
    if s in TIER_ZO:
        return CREDIBILITY_THRESHOLD.get("zonawest", 0.3)
    if s in TIER_INFOBAE:
        return CREDIBILITY_THRESHOLD.get("infobae", 0.5)
    if s in TIER_SECUNDARIAS:
        return CREDIBILITY_THRESHOLD.get("secundarias", 0.6)
    return CREDIBILITY_THRESHOLD.get("default", 0.5)

# ── Patrones de URL para filtrado SQL (ahorro de tokens) ─────────────

SQL_URL_EXCLUDE = """
    url NOT LIKE '%/teleshow/%'
AND url NOT LIKE '%/fama/%'
AND url NOT LIKE '%exitoina%'
AND url NOT LIKE '%/ratingcero/%'
AND url NOT LIKE '%/chance/%'
AND url NOT LIKE '%/generacion-silver/%'
AND url NOT LIKE '%/tendencias/%'
AND url NOT LIKE '%/inhouse/%'
AND url NOT LIKE '%/lifestyle/%'
AND url NOT LIKE '%/propiedades/%'
AND url NOT LIKE '%/autos/%'
AND url NOT LIKE '%/cocina/%'
AND url NOT LIKE '%/moda/%'
AND url NOT LIKE '%/belleza/%'
"""

# ── Lifestyle / cocina / belleza / cuidado personal ──────────────────

LIFESTYLE_PATTERNS = re.compile(
    r"(receta|plato|cocina|chef|gastronom[íi]a|"
    r"belleza|maquillaje|cosm[ée]tica|skincare|cuidado de la piel|"
    r"moda|tendencia.*(moda|look)|outfit|look\b|"
    r"decoraci[óo]n|hogar|d[ií]y|h[áa]galo usted mismo|"
    r"bienestar|wellness|yoga|meditaci[óo]n|mindfulness|"
    r"nutricionista|dieta|bajar de peso|adelgazar|"
    r"mujer.*(cuidado|belleza|salud femenina)|"
    r"cuidado personal|"
    r"anti[-\s]?arrugas|crema.*(rostro|cara|piel)|"
    r"tratamiento.*(capilar|est[ée]tico))",
    re.I,
)

# ── Publi-notas / contenido patrocinado ──────────────────────────────

PUBLINOTA_PATTERNS = re.compile(
    r"(contenido patrocinado|sponsored|branded content|publinota|"
    r"en asociaci[óo]n con|en colaboraci[óo]n con|"
    r"presentado por|auspiciado por|patrocinado por|"
    r"beneficio.*exclusivo|oferta.*limitada|"
    r"descuento.*especial|sorte[oa].*exclusivo|concurso|"
    r"conoc[eé].*(producto|servicio|marca)|"
    r"revolucionario.*(producto|tratamiento|soluci[óo]n)|"
    r"promoci[óo]n.*(v[áa]lida|especial)|"
    r"(producto|servicio).*recomendado|"
    # ── Lotería / quinielas ──
    r"quini\s*6|quini\s*seis|loter[íi]a|"
    r"loto|telekino|pozo\s+(millonario|acumulado)|"
    r"n[uú]meros\s+de\s+la\s+(suerte|loter[íi]a)|"
    r"resultado\s+del\s+sorteo|sorte[oa]\s+de\s+(hoy|este)|"
    r"cu[aá]les\s+fueron\s+los\s+n[uú]meros\s+(de\s+)?la\s+suerte|"
    # ── Notipautas turísticas ──
    r"present[óo].*(temporada|oferta).*(invierno|verano|tur[ií]stica|nieve)|"
    r"oferta.*(invierno|verano|tur[ií]stica|nieve).*(m[aá]s amplia|imperdible|exclusiva)|"
    r"temporada de (invierno|verano).*\d{4}|"
    r"ministr[oa].*turismo.*present[óo]|"
    r"present[óo].*(destino|producto|paquete).*tur[ií]stico|"
    # ── Promo / gacetilla disfrazada ──
    r"nueva\s*opci[óo]n\s*(para|low|econ[óo]mica|diferente)|"
    r"nuev[oa]\s*(servicio|producto|emprendimiento|hotel|alojamiento|negocio)\s*(para|en|que)|"
    r"low\s*.?\s*cost|"
    r"la\s*soluci[óo]n\s*(ideal|perfecta|definitiva|innovadora)|"
    r"conoce\s*(la\s*)?(propuesta|iniciativa|alternativa|opci[óo]n)|"
    r"se\s*viene\s*(el\s*)?nuev[oa]|"
    r"\bllega\s*a\s+(argentina|las\s*rutas|tu\s*ciudad|la\s*provincia|"
    r"la\s*regi[óo]n|los\s*hogares|el\s*mercado))",
    re.I,
)

# ── Interés humano blando / soft news (actos escolares, egresados, etc.) ───

SOFT_NEWS_PATTERNS = re.compile(
    r"\bbuzo\s+de\s+egresados\b|"
    r"recibieron\s+(su|el)\s+buzo|"
    r"reciben\s+(su|el)\s+buzo|"
    r"entrega\s+de\s+buzos|"
    r"acto\s+de\s+colación|"
    r"colación\s+de\s+grado|"
    r"fin\s+de\s+curso\b|"
    r"viaje\s+de\s+egresados|"
    r"fiesta\s+de\s+egresados|"
    r"último\s+día\s+de\s+(clases|escuela|secundaria)|"
    r"entrega\s+de\s+diplomas\b|"
    r"inauguró\s+otra\s+etapa|"
    r"flamante\s+instrumento",
    re.I,
)

# ── Clickbait / noticias de servicio disfrazadas ────────────────────

CLICKBAIT_PATTERNS = re.compile(
    r"(?:"
    r"este grupo de (?:anses|jubilados|trabajadores|empleados|beneficiarios)|"
    r"qui[ée]nes son (?:los|las) (?:que |)(?:cobran|tienen|pueden|acceden|reciben)|"
    r"cu[aá]ndo cobro|cambio? en (?:el |la |)(?:calendario|cobro|pago|fecha)|"
    r"cambia su d[ií]a de cobro|"
    r"todo lo que ten[ée]s que saber|"
    r"(?:no |)(?:vas a |va a |)(?:poder |)(?:creer|imaginar)|"
    r"mir[aá] c[oó]mo|"
    r"se viraliz[óo]|"
    r"ins[óo]lito|"
    r"la verdad sobre|"
    r"lo que (?:no |)(?:te |)(?:dijeron|contaron|mostraron)|"
    r"subi[óo]\s+(?:el\s+|)(?:d[óo]lar|blue|oficial|mayorista)|"
    r"baj[óo]\s+(?:el\s+|)(?:d[óo]lar|blue|oficial|mayorista)|"
    r"\bes\s+(?:tendencia|viral)\b|"
    r"paso\s+(?:algo|esto)\s+(?:que|con)|"
    r"atenci[óo]n\s+(?:conductores|jubilados|anses\b)"
    r")",
    re.I,
)

# ── Farándula extendida ──────────────────────────────────────────────

FARANDULA_URL_PATTERNS = re.compile(
    r"/teleshow/|/fama/|/espectaculos/|exitoina|"
    r"/ratingcero/|/chance/",
    re.I,
)

FARANDULA_CONTENT_PATTERNS = re.compile(
    r"(famoso|celebridad|romance|separaci[óo]n|"
    r"chisme|rumor|far[áa]ndula|espect[áa]culo|"
    r"boda|casamiento|divorcio|infidelidad|"
    r"novia|novio\s+de|pol[ée]mico\s+romance|"
    r"viral.*(celebridad|famoso|video\b|tiktok|instagram)|"
    r"redes sociales.*(famoso|celebridad|pol[ée]mica)|"
    r"pol[ée]mico.*(video|declaraci[óo]n|twit|tuit)|"
    r"ruptura|cachete\s+sierra|"
    r"gran\s+hermano|\bgh\b)",
    re.I,
)

# ── Deportes: importancia argentina ──────────────────────────────────

DEPORTE_ARG_PATTERNS = re.compile(
    r"(?:"
    # ── Señales fuertes (unambiguamente deporte) ──
    r"selecci[óo]n\s+argentina|"
    r"argentina\s+(gan[óo]|empat[óo]|jug[oa]|clasific[oa]|elimin[oa]|campe[óo]n|subcampe[óo]n)|"
    r"mundial(\s+2026)?|"
    r"libertadores|copa\s+argentina|copa\s+de\s+la\s+liga|"
    r"campeonato\s+(argentino|nacional|local)|"
    r"boca\s*junior|river\s*plate|racing\s*club|independiente|"
    r"san\s*lorenzo|estudiantes\s*lp|gimnasia|"
    r"lan[úu]s|hurac[áa]n|v[ée]lez|newell['´]s|rosario\s*central|talleres|belgrano|"
    r"argentinos\s*junior|defensa\s*y\s*justicia|barracas|"
    r"godoy\s*cruz|central\s*c[óo]rdoba|instituto|atl[ée]tico\s*tucum[áa]n|"
    # ── Clásicos / fases de torneo ──
    r"cl[áa]sico|supercl[áa]sico|"
    r"\bfinal\b|semifinal|cuartos\s*de\s*final|"
    # ── Deportistas argentinos / motorsport ──
    r"argentin[oa]\s+(campe[óo]n|gan[óo]|perdi[óo]|empat[óo])|"
    r"colapinto|f[óo]rmula\s+1.*argentin[oa]|"
    r"argentin[oa]\s+(tenis|boxeo|b[áa]squet|v[óo]ley|rugby|h[óo]ckey|handball|polo)|"
    # ── eSports argentinos ──
    r"argentin[oa]\s+(league\s*of\s*legends|valorant|cs:?go|counter\s*strike|dota\s*2|"
    r"fifa|street\s*fighter|tekken|rainbow\s*six|overwatch)|"
    r"e[-\s]?sports.*(argentin[oa]|argentina)|"
    r"(?:9z|isurus|furious|leviat[áa]n)\s.*(?:esports|league|valorant|cs|counter)|"
    r"torneo\s+(argentin[oa]|nacional)\s+.*(?:videojuego|esports|gaming)|"
    r"equipo\s+argentin[oa]\s+.*(?:esports|gaming)|"
    # ── Nombres ambiguos: solo con contexto deportivo claro ──
    # (Temperley, Sarmiento, Chacarita, Banfield, etc. son barrios/calles TAMBIÉN)
    r"(?:club\s+)?(?:temperley|sarmiento|chacarita|banfield|platense|"
    r"tigre|aldosivi|quilmes|col[oó]n|uni[oó]n)"
    r"(?:\s+(?:venci[oó]|gan[oó]|perdi[oó]|empat[oó]|campe[oó]n|"
    r"ascendi[oó]|descendi[oó]|jueg[oa]|participa|refuerzo|"
    r"del\s+club|club\s+de\s+f[uú]tbol)))",
    re.I,
)

# ── Geopolítica ──────────────────────────────────────────────────────

GEOPOLITICA_KEYWORDS = re.compile(
    r"(geopol[íi]tica|relaciones.*(internacionales|bilaterales|diplom[áa]ticas)|"
    r"diplomacia|embajador|embajada|canciller[ií]a|canciller|"
    r"tratado.*(internacional|comercial|de paz|militar)|"
    r"sanci[óo]n.*(internacional|econ[óo]mica)|"
    r"pol[íi]tica.*(exterior|internacional|regional)|"
    r"cumbre.*(presidencial|internacional|regional)|"
    r"foro.*(internacional|multilateral)|"
    r"naciones unidas|\bonu\b|otan|\bue\b|uni[óo]n europea|"
    r"mercosur|unasur|celac|\balba\b|"
    r"fmi|banco mundial|organismo.*internacional|"
    r"conflicto.*(diplom[áa]tico|fronterizo|territorial|"
    r"b[ée]lico|militar|armado|medio\s+oriente|"
    r"[áa]rabe|palestino|israel[íi])|"
    r"guerra\b|"
    r"ataque.*(militar|a[ée]reo|bombardeo|con\s+misiles|con\s+drones)|"
    r"bombardeo|"
    r"tensi[óo]n.*(internacional|regional|fronteriza|bilateral|geopol[íi]tica)|"
    r"soberan[íi]a.*(nacional|territorial)|"
    r"embargo|bloqueo|sanci[óo]n.*econ[óo]mica|"
    r"agenda.*internacional|posicionamiento.*(global|regional)|"
    r"(rusia|ucrania|china|ee\.uu\.|iran|israel|palestina|gaza|"
    r"corea|venezuela|cuba|brasil|chile|uruguay|bolivia|paraguay|"
    r"m[ée]xico|colombia|per[úu]|ecuador|eeuu|estados unidos).*"
    r"(pol[íi]tica|gobierno|presidente|diplomacia|sanci[óo]n|tratado|conflicto))",
    re.I,
)

# ── Femicidio / violencia de género ──────────────────────────────────

FEMICIDIO_PATTERNS = re.compile(
    r"(?:"
    r"femicidio|feminicidio|travesticidio|transfemicidio|"
    r"mujer.*(?:asesinada|hallada muerta|encontrada sin vida|"
    r"muerta en|apu[ñn]alada|baleada|golpeada hasta morir|"
    r"quemada|estrangulada|violada y asesinada)|"
    r"muerte.*(?:mujer|travesti|trans|g[ée]nero|violencia machista)|"
    r"violencia de g[ée]nero.*(?:muerte|asesinato|fatal)|"
    r"crimen.*(?:machista|de g[ée]nero|de odio.*mujer)|"
    r"feminicida|femicida|"
    r"ni[ñn]a.*(?:asesinada|violada|abusada))",
    re.I,
)

# ── Eventos culturales: artistas de interés ──────────────────────────

ARTISTAS_GLOBALES = re.compile(
    r"(rolling stones|u2|coldplay|metallica|ac/dc|"
    r"red hot chili peppers|pearl jam|iron maiden|"
    r"paul mc cartney|bruce springsteen|the beatles|"
    r"queen|pink floyd|led zeppelin|nirvana|"
    r"madonna|beyonc[ée]|taylor swift|britney spears|"
    r"the weeknd|ed sheeran|adele|dua lipa|billie eilish|"
    r"justin bieber|rihanna|eminem|kanye west|"
    r"milo j|dillom\b|"
    r"soda stereo|charly garcia|fito paez|"
    r"los redondos|indio solari|los abuelos|"
    r"spinetta|cerati|"
    r"festival.*(internacional|grande|multitudinario|"
    r"lollapalooza|cosqu[íi]n rock|jazz.*pop|cual|buenos aires))",
    re.I,
)

# ── Junk / basura editorial ──────────────────────────────────────────

JUNK_TITLE_PATTERNS = re.compile(
    r"(?:"
    r"^(efemeride|escriben hoy|horoscopo|horóscopo|astrología|"
    r"la palabra del dia|la frase del dia|feliz|"
    r"que paso un dia como hoy|a que hay que estar atentos|"
    r"\d{1,2} de \w+ de \d{4})"
    r")",
    re.I,
)

# Astrología / horóscopo en contenido (no solo título)
HOROSCOPE_PATTERNS = re.compile(
    r"(?:"
    r"horoscopo|horóscopo|astrolog[íi]a|"
    r"luna\s+en\s+(aries|tauro|[gé]minis|c[áa]ncer|leo|virgo|libr[aá]|"
    r"escorpio|sagitario|capricornio|acuario|piscis)|"
    r"signo\s+del\s+zod[ií]aco|zod[ií]aco|"
    r"predicci[óo]n.*(?:signo|zodiacal|hor[óo]scopo)|"
    r"c[áa]lculo.*astral|carta\s+astral|"
    r"numerolog[íi]a|"
    r"qué.*(?:signo|zodiaco).*(?:sos|eres|tiendes|tendr[aá]s)"
    r")",
    re.I,
)

JUNK_LIST_PATTERN = re.compile(r"\|")
JUNK_SHORT_TITLE = 25
MIN_PREVIEW_LEN = 60


# ── Funciones de filtrado ────────────────────────────────────────────

def _texto(articulo: dict) -> str:
    t = (articulo.get("title") or "").strip()
    p = (articulo.get("preview") or "").strip()
    return f"{t} {p}"


def es_farandula(articulo: dict) -> bool:
    url = articulo.get("url", "")
    if FARANDULA_URL_PATTERNS.search(url):
        return True
    return bool(FARANDULA_CONTENT_PATTERNS.search(_texto(articulo)))


def es_lifestyle(articulo: dict) -> bool:
    url = articulo.get("url", "")
    if re.search(r"/(tendencias|inhouse|generacion-silver|lifestyle|propiedades|autos|cocina|moda|belleza)/", url, re.I):
        return True
    return bool(LIFESTYLE_PATTERNS.search(_texto(articulo)))


def es_publinota(articulo: dict) -> bool:
    return bool(PUBLINOTA_PATTERNS.search(_texto(articulo)))


def es_soft_news(articulo: dict) -> bool:
    """Detecta noticias de interés humano blando (actos escolares, egresados, etc.)."""
    return bool(SOFT_NEWS_PATTERNS.search(_texto(articulo)))


def es_clickbait(articulo: dict) -> bool:
    return bool(CLICKBAIT_PATTERNS.search(_texto(articulo)))


def es_deporte_importante(articulo: dict) -> bool:
    return bool(DEPORTE_ARG_PATTERNS.search(_texto(articulo)))


def es_geopolitica(articulo: dict) -> bool:
    return bool(GEOPOLITICA_KEYWORDS.search(_texto(articulo)))


def es_femicidio(articulo: dict) -> bool:
    return bool(FEMICIDIO_PATTERNS.search(_texto(articulo)))


def es_evento_cultural_relevante(articulo: dict) -> bool:
    return bool(ARTISTAS_GLOBALES.search(_texto(articulo)))


def es_junk_title(articulo: dict) -> bool:
    titulo = (articulo.get("title") or "").strip()
    if not titulo or len(titulo) < JUNK_SHORT_TITLE:
        return True
    if JUNK_TITLE_PATTERNS.match(titulo.lower()):
        return True
    return False


def es_horoscopo(articulo: dict) -> bool:
    """Detecta artículos de astrología/horóscopo."""
    texto = _texto(articulo)
    if not texto:
        return False
    return bool(HOROSCOPE_PATTERNS.search(texto))


# ── Clima / pronóstico (no noticia, va en segundo mensaje) ───────────

WEATHER_FORECAST_PATTERNS = re.compile(
    r"(?:"
    r"clima\s+(en\s+)?(el\s+)?(amba|zona|país|argentina|"
    r"capital|bs\s*as\s|buenos\s+aires|provincia|ciudad|"
    r"morón|la\s+matanza|merlo|moreno|itúzaingó|"
    r"castelar|ramos\s+mejía|haedo|hurlingham|tres\s+febrero)"
    r"|\bpron[oó]stico\b.*(clima|climático|del\s+tiempo|"
    r"para\s+hoy|para\s+mañana|para\s+este|lunes|martes|"
    r"mi[eé]rcoles|jueves|viernes|s[aá]bado|domingo)"
    r"|\bclima\b.*\bpron[oó]stico\b"
    r")",
    re.I,
)


def es_clima_forecast(articulo: dict) -> bool:
    """Detecta artículos de pronóstico del clima (no noticia climática)."""
    texto = _texto(articulo)
    if not texto:
        return False
    return bool(WEATHER_FORECAST_PATTERNS.search(texto))


# ── Cross-source femicide coverage check ─────────────────────────────

def _extraer_terminos_clave(titulo: str) -> list[str]:
    """Extrae términos significativos de un título para búsqueda cross-source."""
    stopwords = {
        "un", "una", "unos", "unas", "el", "la", "los", "las",
        "de", "del", "en", "por", "para", "con", "sin", "sobre",
        "y", "e", "o", "u", "a", "ante", "bajo", "entre",
        "que", "como", "se", "su", "sus", "lo", "le", "les",
        "no", "ni", "es", "fue", "era", "al",
        # Genéricos que falsifican cobertura
        "gobierno", "presidente", "ministro", "ministra",
        "nacional", "provincial", "general", "público",
        "seguridad", "justicia", "salud", "educación",
        "congreso", "senado", "diputados", "legislatura",
        "municipal", "vecinos", "familia", "marcha",
        "elecciones", "campaña", "partido",
        "policía", "bomberos", "ambulancia",
        "precio", "tarifa", "aumento", "inflación",
        "argentina", "argentino", "capital", "federal",
        "provincia", "municipio", "comuna", "localidad",
        "nuevo", "nueva", "primer", "primera", "gran",
        "san", "santa", "santo", "don", "doña", "fray",
        "año", "años", "hoy", "ayer", "mañana", "semana",
        "casa", "calle", "avenida", "ruta", "barrio",
        "agua", "luz", "gas", "transporte",
        "encuentro", "evento", "actividad", "jornada",
        "tema", "noticia", "información", "comunicado",
        "importante", "urgente", "último", "última",
        "podría", "puede", "debe", "debería",
        "tras", "luego", "después", "además", "también",
        "cada", "todo", "toda", "más", "menos", "muy",
        "este", "esta", "esto", "ese", "esa", "eso",
        "entre", "contra", "durante", "mediante",
        "cómo", "cuándo", "dónde", "quién", "cuál",
        "sin", "sobre", "bajo", "ante", "cabe",
    }
    palabras = re.findall(r"[a-záéíóúñ]+", (titulo or "").lower())
    filtradas = [p for p in palabras if p not in stopwords and len(p) > 4]
    # Devolver las 3-4 palabras más largas (probablemente nombres/lugares)
    return sorted(set(filtradas), key=len, reverse=True)[:4]


def tiene_cobertura_suficiente(articulo: dict, min_medios: int = 4, horas: int = 72) -> bool:
    """Verifica si un caso (femicidio/violencia) está cubierto por ≥N medios."""
    terminos = _extraer_terminos_clave(articulo.get("title", ""))
    if len(terminos) < 2:
        return False

    source_actual = articulo.get("source", "").upper()
    desde = (datetime.now() - timedelta(hours=horas)).isoformat()

    params = [f"%{t}%" for t in terminos]
    condiciones = " OR ".join("title LIKE ?" for _ in terminos)

    try:
        with sqlite3.connect(DB_PATH) as conn:
            cur = conn.execute(f"""
                SELECT DISTINCT source FROM articles
                WHERE ({condiciones})
                  AND scraped_at >= ?
                  AND UPPER(source) != ?
                  AND (LENGTH(preview) > 20 OR title LIKE '%femicidio%' OR title LIKE '%feminicidio%')
                  AND {SQL_URL_EXCLUDE.strip()}
            """, [*params, desde, source_actual])
            fuentes = [row[0] for row in cur.fetchall()]
            return len(fuentes) >= min_medios - 1  # menos la fuente actual
    except Exception:
        return False


# ── Cobertura multi-fuente generalizada ───────────────────────────────
# Fuentes con confianza baja requieren que la misma noticia esté cubierta
# por al menos N fuentes de confianza mayor o igual para pasar el filtro.

COBERTURA_REQUISITOS = {
    # source_confidence <= X: requiere al menos N fuentes extra
    2: 1,   # confianza 0-2: requiere 1 fuente extra
    4: 1,   # confianza 3-4: requiere 1 fuente extra
    # confianza >= 5: sin requisito extra
}


def _fuentes_cobertura(terminos: list[str], desde: str,
                        fuente_actual: str, horas: int = 72) -> list[str]:
    """Devuelve lista de fuentes que cubren una noticia con los términos dados."""
    if len(terminos) < 2:
        return []

    pares = []
    params = []
    for i in range(len(terminos)):
        for j in range(i + 1, len(terminos)):
            pares.append("(title LIKE ? AND title LIKE ?)")
            params.append(f"%{terminos[i]}%")
            params.append(f"%{terminos[j]}%")
    condiciones = " OR ".join(pares)

    try:
        with sqlite3.connect(DB_PATH) as conn:
            cur = conn.execute(f"""
                SELECT DISTINCT source, COUNT(*) as cnt FROM articles
                WHERE ({condiciones})
                  AND scraped_at >= ?
                  AND UPPER(source) != ?
                  AND LENGTH(preview) > 20
                  AND {SQL_URL_EXCLUDE.strip()}
                GROUP BY source
                ORDER BY cnt DESC
            """, [*params, desde, fuente_actual.upper()])
            return [row[0] for row in cur.fetchall()]
    except Exception:
        return []


def cobertura_multifuente(articulo: dict, horas: int = 72) -> tuple[bool, list[str]]:
    """Verifica si un artículo de fuente poco confiable tiene cobertura extra.

    Returns:
        (pasa_filtro, fuentes_extra)
    """
    source = articulo.get("source", "").upper()
    source_conf = get_source_confidence(source)

    # ZO son hiperlocales — ningún otro medio cubre el mismo barrio
    if source in TIER_ZO:
        return True, []

    umbral = None
    for conf_max, req in sorted(COBERTURA_REQUISITOS.items()):
        if source_conf <= conf_max:
            umbral = req
            break

    if umbral is None:
        return True, []

    terminos = _extraer_terminos_clave(articulo.get("title", ""))
    if len(terminos) < 2:
        return False, []

    desde = (datetime.now() - timedelta(hours=horas)).isoformat()
    fuentes = _fuentes_cobertura(terminos, desde, source, horas=horas)

    # Filtrar fuentes con mayor o igual confianza
    fuentes_confiables = [
        f for f in fuentes
        if get_source_confidence(f) >= source_conf
    ]

    pasa = len(fuentes_confiables) >= umbral
    return pasa, fuentes_confiables


# ── Tier de fuentes ──────────────────────────────────────────────────

# Cables en español (prioridad máxima)
TIER_CABLES_ES = {
    "NA", "AP", "EFE", "PRENSALATINA",
    "BBCMUNDO", "FRANCE24",
    # Agenda política institucional (Julio 2026)
    "DIPUTADOS_NOV", "DIPUTADOS_DIP", "CASAROSADA", "SENADO",
}
# Cables en inglés (relleno, después de mainstream)
TIER_CABLES_EN = {
    "DW", "ALJAZEERA", "XINHUA", "TASS",
    "GUARDIAN", "KYODO", "ANSA", "DIPLOMAT", "MIDDLEEASTEYE",
    "IPS_EN", "IPS_NOTICIAS", "PROGRESSIVEINTL",
}
TIER_CABLES = TIER_CABLES_ES | TIER_CABLES_EN
TIER_COMUNITARIAS = {
    "ANRED", "INFONEWS", "LAVACA", "ANSOL",
    "ELRESALTADOR", "ELMEGAFONO", "TIERRAVIVA",
    "FMENTRANSITO",
    # Fase 1 (Junio 2026)
    "MUNDOGREMIAL", "INFOGREMIALES", "LATFEM",
    # Julio 2026 — Medios alternativos latinoamericanos
    "RESUMENLAT", "REBELION",
}
TIER_ZO = {
    "UNMEDIO", "VIVIELOESTE", "ANTICIPOS", "ZOESTE", "OESTENOTI",
    "PRIMPLANO", "DIOESTE", "LACIUDAD", "ITUZAINGODIGITAL", "ANDIGITAL",
    "ZONANORTE",
}
TIER_MAINSTREAM = {
    "CLARIN", "PAGINA12", "LANACION", "AMBITO", "PERFIL",
    "ELDESTAPE", "ELDIARIOAR", "TIEMPOAR", "CRONICA",
    "BAENEGOCIOS", "C5N", "LETRAP",
    "EUROPAPRESS", "NODAL",
}
TIER_INFOBAE = {"INFOBAE"}
TIER_SECUNDARIAS = {"RT", "SPUTNIK"}
TIER_FACTCHECK = {"CHEQUEADO"}

# ── Grupos económicos (penalización por conglomerado) ──────────────────
# Dos fuentes del mismo grupo cuentan como 1 para el límite por fuente.
# Si no están listadas, se tratan como grupo independiente (default).
ECONOMIC_GROUPS: dict[str, str] = {
    "CLARIN": "grupo_clarin",
    "C5N": "grupo_indalo",
    "PERFIL": "grupo_perfil",
}
# Grupo inverso: group_name → [sources]
_GROUP_SOURCES: dict[str, list[str]] = {}
for src, grp in ECONOMIC_GROUPS.items():
    _GROUP_SOURCES.setdefault(grp, []).append(src)


def grupo_economico(source: str) -> str:
    """Devuelve el grupo económico de una fuente.
    Si no está en ECONOMIC_GROUPS, la fuente es su propio grupo."""
    return ECONOMIC_GROUPS.get(source.upper(), source.upper())


def max_por_grupo(source: str) -> int:
    """Máximo de artículos por grupo económico.
    
    Por tier: CABLES=3, COMUNITARIAS=3, ZO=2, MAINSTREAM=2, INFOBAE=1.
    """
    s = source.upper()
    if s in TIER_CABLES:
        return 3
    if s in TIER_COMUNITARIAS:
        return 3
    if s in TIER_ZO:
        return 2
    if s in TIER_MAINSTREAM:
        return 2
    if s in TIER_INFOBAE:
        return 1
    return 2

# Fuentes no argentinas (wire services internacionales, excluye NA)
NON_ARGENTINE_SOURCES = (TIER_CABLES - {"NA"}) | TIER_SECUNDARIAS

TIER_ORDER = [
    (TIER_CABLES, "cables"),
    (TIER_FACTCHECK, "factcheck"),
    (TIER_COMUNITARIAS | TIER_ZO, "comunitarias"),
    (TIER_MAINSTREAM, "mainstream"),
    (TIER_INFOBAE, "infobae"),
    (TIER_SECUNDARIAS, "secundarias"),
]


def tier_de_fuente(source: str) -> int:
    s = source.upper()
    if s in TIER_CABLES:
        return 1
    if s in TIER_FACTCHECK:
        return 2
    if s in TIER_COMUNITARIAS | TIER_ZO:
        return 3
    if s in TIER_MAINSTREAM:
        return 4
    if s in TIER_INFOBAE:
        return 5
    if s in TIER_SECUNDARIAS:
        return 6
    return 9


def max_por_fuente(source: str) -> int:
    """Máximo de artículos por fuente individual.
    
    Por tier: CABLES=3, COMUNITARIAS=3, ZO=2, MAINSTREAM=2, INFOBAE=1.
    """
    s = source.upper()
    if s in TIER_CABLES:
        return 3
    if s in TIER_COMUNITARIAS:
        return 3
    if s in TIER_ZO:
        return 2
    if s in TIER_MAINSTREAM:
        return 2
    if s in TIER_INFOBAE:
        return 1
    return 2


def get_scrape_frequency(source: str) -> int:
    """Devuelve cada cuántos ciclos se debe scrapear esta fuente.
    
    Returns:
        int: 1 = cada ciclo, 2 = cada 2 ciclos, etc.
    """
    from config import TIER_SCRAPE_FREQUENCY
    s = source.upper()
    if s in TIER_CABLES:
        return TIER_SCRAPE_FREQUENCY.get("cables", 1)
    if s in TIER_FACTCHECK:
        return TIER_SCRAPE_FREQUENCY.get("factcheck", 1)
    if s in TIER_MAINSTREAM:
        return TIER_SCRAPE_FREQUENCY.get("mainstream", 1)
    if s in TIER_COMUNITARIAS:
        return TIER_SCRAPE_FREQUENCY.get("comunitarias", 2)
    if s in TIER_ZO:
        return TIER_SCRAPE_FREQUENCY.get("zonawest", 3)
    if s in TIER_SECUNDARIAS:
        return TIER_SCRAPE_FREQUENCY.get("secundarias", 4)
    if s in TIER_INFOBAE:
        return TIER_SCRAPE_FREQUENCY.get("infobae", 1)
    return TIER_SCRAPE_FREQUENCY.get("default", 2)


# ══════════════════════════════════════════════════════════════════════════
# Índice de confianza por fuente (auto-aprendido)
# ══════════════════════════════════════════════════════════════════════════

SOURCE_CONFIDENCE = {
    "AP": 10, "EFE": 10, "NA": 10,
    "PRENSALATINA": 8,
    "BBCMUNDO": 9, "FRANCE24": 8, "DW": 8,
    "ALJAZEERA": 7, "XINHUA": 5, "TASS": 5,
    "GUARDIAN": 9, "KYODO": 7, "ANSA": 8, "DIPLOMAT": 7, "MIDDLEEASTEYE": 6,
    "LANACION": 7, "CLARIN": 7, "AMBITO": 7, "PERFIL": 7,
    "ELDIARIOAR": 6, "ELDESTAPE": 6, "LETRAP": 6, "TIEMPOAR": 5,
    "BAENEGOCIOS": 5, "PAGINA12": 5, "C5N": 5, "CRONICA": 5,
    "INFOBAE": 4,
    "ANRED": 7, "LAVACA": 7, "ANSOL": 7, "INFONEWS": 7,
    "FMENTRANSITO": 5, "UNMEDIO": 5, "LACIUDAD": 5, "DIOESTE": 4,
    "TIERRAVIVA": 4, "ELRESALTADOR": 4, "ELMEGAFONO": 3,
    "ZONANORTE": 2, "ANDIGITAL": 2, "VIVIELOESTE": 2,
    "ANTICIPOS": 2, "ZOESTE": 2, "OESTENOTI": 2, "PRIMPLANO": 2,
    "ITUZAINGODIGITAL": 2,
    "IPS_EN": 9, "IPS_NOTICIAS": 9,
    "INFOGREMIALES": 6, "LATFEM": 6, "MUNDOGREMIAL": 6,
    "PROGRESSIVEINTL": 6,
    "EUROPAPRESS": 5, "NODAL": 5,
    "RT": 3, "SPUTNIK": 2,
    "CHEQUEADO": 10,
}

CONFIDENCE_CACHE_PATH = os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    "confidence_cache.json",
)


def _load_confidence_cache() -> dict:
    try:
        with open(CONFIDENCE_CACHE_PATH, "r") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def _save_confidence_cache(cache: dict):
    try:
        with open(CONFIDENCE_CACHE_PATH, "w") as f:
            json.dump(cache, f, indent=2, ensure_ascii=False)
    except Exception:
        pass


def update_source_confidence(source_key: str, was_discarded: bool):
    s = source_key.upper()
    cache = _load_confidence_cache()
    entry = cache.setdefault(s, {"ajuste": 0, "total": 0, "discard": 0, "feedback": 0})
    entry["total"] += 1
    if was_discarded:
        entry["discard"] += 1
        ratio = entry["discard"] / max(entry["total"], 1)
        if ratio >= 0.6 and entry["total"] >= 5:
            entry["ajuste"] = max(entry.get("ajuste", 0) - 1, -5)
    elif entry["total"] >= 5:
        entry["ajuste"] = min(entry.get("ajuste", 0) + 0.5, 5)

    _save_confidence_cache(cache)


def penalizar_por_feedback(url: str | None = None, source_key: str | None = None):
    """Penaliza credibility basado en feedback de usuarios.
    
    Si un artículo fue reportado como basura, baja el score de su fuente.
    Si una fuente acumula muchos reportes en 24h, baja su score temporalmente.
    """
    cache = _load_confidence_cache()
    
    try:
        conn = sqlite3.connect(DB_PATH)
        if source_key:
            # Penalizar fuente completa por reportes recientes
            cur = conn.execute("""
                SELECT COUNT(*) FROM feedback f
                JOIN articles a ON f.url = a.url
                WHERE UPPER(a.source) = ?
                  AND f.created_at >= datetime('now', '-24 hours')
            """, (source_key.upper(),))
            count = cur.fetchone()[0]
            if count >= 3:
                entry = cache.setdefault(source_key.upper(), {"ajuste": 0, "total": 0, "discard": 0, "feedback": 0})
                entry["feedback"] = entry.get("feedback", 0) + 1
                entry["ajuste"] = max(entry.get("ajuste", 0) - 1, -5)
        elif url:
            # Penalizar la fuente de esa URL específica
            cur = conn.execute("SELECT source FROM articles WHERE url = ?", (url,))
            row = cur.fetchone()
            if row:
                penalizar_por_feedback(source_key=row[0])
        conn.close()
    except Exception:
        pass
    
    _save_confidence_cache(cache)


def get_source_confidence(source_key: str) -> int:
    s = source_key.upper()
    base = SOURCE_CONFIDENCE.get(s, 5)
    cache = _load_confidence_cache()
    ajuste = cache.get(s, {}).get("ajuste", 0)
    return int(max(1, min(10, base + ajuste)))


# ══════════════════════════════════════════════════════════════════════════
# Detector de contenido generado por IA
# ══════════════════════════════════════════════════════════════════════════

IA_GENERIC_PATTERNS = re.compile(
    r"(es importante destacar|cabe mencionar|en este sentido|"
    r"vale la pena señalar|no obstante|por otra parte|"
    r"es fundamental|es crucial|es relevante)",
    re.I,
)


def es_posible_ia(articulo: dict) -> float:
    """Devuelve 0-1. Si >= 0.6 se descarta automáticamente."""
    texto = _texto(articulo)
    if not texto or len(texto) < 60:
        return 0.0

    # Excepción: contenido con nombres de funcionarios públicos = probablemente real
    if re.search(
        r"(milei|adorni|kicillof|macri|bullrich|petri|"
        r"caputo|larreta|ritondo|pullaro|jalil|quintero|"
        r"katopodis|tolosa paz|de pedro|fernández\s+(alberto|aníbal)|"
        r"mass|grabois|moyano|baradel|"
        r"frigerio|bordet|eschi|valdés|"
        r"saenz|sad|suárez|corbacho|zorreguieta|"
        r"latorre|borrego|carrió|lousteau|"
        r"fujimori|keiko|bukele|lula\b|maduro|"
        r"trump|biden|putin|xi jinping|macron|scholz|"
        r"milei\s+(vet[oó]|firm[óo]|anunci[óo]|confirm[óo]|respald[óo])|"
        r"presidente\s+argentino|presidenta\s+argentina|"
        r"presidente\s+de\s+argentina)",
        texto, re.I):
        return 0.0

    sennales = 0
    total = 0

    entidades = len(re.findall(r'[A-Z][a-záéíóú]+(?:\s[A-Z][a-záéíóú]+)+', texto))
    if entidades < 2:
        sennales += 1
    total += 1

    numeros = len(re.findall(r'\d+[,.]?\d*', texto))
    if numeros < 1:
        sennales += 1
    total += 1

    if '"' not in texto and '«' not in texto and '\u201c' not in texto:
        sennales += 1
    total += 1

    gen_count = len(IA_GENERIC_PATTERNS.findall(texto))
    sennales += min(gen_count * 0.25, 1.0)

    oraciones = re.split(r'[.!?]', texto)
    if len(oraciones) >= 3:
        largos = [len(o.split()) for o in oraciones if o.strip()]
        if largos and (max(largos) - min(largos) <= 5):
            sennales += 1
    total += 1

    score = sennales / max(total, 1)

    source_score = get_source_confidence(articulo.get("source", "").upper())
    if source_score <= 3:
        score *= 1.3
    elif source_score >= 9:
        score *= 0.5

    return min(score, 1.0)


# ══════════════════════════════════════════════════════════════════════════
# Detector de propaganda política
# ══════════════════════════════════════════════════════════════════════════

TECNICAS_PROPAGANDA = {
    "lenguaje_emotivo": re.compile(
        r"escandalos[oa]|bochornos[oa]|nefast[oa]|héroe|tiran[oa]|dictadura",
        re.I,
    ),
    "etiquetado": re.compile(
        r"populista|comunist[oa]|fascista|casta|empobrecedor|zurd[oa]",
        re.I,
    ),
    "exageracion": re.compile(
        r"nunca\s+antes|históric[oa]|sin\s+precedentes|peor\s+de\s+la\s+historia",
        re.I,
    ),
    "generalizacion": re.compile(
        r"todos\s+saben|la\s+mayoría\s+quiere|los\s+argentinos\s+(piensan|quieren|saben|están)",
        re.I,
    ),
    "falso_equilibrio": re.compile(
        r"mienten\s+los\s+dos|tienen\s+razón\s+y\s+no",
        re.I,
    ),
    "autoridad_vaga": re.compile(
        r"expertos\s+aseguran|fuentes\s+(confiables|oficiales)\s+(aseguran|confirmaron|indicaron|señalaron)",
        re.I,
    ),
    "conspiracion": re.compile(
        r"no\s+te\s+cuentan|los\s+medios\s+no\s+dicen|la\s+verdad\s+que\s+esconden",
        re.I,
    ),
}


def es_propaganda(articulo: dict) -> list[str]:
    """Detecta técnicas de propaganda. Devuelve lista de técnicas encontradas."""
    texto = _texto(articulo)
    if not texto:
        return []

    encontradas = []
    for nombre, patron in TECNICAS_PROPAGANDA.items():
        if patron.search(texto):
            encontradas.append(nombre)

    return encontradas


# ══════════════════════════════════════════════════════════════════════════
# Taxonomia de desinformacion (Wardle & Derakhshan, 2017)
# ══════════════════════════════════════════════════════════════════════════
#
# Marco: Information Disorder (Council of Europe, 2017)
# 3 tipos: misinformation (falsa SIN intencion de danar),
#          disinformation (falsa CON intencion),
#          malinformation (verdadera pero usada para danar)
# 7 subtipos (Wardle, 2017):
#   1. Satira/parodia (no danina, pero confundible)
#   2. Contenido enganoso (uso enganoso de info real)
#   3. Impostor (suplantacion de fuentes genuinas)
#   4. Fabricado (100% falso, disenado para danar)
#   5. Conexion falsa (titular no coincide con contenido)
#   6. Contexto falso (info real, contexto falso)
#   7. Contenido manipulado (info/imagen manipulada)

MISINFO_TYPES = {
    "satira_parodia": re.compile(
        r"(barcelona|pais de boludos|todo magallanes|el destape.*humor|"
        r"noticia.*sat[ií]rica|ficci[óo]n period[ií]stica)",
        re.I,
    ),
    "contenido_enganoso": re.compile(
        r"(esto es (lo que|todo lo que|lo (?:que )?no (?:te )?(?:dijeron|contaron))|"
        r"la verdad sobre|lo que no (?:te )?(?:dicen|muestran|cuentan)|"
        r"los medios (?:no )?(?:quieren|ocultan|esconden))",
        re.I,
    ),
    "conexion_falsa": re.compile(
        r"(?:"
        r"impactante|imperdible|no vas a creer|"
        r"mir[aá] lo que (?:pas[óo]|descubrieron)|"
        r"lo (?:que |)(?:nunca|jam[aá]s) te (?:dijeron|contaron|mostraron)"
        r")",
        re.I,
    ),
    "contexto_falso": re.compile(
        r"(?:"
        r"reviv[ióo]|resucit[óo]|"
        r"imagen.*(?:hist[óo]rica|in[eé]dita|nunca antes vista)|"
        r"video.*(?:hist[óo]rico|filtrado|exclusivo)"
        r")",
        re.I,
    ),
}


def clasificar_desinformacion(articulo: dict) -> dict:
    """Clasifica el tipo de desinformacion segun Wardle (2017).
    
    Returns:
        Dict con:
        - 'tipo': str | None (el tipo de desinformacion detectado)
        - 'detalles': list[str] (patrones que matchearon)
        - 'subtype': str (misinformation / disinformation / malinformation)
        - 'severidad': int (0-5, 5=maxima alarma)
    """
    texto = _texto(articulo)
    if not texto:
        return {"tipo": None, "detalles": [], "subtype": None, "severidad": 0}

    fuente = articulo.get("source", "").upper()

    # Excepcion: fuentes satiricas conocidas
    if fuente == "BARCELONA":
        return {
            "tipo": "satira_parodia",
            "detalles": ["Fuente satirica conocida"],
            "subtype": "misinformation",
            "severidad": 1,
        }

    encontradas = []
    for tipo, patron in MISINFO_TYPES.items():
        if patron.search(texto):
            encontradas.append(tipo)

    if not encontradas:
        return {"tipo": None, "detalles": [], "subtype": None, "severidad": 0}

    # Determinar subtipo y severidad
    severidad_map = {
        "satira_parodia": (1, "misinformation"),
        "contenido_enganoso": (3, "disinformation"),
        "conexion_falsa": (2, "disinformation"),
        "contexto_falso": (4, "disinformation"),
        "impostor": (5, "disinformation"),
        "fabricado": (5, "disinformation"),
        "manipulado": (4, "malinformation"),
    }

    max_sev = 0
    main_tipo = encontradas[0]
    main_subtype = "disinformation"
    for t in encontradas:
        sev, sub = severidad_map.get(t, (0, "disinformation"))
        if sev > max_sev:
            max_sev = sev
            main_tipo = t
            main_subtype = sub

    return {
        "tipo": main_tipo,
        "detalles": encontradas,
        "subtype": main_subtype,
        "severidad": max_sev,
    }


# ══════════════════════════════════════════════════════════════════════════
# Source credibility scoring (mejorado)
# ══════════════════════════════════════════════════════════════════════════
#
# Escala 0-10 combinando:
# - Base fija por fuente (SOURCE_CONFIDENCE)
# - Ajuste dinamico por historial de descartes (confidence_cache)
# - Tipo de fuente (wire > mainstream > comunitarias)
# - Penalizacion por clickbait/propaganda detectada

RELIABILITY_TIERS = {
    "wire": {"fuentes": TIER_CABLES_ES, "base": 9},
    "factcheck": {"fuentes": TIER_FACTCHECK, "base": 10},
    "wire_en": {"fuentes": TIER_CABLES_EN, "base": 7},
    "mainstream": {"fuentes": TIER_MAINSTREAM, "base": 6},
    "comunitarias": {"fuentes": TIER_COMUNITARIAS, "base": 5},
    "zo": {"fuentes": TIER_ZO, "base": 3},
    "infobae": {"fuentes": TIER_INFOBAE, "base": 3},
    "secundarias": {"fuentes": TIER_SECUNDARIAS, "base": 2},
}


def get_credibility_score(articulo: dict) -> dict:
    """Calcula score de credibilidad compuesto para un articulo.
    
    Considera: confianza base de la fuente + ajuste historico
    + penalizaciones por contenido detectado.
    
    Returns:
        Dict con:
        - 'score': float (0-10)
        - 'tier': str
        - 'penalties': list[str]
        - 'source_confidence': int
    """
    source = articulo.get("source", "").upper()
    penalties = []

    # Base: confianza de fuente
    base = get_source_confidence(source)

    # Penalizaciones
    if es_clickbait(articulo):
        base -= 1
        penalties.append("clickbait")

    if es_publinota(articulo):
        base -= 2
        penalties.append("publinota")

    if es_posible_ia(articulo) >= 0.6:
        base -= 2
        penalties.append("posible_ia")

    propagandas = es_propaganda(articulo)
    if propagandas:
        base -= min(len(propagandas) * 0.5, 2)
        penalties.append(f"propaganda:{','.join(propagandas)}")

    # Bonus por ser wire
    if source in TIER_CABLES_ES:
        base += 1
    elif source in TIER_CABLES_EN:
        base += 0.5

    # Determinar tier
    tier = "desconocida"
    for name, info in RELIABILITY_TIERS.items():
        if source in info["fuentes"]:
            tier = name
            break

    return {
        "score": round(max(0, min(10, base)), 1),
        "tier": tier,
        "penalties": penalties,
        "source_confidence": get_source_confidence(source),
    }


# ══════════════════════════════════════════════════════════════════════════
# Blindspot detection (Ground News-style)
# ══════════════════════════════════════════════════════════════════════════
#
# Detecta temas que estan siendo cubiertos por fuentes comunitarias/alternativas
# pero NO por el mainstream (Clarin, La Nacion, Pagina12, Infobae).
# 
# Inspirado en el "Blindspot" de Ground News: muestra qué lado del espectro
# NO está cubriendo una noticia.

BLINDSPOT_MAINSTREAM = TIER_MAINSTREAM | TIER_INFOBAE
BLINDSPOT_ALTERNATIVAS = TIER_COMUNITARIAS | {"NODAL", "PRENSALATINA", "IPS_EN", "IPS_NOTICIAS"}


def detectar_blindspots(articulos: list[dict], horas: int = 72) -> list[dict]:
    """Detecta temas cubiertos por alternativas pero no por mainstream.
    
    Optimizado: una sola conexion SQL, consultas agrupadas con IN,
    sin N×M queries individuales.
    
    Args:
        articulos: Lista de artículos (tipicamente de las últimas N horas)
        horas: Ventana de tiempo para buscar cobertura
    
    Returns:
        Lista de dicts con:
        - 'titulo': str (titulo representativo)
        - 'fuente_alternativa': str (fuente que lo cubre)
        - 'tema': str (keywords del tema)
        - 'mainstream_ausente': bool
        - 'fuentes_mainstream': list[str] (fuentes mainstream que lo cubren, si alguna)
    """
    desde = (datetime.now() - timedelta(hours=horas)).isoformat()
    blindspots = []
    mainstream_list = sorted(BLINDSPOT_MAINSTREAM)
    placeholders = ",".join("?" for _ in mainstream_list)
    url_exclude = SQL_URL_EXCLUDE.strip()

    try:
        conn = sqlite3.connect(DB_PATH)
        for art in articulos:
            source = art.get("source", "").upper()

            # Solo evaluar desde fuentes alternativas
            if source not in BLINDSPOT_ALTERNATIVAS:
                continue

            terminos = _extraer_terminos_clave(art.get("title", ""))
            if len(terminos) < 2:
                continue

            # Buscar si el mainstream cubre el mismo tema: una sola query con IN
            like_clauses = " AND ".join(f"title LIKE ?" for _ in terminos)
            params = [f"%{t}%" for t in terminos] + mainstream_list + [desde]
            cur = conn.execute(f"""
                SELECT DISTINCT source FROM articles
                WHERE {like_clauses}
                  AND source IN ({placeholders})
                  AND scraped_at >= ?
                  AND {url_exclude}
            """, params)
            mainstream_sources = [row[0] for row in cur.fetchall()]

            if not mainstream_sources:
                blindspots.append({
                    "titulo": art.get("title", ""),
                    "fuente_alternativa": source,
                    "tema": ", ".join(terminos[:3]),
                    "mainstream_ausente": True,
                    "fuentes_mainstream": [],
                })
        conn.close()
    except Exception:
        pass

    return blindspots
