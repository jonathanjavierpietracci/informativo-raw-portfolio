#!/usr/bin/env python3
"""
media.py — Procesamiento de multimedia en tweets.

Pipeline:
  Imagen → download → OCR (tesseract) → texto_ocr
  Video  → download (yt-dlp) → extraer audio (ffmpeg) → transcribir (whisper) → transcripción
  Audio  → download → transcribir (whisper) → transcripción

Todas las funciones devuelven texto plano o None.
"""

import os
import re
import sys
import ssl
import tempfile
import subprocess
import urllib.request

from fxtwitter import fetch_tweet as _fetch_tweet, USER_AGENT

# ── Imports locales ────────────────────────────────────────────────
from ocr import ocr

# ── Config ──────────────────────────────────────────────────────────
_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
_VENV_DIR = os.path.dirname(_SCRIPT_DIR)
if _VENV_DIR not in sys.path:
    sys.path.insert(0, _VENV_DIR)
from config import YT_DLP_CMD, FFMPEG_CMD, WHISPER_MODEL

from logging_config import get_logger

logger = get_logger(__name__)

REQUEST_TIMEOUT = 30
TEMP_PREFIX = "investigacion_media_"


# ═══════════════════════════════════════════════════════════════════
#  IMÁGENES → OCR
# ═══════════════════════════════════════════════════════════════════

def download_image(url: str) -> str | None:
    """
    Descarga una imagen a un archivo temporal.
    Retorna la ruta al archivo o None si falla.
    """
    ctx = ssl.create_default_context()
    basename = url.split("/")[-1].split("?")[0]
    if "." not in basename:
        basename += ".jpg"
    # Acortar nombre para evitar paths muy largos
    if len(basename) > 60:
        ext = os.path.splitext(basename)[1] or ".jpg"
        basename = basename[:40] + ext
    tmp_dir = tempfile.mkdtemp(prefix=TEMP_PREFIX)
    local_path = os.path.join(tmp_dir, basename)
    try:
        req = urllib.request.Request(url, headers={
            "User-Agent": USER_AGENT,
        })
        with urllib.request.urlopen(req, timeout=REQUEST_TIMEOUT, context=ctx) as resp:
            data = resp.read()
        with open(local_path, "wb") as f:
            f.write(data)
        return local_path
    except Exception as e:
        logger.warning("download_image(%s) falló: %s", url[:80], e)
        # Limpiar si falló
        try:
            os.remove(local_path)
            os.rmdir(tmp_dir)
        except OSError:
            pass
        return None


def ocr_image(image_path: str) -> str | None:
    """
    Corre OCR sobre una imagen.
    Retorna el texto extraído o None.
    """
    try:
        texto = ocr(image_path)
        return texto.strip() if texto.strip() else None
    except Exception as e:
        logger.warning("ocr_image(%s) falló: %s", image_path[:80], e)
        return None


def process_tweet_images(images_urls: list[str]) -> str:
    """
    Procesa todas las imágenes de un tweet.
    Retorna el texto combinado de todas las OCR.
    """
    texts = []
    for url in images_urls:
        local = download_image(url)
        if local:
            txt = ocr_image(local)
            if txt:
                texts.append(txt)
            # Limpiar
            try:
                os.remove(local)
                os.rmdir(os.path.dirname(local))
            except OSError:
                pass
    return "\n".join(texts)


# ═══════════════════════════════════════════════════════════════════
#  VIDEOS → WHISPER
# ═══════════════════════════════════════════════════════════════════

# Cache de modelo whisper (cargar una sola vez)
_whisper_model = None


def _get_whisper():
    """Carga el modelo whisper (lazy, caché global)."""
    global _whisper_model
    if _whisper_model is None:
        import whisper
        logger.info("Cargando modelo whisper/%s...", WHISPER_MODEL)
        _whisper_model = whisper.load_model(WHISPER_MODEL)
    return _whisper_model


