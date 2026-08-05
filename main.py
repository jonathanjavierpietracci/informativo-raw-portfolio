#!/usr/bin/env python3
"""Scraper principal con paralelismo y source pooling.

Mejoras implementadas (Jun 2026):
- Parallel scraping con ThreadPoolExecutor (MAX_SCRAPE_WORKERS)
- Source pooling: fuentes lentas se scrapean cada N ciclos según su tier
- Batch SQL writes con executemany
- Manejo robusto de errores por fuente (no cascada)
"""

import sys
import logging
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime

from config import (
    SOURCES, DB_PATH, LOG_PATH, ENABLE_CLASSIFIER, MAX_SCRAPE_WORKERS,
)
from storage.sqlite_store import SqliteStore
from classifier import classify_article
from sources.base import get_source_class
from filter_engine import get_scrape_frequency, detectar_blindspots

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[
        logging.FileHandler(LOG_PATH),
        logging.StreamHandler(sys.stdout),
    ],
)
logger = logging.getLogger("main")

# ── Contador de ciclos para source pooling ──────────────────────────────
# Persiste en archivo para que sobreviva entre ejecuciones del timer.
# Cada invocación del timer de systemd es un proceso nuevo, así que
# una variable de módulo no sirve.
import json
import os

_POOLING_COUNTER_PATH = os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    ".scrape_counter.json",
)


def _leer_contador() -> int:
    try:
        with open(_POOLING_COUNTER_PATH) as f:
            return json.load(f).get("cycle", 0)
    except (FileNotFoundError, json.JSONDecodeError, ValueError):
        return 0


def _escribir_contador(valor: int):
    try:
        with open(_POOLING_COUNTER_PATH, "w") as f:
            json.dump({"cycle": valor}, f)
    except Exception:
        pass


def _debe_scrapear(source_key: str) -> bool:
    """Determina si una fuente debe scrapearse en este ciclo según su frecuencia."""
    freq = get_scrape_frequency(source_key)
    if freq <= 1:
        return True
    contador = _leer_contador()
    return (contador % freq) == 0


def get_source_instance(source_key: str, config: dict):
    cls = get_source_class(source_key)
    return cls(source_key, config)


def _procesar_fuente(source_key: str, source_config: dict,
                     store: SqliteStore) -> dict:
    """Scrapea, clasifica y guarda una fuente. Ejecutado en un worker thread."""
    resultado = {
        "source": source_key,
        "saved": 0,
        "skipped": 0,
        "error": None,
        "fc_saved": 0,
        "articles": [],  # ← para blindspot detection
    }
    try:
        scraper = get_source_instance(source_key, source_config)
        articles = scraper.scrape_with_backoff()
        if not articles:
            return resultado

        if ENABLE_CLASSIFIER:
            for a in articles:
                a["classification"] = classify_article(a)

        saved, skipped = store.save_many(articles)
        resultado["saved"] = saved
        resultado["skipped"] = skipped
        resultado["articles"] = articles  # ← devolver para análisis

        # Fact-checks de Chequeado
        if source_key == "CHEQUEADO":
            fc_saved = 0
            for a in articles:
                claim = a.get("_factcheck_claim", "")
                verdict = a.get("_factcheck_verdict", "")
                if claim or verdict:
                    article_id = a.get("id", 0)
                    article_url = a.get("url", "")
                    title = a.get("title", "")
                    published = a.get("published_at", "")
                    if store.save_factcheck(article_id, article_url, title,
                                            claim, verdict, published):
                        fc_saved += 1
            resultado["fc_saved"] = fc_saved

    except Exception as e:
        resultado["error"] = str(e)
        logger.error("[%s] Failed: %s", source_key, e, exc_info=True)

    return resultado


