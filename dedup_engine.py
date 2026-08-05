"""
dedup_engine.py — Clustering híbrido de artículos por tema.

Agrupa artículos que cubren la misma noticia usando:
1. Overlap de términos clave (vía _extraer_terminos_clave)
2. Coincidencia de entidades nombradas (personas, lugares, orgs)
3. Misma fuente + mismo tema

Zero dependencias externas. Zero gasto de tokens.

Uso:
    from dedup_engine import cluster_articles, merge_cluster
    clusters = cluster_articles(articles)
    merged = [merge_cluster(c) for c in clusters]
"""

import re

from filter_engine import _extraer_terminos_clave, get_credibility_score, TIER_CABLES


# ── Mapa de sinónimos para términos económicos/políticos comunes ──────────
# Sin instalar WordNet ni nada. Solo los pares que aparecen en el corpus.
_SINONIMOS = {
    "dólar": {"dolar", "tipo", "cambio", "blue", "moneda", "divisa"},
    "dolar": {"dólar", "tipo", "cambio", "blue", "moneda", "divisa"},
    "blue": {"dólar", "dolar", "paralelo", "informal"},
    "paralelo": {"blue", "informal", "dólar", "dolar"},
    "inflación": {"inflacion", "precios", "costo", "IPC"},
    "inflacion": {"inflación", "precios", "costo", "IPC"},
    "milei": {"presidente", "gobierno", "libertarios"},
    "presidente": {"milei", "gobierno", "javier"},
    "gobierno": {"milei", "presidente", "libertarios", "oficialismo"},
    "veto": {"vetó", "vetar", "rechazó", "observó"},
    "vetó": {"veto", "vetar", "rechazó"},
    # Conjugaciones verbales y sinónimos semánticos (Julio 2026)
    "renunció": {"renuncia", "renunciar", "dimitir", "dimitió"},
    "renuncia": {"renunció", "renunciar", "dimitir", "dimitió"},
    "dejar": {"dejó", "abandonó", "abandonar"},
    "dejó": {"dejar", "abandonó", "abandonar"},
    "designó": {"designado", "designación", "nombró", "nombramiento", "confirmó"},
    "designación": {"designó", "designado", "nombró", "nombramiento"},
    "confirmó": {"confirmado", "designó", "ratificó"},
    "nombró": {"designó", "designación", "nombramiento"},
    "asume": {"asumió", "asumir"},
    "asumió": {"asume", "asumir"},
    "declara": {"declaró", "decreta", "decretó"},
    "decreta": {"declara", "decretó", "declaró"},
    "salió": {"salida", "dejó", "dejar"},
    "salida": {"salió", "dejó"},
    "oficializó": {"oficializaron", "formalizó"},
}


def _expandir_sinonimos(terminos: set[str]) -> set[str]:
    """Expande términos con sus sinónimos conocidos."""
    expandidos = set(terminos)
    for t in terminos:
        if t in _SINONIMOS:
            expandidos.update(_SINONIMOS[t])
    return expandidos


def _mismos_terminos(a: set[str], b: set[str]) -> tuple[int, set[str]]:
    """Cuenta términos compartidos incluyendo sinónimos."""
    base = a & b
    n_base = len(base)
    
    # Expandir con sinónimos
    a_exp = _expandir_sinonimos(a)
    b_exp = _expandir_sinonimos(b)
    con_sinonimos = a & b_exp | b & a_exp
    n_total = len(con_sinonimos)
    
    return max(n_base, n_total), con_sinonimos
# Captura palabras con mayúscula inicial que NO sean:
#   - Inicio de oración
#   - Stopwords comunes en español
#   - Cargos/palabras genéricas

# Patrón simple para palabras con mayúscula inicial
# (sin lookbehind, que requiere ancho fijo)
_WORD_PATTERN = re.compile(r'\b[A-Z][a-záéíóúñ]+(?:\s[A-Z][a-záéíóúñ]+)?\b')

