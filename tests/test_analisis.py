"""Tests para analisis.py — funciones de análisis de texto MEPT."""

import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "publisher"))

from analisis import (
    get_all_text,
    detect_topic,
    detect_orgs,
    detect_people,
    detect_numbers,
    detect_claims,
    extract_urls_from_text,
)


class TestGetAllText:
    def test_basic(self):
        """Concatena textos de tweets."""
        thread = [{"text": "hola"}, {"text": "mundo"}]
        assert get_all_text(thread) == "hola mundo"

    def test_with_ocr(self):
        """Incluye OCR si se pasa."""
        thread = [{"text": "tweet"}]
        ocr_map = {"img1": "texto ocr"}
        assert "texto ocr" in get_all_text(thread, ocr_map)

    def test_empty(self):
        """Hilo vacío."""
        assert get_all_text([]) == ""


class TestDetectTopic:
    def test_camelcase_org(self):
        """Detecta organización CamelCase como tema."""
        topic = detect_topic("CaleGroup anunció resultados")
        assert topic == "CaleGroup"

    def test_no_topic(self):
        """Sin nombres propuestos, string vacío."""
        topic = detect_topic("esto es un texto sin mayúsculas sostenidas")
        assert topic == ""


class TestDetectOrgs:
    def test_detects_camelcase(self):
        """Detecta organizaciones CamelCase."""
        orgs = detect_orgs("CaleGroup compite con OpenAI")
        assert "CaleGroup" in orgs or "OpenAI" in orgs

    def test_skips_common_words(self):
        """Salta palabras comunes como LinkedIn."""
        orgs = detect_orgs("LinkedIn y Twitter y Gmail")
        assert all(o not in orgs for o in ["LinkedIn", "Twitter", "Gmail"])


class TestDetectPeople:
    def test_with_title(self):
        """Detecta Nombre Apellido seguido de cargo."""
        people = detect_people("Juan Pérez, CEO de la empresa, anunció")
        assert len(people) > 0
        assert "Juan Pérez" in [p[0] for p in people]


class TestDetectNumbers:
    def test_amount_pattern(self):
        """Detecta montos en dólares."""
        nums = detect_numbers("Perdieron $1.2M en el trimestre")
        assert any("$1.2M" in n or "$1.2" in n for n in nums)


class TestDetectClaims:
    def test_trigger_words(self):
        """Detecta oraciones con palabras gatillo."""
        claims = detect_claims("La empresa anunció resultados. El jardinero cortó el pasto.")
        assert any("anunció" in c for c in claims)


class TestExtractUrlsFromText:
    def test_basic_url(self):
        """Extrae URL con dominio."""
        urls = extract_urls_from_text("Mirá https://ejemplo.com/nota")
        assert ("ejemplo.com", "https://ejemplo.com/nota") in urls

    def test_skips_punctuation(self):
        """Saca puntuación final de la URL."""
        urls = extract_urls_from_text("Link: https://ejemplo.com/nota.")
        assert any("ejemplo.com" in u for u, _ in urls)
        assert all(not u.endswith(".") for _, u in urls)

    def test_normalizes_x(self):
        """x.com se marca como X/Twitter."""
        urls = extract_urls_from_text("https://x.com/user/status/123")
        assert ("X/Twitter", "https://x.com/user/status/123") in urls
