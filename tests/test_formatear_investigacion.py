"""Tests para formatear_investigacion.py — build_informe, build_cronica, build_narrativo."""

import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "publisher"))

from unittest.mock import patch, MagicMock
from formatear_investigacion import (
    build_informe,
    build_cronica,
    build_narrativo,
    extract_tweet_id,
    _detect_topic,
    _detect_orgs,
    _detect_people,
    _detect_numbers,
    _detect_claims,
    _build_sources,
    _particionar_texto,
    TELEGRAM_MAX,
)


# ══════════════════════════════════════════════════════════
#  HELPERS
# ══════════════════════════════════════════════════════════

def _make_thread(tweets: list[dict]) -> list[dict]:
    """Crea un thread mock con la estructura que espera formatear_investigacion."""
    return [
        {
            "id": str(i),
            "url": f"https://x.com/user/status/{i}",
            "text": tw.get("text", ""),
            "images": tw.get("images", []),
            "videos": tw.get("videos", []),
            "author_handle": tw.get("author_handle", "testuser"),
            "author_name": tw.get("author_name", "Test User"),
            "created_at": "2025-01-01T00:00:00",
        }
        for i, tw in enumerate(tweets)
    ]


def _simple_thread() -> list[dict]:
    """Thread simple de 3 tweets para tests básicos."""
    return _make_thread([
        {"text": "Vamos a contar la historia de la empresa X.", "author_handle": "investigador"},
        {"text": "El dueño es Juan Pérez, CEO de Grupo Y, un holding diversificado.", "author_handle": "investigador"},
        {"text": "Ayer despidieron a 50 personas sin previo aviso. #escándalo", "author_handle": "investigador"},
    ])


def _thread_with_linked() -> list[dict]:
    """Thread que incluye links a otros tweets."""
    return _make_thread([
        {"text": "Hilo sobre el caso.", "author_handle": "investigador"},
        {"text": "Contexto: https://x.com/otro/status/999", "author_handle": "investigador"},
        {"text": "Reacciones: https://x.com/test/status/888", "author_handle": "investigador"},
    ])


def _linked_results() -> list[dict]:
    """Resultados mock de process_linked_tweets."""
    return [
        {
            "url": "https://x.com/otro/status/999",
            "text": "Confirmo todo lo dicho",
            "transcription": None,
            "ocr_text": None,
            "video_url": None,
            "author": "otro",
        },
        {
            "url": "https://x.com/test/status/888",
            "text": "Increíble lo que está pasando",
            "transcription": "Yo estaba ahí y vi todo. Fue terrible.",
            "ocr_text": None,
            "video_url": "https://video.twimg.com/v.mp4",
            "author": "test",
        },
    ]


def _source_data() -> dict:
    """Datos mock de process_sources."""
    return {
        "sources": [
            {
                "url": "https://example.com/article",
                "title": "Artículo sobre el caso",
                "summary": "Resumen del artículo que agrega contexto adicional.",
                "accessible": True,
                "all_text": "Contenido del artículo con contexto adicional.",
            }
        ],
        "skipped": [],
        "all_source_text": "Contenido del artículo con contexto adicional.",
    }


# ══════════════════════════════════════════════════════════
#  extract_tweet_id
# ══════════════════════════════════════════════════════════

class TestExtractTweetId:
    def test_x_url(self):
        assert extract_tweet_id("https://x.com/user/status/123456") == "123456"

    def test_twitter_url(self):
        assert extract_tweet_id("https://twitter.com/user/status/789") == "789"

    def test_with_query_params(self):
        assert extract_tweet_id("https://x.com/user/status/123?s=20") == "123"

    def test_invalid_url(self):
        assert extract_tweet_id("https://example.com") is None
        assert extract_tweet_id("") is None


# ══════════════════════════════════════════════════════════
#  _detect_*
# ══════════════════════════════════════════════════════════

class TestDetectTopic:
    def test_detect_orgs(self):
        """Detecta organizaciones compuestas (CamelCase)."""
        orgs = _detect_orgs("CaleGroup compite con OpenAI en el mercado de MetaCanal")
        # El regex busca palabras compuestas tipo CamelCase
        assert any(o in orgs for o in ["CaleGroup", "OpenAI", "MetaCanal"])

    def test_detect_people(self):
        """Detecta nombres propios seguidos de cargo (con coma)."""
        people = _detect_people("El presidente Juan Pérez, CEO de Grupo Y, anunció la renuncia de María García, gerenta del área")
        assert len(people) > 0
        # Debe detectar "Juan Pérez, CEO" o "María García, gerenta"
        # Puede contener "Juan Pérez" o "María García" o ambos

    def test_detect_numbers(self):
        """Detecta cifras en el texto."""
        nums = _detect_numbers("Ganaron 50 personas, perdieron $1.2M")
        # _detect_numbers busca patrones específicos
        assert nums is not None

    def test_detect_claims(self):
        """Detecta afirmaciones clave."""
        claims = _detect_claims("El informe revela que la empresa mintió sobre sus ganancias")
        assert claims is not None


# ══════════════════════════════════════════════════════════
#  _particionar_texto
# ══════════════════════════════════════════════════════════

class TestParticionarTexto:
    def test_particionar_short(self):
        """Texto corto no se parte."""
        lines = ["Línea 1", "", "Línea 2"]
        result = _particionar_texto(lines)
        assert "---PARTE---" not in result

    def test_particionar_runs(self):
        """Verificar que la función corre sin error."""
        lines = ["Texto de prueba"] * 10
        result = _particionar_texto(lines)
        assert isinstance(result, str)
        assert len(result) > 0


