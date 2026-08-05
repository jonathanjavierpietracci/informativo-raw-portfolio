#!/usr/bin/env python3
"""One-off: clasifica todos los artículos con classification = '{}'.

Uso:
    cd ~/noticias-raw
    source .venv/bin/activate
    python3 scripts/backfill_classification.py
"""

import json
import logging
import sys
import time

sys.path.insert(0, ".")

from config import DB_PATH
from storage.sqlite_store import SqliteStore
from classifier import classify_article

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)],
)
logger = logging.getLogger("backfill")


def main():
    store = SqliteStore(DB_PATH)

    # Buscar artículos sin clasificar
    import sqlite3
    with sqlite3.connect(DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        cur = conn.execute(
            "SELECT id, title, preview, source, category, url FROM articles "
            "WHERE classification IS NULL OR classification = '{}' "
            "ORDER BY id"
        )
        rows = [dict(r) for r in cur.fetchall()]

    total = len(rows)
    if total == 0:
        logger.info("No hay artículos sin clasificar. Todo OK.")
        return

    logger.info("Clasificando %d artículos...", total)

    ok = 0
    errors = 0
    start = time.time()

    for i, row in enumerate(rows, start=1):
        try:
            classification = classify_article(row)
            store.update_classification(row["id"], classification)
            ok += 1
            if i % 50 == 0:
                elapsed = time.time() - start
                logger.info("  Progreso: %d/%d (%.1f%%) — %d errors — %.0f seg",
                            i, total, 100 * i / total, errors, elapsed)
        except Exception as e:
            logger.error("  Error clasificando ID %d: %s", row["id"], e)
            errors += 1

    elapsed = time.time() - start
    logger.info("")
    logger.info("═" * 50)
    logger.info("RESUMEN — backfill de clasificación")
    logger.info("  Total procesados: %d", total)
    logger.info("  Clasificados OK:  %d", ok)
    logger.info("  Errores:          %d", errors)
    logger.info("  Tiempo total:     %.0f seg (%.0f art/min)",
                elapsed, ok / (elapsed / 60) if elapsed > 0 else 0)
    logger.info("═" * 50)


if __name__ == "__main__":
    main()
