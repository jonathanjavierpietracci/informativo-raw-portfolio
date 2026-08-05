"""Tests para preview_enricher.py — enriquecedor de previews vía BD + live fetch."""

import sys
import os
import json
from unittest.mock import patch, MagicMock
import sqlite3

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest

from preview_enricher import enrich_articles, main

# Patch print at module level con create=True para interceptar print() de main()
_PRINT_PATH = "preview_enricher.print"


# ══════════════════════════════════════════════════════════
#  enrich_articles
# ══════════════════════════════════════════════════════════


class TestEnrichArticles:
    def _mock_cursor(self, rows: list | None = None):
        """Crea un mock de cursor que devuelve rows específicos."""
        cursor = MagicMock()
        if rows is not None:
            # Simular fetchone que itera sobre rows
            iterator = iter(rows)
            cursor.fetchone.side_effect = lambda: next(iterator, None)
        else:
            cursor.fetchone.return_value = None
        return cursor

    def test_articulo_no_encontrado(self):
        """Artículo inexistente en BD devuelve string vacío."""
        conn = MagicMock()
        cursor = self._mock_cursor([None])  # no encontrado
        conn.cursor.return_value = cursor

        with patch("preview_enricher.sqlite3.connect", return_value=conn):
            result = enrich_articles([999])

        assert result == {999: ""}
        cursor.execute.assert_called_once()
        assert (999,) in cursor.execute.call_args[0]

    def test_articulo_con_preview_existente(self):
        """Artículo con preview no vacío, no hace fetch."""
        conn = MagicMock()
        row = MagicMock()
        row.__getitem__.side_effect = lambda k: {
            "id": 1, "url": "https://ejemplo.com/noticia", "preview": "Preview existente con contenido importante"
        }[k]
        row.__getitem__.return_value = "Preview existente"
        # Fix: row["preview"] should return the preview, row["url"] the url
        def row_getitem(k):
            if k == "preview":
                return "Preview existente con contenido importante"
            elif k == "url":
                return "https://ejemplo.com/noticia"
            elif k == "id":
                return 1
            return ""
        row.__getitem__.side_effect = row_getitem
        cursor = self._mock_cursor([row])
        conn.cursor.return_value = cursor

        with patch("preview_enricher.sqlite3.connect", return_value=conn):
            with patch("preview_enricher.preview_utils.fetch_and_enrich") as mock_fetch:
                result = enrich_articles([1])

        assert result == {1: "Preview existente con contenido importante"}
        mock_fetch.assert_not_called()

    def test_articulo_necesita_enrich(self):
        """Artículo sin preview, hace fetch_and_enrich."""
        conn = MagicMock()
        row = MagicMock()
        def row_getitem(k):
            if k == "preview":
                return ""  # preview vacío
            elif k == "url":
                return "https://ejemplo.com/noticia"
            elif k == "id":
                return 2
            return ""
        row.__getitem__.side_effect = row_getitem
        cursor = self._mock_cursor([row])
        conn.cursor.return_value = cursor

        with patch("preview_enricher.sqlite3.connect", return_value=conn):
            with patch("preview_enricher.preview_utils.fetch_and_enrich", return_value="Preview enriquecido con contenido fresco de la URL") as mock_fetch:
                result = enrich_articles([2])

        assert result == {2: "Preview enriquecido con contenido fresco de la URL"}
        mock_fetch.assert_called_once_with("https://ejemplo.com/noticia", 10)

    def test_articulo_preview_con_solo_espacios(self):
        """Preview con solo whitespace cuenta como vacío, necesita enrich."""
        conn = MagicMock()
        row = MagicMock()
        def row_getitem(k):
            if k == "preview":
                return "   \n  "  # solo espacios
            elif k == "url":
                return "https://ejemplo.com/noticia"
            elif k == "id":
                return 3
            return ""
        row.__getitem__.side_effect = row_getitem
        cursor = self._mock_cursor([row])
        conn.cursor.return_value = cursor

        with patch("preview_enricher.sqlite3.connect", return_value=conn):
            with patch("preview_enricher.preview_utils.fetch_and_enrich", return_value="Preview nuevo desde la URL") as mock_fetch:
                result = enrich_articles([3])

        assert result == {3: "Preview nuevo desde la URL"}
        mock_fetch.assert_called_once()

    def test_multiples_articulos(self):
        """Varios artículos: algunos con preview, otros sin."""
        conn = MagicMock()

        rows_data = [
            {"id": 1, "url": "https://a.com/1", "preview": "Preview existente de A"},
            {"id": 2, "url": "https://b.com/2", "preview": ""},  # necesita enrich
            {"id": 3, "url": "https://c.com/3", "preview": "Preview existente de C"},
        ]

        def make_row(data):
            r = MagicMock()
            r.__getitem__.side_effect = lambda k: data[k]
            return r

        rows = [make_row(d) for d in rows_data]
        iterator = iter(rows)
        cursor = MagicMock()
        cursor.fetchone.side_effect = lambda: next(iterator, None)
        conn.cursor.return_value = cursor

        def fetch_side(url, timeout):
            if "b.com" in url:
                return "Preview enriquecido de B"
            return ""

        with patch("preview_enricher.sqlite3.connect", return_value=conn):
            with patch("preview_enricher.preview_utils.fetch_and_enrich", side_effect=fetch_side) as mock_fetch:
                result = enrich_articles([1, 2, 3])

        assert result == {
            1: "Preview existente de A",
            2: "Preview enriquecido de B",
            3: "Preview existente de C",
        }
        assert mock_fetch.call_count == 1

    def test_error_bd(self):
        """Error de BD devuelve strings vacíos para todos."""
        with patch("preview_enricher.sqlite3.connect", side_effect=sqlite3.Error("Disk full")):
            result = enrich_articles([1, 2, 3])

        assert result == {1: "", 2: "", 3: ""}

    def test_timeout_pasado(self):
        """Timeout personalizado se pasa a fetch_and_enrich."""
        conn = MagicMock()
        row = MagicMock()
        def row_getitem(k):
            if k == "preview": return ""
            elif k == "url": return "https://ejemplo.com/noticia"
            elif k == "id": return 5
            return ""
        row.__getitem__.side_effect = row_getitem
        cursor = self._mock_cursor([row])
        conn.cursor.return_value = cursor

        with patch("preview_enricher.sqlite3.connect", return_value=conn):
            with patch("preview_enricher.preview_utils.fetch_and_enrich") as mock_fetch:
                enrich_articles([5], timeout=30)

        mock_fetch.assert_called_once_with("https://ejemplo.com/noticia", 30)


