"""
Tests for the noticias-raw API (`api.py`) using FastAPI's TestClient.

Covers:
- Health endpoint
- Listing articles (default, filtered, paginated, specific fields)
- Getting a specific article by ID
- Listing sources
- Providing statistics
- Error handling for invalid requests
"""

import json
import os
import sqlite3
import sys
import pytest
from unittest.mock import patch, MagicMock

# Add project root to sys.path for imports
current_dir = os.path.dirname(__file__)
project_root = os.path.join(current_dir, "..")
sys.path.insert(0, current_dir)
sys.path.insert(0, project_root)

from fastapi.testclient import TestClient
from api import app
from config import DB_PATH
from storage.sqlite_store import SqliteStore # Needed for mocking


# --- Mocking Setup ---
# We need to mock SqliteStore to control its behavior during tests.
# The SqliteStore.__init__ creates the DB file, which might be slow
# and create side effects. We'll mock the class itself.

@pytest.fixture
def mock_sqlite_store(monkeypatch):
    """Mocks SqliteStore to return a mock instance with controlled data."""
    mock_store_instance = MagicMock(spec=SqliteStore)

    # --- Mock data for store methods ---
    mock_articles = [
        {
            "id": 1, "source": "NA", "title": "Article 1 Title",
            "url": "http://example.com/1", "preview": "Preview 1",
            "category": "POL", "author": "Author A",
            "published_at": "2023-01-01 10:00:00", "scraped_at": "2023-01-01 10:05:00",
            "classification": json.dumps({"geo": "AR", "topic": "POL"})
        },
        {
            "id": 2, "source": "AP", "title": "Article 2 Title",
            "url": "http://example.com/2", "preview": "",
            "category": "ECO", "author": "Author B",
            "published_at": "2023-01-02 11:00:00", "scraped_at": "2023-01-02 11:05:00",
            "classification": json.dumps({"geo": "AR", "topic": "ECO"})
        },
        {
            "id": 3, "source": "INTERNAT", "title": "Article 3 Title",
            "url": "http://example.com/3", "preview": "Preview 3",
            "category": "INT", "author": "Author C",
            "published_at": "2023-01-03 12:00:00", "scraped_at": "2023-01-03 12:05:00",
            "classification": json.dumps({"geo": "INT", "topic": "INT"})
        }
    ]
    mock_store_instance.get_articles.return_value = mock_articles
    mock_store_instance.count.return_value = len(mock_articles)
    mock_store_instance.get_articles_by_ids.side_effect = lambda ids, fields: [a for a in mock_articles if a["id"] in ids]
    def _minimal_fields(a):
        return {k: a[k] for k in ("id", "source", "title", "scraped_at") if k in a}
    def _standard_fields(a):
        return {k: a[k] for k in ("id", "source", "title", "preview", "category", "published_at", "scraped_at") if k in a}
    mock_store_instance.get_articles_minimal.side_effect = lambda source, limit, offset: [_minimal_fields(a) for a in mock_articles[:limit]]
    mock_store_instance.get_articles_standard.side_effect = lambda source, limit, offset: [_standard_fields(a) for a in mock_articles[:limit]]
    
    FIELD_SETS = {
        "minimal": {"id", "source", "title", "scraped_at"},
        "standard": {"id", "source", "title", "preview", "category", "published_at", "scraped_at"},
        "full": set(mock_articles[0].keys()),
    }

    def custom_get_articles(**kwargs):
        filtered_arts = mock_articles
        if kwargs.get("source"):
            filtered_arts = [a for a in filtered_arts if a["source"] == kwargs["source"]]
        if kwargs.get("group"):
            mock_source_groups = {"NA": "mainstream", "AP": "mainstream", "INTERNAT": "international"}
            filtered_arts = [a for a in filtered_arts if mock_source_groups.get(a["source"]) == kwargs["group"]]
        if kwargs.get("min_preview") is not None:
            filtered_arts = [a for a in filtered_arts if len(a.get("preview", "")) >= kwargs["min_preview"]]
        if kwargs.get("search"):
            term = kwargs["search"].lower()
            filtered_arts = [a for a in filtered_arts if term in (a.get("title", "") + " " + a.get("preview", "")).lower()]

        fields = kwargs.get("fields", "full")
        allowed = FIELD_SETS.get(fields, set(mock_articles[0].keys()))
        filtered_arts = [{k: a[k] for k in allowed if k in a} for a in filtered_arts]

        limit = kwargs.get("limit", 20)
        offset = kwargs.get("offset", 0)
        return filtered_arts[offset : offset + limit]

    mock_store_instance.get_articles.side_effect = custom_get_articles
    mock_store_instance.count.side_effect = lambda source: len([a for a in mock_articles if source is None or a["source"] == source])

    import api as api_module
    monkeypatch.setattr('api.SqliteStore', MagicMock(return_value=mock_store_instance))
    api_module.store = mock_store_instance
    return mock_store_instance


