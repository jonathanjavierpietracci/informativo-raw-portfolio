#!/usr/bin/env python3
"""
batch_enrich_previews.py — Enriquece previews del histórico con cross-source matching + live fetch.

Pipeline para cada artículo sin preview:
    1. Cross-source matching (fuentes de fuentes) — buscar el mismo hecho en otras fuentes
    2. Live fetch URL — si no hay match, intentar extraer preview de la URL original
    3. Websearch fallback — si la URL no responde, buscar coverage en otros medios
    4. Cache — guardar resultado

Uso:
    python3 batch_enrich_previews.py [--dry-run] [--batch-size 25] [--limit 100] [--cross-source-only]
    
Opciones:
    --dry-run:           No modifica BD, solo muestra qué se haría
    --batch-size N:      Procesa N artículos por lote (default 25)
    --limit N:           Enriquece máximo N artículos (default None = todos)
    --cross-source-only: Solo matching cross-source, sin fetch URL (más rápido)
"""

import sys
import os
import sqlite3
import logging
from datetime import datetime

import preview_utils
from sources.preview_matcher import procesar_articulos

logging.basicConfig(
    level=logging.INFO,
    format="[%(levelname)s] %(message)s"
)
logger = logging.getLogger(__name__)

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "noticias.db")
MAX_PREVIEW_LEN = 500
DEFAULT_TIMEOUT = 10


def enrich_by_fetch(article_ids: list[int], dry_run: bool = False) -> dict:
    """
    Enriquece un batch de artículos via fetch URL.
    Retorna {id: success}.
    """
    results = {}
    
    try:
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        
        for aid in article_ids:
            cursor.execute("SELECT url, preview FROM articles WHERE id = ?", (aid,))
            row = cursor.fetchone()
            
            if not row:
                logger.warning(f"[{aid}] Artículo no encontrado")
                results[aid] = False
                continue
            
            url, existing_preview = row
            
            # Si ya tiene preview, omitir
            if existing_preview and len(existing_preview.strip()) > 0:
                logger.debug(f"[{aid}] Ya tiene preview ({len(existing_preview)} chars)")
                results[aid] = True
                continue
            
            # Fetch en vivo
            logger.info(f"[{aid}] Fetching URL... {url[:60]}")
            preview = preview_utils.fetch_and_enrich(url, timeout=DEFAULT_TIMEOUT)
            
            if preview:
                if not dry_run:
                    cursor.execute("UPDATE articles SET preview = ? WHERE id = ?", (preview, aid))
                    conn.commit()
                logger.info(f"[{aid}] ✓ Fetch OK ({len(preview)} chars)")
                results[aid] = True
            else:
                logger.info(f"[{aid}] ✗ URL no respondió")
                results[aid] = False
        
        if not dry_run:
            conn.close()
    except sqlite3.Error as e:
        logger.error(f"Error de BD: {e}")
        return {aid: False for aid in article_ids}
    
    return results


