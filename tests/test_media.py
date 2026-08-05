"""Tests para media.py — OCR, whisper, linked tweets, multimedia processing."""

import sys
import os
import json
import tempfile
from unittest.mock import patch, MagicMock, mock_open

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "publisher"))

from media import (
    download_image,
    ocr_image,
    process_tweet_images,
    process_video,
    process_audio,
    process_linked_tweet,
    process_linked_tweets,
    process_thread_media,
    _extract_video_url_from_tweet,
    YT_DLP_CMD,
    FFMPEG_CMD,
)


# Limpiar cache de fxtwitter entre tests para evitar contaminación
@pytest.fixture(autouse=True)
def _clear_fxtwitter_cache():
    """Limpia el cache de fxtwitter antes de cada test."""
    import fxtwitter
    fxtwitter._tweet_cache.clear()
    yield


# ══════════════════════════════════════════════════════════
#  HELPERS
# ══════════════════════════════════════════════════════════

def _mock_tweet(**kwargs) -> dict:
    """Crea un tweet normalizado para tests."""
    return {
        "id": kwargs.get("id", "123"),
        "url": kwargs.get("url", "https://x.com/user/status/123"),
        "text": kwargs.get("text", "Test tweet"),
        "images": kwargs.get("images", []),
        "videos": kwargs.get("videos", []),
        "author_handle": kwargs.get("author_handle", "testuser"),
        "author_name": kwargs.get("author_name", "Test User"),
        "created_at": kwargs.get("created_at", "2025-01-01T00:00:00"),
    }


# ══════════════════════════════════════════════════════════
#  download_image
# ══════════════════════════════════════════════════════════

class TestDownloadImage:
    def test_download_image_success(self):
        """Descarga exitosa devuelve ruta de archivo."""
        mock_resp = MagicMock()
        mock_resp.__enter__.return_value = mock_resp
        mock_resp.read.return_value = b"fake_image_data"
        mock_resp.headers = {"Content-Type": "image/jpeg"}

        with patch("urllib.request.urlopen", return_value=mock_resp):
            result = download_image("https://example.com/img.jpg")

        assert result is not None
        assert os.path.exists(result)
        assert result.endswith(".jpg")
        os.remove(result)
        os.rmdir(os.path.dirname(result))

    def test_download_image_invalid_url(self):
        """URL inválida devuelve None."""
        with patch("urllib.request.urlopen", side_effect=Exception("Invalid URL")):
            result = download_image("https://invalid.url/img.jpg")
        assert result is None

    def test_download_image_empty_url(self):
        """URL vacía devuelve None."""
        assert download_image("") is None

    def test_download_image_no_content_type(self):
        """Sin Content-Type, inferir extension de URL."""
        mock_resp = MagicMock()
        mock_resp.__enter__.return_value = mock_resp
        mock_resp.read.return_value = b"fake"
        mock_resp.headers = {}

        with patch("urllib.request.urlopen", return_value=mock_resp):
            result = download_image("https://example.com/photo.png")
        assert result is not None
        assert result.endswith(".png")
        os.remove(result)
        os.rmdir(os.path.dirname(result))


# ══════════════════════════════════════════════════════════
#  ocr_image
# ══════════════════════════════════════════════════════════

class TestOcrImage:
    def test_ocr_image_success(self):
        """OCR exitoso devuelve texto."""
        with patch("media.ocr", return_value="texto extraído") as mock_ocr:
            result = ocr_image("/fake/path.jpg")
        assert result == "texto extraído"
        mock_ocr.assert_called_once_with("/fake/path.jpg")

    def test_ocr_image_failure(self):
        """Falla de OCR devuelve None."""
        with patch("media.ocr", return_value=None):
            result = ocr_image("/fake/path.jpg")
        assert result is None

    def test_ocr_image_empty_path(self):
        """Path vacío devuelve None."""
        assert ocr_image("") is None


# ══════════════════════════════════════════════════════════
#  process_tweet_images
# ══════════════════════════════════════════════════════════

class TestProcessTweetImages:
    def test_multiple_images(self):
        """Múltiples imágenes se concatenan."""
        def fake_download(url):
            return f"/tmp/{url.split('/')[-1]}"

        with patch("media.download_image", side_effect=fake_download):
            with patch("media.ocr_image", side_effect=["texto1", "texto2"]):
                result = process_tweet_images([
                    "https://example.com/img1.jpg",
                    "https://example.com/img2.jpg",
                ])
        assert result is not None
        assert "texto1" in result
        assert "texto2" in result

    def test_empty_images(self):
        """Lista vacía devuelve string vacío."""
        assert process_tweet_images([]) == ""

    def test_all_downloads_fail(self):
        """Si todas las descargas fallan, devuelve string vacío."""
        with patch("media.download_image", return_value=None):
            result = process_tweet_images(["https://example.com/img.jpg"])
        assert result == ""


