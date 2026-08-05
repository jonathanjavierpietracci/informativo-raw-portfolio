"""Tests para scrape_image.py — descarga de imágenes y OCR."""
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "publisher"))

from unittest.mock import patch, MagicMock, mock_open
import pytest


class TestDescargar:
    """Tests para descargar()."""

    @patch("scrape_image.urllib.request.urlopen")
    @patch("scrape_image.tempfile.mkstemp", return_value=(3, "/tmp/img.png"))
    @patch("builtins.open", new_callable=mock_open)
    @patch("os.close")
    def test_descarga_png(self, mock_close, mock_file, mock_temp, mock_urlopen):
        """Descarga PNG exitosa."""
        from scrape_image import descargar

        mock_resp = MagicMock()
        mock_resp.read.return_value = b"imagedata"
        mock_resp.headers.get.return_value = "image/png"
        mock_urlopen.return_value.__enter__.return_value = mock_resp

        path = descargar("https://ejemplo.com/img.png")
        assert path == "/tmp/img.png"
        mock_file().write.assert_called_once_with(b"imagedata")
        mock_close.assert_called_once_with(3)

    @patch("scrape_image.urllib.request.urlopen")
    @patch("scrape_image.tempfile.mkstemp", return_value=(3, "/tmp/img.jpg"))
    @patch("builtins.open", new_callable=mock_open)
    @patch("os.close")
    def test_descarga_jpg(self, mock_close, mock_file, mock_temp, mock_urlopen):
        """Content-Type image/jpeg usa extensión .jpg."""
        from scrape_image import descargar

        mock_resp = MagicMock()
        mock_resp.read.return_value = b"imagedata"
        mock_resp.headers.get.return_value = "image/jpeg"
        mock_urlopen.return_value.__enter__.return_value = mock_resp

        path = descargar("https://ejemplo.com/foto")
        assert path.endswith(".jpg")

    @patch("scrape_image.urllib.request.urlopen")
    def test_http_error(self, mock_urlopen):
        """HTTP error lanza RuntimeError."""
        from scrape_image import descargar
        import urllib.error

        mock_urlopen.side_effect = urllib.error.HTTPError(
            "https://ejemplo.com", 404, "Not Found", {}, None
        )

        with pytest.raises(RuntimeError, match="HTTP 404"):
            descargar("https://ejemplo.com/404")

    @patch("scrape_image.urllib.request.urlopen")
    def test_network_error(self, mock_urlopen):
        """Error de red lanza RuntimeError."""
        from scrape_image import descargar
        import urllib.error

        mock_urlopen.side_effect = urllib.error.URLError("Connection refused")

        with pytest.raises(RuntimeError, match="Error de red"):
            descargar("https://ejemplo.com/timeout")


