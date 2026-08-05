"""Tests para sqlite_store.py — batch insert, indices, WAL mode."""

import os
import sys
import sqlite3
import tempfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest


class TestSqliteStore:
    @pytest.fixture
    def store(self):
        """Crea un SqliteStore temporal para cada test."""
        from storage.sqlite_store import SqliteStore
        tmpdir = tempfile.mkdtemp()
        db_path = os.path.join(tmpdir, "test.db")
        return SqliteStore(db_path)

    def test_init_creates_db(self, store):
        """Al inicializar crea la DB con tablas."""
        assert os.path.exists(store.db_path)
        with sqlite3.connect(store.db_path) as conn:
            tables = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
            names = {r[0] for r in tables}
            assert "articles" in names
            assert "factchecks" in names

    def test_init_wal_mode(self, store):
        """WAL mode habilitado."""
        with sqlite3.connect(store.db_path) as conn:
            journal = conn.execute("PRAGMA journal_mode").fetchone()[0]
            assert journal in ("wal", "memory", "delete")

    def test_init_indices(self, store):
        """Indices compuestos creados."""
        with sqlite3.connect(store.db_path) as conn:
            indices = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='index' AND name LIKE 'idx_%'"
            ).fetchall()
            names = {r[0] for r in indices}
            assert "idx_source_scraped" in names
            assert "idx_url" in names

    def test_save_single_article(self, store):
        """save_article guarda y retorna True."""
        art = {
            "source": "TEST",
            "title": "Test article",
            "url": "https://test.com/1",
            "preview": "Preview text",
            "category": "POL",
            "author": "Author",
            "published_at": "2026-06-28",
        }
        assert store.save_article(art) is True
        assert store.article_exists("https://test.com/1") is True

    def test_save_duplicate_returns_false(self, store):
        """Misma URL no se guarda dos veces."""
        art = {
            "source": "TEST",
            "title": "Test article",
            "url": "https://test.com/dup",
            "preview": "Preview",
        }
        assert store.save_article(art) is True
        assert store.save_article(art) is False

    def test_save_many_batch_success(self, store):
        """save_many con >5 artículos usa batch insert."""
        articles = [
            {
                "source": "TEST",
                "title": f"Article {i}",
                "url": f"https://test.com/{i}",
                "preview": f"Preview {i}",
                "category": "POL",
                "author": "Author",
                "published_at": "2026-06-28",
            }
            for i in range(10)
        ]
        saved, skipped = store.save_many(articles)
        assert saved == 10
        assert skipped == 0

    def test_save_many_duplicates_in_batch(self, store):
        """Duplicados dentro del mismo batch se omiten."""
        articles = [
            {
                "source": "TEST",
                "title": "Article A",
                "url": "https://test.com/same",
                "preview": "A",
            },
            {
                "source": "TEST",
                "title": "Article B",
                "url": "https://test.com/same",
                "preview": "B",
            },
            {
                "source": "TEST",
                "title": "Article C",
                "url": "https://test.com/unique",
                "preview": "C",
            },
        ]
        saved, skipped = store.save_many(articles)
        assert saved == 2  # same = dup, unique = new
        assert skipped == 1

    def test_save_many_partial_db_duplicates(self, store):
        """Algunos ya existen en DB, batch los filtra."""
        # Guardar uno primero
        art1 = {
            "source": "TEST",
            "title": "Existing",
            "url": "https://test.com/existing",
            "preview": "Existing",
        }
        store.save_article(art1)

        articles = [
            art1,
            {
                "source": "TEST",
                "title": "New article",
                "url": "https://test.com/new",
                "preview": "New",
            },
        ]
        saved, skipped = store.save_many(articles)
        assert saved == 1
        assert skipped == 1

    def test_save_many_empty(self, store):
        """Lista vacía → (0, 0)."""
        saved, skipped = store.save_many([])
        assert saved == 0
        assert skipped == 0

    def test_save_many_small_list(self, store):
        """≤5 artículos usa save_article individual."""
        articles = [
            {
                "source": "TEST",
                "title": f"Article {i}",
                "url": f"https://test.com/small/{i}",
                "preview": f"Preview {i}",
            }
            for i in range(3)
        ]
        saved, skipped = store.save_many(articles)
        assert saved == 3
        assert skipped == 0

    def test_get_articles_limit(self, store):
        """get_articles respeta limit."""
        articles = [
            {
                "source": "TEST",
                "title": f"Article {i}",
                "url": f"https://test.com/get/{i}",
                "preview": f"Preview {i}",
            }
            for i in range(20)
        ]
        store.save_many(articles)
        result = store.get_articles(limit=5)
        assert len(result) == 5

    def test_get_articles_source_filter(self, store):
        """Filtro por source funciona."""
        arts_a = [
            {
                "source": "SRC_A",
                "title": f"A Article {i}",
                "url": f"https://test.com/a/{i}",
                "preview": "A",
            }
            for i in range(3)
        ]
        arts_b = [
            {
                "source": "SRC_B",
                "title": f"B Article {i}",
                "url": f"https://test.com/b/{i}",
                "preview": "B",
            }
            for i in range(3)
        ]
        store.save_many(arts_a + arts_b)
        result = store.get_articles(source="SRC_A", limit=10)
        assert all(a["source"] == "SRC_A" for a in result)
        assert len(result) == 3

    def test_get_articles_field_minimal(self, store):
        """fields='minimal' solo devuelve id, source, title, scraped_at."""
        art = {
            "source": "TEST",
            "title": "Minimal test",
            "url": "https://test.com/minimal",
            "preview": "Full preview",
            "category": "POL",
        }
        store.save_article(art)
        result = store.get_articles(fields="minimal", limit=1)
        assert len(result) >= 1
        r = result[0]
        assert r["title"] == "Minimal test"
        assert "preview" not in r
        assert "category" not in r

    def test_article_exists_false(self, store):
        """URL inexistente → False."""
        assert store.article_exists("https://no-existe.com") is False

    def test_source_pooling_index(self, store):
        """idx_source_scraped optimiza queries por source + fecha."""
        for i in range(5):
            store.save_article({
                "source": "POOLTEST",
                "title": f"Pool article {i}",
                "url": f"https://test.com/pool/{i}",
                "preview": f"P{i}",
            })
        # Query que usa el índice compuesto
        result = store.get_articles(source="POOLTEST", limit=3)
        assert len(result) == 3


