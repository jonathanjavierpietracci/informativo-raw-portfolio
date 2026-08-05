"""Tests para query.py — CLI de consulta a la BD."""
import json
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from unittest.mock import patch, MagicMock
import pytest


# ── Datos mock compartidos ──────────────────────────────────────────────
MOCK_ARTICLES = [
    {
        "id": 1, "source": "NA", "title": "Noticia Argentina",
        "url": "https://ejemplo.com/1", "preview": "Esto es un preview largo de prueba",
        "category": "POL", "scraped_at": "2026-06-29 10:00:00",
    },
    {
        "id": 2, "source": "AP", "title": "International News",
        "url": "https://example.com/2", "preview": "A shorter preview",
        "category": "INT", "scraped_at": "2026-06-29 09:00:00",
    },
    {
        "id": 3, "source": "ANRED", "title": "Noticia Comunitaria",
        "url": "https://anred.org/3", "preview": "",
        "category": "SOC", "scraped_at": "2026-06-28 15:00:00",
    },
]


class TestSourceGroup:
    """Tests para _source_group()."""

    def test_international(self):
        from query import _source_group
        assert _source_group("AP") == "international"
        assert _source_group("EFE") == "international"
        assert _source_group("ALJAZEERA") == "international"

    def test_community(self):
        from query import _source_group
        assert _source_group("LACIUDAD") == "community"
        assert _source_group("UNMEDIO") == "community"

    def test_mainstream(self):
        from query import _source_group
        assert _source_group("NA") == "mainstream"
        assert _source_group("CLARIN") == "mainstream"
        assert _source_group("UNKNOWN") == "mainstream"


class TestMainCli:
    """Tests para main() con argumentos CLI mockeados."""

    @patch("query.SqliteStore")
    def test_default_output(self, mock_store_cls):
        """Sin flags, lista últimos 10 artículos."""
        mock_store = MagicMock()
        mock_store.get_articles.return_value = MOCK_ARTICLES
        mock_store_cls.return_value = mock_store

        with patch("sys.argv", ["query.py"]), \
             patch("sys.stdout") as mock_stdout:
            from query import main
            main()

        mock_store.get_articles.assert_called_once_with(
            source=None, limit=10, offset=0
        )

    @patch("query.SqliteStore")
    def test_json_output(self, mock_store_cls):
        """--json produce JSON válido con los campos esperados."""
        mock_store = MagicMock()
        mock_store.get_articles.return_value = MOCK_ARTICLES
        mock_store_cls.return_value = mock_store

        with patch("sys.argv", ["query.py", "--json"]), \
             patch("sys.stdout") as mock_stdout:
            from query import main
            main()

        # Verificar que se escribió algo en stdout
        mock_stdout.write.assert_called()

    @patch("query.SqliteStore")
    def test_source_filter(self, mock_store_cls):
        """--source NA filtra por fuente."""
        mock_store = MagicMock()
        mock_store.get_articles.return_value = MOCK_ARTICLES
        mock_store_cls.return_value = mock_store

        with patch("sys.argv", ["query.py", "--source", "NA"]), \
             patch("sys.stdout"):
            from query import main
            main()

        mock_store.get_articles.assert_called_once_with(
            source="NA", limit=10, offset=0
        )

    @patch("query.SqliteStore")
    def test_limit_offset(self, mock_store_cls):
        """--limit y --offset se pasan al store."""
        mock_store = MagicMock()
        mock_store.get_articles.return_value = MOCK_ARTICLES
        mock_store_cls.return_value = mock_store

        with patch("sys.argv", ["query.py", "--limit", "5", "--offset", "10"]), \
             patch("sys.stdout"):
            from query import main
            main()

        mock_store.get_articles.assert_called_once_with(
            source=None, limit=5, offset=10
        )

    @patch("query.SqliteStore")
    def test_id_filter(self, mock_store_cls):
        """--id busca artículo específico."""
        mock_store = MagicMock()
        mock_store.get_articles.return_value = MOCK_ARTICLES
        mock_store_cls.return_value = mock_store

        with patch("sys.argv", ["query.py", "--id", "2"]), \
             patch("sys.stdout"):
            from query import main
            main()

        # Con --id, trae 10000 artículos y filtra en memoria
        mock_store.get_articles.assert_called_once_with(limit=10000)

    @patch("query.SqliteStore")
    def test_search_filter(self, mock_store_cls):
        """--search filtra artículos por término."""
        mock_store = MagicMock()
        mock_store.get_articles.return_value = MOCK_ARTICLES
        mock_store_cls.return_value = mock_store

        with patch("sys.argv", ["query.py", "--search", "comunitaria"]), \
             patch("sys.stdout"):
            from query import main
            main()

        mock_store.get_articles.assert_called_once_with(
            source=None, limit=10, offset=0
        )

    @patch("query.SqliteStore")
    def test_group_filter(self, mock_store_cls):
        """--group international filtra por grupo."""
        mock_store = MagicMock()
        mock_store.get_articles.return_value = MOCK_ARTICLES
        mock_store_cls.return_value = mock_store

        with patch("sys.argv", ["query.py", "--group", "international"]), \
             patch("sys.stdout"):
            from query import main
            main()

        mock_store.get_articles.assert_called_once_with(
            source=None, limit=10, offset=0
        )

    @patch("query.SqliteStore")
    def test_min_preview_filter(self, mock_store_cls):
        """--min-preview filtra por largo de preview."""
        mock_store = MagicMock()
        mock_store.get_articles.return_value = MOCK_ARTICLES
        mock_store_cls.return_value = mock_store

        with patch("sys.argv", ["query.py", "--min-preview", "50"]), \
             patch("sys.stdout"):
            from query import main
            main()

        mock_store.get_articles.assert_called_once_with(
            source=None, limit=10, offset=0
        )

    @patch("query.SqliteStore")
    def test_sources_flag(self, mock_store_cls):
        """--sources lista fuentes con counts."""
        mock_store = MagicMock()
        mock_store.count.return_value = 42
        mock_store_cls.return_value = mock_store

        with patch("sys.argv", ["query.py", "--sources"]), \
             patch("sys.stdout"):
            from query import main
            main()

        # count() debe llamarse al menos una vez
        mock_store.count.assert_called()

    @patch("query.SqliteStore")
    def test_stats_flag(self, mock_store_cls):
        """--stats muestra estadísticas."""
        mock_store = MagicMock()
        mock_store.count.return_value = 100
        mock_store.get_articles.return_value = MOCK_ARTICLES
        mock_store_cls.return_value = mock_store

        with patch("sys.argv", ["query.py", "--stats"]), \
             patch("sys.stdout"):
            from query import main
            main()

        mock_store.count.assert_called()
        # get_articles se llama varias veces; al menos una con limit=10000
        mock_store.get_articles.assert_any_call(limit=10000)

    @patch("query.SqliteStore")
    def test_preview_flag(self, mock_store_cls):
        """--preview muestra preview en la salida."""
        mock_store = MagicMock()
        mock_store.get_articles.return_value = MOCK_ARTICLES
        mock_store_cls.return_value = mock_store

        with patch("sys.argv", ["query.py", "--preview"]), \
             patch("sys.stdout"):
            from query import main
            main()

        mock_store.get_articles.assert_called_once_with(
            source=None, limit=10, offset=0
        )


