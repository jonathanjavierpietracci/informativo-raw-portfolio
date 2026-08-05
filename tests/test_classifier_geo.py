"""Tests para classifier/geo.py — clasificación geográfica."""

import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from classifier.geo import classify_geo


def test_geo_localidad_moron():
    """Reconoce 'Morón' en el título como localidad/partido."""
    result = classify_geo("Obras en Morón", "", "UNMEDIO")
    assert result["nivel"] in ("localidad", "partido")
    assert result.get("partido") == "Morón"
    assert result.get("provincia") == "Buenos Aires"

def test_geo_partido_merlo():
    """Reconoce 'Merlo' como partido."""
    result = classify_geo("Noticias de Merlo", "", "OESTENOTI")
    assert result.get("partido") == "Merlo"

def test_geo_provincia_cordoba():
    """Reconoce 'Córdoba' como provincia."""
    result = classify_geo("Incendios en Córdoba", "", "CLARIN")
    assert result.get("provincia") == "Córdoba"
    assert result.get("iso_provincia") == "AR-X"

def test_geo_fallback_source():
    """Cae al geo por fuente cuando no hay coincidencia en texto."""
    result = classify_geo("Alguna noticia", "", "UNMEDIO")
    assert result.get("partido") == "Morón"
    assert result.get("nivel") == "partido"

def test_geo_mundo():
    """Sin menciones argentinas, fuente NA → nivel pais."""
    result = classify_geo("International news", "", "AP")
    assert result["nivel"] == "mundo"

def test_geo_provincia_mendoza():
    """Provincias de una sola palabra matchean correctamente."""
    result = classify_geo("Vitivinicultura en Mendoza", "", "NA")
    assert result.get("provincia") == "Mendoza"
    assert result.get("iso_provincia") == "AR-M"
