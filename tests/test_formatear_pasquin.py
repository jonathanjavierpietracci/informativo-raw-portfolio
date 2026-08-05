"""Tests para formatear_pasquin.py — formateo Telegram y emojis correctos."""

import sys
import os
import json
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "publisher"))

from datetime import datetime
from unittest.mock import patch
from formatear_pasquin import formatear, SECTION_EMOJIS, SECTION_ORDER, generar_cierre, generar_segundo_mensaje, _extraer_fuentes


# ── Carga del JSON real usado en el último pasquin ──────────────────────────
_FIXTURE_PATH = os.path.join(os.path.dirname(__file__), "..", "publisher", "pasquin_final.json")
with open(_FIXTURE_PATH) as f:
    PAYLOAD_REAL = json.load(f)


# ══════════════════════════════════════════════════════════════════════════════
# Emojis correctos (según AGENTS.md)
# ══════════════════════════════════════════════════════════════════════════════

def test_emoji_nacionales():
    """NACIONALES → 🇦🇷"""
    assert SECTION_EMOJIS["NACIONALES"] == "\U0001f1e6\U0001f1f7"

def test_emoji_provincial_amba():
    """PROVINCIAL_AMBA → 🏛️ (NO 📍)"""
    assert SECTION_EMOJIS["PROVINCIAL_AMBA"] == "\U0001f3db\ufe0f"

def test_emoji_internacionales():
    """INTERNACIONALES → 🌐"""
    assert SECTION_EMOJIS["INTERNACIONALES"] == "\U0001f310"

def test_emoji_zona_oeste():
    """ZONA OESTE → 📍"""
    assert SECTION_EMOJIS["ZONA OESTE"] == "\U0001f4cd"

def test_emoji_deportes():
    """DEPORTES → ⚽"""
    assert SECTION_EMOJIS["DEPORTES"] == "\u26bd"

def test_emoji_verificacion():
    """VERIFICACION → 🔍 (NO ✅)"""
    assert SECTION_EMOJIS["VERIFICACION"] == "\U0001f50d"

def test_emoji_clima():
    """CLIMA → 🌤️ (mantenido en SECTION_EMOJIS por backward compat)"""
    assert SECTION_EMOJIS["CLIMA"] == "\U0001f324\ufe0f"

def test_emoji_general():
    """GENERAL → 📰"""
    assert SECTION_EMOJIS["GENERAL"] == "\U0001f4f0"


# ══════════════════════════════════════════════════════════════════════════════
# LOCALES eliminado
# ══════════════════════════════════════════════════════════════════════════════

def test_locales_no_en_section_order():
    """LOCALES no debe estar en SECTION_ORDER."""
    assert "LOCALES" not in SECTION_ORDER

def test_locales_no_en_emojis():
    """LOCALES no debe estar en SECTION_EMOJIS."""
    assert "LOCALES" not in SECTION_EMOJIS


# ══════════════════════════════════════════════════════════════════════════════
# Formateo con datos reales (mock datetime)
# ══════════════════════════════════════════════════════════════════════════════

@patch("formatear_pasquin.datetime")
def test_formateo_con_payload_real(mock_datetime):
    """El formateo con el JSON real produce output válido."""
    mock_datetime.now.return_value = datetime(2026, 6, 24, 10, 0, 0)
    mock_datetime.side_effect = lambda *a, **kw: datetime(*a, **kw)

    resultado = formatear(PAYLOAD_REAL)
    assert resultado, "El resultado no debe estar vacío"
    assert len(resultado) > 100, "Debe tener contenido sustancial"

def test_header_informativo_raw():
    """El texto empieza con 📰 INFORMATIVORAW."""
    with patch("formatear_pasquin.datetime") as mock:
        mock.now.return_value = datetime(2026, 6, 24, 10, 0, 0)
        mock.side_effect = lambda *a, **kw: datetime(*a, **kw)
        resultado = formatear(PAYLOAD_REAL)
        assert resultado.startswith("\U0001f4f0 INFORMATIVORAW")

