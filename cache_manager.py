"""
Cache Manager for noticias-raw.

Extiende el confidence_cache.json para cubrir:
- Resultados de clasificacion (geo + topic) por article ID
- Resultados de preview enrichment por article ID
- Resultados de consultas frecuentes por hash

In-memory cache con persistencia diferida a JSON.
Carga una vez al primer acceso, escribe al disco cada N mutaciones.
"""

import json
import os
import time
import hashlib
import logging

logger = logging.getLogger(__name__)

CACHE_DIR = os.path.dirname(os.path.abspath(__file__))
CACHE_PATH = os.path.join(CACHE_DIR, "article_cache.json")

# TTLs por tipo de cache (en segundos)
DEFAULT_TTL = {
    "classification": 86400,     # 24h
    "preview": 3600,             # 1h
    "query": 300,                # 5min
    "source_confidence": 86400,  # 24h
}

# Flusheo diferido: escribe a disco cada N mutaciones
_FLUSH_INTERVAL = 10

# Estado interno en memoria
_cache: dict | None = None
_dirty = False
_write_count = 0


def _ensure_loaded():
    """Carga el cache desde JSON una sola vez (lazy)."""
    global _cache
    if _cache is not None:
        return
    try:
        with open(CACHE_PATH, "r") as f:
            _cache = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        _cache = {}


def _maybe_flush():
    """Escribe a disco si hay cambios pendientes y pasó el intervalo."""
    global _dirty, _write_count
    if not _dirty:
        return
    _write_count += 1
    if _write_count >= _FLUSH_INTERVAL:
        _flush()


def _flush():
    """Fuerza escritura a disco."""
    global _dirty, _write_count
    if not _dirty:
        return
    try:
        with open(CACHE_PATH, "w") as f:
            json.dump(_cache, f, indent=2, ensure_ascii=False)
        _dirty = False
        _write_count = 0
    except Exception as e:
        logger.error("Error saving cache: %s", e)


def _key_expired(entry: dict, ttl: int) -> bool:
    return time.time() - entry.get("cached_at", 0) > ttl


# ── Classification cache ──────────────────────────────────────────────

def get_cached_classification(article_id: int) -> dict | None:
    """Return cached classification dict for article_id, or None if missing/expired."""
    _ensure_loaded()
    entry = _cache.get("classification", {}).get(str(article_id))
    if entry and not _key_expired(entry, DEFAULT_TTL["classification"]):
        return entry.get("data")
    return None


def set_cached_classification(article_id: int, classification: dict):
    """Cache classification result for article_id."""
    global _dirty
    _ensure_loaded()
    _cache.setdefault("classification", {})[str(article_id)] = {
        "data": classification,
        "cached_at": time.time(),
    }
    _dirty = True
    _maybe_flush()


# ── Preview enrichment cache ──────────────────────────────────────────

def get_cached_preview(article_id: int) -> str | None:
    """Return cached enriched preview, or None if missing/expired."""
    _ensure_loaded()
    entry = _cache.get("preview", {}).get(str(article_id))
    if entry and not _key_expired(entry, DEFAULT_TTL["preview"]):
        return entry.get("data")
    return None


def set_cached_preview(article_id: int, preview: str):
    """Cache enriched preview for article_id."""
    global _dirty
    _ensure_loaded()
    _cache.setdefault("preview", {})[str(article_id)] = {
        "data": preview,
        "cached_at": time.time(),
    }
    _dirty = True
    _maybe_flush()


# ── Query cache (by SQL hash) ─────────────────────────────────────────

def _query_hash(sql: str, params: tuple) -> str:
    return hashlib.md5((sql + str(params)).encode()).hexdigest()


def get_cached_query(sql: str, params: tuple) -> list[dict] | None:
    """Return cached query result, or None if missing/expired."""
    _ensure_loaded()
    h = _query_hash(sql, params)
    entry = _cache.get("query", {}).get(h)
    if entry and not _key_expired(entry, DEFAULT_TTL["query"]):
        return entry.get("data")
    return None


def set_cached_query(sql: str, params: tuple, result: list[dict]):
    """Cache query result by hash. LRU eviction at 50 entries."""
    global _dirty
    _ensure_loaded()
    h = _query_hash(sql, params)
    _cache.setdefault("query", {})[h] = {
        "data": result,
        "cached_at": time.time(),
    }
    # Keep query cache small — max 50 entries LRU
    qcache = _cache["query"]
    if len(qcache) > 50:
        oldest = sorted(qcache.keys(), key=lambda k: qcache[k].get("cached_at", 0))[:20]
        for k in oldest:
            del qcache[k]
    _dirty = True
    _maybe_flush()


# ── Cache maintenance ─────────────────────────────────────────────────

def clean_expired():
    """Remove all expired entries from the cache. Flushes to disk."""
    global _dirty
    _ensure_loaded()
    now = time.time()
    cleaned = 0
    for section, ttl_key in [
        ("classification", "classification"),
        ("preview", "preview"),
        ("query", "query"),
    ]:
        ttl = DEFAULT_TTL.get(ttl_key, 3600)
        section_data = _cache.get(section, {})
        expired_keys = [
            k for k, v in section_data.items()
            if now - v.get("cached_at", 0) > ttl
        ]
        for k in expired_keys:
            del section_data[k]
            cleaned += 1
    if cleaned:
        _dirty = True
        _flush()
        logger.info("Cleaned %d expired cache entries", cleaned)
    return cleaned


def cache_stats() -> dict:
    """Return cache statistics."""
    _ensure_loaded()
    stats = {}
    for section in ["classification", "preview", "query"]:
        data = _cache.get(section, {})
        stats[section] = {
            "count": len(data),
            "ttl_seconds": DEFAULT_TTL.get(section, 3600),
        }
    stats["total_entries"] = sum(v["count"] for v in stats.values())
    return stats


def flush():
    """Forzar escritura inmediata a disco. Llamar antes de shutdown si es necesario."""
    _flush()


def clear():
    """Vaciar cache en memoria y eliminar archivo de disco.
    
    Solo para testing o reset manual. Despues de clear(), el cache
    se recarga desde JSON (o se crea vacio) en el proximo acceso.
    """
    global _cache, _dirty, _write_count
    _cache = None
    _dirty = False
    _write_count = 0
    try:
        if os.path.exists(CACHE_PATH):
            os.remove(CACHE_PATH)
    except OSError:
        pass
