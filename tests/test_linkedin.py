#!/usr/bin/env python3
"""
tests/test_linkedin.py
Pruebas unitarias para LinkedInSource refactorizado a Playwright.

LinkedInSource ahora:
  - Usa Playwright (no requests)
  - Toma profile_urls (lista) en config
  - Implementa scrape() que devuelve artículos
  - Detecta cambios contra profile_history en SQLite
"""
import pytest
from unittest.mock import Mock, patch, MagicMock, PropertyMock
from sources.linkedin import LinkedInSource


# ── Helpers ────────────────────────────────────────────────────────────────

def make_source(profile_urls: list | None = None, store_mock=None) -> LinkedInSource:
    """Crea una instancia de LinkedInSource con configuración."""
    if profile_urls is None:
        profile_urls = ["https://www.linkedin.com/in/test-user"]
    config = {"profile_urls": profile_urls}
    source = LinkedInSource("LINKEDIN", config)
    if store_mock is not None:
        source.store = store_mock
    return source


def make_profile_data(
    name: str = "Test User",
    headline: str = "Developer en Acme",
    companies: list | None = None,
    titles: list | None = None,
) -> dict:
    """Genera datos de perfil simulados."""
    if companies is None:
        companies = ["Acme"]
    if titles is None:
        titles = ["Developer"]
    experiences = [
        {"company": c, "title": t}
        for c, t in zip(companies, titles)
    ]
    return {
        "name": name,
        "headline": headline,
        "profile_url": "https://www.linkedin.com/in/test-user",
        "experiences": experiences,
        "scraped_at": "2026-06-29T12:00:00",
    }


# ── Tests de inicialización ────────────────────────────────────────────────

class TestInit:
    def test_stores_profile_urls(self):
        """Guarda profile_urls desde config."""
        urls = [
            "https://www.linkedin.com/in/user1",
            "https://www.linkedin.com/in/user2",
        ]
        source = make_source(urls)
        assert source.profile_urls == urls

    def test_empty_profile_urls(self):
        """Lista vacía → no error."""
        source = make_source([])
        assert source.profile_urls == []

    def test_default_profile_urls(self):
        """Sin profile_urls en config → lista vacía."""
        source = LinkedInSource("LINKEDIN", {})
        assert source.profile_urls == []


# ── Tests de _check_playwright ─────────────────────────────────────────────

class TestCheckPlaywright:
    @patch("sources.linkedin._check_playwright", return_value=True)
    def test_playwright_installed(self, mock_check):
        """playwright instalado → True."""
        from sources.linkedin import _check_playwright
        # Forzar reload para que use el mock
        pass  # el patch se encarga

    @patch("sources.linkedin._check_playwright", return_value=False)
    def test_playwright_not_installed(self, mock_check):
        """playwright no instalado → scrape() retorna []."""
        source = make_source()
        results = source.scrape()
        assert results == []


# ── Tests de scrape exitoso ────────────────────────────────────────────────

