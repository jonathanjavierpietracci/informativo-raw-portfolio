"""Tests para paywall_bypass.py — cascada de técnicas de bypass."""

import json
import sys
import os
from unittest.mock import patch, MagicMock, call

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "publisher"))

import pytest
import requests

from paywall_bypass import (
    _es_contenido_completo,
    _extraer_jsonld,
    _extraer_nextjs_data,
    _html_to_text,
    _try_bot_ua,
    _try_mobile_ua,
    _try_jsonld,
    _try_nextjs_data,
    _try_amp,
    _try_12ft_proxy,
    fetch_paywalled,
)


# ══════════════════════════════════════════════════════════
#  _es_contenido_completo
# ══════════════════════════════════════════════════════════


class TestEsContenidoCompleto:
    def test_contenido_largo(self):
        """Texto > 200 chars sin patrones de teaser."""
        assert _es_contenido_completo("a" * 300) is True

    def test_contenido_corto(self):
        """Texto < 200 chars."""
        assert _es_contenido_completo("a" * 50) is False

    def test_contenido_con_teaser(self):
        """Texto largo pero con patrón de suscripción."""
        assert _es_contenido_completo(
            "a" * 100 + " para seguir leyendo suscribite" + "b" * 100
        ) is False

    def test_teaser_exclusivo(self):
        assert _es_contenido_completo("acceso exclusivo " + "x" * 300) is False

    def test_teaser_membership(self):
        assert _es_contenido_completo("membership plan premium " + "x" * 300) is False


# ══════════════════════════════════════════════════════════
#  _extraer_jsonld
# ══════════════════════════════════════════════════════════


class TestExtraerJsonld:
    def test_jsonld_valido(self):
        html = '<script type="application/ld+json">{"name":"test"}</script>'
        result = _extraer_jsonld(html)
        assert result == {"name": "test"}

    def test_jsonld_invalido(self):
        html = '<script type="application/ld+json">{broken}</script>'
        assert _extraer_jsonld(html) is None

    def test_sin_jsonld(self):
        html = "<html><body>no ld+json</body></html>"
        assert _extraer_jsonld(html) is None

    def test_jsonld_con_article_body(self):
        data = json.dumps({"articleBody": "contenido del artículo" * 20})
        html = f'<script type="application/ld+json">{data}</script>'
        result = _extraer_jsonld(html)
        assert result is not None
        assert "contenido del artículo" in result.get("articleBody", "")


# ══════════════════════════════════════════════════════════
#  _extraer_nextjs_data
# ══════════════════════════════════════════════════════════


class TestExtraerNextjsData:
    def test_nextjs_valido(self):
        html = '<script id="__NEXT_DATA__">{"props":{"pageProps":{}}}</script>'
        result = _extraer_nextjs_data(html)
        assert result == {"props": {"pageProps": {}}}

    def test_nextjs_invalido(self):
        html = '<script id="__NEXT_DATA__">{broken}</script>'
        assert _extraer_nextjs_data(html) is None

    def test_sin_nextjs(self):
        html = "<html><body>no next data</body></html>"
        assert _extraer_nextjs_data(html) is None


# ══════════════════════════════════════════════════════════
#  _html_to_text
# ══════════════════════════════════════════════════════════


class TestHtmlToText:
    def test_texto_simple(self):
        html = "<html><body><p>Hola mundo</p></body></html>"
        result = _html_to_text(html)
        assert "Hola mundo" in result

    def test_remueve_scripts(self):
        html = "<html><body><p>Texto</p><script>alert('x')</script></body></html>"
        result = _html_to_text(html)
        assert "Texto" in result
        assert "alert" not in result

    def test_remueve_styles(self):
        html = "<html><body><p>Texto</p><style>body{color:red}</style></body></html>"
        result = _html_to_text(html)
        assert "Texto" in result


# ══════════════════════════════════════════════════════════
#  _try_bot_ua — mockeando requests.get
# ══════════════════════════════════════════════════════════


class MockResponse:
    """Helper para simular requests.Response."""

    def __init__(self, text: str, status_code: int = 200):
        self.text = text
        self.status_code = status_code


HTML_VALIDO = "<html><body><article>" + "contenido real del artículo " * 50 + "</article></body></html>"
HTML_CORTO = "<html><body><p>corto</p></body></html>"
HTML_PAYWALL = "<html><body><p>Suscribite para seguir leyendo</p></body></html>" + "x" * 300


