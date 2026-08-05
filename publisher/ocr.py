#!/usr/bin/env python3
"""
ocr.py — Wrapper OCR vía subprocess + Pillow.

Llama a tesseract directamente (sin pytesseract) porque:
  - tesseract (motor) ya está instalado vía pacman
  - python-pytesseract requeriría sudo para instalar
  - subprocess da control total sobre args (PSM, OEM, idioma)

Uso:
    python3 ocr.py imagen.png              → texto por stdout
    python3 ocr.py imagen.png --raw         → texto crudo sin postproc
    python3 ocr.py imagen.png --preview     → primeras 300 chars

Preprocesamiento automático:
  1. Escala a ~2000px de alto si es chica
  2. Convierte a grises
  3. Binariza (Otsu) o adaptativo
  4. Opcional: denoising, deskew
"""

import subprocess
import sys
import os
import tempfile

from logging_config import get_logger

logger = get_logger(__name__)

from PIL import Image, ImageFilter, ImageEnhance

# ── Config ────────────────────────────────────────────────────────────
TESSERACT_CMD = "tesseract"
IDIOMA = "spa"          # español
PSM = 3                 # page seg mode: 3 = default (auto)
OEM = 1                 # engine mode: 1 = LSTM
DPI_TARGET = 300        # DPI mínimo recomendado
ALTURA_TARGET = 2000    # px de alto para reescalar


# ── Preprocesamiento ──────────────────────────────────────────────────

def preprocess(image_path: str) -> str:
    """
    Aplica pipeline de preprocesamiento y devuelve path a imagen temporal.

    Pasos:
      1. Abrir con Pillow
      2. Reescalar si es muy chica (mejora precisión)
      3. Convertir a grises
      4. Binarizar (threshold adaptativo)
      5. Denoising suave
      6. Guardar como PNG temporal
    """
    img = Image.open(image_path).convert("RGB")

    # 1. Reescalar si es necesario
    w, h = img.size
    if h < ALTURA_TARGET:
        scale = ALTURA_TARGET / h
        nuevo_w = int(w * scale)
        img = img.resize((nuevo_w, ALTURA_TARGET), Image.LANCZOS)

    # 2. Grises
    img = img.convert("L")

    # 3. Aumentar contraste
    enhancer = ImageEnhance.Contrast(img)
    img = enhancer.enhance(1.5)

    # 4. Denoising suave (elimina ruido JPEG)
    img = img.filter(ImageFilter.MedianFilter(size=3))

    # 5. Binarizar: aplicar threshold
    #    Si la imagen tiene mucho contraste, Otsu desde el histograma
    #    Sino, threshold fijo 128
    try:
        # Otsu-like: histograma, buscar punto de corte
        hist = img.histogram()
        total = sum(hist)
        suma_total = sum(i * hist[i] for i in range(256))
        suma_b = 0
        w_b = 0
        max_variance = 0
        threshold = 128
        for i in range(256):
            w_b += hist[i]
            if w_b == 0:
                continue
            w_f = total - w_b
            if w_f == 0:
                break
            suma_b += i * hist[i]
            m_b = suma_b / w_b
            m_f = (suma_total - suma_b) / w_f
            variance = w_b * w_f * (m_b - m_f) ** 2
            if variance > max_variance:
                max_variance = variance
                threshold = i
        img = img.point(lambda x: 255 if x > threshold else 0)
    except Exception:
        # fallback
        img = img.point(lambda x: 255 if x > 128 else 0)

    # 6. Guardar temporal
    fd, tmp_path = tempfile.mkstemp(suffix=".png")
    os.close(fd)
    img.save(tmp_path, "PNG")
    return tmp_path


# ── OCR ───────────────────────────────────────────────────────────────

def ocr(image_path: str, raw: bool = False) -> str:
    """
    Ejecuta tesseract sobre la imagen.

    Args:
        image_path: ruta absoluta o relativa a la imagen.
        raw: si True, no preprocesa.

    Returns:
        texto extraído (utf-8).
    """
    if not os.path.exists(image_path):
        raise FileNotFoundError(f"Imagen no encontrada: {image_path}")

    # Preprocesar (salvo raw)
    img_input = None
    if raw:
        img_input = image_path
    else:
        img_input = preprocess(image_path)

    # Tesseract sobre un temporal
    fd, tmp_out = tempfile.mkstemp(suffix="_ocr")
    os.close(fd)

    try:
        cmd = [
            TESSERACT_CMD, img_input, tmp_out,
            "-l", IDIOMA,
            "--psm", str(PSM),
            "--oem", str(OEM),
        ]
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=60,
        )
        if result.returncode != 0:
            raise RuntimeError(
                f"tesseract error (código {result.returncode}):\n"
                f"{result.stderr.strip()}"
            )

        # Leer salida
        out_path = tmp_out + ".txt"
        if os.path.exists(out_path):
            with open(out_path, "r", encoding="utf-8") as f:
                texto = f.read()
        else:
            texto = ""

        return texto.strip()

    finally:
        # Limpiar temporales
        for f in (tmp_out, tmp_out + ".txt"):
            if os.path.exists(f):
                os.remove(f)
        if img_input and not raw and os.path.exists(img_input):
            os.remove(img_input)


# ── CLI ───────────────────────────────────────────────────────────────

def main():
    if len(sys.argv) < 2:
        print("Uso: python3 ocr.py <imagen> [--raw | --preview]",
              file=sys.stderr)
        sys.exit(1)

    path = sys.argv[1]
    raw = "--raw" in sys.argv
    preview = "--preview" in sys.argv

    try:
        texto = ocr(path, raw=raw)
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)

    if preview:
        print(texto[:300])
    else:
        print(texto)


if __name__ == "__main__":
    main()
