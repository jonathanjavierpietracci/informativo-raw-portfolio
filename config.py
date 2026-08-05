import os
import sys
import shutil

# ── Configuración Global ────────────────────────────────────────────────────
DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "noticias.db")
LOG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "scraper.log")
USER_AGENT = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
TIMEOUT = 30
SCRAPE_INTERVAL_MINUTES = 30
ENABLE_CLASSIFIER = True

# ── Parallel scraping ────────────────────────────────────────────────────────
MAX_SCRAPE_WORKERS = 8  # ThreadPool size for parallel source scraping

# ── Source pooling: frecuencia de scrape por tier ───────────────────────────
# Cada fuente se scrapea cada N ciclos según su tipo.
# Los valores se consultan via get_scrape_frequency() en filter_engine
TIER_SCRAPE_FREQUENCY = {
    "cables": 1,           # cada ciclo
    "factcheck": 1,        # cada ciclo
    "mainstream": 1,       # cada ciclo
    "comunitarias": 2,     # cada 2 ciclos
    "zonawest": 3,         # cada 3 ciclos
    "secundarias": 4,      # cada 4 ciclos
    "infobae": 1,          # cada ciclo
    "default": 2,
}

# ── Umbral de credibilidad por tier ─────────────────────────────────────────
# Un artículo debe superar este umbral (0-1 normalizado desde score 1-10)
# para ser incluido en el pasquin. Cables pasan casi siempre, secundarias
# necesitan mucha más calidad.
CREDIBILITY_THRESHOLD = {
    "cables": 0.2,         # AP, EFE, NA → pasan casi siempre
    "factcheck": 0.2,      # Chequeado → pasa casi siempre
    "mainstream": 0.4,     # Clarín, P12, LN → calidad media
    "comunitarias": 0.3,   # ANRed, Lavaca → más tolerancia
    "zonawest": 0.3,       # Zona Oeste → más tolerancia
    "infobae": 0.5,        # Infobae → necesita más calidad
    "secundarias": 0.6,    # RT, Sputnik → necesitan mucha calidad
    "default": 0.5,
}

# ── Ruta al archivo de keywords externo ─────────────────────────────────────
FILTER_KEYWORDS_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "filter_keywords.yaml")

# ── MEPT / multimedia ──────────────────────────────────────────────────────
_VENV_DIR = os.path.dirname(os.path.abspath(__file__))

# Auto-detección de GPU para whisper
# Si hay GPU (nvidia-smi ok) → "turbo", si no → "tiny" (CPU-friendly)
def _detect_gpu() -> bool:
    import subprocess
    try:
        subprocess.run(
            ["nvidia-smi"],
            capture_output=True,
            check=True,
            timeout=5,
        )
        return True
    except (subprocess.SubprocessError, FileNotFoundError):
        return False

_HAS_GPU = _detect_gpu()
WHISPER_MODEL = os.environ.get("WHISPER_MODEL", "turbo" if _HAS_GPU else "tiny")
YT_DLP_CMD = os.path.join(_VENV_DIR, ".venv", "bin", "yt-dlp")
if not os.path.exists(YT_DLP_CMD):
    YT_DLP_CMD = "yt-dlp"  # fallback
FFMPEG_CMD = shutil.which("ffmpeg") or "/usr/bin/ffmpeg"

