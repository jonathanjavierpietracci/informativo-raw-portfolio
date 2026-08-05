"""
formatear_utils.py — Utilidades compartidas entre formateadores de salida.

Funciones puras extraídas de formatear_pasquin.py y formatear_whatsapp.py
para eliminar duplicación (~20 líneas ahorradas por formateador).
"""

import html as _html
import re as _re
from datetime import datetime

# ── Constantes compartidas ────────────────────────────────────────────────

CIERRE_PATH = __import__("os").path.join(
    __import__("os").path.dirname(__import__("os").path.abspath(__file__)),
    "cierre.txt",
)

SECTION_EMOJIS = {
    "NACIONALES": "\U0001f1e6\U0001f1f7",
    "PROVINCIAL_AMBA": "\U0001f3db\ufe0f",
    "PROVINCIAL": "\U0001f3db\ufe0f",
    "INTERNACIONALES": "\U0001f310",
    "ZONA OESTE": "\U0001f4cd",
    "DEPORTES": "\u26bd",
    "VERIFICACION": "\U0001f50d",
    "CLIMA": "\U0001f324\ufe0f",
    "GENERAL": "\U0001f4f0",
}

SECTION_ORDER = [
    "NACIONALES", "PROVINCIAL_AMBA", "PROVINCIAL", "INTERNACIONALES",
    "ZONA OESTE", "DEPORTES", "VERIFICACION",
    "GENERAL",
]

INTERNAL_SECTIONS = [
    "NACIONALES", "PROVINCIAL_AMBA", "PROVINCIAL", "INTERNACIONALES",
    "ZONA OESTE", "DEPORTES", "VERIFICACION",
    "GENERAL",
]

# ── Marcadores ────────────────────────────────────────────────────────────


def _markers(a: dict) -> str:
    m = []
    if a.get("_propaganda"):
        m.append("\u26a0\ufe0f")
    if a.get("_desmentido"):
        m.append("\u274c")
    elif a.get("_chequeado_ref"):
        m.append("\u2705")
    return " " + " ".join(m) if m else ""


# ── Texto ─────────────────────────────────────────────────────────────────


def _truncar(texto: str, max_len: int) -> str:
    if len(texto) <= max_len:
        return texto
    return texto[: max_len - 3].rsplit(" ", 1)[0] + "..."


# ── Fechas ────────────────────────────────────────────────────────────────


def _dia_semana(dt: datetime) -> str:
    dias = ["lunes", "martes", "mi\u00e9rcoles", "jueves", "viernes", "s\u00e1bado", "domingo"]
    return dias[dt.weekday()]


def _format_fecha(dt: datetime) -> str:
    meses = ["", "enero", "febrero", "marzo", "abril", "mayo", "junio",
             "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"]
    return f"{_dia_semana(dt)} {dt.day}/{dt.month}/{dt.year}"


# ── Palabras clave para deportes argentinos ───────────────────────────────

_KEYWORDS_DEPORTES_ARG = [
    "argentina", "argentin", "selección", "seleccion",
    "scaloneta", "albiceleste", "colapinto",
    "boca", "river", "racing", "independiente",
    # Deportes globales (issue #2: evitar que se eliminen noticias deportivas mundiales)
    "mundial", "fifa", "uefa", "world cup", "balogun",
    "olimpíada", "olimpiada", "jjoo", "juegos olímpicos",
    "champions", "libertadores", "sudamericana",
    "recopa", "supercopa", "europa league",
    "tenis", "wimbledon", "roland garros", "us open", "australian open",
    "fórmula 1", "f1", "motogp", "nba", "nfl", "mlb",
]


def tiene_deportes_arg(articulos: list[dict]) -> bool:
    """
    Determina si la sección DEPORTES contiene al menos un artículo
    sobre deporte argentino (selección nacional, clubes argentinos,
    atletas argentinos destacados).
    """
    for a in articulos:
        t = (a.get("title") or "").lower()
        p = (a.get("preview") or "").lower()
        haystack = t + " " + p
        if any(k in haystack for k in _KEYWORDS_DEPORTES_ARG):
            return True
    return False


def _limpiar_preview(text: str) -> str:
    if not text:
        return ""
    text = _html.unescape(text)
    text = _re.sub(
        r'(?i)The post .+? first appeared on [^.\n]+\.?\s*$',
        '', text
    ).strip()
    text = _re.sub(r'<[^>]+>', '', text)
    text = _re.sub(r'^\s*[^,\n]+,\s*\d{1,2}\s+\w+\s+\(\w+\)\s*[–\-]\s*', '', text)
    text = _re.sub(r'^\s*\([^)]*\)\s*[–\-]\s*', '', text)
    return text.strip()