# --- Test Cases ---

class TestHealthEndpoint:
    def test_health_returns_ok(self):
        client = TestClient(app)
        response = client.get("/api/v1/health")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "ok"
        assert data["service"] == "noticias-raw"


class TestListArticlesEndpoint:
    def test_list_articles_default(self, mock_sqlite_store):
        client = TestClient(app)
        response = client.get("/api/v1/articles")
        assert response.status_code == 200
        data = response.json()
        assert data["total"] == 3
        assert data["limit"] == 20
        assert data["offset"] == 0
        assert len(data["articles"]) == 3
        mock_sqlite_store.get_articles.assert_called_once_with(source=None, limit=20, offset=0, fields='standard')

    def test_list_articles_with_source_filter(self, mock_sqlite_store):
        client = TestClient(app)
        response = client.get("/api/v1/articles?source=NA")
        assert response.status_code == 200
        data = response.json()
        assert len(data["articles"]) == 1
        assert data["articles"][0]["source"] == "NA"
        mock_sqlite_store.get_articles.assert_called_once_with(source="NA", limit=20, offset=0, fields='standard')

    def test_list_articles_with_limit_offset(self, mock_sqlite_store):
        client = TestClient(app)
        response = client.get("/api/v1/articles?limit=2&offset=1")
        assert response.status_code == 200
        data = response.json()
        assert len(data["articles"]) == 2
        assert data["limit"] == 2
        assert data["offset"] == 1
        mock_sqlite_store.get_articles.assert_called_once_with(source=None, limit=2, offset=1, fields='standard')

    def test_list_articles_with_fields(self, mock_sqlite_store):
        client = TestClient(app)
        response = client.get("/api/v1/articles?fields=minimal")
        assert response.status_code == 200
        data = response.json()
        assert len(data["articles"]) == 3
        assert "preview" not in data["articles"][0] # minimal should not have preview
        mock_sqlite_store.get_articles.assert_called_once_with(source=None, limit=20, offset=0, fields='minimal')

    def test_list_articles_invalid_fields(self, mock_sqlite_store):
        client = TestClient(app)
        response = client.get("/api/v1/articles?fields=invalid_field")
        assert response.status_code == 200
        data = response.json()
        assert data["fields"] == "standard" # Should default to standard
        mock_sqlite_store.get_articles.assert_called_once_with(source=None, limit=20, offset=0, fields='standard')

    def test_list_articles_unknown_params_ignored(self, mock_sqlite_store):
        """Parámetros no soportados son ignorados por FastAPI."""
        client = TestClient(app)
        response = client.get("/api/v1/articles?search=article+1&group=international&min-preview=10")
        assert response.status_code == 200
        # La API solo pasa source/limit/offset/fields al store
        mock_sqlite_store.get_articles.assert_called_once_with(source=None, limit=20, offset=0, fields='standard')