class TestTryBotUa:
    @patch("paywall_bypass.requests.get")
    def test_exito(self, mock_get):
        mock_get.return_value = MockResponse(HTML_VALIDO)
        result = _try_bot_ua("https://ejemplo.com/articulo")
        assert result is not None
        assert "contenido real" in result

    @patch("paywall_bypass.requests.get")
    def test_contenido_corto(self, mock_get):
        mock_get.return_value = MockResponse(HTML_CORTO)
        result = _try_bot_ua("https://ejemplo.com/articulo")
        assert result is None

    @patch("paywall_bypass.requests.get")
    def test_error_http(self, mock_get):
        mock_get.side_effect = requests.RequestException("timeout")
        result = _try_bot_ua("https://ejemplo.com/articulo")
        assert result is None

    @patch("paywall_bypass.requests.get")
    def test_paywall_detectado(self, mock_get):
        mock_get.return_value = MockResponse(HTML_PAYWALL)
        result = _try_bot_ua("https://ejemplo.com/articulo")
        assert result is None

    @patch("paywall_bypass.requests.get")
    def test_user_agent_googlebot(self, mock_get):
        mock_get.return_value = MockResponse(HTML_VALIDO)
        _try_bot_ua("https://ejemplo.com/articulo")
        # Verificar que se usó Googlebot UA
        call_kwargs = mock_get.call_args[1]
        assert "Googlebot" in call_kwargs["headers"]["User-Agent"]


class TestTryMobileUa:
    @patch("paywall_bypass.requests.get")
    def test_exito(self, mock_get):
        mock_get.return_value = MockResponse(HTML_VALIDO)
        result = _try_mobile_ua("https://ejemplo.com/articulo")
        assert result is not None

    @patch("paywall_bypass.requests.get")
    def test_user_agent_mobile(self, mock_get):
        mock_get.return_value = MockResponse(HTML_VALIDO)
        _try_mobile_ua("https://ejemplo.com/articulo")
        call_kwargs = mock_get.call_args[1]
        assert "Android" in call_kwargs["headers"]["User-Agent"]


# ══════════════════════════════════════════════════════════
#  _try_jsonld
# ══════════════════════════════════════════════════════════


class TestTryJsonld:
    @patch("paywall_bypass.requests.get")
    def test_con_article_body(self, mock_get):
        data = json.dumps({"articleBody": "contenido extenso del artículo " * 30})
        html = f'<script type="application/ld+json">{data}</script>'
        mock_get.return_value = MockResponse(html)
        result = _try_jsonld("https://ejemplo.com/articulo")
        assert result is not None
        assert "contenido extenso" in result

    @patch("paywall_bypass.requests.get")
    def test_sin_article_body(self, mock_get):
        data = json.dumps({"name": "Artículo", "description": "corto"})
        html = f'<script type="application/ld+json">{data}</script>'
        mock_get.return_value = MockResponse(html)
        result = _try_jsonld("https://ejemplo.com/articulo")
        assert result is None

    @patch("paywall_bypass.requests.get")
    def test_error_http(self, mock_get):
        mock_get.side_effect = requests.RequestException("error")
        result = _try_jsonld("https://ejemplo.com/articulo")
        assert result is None

    @patch("paywall_bypass.requests.get")
    def test_con_graph(self, mock_get):
        data = json.dumps({"@graph": [{"articleBody": "contenido en graph " * 30}]})
        html = f'<script type="application/ld+json">{data}</script>'
        mock_get.return_value = MockResponse(html)
        result = _try_jsonld("https://ejemplo.com/articulo")
        assert result is not None
        assert "contenido en graph" in result


# ══════════════════════════════════════════════════════════
#  _try_nextjs_data
# ══════════════════════════════════════════════════════════


class TestTryNextjsData:
    @patch("paywall_bypass.requests.get")
    def test_contenido_en_props(self, mock_get):
        data = json.dumps({
            "props": {
                "pageProps": {
                    "article": {
                        "content": "contenido del artículo nextjs " * 30
                    }
                }
            }
        })
        html = f'<script id="__NEXT_DATA__">{data}</script>'
        mock_get.return_value = MockResponse(html)
        result = _try_nextjs_data("https://ejemplo.com/articulo")
        assert result is not None
        assert "contenido del artículo" in result

    @patch("paywall_bypass.requests.get")
    def test_error_http(self, mock_get):
        mock_get.side_effect = requests.RequestException("error")
        result = _try_nextjs_data("https://ejemplo.com/articulo")
        assert result is None

    @patch("paywall_bypass.requests.get")
    def test_sin_nextjs(self, mock_get):
        mock_get.return_value = MockResponse("<html><body>no data</body></html>")
        result = _try_nextjs_data("https://ejemplo.com/articulo")
        assert result is None


# ══════════════════════════════════════════════════════════
#  _try_amp
# ══════════════════════════════════════════════════════════


class TestTryAmp:
    @patch("paywall_bypass.requests.get")
    def test_amphtml_link(self, mock_get):
        """Encuentra link rel=amphtml y obtiene contenido."""
        html_con_amp = '<html><head><link rel="amphtml" href="https://ejemplo.com/amp/articulo"></head><body>preview</body></html>'

        def side_effect(url, **kwargs):
            if "amp" in url:
                return MockResponse(HTML_VALIDO)
            return MockResponse(html_con_amp)

        mock_get.side_effect = side_effect
        result = _try_amp("https://ejemplo.com/articulo")
        assert result is not None
        assert "contenido real" in result

    @patch("paywall_bypass.requests.get")
    def test_error_http_pagina(self, mock_get):
        mock_get.side_effect = requests.RequestException("error")
        result = _try_amp("https://ejemplo.com/articulo")
        assert result is None

    @patch("paywall_bypass.requests.get")
    def test_sin_amp(self, mock_get):
        mock_get.return_value = MockResponse("<html><body>no amp</body></html>")
        result = _try_amp("https://ejemplo.com/articulo")
        assert result is None