SOURCES = {
    # ── Agencias de noticias (wire services) ──────────────────────────────
    "NA": {
        "name": "Noticias Argentinas",
        "url": "https://noticiasargentinas.com/",
        "status": "active",
        "type": "cable",
        "note": "Única agencia argentina activa. Scraper personalizado.",
    },
    "AP": {
        "name": "Associated Press",
        "url": "https://apnews.com/",
        "status": "active",
        "type": "cable",
        "note": "Scraper personalizado: extrae links /article/.",
    },
    "EFE": {
        "name": "EFE",
        "url": "https://efe.com/",
        "status": "active",
        "type": "cable",
        "note": "Scraper personalizado: extrae de ultimas-noticias.",
    },
    "PRENSALATINA": {
        "name": "Prensa Latina",
        "url": "https://www.prensa-latina.cu/",
        "status": "active",
        "rss_url": "https://www.prensa-latina.cu/feed/",
        "note": "Agencia cubana de noticias. Perspectiva latinoamericana/global sur. RSS WordPress.",
        "type": "cable",
    },
    # ── Servicios públicos internacionales ─────────────────────────────
    "BBCMUNDO": {
        "name": "BBC Mundo",
        "url": "https://www.bbc.com/mundo",
        "status": "active",
        "type": "cable",
        "rss_url": "https://www.bbc.com/mundo/index.xml",
        "note": "Servicio público británico en español. Gold standard periodístico.",
    },
    "FRANCE24": {
        "name": "France 24",
        "url": "https://www.france24.com/es/",
        "status": "active",
        "type": "cable",
        "rss_url": "https://www.france24.com/es/rss",
        "note": "Servicio público francés en español. Excelente cobertura de África y Medio Oriente.",
    },
    "DW": {
        "name": "Deutsche Welle",
        "url": "https://www.dw.com",
        "status": "active",
        "type": "cable",
        "rss_url": "https://rss.dw.com/xml/rss-en-world",
        "note": "Servicio público alemán en inglés. Cobertura europea destacada.",
    },
    "ALJAZEERA": {
        "name": "Al Jazeera",
        "url": "https://www.aljazeera.com",
        "status": "active",
        "type": "cable",
        "rss_url": "https://www.aljazeera.com/xml/rss/all.xml",
        "note": "Canal qatarí. Cobertura de terreno impecable en Medio Oriente. Línea editorial qatarí.",
    },
    # ── Agencias estatales (semi-confiable) ───────────────────────────
    "XINHUA": {
        "name": "Xinhua",
        "url": "https://english.news.cn",
        "status": "active",
        "type": "cable",
        "note": "Agencia estatal china. Scraper HTML (RSS abandonado desde migración a english.news.cn).",
    },
    "TASS": {
        "name": "TASS",
        "url": "https://tass.com",
        "status": "active",
        "type": "cable",
        "rss_url": "https://tass.com/rss/v2.xml",
        "extra_headers": {
            "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        },
        "note": "Agencia estatal rusa. Datos sobre espacio post-soviético a veces son los únicos disponibles. Línea editorial Kremlin.",
    },

    # ── Batch 2: internacionales adicionales ───────────────────────────
    "GUARDIAN": {
        "name": "The Guardian",
        "url": "https://www.theguardian.com",
        "status": "active",
        "type": "cable",
        "rss_url": "http://feeds.theguardian.com/theguardian/world/rss",
        "note": "Británico, centro-izquierda. Gold standard en cobertura internacional.",
    },
    "KYODO": {
        "name": "Kyodo News",
        "url": "https://english.kyodonews.net",
        "status": "active",
        "type": "cable",
        "rss_url": "https://english.kyodonews.net/list/feed/rss4kyodonews-fzone",
        "note": "Agencia japonesa (cooperativa). Cobertura destacada de Asia-Pacífico.",
    },
    "ANSA": {
        "name": "ANSA",
        "url": "https://www.ansa.it/english/",
        "status": "active",
        "type": "cable",
        "rss_url": "https://www.ansa.it/english/english_rss.xml",
        "note": "Agencia italiana. Cobertura europea y mediterránea.",
    },
    "DIPLOMAT": {
        "name": "The Diplomat",
        "url": "https://thediplomat.com",
        "status": "active",
        "type": "cable",
        "rss_url": "https://thediplomat.com/feed/",
        "note": "Magazine de geopolítica Asia-Pacífico. Análisis profundos.",
    },
    "MIDDLEEASTEYE": {
        "name": "Middle East Eye",
        "url": "https://www.middleeasteye.net",
        "status": "active",
        "type": "cable",
        "rss_url": "https://www.middleeasteye.net/rss",
        "note": "Independiente, base Londres. Cobertura de terreno en Medio Oriente. Línea pro-palestina.",
    },

    # ── Propaganda / línea editorial Kremlin (prioridad baja) ──────────
    "RT": {
        "name": "RT",
        "url": "https://www.rt.com",
        "status": "active",
        "type": "secundario",
        "rss_url": "https://www.rt.com/rss/",
        "note": "Financiado por el Estado ruso. Línea editorial Kremlin. Prioridad baja.",
    },
    "SPUTNIK": {
        "name": "Sputnik",
        "url": "https://sputnikglobe.com",
        "status": "active",
        "type": "secundario",
        "rss_url": "https://sputnikglobe.com/export/rss2/archive/index.xml",
        "note": "Financiado por el Estado ruso. Línea editorial Kremlin. Prioridad baja.",
    },

    "CHEQUEADO": {
        "name": "Chequeado",
        "url": "https://chequeado.com/",
        "status": "active",
        "rss_url": "https://chequeado.com/feed/",
        "note": "Fact-checking argentino, verificado por IFCN. Análisis de discurso político y desinformación.",
        "type": "factcheck",
    },
    "UNMEDIO": {
        "name": "Un/Medio (Morón y Zona Oeste)",
        "url": "https://unmedioenmoron.com.ar/",
        "status": "active",
        "preview_timeout": 8,
        "max_preview_enrichment": 15,
        "type": "zonawest",
        "note": "Noticias locales de Morón y Zona Oeste del GBA. LocalSource con enriquecimiento de previews.",
    },
    "VIVIELOESTE": {
        "name": "Viví el Oeste",
        "url": "https://vivieloeste.com.ar/",
        "status": "active",
        "preview_timeout": 8,
        "max_preview_enrichment": 15,
        "type": "zonawest",
        "note": "Noticias del Oeste del Conurbano Bonaerense. LocalSource con enriquecimiento de previews.",
    },
    "ANTICIPOS": {
        "name": "Diario Anticipos",
        "url": "https://diarioanticipos.com/",
        "status": "active",
        "rss_url": "https://diarioanticipos.com/feed/",
        "preview_timeout": 8,
        "max_preview_enrichment": 15,
        "type": "zonawest",
        "note": "Noticias de Morón, Hurlingham e Ituzaingó. RSS WordPress.",
    },
    "ZOESTE": {
        "name": "Zona Oeste Diario",
        "url": "https://www.zonaoestediario.com.ar/",
        "status": "active",
        "preview_timeout": 8,
        "max_preview_enrichment": 15,
        "type": "zonawest",
        "note": "Noticias de Castelar, Morón y zona oeste. LocalSource con enriquecimiento de previews.",
    },
    "OESTENOTI": {
        "name": "Oeste Noticias",
        "url": "https://oestenoticias.com/",
        "status": "active",
        "preview_timeout": 8,
        "max_preview_enrichment": 15,
        "type": "zonawest",
        "note": "Noticias de Merlo, Ituzaingó, Hurlingham. LocalSource con enriquecimiento de previews.",
    },
    "PRIMPLANO": {
        "name": "Primer Plano Online",
        "url": "https://primerplanoonline.com.ar/",
        "status": "active",
        "preview_timeout": 8,
        "max_preview_enrichment": 15,
        "type": "zonawest",
        "note": "Noticias de Castelar, Morón, Merlo, Ituzaingó. LocalSource con enriquecimiento de previews.",
    },
    "DIOESTE": {
        "name": "El Diario Oeste",
        "url": "https://eldiariooeste.com.ar/",
        "status": "active",
        "type": "zonawest",
        "rss_url": "https://eldiariooeste.com.ar/rss",
        "note": "Noticias de Morón, Ituzaingó, Merlo.",
    },

    # ── Medios editorializados mainstream (para comparativa de discursos) ──
    "CLARIN": {
        "name": "Clarín",
        "url": "https://www.clarin.com/",
        "status": "active",
        "note": "Editorial: centro-derecha, Grupo Clarín. Principal diario argentino.",
        "type": "mainstream",
        "article_selector": "article, div.card, div.nota",
        "title_selector": "h1, h2, h3",
        "link_selector": "a[href]",
        "min_title_len": 10,
    },
    "PAGINA12": {
        "name": "Página12",
        "url": "https://www.pagina12.com.ar/",
        "status": "active",
        "note": "Editorial: progresista, kirchnerista. Fundado por Lanata. Grupo Octubre.",
        "type": "mainstream",
        "article_selector": ".main-article, .secondary-article, .p12-article-card-full",
        "title_selector": "h1, h2, h3",
        "preview_selector": "p.lead",
        "link_selector": "a[href]",
        "min_title_len": 10,
    },
    "LANACION": {
        "name": "La Nación",
        "url": "https://www.lanacion.com.ar/",
        "status": "active",
        "note": "Editorial: derecha liberal-conservadora. Mitre family.",
        "type": "mainstream",
        "article_selector": "article",
        "title_selector": "h1, h2, h3",
        "link_selector": "a[href]",
        "min_title_len": 10,
    },
    "C5N": {
        "name": "C5N",
        "url": "https://www.c5n.com/",
        "status": "active",
        "type": "mainstream",
        "note": "Editorial: progresista, oposición al oficialismo de derecha. Grupo Indalo. Scraper personalizado (estructura <a> envuelve <article>).",
    },

    # ── Nuevos medios editorializados (Batch 1, Fase 8) ────────────────────
    "AMBITO": {
        "name": "Ámbito Financiero",
        "url": "https://www.ambito.com/",
        "status": "active",
        "note": "Editorial: liberal, economía. Target empresarios.",
        "type": "mainstream",
        "article_selector": "article",
        "title_selector": "h1, h2, h3",
        "link_selector": "a[href]",
        "min_title_len": 10,
    },
    "PERFIL": {
        "name": "Perfil",
        "url": "https://www.perfil.com/",
        "status": "active",
        "note": "Editorial: centro-liberal, crítico del poder. Grupo Perfil/Fontevecchia.",
        "type": "mainstream",
        "article_selector": "article",
        "title_selector": "h1, h2, h3",
        "link_selector": "a[href]",
        "min_title_len": 10,
    },
    "ELDESTAPE": {
        "name": "El Destape",
        "url": "https://www.eldestapeweb.com/",
        "status": "active",
        "note": "Editorial: progresista, kirchnerista. Investigación y periodismo de datos.",
        "type": "mainstream",
        "article_selector": "article",
        "title_selector": "h1, h2, h3",
        "link_selector": "a[href]",
        "min_title_len": 10,
    },
    "ELDIARIOAR": {
        "name": "elDiarioAR",
        "url": "https://www.eldiarioar.com/",
        "status": "active",
        "note": "Editorial: centro-progresista, independiente.",
        "type": "mainstream",
        "article_selector": "article",
        "title_selector": "h1, h2, h3",
        "link_selector": "a[href]",
        "min_title_len": 10,
    },
    "EUROPAPRESS": {
        "name": "Europa Press",
        "url": "https://www.europapress.es/",
        "status": "active",
        "note": "Agencia de noticias española. Wire service internacional en español.",
        "type": "mainstream",
        "article_selector": "article",
        "title_selector": "h1, h2, h3",
        "link_selector": "a[href]",
        "min_title_len": 10,
    },
    "NODAL": {
        "name": "NODAL",
        "url": "https://www.nodal.am/",
        "status": "active",
        "note": "Noticias de América Latina y el Caribe. Perspectiva progresista, integración regional.",
        "type": "mainstream",
        "article_selector": "article",
        "title_selector": "h1, h2, h3",
        "link_selector": "a[href]",
        "min_title_len": 10,
    },
    "TIEMPOAR": {
        "name": "Tiempo Argentino",
        "url": "https://tiempoar.com.ar/",
        "status": "active",
        "note": "Editorial: progresista, popular, DDHH. Cooperativa de trabajadores.",
        "type": "mainstream",
        "article_selector": "div.article-preview",
        "title_selector": "h1, h2, h3, h4, strong",
        "link_selector": "a[href]",
        "min_title_len": 10,
    },
    "CRONICA": {
        "name": "Crónica",
        "url": "https://www.cronica.com.ar/",
        "status": "active",
        "note": "Editorial: sensacionalista, popular. Grupo Olmos.",
        "type": "mainstream",
        "article_selector": "article",
        "title_selector": "h1, h2, h3",
        "link_selector": "a[href]",
        "min_title_len": 10,
    },
    "BAENEGOCIOS": {
        "name": "BA Negocios",
        "url": "https://www.baenegocios.com/",
        "status": "active",
        "note": "Editorial: centro, economía y negocios de Buenos Aires.",
        "type": "mainstream",
        "article_selector": "article",
        "title_selector": "h1, h2, h3",
        "link_selector": "a[href]",
        "min_title_len": 10,
    },

    # ── Batch 2: custom wrappers (wrapping <a> como C5N) ──────────────────
    "INFOBAE": {
        "name": "Infobae",
        "url": "https://www.infobae.com/",
        "status": "active",
        "type": "infobae",
        "note": "Editorial: derecha liberal, mileista. Sitio más visitado de Argentina. Scraper personalizado (a.story-card-ctn envuelve).",
        "wrapper_selector": "a.story-card-ctn",
        "title_selector": "h2, h3",
        "min_title_len": 10,
    },
    "LETRAP": {
        "name": "Letra P",
        "url": "https://www.letrap.com.ar/",
        "status": "active",
        "type": "mainstream",
        "note": "Editorial: centro, análisis político. Periodismo de fuente. Scraper personalizado (a.news-article envuelve).",
        "wrapper_selector": "a.news-article",
        "title_selector": "h2, h3, h4",
        "min_title_len": 10,
    },

    # ── Medios comunitarios, cooperativos y populares (Fase 9) ──────────────
    "ANRED": {
        "name": "ANRed (Agencia de Noticias Red)",
        "url": "https://www.anred.org/",
        "status": "active",
        "type": "comunitario",
        "preview_timeout": 10,
        "max_preview_enrichment": 15,
        "note": "Agencia de noticias popular, alternativa y autogestiva.",
    },
    "INFONEWS": {
        "name": "Infonews",
        "url": "https://infonews.com/",
        "status": "active",
        "type": "comunitario",
        "article_selector": "div.nota, article, div.item",
        "title_selector": "h1, h2, h3, h4",
        "link_selector": "a[href]",
        "time_selector": "meta[itemprop=datePublished]",
        "min_title_len": 10,
        "note": "Periodismo cooperativo. Miembro de FATPREN.",
    },
    "LAVACA": {
        "name": "Lavaca / Revista MU",
        "url": "https://lavaca.org/",
        "status": "active",
        "type": "comunitario",
        "rss_url": "https://lavaca.org/feed/",
        "preview_timeout": 8,
        "max_preview_enrichment": 15,
        "note": "Agencia feminista y de DDHH. Miembro de UMA. RSS WordPress.",
    },
    "ANSOL": {
        "name": "ANSOL (Agencia de Noticias del Cooperativismo)",
        "url": "https://ansol.com.ar/",
        "status": "active",
        "type": "comunitario",
        "rss_url": "https://ansol.com.ar/feed/",
        "preview_timeout": 8,
        "max_preview_enrichment": 15,
        "note": "Noticias del sector cooperativo, mutual y de la economía social. RSS propio.",
    },
    "ELRESALTADOR": {
        "name": "El Resaltador",
        "url": "https://elresaltador.com.ar/",
        "status": "active",
        "type": "comunitario",
        "rss_url": "https://elresaltador.com.ar/feed/",
        "preview_timeout": 8,
        "max_preview_enrichment": 15,
        "note": "Medio autogestivo de Córdoba. Miembro de RMD. RSS WordPress.",
    },
    "ELMEGAFONO": {
        "name": "El Megáfono",
        "url": "https://elmegafono.net/",
        "status": "active",
        "type": "comunitario",
        "rss_url": "https://elmegafono.net/feed/",
        "preview_timeout": 8,
        "max_preview_enrichment": 15,
        "note": "Medio popular de Córdoba. Miembro de RMD. RSS WordPress.",
    },
    "TIERRAVIVA": {
        "name": "Agencia Tierra Viva",
        "url": "https://agenciatierraviva.com.ar/",
        "status": "active",
        "type": "comunitario",
        "rss_url": "https://agenciatierraviva.com.ar/feed/",
        "preview_timeout": 8,
        "max_preview_enrichment": 15,
        "note": "Agroecología, ambiente y DDHH. Miembro de UMA. RSS WordPress.",
    },

    # ── Medios alternativos latinoamericanos (Julio 2026) ─────────────────
    "RESUMENLAT": {
        "name": "Resumen Latinoamericano",
        "url": "https://www.resumenlatinoamericano.org/",
        "status": "active",
        "type": "comunitario",
        "rss_url": "https://www.resumenlatinoamericano.org/feed/rss/",
        "preview_timeout": 8,
        "max_preview_enrichment": 15,
        "note": "Medio alternativo latinoamericano. Republica contenidos de teleSUR, RT, Brasil de Fato y corresponsales propios. Cobertura de América Latina, Medio Oriente y geopolítica global. RSS WordPress con previews completos.",
    },
    "REBELION": {
        "name": "Rebelión",
        "url": "https://rebelion.org/",
        "status": "active",
        "type": "comunitario",
        "note": "Periodismo alternativo con cobertura global. Fundado 1996. Análisis crítico, movimientos sociales, ecología, feminismos y geopolítica desde perspectiva anticapitalista. Sin RSS (500). HTML scraping desde homepage.",
        "article_selector": "article",
        "title_selector": "h2.entry-title, h3.entry-title",
        "link_selector": "a[href]",
        "preview_selector": "div.entry-content p",
        "min_title_len": 10,
    },

    # ── Zona Oeste — Nuevas fuentes locales (Fase A/B) ─────────────────────
    "LACIUDAD": {
        "name": "Diario La Ciudad",
        "url": "https://laciudadweb.com.ar/",
        "status": "active",
        "type": "zonawest",
        "note": "Noticias de Ituzaingó, Morón, Merlo, Hurlingham y Zona Oeste. Ghost CMS.",
        "article_selector": "article.post-card",
        "title_selector": "h2.post-card-title",
        "link_selector": "a.post-card-content-link, a.post-card-image-link",
        "min_title_len": 10,
    },
    "ITUZAINGODIGITAL": {
        "name": "Ituzaingó Digital",
        "url": "https://ituzaingo-digital.com.ar/",
        "status": "active",
        "type": "zonawest",
        "rss_url": "https://ituzaingo-digital.com.ar/rss/",
        "note": "Noticias de Ituzaingó y Zona Oeste. RSS con previews completos.",
    },
    "ANDIGITAL": {
        "name": "ANDigital",
        "url": "https://andigital.com.ar/",
        "status": "active",
        "type": "zonawest",
        "note": "Noticias de la Provincia de Buenos Aires, con sección Municipios. Cobertura de La Matanza y Ramos Mejía. Vork CMS.",
        "wrapper_selector": "a[href*='./nota/']",
        "title_selector": "h2",
        "min_title_len": 10,
    },
    "ZONANORTE": {
        "name": "Zona Norte Diario",
        "url": "https://www.zonanortediario.com.ar/",
        "status": "active",
        "type": "zonawest",
        "preview_timeout": 8,
        "max_preview_enrichment": 15,
        "note": "Noticias de Zona Norte y Zona Oeste del GBA. Secciones por municipio: Tres de Febrero, Moreno, Merlo, Morón, Ituzaingó, Hurlingham. WordPress. LocalSource con enriquecimiento de previews (max 15).",
    },
    "FMENTRANSITO": {
        "name": "FM En Tránsito",
        "url": "https://comunicacionsocial.org.ar/",
        "status": "active",
        "type": "comunitario",
        "note": "Radio comunitaria de la zona oeste del GBA. Cooperativa de Trabajo para la Comunicación Social. WordPress. Scraper personalizado (estructura <a> envuelve <article>).",
        "custom_scraper": "fm_transito.FmTransitoSource",
    },

    # ── Nuevas fuentes Fase 1 (Junio 2026) ─────────────────────────────────

    "IPS_EN": {
        "name": "Inter Press Service (English)",
        "url": "https://www.ipsnews.net/",
        "status": "active",
        "type": "cable",
        "rss_url": "https://www.ipsnews.net/feed/",
        "note": "Agencia del Sur Global, desarrollo y DDHH. Fundada 1964. Cobertura ONU, desarrollo sostenible, género. RSS WordPress.",
    },
    "IPS_NOTICIAS": {
        "name": "IPS Noticias (Español)",
        "url": "https://ipsnoticias.net/",
        "status": "active",
        "type": "cable",
        "rss_url": "https://ipsnoticias.net/ultimas-noticias/feed/",
        "note": "IPS en español. Periodismo y comunicación para el cambio global. Cobertura América Latina y el Caribe.",
    },
    "INFOGREMIALES": {
        "name": "InfoGremiales",
        "url": "https://www.infogremiales.com.ar/",
        "status": "active",
        "type": "comunitario",
        "rss_url": "https://www.infogremiales.com.ar/feed/",
        "note": "Actualidad y análisis del mundo sindical argentino. Periodismo gremial con datos y enfoque de derechos.",
    },
    "LATFEM": {
        "name": "LatFem",
        "url": "https://latfem.org/",
        "status": "active",
        "type": "comunitario",
        "rss_url": "https://latfem.org/feed/",
        "note": "Periodismo feminista argentino. Cobertura de género, política, DDHH y cultura.",
    },
    "MUNDOGREMIAL": {
        "name": "Mundo Gremial",
        "url": "https://mundogremial.com/",
        "status": "active",
        "type": "comunitario",
        "note": "La agenda del trabajo en tiempo real. Cobertura sindical nacional e internacional. Sin RSS (feed bloqueado 403).",
        "article_selector": "article, .post-card, .entry",
        "title_selector": "h1, h2, h3, .entry-title",
        "link_selector": "a[href]",
        "min_title_len": 10,
    },
    "PROGRESSIVEINTL": {
        "name": "Progressive International Wire",
        "url": "https://progressive.international/wire/",
        "status": "active",
        "type": "cable",
        "note": "Wire service del Progressive International. Perspectivas progresistas globales. Sin RSS. HTML scraper.",
        "article_selector": "article, .wire-item, a[href*='/wire/']",
        "title_selector": "h1, h2, h3, h4",
        "link_selector": "a[href]",
        "min_title_len": 10,
    },
    "LINKEDIN": {
        "name": "LinkedIn",
        "url": "https://www.linkedin.com/",
        "status": "active",
        "type": "social_professional",
        "note": "Perfiles públicos profesionales. Scraper personalizado para datos de trayectoria.",
    },

    # ── Nuevas agencias globales Junio 2026 ───────────────────────────────

    # Bloomberg News — RSS público con titulares y preview, contenido tras paywall
    "BLOOMBERG_MARKETS": {
        "name": "Bloomberg Markets",
        "url": "https://www.bloomberg.com/markets",
        "status": "active",
        "type": "cable",
        "rss_url": "https://feeds.bloomberg.com/markets/news.rss",
        "note": "Mercados financieros globales. Links y titulares visibles, contenido tras paywall.",
    },
    "BLOOMBERG_ECONOMICS": {
        "name": "Bloomberg Economics",
        "url": "https://www.bloomberg.com/economics",
        "status": "active",
        "type": "cable",
        "rss_url": "https://feeds.bloomberg.com/economics/news.rss",
        "note": "Economía global con cobertura destacada de macrodatos y bancos centrales. Links y titulares visibles, contenido tras paywall.",
    },

    # CGTN — feeds RSS por sección
    "CGTN": {
        "name": "CGTN (China Global Television Network)",
        "url": "https://www.cgtn.com/",
        "status": "active",
        "type": "cable",
        "rss_url": "https://www.cgtn.com/subscribe/rss/section/world.xml",
        "note": "TV estatal china en inglés, aunque RSS truncado a titulares. Feed general World. Perspectiva oficial china.",
    },

    # Yonhap News Agency — agencia coreana
    "YONHAP": {
        "name": "Yonhap News Agency",
        "url": "https://en.yna.co.kr/",
        "status": "active",
        "type": "cable",
        "rss_url": "https://en.yna.co.kr/RSS/news.xml",
        "note": "Agencia de noticias surcoreana. Cobertura destacada de la península coreana, Asia-Pacífico y NOEI.",
    },

    # UPI — United Press International
    "UPI": {
        "name": "United Press International",
        "url": "https://www.upi.com/",
        "status": "active",
        "type": "cable",
        "rss_url": "https://rss.upi.com/news/news.rss",
        "note": "Wire service estadounidense histórica (1907). Cobertura general, foco en EE.UU. y Latinoamérica. RSS funcional.",
    },

    # ── Nuevas alternativas de periodismo independiente (RSS confirmado) ─────
    "DEMOCRACYNOW": {
        "name": "Democracy Now!",
        "url": "https://www.democracynow.org/",
        "status": "active",
        "rss_url": "https://www.democracynow.org/democracynow.rss",
        "note": "Noticiero independiente y progresista de EE.UU. Cobertura de movimientos sociales, DDHH, guerra y medio ambiente. Amy Goodman/Media for the 21st Century.",
        "type": "cable",
    },
    "GLOBALVOICES": {
        "name": "Global Voices",
        "url": "https://globalvoices.org/",
        "status": "active",
        "rss_url": "https://globalvoices.org/feed/",
        "note": "Proyecto de periodismo ciudadano global, red de 1400+ reportes voluntarios en 45+ idiomas. Cobertura de comunidades subrepresentadas, derechos digitales, Sur Global. Fundado por Berkman Center/Harvard.",
        "type": "cable",
    },
    "THEGRAYZONE": {
        "name": "The Grayzone",
        "url": "https://thegrayzone.com/",
        "status": "active",
        "rss_url": "https://thegrayzone.com/feed/",
        "note": "Periodismo de investigación alternativo, crítico del establishment político de EE.UU. y la OTAN. Cobertura de política exterior, guerra, censura corporativa. Prioridad informativa, línea anti-intervencionista/libertaria de izquierda.",
        "type": "cable",
    },
    "CONSORTIUMNEWS": {
        "name": "Consortium News",
        "url": "https://consortiumnews.com/",
        "status": "active",
        "rss_url": "https://consortiumnews.com/feed/",
        "note": "Periodismo de investigación independiente fundado por Robert Parry. Análisis geopolítico crítico, discurso de la OTAN, armas de destrucción masiva y propaganda de guerra.",
        "type": "cable",
    },
    "MINTPRESS": {
        "name": "MintPress News",
        "url": "https://www.mintpressnews.com/",
        "status": "active",
        "rss_url": "https://www.mintpressnews.com/feed/",
        "note": "Periodismo independiente con cobertura de medio oriente, América Latina y crítica al establishment. Línea antiimperialista.",
        "type": "cable",
    },

    # ── Nuevas agencias HTML scraping (sin RSS) ──────────────────────────────
    "TELEPUBLICA_SUR": {
        "name": "teleSUR",
        "url": "https://www.telesurtv.net/",
        "status": "active",
        "type": "cable",
        "note": "Canal multiestatal latinoamericano. Cobertura de América Latina, Medio Oriente y geopolítica global. Perspectiva bolivariana/sur global. Sin RSS. HTML scraping.",
        "article_selector": "a[href*='/']",
        "title_selector": "h1, h2, h3, h4",
        "wrapper_selector": "a[href*='telesurtv.net']",
        "min_title_len": 20,
    },
    "PANAPRESS": {
        "name": "Panapress (Agence de Presse Panafricaine)",
        "url": "https://www.panapress.com/",
        "xpath_news_url": "https://www.panapress.com/news/",
        "status": "active",
        "type": "cable",
        "note": "Agencia de prensa panafricana con base en Senegal. Cobertura de África Subsahariana, desarrollo y política continental. Sin RSS. HTML scraping.",
        "article_selector": "div.post-article",
        "title_selector": "h1, h2, h3, h4",
        "wrapper_selector": "a[href*='.html']",
        "min_title_len": 15,
    },
    "ANADOLU": {
        "name": "Anadolu Agency (AA)",
        "url": "https://www.aa.com.tr/en",
        "status": "disabled",
        "type": "cable",
        "note": "@disabled — Next.js sin RSS. Cloudflare blocking. No scrapeable actualmente.",
        "article_selector": "a[href*='/en/']",
        "title_selector": "h1, h2, h3, h4",
        "wrapper_selector": "a[href*='/en/']",
        "min_title_len": 20,
    },
    "ALMAYADEEN": {
        "name": "Al Mayadeen",
        "url": "https://english.almayadeen.net/",
        "status": "paused",
        "note": "Canal libanés de noticias, perspectiva panárabe y antiimperialista. Bloqueado por Cloudflare (403). Pendiente de solución con navegador headless.",
        "type": "cable",
    },

    # ── Agenda política: fuentes institucionales oficiales (orientación, no verdad) ──
    "DIPUTADOS_NOV": {
        "name": "Diputados — Novedades Legislativas",
        "url": "https://www.diputados.gob.ar/",
        "status": "active",
        "rss_url": "http://www1.hcdn.gov.ar/rss/rss_novedades.asp",
        "note": "Cámara de Diputados de la Nación. Novedades legislativas oficiales: proyectos, sesiones, comisiones. Fuente institucional de agenda política — usar como orientación, no como verdad absoluta.",
        "type": "cable",
    },
    "DIPUTADOS_DIP": {
        "name": "Diputados — Novedades",
        "url": "https://www.diputados.gob.ar/",
        "status": "active",
        "rss_url": "http://www1.hcdn.gov.ar/rss/rss_diputados.asp",
        "note": "Cámara de Diputados de la Nación. Novedades generales de diputados. Fuente institucional de agenda política.",
        "type": "cable",
    },
    "CASAROSADA": {
        "name": "Casa Rosada — Últimas Noticias",
        "url": "https://www.casarosada.gob.ar/informacion/ultimas-noticias",
        "status": "active",
        "rss_url": "https://www.casarosada.gob.ar/informacion/ultimas-noticias?format=feed&type=rss",
        "note": "Presidencia de la Nación — Últimas noticias oficiales. Fuente institucional de agenda política y ceremonial. Usar como orientación, no como verdad absoluta. Preview suele venir vacío en RSS.",
        "type": "cable",
    },
    "SENADO": {
        "name": "Senado — Gacetillas de Prensa",
        "url": "https://www.senado.gob.ar/prensa/eventos",
        "status": "active",
        "type": "cable",
        "article_selector": ".tab-pane.active .row",
        "title_selector": "h1 a",
        "link_selector": "h1 a",
        "preview_selector": "div[style*='text-align']",
        "time_selector": ".meta-data",
        "note": "Senado de la Nación — Gacetillas de Prensa oficiales: comisiones, proyectos, sesiones, agenda legislativa. Fuente institucional de agenda política. HTML scraping (Symfony, sin RSS).",
    },
}

