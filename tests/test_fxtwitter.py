"""Tests para fxtwitter.py — cliente API, cache intra-sesión y retry."""

import json
import sys
import os
import time
from unittest.mock import patch, MagicMock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "publisher"))

import pytest

from fxtwitter import (
    _tweet_cache,
    _cache_get,
    _cache_set,
    _api_get_v2,
    fetch_tweet,
    fetch_thread,
    fetch_tweet_legacy,
    extract_tweet_id,
    normalize_tweet,
    MAX_RETRIES,
    CACHE_TTL,
)


# ── Fixture: limpiar cache antes de cada test ──────────────────────────────


@pytest.fixture(autouse=True)
def _clear_cache():
    _tweet_cache.clear()
    yield
    _tweet_cache.clear()


# ══════════════════════════════════════════════════════════
#  _cache_get / _cache_set
# ══════════════════════════════════════════════════════════


class TestCache:
    def test_set_y_get(self):
        """Guardar y recuperar del cache."""
        _cache_set("test:1", {"data": "hello"})
        result = _cache_get("test:1")
        assert result == {"data": "hello"}

    def test_cache_miss(self):
        """Key inexistente devuelve None."""
        assert _cache_get("no-existe") is None

    def test_cache_expira(self):
        """Entrada expirada devuelve None."""
        _tweet_cache["expired"] = (time.time() - CACHE_TTL - 10, {"data": "old"})
        result = _cache_get("expired")
        assert result is None
        assert "expired" not in _tweet_cache

    def test_cache_no_expira(self):
        """Entrada dentro del TTL devuelve datos."""
        _tweet_cache["fresh"] = (time.time() - 10, {"data": "new"})  # 10s old < 300s
        result = _cache_get("fresh")
        assert result == {"data": "new"}


# ══════════════════════════════════════════════════════════
#  _api_get_v2 — retry + cache
# ══════════════════════════════════════════════════════════


class TestApiGetV2:
    @patch("fxtwitter.urllib.request.urlopen")
    @patch("fxtwitter.time.sleep")  # no esperar realmente
    def test_exito(self, mock_sleep, mock_urlopen):
        """Request exitoso devuelve datos y los cachea."""
        mock_resp = MagicMock()
        mock_resp.read.return_value = b'{"code": 200, "status": {}}'
        mock_resp.__enter__.return_value = mock_resp
        mock_urlopen.return_value = mock_resp

        result = _api_get_v2("/status/123")
        assert result == {"code": 200, "status": {}}
        assert _cache_get("v2:/status/123") == {"code": 200, "status": {}}

    @patch("fxtwitter.urllib.request.urlopen")
    @patch("fxtwitter.time.sleep")
    def test_cache_hit(self, mock_sleep, mock_urlopen):
        """Si está en cache, no llama a urlopen."""
        _cache_set("v2:/status/456", {"cached": True})
        result = _api_get_v2("/status/456")
        assert result == {"cached": True}
        mock_urlopen.assert_not_called()

    @patch("fxtwitter.urllib.request.urlopen")
    @patch("fxtwitter.time.sleep")
    def test_retry_luego_exito(self, mock_sleep, mock_urlopen):
        """Falla 2 veces, luego éxito, debe retornar datos."""
        mock_fail = MagicMock()
        mock_fail.__enter__.side_effect = Exception("timeout")
        mock_ok = MagicMock()
        mock_ok.read.return_value = b'{"ok": true}'
        mock_ok.__enter__.return_value = mock_ok

        mock_urlopen.side_effect = [mock_fail, mock_fail, mock_ok]

        result = _api_get_v2("/status/789")
        assert result == {"ok": True}
        assert mock_urlopen.call_count == 3

    @patch("fxtwitter.urllib.request.urlopen")
    @patch("fxtwitter.time.sleep")
    def test_retry_todas_fallan(self, mock_sleep, mock_urlopen):
        """Todas las intentos fallan, devuelve None."""
        mock_fail = MagicMock()
        mock_fail.__enter__.side_effect = Exception("timeout")

        mock_urlopen.side_effect = [mock_fail, mock_fail, mock_fail]

        result = _api_get_v2("/status/000")
        assert result is None
        assert mock_urlopen.call_count == MAX_RETRIES

    @patch("fxtwitter.urllib.request.urlopen")
    @patch("fxtwitter.time.sleep")
    def test_http_error_retry(self, mock_sleep, mock_urlopen):
        """HTTPError dispara retry."""
        import urllib.error

        mock_urlopen.side_effect = urllib.error.HTTPError(
            "url", 500, "Server Error", {}, None
        )

        result = _api_get_v2("/status/500")
        assert result is None
        assert mock_urlopen.call_count == MAX_RETRIES


# ══════════════════════════════════════════════════════════
#  fetch_tweet / fetch_thread / fetch_tweet_legacy
# ══════════════════════════════════════════════════════════


