"""
API REST para noticias-raw con FastAPI + uvicorn.

Endpoints:
  GET /api/v1/health         → Health check
  GET /api/v1/articles       → Lista articulos (con filtros)
  GET /api/v1/articles/:id   → Articulo individual
  GET /api/v1/sources        → Lista fuentes
  GET /api/v1/stats          → Estadisticas
"""

import sqlite3
from typing import Optional

import uvicorn
from fastapi import FastAPI, HTTPException, Query
from config import DB_PATH
from storage.sqlite_store import SqliteStore

app = FastAPI(title="noticias-raw API", version="1.0.0")
store = SqliteStore(DB_PATH)


@app.get("/api/v1/health")
def health():
    return {
        "status": "ok",
        "service": "noticias-raw",
        "version": "1.0.0",
    }


@app.get("/api/v1/articles")
def list_articles(
    source: Optional[str] = Query(None, description="Filtrar por codigo de fuente"),
    limit: int = Query(20, ge=1, le=100, description="Cantidad maxima"),
    offset: int = Query(0, ge=0, description="Desplazamiento"),
    fields: str = Query("standard", description="Nivel de detalle: minimal|standard|full"),
):
    if fields not in ("minimal", "standard", "full"):
        fields = "standard"

    articles = store.get_articles(
        source=source, limit=limit, offset=offset, fields=fields
    )
    total = store.count(source=source)

    return {
        "total": total,
        "limit": limit,
        "offset": offset,
        "fields": fields,
        "articles": articles,
    }


@app.get("/api/v1/articles/{article_id}")
def get_article(article_id: int):
    articles = store.get_articles_by_ids([article_id], fields="full")
    if not articles:
        raise HTTPException(status_code=404, detail="Article not found")
    return articles[0]


@app.get("/api/v1/sources")
def list_sources():
    with sqlite3.connect(DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        cur = conn.execute(
            "SELECT source, COUNT(*) as count, MAX(scraped_at) as last "
            "FROM articles GROUP BY source ORDER BY count DESC"
        )
        sources = [{k: row[k] for k in row.keys()} for row in cur.fetchall()]
    return {"sources": sources, "total": len(sources)}


@app.get("/api/v1/stats")
def get_stats():
    with sqlite3.connect(DB_PATH) as conn:
        total = conn.execute("SELECT COUNT(*) FROM articles").fetchone()[0]
        with_preview = conn.execute(
            "SELECT COUNT(*) FROM articles WHERE LENGTH(preview) > 50"
        ).fetchone()[0]
        with_classification = conn.execute(
            "SELECT COUNT(*) FROM articles WHERE classification != '{}'"
        ).fetchone()[0]
        source_count = conn.execute(
            "SELECT COUNT(DISTINCT source) FROM articles"
        ).fetchone()[0]

    return {
        "total_articles": total,
        "with_preview": with_preview,
        "with_classification": with_classification,
        "sources": source_count,
        "coverage_pct": round(with_preview / max(total, 1) * 100, 1),
    }


def run_server(host="0.0.0.0", port=8080):
    """Inicia el servidor FastAPI con uvicorn.

    Uso:
        python3 -c "from api import run_server; run_server()"
        python3 -m api
    """
    print(f"API noticias-raw corriendo en http://{host}:{port}")
    print(f"Docs: http://{host}:{port}/docs")
    uvicorn.run(app, host=host, port=port)


if __name__ == "__main__":
    run_server()
