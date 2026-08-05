"""Tests para classifier/topic.py — clasificación temática IPTC."""

import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from classifier.topic import classify_topic, get_all_categories


def test_politica():
    result = classify_topic("El presidente anunció un nuevo decreto", "")
    assert result["categoria"] == "Política / Geopolítica"
    assert "presidente" in result["tags"]

def test_economia():
    result = classify_topic("La inflación de mayo fue del 3%", "")
    assert result["categoria"] == "Economía y Negocios"

def test_sociedad():
    result = classify_topic("Marcha de docentes en Plaza de Mayo", "")
    assert result["categoria"] == "Sociedad"

def test_deportes():
    result = classify_topic("Boca le ganó a River el superclásico", "")
    assert result["categoria"] == "Deportes"

def test_seguridad():
    result = classify_topic("Un juez procesó a la banda de narcotraficantes", "")
    assert result["categoria"] == "Seguridad y Judiciales"

def test_salud():
    result = classify_topic("Nuevo tratamiento contra el cáncer", "")
    assert result["categoria"] == "Salud"

def test_ambiente():
    result = classify_topic("Contaminación en el Riachuelo", "")
    assert result["categoria"] == "Ambiente"

def test_ciencia():
    result = classify_topic("La NASA descubrió un nuevo exoplaneta", "")
    assert result["categoria"] == "Ciencia y Tecnología"

def test_cultura():
    result = classify_topic("Película argentina ganó el Oscar", "")
    assert result["categoria"] in ("Cultura y Espectáculos", "General")

def test_guerra():
    result = classify_topic("Guerra en Ucrania: bombardeos en Kiev", "")
    assert result["categoria"] == "Conflictos y Guerra"

def test_interes_humano():
    result = classify_topic("La historia de superación de un joven", "")
    assert result["categoria"] == "Interés Humano"

def test_general_fallback():
    result = classify_topic("Noticias de última hora", "")
    assert result["categoria"] == "General"

def test_get_all_categories():
    cats = get_all_categories()
    assert len(cats) > 5
    assert any(c["iptc"] == "medtop:11000000" for c in cats)
    assert any(c["iptc"] == "medtop:15000000" for c in cats)
