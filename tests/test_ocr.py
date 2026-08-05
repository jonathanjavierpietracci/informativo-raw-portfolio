"""Tests para ocr.py — preprocesamiento de imágenes y OCR con tesseract.

Nota: preprocess() NO maneja errores internamente — deja propagar excepciones.
ocr() raisea FileNotFoundError si la imagen no existe, y deja propagar
excepciones de preprocess().
"""

import sys
import os
import tempfile
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "publisher"))

from unittest.mock import patch, MagicMock
from PIL import Image
from ocr import preprocess, ocr


# ══════════════════════════════════════════════════════════
#  preprocess (usa PIL realmente)
# ══════════════════════════════════════════════════════════

class TestPreprocess:
    def test_preprocess_creates_file(self):
        """Preprocesamiento genera un archivo temporal."""
        tmp = tempfile.NamedTemporaryFile(suffix=".png", delete=False)
        img = Image.new("RGB", (100, 50), color="white")
        img.save(tmp.name)
        tmp.close()

        try:
            result = preprocess(tmp.name)
            assert result is not None
            assert os.path.exists(result)
            assert result.endswith(".png")
        finally:
            if result and os.path.exists(result):
                os.remove(result)
            os.remove(tmp.name)

    def test_preprocess_nonexistent_file(self):
        """Archivo inexistente propaga FileNotFoundError (no hay try/except)."""
        with pytest.raises((FileNotFoundError, OSError)):
            preprocess("/nonexistent/path/image.png")

    def test_preprocess_corrupt_image(self):
        """Imagen corrupta propaga excepción de PIL."""
        tmp = tempfile.NamedTemporaryFile(suffix=".png", delete=False)
        tmp.write(b"not an image")
        tmp.close()
        try:
            with pytest.raises(Exception):
                preprocess(tmp.name)
        finally:
            os.remove(tmp.name)

    def test_preprocess_empty_path(self):
        """Path vacío propaga FileNotFoundError."""
        with pytest.raises((FileNotFoundError, OSError, ValueError)):
            preprocess("")


# ══════════════════════════════════════════════════════════
#  ocr (mockea subprocess para evitar tesseract real)
# ══════════════════════════════════════════════════════════

class TestOcr:
    def test_ocr_success(self):
        """OCR exitoso devuelve texto (mockea subprocess y preprocess)."""
        with patch("ocr.preprocess", return_value="/tmp/img_processed.png"):
            with patch("subprocess.run") as mock_run:
                mock_result = MagicMock()
                mock_result.returncode = 0
                mock_result.stderr = ""
                mock_run.return_value = mock_result
                with patch("builtins.open", MagicMock()) as mock_file:
                    mock_file.return_value.__enter__.return_value.read.return_value = "texto extraído\n"
                    with patch("os.remove"):
                        with patch("os.path.exists", return_value=True):
                            with patch("tempfile.mkstemp", return_value=(0, "/tmp/ocr_test")):
                                with patch("os.close"):
                                    result = ocr("/fake/path.png")
            assert result == "texto extraído"

    def test_ocr_invalid_path(self):
        """Path inválido raisea FileNotFoundError."""
        with pytest.raises(FileNotFoundError):
            ocr("/nonexistent/image.png")

    def test_ocr_empty_path(self):
        """Path vacío raisea FileNotFoundError."""
        with pytest.raises(FileNotFoundError):
            ocr("")

    def test_ocr_raw_mode(self):
        """Modo raw (sin preprocess) intenta tesseract directo."""
        with patch("subprocess.run") as mock_run:
            mock_result = MagicMock()
            mock_result.returncode = 0
            mock_result.stderr = ""
            mock_run.return_value = mock_result
            with patch("os.path.exists", return_value=True):
                with patch("builtins.open", MagicMock()) as mock_file:
                    mock_file.return_value.__enter__.return_value.read.return_value = "raw text\n"
                    with patch("tempfile.mkstemp", return_value=(0, "/tmp/ocr_test")):
                        with patch("os.close"):
                            with patch("os.remove"):
                                result = ocr("/fake/path.png", raw=True)
        assert result == "raw text"

    def test_ocr_tesseract_not_found(self):
        """Si tesseract no está instalado, propaga FileNotFoundError."""
        with patch("os.path.exists", return_value=True):
            with patch("tempfile.mkstemp", return_value=(0, "/tmp/ocr_test")):
                with patch("os.close"):
                    with patch("builtins.open", MagicMock()):
                        with patch("os.remove"):
                            with patch("ocr.preprocess", return_value="/fake/path.png"):
                                with patch("subprocess.run", side_effect=FileNotFoundError("tesseract not found")):
                                    with pytest.raises(FileNotFoundError):
                                        ocr("/fake/path.png", raw=True)