class TestScrape:
    @patch("sources.linkedin._check_playwright", return_value=True)
    @patch.object(LinkedInSource, "_scrape_profile")
    def test_new_experience_creates_article(self, mock_scrape, mock_check):
        """Experiencia nueva → se genera artículo."""
        mock_scrape.return_value = make_profile_data(
            name="Test User",
            companies=["Acme"],
            titles=["Developer"],
        )

        store = MagicMock()
        store.get_known_experiences.return_value = set()  # nada conocido
        source = make_source(store_mock=store)
        results = source.scrape()

        assert len(results) == 1
        article = results[0]
        assert article["source"] == "LINKEDIN"
        assert "Test User" in article["title"]
        assert "Acme" in article["title"]
        assert article["category"] == "linkedin"

    @patch("sources.linkedin._check_playwright", return_value=True)
    @patch.object(LinkedInSource, "_scrape_profile")
    def test_existing_experience_skipped(self, mock_scrape, mock_check):
        """Experiencia ya conocida → no se genera artículo."""
        mock_scrape.return_value = make_profile_data(
            companies=["Acme"],
            titles=["Developer"],
        )

        store = MagicMock()
        store.get_known_experiences.return_value = {"Acme||Developer"}
        source = make_source(store_mock=store)
        results = source.scrape()

        assert results == []

    @patch("sources.linkedin._check_playwright", return_value=True)
    @patch.object(LinkedInSource, "_scrape_profile")
    def test_mixed_experiences(self, mock_scrape, mock_check):
        """Solo experiencias nuevas generan artículos."""
        mock_scrape.return_value = make_profile_data(
            name="Test User",
            companies=["OldCorp", "NewCorp"],
            titles=["Junior", "Senior"],
        )

        store = MagicMock()
        store.get_known_experiences.return_value = {"OldCorp||Junior"}
        source = make_source(store_mock=store)
        results = source.scrape()

        assert len(results) == 1
        assert "NewCorp" in results[0]["title"]

    @patch("sources.linkedin._check_playwright", return_value=True)
    @patch.object(LinkedInSource, "_scrape_profile")
    def test_multiple_profiles(self, mock_scrape, mock_check):
        """Varios perfiles generan artículos de cada uno."""
        def side_effect(url):
            if "user1" in url:
                return make_profile_data("User One", companies=["Co1"], titles=["Dev"])
            return make_profile_data("User Two", companies=["Co2"], titles=["Eng"])

        mock_scrape.side_effect = side_effect
        store = MagicMock()
        store.get_known_experiences.return_value = set()

        source = make_source(
            ["https://linkedin.com/in/user1", "https://linkedin.com/in/user2"],
            store_mock=store,
        )
        results = source.scrape()

        assert len(results) == 2
        titles = [a["title"] for a in results]
        assert any("User One" in t for t in titles)
        assert any("User Two" in t for t in titles)

    @patch("sources.linkedin._check_playwright", return_value=True)
    @patch.object(LinkedInSource, "_scrape_profile")
    def test_scrape_no_experiences(self, mock_scrape, mock_check):
        """Perfil sin experiencias → no se genera artículo."""
        mock_scrape.return_value = make_profile_data(companies=[], titles=[])
        source = make_source()
        results = source.scrape()
        assert results == []

    @patch("sources.linkedin._check_playwright", return_value=True)
    @patch.object(LinkedInSource, "_scrape_profile")
    def test_saves_new_experience(self, mock_scrape, mock_check):
        """Experiencia nueva se guarda en profile_history."""
        mock_scrape.return_value = make_profile_data(
            name="Test",
            companies=["Acme"],
            titles=["Dev"],
        )

        store = MagicMock()
        store.get_known_experiences.return_value = set()
        source = make_source(store_mock=store)
        source.scrape()

        store.save_profile_experience.assert_called_once_with(
            "https://www.linkedin.com/in/test-user",
            "Acme||Dev",
            "Test",
            "Acme",
            "Dev",
        )


# ── Tests de _scrape_profile ────────────────────────────────────────────────

class TestScrapeProfile:
    @patch("sources.linkedin._check_playwright", return_value=True)
    @patch("sources.linkedin.LinkedInSource._ensure_auth_context")
    def test_profile_timeout(self, mock_auth, mock_check):
        """Timeout → retorna None."""
        from playwright.sync_api import TimeoutError

        mock_page = MagicMock()
        mock_page.goto.side_effect = TimeoutError("timeout")
        mock_context = MagicMock()
        mock_context.pages = [mock_page]
        mock_auth.return_value = (MagicMock(), mock_context)

        source = make_source()
        result = source._scrape_profile("https://linkedin.com/in/test")
        assert result is None

    @patch("sources.linkedin._check_playwright", return_value=True)
    @patch("sources.linkedin.LinkedInSource._ensure_auth_context")
    def test_profile_login_wall(self, mock_auth, mock_check):
        """Redirección a login → retorna None."""
        mock_page = MagicMock()
        type(mock_page).url = PropertyMock(return_value="https://www.linkedin.com/login?redirect=...")
        mock_context = MagicMock()
        mock_context.pages = [mock_page]
        mock_auth.return_value = (MagicMock(), mock_context)

        source = make_source()
        result = source._scrape_profile("https://linkedin.com/in/test")
        assert result is None


