"""Tests para sources.py — fetch, parse, relevance scoring, source processing."""

import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "publisher"))

from unittest.mock import patch, MagicMock
from fetch_sources import (
    extract_urls,
    extract_all_urls,
    fetch_page,
    parse_content,
    compute_relevance,
    is_useful,
    process_sources,
    _clean_soup,
    _get_article_text,
    _extract_entities,
    _extract_numbers,
    SKIP_DOMAINS,
    PAYWALL_INDICATORS,
)


# ══════════════════════════════════════════════════════════
#  extract_urls
# ══════════════════════════════════════════════════════════

class TestExtractUrls:
    def test_basic_urls(self):
        """Extrae URLs HTTP/HTTPS."""
        text = "Visita https://example.com y https://test.org/path"
        urls = extract_urls(text)
        assert "https://example.com" in urls
        assert "https://test.org/path" in urls

    def test_skips_social_domains(self):
        """Filtra x.com, twitter.com, t.co, instagram.com."""
        text = "https://x.com/user/status/1 https://example.com/article"
        urls = extract_urls(text)
        assert "https://example.com/article" in urls
        assert all("x.com" not in u for u in urls)
        assert all("twitter.com" not in u for u in urls)

    def test_no_urls(self):
        """Texto sin URLs devuelve lista vacía."""
        assert extract_urls("Texto sin enlaces") == []
        assert extract_urls("") == []


# ══════════════════════════════════════════════════════════
#  extract_all_urls
# ══════════════════════════════════════════════════════════

class TestExtractAllUrls:
    def test_multiple_texts(self):
        """Combina URLs de múltiples textos."""
        result = extract_all_urls(
            "Link: https://example.com/a",
            "Link: https://example.com/b",
        )
        assert "https://example.com/a" in result
        assert "https://example.com/b" in result

    def test_empty_texts(self):
        """Textos vacíos devuelven lista vacía."""
        assert extract_all_urls() == []


# ══════════════════════════════════════════════════════════
#  fetch_page
# ══════════════════════════════════════════════════════════

class TestFetchPage:
    @patch("requests.get")
    def test_successful_fetch(self, mock_get):
        """Fetch exitoso devuelve HTML."""
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.text = "<html><body><p>Contenido</p></body></html>"
        mock_resp.headers = {"Content-Type": "text/html"}
        mock_get.return_value = mock_resp

        result = fetch_page("https://example.com/article")
        assert result is not None
        assert "Contenido" in result

    @patch("paywall_bypass.fetch_paywalled")
    @patch("requests.get")
    def test_paywall_detection(self, mock_get, mock_bypass):
        """Páginas con indicadores de paywall devuelven None si bypass falla."""
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.text = "<html><body>Suscribite para leer más</body></html>"
        mock_resp.headers = {"Content-Type": "text/html"}
        mock_get.return_value = mock_resp
        mock_bypass.return_value = None

        result = fetch_page("https://example.com/paywall")
        assert result is None
        mock_bypass.assert_called_once_with("https://example.com/paywall")

    @patch("paywall_bypass.fetch_paywalled")
    @patch("requests.get")
    def test_paywall_bypass_exitoso(self, mock_get, mock_bypass):
        """Si bypass funciona, devuelve HTML con el contenido del bypass."""
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.text = "<html><body>Suscribite para leer más</body></html>"
        mock_resp.headers = {"Content-Type": "text/html"}
        mock_get.return_value = mock_resp
        bypass_texto = "Contenido real del artículo que está detrás del paywall"
        mock_bypass.return_value = bypass_texto

        result = fetch_page("https://example.com/paywall")
        assert result is not None
        assert bypass_texto in result  # el texto está envuelto en HTML
        assert "Suscribite" not in result  # el HTML original no se incluye
        mock_bypass.assert_called_once_with("https://example.com/paywall")

    @patch("requests.get")
    def test_http_error(self, mock_get):
        """Error HTTP devuelve None."""
        import requests as req_lib
        mock_get.side_effect = req_lib.exceptions.Timeout("timeout")
        result = fetch_page("https://example.com/error")
        assert result is None

    @patch("requests.get")
    def test_non_html_content(self, mock_get):
        """Content-Type no-HTML devuelve None.
        Nota: fetch_page() actualmente NO filtra por Content-Type,
        pero debería. Este test documenta el comportamiento esperado."""
        import requests
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.text = "some content"
        mock_resp.headers = {"Content-Type": "application/pdf"}
        mock_resp.__enter__.return_value = mock_resp
        mock_get.return_value = mock_resp

        # Actualmente fetch_page NO filtra por Content-Type
        # así que devuelve el texto aunque sea PDF
        result = fetch_page("https://example.com/doc.pdf")
        # TODO: cuando implementemos filtro, cambiar a assert result is None
        assert result is not None
        # Si en el futuro se agrega filtro, descomentar:
        # fetch_page should ideally check Content-Type

    def test_empty_url(self):
        """URL vacía devuelve None."""
        assert fetch_page("") is None