# ══════════════════════════════════════════════════════════
#  _try_12ft_proxy
# ══════════════════════════════════════════════════════════


class TestTry12ftProxy:
    @patch("paywall_bypass.requests.get")
    def test_exito(self, mock_get):
        mock_get.return_value = MockResponse(HTML_VALIDO)
        result = _try_12ft_proxy("https://ejemplo.com/articulo")
        assert result is not None
        assert "contenido real" in result

    @patch("paywall_bypass.requests.get")
    def test_proxy_url_correcta(self, mock_get):
        mock_get.return_value = MockResponse(HTML_VALIDO)
        _try_12ft_proxy("https://ejemplo.com/articulo")
        url = mock_get.call_args[0][0]
        assert "12ft.io/proxy" in url
        assert "ejemplo.com" in url

    @patch("paywall_bypass.requests.get")
    def test_error_http(self, mock_get):
        mock_get.side_effect = requests.RequestException("timeout")
        result = _try_12ft_proxy("https://ejemplo.com/articulo")
        assert result is None


# ══════════════════════════════════════════════════════════
#  fetch_paywalled — orquestador
# ══════════════════════════════════════════════════════════


class TestFetchPaywalled:
    """La cascada prueba técnicas en orden hasta que una funciona."""

    @patch("paywall_bypass._try_bot_ua", return_value="contenido de bot_ua")
    @patch("paywall_bypass._try_mobile_ua")
    @patch("paywall_bypass._try_jsonld")
    @patch("paywall_bypass._try_nextjs_data")
    @patch("paywall_bypass._try_amp")
    @patch("paywall_bypass._try_12ft_proxy")
    def test_tecnicas_se_detienen_en_exito(
        self, mock_12ft, mock_amp, mock_nextjs, mock_jsonld, mock_mobile, mock_bot
    ):
        """Si _try_bot_ua funciona, no llama a las demás."""
        result = fetch_paywalled("https://ejemplo.com/articulo", "TEST")
        assert result == "contenido de bot_ua"
        mock_mobile.assert_not_called()
        mock_jsonld.assert_not_called()
        mock_nextjs.assert_not_called()
        mock_amp.assert_not_called()
        mock_12ft.assert_not_called()

    @patch("paywall_bypass._try_bot_ua", return_value=None)
    @patch("paywall_bypass._try_mobile_ua", return_value=None)
    @patch("paywall_bypass._try_jsonld", return_value="contenido de jsonld")
    @patch("paywall_bypass._try_nextjs_data")
    @patch("paywall_bypass._try_amp")
    @patch("paywall_bypass._try_12ft_proxy")
    def test_cascada_jsonld(
        self, mock_12ft, mock_amp, mock_nextjs, mock_jsonld, mock_mobile, mock_bot
    ):
        """Si bot_ua falla pero jsonld funciona, para ahí."""
        result = fetch_paywalled("https://ejemplo.com/articulo")
        assert result == "contenido de jsonld"
        mock_nextjs.assert_not_called()
        mock_amp.assert_not_called()
        mock_12ft.assert_not_called()

    @patch("paywall_bypass._try_bot_ua", return_value=None)
    @patch("paywall_bypass._try_mobile_ua", return_value=None)
    @patch("paywall_bypass._try_jsonld", return_value=None)
    @patch("paywall_bypass._try_nextjs_data", return_value=None)
    @patch("paywall_bypass._try_amp", return_value=None)
    @patch("paywall_bypass._try_12ft_proxy", return_value=None)
    @patch("paywall_bypass._check_playwright", return_value=False)
    def test_todas_fallan(self, *mocks):
        """Si todas las técnicas fallan, retorna None."""
        result = fetch_paywalled("https://ejemplo.com/articulo")
        assert result is None

    @patch("paywall_bypass._try_bot_ua", return_value=None)
    @patch("paywall_bypass._try_mobile_ua", return_value=None)
    @patch("paywall_bypass._try_jsonld", return_value=None)
    @patch("paywall_bypass._try_nextjs_data", return_value=None)
    @patch("paywall_bypass._try_amp", return_value=None)
    @patch("paywall_bypass._try_12ft_proxy", return_value="contenido de 12ft")
    def test_cascada_12ft(
        self, mock_12ft, mock_amp, mock_nextjs, mock_jsonld, mock_mobile, mock_bot
    ):
        """12ft.io es el penúltimo recurso."""
        result = fetch_paywalled("https://ejemplo.com/articulo")
        assert result == "contenido de 12ft"