# ══════════════════════════════════════════════════════════
#  main (CLI)
# ══════════════════════════════════════════════════════════


class TestMainCLI:
    @patch("preview_enricher.enrich_articles", return_value={1: "preview de prueba con contenido importante"})
    @patch("preview_enricher.print", create=True)
    def test_json_output(self, mock_print, mock_enrich):
        """Salida JSON por default."""
        testargs = ["preview_enricher.py", "--ids", "1"]
        with patch.object(sys, "argv", testargs):
            main()

        mock_print.assert_called_once()
        output = mock_print.call_args[0][0]
        parsed = json.loads(output)
        assert parsed == {"1": "preview de prueba con contenido importante"}

    @patch("preview_enricher.enrich_articles", return_value={1: "preview con comillas \"dobles\" y texto"})
    @patch("preview_enricher.print", create=True)
    def test_csv_output_escaping(self, mock_print, mock_enrich):
        """Salida CSV escapa comillas dobles."""
        testargs = ["preview_enricher.py", "--ids", "1", "--output", "csv"]
        with patch.object(sys, "argv", testargs):
            main()

        mock_print.assert_called_once()
        output = mock_print.call_args[0][0]
        assert '1,"preview con comillas ""dobles"" y texto"' == output

    @patch("preview_enricher.enrich_articles", return_value={})
    @patch("preview_enricher.print", create=True)
    def test_csv_output_vacio(self, mock_print, mock_enrich):
        """CSV con resultado vacío."""
        testargs = ["preview_enricher.py", "--ids", "999", "--output", "csv"]
        with patch.object(sys, "argv", testargs):
            main()

        mock_print.assert_not_called()

    @patch("preview_enricher.enrich_articles", return_value={1: "preview uno", 2: "preview dos"})
    @patch("preview_enricher.print", create=True)
    def test_csv_multiple(self, mock_print, mock_enrich):
        """CSV con múltiples artículos."""
        testargs = ["preview_enricher.py", "--ids", "1,2", "--output", "csv"]
        with patch.object(sys, "argv", testargs):
            main()

        outputs = [call[0][0] for call in mock_print.call_args_list]
        assert len(outputs) == 2
        assert '1,"preview uno"' in outputs
        assert '2,"preview dos"' in outputs

    @patch("preview_enricher.sys.exit", side_effect=SystemExit(1))
    @patch("preview_enricher.print", create=True)
    def test_ids_invalidos(self, mock_print, mock_exit):
        """IDs no numéricos producen error."""
        testargs = ["preview_enricher.py", "--ids", "abc,def"]
        with patch.object(sys, "argv", testargs):
            with pytest.raises(SystemExit) as excinfo:
                main()

        assert excinfo.value.code == 1
        error_output = mock_print.call_args[0][0]
        assert "error" in error_output.lower()

    @patch("preview_enricher.enrich_articles", return_value={1: "preview con contenido relevante"})
    @patch("preview_enricher.print", create=True)
    def test_timeout_personalizado(self, mock_print, mock_enrich):
        """--timeout se pasa a enrich_articles."""
        testargs = ["preview_enricher.py", "--ids", "1", "--timeout", "30"]
        with patch.object(sys, "argv", testargs):
            main()

        mock_enrich.assert_called_once_with([1], timeout=30)

    @patch("preview_enricher.enrich_articles", return_value={1: "preview A", 2: "preview B"})
    @patch("preview_enricher.print", create=True)
    def test_json_multiples_ids(self, mock_print, mock_enrich):
        """Varios IDs en JSON."""
        testargs = ["preview_enricher.py", "--ids", "1,2"]
        with patch.object(sys, "argv", testargs):
            main()

        output = mock_print.call_args[0][0]
        parsed = json.loads(output)
        assert parsed == {"1": "preview A", "2": "preview B"}
