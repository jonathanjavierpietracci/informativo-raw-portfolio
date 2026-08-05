#!/usr/bin/env python3
"""
Formatea el JSON de pasquin_data.py para distribución por WhatsApp.

Modos de uso:
  1. Manual: copiar el output y pegar en un Grupo de WhatsApp o Channel
  2. Automatizado: pipear a n8n + whatsapp-web.js para posteo automático

Particiona el contenido en mensajes de máximo WHATSAPP_MAX caracteres,
cortando en saltos de línea. Formato nativo WhatsApp:
  - *bold* para titulares
  - Emojis para secciones
  - (1/N) para numerar mensajes particionados

Usage:
  python3 ~/noticias-raw/publisher/formatear_whatsapp.py < /tmp/pasquin_data.json
  python3 ../pasquin_data.py --limit 15 --json | python3 formatear_whatsapp.py

Para automatización vía n8n + whatsapp-web.js:
  Ver WHATSAPP_SETUP.md para el workflow completo.
"""

import json
import sys
from datetime import datetime

from formatear_utils import (
    _markers, _truncar, _format_fecha, _limpiar_preview,
    SECTION_EMOJIS, SECTION_ORDER, INTERNAL_SECTIONS,
    tiene_deportes_arg,
)
from clima_smn import generar_bloque_clima

WHATSAPP_MAX = 10000
CANAL_LINK = "t.me/INFORMATIVORAW"
WHATSAPP_LINK = "https://chat.whatsapp.com/INFORMATIVORAW"


def _claves_seccion(sections: dict) -> dict[str, str]:
    registry: dict[str, str] = {}
    for sk in sections:
        normalized = sk.upper().replace(" / ", "_").replace(" ", "_").replace("/", "_")
        registry[normalized] = sk
    m = {}
    for k in INTERNAL_SECTIONS:
        if k in sections:
            m[k] = k
        elif k in registry:
            m[k] = registry[k]
        else:
            m[k] = k
    return m


def _generar_cadena(data: dict) -> str:
    custom = data.get("_cadena")
    if custom and isinstance(custom, str) and custom.strip():
        return custom.strip()[:800]
    partes = []
    sections = data.get("sections", {})
    claves = _claves_seccion(sections)
    for sec in ["NACIONALES", "INTERNACIONALES", "PROVINCIAL_AMBA", "PROVINCIAL"]:
        arts = sections.get(claves.get(sec, sec), [])
        for a in arts[:1]:
            t = (a.get("title") or "").strip()
            t = t.strip("\"'")
            if t:
                partes.append(_truncar(t, 80))
            break
    if not partes:
        return ""
    cadena = ", ".join(partes[:3])
    return cadena[:297]


def _generar_cierre_whatsapp() -> str:
    """Cierre ANCLA para WhatsApp.

    Mismo formato que Telegram (con ambos canales).
    La gente debe saber que esto sale por los dos lados.

    FORMATO REGLA (no modificar):
    - Header con slogan
    - Links a Telegram y WhatsApp
    - Donacion Mercado Pago
    - Cita ANCLA (Walsh) adaptada
    - NO incluir nada mas
    """
    return (
        "\U0001f4e2 INFORMATIVORAW\n"
        "Informaci\u00f3n cruda para gente cocida\n"
        "\n"
        "\U0001f517 Telegram: " + CANAL_LINK + "\n"
        "\U0001f4f1 WhatsApp: " + WHATSAPP_LINK + "\n"
        "\n"
        "\u2615 Apoy\u00e1 este proyecto:\n"
        "   Mercado Pago: MP_ALIAS_PLACEHOLDER\n"
        "   Mandanos el comprobante y activamos tu membres\u00eda\n"
        "\n"
        "\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\u2501\n"
        "Reproduzca esta informaci\u00f3n, comp\u00e1rtala, reenv\u00edela, "
        "p\u00f3ngala a circular por todos los medios a su alcance.\n"
        "Nueve de cada diez est\u00e1n esperando este informativo.\n"
        "El terror se basa en la incomunicaci\u00f3n. Rompa el aislamiento."
    )


def _extraer_fuentes(data: dict) -> list[str]:
    """Extrae fuentes unicas de todos los articulos, ordenadas alfabeticamente."""
    sources: set[str] = set()
    sections = data.get("sections", {})
    for articulos in sections.values():
        for a in articulos:
            for s in a.get("source", "").upper().split(", "):
                s = s.strip()
                if s:
                    sources.add(s)
    return sorted(sources)


def _generar_segundo_mensaje_whatsapp(data: dict) -> str:
    """Genera el segundo mensaje para WhatsApp: fuentes + cierre ANCLA.

    Mismo formato que Telegram.
    """
    partes = []

    # Bloque de clima nacional (SMN)
    try:
        clima = generar_bloque_clima()
        if clima:
            partes.append(clima)
            partes.append("\u2501" * 37)
            partes.append("")
    except Exception:
        pass  # Si falla el SMN, no se incluye clima

    # Bloque de fuentes
    fuentes = _extraer_fuentes(data)
    if fuentes:
        partes.append("\U0001f4ce FUENTES")
        for f in fuentes:
            partes.append(f"\u2022 {f}")
        partes.append("")
        partes.append("\u2501" * 37)
        partes.append("")

    # Cierre ANCLA
    partes.append("\U0001f4e2 INFORMATIVORAW")
    partes.append("Informaci\u00f3n cruda para gente cocida")
    partes.append("")
    partes.append("\U0001f517 Telegram: " + CANAL_LINK)
    partes.append("\U0001f4f1 WhatsApp: " + WHATSAPP_LINK)
    partes.append("")
    partes.append("\u2615 Apoy\u00e1 este proyecto:")
    partes.append("   Mercado Pago: MP_ALIAS_PLACEHOLDER")
    partes.append("   Mandanos el comprobante y activamos tu membres\u00eda")
    partes.append("")
    partes.append("Reproduzca esta informaci\u00f3n, comp\u00e1rtala, reenv\u00edela, "
                  "p\u00f3ngala a circular por todos los medios a su alcance.")
    partes.append("Nueve de cada diez est\u00e1n esperando este informativo.")
    partes.append("El terror se basa en la incomunicaci\u00f3n. Rompa el aislamiento.")

    return "\n".join(partes)


