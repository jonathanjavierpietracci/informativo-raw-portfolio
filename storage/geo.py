import re
import unicodedata

from classifier.geo_data import GEO_AR

# ── spaCy NER (optional, graceful degradation) ──────────────────────────

_nlp = None


def _get_nlp():
    """Lazy-load spaCy Spanish model. Returns None if not installed."""
    global _nlp
    if _nlp is None:
        try:
            import spacy
            _nlp = spacy.load("es_core_news_sm")
        except (ImportError, OSError):
            _nlp = None
    return _nlp


def _ner_geo_entities(text: str) -> list[dict]:
    """Extract geographic entities using spaCy NER.
    
    Returns list of dicts with 'text' (entity text) and 'label' (LOC, MISC, etc.)
    Empty list if spaCy unavailable or no entities found.
    """
    nlp = _get_nlp()
    if nlp is None:
        return []
    doc = nlp(text)
    return [
        {"text": ent.text.strip(), "label": ent.label_}
        for ent in doc.ents
        if ent.label_ in ("LOC", "MISC") and len(ent.text.strip()) > 2
    ]


# ── Normalization helpers ────────────────────────────────────────────────


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text)
    text = text.encode("ascii", "ignore").decode("ascii")
    return text.lower()


def _keywords(text: str) -> list[str]:
    norm = _normalize(text)
    return re.findall(r"[a-zA-Z]+", norm)


# Module-level cached lookup indexes (built once on first use)
_LOOKUP_CACHE = None


def _build_lookup_indexes():
    """Build normalized lookup dicts for localidades, partidos, provincias.
    
    Cached at module level after first call — ~60 entries total, negligible
    memory cost, avoids rebuilding on every article.
    """
    global _LOOKUP_CACHE
    if _LOOKUP_CACHE is not None:
        return _LOOKUP_CACHE
    
    localidades_rev = {}
    for loc_name, loc_info in GEO_AR["localidades"].items():
        key = _normalize(loc_name)
        localidades_rev[key] = {"localidad": loc_name, **loc_info}

    partidos_rev = {}
    for part_name, part_info in GEO_AR["partidos"].items():
        key = _normalize(part_name.split("/")[0].strip())
        partidos_rev[key] = {"partido": part_name, **part_info}

    provincias_rev = {}
    for prov_name, iso in GEO_AR["provincias"].items():
        key = _normalize(prov_name)
        provincias_rev[key] = {"provincia": prov_name, "iso": iso}

    _LOOKUP_CACHE = (localidades_rev, partidos_rev, provincias_rev)
    return _LOOKUP_CACHE


SOURCE_GEO = {
    "UNMEDIO": {"nivel": "partido", "partido": "Morón"},
    "VIVIELOESTE": {"nivel": "zona", "partido": "Zona Oeste"},
    "ANTICIPOS": {"nivel": "partido", "partido": "Morón"},
    "ZOESTE": {"nivel": "partido", "partido": "Morón"},
    "OESTENOTI": {"nivel": "partido", "partido": "Merlo"},
    "PRIMPLANO": {"nivel": "partido", "partido": "Morón"},
    "DIOESTE": {"nivel": "partido", "partido": "Morón"},
    "NA": {"nivel": "pais"},
    "AP": {"nivel": "mundo"},
    "EFE": {"nivel": "mundo"},
}


def _match_ner_entity(entities: list[dict]) -> dict | None:
    """Try to match NER entities against the geo gazetteer.
    
    Returns a classification dict (same shape as classify_geo returns)
    if a match is found, or None.
    """
    localidades_rev, partidos_rev, provincias_rev = _build_lookup_indexes()
    
    for ent in entities:
        norm = _normalize(ent["text"])
        
        # Check localidades first (most specific)
        if norm in localidades_rev:
            info = localidades_rev[norm]
            partido = info["partido"]
            result = {
                "nivel": "localidad",
                "localidad": info["localidad"],
                "pais": "AR",
            }
            if partido in GEO_AR["partidos"]:
                result["partido"] = partido
                prov = GEO_AR["partidos"][partido]["provincia"]
                result["provincia"] = prov
                result["iso_provincia"] = GEO_AR["provincias"][prov]
            return result
        
        # Check partidos
        if norm in partidos_rev:
            info = partidos_rev[norm]
            result = {
                "nivel": "partido",
                "partido": info["partido"],
                "provincia": info["provincia"],
                "iso_provincia": info["iso"],
                "pais": "AR",
            }
            return result
        
        # Check provincias
        if norm in provincias_rev:
            info = provincias_rev[norm]
            result = {
                "nivel": "provincia",
                "provincia": info["provincia"],
                "iso_provincia": info["iso"],
                "pais": "AR",
            }
            return result
    
    return None


