#!/usr/bin/env python3
"""
fxtwitter.py — Cliente compartido para la API de fxtwitter.

Usado por media.py y formatear_investigacion.py.
Evita duplicación de User-Agent, sleep, SSL context, etc.

Incluye:
  - Cache intra-sesión (300s TTL)
  - Retry con backoff exponencial (3 intentos)
"""

import json
import re
import ssl
import time
import urllib.error
import urllib.request

API_BASE_V1 = "https://api.fxtwitter.com"
API_BASE_V2 = "https://api.fxtwitter.com/2"
REQUEST_DELAY = 1.0  # 1s entre requests para evitar rate-limiting de fxtwitter
USER_AGENT = "fxtwitter.py/1.0 (noticias-raw)"
MAX_RETRIES = 3
CACHE_TTL = 300  # 5 minutos

# Cache intra-sesión: {cache_key: (timestamp, data)}
_tweet_cache: dict[str, tuple[float, dict]] = {}


def _cache_get(key: str) -> dict | None:
    """Devuelve datos del cache si no expiraron."""
    entry = _tweet_cache.get(key)
    if entry is None:
        return None
    ts, data = entry
    if time.time() - ts > CACHE_TTL:
        del _tweet_cache[key]
        return None
    return data


def _cache_set(key: str, data: dict):
    """Guarda datos en cache."""
    _tweet_cache[key] = (time.time(), data)


def _api_get_v2(path: str) -> dict | None:
    """GET a la API v2 de fxtwitter con cache y retry."""
    cache_key = f"v2:{path}"
    cached = _cache_get(cache_key)
    if cached is not None:
        return cached

    url = f"{API_BASE_V2}{path}"

    for attempt in range(1, MAX_RETRIES + 1):
        time.sleep(REQUEST_DELAY)
        ctx = ssl.create_default_context()
        try:
            req = urllib.request.Request(
                url,
                headers={
                    "Accept": "application/json",
                    "User-Agent": USER_AGENT,
                },
            )
            with urllib.request.urlopen(req, timeout=15, context=ctx) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                _cache_set(cache_key, data)
                return data
        except urllib.error.HTTPError as e:
            if attempt < MAX_RETRIES:
                time.sleep(2 ** attempt)  # backoff: 2s, 4s
                continue
            return None
        except Exception:
            if attempt < MAX_RETRIES:
                time.sleep(2 ** attempt)
                continue
            return None
    return None


def fetch_tweet(tweet_id: str) -> dict | None:
    """Obtiene un tweet individual por ID usando API v2."""
    return _api_get_v2(f"/status/{tweet_id}")


def fetch_thread(seed_id: str) -> dict | None:
    """
    Obtiene un hilo completo por ID del tweet semilla usando API v2.
    
    Primero intenta /thread/{id}, luego cae a /status/{id}.
    """
    data = _api_get_v2(f"/thread/{seed_id}")
    if data and isinstance(data.get("thread"), list):
        return data
    return _api_get_v2(f"/status/{seed_id}")


def fetch_tweet_legacy(tweet_id: str) -> dict | None:
    """Obtiene un tweet por ID usando API v1 (compatibilidad) con cache y retry."""
    cache_key = f"v1:status/{tweet_id}"
    cached = _cache_get(cache_key)
    if cached is not None:
        return cached

    url = f"{API_BASE_V1}/status/{tweet_id}"

    for attempt in range(1, MAX_RETRIES + 1):
        time.sleep(REQUEST_DELAY)
        ctx = ssl.create_default_context()
        try:
            req = urllib.request.Request(
                url,
                headers={
                    "Accept": "application/json",
                    "User-Agent": USER_AGENT,
                },
            )
            with urllib.request.urlopen(req, timeout=15, context=ctx) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                _cache_set(cache_key, data)
                return data
        except urllib.error.HTTPError as e:
            if attempt < MAX_RETRIES:
                time.sleep(2 ** attempt)
                continue
            return None
        except Exception:
            if attempt < MAX_RETRIES:
                time.sleep(2 ** attempt)
                continue
            return None
    return None


def extract_tweet_id(url: str) -> str | None:
    """Extrae ID numérico de una URL de X/Twitter.

    Soporta formatos:
      - https://x.com/user/status/12345
      - https://twitter.com/user/status/12345
      - https://x.com/i/status/12345
    """
    m = re.search(r"/status/(\d+)", url)
    return m.group(1) if m else None


def normalize_tweet(raw: dict) -> dict:
    """
    Normaliza un tweet de la API de fxtwitter (v1 o v2) al formato interno estandar.

    Detecta automaticamente si la respuesta es v1 (retweets, replying_to_status)
    o v2 (reposts, replying_to) y mapea al mismo schema.

    El schema de salida es:
        id, url, text, images, videos, published,
        author_name, author_handle, replies, retweets, likes, views,
        replying_to_status
    """
    tweet_id = str(raw.get("id", ""))

    # Detectar si es v1 o v2 por las keys presentes
    is_v2 = "reposts" in raw or "replying_to" in raw

    media = raw.get("media") or {}

    if is_v2:
        replying = str(raw["replying_to"]) if raw.get("replying_to") else None
        retweets = raw.get("reposts", 0)
    else:
        replying = (
            str(raw["replying_to_status"])
            if raw.get("replying_to_status") else None
        )
        retweets = raw.get("retweets", 0)

    videos = []
    for v in media.get("videos", []):
        video_url = v.get("url", "")
        if video_url:
            videos.append({"url": video_url, "duration": v.get("duration", 0)})

    return {
        "id": tweet_id,
        "url": raw.get("url", f"https://x.com/i/status/{tweet_id}"),
        "text": raw.get("text", ""),
        "images": [
            p["url"] for p in media.get("photos", [])
            if p.get("url")
        ],
        "videos": videos,
        "published": raw.get("created_at", ""),
        "author_name": (raw.get("author") or {}).get("name", ""),
        "author_handle": (raw.get("author") or {}).get("screen_name", ""),
        "replies": raw.get("replies", 0),
        "retweets": retweets,
        "likes": raw.get("likes", 0),
        "views": raw.get("views", 0),
        "replying_to_status": replying,
    }
