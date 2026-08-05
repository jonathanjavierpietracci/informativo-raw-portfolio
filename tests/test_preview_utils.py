"""Tests para preview_utils.py — extracción de previews/copetes en vivo."""

import sys
import os
from unittest.mock import patch, MagicMock
from bs4 import BeautifulSoup

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest

from preview_utils import (
    _es_boilerplate,
    _primer_parrafo_valido,
    extract_preview_from_html,
    fetch_and_enrich,
    MAX_PREVIEW_LEN,
    BOILERPLATES,
)


# ══════════════════════════════════════════════════════════
#  _es_boilerplate
# ══════════════════════════════════════════════════════════


class TestEsBoilerplate:
    def test_suscripcion_tener_todo(self):
        assert _es_boilerplate("con una sola suscripción podés tener todo")

    def test_suscripcion_contenidos(self):
        assert _es_boilerplate("para disfrutar los contenidos de La Nación")

    def test_javascript_activar(self):
        assert _es_boilerplate("es necesario que actives javascript")

    def test_javascript_necesitas(self):
        assert _es_boilerplate("necesitas activar javascript en tu navegador")

    def test_javascript_ingles(self):
        assert _es_boilerplate("you need to enable javascript")

    def test_infobae_preferidos(self):
        assert _es_boilerplate("agrega infobae a tus medios preferidos")

    def test_sin_conexion(self):
        assert _es_boilerplate("no disponible sin conexión")

    def test_favorite_sources_literal(self):
        """Solo matchea si aparece el * literal."""
        assert _es_boilerplate("add * to your favorite sources")

    def test_agrega_tus_medios(self):
        assert _es_boilerplate("Agrega LA NACION a tus medios preferidos")

    def test_agrega_tus_medios_variante(self):
        assert _es_boilerplate("Agregá a tus medios preferidos")

    def test_texto_normal_no_es_boilerplate(self):
        assert not _es_boilerplate(
            "El Senado aprobó la ley de movilidad jubilatoria con 42 votos a favor"
        )

    def test_texto_corto_no_es_boilerplate(self):
        assert not _es_boilerplate("Hola mundo")

    def test_vacio(self):
        assert not _es_boilerplate("")

    def test_case_insensitive(self):
        """El chequeo es case-insensitive."""
        assert _es_boilerplate("Es Necesario Que Actives Javascript")

    def test_no_falsa_positivo_texto_normal(self):
        """Texto noticioso normal NO es boilerplate."""
        assert not _es_boilerplate(
            "El Senado aprobó la ley de movilidad jubilatoria con 42 votos a favor"
        )

    def test_parcial_dentro_de_texto(self):
        """Boilerplate como parte de un texto más largo."""
        assert _es_boilerplate(
            "Antes de continuar, es necesario que actives javascript en tu navegador"
        )

    def test_noticia_valida_no_contiene_boilerplate(self):
        assert not _es_boilerplate(
            "El presidente anunció nuevas medidas económicas para el segundo semestre"
        )


# ══════════════════════════════════════════════════════════
#  _primer_parrafo_valido
# ══════════════════════════════════════════════════════════


