#!/usr/bin/env python3
"""
preview_matcher.py — Cross-source preview matching ("fuentes de fuentes").

Cuando un artículo no tiene preview (o es muy corto), busca el MISMO hecho
cubierto por OTRA fuente en la BD y reusa ese preview.

Filosofía: la información se replica entre fuentes. Si ANRED o Página12 no
tienen preview, probablemente EFE, NA, AP o la agencia paralela sí lo tenga.

Uso:
    python3 sources/preview_matcher.py --dry-run --limit 20
    python3 sources/preview_matcher.py --inline --ids 31189,31188
    python3 sources/preview_matcher.py                      # todo el histórico
    
Opciones:
    --dry-run           No modifica BD
    --inline            Modo inline: enriquece artículos específicos post-scrape
    --ids ID1,ID2,...   IDs a procesar (solo con --inline)
    --limit N           Máximo de artículos a procesar (default: todos)
    --days-window N     Ventana de días para buscar matches (default: 1)
    --verbose           Log detallado
"""

import argparse
import logging
import os
import re
import sqlite3
import sys
from datetime import datetime, timedelta

logging.basicConfig(
    level=logging.INFO,
    format="[%(levelname)s] %(message)s"
)
logger = logging.getLogger(__name__)

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "noticias.db")

# Stopwords multi-idioma (ES/EN/PT) que no aportan significado
STOPWORDS = {
    "el", "la", "los", "las", "un", "una", "unos", "unas", "y", "e", "o", "u",
    "de", "del", "en", "con", "por", "para", "a", "ante", "bajo", "cabe",
    "contra", "desde", "durante", "entre", "hacia", "hasta", "mediante",
    "para", "según", "sin", "so", "sobre", "tras", "versus", "vía",
    "que", "como", "cuando", "donde", "quien", "cual", "cuyo",
    "su", "sus", "tu", "tus", "mi", "mis", "nuestro", "le", "les",
    "lo", "la", "los", "las", "se", "me", "te", "nos", "os",
    "es", "son", "era", "fue", "ser", "estar", "está", "están",
    "ha", "han", "había", "hubo", "hay", "tiene", "tenía",
    "más", "menos", "muy", "tan", "tanto", "poco", "mucho",
    "no", "si", "sí", "ya", "aún", "todavía", "también", "solo",
    "pero", "mas", "sin", "embargo", "porque", "aunque",
    "este", "esta", "estos", "estas", "ese", "esa", "esos", "esas",
    "aquel", "aquella", "aquellos", "aquellas",
    "the", "a", "an", "and", "or", "of", "in", "to", "for",
    "with", "on", "at", "by", "from", "as", "is", "are", "was",
    "were", "has", "have", "had", "do", "does", "did", "will",
    "would", "could", "should", "may", "might", "shall",
    "its", "his", "her", "their", "our", "your", "my",
    "this", "that", "these", "those", "it", "he", "she", "they",
    "we", "you", "me", "him", "us", "them",
    "o", "a", "as", "os", "ao", "aos", "da", "das", "do", "dos",
    "na", "nas", "no", "nos", "para", "com", "sem", "por",
    "é", "são", "foi", "ser", "estar", "tem", "têm",
    "seu", "sua", "seus", "suas", "nossa", "nosso",
}


def extraer_keywords(title: str) -> list[str]:
    """Extrae palabras clave significativas de un título.
    
    - Convierte a minúsculas
    - Remueve stopwords
    - Remueve puntuación
    - Conserva números, nombres propios (capitalizadas)
    - Filtra palabras menores a 3 caracteres
    """
    title_clean = re.sub(r'[^\w\sáéíóúüñÁÉÍÓÚÜÑ]', ' ', title)
    words = title_clean.split()
    
    keywords = []
    for w in words:
        w_lower = w.lower().strip('"\'')
        if len(w_lower) < 3:
            continue
        if w_lower in STOPWORDS:
            continue
        keywords.append(w_lower)
    
    return keywords