def main():
    import argparse
    
    parser = argparse.ArgumentParser(
        description="Enriquecedor batch de previews offline (cross-source + live fetch)"
    )
    parser.add_argument("--dry-run", action="store_true",
                        help="No modifica BD, solo simula")
    parser.add_argument("--batch-size", type=int, default=25,
                        help="Artículos por lote (default 25)")
    parser.add_argument("--limit", type=int, default=None,
                        help="Máximo de artículos (default None = todos)")
    parser.add_argument("--cross-source-only", action="store_true",
                        help="Solo matching cross-source, sin fetch URL")
    
    args = parser.parse_args()
    
    cross_source_only = args.cross_source_only
    
    logger.info(f"Iniciando enriquecimiento batch...")
    logger.info(f"Modo: {'DRY-RUN' if args.dry_run else 'ESCRITURA A BD'}")
    logger.info(f"Batch size: {args.batch_size}")
    logger.info(f"Límite: {args.limit or 'Sin límite (TODO el histórico)'}")
    logger.info(f"Cross-source: HABILITADO | Fetch URL: {'DESHABILITADO' if cross_source_only else 'HABILITADO'}")
    
    try:
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        
        # Contar artículos sin preview suficiente
        cursor.execute("""
            SELECT COUNT(*) FROM articles 
            WHERE LENGTH(preview) = 0 OR preview IS NULL
        """)
        count_empty = cursor.fetchone()[0]
        logger.info(f"Total de artículos sin preview: {count_empty}")
        
        # Obtener IDs de artículos sin preview
        query = """
            SELECT id FROM articles 
            WHERE LENGTH(preview) = 0 OR preview IS NULL 
            ORDER BY scraped_at DESC
        """
        params = []
        if args.limit:
            query += " LIMIT ?"
            params.append(args.limit)
        
        cursor.execute(query, params)
        article_ids = [row[0] for row in cursor.fetchall()]
        conn.close()
        
        if not article_ids:
            logger.info("No hay artículos sin preview. ¡Todo está enriquecido!")
            return
        
        logger.info(f"Procesando {len(article_ids)} artículos...")
        
        total_enriched = 0
        total_failed = 0
        
        # FASE 1: Cross-source matching
        logger.info(f"\n{'='*60}")
        logger.info("FASE 1: Cross-source matching (fuentes de fuentes)")
        logger.info(f"{'='*60}")
        
        # Procesar en batches para mostrar progreso
        for i in range(0, len(article_ids), args.batch_size):
            batch = article_ids[i:i + args.batch_size]
            batch_num = (i // args.batch_size) + 1
            total_batches = (len(article_ids) + args.batch_size - 1) // args.batch_size
            
            logger.info(f"\n--- Batch {batch_num}/{total_batches} ({len(batch)} artículos) ---")
            results = procesar_articulos(
                batch,
                dry_run=args.dry_run,
                days_window=1,
                min_score=0.30,
            )
            
            enriched = sum(1 for v in results.values() if v)
            failed = sum(1 for v in results.values() if not v)
            total_enriched += enriched
            total_failed += failed
            
            logger.info(f"Resultado: {enriched} matches, {failed} sin match")
        
        if cross_source_only:
            logger.info(f"\n{'='*60}")
            logger.info(f"RESUMEN FINAL (solo cross-source)")
            logger.info(f"{'='*60}")
            logger.info(f"Total procesados: {len(article_ids)}")
            logger.info(f"Matches cross-source: {total_enriched}")
            logger.info(f"Sin match: {total_failed}")
            logger.info(f"Tasa: {100 * total_enriched / max(len(article_ids), 1):.1f}%")
            logger.info(f"Modo: {'DRY-RUN' if args.dry_run else 'ESCRITURA A BD ✓'}")
            logger.info(f"Completado: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
            return
        
        # FASE 2: Live fetch URL para los que no tuvieron match cross-source
        # Re-consultar BD para obtener IDs que aún no tienen preview
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        cursor.execute("""
            SELECT id FROM articles 
            WHERE LENGTH(preview) = 0 OR preview IS NULL 
            ORDER BY scraped_at DESC
        """)
        remaining_ids = [row[0] for row in cursor.fetchall()]
        conn.close()
        
        if not remaining_ids:
            logger.info("\n¡Todos los artículos tienen preview! No hace falta fetch.")
        else:
            logger.info(f"\n{'='*60}")
            logger.info(f"FASE 2: Live fetch URL ({len(remaining_ids)} restantes)")
            logger.info(f"{'='*60}")
            
            for i in range(0, len(remaining_ids), args.batch_size):
                batch = remaining_ids[i:i + args.batch_size]
                batch_num = (i // args.batch_size) + 1
                total_batches = (len(remaining_ids) + args.batch_size - 1) // args.batch_size
                
                logger.info(f"\n--- Batch {batch_num}/{total_batches} ({len(batch)} artículos) ---")
                results = enrich_by_fetch(batch, dry_run=args.dry_run)
                
                enriched = sum(1 for v in results.values() if v)
                failed = sum(1 for v in results.values() if not v)
                total_enriched += enriched
                total_failed += failed
                
                logger.info(f"Resultado: {enriched} enriquecidos, {failed} fallaron")
        
        logger.info(f"\n{'='*60}")
        logger.info(f"RESUMEN FINAL")
        logger.info(f"{'='*60}")
        logger.info(f"Total procesados: {len(article_ids)}")
        logger.info(f"Enriquecidos: {total_enriched}")
        logger.info(f"Fallidos: {total_failed}")
        logger.info(f"Tasa: {100 * total_enriched / max(len(article_ids), 1):.1f}%")
        logger.info(f"Modo: {'DRY-RUN (sin cambios a BD)' if args.dry_run else 'ESCRITURA A BD ✓'}")
        logger.info(f"Completado: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        
    except sqlite3.Error as e:
        logger.error(f"Error de BD: {e}")
        sys.exit(1)
    except Exception as e:
        logger.error(f"Error inesperado: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