class TestPrimerParrafoValido:
    def test_primer_parrafo_valido(self):
        html = "<div><p>Texto corto</p><p>Este es un párrafo válido con contenido significativo</p></div>"
        soup = BeautifulSoup(html, "html.parser")
        result = _primer_parrafo_valido(soup)
        assert result == "Este es un párrafo válido con contenido significativo"

    def test_salta_boilerplate(self):
        html = (
            "<div>"
            "<p>es necesario que actives javascript</p>"
            "<p>Este es el párrafo real con información importante de la noticia</p>"
            "</div>"
        )
        soup = BeautifulSoup(html, "html.parser")
        result = _primer_parrafo_valido(soup)
        assert "javascript" not in result
        assert "información importante" in result

    def test_salta_texto_corto(self):
        html = "<div><p>Corto</p><p>Este párrafo tiene suficiente longitud como para ser considerado válido</p></div>"
        soup = BeautifulSoup(html, "html.parser")
        result = _primer_parrafo_valido(soup)
        assert result == "Este párrafo tiene suficiente longitud como para ser considerado válido"

    def test_sin_parrafos_validos(self):
        html = "<div><p>corto</p><p></p></div>"
        soup = BeautifulSoup(html, "html.parser")
        result = _primer_parrafo_valido(soup)
        assert result == ""

    def test_contenedor_especifico(self):
        html = (
            "<div>"
            "<p>Basura</p>"
            "<article><p>Artículo válido con contenido importante para la noticia</p></article>"
            "</div>"
        )
        soup = BeautifulSoup(html, "html.parser")
        article = soup.find("article")
        result = _primer_parrafo_valido(soup, article)
        assert "Artículo válido" in result

    def test_contenedor_vacio(self):
        html = "<div><p>Nada</p></div>"
        soup = BeautifulSoup(html, "html.parser")
        empty = soup.find("span")  # no existe
        result = _primer_parrafo_valido(soup, empty)
        assert result == ""


# ══════════════════════════════════════════════════════════
#  extract_preview_from_html — Estrategias 1-7
# ══════════════════════════════════════════════════════════


class TestExtractPreviewEstrategia1:
    """Estrategia 1: <p> con clase lead/excerpt/summary/lede."""

    def test_clase_lead(self):
        html = '<html><body><p class="lead">Este es el lead con contenido importante de la noticia</p></body></html>'
        result = extract_preview_from_html(html, "https://ejemplo.com/noticia")
        assert "lead" in result.lower() or "importante" in result

    def test_clase_excerpt(self):
        html = '<html><body><p class="excerpt">Este es el excerpt de la noticia importante del día</p></body></html>'
        result = extract_preview_from_html(html, "https://ejemplo.com/noticia")
        assert "excerpt" in result or "importante" in result

    def test_clase_summary(self):
        html = '<html><body><p class="summary">Este es el summary de la noticia más relevante</p></body></html>'
        result = extract_preview_from_html(html, "https://ejemplo.com/noticia")
        assert "summary" in result or "relevante" in result

    def test_clase_lede(self):
        html = '<html><body><p class="lede">Este es el lede de la noticia principal de hoy</p></body></html>'
        result = extract_preview_from_html(html, "https://ejemplo.com/noticia")
        assert "lede" in result or "principal" in result

    def test_multiple_clases_contiene_lead(self):
        html = '<html><body><p class="article-lead highlight">Contenido importante de la noticia del día</p></body></html>'
        result = extract_preview_from_html(html, "https://ejemplo.com/noticia")
        assert "importante" in result

    def test_lead_pero_boilerplate(self):
        html = '<html><body><p class="lead">es necesario que actives javascript para continuar</p></body></html>'
        result = extract_preview_from_html(html, "https://ejemplo.com/noticia")
        assert result == ""

    def test_lead_corto(self):
        html = '<html><body><p class="lead">Corto</p></body></html>'
        result = extract_preview_from_html(html, "https://ejemplo.com/noticia")
        assert result == ""


class TestExtractPreviewEstrategia2:
    """Estrategia 2: Primer <p> después de <h1>/<h2>."""

    def test_despues_h1(self):
        html = "<html><body><h1>Título</h1><p>Este es el primer párrafo después del título con información útil</p></body></html>"
        result = extract_preview_from_html(html, "https://ejemplo.com/noticia")
        assert "primer párrafo después del título" in result

    def test_despues_h2(self):
        html = "<html><body><h2>Subtítulo</h2><p>Párrafo que sigue al subtítulo con datos importantes de la noticia</p></body></html>"
        result = extract_preview_from_html(html, "https://ejemplo.com/noticia")
        assert "sigue al subtítulo" in result

    def test_h1_con_boilerplate_adyacente(self):
        html = "<html><body><h1>Título</h1><p>es necesario que actives javascript</p></body></html>"
        result = extract_preview_from_html(html, "https://ejemplo.com/noticia")
        assert result == ""

    def test_h1_sin_p_despues(self):
        html = "<html><body><h1>Título</h1><span>Texto suelto</span></body></html>"
        result = extract_preview_from_html(html, "https://ejemplo.com/noticia")
        assert result == ""