def puntuar_match(
    keywords_a: set[str],
    keywords_b: set[str],
    title_a: str,
    title_b: str,
) -> float:
    """Puntúa qué tan probable es que dos artículos hablen del mismo hecho.
    
    Returns: score 0.0 - 1.0
    """
    shared = keywords_a & keywords_b
    
    if not shared:
        return 0.0
    
    # Proporción de keywords compartidas sobre el total
    total = len(keywords_a | keywords_b)
    ratio = len(shared) / max(total, 1)
    
    # Bonus por números compartidos (cifras, años, porcentajes)
    nums_a = {k for k in keywords_a if re.search(r'\d', k)}
    nums_b = {k for k in keywords_b if re.search(r'\d', k)}
    shared_nums = nums_a & nums_b
    num_bonus = 0.15 * min(len(shared_nums), 3) / 3
    
    # Bonus por coincidencia exacta de entidades (palabras capitalizadas en el original)
    entities_a = {w.lower() for w in title_a.split() if w[0].isupper() if len(w) > 2}
    entities_b = {w.lower() for w in title_b.split() if w[0].isupper() if len(w) > 2}
    shared_entities = entities_a & entities_b
    entity_bonus = 0.1 * min(len(shared_entities), 5) / 5
    
    score = min(ratio + num_bonus + entity_bonus, 1.0)
    return score


def buscar_match_en_db(
    cursor: sqlite3.Cursor,
    title: str,
    article_id: int,
    source_key: str,
    days_window: int = 30,
    min_preview_len: int = 100,
    min_score: float = 0.25,
) -> str | None:
    """Busca en la BD artículos de otras fuentes que cubran el mismo hecho.
    
    Retorna el preview más largo con mejor score, o None si no hay match.
    """
    keywords = set(extraer_keywords(title))
    if len(keywords) < 2:
        return None  # Muy pocas keywords para matchear

    # Ventana amplia: 30 días cubre la mayoría de los temas recurrentes
    today = datetime.now()
    start_date = (today - timedelta(days=days_window)).strftime("%Y-%m-%d")
    
    query = """
        SELECT id, source, title, preview, scraped_at 
        FROM articles 
        WHERE id != ? 
          AND source != ?
          AND LENGTH(preview) > ?
          AND scraped_at >= ?
        ORDER BY scraped_at DESC
        LIMIT 200
    """
    
    try:
        cursor.execute(query, (
            article_id, source_key,
            min_preview_len,
            start_date,
        ))
    except sqlite3.OperationalError as e:
        logger.warning("Error en consulta (probable schema): %s", e)
        return None
    except sqlite3.OperationalError as e:
        logger.warning("Error en consulta (probable schema): %s", e)
        return None
    
    candidates = cursor.fetchall()
    
    best_score = 0.0
    best_preview = None
    
    for cand_id, cand_source, cand_title, cand_preview, cand_date in candidates:
        if not cand_preview or len(cand_preview) < min_preview_len:
            continue
        cand_keywords = set(extraer_keywords(cand_title or ""))
        score = puntuar_match(keywords, cand_keywords, title, cand_title or "")
        
        if score > best_score:
            best_score = score
            best_preview = cand_preview
    
    if best_score >= min_score:
        logger.info("  Match: score=%.2f, preview=%d chars", best_score, len(best_preview))
        return best_preview
    
    return None


def procesar_articulos(
    article_ids: list[int],
    dry_run: bool = False,
    days_window: int = 30,
    min_score: float = 0.25,
    min_preview_len: int = 100,
) -> dict:
    """Procesa una lista de IDs buscando matches cross-source."""
    results = {}
    
    try:
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        
        for aid in article_ids:
            cursor.execute(
                "SELECT id, source, title, preview FROM articles WHERE id = ?",
                (aid,)
            )
            row = cursor.fetchone()
            if not row:
                logger.warning("[%d] No encontrado en BD", aid)
                results[aid] = False
                continue
            
            art_id, source, title, existing_preview = row
            
            # Saltar si ya tiene preview suficiente
            if existing_preview and len(existing_preview.strip()) > min_preview_len:
                logger.debug("[%d] Ya tiene preview (%d chars)", aid, len(existing_preview))
                results[aid] = True
                continue
            
            logger.info("[%d] %s — %s", aid, source, title[:80])
            matched_preview = buscar_match_en_db(
                cursor, title, art_id, source,
                days_window=days_window,
                min_preview_len=min_preview_len,
                min_score=min_score,
            )
            
            if matched_preview:
                logger.info("  ✓ Match encontrado! (%d chars)", len(matched_preview))
                if not dry_run:
                    cursor.execute(
                        "UPDATE articles SET preview = ? WHERE id = ?",
                        (matched_preview, aid)
                    )
                    conn.commit()
                results[aid] = True
            else:
                logger.info("  ✗ Sin match")
                results[aid] = False
        
        if not dry_run:
            conn.close()
    except sqlite3.Error as e:
        logger.error("Error de BD: %s", e)
        return {aid: False for aid in article_ids}
    
    return results


