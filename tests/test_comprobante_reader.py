"""Tests para comprobante_reader.py — OCR de comprobantes de pago."""

import sys
import os
from unittest.mock import patch, MagicMock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "publisher"))

import pytest
import importlib
import comprobante_reader


@pytest.fixture
def patch_monto_deps():
    """Parchea HAS_TESSERACT, HAS_PIL, _preprocess y pytesseract para leer_monto."""
    with patch.object(comprobante_reader, "HAS_TESSERACT", True), \
         patch.object(comprobante_reader, "HAS_PIL", True), \
         patch.object(comprobante_reader, "_preprocess") as mock_prep, \
         patch("comprobante_reader.pytesseract", create=True) as mock_tess:
        yield mock_prep, mock_tess


# ══════════════════════════════════════════════════════════
#  _preprocess
# ══════════════════════════════════════════════════════════


class TestPreprocess:
    @patch("comprobante_reader.Image")
    def test_convierte_grises(self, mock_image):
        mock_img = MagicMock()
        mock_image.open.return_value = mock_img
        mock_img.convert.return_value = mock_img
        result = comprobante_reader._preprocess("/ruta/imagen.jpg")
        assert result is not None
        mock_img.convert.assert_called_with("L")

    @patch("comprobante_reader.Image")
    def test_aplica_threshold(self, mock_image):
        mock_img = MagicMock()
        mock_image.open.return_value = mock_img
        mock_img.convert.return_value = mock_img
        comprobante_reader._preprocess("/ruta/imagen.jpg")
        mock_img.point.assert_called_once()


# ══════════════════════════════════════════════════════════
#  leer_monto
# ══════════════════════════════════════════════════════════


class TestLeerMonto:
    def test_monto_simple(self, patch_monto_deps):
        """$2600 en texto plano."""
        _, mock_tesseract = patch_monto_deps
        mock_tesseract.image_to_string.return_value = "Total: $2600\nGracias"
        result = comprobante_reader.leer_monto("/ruta/img.jpg")
        assert result == 2600

    def test_monto_con_separador_miles(self, patch_monto_deps):
        """$ 1.500 con separador de miles."""
        _, mock_tesseract = patch_monto_deps
        mock_tesseract.image_to_string.return_value = "Monto: $ 1.500\n"
        result = comprobante_reader.leer_monto("/ruta/img.jpg")
        assert result == 1500

    def test_monto_con_decimales(self, patch_monto_deps):
        """$1,234.56 formato americano."""
        _, mock_tesseract = patch_monto_deps
        mock_tesseract.image_to_string.return_value = "Amount: $1,234.56\n"
        result = comprobante_reader.leer_monto("/ruta/img.jpg")
        assert result == 1234

    def test_monto_formato_argentino(self, patch_monto_deps):
        """$ 1.234,56 formato argentino."""
        _, mock_tesseract = patch_monto_deps
        mock_tesseract.image_to_string.return_value = "Monto: $ 1.234,56\n"
        result = comprobante_reader.leer_monto("/ruta/img.jpg")
        assert result == 1234

    def test_monto_grande(self, patch_monto_deps):
        """$15,000 monto grande."""
        _, mock_tesseract = patch_monto_deps
        mock_tesseract.image_to_string.return_value = "Total: $15,000\n"
        result = comprobante_reader.leer_monto("/ruta/img.jpg")
        assert result == 15000

    def test_sin_monto(self, patch_monto_deps):
        """Texto sin patrón de dinero."""
        _, mock_tesseract = patch_monto_deps
        mock_tesseract.image_to_string.return_value = "Gracias por tu compra"
        result = comprobante_reader.leer_monto("/ruta/img.jpg")
        assert result is None

    def test_error_ocr(self, patch_monto_deps):
        """Error en pytesseract devuelve None."""
        _, mock_tesseract = patch_monto_deps
        mock_tesseract.image_to_string.side_effect = Exception("OCR error")
        result = comprobante_reader.leer_monto("/ruta/img.jpg")
        assert result is None

    def test_sin_tesseract(self):
        """Si falta pytesseract, devuelve None."""
        with patch.object(comprobante_reader, "HAS_TESSERACT", False), \
             patch.object(comprobante_reader, "HAS_PIL", True):
            result = comprobante_reader.leer_monto("/ruta/img.jpg")
            assert result is None

    def test_sin_pil(self):
        """Si falta Pillow, devuelve None."""
        with patch.object(comprobante_reader, "HAS_TESSERACT", True), \
             patch.object(comprobante_reader, "HAS_PIL", False):
            result = comprobante_reader.leer_monto("/ruta/img.jpg")
            assert result is None

    def test_monto_con_espacio(self, patch_monto_deps):
        """$ 500 con espacio después del $."""
        _, mock_tesseract = patch_monto_deps
        mock_tesseract.image_to_string.return_value = "Monto: $ 500"
        result = comprobante_reader.leer_monto("/ruta/img.jpg")
        assert result == 500

    def test_monto_0_devuelve_none(self, patch_monto_deps):
        """Monto 0 debe ignorarse."""
        _, mock_tesseract = patch_monto_deps
        mock_tesseract.image_to_string.return_value = "Total: $0"
        result = comprobante_reader.leer_monto("/ruta/img.jpg")
        assert result is None

    def test_pesos_signo_variado(self, patch_monto_deps):
        """Monto con $ pegado al número."""
        _, mock_tesseract = patch_monto_deps
        mock_tesseract.image_to_string.return_value = "ARS $3500"
        result = comprobante_reader.leer_monto("/ruta/img.jpg")
        assert result == 3500

    def test_pesos_monto_con_punto_miles(self, patch_monto_deps):
        """$2.600 con punto de miles (sin decimales)."""
        _, mock_tesseract = patch_monto_deps
        mock_tesseract.image_to_string.return_value = "Monto: $2.600"
        result = comprobante_reader.leer_monto("/ruta/img.jpg")
        assert result == 2600