class TestExtractPreviewEstrategia3:
    """Estrategia 3: Dentro de <article>, .post-content, .entry-content."""

    def test_dentro_article(self):
        html = "<html><body><article><p>Dentro del article con contenido importante de la noticia</p></article></body></html>"
        result = extract_preview_from_html(html, "https://ejemplo.com/noticia")
        assert "Dentro del article" in result

    def test_dentro_post_content(self):
        html = '<html><body><div class="post-content"><p>Dentro de post-content con la información relevante del día</p></div></body></html>'
        result = extract_preview_from_html(html, "https://ejemplo.com/noticia")
        assert "post-content" in result or "información relevante" in result

    def test_dentro_entry_content(self):
        html = '<html><body><div class="entry-content"><p>Dentro de entry-content con detalles importantes de la noticia</p></div></body></html>'
        result = extract_preview_from_html(html, "https://ejemplo.com/noticia")
        assert "entry-content" in result or "detalles importantes" in result

    def test_article_vacio(self):
        html = "<html><body><article><p>Corto</p></article></body></html>"
        result = extract_preview_from_html(html, "https://ejemplo.com/noticia")
        assert result == ""

    def test_article_con_boilerplate(self):
        html = "<html><body><article><p>agrega infobae a tus medios preferidos</p></article></body></html>"
        result = extract_preview_from_html(html, "https://ejemplo.com/noticia")
        assert result == ""


class TestExtractPreviewEstrategia4:
    """Estrategia 4: Cualquier <p> no vacío."""

    def test_cualquier_p(self):
        html = "<html><body><div><p>Un párrafo cualquiera con contenido suficiente para ser considerado preview válido</p></div></body></html>"
        result = extract_preview_from_html(html, "https://ejemplo.com/noticia")
        assert "párrafo cualquiera" in result

    def test_solo_boilerplate_y_un_p_valido(self):
        html = "<html><body><p>es necesario que actives javascript</p><p>El único párrafo válido con información real de la noticia de hoy</p></body></html>"
        result = extract_preview_from_html(html, "https://ejemplo.com/noticia")
        assert "único párrafo válido" in result


class TestExtractPreviewEstrategia5:
    """Estrategia 5: og:description."""

    def test_og_description(self):
        html = '<html><head><meta property="og:description" content="Descripción de Open Graph con contenido relevante de la noticia"></head><body><p>Corto</p></body></html>'
        result = extract_preview_from_html(html, "https://ejemplo.com/noticia")
        assert "Open Graph" in result

    def test_og_description_vacio(self):
        html = '<html><head><meta property="og:description" content=""></head><body><p>Corto</p></body></html>'
        result = extract_preview_from_html(html, "https://ejemplo.com/noticia")
        assert result == ""

    def test_og_description_boilerplate(self):
        html = '<html><head><meta property="og:description" content="es necesario que actives javascript"></head><body><p>Corto</p></body></html>'
        result = extract_preview_from_html(html, "https://ejemplo.com/noticia")
        assert result == ""


class TestExtractPreviewEstrategia6:
    """Estrategia 6: twitter:description."""

    def test_twitter_description(self):
        html = '<html><head><meta name="twitter:description" content="Descripción de Twitter con información importante de la noticia"></head><body><p>Corto</p></body></html>'
        result = extract_preview_from_html(html, "https://ejemplo.com/noticia")
        assert "Twitter" in result or "información importante" in result

    def test_twitter_description_vacio(self):
        html = '<html><head><meta name="twitter:description" content=""></head><body><p>Corto</p></body></html>'
        result = extract_preview_from_html(html, "https://ejemplo.com/noticia")
        assert result == ""