def main():
    parser = argparse.ArgumentParser(
        description="Cross-source preview matching (fuentes de fuentes)"
    )
    parser.add_argument("--dry-run", action="store_true",
                        help="No modifica BD, solo simula")
    parser.add_argument("--inline", action="store_true",
                        help="Modo inline para post-scrape")
    parser.add_argument("--ids", type=str, default=None,
                        help="IDs a procesar (separados por coma)")
    parser.add_argument("--limit", type=int, default=None,
                        help="Máximo de artículos a procesar")
    parser.add_argument("--days-window", type=int, default=30,
                        help="Ventana de días para buscar matches (default: 30)")
    parser.add_argument("--min-score", type=float, default=0.25,
                        help="Score mínimo para considerar match (default: 0.25)")
    parser.add_argument("--verbose", action="store_true",
                        help="Log detallado")
    
    args = parser.parse_args()
    
    if args.verbose:
        logging.getLogger().setLevel(logging.DEBUG)
    
    logger.info("=" * 60)
    logger.info("PREVIEW MATCHER — Cross-source matching")
    logger.info(f"Modo: {'DRY-RUN' if args.dry_run else 'ESCRITURA A BD'}")
    logger.info(f"Ventana: ±{args.days_window} días | Score min: {args.min_score}")
    
    if args.inline and args.ids:
        # Modo inline: procesar IDs específicos
        ids = [int(x.strip()) for x in args.ids.split(",")]
        logger.info(f"Modo inline: {len(ids)} artículos")
        results = procesar_articulos(
            ids,
            dry_run=args.dry_run,
            days_window=args.days_window,
            min_score=args.min_score,
        )
        matched = sum(1 for v in results.values() if v)
        failed = sum(1 for v in results.values() if not v)
        logger.info(f"Resultados: {matched} matches, {failed} sin match")
        return
    
    try:
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        
        # Contar artículos sin preview suficiente
        cursor.execute("""
            SELECT COUNT(*) FROM articles 
            WHERE preview IS NULL OR LENGTH(preview) < 100
        """)
        count_empty = cursor.fetchone()[0]
        logger.info(f"Artículos sin preview suficiente: {count_empty}")
        
        if count_empty == 0:
            logger.info("¡Todo enriquecido! No hay nada que matchear.")
            conn.close()
            return
        
        # Obtener IDs
        query = """
            SELECT id FROM articles 
            WHERE preview IS NULL OR LENGTH(preview) < 100 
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
            logger.info("No hay artículos para procesar")
            return
        
        logger.info(f"Procesando {len(article_ids)} artículos...")
        
        results = procesar_articulos(
            article_ids,
            dry_run=args.dry_run,
            days_window=args.days_window,
            min_score=args.min_score,
        )
        
        matched = sum(1 for v in results.values() if v)
        failed = sum(1 for v in results.values() if not v)
        
        logger.info(f"\n{'='*60}")
        logger.info("RESUMEN FINAL")
        logger.info(f"{'='*60}")
        logger.info(f"Total procesados: {len(article_ids)}")
        logger.info(f"Matches encontrados: {matched}")
        logger.info(f"Sin match: {failed}")
        logger.info(f"Tasa de acierto: {100 * matched / max(len(article_ids), 1):.1f}%")
        if not args.dry_run:
            logger.info("BD actualizada ✓")
        
    except sqlite3.Error as e:
        logger.error(f"Error de BD: {e}")
        sys.exit(1)
    except Exception as e:
        logger.error(f"Error inesperado: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