def classify_geo(title: str, preview: str, source: str) -> dict:
    """Clasifica geográficamente un artículo.
    
    Usa dos estrategias en orden:
    1. NER con spaCy (si está disponible) — mejor para entidades multi-palabra
    2. Keyword matching contra el gazetteer — fallback robusto
    3. Source-level default — fallback final por fuente conocida
    """
    base = SOURCE_GEO.get(source, {"nivel": "mundo"})
    text = f"{title} {preview}"

    # ── Strategy 1: NER pass ─────────────────────────────────────────
    ner_entities = _ner_geo_entities(text)
    ner_result = _match_ner_entity(ner_entities)
    if ner_result and ner_result.get("nivel") in ("localidad", "partido", "provincia"):
        ner_result["nivel"] = min(ner_result["nivel"], base.get("nivel", "mundo"), key=_nivel_order)
        # Merge source-level partido if NER only found higher level
        if ner_result["nivel"] == "provincia" and base.get("partido"):
            ner_result["nivel"] = "partido"
            ner_result["partido"] = base["partido"]
            if base["partido"] in GEO_AR["partidos"]:
                prov = GEO_AR["partidos"][base["partido"]]["provincia"]
                ner_result["provincia"] = prov
                ner_result["iso_provincia"] = GEO_AR["provincias"][prov]
        return ner_result

    # ── Strategy 2: Keyword matching (usando cache module-level) ──────
    words = set(_keywords(text))

    result = {
        "nivel": base.get("nivel", "mundo"),
        "pais": "AR",
    }

    localidades_rev, partidos_rev, provincias_rev = _build_lookup_indexes()

    found_localidad = None
    for word in words:
        if word in localidades_rev:
            found_localidad = localidades_rev[word]
            break

    if found_localidad:
        result["nivel"] = "localidad"
        result["localidad"] = found_localidad["localidad"]
        partido = found_localidad["partido"]
        if partido in GEO_AR["partidos"]:
            result["partido"] = partido
            prov = GEO_AR["partidos"][partido]["provincia"]
            result["provincia"] = prov
            result["iso_provincia"] = GEO_AR["provincias"][prov]
        return result

    found_partido = None
    for word in words:
        if word in partidos_rev:
            found_partido = partidos_rev[word]
            break

    if found_partido:
        result["nivel"] = min(result["nivel"], "partido", key=_nivel_order)
        result["partido"] = found_partido["partido"]
        prov = found_partido["provincia"]
        result["provincia"] = prov
        result["iso_provincia"] = found_partido["iso"]
        return result

    for word in words:
        if word in provincias_rev:
            info = provincias_rev[word]
            result["nivel"] = min(result["nivel"], "provincia", key=_nivel_order)
            result["provincia"] = info["provincia"]
            result["iso_provincia"] = info["iso"]
            return result

    # ── Strategy 3: Source-level fallback ────────────────────────────
    if base.get("partido"):
        result["nivel"] = "partido"
        result["partido"] = base["partido"]
        if base["partido"] in GEO_AR["partidos"]:
            prov = GEO_AR["partidos"][base["partido"]]["provincia"]
            result["provincia"] = prov
            result["iso_provincia"] = GEO_AR["provincias"][prov]
    elif base.get("nivel") == "pais":
        result["nivel"] = "pais"
        result["pais"] = "AR"
    elif base.get("nivel") == "mundo":
        result["nivel"] = "mundo"
        result["pais"] = ""

    return result


def _nivel_order(n):
    order = {"localidad": 0, "partido": 1, "provincia": 2, "pais": 3, "zona": 1, "mundo": 4}
    return order.get(n, 5)