def run():
    ciclo = _leer_contador() + 1
    _escribir_contador(ciclo)
    store = SqliteStore(DB_PATH)

    logger.info("=" * 60)
    logger.info("Starting scrape run #%d at %s", ciclo, datetime.now().isoformat())
    logger.info("Database has %d total articles", store.count())

    # ── Filtrar fuentes segun frecuencia ───────────────────────────────
    fuentes_a_scrapear = []
    fuentes_omitidas = []
    for source_key, source_config in SOURCES.items():
        if source_config.get("status") != "active":
            fuentes_omitidas.append((source_key, "status not active"))
            continue
        if not _debe_scrapear(source_key):
            freq = get_scrape_frequency(source_key)
            fuentes_omitidas.append((source_key, f"pooling (ciclo {_leer_contador()} % {freq} != 0)"))
            continue
        fuentes_a_scrapear.append((source_key, source_config))

    if fuentes_omitidas:
        logger.info(
            "Omitidas por pooling: %s",
            ", ".join(f"{k} ({r})" for k, r in fuentes_omitidas),
        )

    logger.info(
        "Scrapeando %d fuentes con %d workers...",
        len(fuentes_a_scrapear),
        MAX_SCRAPE_WORKERS,
    )

    total_saved = 0
    total_skipped = 0
    total_fc = 0
    errors = []
    all_articles = []  # ← para blindspot detection

    # ── Ejecución paralela ─────────────────────────────────────────────
    with ThreadPoolExecutor(max_workers=MAX_SCRAPE_WORKERS) as executor:
        futuros = {
            executor.submit(_procesar_fuente, k, c, store): k
            for k, c in fuentes_a_scrapear
        }

        for futuro in as_completed(futuros):
            source_key = futuros[futuro]
            try:
                res = futuro.result()
                if res["error"]:
                    errors.append((source_key, res["error"]))
                else:
                    logger.info(
                        "[%s] Done: %d saved, %d skipped (duplicates)%s",
                        source_key,
                        res["saved"],
                        res["skipped"],
                        f", {res['fc_saved']} fact-checks" if res["fc_saved"] else "",
                    )
                    # Acumular artículos para blindspot detection
                    all_articles.extend(res.get("articles", []))
                total_saved += res["saved"]
                total_skipped += res["skipped"]
                total_fc += res["fc_saved"]
            except Exception as e:
                errors.append((source_key, str(e)))
                logger.error("[%s] Worker failed: %s", source_key, e, exc_info=True)

    # ── Blindspot detection ────────────────────────────────────────────
    if all_articles:
        try:
            blindspots = detectar_blindspots(all_articles, horas=24)
            if blindspots:
                logger.warning(
                    "BLINDSPOT: %d temas en comunitarias no cubiertos por mainstream:",
                    len(blindspots),
                )
                for bs in blindspots[:5]:
                    logger.warning("  · [%s] %s", bs["fuente_alternativa"], bs["titulo"][:80])
                if len(blindspots) > 5:
                    logger.warning("  ... y %d más", len(blindspots) - 5)
            else:
                logger.info("Blindspot check: 0 temas sin cobertura mainstream")
        except Exception as e:
            logger.error("Blindspot detection failed: %s", e)

    # ── Post-scrape enrichment: previews faltantes ──────────────────────
    # Solo para artículos recién guardados sin preview, limitado a N por ciclo
    try:
        _enrich_fresh_articles(store, max_articles=10)
    except Exception as e:
        logger.warning("Post-scrape enrichment falló (no crítico): %s", e)

    logger.info("=" * 60)
    logger.info(
        "Run #%d complete. Total: %d saved, %d skipped, %d fact-checks",
        ciclo,
        total_saved,
        total_skipped,
        total_fc,
    )
    if errors:
        logger.warning("Errors (%d): %s", len(errors), errors[:5])
    logger.info("Database now has %d articles", store.count())


def _enrich_fresh_articles(store: SqliteStore, max_articles: int = 10):
    """Enriquece previews de artículos recién scrapeados sin preview.
    
    Corre post-scrape para evitar esperar al batch semanal.
    Limitado a max_articles por ciclo para no alargar el scrape.
    """
    import preview_utils
    import sqlite3

    with sqlite3.connect(store.db_path) as conn:
        # Artículos de las últimas 2 horas sin preview
        rows = conn.execute(
            """SELECT id, url FROM articles
               WHERE (preview IS NULL OR preview = '')
               AND scraped_at >= datetime('now', '-2 hours')
               LIMIT ?""",
            (max_articles,),
        ).fetchall()

    if not rows:
        return

    ok = 0
    for aid, url in rows:
        try:
            preview = preview_utils.fetch_and_enrich(url, timeout=10)
            if preview and len(preview.strip()) > 50:
                with sqlite3.connect(store.db_path) as conn:
                    conn.execute("UPDATE articles SET preview = ? WHERE id = ?",
                                 (preview, aid))
                    conn.commit()
                ok += 1
        except Exception:
            continue

    if ok:
        logger.info("Post-scrape enrich: %d/%d previews guardados", ok, len(rows))


if __name__ == "__main__":
    run()