def download_video(url: str) -> str | None:
    """
    Descarga un video con yt-dlp a un archivo temporal.
    Retorna la ruta al archivo o None.
    """
    tmp_dir = tempfile.mkdtemp(prefix=TEMP_PREFIX)
    outtmpl = os.path.join(tmp_dir, "%(id)s.%(ext)s")
    try:
        result = subprocess.run(
            [
                YT_DLP_CMD, url,
                "--output", outtmpl,
                "--quiet",
                "--no-warnings",
                "--no-playlist",
                "--limit-rate", "10M",
            ],
            capture_output=True,
            text=True,
            timeout=120,
        )
        if result.returncode != 0:
            logger.warning("download_video(%s) falló: código %d, stderr=%s",
                           url[:80], result.returncode, result.stderr[:200])
            return None
        # Buscar el archivo descargado
        for f in os.listdir(tmp_dir):
            path = os.path.join(tmp_dir, f)
            if os.path.isfile(path) and not f.endswith(".part"):
                return path
        return None
    except Exception as e:
        logger.warning("download_video(%s) falló: %s", url[:80], e)
        return None


def extract_audio(video_path: str) -> str | None:
    """
    Extrae el audio de un video usando ffmpeg.
    Retorna ruta al archivo WAV o None.
    """
    tmp_dir = tempfile.mkdtemp(prefix=TEMP_PREFIX)
    audio_path = os.path.join(tmp_dir, "audio.wav")
    try:
        result = subprocess.run(
            [
                FFMPEG_CMD, "-i", video_path,
                "-vn",              # sin video
                "-acodec", "pcm_s16le",  # PCM 16-bit
                "-ar", "16000",     # 16kHz (ideal para whisper)
                "-ac", "1",         # mono
                "-y",               # sobreescribir
                audio_path,
            ],
            capture_output=True,
            text=True,
            timeout=120,
        )
        if result.returncode != 0 or not os.path.exists(audio_path):
            logger.warning("extract_audio(%s) falló: código %d", video_path[:80], result.returncode)
            return None
        return audio_path
    except Exception as e:
        logger.warning("extract_audio(%s) falló: %s", video_path[:80], e)
        return None


def transcribe_audio(audio_path: str) -> str | None:
    """
    Transcribe un archivo de audio con whisper.
    Retorna el texto transcrito o None.
    """
    try:
        model = _get_whisper()
        result = model.transcribe(
            audio_path,
            language="es",
            task="transcribe",
            verbose=False,
        )
        return result.get("text", "").strip() or None
    except Exception as e:
        logger.error("Error en whisper: %s", e)
        return None


def transcribe_audio_file(audio_path: str) -> str | None:
    """
    Transcribe directamente un archivo de audio (WAV/MP3/OGG).
    Útil si ya tenés el audio separado.
    """
    return transcribe_audio(audio_path)


def process_video(url: str) -> str | None:
    """
    Pipeline completo: descargar video → extraer audio → transcribir.
    Retorna la transcripción o None.
    """
    logger.info("Descargando video: %s...", url[:80])
    video = download_video(url)
    if not video:
        logger.warning("No se pudo descargar el video")
        return None
    
    logger.info("Extrayendo audio...")
    audio = extract_audio(video)
    # Limpiar video
    try:
        os.remove(video)
        os.rmdir(os.path.dirname(video))
    except OSError:
        pass
    
    if not audio:
        return None
    
    logger.info("Transcribiendo con whisper/%s...", WHISPER_MODEL)
    texto = transcribe_audio(audio)
    
    # Limpiar audio
    try:
        os.remove(audio)
        os.rmdir(os.path.dirname(audio))
    except OSError:
        pass
    
    return texto


# ═══════════════════════════════════════════════════════════════════
#  AUDIO DIRECTO
# ═══════════════════════════════════════════════════════════════════

