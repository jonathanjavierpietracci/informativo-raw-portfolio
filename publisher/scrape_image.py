#!/usr/bin/env python3
"""
scrape_image.py — Descarga imágenes desde URLs y les aplica OCR.

Flujo:
  1. Recibe una URL de imagen (o archivo local)
  2. Descarga a temporal
  3. Corre OCR (ocr.py)
  4. Opcional: guarda el texto extraído en archivo

Uso:
    python3 scrape_image.py https://ejemplo.com/imagen.png
    python3 scrape_image.py ruta/local/imagen.jpg --output texto.txt
    python3 scrape_image.py url1 url2 url3               # batch
"""

import sys
import os
import tempfile
import urllib.request
import urllib.error
import ssl

from ocr import ocr


# ── Descarga ──────────────────────────────────────────────────────────

def descargar(url: str, timeout: int = 30) -> str:
    """
    Descarga una imagen desde URL y la guarda en un temporal.

    Returns:
        ruta absoluta al archivo temporal.
    """
    # Headers para parecer un browser
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (X11; Linux x86_64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/120.0.0.0 Safari/537.36"
        ),
    }

    req = urllib.request.Request(url, headers=headers)

    # Manejar SSL para algunos casos
    ctx = ssl.create_default_context()
    ctx.check_hostname = True

    try:
        with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
            data = resp.read()
            content_type = resp.headers.get("Content-Type", "")
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"HTTP {e.code} al descargar {url}: {e.reason}")
    except urllib.error.URLError as e:
        raise RuntimeError(f"Error de red al descargar {url}: {e.reason}")

    # Detectar extensión por Content-Type
    ct = content_type
    if "png" in ct:
        ext = ".png"
    elif "jpeg" in ct or "jpg" in ct:
        ext = ".jpg"
    elif "gif" in ct:
        ext = ".gif"
    elif "webp" in ct:
        ext = ".webp"
    else:
        ext = ".png"  # fallback

    fd, tmp_path = tempfile.mkstemp(suffix=ext)
    os.close(fd)
    with open(tmp_path, "wb") as f:
        f.write(data)

    return tmp_path


# ── Extraer texto de una imagen (URL o path local) ───────────────────

def extraer_texto(source: str, raw: bool = False) -> str:
    """
    Toma una URL o ruta local, descarga si hace falta, corre OCR.

    Args:
        source: URL o ruta a imagen.
        raw: pasar directo a tesseract sin preprocesar.

    Returns:
        texto extraído.
    """
    es_url = source.startswith(("http://", "https://"))

    if es_url:
        img_path = descargar(source)
        try:
            texto = ocr(img_path, raw=raw)
        finally:
            if os.path.exists(img_path):
                os.remove(img_path)
    else:
        if not os.path.exists(source):
            raise FileNotFoundError(f"Archivo no encontrado: {source}")
        texto = ocr(source, raw=raw)

    return texto


# ── CLI ───────────────────────────────────────────────────────────────

def main():
    if len(sys.argv) < 2:
        print("Uso: python3 scrape_image.py <url|ruta> [--output archivo.txt] [--raw]",
              file=sys.stderr)
        print("  Variante batch: python3 scrape_image.py url1 url2 url3 ...",
              file=sys.stderr)
        sys.exit(1)

    # Filtrar flags y su valor asociado para obtener solo las URLs/rutas
    args = []
    skip_next = False
    output_file = None
    raw = "--raw" in sys.argv

    for a in sys.argv[1:]:
        if skip_next:
            skip_next = False
            continue
        if a == "--output":
            skip_next = True
            continue
        if a.startswith("--"):
            continue
        args.append(a)

    for i, source in enumerate(args):
        try:
            print(f"[{i+1}/{len(args)}] Procesando: {source}", file=sys.stderr)
            texto = extraer_texto(source, raw=raw)
            if output_file:
                modo = "a" if i > 0 else "w"
                with open(output_file, modo, encoding="utf-8") as f:
                    f.write(f"=== {source} ===\n{texto}\n\n")
            else:
                if len(args) > 1:
                    print(f"=== {source} ===")
                print(texto)
                if len(args) > 1 and i < len(args) - 1:
                    print()
        except Exception as e:
            print(f"Error en {source}: {e}", file=sys.stderr)


if __name__ == "__main__":
    main()