class TestExtractPreviewEstrategia7:
    """Estrategia 7: meta[name=description] (último recurso)."""

    def test_meta_description(self):
        html = '<html><head><meta name="description" content="Meta description con contenido relevante de la noticia"></head><body><p>Corto</p></body></html>'
        result = extract_preview_from_html(html, "https://ejemplo.com/noticia")
        assert "Meta description" in result

    def test_meta_description_vacio(self):
        html = '<html><head><meta name="description" content=""></head><body><p>Corto</p></body></html>'
        result = extract_preview_from_html(html, "https://ejemplo.com/noticia")
        assert result == ""

    def test_meta_description_boilerplate(self):
        html = '<html><head><meta name="description" content="no disponible sin conexión"></head><body><p>Corto</p></body></html>'
        result = extract_preview_from_html(html, "https://ejemplo.com/noticia")
        assert result == ""


class TestExtractPreviewFallback:
    """Sin preview en ninguna estrategia."""

    def test_html_vacio(self):
        result = extract_preview_from_html("<html><head></head><body></body></html>", "https://ejemplo.com/noticia")
        assert result == ""

    def test_solo_scripts_y_styles(self):
        html = "<html><head></head><body><script>alert('hola')</script><style>body{color:red}</style></body></html>"
        result = extract_preview_from_html(html, "https://ejemplo.com/noticia")
        assert result == ""

    def test_solo_boilerplate(self):
        html = "<html><body><p>es necesario que actives javascript en tu navegador para continuar leyendo</p></body></html>"
        result = extract_preview_from_html(html, "https://ejemplo.com/noticia")
        assert result == ""

    def test_solo_nav_y_footer(self):
        html = "<html><body><nav><p>Navegación con contenido largo que debería ser ignorado por ser nav</p></nav><footer><p>Footer con texto largo también ignorado por ser footer</p></footer></body></html>"
        result = extract_preview_from_html(html, "https://ejemplo.com/noticia")
        assert result == ""


class TestExtractPreviewGeneral:
    """Casos generales y bordes."""

    def test_truncamiento_max_preview_len(self):
        texto_largo = "a" * (MAX_PREVIEW_LEN + 200)
        html = f"<html><body><p>{texto_largo}</p></body></html>"
        result = extract_preview_from_html(html, "https://ejemplo.com/noticia")
        assert len(result) <= MAX_PREVIEW_LEN

    def test_scripts_style_eliminados(self):
        html = "<html><body><script>var x=1;</script><style>.cls{color:red}</style><p>El único párrafo válido con contenido real de la noticia</p></body></html>"
        result = extract_preview_from_html(html, "https://ejemplo.com/noticia")
        assert "script" not in result
        assert "var x" not in result
        assert "color:red" not in result

    def test_exception_manejada(self):
        """Cualquier excepción retorna string vacío."""
        # Mockeamos BeautifulSoup para que falle
        with patch("preview_utils.BeautifulSoup", side_effect=Exception("boom")):
            result = extract_preview_from_html("mal html", "https://ejemplo.com/noticia")
            assert result == ""

    def test_strategias_orden_correcto(self):
        """Si estrategia 1 encuentra, las demás no se ejecutan."""
        html = (
            '<html><head>'
            '<meta property="og:description" content="OG desc que no debería aparecer">'
            '</head><body>'
            '<p class="lead">Lead que debería ganar por estrategia 1</p>'
            '<p>Párrafo normal que no debería aparecer</p>'
            '</body></html>'
        )
        result = extract_preview_from_html(html, "https://ejemplo.com/noticia")
        assert "Lead que debería ganar" in result
        assert "OG desc" not in result

    def test_og_description_antes_que_meta_description(self):
        """og:description tiene prioridad sobre meta description."""
        html = (
            '<html><head>'
            '<meta property="og:description" content="OG: descripción con contenido relevante de la noticia">'
            '<meta name="description" content="Meta: descripción que no debería ganar">'
            '</head><body><p>Corto</p></body></html>'
        )
        result = extract_preview_from_html(html, "https://ejemplo.com/noticia")
        assert "OG:" in result
        assert "Meta:" not in result

    def test_twitter_description_fallback(self):
        """twitter:description funciona si og:description no está."""
        html = (
            '<html><head>'
            '<meta name="twitter:description" content="Twitter desc con información importante">'
            '</head><body><p>Corto</p></body></html>'
        )
        result = extract_preview_from_html(html, "https://ejemplo.com/noticia")
        assert "Twitter desc" in result