_ENTITY_BLACKLIST = {
    "El", "La", "Los", "Las", "Un", "Una", "En", "Por", "Para",
    "Con", "Sin", "Entre", "Sobre", "Tras", "Durante", "Mediante",
    "Cómo", "Cuándo", "Dónde", "Quién", "Qué", "Cuál",
    "Este", "Esta", "Estos", "Estas", "Ese", "Esa", "Esos", "Esas",
    "Su", "Sus", "Tu", "Mis", "Tus",
    "No", "Ni", "Ya", "Más", "Menos", "Muy", "Tan", "Tanto",
    "Ayer", "Hoy", "Mañana", "Ahora", "Siempre", "Nunca", "Ya",
    "Todo", "Toda", "Todos", "Todas", "Cada", "Varios", "Varias",
    "Hay", "Está", "Están", "Fue", "Era", "Son", "Será", "Es",
    "Al", "Del", "Les", "Algo", "Nada",
    "Así", "Allí", "Allá", "Aquí", "Ahí",
    "Sólo", "Solo", "Aún", "Aun",
}


def _extraer_entidades(texto: str) -> set[str]:
    """Extrae entidades nombradas de un texto usando mayúsculas como heurística.
    
    Esto atrapa nombres propios como "Milei", "Kicillof", "Buenos Aires",
    "Clarín", "ANRed", etc. Sin depender de un NER externo.
    Filtra palabras al inicio de oración y blacklist de cargos genéricos.
    """
    if not texto:
        return set()
    
    # Encontrar todas las palabras con mayúscula
    candidatos = _WORD_PATTERN.findall(texto)
    
    # Identificar posiciones de inicio de oración
    # (después de .!? o al inicio del texto)
    oraciones = re.split(r'(?<=[.!?])\s+', texto)
    inicio_oracion: set[str] = set()
    pos = 0
    for oracion in oraciones:
        m = _WORD_PATTERN.search(oracion)
        if m:
            inicio_oracion.add(m.group().lower())
    
    entidades = set()
    for c in candidatos:
        c = c.strip()
        if len(c) < 3:
            continue
        cl = c.lower()
        # Saltar solo palabras que típicamente NO son entidades al inicio de oración
        # (artículos, demostrativos, preposiciones, conjunciones)
        if cl in inicio_oracion and cl in {
            "el", "la", "los", "las", "un", "una", "unos", "unas",
            "este", "esta", "estos", "estas", "ese", "esa", "esos", "esas",
            "su", "sus", "mi", "tu", "mis",
            "hay", "fue", "era", "son", "será",
            "al", "del", "por", "para", "con", "sin", "entre",
            "cómo", "cuándo", "dónde", "qué",
            "no", "ni", "ya", "más", "muy",
            "todo", "toda", "todos", "todas", "cada", "varios",
        }:
            continue
        if c in _ENTITY_BLACKLIST:
            continue
        # Cargos/palabras comunes que aparecen en mayúscula en títulos
        if cl in {
            "gobierno", "presidente", "ministro", "ministra", "nacional",
            "provincial", "municipal", "general", "social", "público",
            "argentina", "argentino", "capital", "federal", "justicia",
            "seguridad", "salud", "educación", "trabajo", "economía",
            "congreso", "senado", "diputados", "legislatura",
            "marcha", "paro", "movilización",
            # Nombres de pila comunes (no discriminan temas)
            "javier", "manuel", "nicolás", "nicolas", "carlos",
            "martín", "martin", "josé", "jose", "maría", "maria",
            "juan", "pedro", "pablo", "luis", "diego", "andrés",
            "andres", "fernando", "alejandro", "gabriel", "miguel",
            "rafael", "ricardo", "guillermo", "alberto", "rodrigo",
            "camila", "valentina", "lautaro",
            "jorge", "marcelo", "sergio", "oscar", "walter",
            "hector", "claudio", "raul", "adrian", "mauricio",
            "esteban", "dario", "mario", "hugo", "ruben",
            "federico", "sebastian", "emiliano", "leonardo",
            "donald", "joe", "joe biden",
        }:
            continue
        entidades.add(cl)
    return entidades