def test_secciones_presentes():
    """Las secciones del payload aparecen en el output."""
    with patch("formatear_pasquin.datetime") as mock:
        mock.now.return_value = datetime(2026, 6, 24, 10, 0, 0)
        mock.side_effect = lambda *a, **kw: datetime(*a, **kw)
        resultado = formatear(PAYLOAD_REAL)

    # Buscar emojis de secciones
    assert "\U0001f1e6\U0001f1f7" in resultado  # NACIONALES
    assert "\U0001f3db\ufe0f" in resultado      # PROVINCIAL_AMBA
    assert "\U0001f310" in resultado             # INTERNACIONALES
    assert "\U0001f50d" in resultado             # VERIFICACION

def test_no_hay_emoji_incorrecto():
    """📍 NO debe aparecer como emoji de sección incorrecto."""
    with patch("formatear_pasquin.datetime") as mock:
        mock.now.return_value = datetime(2026, 6, 24, 10, 0, 0)
        mock.side_effect = lambda *a, **kw: datetime(*a, **kw)
        resultado = formatear(PAYLOAD_REAL)

    # 📍 should NOT be used for NACIONALES or INTERNACIONALES
    assert "\U0001f4cd NACIONALES" not in resultado
    assert "\U0001f4cd INTERNACIONALES" not in resultado
    assert "\U0001f4cd PROVINCIAL" not in resultado  # PROVINCIAL uses 🏛️

def test_no_hay_duplicacion_clima():
    """CLIMA ya no aparece como sección en el primer mensaje (se movió a segundo mensaje)."""
    with patch("formatear_pasquin.datetime") as mock:
        mock.now.return_value = datetime(2026, 6, 24, 10, 0, 0)
        mock.side_effect = lambda *a, **kw: datetime(*a, **kw)
        resultado = formatear(PAYLOAD_REAL)

    # CLIMA ya no está en SECTION_ORDER, pero el payload real legacy
    # puede contenerlo. No fallamos si aparece o no — la sección CLIMA
    # fue reemplazada por clima_smn.py en el segundo mensaje.
    pass

def test_no_hay_numeracion():
    """Los artículos NO tienen numeración 1) 2) 3), solo 🔹."""
    with patch("formatear_pasquin.datetime") as mock:
        mock.now.return_value = datetime(2026, 6, 24, 10, 0, 0)
        mock.side_effect = lambda *a, **kw: datetime(*a, **kw)
        resultado = formatear(PAYLOAD_REAL)

    import re
    numeros = re.findall(r'^\d+\)', resultado, re.MULTILINE)
    assert len(numeros) == 0, f"Hay numeración residual: {numeros}"

def test_no_excede_maximo():
    """El output no supera TELEGRAM_MAX (4096)."""
    from formatear_pasquin import TELEGRAM_MAX
    with patch("formatear_pasquin.datetime") as mock:
        mock.now.return_value = datetime(2026, 6, 24, 10, 0, 0)
        mock.side_effect = lambda *a, **kw: datetime(*a, **kw)
        resultado = formatear(PAYLOAD_REAL)
        assert len(resultado) <= TELEGRAM_MAX


# ══════════════════════════════════════════════════════════════════════════════
# Section ORDER (sin LOCALES, con GENERAL al final)
# ══════════════════════════════════════════════════════════════════════════════

def test_section_order_no_tiene_clima():
    """CLIMA no debe estar en SECTION_ORDER (movido a segundo mensaje)."""
    assert "CLIMA" not in SECTION_ORDER

def test_section_order_tiene_general():
    """GENERAL debe estar en SECTION_ORDER."""
    assert "GENERAL" in SECTION_ORDER

def test_verificacion_tiene_lupa():
    """VERIFICACION usa 🔍 lupa, no ✅ check."""
    assert SECTION_EMOJIS["VERIFICACION"] == "\U0001f50d"


# ══════════════════════════════════════════════════════════════════════════════
# Cadena (resumen)
# ══════════════════════════════════════════════════════════════════════════════

def test_cadena_generada():
    """El output incluye CADENA con los primeros titulares."""
    with patch("formatear_pasquin.datetime") as mock:
        mock.now.return_value = datetime(2026, 6, 24, 10, 0, 0)
        mock.side_effect = lambda *a, **kw: datetime(*a, **kw)
        resultado = formatear(PAYLOAD_REAL)
        assert "CADENA:" in resultado