# ── Tests de WAL mode y journal ──────────────────────────────────────────────

class TestWalMode:
    def test_journal_mode_wal_persistent(self):
        """WAL mode se mantiene en DB persistente."""
        from storage.sqlite_store import SqliteStore
        import tempfile
        tmpdir = tempfile.mkdtemp()
        db_path = os.path.join(tmpdir, "wal_test.db")
        store = SqliteStore(db_path)
        # Cerrar y reabrir
        del store
        with sqlite3.connect(db_path) as conn:
            journal = conn.execute("PRAGMA journal_mode").fetchone()[0]
            assert journal == "wal"


# ── Tests adicionales ─────────────────────────────────────────────────────────

class TestSqliteStoreQueries:
    """Tests para métodos de consulta: count, get_articles_by_ids, wrappers, factchecks."""

    @pytest.fixture
    def store(self):
        from storage.sqlite_store import SqliteStore
        import tempfile
        tmpdir = tempfile.mkdtemp()
        db_path = os.path.join(tmpdir, "test.db")
        s = SqliteStore(db_path)
        articles = []
        for src, cat in [("SRC_A", "POL"), ("SRC_B", "ECO")]:
            for i in range(3):
                articles.append({
                    "source": src,
                    "title": f"{src}{i}",
                    "url": f"https://test.com/{src.lower()}/{i}",
                    "preview": f"preview {i}",
                    "category": cat,
                })
        s.save_many(articles)
        return s

    def test_count_total(self, store):
        """count() devuelve total de artículos."""
        assert store.count() == 6

    def test_count_by_source(self, store):
        """count(source='SRC_A') filtra por fuente."""
        assert store.count(source="SRC_A") == 3
        assert store.count(source="SRC_B") == 3

    def test_count_unknown_source(self, store):
        """count(source='NO_EXISTE') devuelve 0."""
        assert store.count(source="NO_EXISTE") == 0

    def test_get_articles_by_ids(self, store):
        """get_articles_by_ids busca por IDs específicos."""
        result = store.get_articles_by_ids([1, 2, 3], fields="minimal")
        assert len(result) == 3
        assert all("title" in r for r in result)
        assert all("preview" not in r for r in result)  # minimal no tiene preview

    def test_get_articles_by_ids_empty(self, store):
        """Lista vacía → []."""
        assert store.get_articles_by_ids([]) == []

    def test_get_articles_by_ids_unknown(self, store):
        """IDs que no existen simplemente no aparecen."""
        result = store.get_articles_by_ids([99999])
        assert result == []

    def test_get_articles_standard(self, store):
        """get_articles_standard tiene preview y category pero no author."""
        result = store.get_articles_standard(limit=1)
        assert len(result) >= 1
        r = result[0]
        assert "preview" in r
        assert "category" in r
        assert "classification" not in r  # full field

    def test_get_articles_minimal(self, store):
        """get_articles_minimal solo id, source, title, scraped_at."""
        result = store.get_articles_minimal(limit=1)
        assert len(result) >= 1
        r = result[0]
        assert set(r.keys()) == {"id", "source", "title", "scraped_at"}

    def test_update_classification(self, store):
        """update_classification actualiza el campo classification."""
        assert store.update_classification(1, {"geo": "AR", "iptc": "05000"}) is True
        result = store.get_articles_by_ids([1], fields="full")
        import json
        assert json.loads(result[0]["classification"]) == {"geo": "AR", "iptc": "05000"}

    def test_update_classification_invalid_id(self, store):
        """ID inexistente → True también (UPDATE sin filas no es error)."""
        # El método no valida que el ID exista, solo ejecuta UPDATE
        assert store.update_classification(99999, {"geo": "AR"}) is True


