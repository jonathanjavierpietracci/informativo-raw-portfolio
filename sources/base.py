from abc import ABC, abstractmethod
import logging
import time

logger = logging.getLogger(__name__)

# ── Source registry ──────────────────────────────────────────────────────────
_source_registry: dict[str, type] = {}

# ── Exponential backoff tracking ─────────────────────────────────────────────
# Formato: {source_key: {"failures": int, "last_fail": float, "backoff_until": float}}
_backoff_state: dict[str, dict] = {}

BACKOFF_BASE_SECONDS = 60       # 1 min base
BACKOFF_MAX_SECONDS = 3600      # 1 hour max
BACKOFF_THRESHOLD = 3           # failures before backoff starts


def get_backoff_wait(source_key: str) -> float:
    """Devuelve cuántos segundos esperar antes de scrapear esta fuente.
    
    Si la fuente falló >= BACKOFF_THRESHOLD veces consecutivas,
    aplica backoff exponencial: base * 2^(failures - threshold).
    """
    state = _backoff_state.get(source_key)
    if not state:
        return 0
    now = time.time()
    if now < state.get("backoff_until", 0):
        return state["backoff_until"] - now
    return 0


def record_scrape_success(source_key: str):
    """Registra un scrape exitoso, resetea contador de fallos."""
    state = _backoff_state.get(source_key)
    if state:
        state["failures"] = 0
        state["backoff_until"] = 0


def record_scrape_failure(source_key: str):
    """Registra un fallo, incrementa backoff si corresponde."""
    now = time.time()
    state = _backoff_state.setdefault(source_key, {
        "failures": 0,
        "last_fail": now,
        "backoff_until": 0,
    })
    state["failures"] += 1
    state["last_fail"] = now

    if state["failures"] >= BACKOFF_THRESHOLD:
        excess = state["failures"] - BACKOFF_THRESHOLD
        wait = min(BACKOFF_BASE_SECONDS * (2 ** excess), BACKOFF_MAX_SECONDS)
        state["backoff_until"] = now + wait
        logger.warning(
            "[BACKOFF] %s: %d fallos consecutivos, esperando %d segundos",
            source_key, state["failures"], wait,
        )


def get_backoff_status() -> dict:
    """Devuelve estado actual del backoff para monitoreo."""
    return {
        k: {
            "failures": v["failures"],
            "backoff_until": v.get("backoff_until", 0),
            "remaining": max(0, v.get("backoff_until", 0) - time.time()),
        }
        for k, v in _backoff_state.items()
        if v["failures"] > 0
    }


def register_source(source_key: str | list[str]):
    """Decorador que registra una clase scraper en el registro central.

    Uso:
        @register_source("NA")
        class NaSource(BaseSource): ...

        @register_source(["CLARIN", "PAGINA12", "LANACION"])
        class HtmlScraperSource(BaseSource): ...
    """
    def wrapper(cls):
        keys = source_key if isinstance(source_key, list) else [source_key]
        for k in keys:
            _source_registry[k] = cls
        return cls
    return wrapper


def get_source_class(source_key: str) -> type:
    cls = _source_registry.get(source_key)
    if not cls:
        raise ValueError(f"Unknown source: {source_key}")
    return cls


# ── Base class ───────────────────────────────────────────────────────────────

class BaseSource(ABC):
    def __init__(self, source_key: str, config: dict):
        self.source_key = source_key
        self.config = config
        self.name = config.get("name", source_key)

    def should_scrape(self) -> bool:
        """Verifica si la fuente puede scrapearse (no en backoff)."""
        wait = get_backoff_wait(self.source_key)
        if wait > 0:
            logger.info("[BACKOFF] Saltando %s: %d seg restantes", self.source_key, wait)
            return False
        return True

    @abstractmethod
    def scrape(self) -> list[dict]:
        pass

    def scrape_with_backoff(self) -> list[dict]:
        """Wrapper de scrape() con registro de exito/fallo para backoff."""
        if not self.should_scrape():
            return []
        try:
            result = self.scrape()
            record_scrape_success(self.source_key)
            return result
        except Exception as e:
            logger.error("[%s] Scrape failed: %s", self.source_key, e)
            record_scrape_failure(self.source_key)
            return []

    def normalize(self, raw: dict) -> dict:
        return {
            "source": self.source_key,
            "title": (raw.get("title") or "").strip(),
            "url": (raw.get("url") or "").strip(),
            "preview": (raw.get("preview") or "").strip(),
            "category": (raw.get("category") or "").strip(),
            "author": (raw.get("author") or "").strip(),
            "published_at": (raw.get("published_at") or "").strip(),
        }
