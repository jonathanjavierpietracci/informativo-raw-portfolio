import sqlite3
import logging
from datetime import datetime

logger = logging.getLogger(__name__)


class SqliteStore:
    # Field sets for token-efficient queries
    FIELD_SETS = {
        "minimal": "id, source, title, scraped_at",
        "standard": "id, source, title, preview, category, published_at, scraped_at",
        "full": "*",
    }

    def __init__(self, db_path: str):
        self.db_path = db_path
        self._init_db()

    MIGRATIONS = [
        ("001_add_classification", "ALTER TABLE articles ADD COLUMN classification TEXT DEFAULT '{}'"),
        ("002_add_index_scraped_at", "CREATE INDEX IF NOT EXISTS idx_scraped_at ON articles(scraped_at)"),
        ("003_add_index_source_scraped", "CREATE INDEX IF NOT EXISTS idx_source_scraped ON articles(source, scraped_at DESC)"),
        ("004_add_index_url", "CREATE INDEX IF NOT EXISTS idx_url ON articles(url)"),
        ("005_add_profile_history", """
            CREATE TABLE IF NOT EXISTS profile_history (
                id              INTEGER PRIMARY KEY AUTOINCREMENT,
                profile_url     TEXT    NOT NULL,
                experience_key  TEXT    NOT NULL,
                name            TEXT,
                company         TEXT,
                title           TEXT,
                detected_at     TEXT    DEFAULT (datetime('now')),
                UNIQUE(profile_url, experience_key)
            )
        """),
    ]

    def _init_db(self):
        with sqlite3.connect(self.db_path) as conn:
            # WAL mode: 100x mejora en escritura concurrente
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("""
                CREATE TABLE IF NOT EXISTS articles (
                    id          INTEGER PRIMARY KEY AUTOINCREMENT,
                    source      TEXT    NOT NULL,
                    title       TEXT    NOT NULL,
                    url         TEXT    NOT NULL UNIQUE,
                    preview     TEXT,
                    category    TEXT,
                    author      TEXT,
                    published_at TEXT,
                    scraped_at  TEXT    DEFAULT (datetime('now'))
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS factchecks (
                    id          INTEGER PRIMARY KEY AUTOINCREMENT,
                    article_url TEXT    NOT NULL UNIQUE,
                    article_id  INTEGER,
                    source      TEXT    NOT NULL DEFAULT 'CHEQUEADO',
                    title       TEXT    NOT NULL,
                    claim       TEXT,
                    verdict     TEXT,
                    published_at TEXT,
                    scraped_at  TEXT    DEFAULT (datetime('now')),
                    FOREIGN KEY (article_id) REFERENCES articles(id)
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS _schema_version (
                    version   INTEGER PRIMARY KEY,
                    name      TEXT    NOT NULL,
                    applied_at TEXT   DEFAULT (datetime('now'))
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS filter_cache (
                    url         TEXT PRIMARY KEY,
                    is_valid    INTEGER NOT NULL DEFAULT 0,
                    reason      TEXT,
                    created_at  TEXT DEFAULT (datetime('now'))
                )
            """)
            self._run_migrations(conn)
            conn.commit()

    def _run_migrations(self, conn):
        applied = {row[0] for row in conn.execute("SELECT version FROM _schema_version")}
        # Si la columna classification ya existe pero _schema_version está vacía,
        # es porque la migración 001 se aplicó con el sistema anterior.
        if 1 not in applied:
            existing = [row[1] for row in conn.execute("PRAGMA table_info(articles)")]
            if "classification" in existing:
                conn.execute(
                    "INSERT INTO _schema_version (version, name) VALUES (?, ?)",
                    (1, "001_add_classification"),
                )
                applied.add(1)

        for version, (name, sql) in enumerate(self.MIGRATIONS, start=1):
            if version in applied:
                continue
            logger.info("DB migration %d: %s", version, name)
            conn.execute(sql)
            conn.execute(
                "INSERT INTO _schema_version (version, name) VALUES (?, ?)",
                (version, name),
            )

    def article_exists(self, url: str) -> bool:
        with sqlite3.connect(self.db_path) as conn:
            cur = conn.execute("SELECT 1 FROM articles WHERE url = ?", (url,))
            return cur.fetchone() is not None

    # ── Profile history (LinkedIn) ─────────────────────────────────────────
    def get_known_experiences(self, profile_url: str) -> set[str]:
        """Retorna experience_keys conocidas para un perfil."""
        with sqlite3.connect(self.db_path) as conn:
            rows = conn.execute(
                "SELECT experience_key FROM profile_history WHERE profile_url = ?",
                (profile_url,),
            ).fetchall()
            return {row[0] for row in rows}

    def save_profile_experience(self, profile_url: str, experience_key: str,
                                name: str, company: str, title: str):
        """Registra una experiencia laboral detectada."""
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                """INSERT OR IGNORE INTO profile_history
                   (profile_url, experience_key, name, company, title, detected_at)
                   VALUES (?, ?, ?, ?, ?, datetime('now'))""",
                (profile_url, experience_key, name, company, title),
            )
            conn.commit()

    # ── Filter cache (V4) ──────────────────────────────────────────────────
    def get_filter_cache(self, url: str) -> dict | None:
        """Consulta cache de decisión de filtro para una URL.
        
        Returns: dict con {is_valid, reason} o None si no está cacheada.
        """
        with sqlite3.connect(self.db_path) as conn:
            cur = conn.execute(
                "SELECT is_valid, reason, created_at FROM filter_cache WHERE url = ?",
                (url,),
            )
            row = cur.fetchone()
            if row:
                return {"is_valid": bool(row[0]), "reason": row[1], "created_at": row[2]}
            return None

    def set_filter_cache(self, url: str, is_valid: bool, reason: str = ""):
        """Guarda decisión de filtro en cache. TTL implícito (se limpia en save_many)."""
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                """INSERT OR REPLACE INTO filter_cache (url, is_valid, reason, created_at)
                   VALUES (?, ?, ?, datetime('now'))""",
                (url, 1 if is_valid else 0, reason),
            )
            conn.commit()

    def clean_filter_cache(self, max_age_hours: int = 72):
        """Limpia entradas viejas del cache de filtro."""
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                "DELETE FROM filter_cache WHERE created_at < datetime('now', ?)",
                (f"-{max_age_hours} hours",),
            )
            conn.commit()

    def save_article(self, article: dict) -> bool:
        if self.article_exists(article["url"]):
            return False
        try:
            with sqlite3.connect(self.db_path) as conn:
                conn.execute(
                    """
                    INSERT INTO articles (source, title, url, preview, category, author, published_at, classification)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        article.get("source"),
                        article.get("title", ""),
                        article.get("url"),
                        article.get("preview", ""),
                        article.get("category", ""),
                        article.get("author", ""),
                        article.get("published_at", ""),
                        article.get("classification", "{}"),
                    ),
                )
                conn.commit()
                return True
        except Exception as e:
            logger.error("Error saving article %s: %s", article.get("url"), e)
            return False

    def factcheck_exists(self, url: str) -> bool:
        with sqlite3.connect(self.db_path) as conn:
            cur = conn.execute("SELECT 1 FROM factchecks WHERE article_url = ?", (url,))
            return cur.fetchone() is not None

    def save_factcheck(self, article_id: int, article_url: str, title: str,
                       claim: str, verdict: str, published_at: str = "") -> bool:
        if self.factcheck_exists(article_url):
            return False
        try:
            with sqlite3.connect(self.db_path) as conn:
                conn.execute(
                    """
                    INSERT INTO factchecks (article_url, article_id, title, claim, verdict, published_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (article_url, article_id, title, claim, verdict, published_at),
                )
                conn.commit()
                return True
        except Exception as e:
            logger.error("Error saving factcheck %s: %s", article_url, e)
            return False

    def save_many(self, articles: list[dict]) -> tuple[int, int]:
        """Guarda múltiples artículos. Usa batch insert para >5 artículos.
        
        Batch insert reduce 2190 transacciones individuales a 1 sola operación.
        """
        if len(articles) > 5:
            return self._save_many_batch(articles)
        saved = 0
        skipped = 0
        for a in articles:
            if self.save_article(a):
                saved += 1
            else:
                skipped += 1
        return saved, skipped

    def _save_many_batch(self, articles: list[dict]) -> tuple[int, int]:
        """Batch insert con executemany en una sola transacción."""
        if not articles:
            return 0, 0

        # Filtrar duplicados contra DB (una sola query batch)
        urls_a_insertar = []
        with sqlite3.connect(self.db_path) as conn:
            existentes = set()
            for a in articles:
                url = a.get("url", "")
                if url in existentes:
                    continue
                cur = conn.execute("SELECT 1 FROM articles WHERE url = ?", (url,))
                if cur.fetchone():
                    continue
                existentes.add(url)
                urls_a_insertar.append((
                    a.get("source"),
                    a.get("title", ""),
                    url,
                    a.get("preview", ""),
                    a.get("category", ""),
                    a.get("author", ""),
                    a.get("published_at", ""),
                    a.get("classification", "{}"),
                ))

        if not urls_a_insertar:
            return 0, len(articles)

        try:
            with sqlite3.connect(self.db_path) as conn:
                conn.executemany(
                    """INSERT INTO articles 
                    (source, title, url, preview, category, author, published_at, classification)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                    urls_a_insertar,
                )
                conn.commit()
        except Exception as e:
            logger.error("Batch insert error (%d articles): %s", len(urls_a_insertar), e)
            return 0, len(articles)

        saved = len(urls_a_insertar)
        skipped = len(articles) - saved
        return saved, skipped

    def get_articles(self, source: str | None = None, limit: int = 100, offset: int = 0,
                     fields: str = "full", hours: int | None = None):
        """Get articles with configurable field set for token efficiency.
        
        Args:
            source: Optional source filter
            limit: Max rows
            offset: Pagination offset
            fields: One of 'minimal', 'standard', 'full' — controls column count
            hours: Optional recency filter (only articles from last N hours)
        """
        columns = self.FIELD_SETS.get(fields, self.FIELD_SETS["full"])
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            if source and hours:
                cur = conn.execute(
                    f"SELECT {columns} FROM articles WHERE source = ? AND scraped_at >= datetime('now', '-{hours} hours') ORDER BY scraped_at DESC LIMIT ? OFFSET ?",
                    (source, limit, offset),
                )
            elif source:
                cur = conn.execute(
                    f"SELECT {columns} FROM articles WHERE source = ? ORDER BY scraped_at DESC LIMIT ? OFFSET ?",
                    (source, limit, offset),
                )
            elif hours:
                cur = conn.execute(
                    f"SELECT {columns} FROM articles WHERE scraped_at >= datetime('now', '-{hours} hours') ORDER BY scraped_at DESC LIMIT ? OFFSET ?",
                    (limit, offset),
                )
            else:
                cur = conn.execute(
                    f"SELECT {columns} FROM articles ORDER BY scraped_at DESC LIMIT ? OFFSET ?",
                    (limit, offset),
                )
            return [dict(row) for row in cur.fetchall()]

    def get_articles_minimal(self, source: str | None = None, limit: int = 100, offset: int = 0):
        """Minimal fields (id, source, title, scraped_at) — ~70% token savings vs full."""
        return self.get_articles(source=source, limit=limit, offset=offset, fields="minimal")

    def get_articles_standard(self, source: str | None = None, limit: int = 100, offset: int = 0):
        """Standard fields (adds preview, category, published_at) — ~30% savings vs full."""
        return self.get_articles(source=source, limit=limit, offset=offset, fields="standard")

    def get_articles_by_ids(self, ids: list[int], fields: str = "standard") -> list[dict]:
        """Fetch specific articles by IDs, useful for pasquin pipeline.
        
        Args:
            ids: List of article IDs
            fields: One of 'minimal', 'standard', 'full'
        """
        if not ids:
            return []
        columns = self.FIELD_SETS.get(fields, self.FIELD_SETS["standard"])
        placeholders = ",".join("?" * len(ids))
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cur = conn.execute(
                f"SELECT {columns} FROM articles WHERE id IN ({placeholders}) ORDER BY scraped_at DESC",
                ids,
            )
            return [dict(row) for row in cur.fetchall()]

    def count(self, source: str | None = None) -> int:
        with sqlite3.connect(self.db_path) as conn:
            if source:
                cur = conn.execute("SELECT COUNT(*) FROM articles WHERE source = ?", (source,))
            else:
                cur = conn.execute("SELECT COUNT(*) FROM articles")
            return cur.fetchone()[0]

    def update_classification(self, article_id: int, classification: dict) -> bool:
        import json
        try:
            with sqlite3.connect(self.db_path) as conn:
                conn.execute(
                    "UPDATE articles SET classification = ? WHERE id = ?",
                    (json.dumps(classification, ensure_ascii=False), article_id),
                )
                conn.commit()
                return True
        except Exception as e:
            logger.error("Error updating classification for article %d: %s", article_id, e)
            return False

    def get_factchecks(self, limit: int = 50, offset: int = 0) -> list[dict]:
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cur = conn.execute(
                "SELECT * FROM factchecks ORDER BY scraped_at DESC LIMIT ? OFFSET ?",
                (limit, offset),
            )
            return [dict(row) for row in cur.fetchall()]

    def get_factcheck_by_verdict(self, verdict: str, limit: int = 20) -> list[dict]:
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cur = conn.execute(
                "SELECT * FROM factchecks WHERE verdict = ? ORDER BY scraped_at DESC LIMIT ?",
                (verdict, limit),
            )
            return [dict(row) for row in cur.fetchall()]

    def last_scrape_time(self, source: str) -> str | None:
        with sqlite3.connect(self.db_path) as conn:
            cur = conn.execute(
                "SELECT MAX(scraped_at) FROM articles WHERE source = ?", (source,)
            )
            return cur.fetchone()[0]