def formatear_texto_completo(data: dict) -> str:
    """Genera el texto completo del pasquin en formato WhatsApp nativo.
    Mismo formato visual que Telegram (🔹 titulo, secciones con emoji),
    pero con cierre adaptado a WhatsApp (sin link al canal)."""
    now = datetime.now()
    header = f"\U0001f4f0 INFORMATIVORAW \u2014 {_format_fecha(now)}"
    cadena = _generar_cadena(data)
    cadena_block = f"\U0001f4e2 CADENA: {cadena}" if cadena else ""

    items = []
    seen_sections: set[str] = set()
    sections = data.get("sections", {})
    claves = _claves_seccion(sections)

    for sec in SECTION_ORDER:
        sec_real = claves.get(sec, sec)
        if sec_real in seen_sections:
            continue
        seen_sections.add(sec_real)
        articulos = sections.get(sec_real, [])
        if not articulos:
            continue

        if sec == "DEPORTES" and not tiene_deportes_arg(articulos):
            continue

        items.append(("section", sec, sec_real, articulos))

    max_preview = 1100
    lines = []

    lines.append(header)
    if cadena_block:
        lines.append("")
        lines.append(cadena_block)
        lines.append("")

    for _type, sec, sec_real, articulos in items:
        emoji = SECTION_EMOJIS.get(sec, "\U0001f4f0")
        sec_line = f"{emoji} {sec_real}"
        lines.append("")
        lines.append(sec_line)
        lines.append("")

        for a in articulos:
            title = (a.get("title") or "").strip().upper()
            title = _truncar(title, 120)
            preview = (a.get("preview") or "").strip()
            is_note = a.get("_note", False)
            markers = _markers(a) if not is_note else ""

            # Mismo formato que Telegram: 🔹/📝 + titulo + markers + cluster
            prefix = "\U0001f4dd" if is_note else "\U0001f539"
            cluster_tag = ""
            if a.get("_merged") and a.get("_cluster_size", 1) > 1:
                sources = a.get("_cluster_sources", [])
                n = len(sources)
                if n <= 3:
                    cluster_tag = f" (+{', '.join(sources)})"
                else:
                    cluster_tag = f" (+{n} fuentes)"
            item_line = f"{prefix} {title}{markers}{cluster_tag}"
            lines.append(item_line)

            if preview and len(preview) > 20:
                cleaned = _limpiar_preview(preview)
                if cleaned:
                    lines.append(f"  {_truncar(cleaned, max_preview)}")

            lines.append("")

    return "\n".join(lines)


def _particionar_mensajes(texto: str, max_chars: int) -> list[str]:
    """Particiona el texto en mensajes de hasta max_chars caracteres,
    cortando unicamente en saltos de linea (nunca a mitad de una linea)."""
    partes: list[str] = []
    while len(texto) > max_chars:
        corte = texto.rfind("\n", 0, max_chars)
        if corte == -1:
            corte = max_chars
        else:
            corte = corte + 1
        partes.append(texto[:corte].rstrip("\n"))
        texto = texto[corte:].lstrip("\n")
    if texto.strip():
        partes.append(texto.strip())
    return partes


def main():
    data = json.load(sys.stdin)
    
    # Pasquin (solo noticias, sin fuentes)
    texto_pasquin = formatear_texto_completo(data)
    
    # Segundo mensaje: fuentes + cierre ANCLA
    segundo = _generar_segundo_mensaje_whatsapp(data)
    
    # Combinar: pasquin y segundo mensaje como bloques separados
    # Cada bloque se particiona individualmente
    todos_los_mensajes = []
    
    # Particionar pasquin
    mensajes_pasquin = _particionar_mensajes(texto_pasquin, WHATSAPP_MAX)
    todos_los_mensajes.extend(mensajes_pasquin)
    
    # Particionar segundo mensaje
    mensajes_segundo = _particionar_mensajes(segundo, WHATSAPP_MAX)
    todos_los_mensajes.extend(mensajes_segundo)
    
    total_chars = 0
    for i, msg in enumerate(todos_los_mensajes, 1):
        if len(todos_los_mensajes) > 1:
            sys.stdout.write(f"({i}/{len(todos_los_mensajes)})\n")
        sys.stdout.write(msg)
        sys.stdout.write("\n")
        total_chars += len(msg)
    
    sys.stderr.write(f"WhatsApp: {len(todos_los_mensajes)} mensaje(s), {total_chars} caracteres totales\n")
    for i, msg in enumerate(todos_los_mensajes, 1):
        sys.stderr.write(f"  ({i}/{len(todos_los_mensajes)}): {len(msg)} caracteres (max {WHATSAPP_MAX})\n")


if __name__ == "__main__":
    main()
