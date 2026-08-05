"""Tests para reporte_suscripciones.py."""

import json
import sqlite3
import tempfile

import pytest

from publisher.reporte_suscripciones import conectar, reporte, formato_texto


@pytest.fixture
def db_empty():
    """Crea una BD temporal vacía con el schema de suscriptores."""
    tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
    conn = sqlite3.connect(tmp.name)
    conn.execute("""CREATE TABLE suscriptores (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        telegram_user_id INTEGER NOT NULL,
        telegram_username TEXT,
        mail TEXT NOT NULL,
        comprobante_path TEXT,
        estado TEXT DEFAULT 'pendiente_activacion',
        created_at TEXT DEFAULT (datetime('now')),
        activado_at TEXT,
        monto INTEGER,
        esperando_confirmacion INTEGER DEFAULT 0
    )""")
    conn.commit()
    conn.close()
    yield tmp.name
    import os
    os.unlink(tmp.name)


@pytest.fixture
def db_con_varios(db_empty):
    """Misma BD con 6 suscriptores de ejemplo."""
    conn = sqlite3.connect(db_empty)
    datos = [
        # (user_id, username, mail, estado, monto)
        (111, "@user1", "a@b.com", "activo", 2600),
        (222, "@user2", "c@d.com", "activo", 2600),
        (333, "@user3", "e@f.com", "activo", 1),
        (444, "@user4", "g@h.com", "pendiente_activacion", 1500),
        (555, "@user5", "i@j.com", "rechazado", 100),
        (666, "@user6", "k@l.com", "rechazado", 50),
    ]
    for uid, uname, mail, estado, monto in datos:
        conn.execute(
            """INSERT INTO suscriptores
               (telegram_user_id, telegram_username, mail, estado, monto)
               VALUES (?, ?, ?, ?, ?)""",
            (uid, uname, mail, estado, monto),
        )
    conn.commit()
    conn.close()
    return db_empty


# ── Tests ────────────────────────────────────────────────────────────────────


class TestReporte:
    def test_vacio(self, db_empty, monkeypatch):
        monkeypatch.setattr("publisher.reporte_suscripciones.DB_PATH", db_empty)
        conn = conectar()
        data = reporte(conn)
        conn.close()
        assert data["total_suscriptores"] == 0
        assert data["activos"]["count"] == 0
        assert data["activos"]["total_monto"] == 0
        assert data["pendientes"] == 0
        assert data["rechazados"] == 0
        assert data["recaudacion_historica"] == 0
        assert data["nuevos_semana"] == 0
        assert data["nuevos_mes"] == 0
        assert data["desglose_tiers"] == {}
        assert data["ultimos_registros"] == []
        assert "generado" in data

    def test_con_varios(self, db_con_varios, monkeypatch):
        monkeypatch.setattr("publisher.reporte_suscripciones.DB_PATH", db_con_varios)
        conn = conectar()
        data = reporte(conn)
        conn.close()
        assert data["total_suscriptores"] == 6
        assert data["activos"]["count"] == 3
        assert data["activos"]["total_monto"] == 5201  # 2600+2600+1
        assert data["pendientes"] == 1
        assert data["rechazados"] == 2
        assert data["recaudacion_historica"] == 6851  # 5201+1500+100+50
        assert data["desglose_tiers"] == {1: 1, 2600: 2}
        assert len(data["ultimos_registros"]) == 5  # LIMIT 5
        assert data["ultimos_registros"][0]["id"] == 6

    def test_activos_sin_monto(self, db_empty, monkeypatch):
        """Activo con monto NULL no se suma pero cuenta."""
        monkeypatch.setattr("publisher.reporte_suscripciones.DB_PATH", db_empty)
        conn = conectar()
        conn.execute(
            """INSERT INTO suscriptores
               (telegram_user_id, telegram_username, mail, estado, monto)
               VALUES (777, '@no-monto', 'x@y.com', 'activo', NULL)"""
        )
        conn.commit()
        data = reporte(conn)
        conn.close()
        assert data["activos"]["count"] == 1
        assert data["activos"]["total_monto"] == 0


class TestFormatoTexto:
    def test_contiene_totales(self, db_con_varios, monkeypatch):
        monkeypatch.setattr("publisher.reporte_suscripciones.DB_PATH", db_con_varios)
        conn = conectar()
        data = reporte(conn)
        conn.close()
        texto = formato_texto(data)
        assert "Total registros: 6" in texto
        assert "Activos: 3" in texto
        assert "Pendientes: 1" in texto
        assert "Rechazados: 2" in texto
        assert "$5,201" in texto
        assert "@user2" in texto  # user1 no está por LIMIT 5
        assert "@user5" in texto
        assert "$2600: 2" in texto

    def test_vacio(self, db_empty, monkeypatch):
        monkeypatch.setattr("publisher.reporte_suscripciones.DB_PATH", db_empty)
        conn = conectar()
        data = reporte(conn)
        conn.close()
        texto = formato_texto(data)
        assert "Total registros: 0" in texto
        assert "Activos: 0" in texto


class TestConectar:
    def test_conectar_devuelve_conn(self, monkeypatch):
        monkeypatch.setattr("publisher.reporte_suscripciones.DB_PATH", ":memory:")
        conn = conectar()
        assert isinstance(conn, sqlite3.Connection)
        conn.close()