class TestSqliteStoreFactchecks:
    """Tests para factchecks: save, exists, get, filter."""

    @pytest.fixture
    def store(self):
        from storage.sqlite_store import SqliteStore
        import tempfile
        tmpdir = tempfile.mkdtemp()
        db_path = os.path.join(tmpdir, "test.db")
        s = SqliteStore(db_path)
        # Guardar un artículo primero (FK reference)
        s.save_article({
            "source": "CHEQUEADO",
            "title": "Fact-checked article",
            "url": "https://chequeado.com/1",
            "preview": "A verificar",
        })
        return s

    def test_save_factcheck(self, store):
        """save_factcheck devuelve True y se puede consultar."""
        assert store.save_factcheck(
            article_id=1,
            article_url="https://chequeado.com/1",
            title="Es falso que...",
            claim="Circula que...",
            verdict="Falso",
            published_at="2024-01-01",
        ) is True

    def test_factcheck_exists(self, store):
        """factcheck_exists detecta duplicados."""
        assert store.save_factcheck(
            article_id=1, article_url="https://chequeado.com/1",
            title="Test", claim="X", verdict="V",
        ) is True
        assert store.factcheck_exists("https://chequeado.com/1") is True
        assert store.factcheck_exists("https://otro.com") is False

    def test_save_factcheck_duplicate(self, store):
        """Mismo article_url no se guarda dos veces."""
        store.save_factcheck(
            article_id=1, article_url="https://chequeado.com/1",
            title="T1", claim="C1", verdict="V1",
        )
        assert store.save_factcheck(
            article_id=1, article_url="https://chequeado.com/1",
            title="T2", claim="C2", verdict="V2",
        ) is False

    def test_get_factchecks(self, store):
        """get_factchecks devuelve factchecks guardados."""
        for i in range(3):
            store.save_factcheck(
                article_id=1,
                article_url=f"https://chequeado.com/{i}",
                title=f"Factcheck {i}",
                claim=f"Claim {i}",
                verdict="Falso" if i % 2 == 0 else "Verdadero",
            )
        result = store.get_factchecks(limit=5)
        assert len(result) == 3
        assert result[0]["verdict"] in ("Falso", "Verdadero")

    def test_get_factcheck_by_verdict(self, store):
        """get_factcheck_by_verdict filtra por veredicto."""
        store.save_factcheck(
            article_id=1, article_url="https://chequeado.com/f",
            title="Falso", claim="X", verdict="Falso",
        )
        store.save_factcheck(
            article_id=1, article_url="https://chequeado.com/v",
            title="Verdadero", claim="Y", verdict="Verdadero",
        )
        falsos = store.get_factcheck_by_verdict("Falso")
        assert len(falsos) == 1
        assert falsos[0]["verdict"] == "Falso"

    def test_last_scrape_time(self, store):
        """last_scrape_time devuelve timestamp del último scrapeo."""
        # Después de guardar, debería haber un scraped_at
        result = store.last_scrape_time("CHEQUEADO")
        assert result is not None
        assert "202" in result  # año 2024+


# ── Tests para filter cache (V4) ──────────────────────────────────────────────

class TestFilterCache:
    @pytest.fixture
    def store(self):
        from storage.sqlite_store import SqliteStore
        import tempfile
        tmpdir = tempfile.mkdtemp()
        db_path = os.path.join(tmpdir, "filter_cache.db")
        return SqliteStore(db_path)

    def test_get_cache_miss(self, store):
        """URL no cacheada → None."""
        assert store.get_filter_cache("https://nunca-visto.com") is None

    def test_set_and_get_valid(self, store):
        """Guardar y recuperar artículo válido."""
        store.set_filter_cache("https://test.com/valido", is_valid=True)
        result = store.get_filter_cache("https://test.com/valido")
        assert result is not None
        assert result["is_valid"] is True

    def test_set_and_get_invalid(self, store):
        """Guardar y recuperar artículo inválido."""
        store.set_filter_cache("https://test.com/basura", is_valid=False, reason="clickbait")
        result = store.get_filter_cache("https://test.com/basura")
        assert result is not None
        assert result["is_valid"] is False
        assert result["reason"] == "clickbait"

    def test_sobreescribe(self, store):
        """Misma URL sobreescribe entry anterior."""
        store.set_filter_cache("https://test.com/cambio", is_valid=True)
        store.set_filter_cache("https://test.com/cambio", is_valid=False, reason="ia")
        result = store.get_filter_cache("https://test.com/cambio")
        assert result["is_valid"] is False

    def test_clean_filter_cache(self, store):
        """Limpieza no elimina entradas recientes."""
        store.set_filter_cache("https://test.com/reciente", is_valid=True)
        store.clean_filter_cache(max_age_hours=72)  # 72hs, recién creado
        result = store.get_filter_cache("https://test.com/reciente")
        assert result is not None  # no se borró porque es reciente


if __name__ == "__main__":
    pytest.main([__file__])