class TestFetchTweet:
    @patch("fxtwitter._api_get_v2")
    def test_fetch_tweet(self, mock_api):
        mock_api.return_value = {"code": 200}
        result = fetch_tweet("123")
        assert result == {"code": 200}
        mock_api.assert_called_with("/status/123")


class TestFetchThread:
    @patch("fxtwitter._api_get_v2")
    def test_fetch_thread_con_lista(self, mock_api):
        """thread con lista devuelve data."""
        mock_api.return_value = {"thread": [{"id": "1"}, {"id": "2"}]}
        result = fetch_thread("seed1")
        assert result == {"thread": [{"id": "1"}, {"id": "2"}]}

    @patch("fxtwitter._api_get_v2")
    def test_fetch_thread_sin_thread(self, mock_api):
        """Si /thread no tiene lista, cae a /status."""
        mock_api.side_effect = [
            {"code": 200},  # /thread devuelve sin .thread list
            {"tweet": "data"},  # /status devuelve data
        ]
        result = fetch_thread("seed2")
        assert result == {"tweet": "data"}

    @patch("fxtwitter._api_get_v2")
    def test_fetch_thread_null_thread(self, mock_api):
        """Si /thread devuelve thread=null, cae a /status."""
        mock_api.side_effect = [
            {"thread": None},
            {"tweet": "data"},
        ]
        result = fetch_thread("seed3")
        assert result == {"tweet": "data"}


class TestFetchTweetLegacy:
    @patch("fxtwitter.urllib.request.urlopen")
    @patch("fxtwitter.time.sleep")
    def test_exito(self, mock_sleep, mock_urlopen):
        mock_resp = MagicMock()
        mock_resp.read.return_value = b'{"code": 200}'
        mock_resp.__enter__.return_value = mock_resp
        mock_urlopen.return_value = mock_resp

        result = fetch_tweet_legacy("999")
        assert result == {"code": 200}

    @patch("fxtwitter.urllib.request.urlopen")
    @patch("fxtwitter.time.sleep")
    def test_error(self, mock_sleep, mock_urlopen):
        mock_urlopen.side_effect = Exception("fail")
        result = fetch_tweet_legacy("999")
        assert result is None

    @patch("fxtwitter.urllib.request.urlopen")
    @patch("fxtwitter.time.sleep")
    def test_cache_hit_legacy(self, mock_sleep, mock_urlopen):
        """fetch_tweet_legacy usa mismo cache que v2."""
        _cache_set("v1:status/777", {"cached_legacy": True})
        result = fetch_tweet_legacy("777")
        assert result == {"cached_legacy": True}
        mock_urlopen.assert_not_called()


# ══════════════════════════════════════════════════════════
#  extract_tweet_id
# ══════════════════════════════════════════════════════════


class TestExtractTweetId:
    def test_x_com(self):
        assert extract_tweet_id("https://x.com/user/status/12345") == "12345"

    def test_twitter_com(self):
        assert extract_tweet_id("https://twitter.com/user/status/67890") == "67890"

    def test_x_i_status(self):
        assert extract_tweet_id("https://x.com/i/status/11111") == "11111"

    def test_sin_match(self):
        assert extract_tweet_id("https://ejemplo.com") is None


# ══════════════════════════════════════════════════════════
#  normalize_tweet
# ══════════════════════════════════════════════════════════


class TestNormalizeTweet:
    def test_v1_minimo(self):
        raw = {"id": 1, "text": "hola", "url": "https://x.com/i/status/1"}
        norm = normalize_tweet(raw)
        assert norm["id"] == "1"
        assert norm["text"] == "hola"

    def test_v2_con_reposts(self):
        raw = {
            "id": 2,
            "text": "mundo",
            "reposts": 5,
            "replying_to": "1",
            "media": None,
        }
        norm = normalize_tweet(raw)
        assert norm["retweets"] == 5
        assert norm["replying_to_status"] == "1"

    def test_v1_con_retweets(self):
        raw = {
            "id": 3,
            "text": "foo",
            "retweets": 3,
            "replying_to_status": "2",
        }
        norm = normalize_tweet(raw)
        assert norm["retweets"] == 3
        assert norm["replying_to_status"] == "2"

    def test_con_media_fotos(self):
        raw = {
            "id": 4,
            "media": {
                "photos": [{"url": "https://img.com/1.jpg"}, {"url": "https://img.com/2.jpg"}]
            },
        }
        norm = normalize_tweet(raw)
        assert len(norm["images"]) == 2
        assert "1.jpg" in norm["images"][0]

    def test_con_media_videos(self):
        raw = {
            "id": 5,
            "media": {
                "videos": [{"url": "https://v.com/v.mp4", "duration": 30}]
            },
        }
        norm = normalize_tweet(raw)
        assert len(norm["videos"]) == 1
        assert norm["videos"][0]["duration"] == 30

    def test_author(self):
        raw = {
            "id": 6,
            "author": {"name": "Juan", "screen_name": "juanito"},
        }
        norm = normalize_tweet(raw)
        assert norm["author_name"] == "Juan"
        assert norm["author_handle"] == "juanito"
