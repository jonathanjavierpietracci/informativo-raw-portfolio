"""Tests para sources/base.py — registro, backoff y clase base."""

import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import time
import pytest

from sources.base import (
    register_source,
    get_source_class,
    get_backoff_wait,
    record_scrape_success,
    record_scrape_failure,
    get_backoff_status,
    BaseSource,
    BACKOFF_THRESHOLD,
    BACKOFF_BASE_SECONDS,
    BACKOFF_MAX_SECONDS,
    _source_registry,
    _backoff_state,
)


# ── Scrapers concretos para tests ──────────────────────────────────────────

class ScraperConcreta(BaseSource):
    """Scraper concreto que devuelve un artículo dummy."""

    def scrape(self) -> list[dict]:
        return [{"title": "test", "url": "http://example.com"}]


class ScraperFalla(BaseSource):
    """Scraper concreto cuyo scrape() siempre falla."""

    def scrape(self) -> list[dict]:
        raise RuntimeError("falló intencionalmente")


# ── Fixtures ───────────────────────────────────────────────────────────────

@pytest.fixture(autouse=True)
def cleanup():
    """Limpia el estado global entre tests."""
    _backoff_state.clear()
    _source_registry.clear()
    yield


@pytest.fixture
def fake_time(monkeypatch):
    """Controla time.time() para tests que necesitan precisión temporal.
    
    Devuelve una lista mutable [t] para poder avanzar el reloj.
    """
    t = [1000.0]
    monkeypatch.setattr("sources.base.time.time", lambda: t[0])
    return t


# ════════════════════════════════════════════════════════════════════════════
# TestBackoff
# ════════════════════════════════════════════════════════════════════════════

class TestBackoff:
    """Tests para el sistema de exponential backoff de fuentes."""

    def test_no_backoff_initially(self):
        """Fuente nueva sin fallos → get_backoff_wait devuelve 0."""
        assert get_backoff_wait("fuente_nueva") == 0

    def test_backoff_after_threshold_failures(self):
        """Después de BACKOFF_THRESHOLD fallos consecutivos, backoff_until > now."""
        for _ in range(BACKOFF_THRESHOLD):
            record_scrape_failure("test_umbral")
        state = _backoff_state["test_umbral"]
        assert state["backoff_until"] > time.time()
        assert get_backoff_wait("test_umbral") > 0

    def test_backoff_exponential(self, fake_time):
        """El wait se duplica con cada fallo extra sobre el threshold."""
        for i in range(BACKOFF_THRESHOLD):
            record_scrape_failure("test_exp")
        # 3 fallos: excess=0, wait = 60 * 2^0 = 60
        wait_3 = get_backoff_wait("test_exp")
        expected_3 = BACKOFF_BASE_SECONDS * (2 ** 0)
        assert abs(wait_3 - expected_3) < 1

        record_scrape_failure("test_exp")
        # 4 fallos: excess=1, wait = 60 * 2^1 = 120
        wait_4 = get_backoff_wait("test_exp")
        expected_4 = BACKOFF_BASE_SECONDS * (2 ** 1)
        assert abs(wait_4 - expected_4) < 1

        record_scrape_failure("test_exp")
        # 5 fallos: excess=2, wait = 60 * 2^2 = 240
        wait_5 = get_backoff_wait("test_exp")
        expected_5 = BACKOFF_BASE_SECONDS * (2 ** 2)
        assert abs(wait_5 - expected_5) < 1

    def test_backoff_max_cap(self, fake_time):
        """Wait no supera BACKOFF_MAX_SECONDS aunque hayan muchos fallos."""
        for _ in range(12):
            record_scrape_failure("test_cap")

        state = _backoff_state["test_cap"]
        wait = state["backoff_until"] - state["last_fail"]
        assert wait <= BACKOFF_MAX_SECONDS

    def test_success_resets_backoff(self, fake_time):
        """record_scrape_success resetea contador de fallos y backoff_until."""
        for _ in range(BACKOFF_THRESHOLD + 2):
            record_scrape_failure("test_reset")
        assert _backoff_state["test_reset"]["failures"] > 0

        record_scrape_success("test_reset")
        assert _backoff_state["test_reset"]["failures"] == 0
        assert _backoff_state["test_reset"]["backoff_until"] == 0

    def test_get_backoff_status_shows_only_failing(self):
        """get_backoff_status() solo muestra fuentes con fallos > 0."""
        record_scrape_failure("failing_a")
        record_scrape_failure("failing_a")
        record_scrape_failure("failing_b")

        status = get_backoff_status()
        assert "failing_a" in status
        assert "failing_b" in status

        record_scrape_success("failing_a")
        record_scrape_success("failing_b")

        status2 = get_backoff_status()
        assert "failing_a" not in status2
        assert "failing_b" not in status2

    def test_backoff_wait_returns_remaining(self, fake_time):
        """get_backoff_wait() devuelve tiempo restante decreciente en backoff."""
        for _ in range(BACKOFF_THRESHOLD):
            record_scrape_failure("test_remain")

        wait_initial = get_backoff_wait("test_remain")
        assert wait_initial > 0

        fake_time[0] += BACKOFF_BASE_SECONDS / 2
        wait_half = get_backoff_wait("test_remain")
        assert wait_half > 0
        assert wait_half < wait_initial

        fake_time[0] += BACKOFF_BASE_SECONDS
        wait_expired = get_backoff_wait("test_remain")
        assert wait_expired == 0