# ══════════════════════════════════════════════════════════
#  fetch_and_enrich
# ══════════════════════════════════════════════════════════


class TestFetchAndEnrich:
    @patch("preview_utils.requests.get")
    def test_fetch_exitoso(self, mock_get):
        """Fetch exitoso y extracción."""
        mock_resp = MagicMock()
        mock_resp.text = "<html><body><p>Párrafo exitoso con contenido importante de la noticia</p></body></html>"
        mock_resp.raise_for_status = MagicMock()
        mock_get.return_value = mock_resp

        result = fetch_and_enrich("https://ejemplo.com/noticia")
        assert "Párrafo exitoso" in result

    @patch("preview_utils.requests.get")
    def test_fetch_error_request(self, mock_get):
        """RequestException devuelve string vacío."""
        mock_get.side_effect = __import__("requests").exceptions.RequestException("Timeout")

        result = fetch_and_enrich("https://ejemplo.com/noticia")
        assert result == ""

    @patch("preview_utils.requests.get")
    def test_fetch_timeout(self, mock_get):
        """Timeout también es RequestException."""
        mock_get.side_effect = __import__("requests").exceptions.Timeout("timed out")

        result = fetch_and_enrich("https://ejemplo.com/noticia")
        assert result == ""

    @patch("preview_utils.requests.get")
    def test_fetch_http_error_404(self, mock_get):
        """HTTP 404 es HTTPError (subclase de RequestException)."""
        mock_resp = MagicMock()
        mock_resp.raise_for_status.side_effect = __import__("requests").exceptions.HTTPError("404 Not Found")
        mock_get.return_value = mock_resp

        result = fetch_and_enrich("https://ejemplo.com/noticia")
        assert result == ""

    @patch("preview_utils.requests.get")
    def test_fetch_exception_inesperada(self, mock_get):
        """Excepción inesperada devuelve string vacío."""
        mock_get.side_effect = ValueError("algo inesperado")

        result = fetch_and_enrich("https://ejemplo.com/noticia")
        assert result == ""

    @patch("preview_utils.requests.get")
    def test_fetch_url_vacia(self, mock_get):
        """URL vacía."""
        mock_get.side_effect = __import__("requests").exceptions.MissingSchema("No schema")

        result = fetch_and_enrich("")
        assert result == ""

    @patch("preview_utils.requests.get")
    def test_timeout_param_pasado(self, mock_get):
        """El timeout se pasa a requests.get."""
        mock_resp = MagicMock()
        mock_resp.text = "<html><body><p>Texto válido con contenido de prueba suficiente</p></body></html>"
        mock_resp.raise_for_status = MagicMock()
        mock_get.return_value = mock_resp

        fetch_and_enrich("https://ejemplo.com/noticia", timeout=30)
        mock_get.assert_called_once()
        _, kwargs = mock_get.call_args
        assert kwargs.get("timeout") == 30

    @patch("preview_utils.requests.get")
    def test_user_agent_pasado(self, mock_get):
        """User-Agent del config se pasa en headers."""
        from config import USER_AGENT
        mock_resp = MagicMock()
        mock_resp.text = "<html><body><p>Texto con contenido suficiente para ser válido como preview</p></body></html>"
        mock_resp.raise_for_status = MagicMock()
        mock_get.return_value = mock_resp

        fetch_and_enrich("https://ejemplo.com/noticia")
        _, kwargs = mock_get.call_args
        assert kwargs["headers"]["User-Agent"] == USER_AGENT