def process_audio(url: str) -> str | None:
    """
    Descarga y transcribe un archivo de audio (no video).
    """
    logger.info("Descargando audio: %s...", url[:80])
    tmp_dir = tempfile.mkdtemp(prefix=TEMP_PREFIX)
    outtmpl = os.path.join(tmp_dir, "audio.%(ext)s")
    try:
        result = subprocess.run(
            [
                YT_DLP_CMD, url,
                "--output", outtmpl,
                "--quiet",
                "--no-warnings",
                "--extract-audio",
                "--audio-format", "wav",
                "--audio-quality", "0",
            ],
            capture_output=True,
            text=True,
            timeout=120,
        )
        if result.returncode != 0:
            logger.warning("process_audio(%s): yt-dlp código %d, stderr=%s",
                           url[:80], result.returncode, result.stderr[:200])
            return None
        # Buscar el archivo descargado
        for f in os.listdir(tmp_dir):
            path = os.path.join(tmp_dir, f)
            if os.path.isfile(path) and f.endswith(".wav"):
                texto = transcribe_audio(path)
                # Limpiar
                try:
                    os.remove(path)
                    os.rmdir(tmp_dir)
                except OSError:
                    pass
                return texto
        logger.warning("process_audio(%s): no se encontró archivo .wav", url[:80])
        return None
    except Exception as e:
        logger.warning("process_audio(%s) falló: %s", url[:80], e)
        return None


# ═══════════════════════════════════════════════════════════════════
#  TWEETS LINKEADOS (de otros usuarios) → video/audio/texto
# ═══════════════════════════════════════════════════════════════════

# Usa fetch_tweet() de fxtwitter.py (importado como _fetch_tweet)


def _extract_video_url_from_tweet(tweet_data: dict) -> str | None:
    """
    Del dict de un tweet (respuesta API v2), extrae la URL del video (si tiene).
    """
    media = tweet_data.get("media") or {}
    videos = media.get("videos", [])
    if videos:
        # Preferir el formato mp4 de mayor bitrate
        best = None
        best_bitrate = 0
        for v in videos:
            for fmt in v.get("formats", []):
                if fmt.get("container") == "mp4" and fmt.get("bitrate", 0) > best_bitrate:
                    best_bitrate = fmt["bitrate"]
                    best = fmt["url"]
        if not best:
            best = videos[0].get("url")
        return best
    return None


def process_linked_tweet(url: str) -> dict:
    """
    Procesa un tweet linkeado (de X/Twitter) que NO es parte del hilo original.
    
    1. Fetch via API v2
    2. Si tiene video → descargar + transcribir (whisper)
    3. Si tiene imágenes → OCR
    4. Siempre extrae el texto
    
    Returns:
        dict con:
          - url: str — URL original del tweet linkeado
          - text: str — texto del tweet
          - transcription: str | None — transcripción si tenía video
          - ocr_text: str | None — OCR si tenía imágenes
          - video_url: str | None — URL del video (para debug)
          - author: str — @usuario
    """
    # Extraer ID de la URL
    m = re.search(r'/status/(\d+)', url)
    if not m:
        return {"url": url, "text": "", "transcription": None, "ocr_text": None,
                "video_url": None, "author": "?"}
    
    tweet_id = m.group(1)
    data = _fetch_tweet(tweet_id)
    if not data or data.get("code") != 200:
        return {"url": url, "text": "", "transcription": None, "ocr_text": None,
                "video_url": None, "author": "?"}
    
    status = data.get("status") or {}
    text = status.get("text", "")
    author = (status.get("author") or {}).get("screen_name", "?")
    
    transcription = None
    ocr_text = None
    video_url = None
    
    # ¿Tiene video?
    v_url = _extract_video_url_from_tweet(status)
    if v_url:
        video_url = v_url
        logger.info("▶ Video detectado en tweet de @%s (%d chars)", author, len(text[:100]))
        transcription = process_video(v_url)
    
    # ¿Tiene imágenes?
    media = status.get("media") or {}
    photos = media.get("photos", [])
    if photos:
        img_urls = [p["url"] for p in photos if p.get("url")]
        if img_urls:
            ocr_text = process_tweet_images(img_urls)
    
    return {
        "url": url,
        "text": text,
        "transcription": transcription,
        "ocr_text": ocr_text,
        "video_url": video_url,
        "author": author,
    }


