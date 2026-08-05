#!/usr/bin/env python3
"""Lee el monto de un comprobante de Mercado Pago usando OCR.

Requiere:
    pip install pytesseract Pillow
    apt-get install tesseract-ocr tesseract-ocr-spa

Uso:
    from comprobante_reader import leer_monto
    monto = leer_monto("ruta/al/comprobante.jpg")
    # Devuelve int (monto en ARS) o None si no se pudo leer
"""

import logging
import re

logger = logging.getLogger(__name__)

try:
    from PIL import Image
    HAS_PIL = True
except ImportError:
    HAS_PIL = False

try:
    import pytesseract
    HAS_TESSERACT = True
except ImportError:
    HAS_TESSERACT = False


def _preprocess(image_path: str) -> "Image.Image":
    """Preprocesa la imagen para mejorar OCR."""
    img = Image.open(image_path)
    # Convertir a escala de grises
    img = img.convert("L")
    # Aumentar contraste (threshold simple)
    img = img.point(lambda x: 0 if x < 128 else 255)
    return img


def leer_monto(image_path: str) -> int | None:
    """Lee el monto de un comprobante de pago usando OCR.

    Busca patrones como $1234, $ 1.234, $1,234.00 en el texto extraído.

    Returns:
        int con el monto en ARS, o None si no se pudo determinar.
    """
    if not HAS_TESSERACT:
        logger.warning("pytesseract no instalado")
        return None
    if not HAS_PIL:
        logger.warning("Pillow no instalado")
        return None

    try:
        img = _preprocess(image_path)
        text = pytesseract.image_to_string(img, lang="spa")
    except Exception as e:
        logger.error("Error en OCR: %s", e)
        return None

    if not text:
        return None

    # Buscar patrones de monto
    # Orden: más específicos primero para evitar matches parciales.
    patterns = [
        # 1. Con separadores de miles: $1.234 / $1,234 / $1.234,56 / $1,234.56
        r"\$\s*(\d{1,3}(?:[.,]\d{3})+(?:[.,]\d{2})?)\b",
        # 2. Coma como decimal (sin separador de miles): $1234,56
        r"\$\s*(\d+)[.,](\d{2})\b",
        # 3. Cuatro o más dígitos sin separador: $2600 / $15000
        r"\$\s*(\d{4,})\b",
        # 4. Montos cortos 1-3 dígitos con límite de palabra: $500 / $99
        r"\$\s*(\d{1,3})\b",
    ]

    for line in text.split("\n"):
        line = line.strip()
        for pat in patterns:
            m = re.search(pat, line)
            if m:
                try:
                    # Limpiar separadores de miles y convertir
                    raw = m.group(0).replace("$", "").strip()
                    # Si tiene formato argentino ($ 1.234,56)
                    if "," in raw and "." in raw:
                        # Argentino: 1.234,56
                        if raw.rindex(",") > raw.rindex("."):
                            raw = raw.replace(".", "").replace(",", ".")
                        # Americano: 1,234.56
                        else:
                            raw = raw.replace(",", "")
                    elif "," in raw:
                        # Podría ser 1234,56 (argentino) o 1,234 (americano miles)
                        if raw.count(",") == 1 and len(raw.split(",")[1]) == 2:
                            raw = raw.replace(",", ".")
                        else:
                            raw = raw.replace(",", "")
                    elif "." in raw:
                        # Un solo punto con 3 dígitos al final = separador de miles
                        # (ej: 1.500 → 1500)
                        if raw.count(".") == 1 and bool(re.search(r'\.\d{3}$', raw)):
                            raw = raw.replace(".", "")
                        # Múltiples puntos = separadores de miles (1.234.567)
                        elif raw.count(".") > 1:
                            raw = raw.replace(".", "")
                        # Un punto con 2 dígitos = decimal (ej: 1234.56)
                        # queda como está, float lo interpreta bien
                    monto = int(float(raw))
                    if monto > 0:
                        return monto
                except (ValueError, IndexError):
                    continue

    return None


def main():
    """CLI: lee el monto de un archivo de imagen."""
    import sys
    logging.basicConfig(level=logging.INFO)

    if len(sys.argv) < 2:
        print("Uso: python3 comprobante_reader.py <ruta_imagen>")
        sys.exit(1)

    monto = leer_monto(sys.argv[1])
    if monto:
        print(f"Monto detectado: ${monto}")
    else:
        print("No se pudo detectar el monto")
        sys.exit(1)


if __name__ == "__main__":
    main()