def _extraer_terminos_completos(articulo: dict) -> set[str]:
    """Extrae términos clave de TÍTULO + PREVIEW para mejor matching."""
    titulo = (articulo.get("title") or "").strip()
    preview = (articulo.get("preview") or "").strip()
    
    # Términos del título (vía la función ya existente y testeada)
    terminos = set(_extraer_terminos_clave(titulo))
    
    # Unir stopwords de preview + news_stopwords para filtrar también términos del título
    stopwords_basicas = {
        "un", "una", "unos", "unas", "el", "la", "los", "las",
        "de", "del", "en", "por", "para", "con", "sin", "sobre",
        "y", "e", "o", "u", "a", "ante", "bajo", "entre",
        "que", "como", "se", "su", "sus", "lo", "le", "les",
        "no", "ni", "es", "fue", "era", "al", "del",
        "este", "esta", "esto", "estos", "estas",
        "más", "menos", "muy", "tan", "tanto",
        "hay", "hace", "hizo", "tras", "luego", "después",
        "todo", "toda", "todos", "todas", "cada",
        "tiene", "tenía", "tienen", "puede", "podría",
        "dijo", "señaló", "indicó", "afirmó", "expresó",
        "además", "también", "sino", "embargo",
    }
    news_stopwords = {
        "gobierno", "presidente", "nacional", "ministro", "ministra",
        "argentina", "argentino", "provincia", "provincial",
        "municipal", "municipio", "capital", "federal",
        "congreso", "senado", "diputados", "legislatura",
        "justicia", "seguridad", "salud", "educación",
        "trabajo", "economía", "política", "político",
        "social", "público", "general", "oficial",
        "país", "estado", "nación", "gobiernos",
        "años", "millones", "miles", "pesos", "dólares",
        "parte", "lugar", "momento", "forma", "medio",
        "nuevo", "nueva", "nuevos", "nuevas",
        "gran", "grandes", "mayor", "menor",
        "primera", "primero", "primeros",
        "última", "último", "últimos",
        "durante", "mediante", "respecto",
        "informó", "informaron", "anunció", "confirmó",
        "adelantó", "aseguró", "destacó", "manifestó",
        "realizó", "realizar", "presentó", "presentar",
        "participó", "participar", "desarrolló",
        "encuentra", "encuentran", "mantiene", "mantienen",
        "así", "través", "junto", "contra",
        "desde", "hasta", "entre", "según",
        "serie", "tipo", "sector", "área", "zona",
        "viernes", "sábado", "domingo", "lunes",
        "martes", "miércoles", "jueves",
        # Geográficos/políticos genéricos
        "unidos", "estados", "donald",
    }
    all_stopwords = stopwords_basicas | news_stopwords
    
    # Filtrar términos del título que sean news_stopwords
    terminos = {t for t in terminos if t not in all_stopwords}
    
    # + términos adicionales del preview (palabras relevantes > 5 letras)
    if preview:
        palabras = re.findall(r"[a-záéíóúñ]+", preview.lower())
        preview_terms = {
            p for p in palabras
            if len(p) > 5 and p not in all_stopwords
        }
        terminos.update(preview_terms)
    
    return terminos


def similitud_articulos(a: dict, b: dict) -> tuple[bool, float]:
    """Determina si dos artículos cubren el mismo tema.
    
    Criterio híbrido con sinónimos:
    - ≥2 términos (incluyendo sinónimos) → mismo tema
    - ≥1 término + ≥1 entidad nombrada compartida → mismo tema
    - ≥2 entidades nombradas compartidas → mismo tema
    - Misma fuente + ≥1 término compartido → mismo tema
    
    Returns:
        (es_mismo_tema, confianza) 0-1
    """
    terminos_a = _extraer_terminos_completos(a)
    terminos_b = _extraer_terminos_completos(b)
    
    # Overlap con sinónimos
    n_compartidos, compartidos = _mismos_terminos(terminos_a, terminos_b)
    
    # Entidades nombradas
    texto_a = f"{a.get('title', '')} {a.get('preview', '')}"
    texto_b = f"{b.get('title', '')} {b.get('preview', '')}"
    ent_a = _extraer_entidades(texto_a)
    ent_b = _extraer_entidades(texto_b)
    ent_compartidas = ent_a & ent_b
    n_ent = len(ent_compartidas)
    
    # Decisión híbrida
    if n_compartidos >= 3:
        confianza = min(0.5 + n_compartidos * 0.15, 1.0)
        return True, confianza
    
    if n_compartidos >= 2 and n_ent >= 2:
        return True, 0.6
    
    if n_ent >= 3:
        return True, 0.55
    
    # Misma fuente: solo aplica para cables (pueden dividir una noticia en dos)
    source_a = a.get("source", "").upper()
    source_b = b.get("source", "").upper()
    if source_a == source_b and source_a in TIER_CABLES and n_compartidos >= 3:
        return True, 0.5
    
    return False, 0.0