def process_linked_tweets(urls: list[str]) -> dict:
    """
    Procesa múltiples tweets linkeados.
    
    Returns:
        dict con:
          - texts: list[str] — textos de los tweets
          - transcriptions: list[str] — transcripciones
          - all_text: str — todo combinado
          - results: list[dict] — resultados individuales
    """
    texts = []
    transcriptions = []
    results = []
    
    # Filtrar solo URLs de X/Twitter
    x_urls = [u for u in urls if re.match(r'https?://(x\.com|twitter\.com)/', u)]
    
    for url in x_urls:
        result = process_linked_tweet(url)
        results.append(result)
        if result["text"]:
            texts.append(f"[@{result['author']}] {result['text']}")
        if result["transcription"]:
            transcriptions.append(
                f"[Transcripción @{result['author']}]\n{result['transcription']}"
            )
    
    all_text = "\n".join(texts + transcriptions)
    
    return {
        "texts": texts,
        "transcriptions": transcriptions,
        "all_text": all_text,
        "results": results,
    }


# ═══════════════════════════════════════════════════════════════════
#  ORQUESTADOR: procesar todo el multimedia de un thread
# ═══════════════════════════════════════════════════════════════════

def process_thread_media(thread: list[dict]) -> dict:
    """
    Procesa todo el multimedia de un thread.
    
    Args:
        thread: lista de tweets normalizados (con keys 'text', 'images', etc.)
        
    Returns:
        dict con:
          - ocr_texts: list[str] — textos de OCR de imágenes
          - transcriptions: list[str] — transcripciones de audio/video
          - all_text: str — todos los textos combinados
    """
    ocr_texts = []
    transcriptions = []
    
    for i, tw in enumerate(thread):
        images = tw.get("images", [])
        if images:
            logger.info("Procesando %d imagen(es) en tweet %d...", len(images), i)
            txt = process_tweet_images(images)
            if txt:
                ocr_texts.append(f"[OCR tweet {i}]\n{txt}")
        
        # Videos desde media.videos
        # (los datos de video vienen en el dict raw, 
        #  pero lo normalizamos en formatear_investigacion)
        videos = tw.get("videos", [])
        for v in videos:
            url = v.get("url", "")
            if url:
                txt = process_video(url)
                if txt:
                    transcriptions.append(f"[Transcripción tweet {i}]\n{txt}")
    
    all_text = (
        "\n".join(ocr_texts) + "\n" + "\n".join(transcriptions)
    ).strip()
    
    return {
        "ocr_texts": ocr_texts,
        "transcriptions": transcriptions,
        "all_text": all_text,
    }


# ═══════════════════════════════════════════════════════════════════
#  CLI
# ═══════════════════════════════════════════════════════════════════

def main():
    """CLI para pruebas."""
    if len(sys.argv) < 2:
        print("Uso: python3 media.py <imagen_url|video_url>")
        sys.exit(1)
    
    url = sys.argv[1]
    
    # Detectar tipo por extensión o contenido
    if any(url.lower().endswith(ext) for ext in (".jpg", ".jpeg", ".png", ".gif", ".webp")):
        print(f"Procesando imagen: {url}")
        local = download_image(url)
        if local:
            texto = ocr_image(local)
            print(f"OCR result: {texto}")
            os.remove(local)
            os.rmdir(os.path.dirname(local))
    else:
        print(f"Procesando como video/audio: {url}")
        texto = process_video(url)
        if texto:
            print(f"Transcripción:\n{texto}")
        else:
            print("No se pudo procesar")


if __name__ == "__main__":
    main()