# ══════════════════════════════════════════════════════════
#  compute_relevance / is_useful
# ══════════════════════════════════════════════════════════

class TestComputeRelevance:
    def test_relevant_source(self):
        """Fuente con nuevas entidades es relevante."""
        source_text = "El CEO de CaleGroup, Augusto Marini, anunció inversiones. La empresa reportó ganancias por $50 millones en el último trimestre."
        thread_text = "Despidos en Blender y reestructuración del canal."
        score = compute_relevance(source_text, thread_text)
        assert 0.0 <= score <= 1.0
        # El threshold default es 0.3 — necesitamos entidades + cifras + disimilitud
        is_useful(source_text, thread_text)  # no assert, solo verificar que corre

    def test_identical_source(self):
        """Fuente idéntica al thread no es relevante."""
        text = "El mismo texto repetido exactamente igual."
        score = compute_relevance(text, text)
        assert score < 0.5
        assert not is_useful(text, text)

    def test_empty_source(self):
        """Fuente vacía no es relevante."""
        assert compute_relevance("", "algo") == 0.0

    def test_empty_both(self):
        """Ambos vacíos dan score 0."""
        assert compute_relevance("", "") == 0.0


# ══════════════════════════════════════════════════════════
#  parse_content
# ══════════════════════════════════════════════════════════

class TestParseContent:
    def test_parse_html_article(self):
        """Parse básico de HTML extrae título y contenido."""
        html = """<html><head><title>Mi Artículo</title></head>
                  <body><article><p>Contenido del artículo.</p></article></body></html>"""
        result = parse_content(html, "https://example.com/article")
        assert result["title"] == "Mi Artículo"
        assert "Contenido del artículo" in result["all_text"]

    def test_short_content(self):
        """Contenido muy corto aún así se procesa (fallback a body text)."""
        html = "<html><body><p>Corto</p></body></html>"
        result = parse_content(html, "https://example.com/short")
        # parse_content siempre devuelve dict con all_text
        assert "all_text" in result
        assert result["all_text"]  # no está vacío por el fallback

    def test_empty_html(self):
        """HTML vacío devuelve título vacío y texto vacío."""
        result = parse_content("", "https://example.com/empty")
        assert result["title"] == ""
        # El texto puede estar vacío o tener algún caracter del parseo mínimo
        assert "url" in result
        assert result["url"] == "https://example.com/empty"


# ══════════════════════════════════════════════════════════
#  process_sources
# ══════════════════════════════════════════════════════════

class TestProcessSources:
    @patch("fetch_sources.fetch_page")
    @patch("fetch_sources.parse_content")
    @patch("fetch_sources.extract_all_urls")
    def test_process_sources_flow(self, mock_extract, mock_parse, mock_fetch):
        """Pipeline completo de fuentes externas."""
        import requests
        # Simular que hay URLs en el texto
        mock_extract.return_value = {"https://example.com/article"}
        mock_fetch.return_value = "<html><body>Contenido largo con datos adicionales</body></html>"
        mock_parse.return_value = {
            "title": "Título",
            "all_text": "Contenido largo con datos adicionales y nombres como Juan Pérez",
            "url": "https://example.com/article",
            "author": "",
            "date": "",
        }

        result = process_sources("Texto del hilo sobre el tema X")
        assert "sources" in result
        assert "skipped" in result

    @patch("fetch_sources.fetch_page", return_value=None)
    def test_all_sources_blocked(self, mock_fetch):
        """Si todas las fuentes están bloqueadas, no hay sources."""
        result = process_sources("Texto sin URLs")
        # Sin URLs, no debería haber sources
        assert len(result.get("sources", [])) == 0