class TestGetArticleEndpoint:
    def test_get_article_success(self, mock_sqlite_store):
        client = TestClient(app)
        response = client.get("/api/v1/articles/1")
        assert response.status_code == 200
        data = response.json()
        assert data["id"] == 1
        assert data["title"] == "Article 1 Title"
        mock_sqlite_store.get_articles_by_ids.assert_called_once_with([1], fields="full")

    def test_get_article_not_found(self, mock_sqlite_store):
        client = TestClient(app)
        response = client.get("/api/v1/articles/9999")
        assert response.status_code == 404
        assert response.json() == {"detail": "Article not found"}
        mock_sqlite_store.get_articles_by_ids.assert_called_once_with([9999], fields="full")


class TestListSourcesEndpoint:
    def test_list_sources_returns_data(self, mock_sqlite_store, monkeypatch):
        # Mock sqlite3 connection and cursor for get_articles call within list_sources
        # Note: list_sources directly uses sqlite3, not SqliteStore instance methods
        mock_conn = MagicMock()
        mock_conn.__enter__.return_value = mock_conn  # with statement devuelve el mismo mock
        mock_cursor = MagicMock()
        mock_conn.execute.return_value = mock_cursor
        mock_conn.row_factory = sqlite3.Row

        # Simulating rows returned by query — usar dicts porque row.keys() y row[k] funciona con dicts
        mock_cursor.fetchall.return_value = [
            {'source': 'NA', 'count': 100, 'last': '2023-01-01 10:05:00'},
            {'source': 'AP', 'count': 50, 'last': '2023-01-01 10:05:00'},
        ]

        monkeypatch.setattr("sqlite3.connect", lambda db: mock_conn)

        client = TestClient(app)
        response = client.get("/api/v1/sources")
        assert response.status_code == 200
        data = response.json()
        assert data["total"] == 2
        assert len(data["sources"]) == 2
        assert data["sources"][0]["source"] == "NA"
        assert data["sources"][0]["count"] == 100
        assert data["sources"][0]["last"] == "2023-01-01 10:05:00"
        assert data["sources"][1]["source"] == "AP"


class TestGetStatsEndpoint:
    def test_get_stats_returns_data(self, mock_sqlite_store, monkeypatch):
        # Mock sqlite3.connect y cursor para las queries de get_stats
        mock_conn = MagicMock()
        mock_conn.__enter__.return_value = mock_conn  # with statement devuelve el mismo mock

        # Cada execute() devuelve un mock con fetchone() que retorna una tupla
        def _make_fetchable(val):
            m = MagicMock()
            m.fetchone.return_value = (val,)
            return m

        mock_conn.execute.side_effect = [
            _make_fetchable(41026),  # total articles
            _make_fetchable(35000),  # with_preview
            _make_fetchable(40000),  # with_classification
            _make_fetchable(50),     # source_count
        ]
        monkeypatch.setattr("sqlite3.connect", lambda db: mock_conn)

        client = TestClient(app)
        response = client.get("/api/v1/stats")
        assert response.status_code == 200
        data = response.json()
        assert data["total_articles"] == 41026
        assert data["with_preview"] == 35000
        assert data["with_classification"] == 40000
        assert data["sources"] == 50
        assert data["coverage_pct"] == pytest.approx(85.3)


class TestErrorHandling:
    def test_list_articles_unknown_params_ignored_by_api(self, mock_sqlite_store):
        """Parámetros no soportados son ignorados (API no tiene validación de 'group')."""
        client = TestClient(app)
        response = client.get("/api/v1/articles?group=invalid_group")
        assert response.status_code == 200  # FastAPI ignora params desconocidos

    def test_list_articles_invalid_fields(self, mock_sqlite_store):
        client = TestClient(app)
        response = client.get("/api/v1/articles?fields=bogus")
        assert response.status_code == 200 # FastAPI defaults to 'standard' for invalid enum values
        data = response.json()
        assert data["fields"] == "standard"
        mock_sqlite_store.get_articles.assert_called_once_with(source=None, limit=20, offset=0, fields='standard')


if __name__ == "__main__":
    pytest.main([__file__])