class TestExtraerTexto:
    """Tests para extraer_texto()."""

    @patch("scrape_image.descargar", return_value="/tmp/img.png")
    @patch("scrape_image.ocr", return_value="texto extraído")
    @patch("os.path.exists", return_value=True)
    @patch("os.remove")
    def test_url_con_ocr(self, mock_remove, mock_exists, mock_ocr, mock_descargar):
        """URL descarga, corre OCR, limpia temporal."""
        from scrape_image import extraer_texto

        resultado = extraer_texto("https://ejemplo.com/img.png")
        assert resultado == "texto extraído"
        mock_descargar.assert_called_once_with("https://ejemplo.com/img.png")
        mock_ocr.assert_called_once_with("/tmp/img.png", raw=False)
        mock_remove.assert_called_once_with("/tmp/img.png")

    @patch("scrape_image.descargar", return_value="/tmp/img.png")
    @patch("scrape_image.ocr", return_value="texto raw")
    @patch("os.path.exists", return_value=True)
    @patch("os.remove")
    def test_raw_mode(self, mock_remove, mock_exists, mock_ocr, mock_descargar):
        """raw=True se pasa a ocr()."""
        from scrape_image import extraer_texto

        resultado = extraer_texto("https://ejemplo.com/img.png", raw=True)
        mock_ocr.assert_called_once_with("/tmp/img.png", raw=True)

    @patch("scrape_image.descargar", return_value="/tmp/img.png")
    @patch("scrape_image.ocr", return_value="")
    @patch("os.path.exists", return_value=True)
    @patch("os.remove")
    def test_ocr_devuelve_vacio(self, mock_remove, mock_exists, mock_ocr, mock_descargar):
        """OCR que devuelve vacío no es error."""
        from scrape_image import extraer_texto

        resultado = extraer_texto("https://ejemplo.com/img.png")
        assert resultado == ""

    @patch("scrape_image.descargar")
    @patch("scrape_image.ocr", return_value="texto")
    @patch("os.path.exists", return_value=True)
    def test_ruta_local(self, mock_exists, mock_ocr, mock_descargar):
        """Ruta local no descarga, corre OCR directo."""
        from scrape_image import extraer_texto

        resultado = extraer_texto("/ruta/local/img.png")
        assert resultado == "texto"
        mock_descargar.assert_not_called()
        mock_ocr.assert_called_once_with("/ruta/local/img.png", raw=False)

    @patch("scrape_image.descargar")
    @patch("scrape_image.ocr")
    @patch("os.path.exists", return_value=False)
    def test_ruta_local_inexistente(self, mock_exists, mock_ocr, mock_descargar):
        """Ruta local inexistente lanza FileNotFoundError."""
        from scrape_image import extraer_texto

        with pytest.raises(FileNotFoundError, match="no encontrado"):
            extraer_texto("/ruta/no/existe.png")
        mock_descargar.assert_not_called()
        mock_ocr.assert_not_called()

    @patch("scrape_image.descargar", side_effect=RuntimeError("HTTP 403"))
    @patch("scrape_image.ocr")
    def test_error_descarga_se_propaga(self, mock_ocr, mock_descargar):
        """Error en descarga se propaga a extraer_texto."""
        from scrape_image import extraer_texto

        with pytest.raises(RuntimeError, match="HTTP 403"):
            extraer_texto("https://ejemplo.com/prohibido")
        mock_ocr.assert_not_called()


class TestMain:
    """Tests para main() — CLI."""

    @patch("scrape_image.extraer_texto", return_value="texto")
    def test_url_unica(self, mock_extraer):
        """Uso básico con una URL."""
        with patch("sys.argv", ["scrape_image.py", "https://ejemplo.com/img.png"]):
            from scrape_image import main
            main()
        mock_extraer.assert_called_once_with("https://ejemplo.com/img.png", raw=False)

    @patch("scrape_image.extraer_texto", return_value="texto")
    def test_multiple_urls(self, mock_extraer):
        """Batch: múltiples URLs."""
        with patch("sys.argv", ["scrape_image.py", "url1", "url2", "url3"]):
            from scrape_image import main
            main()
        assert mock_extraer.call_count == 3

    @patch("scrape_image.extraer_texto", return_value="texto")
    def test_output_flag(self, mock_extraer):
        """--output escribe a archivo."""
        import io

        output_data = io.StringIO()
        with patch("sys.argv", ["scrape_image.py", "https://ejemplo.com/img.png",
                                "--output", "/tmp/salida.txt"]), \
             patch("builtins.open", return_value=output_data):
            from scrape_image import main
            main()
        mock_extraer.assert_called_once()

    @patch("scrape_image.extraer_texto", side_effect=RuntimeError("OCR falló"))
    def test_error_en_ocr_no_crashea(self, mock_extraer):
        """Error en OCR se captura y muestra, no corta el batch."""
        with patch("sys.argv", ["scrape_image.py", "url1", "url2"]), \
             patch("sys.stderr"):
            from scrape_image import main
            main()  # no debe lanzar excepción
        assert mock_extraer.call_count == 2

    @patch("scrape_image.extraer_texto", return_value="texto")
    def test_raw_flag(self, mock_extraer):
        """--raw se pasa a extraer_texto."""
        with patch("sys.argv", ["scrape_image.py", "--raw",
                                "https://ejemplo.com/img.png"]):
            from scrape_image import main
            main()
        mock_extraer.assert_called_once_with("https://ejemplo.com/img.png", raw=True)
