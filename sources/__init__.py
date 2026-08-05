# ── Auto-registro de scrapers ──────────────────────────────────────────────
# Cada import ejecuta el decorador @register_source() de cada scraper,
# poblando el registro central en sources.base._source_registry.

import sources.na  # noqa: F401
import sources.ap  # noqa: F401
import sources.efe  # noqa: F401
import sources.prensalatina  # noqa: F401
import sources.rss_generic  # noqa: F401
import sources.html_scraper  # noqa: F401
import sources.local_source  # noqa: F401
import sources.wrapping_link  # noqa: F401
import sources.chequeado  # noqa: F401
import sources.anred  # noqa: F401
import sources.c5n  # noqa: F401

import sources.fm_transito  # noqa: F401
import sources.reuters  # noqa: F401
import sources.xinhua  # noqa: F401
import sources.afp  # noqa: F401
import sources.dpa  # noqa: F401
import sources.linkedin  # noqa: F401 — DEPRECADO: no usado en ciclo activo
import sources.senado  # noqa: F401
import sources.casarosada  # noqa: F401