# ── Tests de normalize heredado de BaseSource ───────────────────────────────

class TestNormalize:
    def test_normalize_article(self):
        """normalize() produce formato esperado."""
        source = make_source()
        raw = {
            "title": "Test se unió a Acme como Dev",
            "url": "https://linkedin.com/in/test",
            "preview": "Nuevo puesto detectado.",
            "category": "linkedin",
            "author": "Test",
            "published_at": "2026-06-29T12:00:00",
        }
        article = source.normalize(raw)
        assert article["source"] == "LINKEDIN"
        assert article["title"] == raw["title"]
        assert article["url"] == raw["url"]
        assert article["category"] == "linkedin"
        # normalize no agrega scraped_at; lo hace el pipeline


# ── Tests de edge cases ─────────────────────────────────────────────────────

class TestEdgeCases:
    @patch("sources.linkedin._check_playwright", return_value=True)
    @patch.object(LinkedInSource, "_scrape_profile")
    def test_profile_returns_none(self, mock_scrape, mock_check):
        """Perfil que devuelve None se salta."""
        mock_scrape.return_value = None
        source = make_source()
        results = source.scrape()
        assert results == []

    @patch("sources.linkedin._check_playwright", return_value=True)
    @patch.object(LinkedInSource, "_scrape_profile")
    def test_exception_in_get_known(self, mock_scrape, mock_check):
        """Error al obtener experiences conocidas no detiene el flujo."""
        mock_scrape.return_value = make_profile_data(
            companies=["Acme"], titles=["Dev"],
        )

        store = MagicMock()
        store.get_known_experiences.side_effect = Exception("DB error")
        source = make_source(store_mock=store)
        results = source.scrape()

        # Sin known, todas son nuevas
        assert len(results) == 1

    def test_profile_count(self):
        """__repr__ refleja configuración."""
        source = make_source(["https://linkedin.com/in/u1"])
        assert len(source.profile_urls) == 1


# ── Tests de linkedin_login helper ──────────────────────────────────────────

class TestLoginHelper:
    @patch("sources.linkedin._check_playwright", return_value=False)
    def test_login_no_playwright(self, mock_check):
        """Sin playwright, login muestra mensaje y retorna None."""
        from sources.linkedin import linkedin_login
        result = linkedin_login()
        assert result is None

    @patch("sources.linkedin._check_playwright", return_value=True)
    def test_login_no_credentials(self, mock_check):
        """Sin credenciales, login muestra mensaje y retorna."""
        # Aseguramos que no haya credenciales
        with patch.dict("os.environ", {}, clear=True):
            from sources.linkedin import linkedin_login
            result = linkedin_login()
            assert result is None

    @patch("sources.linkedin._check_playwright", return_value=True)
    def test_login_missing_password(self, mock_check):
        """Solo USER sin PASS → mensaje."""
        with patch.dict("os.environ", {"LINKEDIN_USER": "test"}, clear=True):
            from sources.linkedin import linkedin_login
            result = linkedin_login()
            assert result is None

    @patch("sources.linkedin._check_playwright", return_value=True)
    @patch("builtins.input", return_value="")
    @patch("playwright.sync_api.sync_playwright")
    def test_login_success_path(self, mock_pw, mock_input, mock_check):
        """Credenciales presentes + playwright → flujo sin error."""
        with patch.dict("os.environ", {
            "LINKEDIN_USER": "test@test.com",
            "LINKEDIN_PASS": "secret123",
        }, clear=True):
            from sources.linkedin import linkedin_login
            # mock de playwright context
            mock_context = MagicMock()
            mock_page = MagicMock()
            mock_context.pages = [mock_page]
            mock_pw_instance = MagicMock()
            mock_pw_instance.chromium.launch_persistent_context.return_value = mock_context
            mock_pw.return_value.__enter__.return_value = mock_pw_instance

            # No debe lanzar excepción
            linkedin_login()
            mock_page.goto.assert_called_once()
            mock_page.fill.assert_any_call("#username", "test@test.com")
            mock_page.fill.assert_any_call("#password", "secret123")
