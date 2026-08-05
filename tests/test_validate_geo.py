"""Tests para validate_geo.py — validación geográfica y desambiguación."""

import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from validate_geo import (
    normalize_name,
    validate_provincia,
    validate_partido,
    validate_localidad,
    disambiguate,
    validate_geo_classification,
    suggest_fix,
)


# ══════════════════════════════════════════════════════════════════════════════
# normalize_name
# ══════════════════════════════════════════════════════════════════════════════

def test_normalize_name_simple():
    assert normalize_name("Buenos Aires") == "buenos aires"

def test_normalize_name_accents():
    assert normalize_name("Córdoba") == "cordoba"
    assert normalize_name("Misión") == "mision"
    assert normalize_name("Pérez") == "perez"

def test_normalize_name_case():
    assert normalize_name("CABA") == "caba"


# ══════════════════════════════════════════════════════════════════════════════
# validate_provincia
# ══════════════════════════════════════════════════════════════════════════════

def test_validate_provincia_conocida():
    assert validate_provincia("Buenos Aires") == "AR-B"
    assert validate_provincia("Córdoba") == "AR-X"
    assert validate_provincia("Mendoza") == "AR-M"

def test_validate_provincia_variantes():
    assert validate_provincia("caba") == "AR-C"
    assert validate_provincia("Ciudad Autonoma de Buenos Aires") == "AR-C"

def test_validate_provincia_desconocida():
    assert validate_provincia("Narnia") is None
    assert validate_provincia("") is None


# ══════════════════════════════════════════════════════════════════════════════
# validate_partido
# ══════════════════════════════════════════════════════════════════════════════

def test_validate_partido_conocido():
    assert validate_partido("Morón") == "Morón"
    assert validate_partido("La Matanza") == "La Matanza"
    assert validate_partido("Merlo") == "Merlo"

def test_validate_partido_case_insensitive():
    result = validate_partido("moron")
    assert result is not None
    assert "Morón" in result or "Moron" in result

def test_validate_partido_desconocido():
    assert validate_partido("NuncaExistió") is None

def test_validate_partido_todos_iso():
    """Todos los partidos en el vocabulario deben tener su variante ISO."""
    partidos_importantes = ["Morón", "La Matanza", "Merlo", "Moreno", "Hurlingham"]
    for p in partidos_importantes:
        assert validate_partido(p) is not None, f"Partido {p} no validado"


# ══════════════════════════════════════════════════════════════════════════════
# validate_localidad
# ══════════════════════════════════════════════════════════════════════════════

def test_validate_localidad_conocida():
    assert validate_localidad("Castelar") == "Castelar"
    assert validate_localidad("Haedo") == "Haedo"
    assert validate_localidad("Ramos Mejía") == "Ramos Mejía"

def test_validate_localidad_desconocida():
    assert validate_localidad("Esperanza") is None

def test_validate_localidad_variante():
    assert validate_localidad("castelar") is not None


# ══════════════════════════════════════════════════════════════════════════════
# disambiguate
# ══════════════════════════════════════════════════════════════════════════════

def test_disambiguate_san_martin_default():
    """Sin contexto, San Martin → General San Martin, GBA."""
    result = disambiguate("San Martin")
    assert "General San Martin" in result["resolved"]
    assert result["confidence"] >= 0.5

def test_disambiguate_san_martin_mendoza():
    result = disambiguate("San Martin", context="Mendoza vino")
    assert "Mendoza" in result["resolved"]
    assert result["confidence"] > 0.8

def test_disambiguate_san_martin_corrientes():
    result = disambiguate("San Martin", context="Corrientes")
    assert "Corrientes" in result["resolved"]

def test_disambiguate_cordoba_default():
    """Sin contexto, Cordoba → provincia."""
    result = disambiguate("Cordoba")
    assert "provincia" in result["resolved"]

def test_disambiguate_cordoba_capital():
    result = disambiguate("Cordoba", context="ciudad de Cordoba capital")
    assert "Capital" in result["resolved"]
    assert result["confidence"] > 0.8

def test_disambiguate_moron():
    result = disambiguate("Moron")
    assert "partido" in result["resolved"]

def test_disambiguate_unknown():
    result = disambiguate("Narnia")
    assert result["resolved"] == "Narnia"
    assert result["confidence"] == 1.0


# ══════════════════════════════════════════════════════════════════════════════
# validate_geo_classification
# ══════════════════════════════════════════════════════════════════════════════

def test_validate_geo_classification_valida():
    cls = {"nivel": "partido", "pais": "AR", "provincia": "Buenos Aires",
           "partido": "Morón", "localidad": "Castelar"}
    errores = validate_geo_classification(cls)
    assert errores == []

def test_validate_geo_classification_provincia_invalida():
    cls = {"nivel": "provincia", "pais": "AR", "provincia": "Narnia"}
    errores = validate_geo_classification(cls)
    assert any("Provincia desconocida" in e for e in errores)

def test_validate_geo_classification_partido_invalido():
    cls = {"nivel": "partido", "pais": "AR", "provincia": "Buenos Aires",
           "partido": "NuncaExistio"}
    errores = validate_geo_classification(cls)
    assert any("Partido desconocido" in e for e in errores)

def test_validate_geo_classification_localidad_invalida():
    cls = {"nivel": "localidad", "pais": "AR", "provincia": "Buenos Aires",
           "partido": "Morón", "localidad": "FakeLandia"}
    errores = validate_geo_classification(cls)
    # Localidad no reconocida en ZO es warning, no error fatal
    assert any("Localidad no reconocida" in e for e in errores)

def test_validate_geo_classification_mundo():
    """Clasificacion mundial no requiere validacion argentina."""
    cls = {"nivel": "mundo", "pais": ""}
    errores = validate_geo_classification(cls)
    assert errores == []


# ══════════════════════════════════════════════════════════════════════════════
# suggest_fix
# ══════════════════════════════════════════════════════════════════════════════

def test_suggest_fix_la_matansa():
    assert suggest_fix("la matansa") == "La Matanza"

def test_suggest_fix_cap_fed():
    assert suggest_fix("cap fed") == "CABA"

def test_suggest_fix_bs_as():
    assert suggest_fix("bs as") == "Buenos Aires"

def test_suggest_fix_amba():
    assert suggest_fix("amba") == "Buenos Aires (AMBA)"

def test_suggest_fix_unknown():
    assert suggest_fix("Ciudad Valida") is None
