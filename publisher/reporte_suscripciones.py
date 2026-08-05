#!/usr/bin/env python3
"""Reporte semanal de suscripciones para InformativoRaw.

Uso:
    python publisher/reporte_suscripciones.py         # stdout
    python publisher/reporte_suscripciones.py --json  # JSON a stdout

Propósito: script invocable desde cron para generar un resumen del estado
de las suscripciones (activos, rechazados, pendientes, recaudación total,
nuevos registros de la semana). Pensado para luego pipear a Telegram o
a un dashboard simple.
"""

import argparse
import json
import os
import sqlite3
import sys
from datetime import datetime, timedelta

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "..", "noticias.db")


def conectar():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def reporte(conn) -> dict:
    """Genera un dict con todas las métricas de suscripciones."""
    hoy = datetime.now()
    semana_pasada = hoy - timedelta(days=7)
    mes_pasado = hoy - timedelta(days=30)

    # Totales por estado
    cur = conn.execute(
        "SELECT estado, COUNT(*) AS cnt, COALESCE(SUM(monto), 0) AS total_monto "
        "FROM suscriptores GROUP BY estado"
    )
    por_estado = {row["estado"]: {"count": row["cnt"], "total_monto": row["total_monto"]} for row in cur.fetchall()}

    # Totales generales
    cur = conn.execute("SELECT COUNT(*) AS total, COALESCE(SUM(monto), 0) AS total_monto FROM suscriptores WHERE estado='activo'")
    activo_total = dict(cur.fetchone())

    cur = conn.execute("SELECT COUNT(*) FROM suscriptores")
    total_general = cur.fetchone()[0]

    # Nuevos registros (últimos 7 y 30 días)
    cur = conn.execute(
        "SELECT COUNT(*) FROM suscriptores WHERE created_at >= ?",
        (semana_pasada.isoformat(),),
    )
    nuevos_semana = cur.fetchone()[0]

    cur = conn.execute(
        "SELECT COUNT(*) FROM suscriptores WHERE created_at >= ?",
        (mes_pasado.isoformat(),),
    )
    nuevos_mes = cur.fetchone()[0]

    # Recaudación histórica (incluye montos de rechazados que sí se depositaron)
    cur = conn.execute("SELECT COALESCE(SUM(monto), 0) FROM suscriptores")
    recaudacion_historica = cur.fetchone()[0]

    # Últimos 5 registros
    cur = conn.execute(
        """SELECT id, telegram_username, mail, estado, monto, created_at
           FROM suscriptores ORDER BY id DESC LIMIT 5"""
    )
    ultimos = [
        {
            "id": r["id"],
            "username": r["telegram_username"],
            "mail": r["mail"],
            "estado": r["estado"],
            "monto": r["monto"],
            "fecha": r["created_at"],
        }
        for r in cur.fetchall()
    ]

    # Desglose por tier (según monto entre activos)
    cur = conn.execute(
        "SELECT monto, COUNT(*) AS cnt FROM suscriptores WHERE estado='activo' AND monto IS NOT NULL GROUP BY monto ORDER BY monto"
    )
    tiers = {row["monto"]: row["cnt"] for row in cur.fetchall()}

    return {
        "generado": hoy.isoformat(),
        "total_suscriptores": total_general,
        "activos": {
            "count": por_estado.get("activo", {}).get("count", 0),
            "total_monto": por_estado.get("activo", {}).get("total_monto", 0),
        },
        "pendientes": por_estado.get("pendiente_activacion", {}).get("count", 0),
        "rechazados": por_estado.get("rechazado", {}).get("count", 0),
        "recaudacion_historica": recaudacion_historica,
        "nuevos_semana": nuevos_semana,
        "nuevos_mes": nuevos_mes,
        "desglose_tiers": tiers,
        "ultimos_registros": ultimos,
    }


def formato_texto(data: dict) -> str:
    """Formatea el reporte como texto legible para Telegram/consola."""
    lines = [
        "📊 **Reporte de Suscripciones**",
        f"  Generado: {data['generado'][:10]}",
        "",
        "**Resumen**",
        f"  Total registros: {data['total_suscriptores']}",
        f"  ✅ Activos: {data['activos']['count']} (${data['activos']['total_monto']:,})",
        f"  ⏳ Pendientes: {data['pendientes']}",
        f"  ❌ Rechazados: {data['rechazados']}",
        f"  💰 Total ingresos (activos): ${data['activos']['total_monto']:,}",
        f"  📦 Histórico (con rechazados): ${data['recaudacion_historica']:,}",
        "",
        "**Nuevos registros**",
        f"  Última semana: {data['nuevos_semana']}",
        f"  Último mes: {data['nuevos_mes']}",
    ]

    if data["desglose_tiers"]:
        lines.extend([
            "",
            "**Desglose por monto (activos)**",
        ])
        for monto, cnt in sorted(data["desglose_tiers"].items()):
            lines.append(f"  ${monto}: {cnt} suscriptor(es)")

    if data["ultimos_registros"]:
        lines.extend([
            "",
            "**Últimos registros**",
        ])
        for r in data["ultimos_registros"]:
            username = r["username"] or f"id {r['id']}"
            emoji = {"activo": "✅", "pendiente_activacion": "⏳", "rechazado": "❌"}.get(r["estado"], "❓")
            monto_str = f" ${r['monto']}" if r["monto"] else ""
            fecha = r["fecha"][:10] if r["fecha"] else "?"
            lines.append(f"  {emoji} {username} — {r['mail']}{monto_str} ({fecha})")

    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description="Reporte de suscripciones")
    parser.add_argument("--json", action="store_true", help="Salida en JSON en vez de texto")
    args = parser.parse_args()

    conn = conectar()
    data = reporte(conn)
    conn.close()

    if args.json:
        print(json.dumps(data, indent=2, ensure_ascii=False))
    else:
        print(formato_texto(data))


if __name__ == "__main__":
    main()