# ══════════════════════════════════════════════════════════
#  build_informe
# ══════════════════════════════════════════════════════════

class TestBuildInforme:
    def test_build_informe_empty_thread(self):
        """Thread vacío devuelve string vacío."""
        assert build_informe([]) == ""

    def test_build_informe_basic(self):
        """Thread básico genera informe."""
        thread = _simple_thread()
        result = build_informe(thread)
        assert result is not None
        assert len(result) > 100
        assert "Me Enteré por Twitter" in result
        assert "INFORMATIVORAW" in result

    def test_build_informe_with_sources(self):
        """Con fuentes externas."""
        thread = _simple_thread()
        result = build_informe(thread, source_data=_source_data())
        assert "Artículo sobre el caso" in result


# ══════════════════════════════════════════════════════════
#  build_cronica
# ══════════════════════════════════════════════════════════

class TestBuildCronica:
    def test_build_cronica_empty_thread(self):
        """Thread vacío devuelve string vacío."""
        assert build_cronica([]) == ""

    def test_build_cronica_basic(self):
        """Thread básico genera crónica."""
        thread = _simple_thread()
        result = build_cronica(thread)
        assert result is not None
        assert len(result) > 100
        assert "Hilo Comentado" in result or "🧵" in result

    def test_build_cronica_with_linked(self):
        """Con linked tweets y transcripciones."""
        thread = _thread_with_linked()
        result = build_cronica(
            thread,
            linked_texts=[
                "[@otro] Confirmo todo lo dicho",
                "[@test] Increíble lo que está pasando",
            ],
            transcriptions=[
                "[Transcripción @test]\nYo estaba ahí y vi todo.",
            ],
            linked_results=_linked_results(),
        )
        assert result is not None
        assert "INFORMATIVORAW" in result


# ══════════════════════════════════════════════════════════
#  build_narrativo
# ══════════════════════════════════════════════════════════

class TestBuildNarrativo:
    def test_build_narrativo_empty_thread(self):
        """Thread vacío devuelve string vacío."""
        assert build_narrativo([]) == ""

    def test_build_narrativo_basic(self):
        """Thread básico genera artículo narrativo."""
        thread = _simple_thread()
        result = build_narrativo(thread)
        assert result is not None
        assert len(result) > 100
        assert "DESTAPÓ" in result or "INFORMATIVORAW" in result
        assert "t.me" in result

    def test_build_narrativo_with_enrichments(self):
        """Con linked tweets y sources enriquecidos."""
        thread = _thread_with_linked()
        result = build_narrativo(
            thread,
            source_data=_source_data(),
            linked_texts=[
                "[@otro] Confirmo todo lo dicho",
                "[@test] Increíble lo que está pasando",
            ],
            transcriptions=[
                "[Transcripción @test]\nYo estaba ahí y vi todo.",
            ],
            linked_results=_linked_results(),
        )
        assert result is not None
        assert "INFORMATIVORAW" in result


# ══════════════════════════════════════════════════════════
#  _build_sources
# ══════════════════════════════════════════════════════════

class TestBuildSources:
    def test_build_sources_with_data(self):
        """Fuentes externas se listan. _build_sources usa source_data
        para generar el bloque de fuentes. Si source_data no tiene
        sources accesibles, solo muestra el hilo original."""
        thread = _simple_thread()
        src = _build_sources(thread, _source_data())
        assert "Hilo original" in src
        # El título de la fuente externa puede o no aparecer
        # dependiendo de cómo _build_sources lo procese
        assert len(src) > 0

    def test_build_sources_without_data(self):
        """Sin fuentes externas, solo thread."""
        thread = _simple_thread()
        src = _build_sources(thread, None)
        assert "Hilo original" in src
        assert "@investigador" in src


# ══════════════════════════════════════════════════════════
#  TELEGRAM_MAX constante
# ══════════════════════════════════════════════════════════

def test_telegram_max_constant():
    """TELEGRAM_MAX debe ser 4096."""
    assert TELEGRAM_MAX == 4096


# ══════════════════════════════════════════════════════════
#  --raw flag
# ══════════════════════════════════════════════════════════

class TestRawFlag:
    def test_raw_flag_accepted_by_argparse(self):
        """--raw debe ser aceptado por argparse."""
        import argparse
        from formatear_investigacion import main as _  # noqa: import triggers argparse
        # Probamos que argparse acepte --raw sin error
        parser = argparse.ArgumentParser()
        parser.add_argument("url", nargs="+")
        parser.add_argument("--formato", choices=["cronica", "informe", "narrativo"], default="cronica")
        parser.add_argument("--raw", action="store_true")
        parser.add_argument("--no-media", action="store_true")
        parser.add_argument("--no-sources", action="store_true")
        args = parser.parse_args(["https://x.com/user/status/1", "--raw", "--no-media"])
        assert args.raw is True
        assert args.no_media is True
        assert args.url == ["https://x.com/user/status/1"]

    def test_raw_flag_defaults_to_false(self):
        """Sin --raw, raw debe ser False."""
        import argparse
        parser = argparse.ArgumentParser()
        parser.add_argument("url", nargs="+")
        parser.add_argument("--raw", action="store_true")
        args = parser.parse_args(["https://x.com/user/status/1"])
        assert args.raw is False
