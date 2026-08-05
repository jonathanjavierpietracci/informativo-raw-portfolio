# InformativoRaw — Ecosistema de scraping, IA y automatización de noticias

Sistema que recolecta noticias de ~50 fuentes (agencias, medios nacionales, medios
comunitarios y de Zona Oeste del GBA), las clasifica por tema y geografía, y las
distribuye en Telegram y WhatsApp como pasquín. Incluye un pipeline de
investigación de hilos de X/Twitter (MEPT) con OCR y transcripción de audio, y un
bot de suscripciones con sistema de pagos.

Automatización completa de principio a fin: el mismo sistema scrapea, clasifica,
filtra, redacta, publica y archiva. Más de **780 tests**.

## Componentes

| Módulo | Qué hace |
|--------|----------|
| `main.py` | Recolector paralelo: scrapea ~50 fuentes, deduplica y guarda en SQLite |
| `pasquin_data.py` | Consulta y selección de artículos para el pasquín del día |
| `filter_engine.py` | Filtro por calidad y credibilidad (taxonomía Wardle & Derakhshan, scoring por fuente, anti-clickbait) |
| `dedup_engine.py` | Deduplicación y clustering de noticias duplicadas entre medios |
| `classifier/` | Clasificación IPTC de tema + geografía (spaCy, vocabulario controlado) |
| `query.py` | Consulta por palabras clave, fuente, fecha, sección |
| `api.py` | API REST (FastAPI) sobre la base de noticias |
| `publisher/` | Formateo y publicación: pasquín Telegram, WhatsApp, clima SMN, MEPT |
| `sources/` | 20+ scrapers: RSS genérico, HTML con selectores, custom (anred, casarosada, senado, fm_transito) |
| `tests/` | 780+ tests de las funciones críticas |

## Arquitectura

```
                     ┌─────────────┐
  ~50 fuentes  ───▶ │   main.py   │ ──▶ SQLite (noticias.db)
                     └─────────────┘          │
                                             ▼
                                    ┌──────────────────┐
                                    │ filter_engine.py │  filtro calidad/credibilidad
                                    └──────────────────┘
                                             │
                                             ▼
                                    ┌──────────────────┐
                                    │ classifier/      │  tema IPTC + geografía
                                    └──────────────────┘
                                             │
                                             ▼
                                    ┌──────────────────┐
                                    │ publisher/       │  pasquín Telegram/WhatsApp
                                    └──────────────────┘
```

## Highlights

- **MEPT (Me Enteré Por Twitter)**: `publisher/formatear_investigacion.py` +
  `fxtwitter.py` (API de X/Twitter) + `media.py` (OCR con tesseract + transcripción
  con whisper) + `fetch_sources.py` (búsqueda de fuentes externas).
- **Bot de suscripciones** (`publisher/bot_suscripciones.py`): validación de pagos
  por Mercado Pago, sistema de tiers según monto, activación por admin.
- **Clima nacional** (`publisher/clima_smn.py`): API pública del SMN, 5 regiones.
- **Pipeline state machine** (`scripts/pipeline_state.py`): tracking de estado de
  cada pipeline con HITL (human-in-the-loop) obligatorio.

## Uso

```bash
python main.py            # scrapear todas las fuentes
python query.py           # ver lo que hay en la base
python api.py             # API REST en localhost
pytest                    # correr los 780+ tests
```

## Stack

Python · SQLite · FastAPI · spaCy · requests/BeautifulSoup · feedparser ·
python-telegram-bot · whisper · tesseract · pytest

## Licencia

**GNU GPL v3** — ver `LICENSE`. Software libre y de código abierto, con copyleft:
cualquier obra derivada debe distribuirse bajo la misma licencia y con el código
fuente disponible.

## Nota de privacidad

Este repo es un portfolio curado: los tokens, credenciales, aliases de pago,
links de canales y datos reales de producción fueron removidos. El proyecto
original corre 100% en Linux (Debian/Ubuntu/Arch/Artix) con systemd.