# ════════════════════════════════════════════════════════════════════════════
# TestRegistry
# ════════════════════════════════════════════════════════════════════════════

class TestRegistry:
    """Tests para el sistema de registro de fuentes."""

    def test_register_single_key(self):
        """@register_source('KEY') registra la clase bajo esa key."""

        @register_source("UNICA")
        class FuenteUnica(BaseSource):
            def scrape(self):
                return []

        assert "UNICA" in _source_registry
        assert _source_registry["UNICA"] is FuenteUnica

    def test_register_multiple_keys(self):
        """@register_source(['A', 'B']) registra la clase en ambas keys."""

        @register_source(["ALPHA", "BETA"])
        class FuenteMulti(BaseSource):
            def scrape(self):
                return []

        assert _source_registry["ALPHA"] is FuenteMulti
        assert _source_registry["BETA"] is FuenteMulti

    def test_get_source_class_returns_class(self):
        """get_source_class devuelve la clase registrada."""

        @register_source("MI_CLASE")
        class MiFuente(BaseSource):
            def scrape(self):
                return []

        cls = get_source_class("MI_CLASE")
        assert cls is MiFuente

    def test_get_source_class_unknown_raises(self):
        """get_source_class para key desconocida lanza ValueError."""
        with pytest.raises(ValueError, match="Unknown source: NO_EXISTE"):
            get_source_class("NO_EXISTE")


# ════════════════════════════════════════════════════════════════════════════
# TestBaseSource
# ════════════════════════════════════════════════════════════════════════════

class TestBaseSource:
    """Tests para la clase base BaseSource."""

    def test_init(self):
        """source_key y config se guardan correctamente, name del config."""
        scraper = ScraperConcreta("una_fuente", {"name": "Fuente 1", "url": "http://ejemplo.com"})
        assert scraper.source_key == "una_fuente"
        assert scraper.config == {"name": "Fuente 1", "url": "http://ejemplo.com"}
        assert scraper.name == "Fuente 1"

    def test_init_name_default(self):
        """Si config no tiene name, se usa source_key como name."""
        scraper = ScraperConcreta("key_default", {})
        assert scraper.name == "key_default"

    def test_normalize(self):
        """normalize completa campos vacíos y limpia whitespace."""
        scraper = ScraperConcreta("test_normalize", {})
        raw = {
            "title": "  Título con espacios  ",
            "url": "http://example.com/article ",
            "preview": None,
            "category": "  POLÍTICA",
            "author": "",
            "published_at": "2026-01-15",
        }
        result = scraper.normalize(raw)
        assert result == {
            "source": "test_normalize",
            "title": "Título con espacios",
            "url": "http://example.com/article",
            "preview": "",
            "category": "POLÍTICA",
            "author": "",
            "published_at": "2026-01-15",
        }

    def test_normalize_minimal(self):
        """normalize funciona con un dict vacío (campos mínimos)."""
        scraper = ScraperConcreta("minimal", {})
        result = scraper.normalize({})
        assert result == {
            "source": "minimal",
            "title": "",
            "url": "",
            "preview": "",
            "category": "",
            "author": "",
            "published_at": "",
        }

    def test_should_scrape_no_backoff(self):
        """should_scrape devuelve True cuando no hay backoff."""
        scraper = ScraperConcreta("no_backoff_test", {})
        assert scraper.should_scrape() is True

    def test_should_scrape_backoff(self, fake_time):
        """should_scrape devuelve False si la fuente está en backoff."""
        for _ in range(BACKOFF_THRESHOLD):
            record_scrape_failure("backoff_active")

        scraper = ScraperConcreta("backoff_active", {})
        assert scraper.should_scrape() is False

    def test_scrape_with_backoff_success(self, fake_time):
        """scrape_with_backoff llama a scrape() y registra éxito (resetea fallos previos)."""
        # Simular un fallo previo para que record_scrape_success tenga estado que resetear
        record_scrape_failure("success_key")

        scraper = ScraperConcreta("success_key", {"name": "Test"})
        result = scraper.scrape_with_backoff()

        assert result == [{"title": "test", "url": "http://example.com"}]
        assert _backoff_state["success_key"]["failures"] == 0

    def test_scrape_with_backoff_failure(self, fake_time):
        """scrape_with_backoff captura excepción y registra fallo."""
        scraper = ScraperFalla("fail_key", {"name": "Fail"})
        result = scraper.scrape_with_backoff()

        assert result == []
        assert _backoff_state["fail_key"]["failures"] == 1

    def test_scrape_with_backoff_skips_when_in_backoff(self, fake_time):
        """scrape_with_backoff retorna [] si la fuente está en backoff."""
        for _ in range(BACKOFF_THRESHOLD):
            record_scrape_failure("skip_key")

        scraper = ScraperConcreta("skip_key", {})
        result = scraper.scrape_with_backoff()

        assert result == []
        # no se incrementó porque no se intentó scrapear
        assert _backoff_state["skip_key"]["failures"] == BACKOFF_THRESHOLD