# ══════════════════════════════════════════════════════════
#  process_video
# ══════════════════════════════════════════════════════════

class TestProcessVideo:
    def test_process_video_success(self):
        """Pipeline video → audio → whisper exitoso."""
        with patch("media.download_video", return_value="/tmp/video.mp4"):
            with patch("media.extract_audio", return_value="/tmp/audio.wav"):
                with patch("media.transcribe_audio", return_value="transcripción del video"):
                    result = process_video("https://example.com/video.mp4")

        assert result == "transcripción del video"

    def test_process_video_ytdlp_fails(self):
        """Si yt-dlp falla, devuelve None."""
        with patch("subprocess.run") as mock_run:
            mock_run.return_value.returncode = 1
            result = process_video("https://example.com/video.mp4")
        assert result is None

    def test_process_video_no_audio_file(self):
        """Si no se genera archivo .wav, devuelve None."""
        with patch("subprocess.run") as mock_run:
            mock_run.return_value.returncode = 0
            with patch("os.listdir", return_value=[]):
                result = process_video("https://example.com/video.mp4")
        assert result is None

    def test_process_video_exception(self):
        """Excepción general devuelve None."""
        with patch("subprocess.run", side_effect=Exception("error")):
            result = process_video("https://example.com/video.mp4")
        assert result is None


# ══════════════════════════════════════════════════════════
#  fxtwitter.fetch_tweet (compartido)
# ══════════════════════════════════════════════════════════

class TestApiGet:
    def test_api_get_success(self):
        """API responde con JSON válido."""
        mock_resp = MagicMock()
        mock_resp.read.return_value = json.dumps({"code": 200, "status": {}}).encode()
        mock_resp.__enter__.return_value = mock_resp

        with patch("urllib.request.urlopen", return_value=mock_resp):
            from fxtwitter import fetch_tweet
            result = fetch_tweet("123")
        assert result == {"code": 200, "status": {}}

    def test_api_get_failure(self):
        """Error de conexión devuelve None."""
        with patch("urllib.request.urlopen", side_effect=Exception("timeout")):
            from fxtwitter import fetch_tweet
            result = fetch_tweet("123")
        assert result is None

    def test_api_get_invalid_json(self):
        """Respuesta no-JSON devuelve None."""
        mock_resp = MagicMock()
        mock_resp.read.return_value = b"not json"
        mock_resp.__enter__.return_value = mock_resp

        with patch("urllib.request.urlopen", return_value=mock_resp):
            from fxtwitter import fetch_tweet
            result = fetch_tweet("123")
        assert result is None


# ══════════════════════════════════════════════════════════
#  process_linked_tweet
# ══════════════════════════════════════════════════════════

class TestProcessLinkedTweet:
    @patch("media._fetch_tweet")
    def test_text_only(self, mock_api):
        """Tweet sin multimedia devuelve texto."""
        mock_api.return_value = {
            "code": 200,
            "status": {
                "text": "Este es un tweet",
                "author": {"screen_name": "usuario"},
                "media": None,
            }
        }
        result = process_linked_tweet("https://x.com/usuario/status/123")
        assert result["text"] == "Este es un tweet"
        assert result["author"] == "usuario"
        assert result["transcription"] is None
        assert result["ocr_text"] is None

    @patch("media._fetch_tweet")
    def test_with_video(self, mock_api):
        """Tweet con video se transcribe."""
        mock_api.return_value = {
            "code": 200,
            "status": {
                "text": "Video tweet",
                "author": {"screen_name": "vlogger"},
                "media": {
                    "videos": [{"url": "https://video.twimg.com/video.mp4"}]
                }
            }
        }
        with patch("media.process_video", return_value="texto del video"):
            result = process_linked_tweet("https://x.com/vlogger/status/456")
        assert result["text"] == "Video tweet"
        assert result["transcription"] == "texto del video"
        assert result["video_url"] == "https://video.twimg.com/video.mp4"

    @patch("media._fetch_tweet")
    def test_with_images(self, mock_api):
        """Tweet con imágenes se procesa OCR."""
        mock_api.return_value = {
            "code": 200,
            "status": {
                "text": "Image tweet",
                "author": {"screen_name": "fotografo"},
                "media": {
                    "photos": [{"url": "https://pbs.twimg.com/img.jpg"}]
                }
            }
        }
        with patch("media.process_tweet_images", return_value="texto ocr"):
            result = process_linked_tweet("https://x.com/fotografo/status/789")
        assert result["text"] == "Image tweet"
        assert result["ocr_text"] == "texto ocr"

    @patch("media._fetch_tweet")
    def test_api_fails(self, mock_api):
        """API devuelve error."""
        mock_api.return_value = None
        result = process_linked_tweet("https://x.com/user/status/999")
        assert result["text"] == ""
        assert result["author"] == "?"
        assert result["transcription"] is None

    def test_invalid_url(self):
        """URL sin ID de status."""
        result = process_linked_tweet("https://example.com/not-a-tweet")
        assert result["text"] == ""
        assert result["author"] == "?"