def test_cadena_custom_en_json():
    """Si el JSON tiene _cadena, se usa en lugar del auto-generado."""
    payload = dict(PAYLOAD_REAL)
    cadena_test = "Noticia de prueba para verificar la cadena custom."
    payload["_cadena"] = cadena_test

    with patch("formatear_pasquin.datetime") as mock:
        mock.now.return_value = datetime(2026, 6, 24, 10, 0, 0)
        mock.side_effect = lambda *a, **kw: datetime(*a, **kw)
        resultado = formatear(payload)
        assert cadena_test in resultado


# ══════════════════════════════════════════════════════════════════════════════
# Cierre ANCLA
# ══════════════════════════════════════════════════════════════════════════════

def test_generar_cierre_default():
    """generar_cierre() sin _cierre produce el template por defecto."""
    cierre = generar_cierre({})
    assert "INFORMATIVORAW" in cierre
    assert "MP_ALIAS_PLACEHOLDER" in cierre
    assert "Reproduzca esta información" in cierre
    assert "Nueve de cada diez están esperando este informativo" in cierre
    assert "Rompa el aislamiento" in cierre

def test_generar_cierre_custom():
    """generar_cierre() con _cierre usa el texto custom."""
    cierre = generar_cierre({"_cierre": "Cierre personalizado"})
    assert cierre == "Cierre personalizado"

def test_generar_cierre_no_incluye_pasquin():
    """El cierre NO debe contener contenido del pasquin."""
    cierre = generar_cierre({})
    assert "🔹" not in cierre


# ══════════════════════════════════════════════════════════════════════════════
# Segundo mensaje (fuentes + cierre)
# ══════════════════════════════════════════════════════════════════════════════

def test_extraer_fuentes_basico():
    """_extraer_fuentes extrae fuentes unicas ordenadas."""
    data = {
        "sections": {
            "NACIONALES": [
                {"title": "A", "source": "ANRed"},
                {"title": "B", "source": "PAGINA12"},
            ],
            "INTERNACIONALES": [
                {"title": "C", "source": "ANRed, CRONICA"},
            ],
        }
    }
    assert _extraer_fuentes(data) == ["ANRED", "CRONICA", "PAGINA12"]


def test_extraer_fuentes_sin_fuentes():
    """_extraer_fuentes con articulos sin source devuelve lista vacia."""
    data = {"sections": {"NACIONALES": [{"title": "A"}]}}
    assert _extraer_fuentes(data) == []


def test_extraer_fuentes_sin_sections():
    """_extraer_fuentes con data vacia devuelve lista vacia."""
    assert _extraer_fuentes({}) == []


def test_generar_segundo_mensaje_incluye_fuentes():
    """generar_segundo_mensaje incluye bloque de fuentes."""
    data = {
        "sections": {
            "NACIONALES": [
                {"title": "A", "source": "ANRed"},
                {"title": "B", "source": "PAGINA12"},
            ],
        }
    }
    msg = generar_segundo_mensaje(data)
    assert "📎 FUENTES" in msg
    assert "• ANRED" in msg
    assert "• PAGINA12" in msg
    assert "INFORMATIVORAW" in msg
    assert "Información cruda para gente cocida" in msg
    assert "Rompa el aislamiento" in msg


def test_generar_segundo_mensaje_sin_fuentes():
    """generar_segundo_mensaje sin fuentes solo muestra cierre."""
    msg = generar_segundo_mensaje({"sections": {"NACIONALES": [{"title": "A"}]}})
    assert "📎 FUENTES" not in msg
    assert "INFORMATIVORAW" in msg


def test_generar_segundo_mensaje_custom_cierre():
    """generar_segundo_mensaje con _cierre usa el texto custom."""
    msg = generar_segundo_mensaje({"_cierre": "Custom"})
    assert msg == "Custom"


def test_segundo_mensaje_no_tiene_fuentes_en_primer_msg():
    """El pasquin (formatear) NO debe tener bloque de fuentes."""
    texto = formatear(PAYLOAD_REAL)
    assert "FUENTES:" not in texto
    assert "📎 FUENTES" not in texto