def cluster_articles(articles: list[dict]) -> list[list[dict]]:
    """Agrupa artículos en clusters por tema (star clustering).
    
    Cada artículo no asignado se convierte en centro de un cluster.
    Los demás se agrupan SOLO si matchean DIRECTAMENTE con el centro.
    Esto evita la transitividad (A→B→C pero A¬→C no forman cluster ternario).
    
    Args:
        articles: Lista de artículos
    Returns:
        Lista de clusters (cada cluster es una lista de artículos relacionados)
    """
    n = len(articles)
    if n <= 1:
        return [[a] for a in articles]
    
    # Pre-computar matriz de similitud (triangular superior)
    match_matrix: list[list[bool]] = [[False] * n for _ in range(n)]
    for i in range(n):
        for j in range(i + 1, n):
            match, _ = similitud_articulos(articles[i], articles[j])
            if match:
                match_matrix[i][j] = True
                match_matrix[j][i] = True
    
    # Ordenar por score descendente (mejores artículos como centros)
    scored = [(i, _score_articulo(articles[i])) for i in range(n)]
    scored.sort(key=lambda x: -x[1])
    
    asignado = [False] * n
    clusters: list[list[dict]] = []
    
    for idx, _ in scored:
        if asignado[idx]:
            continue
        # Nuevo cluster con este artículo como centro
        centro = idx
        cluster = [articles[centro]]
        asignado[centro] = True
        
        # Agregar solo los que matchean DIRECTAMENTE con el centro
        for j in range(n):
            if not asignado[j] and match_matrix[centro][j]:
                cluster.append(articles[j])
                asignado[j] = True
        
        clusters.append(cluster)
    
    return clusters


def _score_articulo(a: dict) -> float:
    """Score para elegir el artículo principal de un cluster.
    
    Combina credibilidad de la fuente con longitud del preview.
    """
    cred = get_credibility_score(a)["score"]
    preview_len = len((a.get("preview") or "").strip())
    return cred * max(preview_len, 1)


def merge_cluster(cluster: list[dict]) -> dict:
    """Fusiona un cluster de artículos en uno solo.
    
    El artículo principal es el de mayor credibility × preview_length.
    Los demás se listan como fuentes adicionales.
    El preview se toma del artículo con más contenido (no necesariamente el primary).
    
    Args:
        cluster: Lista de artículos del mismo tema
    
    Returns:
        Un solo artículo con metadatos del cluster
    """
    if len(cluster) == 1:
        result = dict(cluster[0])
        result["_merged"] = False
        result["_cluster_size"] = 1
        return result
    
    # Ordenar por score descendente
    cluster_sorted = sorted(cluster, key=_score_articulo, reverse=True)
    primary = dict(cluster_sorted[0])
    
    # Recolectar fuentes, IDs y previews
    all_sources: list[str] = []
    all_ids: list[int] = []
    previews: list[str] = []
    
    for a in cluster_sorted:
        s = a.get("source", "").upper()
        if s and s not in all_sources:
            all_sources.append(s)
        all_ids.append(a.get("id", 0))
        p = (a.get("preview") or "").strip()
        if p and len(p) > 30:
            previews.append(p)
    
    # Elegir el mejor preview (el más completo, no necesariamente del primary)
    if previews:
        best_preview = max(previews, key=len)
        preview_actual = (primary.get("preview") or "").strip()
        if len(best_preview) > len(preview_actual) + 20:  # al menos 20 chars mejor
            primary["preview"] = best_preview
    
    # Armar campo source multi-fuente para el formateador
    # El formateador hace .split(", ") sobre source, así que funciona
    primary["source"] = ", ".join(all_sources)
    
    # Metadata del cluster
    primary["_merged"] = True
    primary["_cluster_size"] = len(cluster)
    primary["_cluster_sources"] = all_sources
    primary["_cluster_ids"] = all_ids
    
    return primary