# ══════════════════════════════════════════════════════════
#  process_linked_tweets
# ══════════════════════════════════════════════════════════

class TestProcessLinkedTweets:
    @patch("media.process_linked_tweet")
    def test_multiple_urls(self, mock_plt):
        """Múltiples URLs se procesan correctamente."""
        mock_plt.side_effect = [
            {"url": "url1", "text": "tweet1", "transcription": None,
             "ocr_text": None, "video_url": None, "author": "user1"},
            {"url": "url2", "text": "tweet2", "transcription": "audio",
             "ocr_text": None, "video_url": "vid", "author": "user2"},
        ]
        result = process_linked_tweets([
            "https://x.com/user1/status/1",
            "https://x.com/user2/status/2",
        ])
        assert len(result["results"]) == 2
        assert len(result["texts"]) == 2
        assert "[@user1] tweet1" in result["texts"]
        assert "[@user2] tweet2" in result["texts"]
        assert len(result["transcriptions"]) == 1
        assert "Transcripción @user2" in result["transcriptions"][0]

    def test_non_x_urls_filtered(self):
        """URLs que no son de X/Twitter se filtran."""
        result = process_linked_tweets([
            "https://example.com/article",
            "https://x.com/user/status/1",
        ])
        # Solo la URL de X se procesa (pero process_linked_tweet falla sin mock)
        assert len(result["results"]) == 1

    def test_empty_urls(self):
        """Lista vacía devuelve resultados vacíos."""
        result = process_linked_tweets([])
        assert result["results"] == []
        assert result["texts"] == []


# ══════════════════════════════════════════════════════════
#  process_thread_media
# ══════════════════════════════════════════════════════════

class TestProcessThreadMedia:
    @patch("media.process_tweet_images", return_value="ocr text")
    @patch("media.download_image", return_value="/tmp/img.jpg")
    def test_with_images(self, mock_dl, mock_ocr):
        """Thread con imágenes se procesa."""
        thread = [
            _mock_tweet(id="1", images=["https://pbs.twimg.com/img1.jpg"]),
            _mock_tweet(id="2", images=["https://pbs.twimg.com/img2.jpg"]),
        ]
        result = process_thread_media(thread)
        assert len(result["ocr_texts"]) == 2
        assert "ocr text" in result["ocr_texts"][0]

    @patch("media.process_video", return_value="transcripción")
    def test_with_videos(self, mock_vid):
        """Thread con videos se procesa."""
        thread = [
            _mock_tweet(id="1", videos=[{"url": "https://video.twimg.com/v1.mp4"}]),
        ]
        result = process_thread_media(thread)
        assert len(result["transcriptions"]) == 1
        assert "transcripción" in result["transcriptions"][0]

    def test_empty_thread(self):
        """Thread vacío devuelve textos vacíos."""
        result = process_thread_media([])
        assert result["ocr_texts"] == []
        assert result["transcriptions"] == []
        assert result["all_text"] == ""


# ══════════════════════════════════════════════════════════
#  _extract_video_url_from_tweet
# ══════════════════════════════════════════════════════════

class TestExtractVideoUrl:
    def test_with_video(self):
        """Tweet con video devuelve URL."""
        data = {"media": {"videos": [{"url": "https://video.twimg.com/v.mp4"}]}}
        result = _extract_video_url_from_tweet(data)
        assert result == "https://video.twimg.com/v.mp4"

    def test_without_video(self):
        """Tweet sin video devuelve None."""
        assert _extract_video_url_from_tweet({}) is None
        assert _extract_video_url_from_tweet({"media": {}}) is None
        assert _extract_video_url_from_tweet({"media": {"videos": []}}) is None
