#!/usr/bin/env python3
"""Publica el pasquin: Telegram + archivo + GitHub Pages."""

import os
import sys
import subprocess
from datetime import datetime
from logging_config import get_logger

logger = get_logger(__name__)

REPO_DIR = os.path.dirname(os.path.abspath(__file__))
BORRADOR_PATH = os.path.join(REPO_DIR, "borrador.txt")
SEGUNDO_MENSAJE_PATH = os.path.join(REPO_DIR, "segundo_mensaje.txt")
CIERRE_PATH = os.path.join(REPO_DIR, "cierre.txt")
DOCS_DIR = os.path.join(REPO_DIR, "docs")
ARCHIVO_DIR = os.path.join(DOCS_DIR, "archivo")
CHAT_ID_PATH = os.path.join(REPO_DIR, "chat_id.txt")

MONTHS_ES = [
    "", "enero", "febrero", "marzo", "abril", "mayo", "junio",
    "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre",
]
WEEKDAYS_ES = [
    "lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo",
]


def format_date_es(dt: datetime) -> str:
    wd = WEEKDAYS_ES[dt.weekday()]
    return f"{wd}, {dt.day} de {MONTHS_ES[dt.month]} de {dt.year}"


def load_token() -> str:
    token = os.environ.get("TELEGRAM_TOKEN")
    if token:
        return token
    # Fallback: archivo ~/.opencode/telegram_token.txt
    token_path = os.path.expanduser("~/.opencode/telegram_token.txt")
    if os.path.exists(token_path):
        token = open(token_path).read().strip()
        if token:
            return token
    logger.error("TELEGRAM_TOKEN no configurado")
    logger.error("  Opción 1: export TELEGRAM_TOKEN='tu-token-aqui'")
    logger.error("  Opción 2: creá ~/.opencode/telegram_token.txt con el token")
    sys.exit(1)


def load_chat_id() -> str:
    cid = os.environ.get("TELEGRAM_CHAT_ID")
    if cid:
        return cid
    if os.path.exists(CHAT_ID_PATH):
        return open(CHAT_ID_PATH).read().strip()
    return None


def save_chat_id(chat_id: str):
    with open(CHAT_ID_PATH, "w") as f:
        f.write(chat_id.strip())
    logger.info("chat_id guardado: %s", chat_id)


def split_message(text, max_len=4090):
    """Divide un texto en chunks que no superen max_len caracteres.
    
    Cada chunk se numera como (i/N) si hay más de uno.
    """
    lines = text.split("\n")
    chunks = []
    current = ""
    for line in lines:
        if len(line) > max_len:
            if current:
                chunks.append(current)
                current = ""
            for i in range(0, len(line), max_len):
                chunks.append(line[i:i+max_len])
            continue
        if current and len(current) + len(line) + 1 > max_len:
            chunks.append(current)
            current = line
        elif current:
            current += "\n" + line
        else:
            current = line
    if current:
        chunks.append(current)
    return chunks


def send_telegram(token, chat_id, text):
    import requests
    chunks = split_message(text)
    url = f"https://api.telegram.org/bot{token}/sendMessage"

    for i, chunk in enumerate(chunks):
        # Numerar si hay múltiples mensajes
        payload_text = chunk
        if len(chunks) > 1:
            payload_text = f"({i + 1}/{len(chunks)})\n{chunk}"

        payload = {
            "chat_id": chat_id,
            "text": payload_text,
            "disable_web_page_preview": True,
        }
        resp = requests.post(url, json=payload, timeout=30)
        data = resp.json()
        if not data.get("ok"):
            logger.error("Telegram (chunk %d/%d): %s", i + 1, len(chunks), data.get("description", "error desconocido"))
            return False

    if len(chunks) > 1:
        logger.info("Publicado en Telegram (%d mensajes, chat_id: %s)", len(chunks), chat_id)
    else:
        logger.info("Publicado en Telegram (chat_id: %s)", chat_id)
    return True


def resolve_chat_id(token):
    """Intenta resolver el chat_id del canal usando getUpdates."""
    import requests
    print("Resolviendo chat_id del canal...")
    print("  Enviá un mensaje cualquiera al canal ahora (ej: 'hola').")
    print("  Esperando...")
    import time
    for _ in range(30):
        url = f"https://api.telegram.org/bot{token}/getUpdates"
        resp = requests.get(url, timeout=30)
        data = resp.json()
        if data.get("ok") and data.get("result"):
            for update in data["result"]:
                msg = update.get("channel_post") or update.get("message")
                if msg:
                    chat = msg.get("chat", {})
                    cid = str(chat.get("id", ""))
                    title = chat.get("title", "canal")
                    if cid:
                        print(f"  ✓ Canal detectado: {title} (id: {cid})")
                        return cid
        time.sleep(2)
    logger.warning("No se detectó ningún mensaje en 60 segundos.")
    return None


def archive_pasquin(text, date_str):
    os.makedirs(ARCHIVO_DIR, exist_ok=True)
    today = datetime.now().strftime("%Y-%m-%d")
    archivo_path = os.path.join(ARCHIVO_DIR, f"{today}.txt")
    with open(archivo_path, "w", encoding="utf-8") as f:
        f.write(text)
    logger.info("Archivado: %s", archivo_path)
    return archivo_path


def update_docs(text, date_str):
    os.makedirs(DOCS_DIR, exist_ok=True)
    today = datetime.now().strftime("%Y-%m-%d")

    html = f"""<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>INFORMATIVORAW — {date_str}</title>
<style>
  body {{
    font-family: 'Courier New', Courier, monospace;
    max-width: 720px;
    margin: 2em auto;
    padding: 0 1em;
    background: #fafafa;
    color: #111;
    line-height: 1.5;
    white-space: pre-wrap;
    word-wrap: break-word;
  }}
  .footer {{
    margin-top: 2em;
    padding-top: 1em;
    border-top: 1px solid #ccc;
    font-size: 0.9em;
    color: #666;
    text-align: center;
  }}
  .nav {{
    text-align: center;
    margin-bottom: 1em;
    font-size: 0.9em;
  }}
  .nav a {{
    color: #3366cc;
    text-decoration: none;
  }}
  .nav a:hover {{
    text-decoration: underline;
  }}
</style>
</head>
<body>
<div class="nav">
  <a href="https://t.me/INFORMATIVORAW">Canal de Telegram</a>
  &middot;
  <a href="archivo/">Archivo histórico</a>
</div>
{text}
<div class="footer">
  INFORMATIVORAW — <a href="https://github.com/sanolumpen/noticias-raw">GitHub</a>
</div>
</body>
</html>"""

    index_path = os.path.join(DOCS_DIR, "index.html")
    with open(index_path, "w", encoding="utf-8") as f:
        f.write(html)
    logger.info("Página actualizada: %s", index_path)

    return index_path


def update_archive_index():
    """Genera un index.html para el archivo histórico."""
    if not os.path.exists(ARCHIVO_DIR):
        return
    files = sorted(
        [f for f in os.listdir(ARCHIVO_DIR) if f.endswith(".txt")],
        reverse=True,
    )
    if not files:
        return

    links = []
    for fname in files:
        date_part = fname.replace(".txt", "")
        links.append(
            f'    <li><a href="{fname}">{date_part}</a></li>'
        )

    html = f"""<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Archivo — INFORMATIVORAW</title>
<style>
  body {{
    font-family: 'Courier New', Courier, monospace;
    max-width: 720px;
    margin: 2em auto;
    padding: 0 1em;
    background: #fafafa;
    color: #111;
  }}
  ul {{
    list-style: none;
    padding: 0;
  }}
  li {{
    margin: 0.5em 0;
  }}
  a {{
    color: #3366cc;
    text-decoration: none;
  }}
  a:hover {{
    text-decoration: underline;
  }}
  .back {{
    margin-bottom: 1em;
  }}
</style>
</head>
<body>
<div class="back"><a href="../">← Volver</a></div>
<h1>Archivo INFORMATIVORAW</h1>
<ul>
{chr(10).join(links)}
</ul>
</body>
</html>"""

    os.makedirs(ARCHIVO_DIR, exist_ok=True)
    archivo_index = os.path.join(ARCHIVO_DIR, "index.html")
    with open(archivo_index, "w", encoding="utf-8") as f:
        f.write(html)
    logger.info("Índice de archivo actualizado")


def git_push():
    """Commit y push al repo (solo archivos de publisher/).
    
    Corre desde el directorio raíz del repo para evitar paths duplicados.
    REPO_DIR = ~/noticias-raw/publisher, GIT_ROOT = ~/noticias-raw
    """
    git_root = os.path.dirname(REPO_DIR)  # ~/noticias-raw, raíz del repo
    try:
        subprocess.run(
            ["git", "add", "--", "publisher/", "publisher/docs/"],
            cwd=git_root,
            capture_output=True, text=True, check=True,
        )
        result = subprocess.run(
            ["git", "diff", "--cached", "--quiet"],
            cwd=git_root,
            capture_output=True,
        )
        if result.returncode == 0:
            logger.info("Sin cambios nuevos para commit.")
            return

        today = datetime.now().strftime("%Y-%m-%d")
        subprocess.run(
            ["git", "commit", "-m", f"pasquin {today}"],
            cwd=git_root,
            capture_output=True, text=True, check=True,
        )
        subprocess.run(
            ["git", "push"],
            cwd=git_root,
            capture_output=True, text=True, check=True,
        )
        logger.info("Push a GitHub OK")
    except subprocess.CalledProcessError as e:
        logger.warning("Git: %s", e.stderr.strip())
        print("  Podés pushear manualmente después.")


def validar_pasquin(text: str) -> bool:
    """Valida que el borrador tenga formato de pasquin antes de publicar.
    Solo acepta formato Telegram: arranca con 📰 INFORMATIVORAW.
    """
    lines = text.strip().split("\n")
    if len(lines) < 3:
        logger.error("borrador.txt muy corto (menos de 3 líneas)")
        return False
    primera = lines[0]

    # Formato Telegram (único aceptado)
    if primera.startswith("\U0001f4f0 INFORMATIVORAW"):
        tiene_secciones = any(
            any(emoji in line for emoji in [
                "\U0001f1e6\U0001f1f7",  # 🇦🇷 NACIONALES
                "\U0001f310",            # 🌐 INTERNACIONALES
                "\U0001f3db\ufe0f",      # 🏛️ PROVINCIAL / PROVINCIAL_AMBA
                "\U0001f4cd",            # 📍 ZONA OESTE
                "\u26bd",                # ⚽ DEPORTES
                "\U0001f50d",            # 🔍 VERIFICACION
                "\U0001f4f0",            # 📰 GENERAL
            ])
            for line in lines
        )
        if not tiene_secciones:
            logger.error("borrador.txt no contiene secciones con emojis")
            return False
        return True

    logger.error("borrador.txt no parece un pasquin (formato no reconocido)")
    logger.error("  Primer línea: %s", primera[:80])
    logger.error("  Formato aceptado: 📰 INFORMATIVORAW")
    return False


def main():
    import argparse

    parser = argparse.ArgumentParser(description="Publica el pasquin en Telegram + archivo + GitHub Pages")
    parser.add_argument("--preview", action="store_true", help="Solo muestra el borrador sin publicar")
    parser.add_argument("--solo-telegram", action="store_true",
                        help="Solo publica en Telegram, sin archivar ni GitHub Pages ni git push")
    args = parser.parse_args()

    # --- 1) Leer borrador ---
    if not os.path.exists(BORRADOR_PATH):
        logger.error("No se encuentra borrador.txt")
        logger.error("Primero generalo con: /pasquin --save")
        sys.exit(1)

    with open(BORRADOR_PATH, "r", encoding="utf-8") as f:
        pasquin_text = f.read()

    # Filtrar líneas de metadata que se cuelan desde formatear_pasquin.py
    lineas_filtradas = [
        line for line in pasquin_text.split("\n")
        if not line.startswith("Pasquin:") and not line.startswith("\u2713")
    ]
    pasquin_text = "\n".join(lineas_filtradas).strip()

    if not pasquin_text:
        logger.error("borrador.txt está vacío")
        sys.exit(1)

    if not validar_pasquin(pasquin_text):
        respuesta = input("  ¿Publicar de todas formas? [s/N]: ")
        if respuesta.lower() != "s":
            sys.exit(1)

    if args.preview:
        print(pasquin_text)
        print(f"\n--- {len(pasquin_text)} caracteres ---")
        return

    today = datetime.now()
    date_str = format_date_es(today)
    date_iso = today.strftime("%Y-%m-%d")

    # --- 2) Telegram ---
    token = load_token()
    chat_id = load_chat_id()

    if not chat_id:
        print("chat_id no configurado. Resolviendo...")
        chat_id = resolve_chat_id(token)
        if chat_id:
            save_chat_id(chat_id)
        else:
            logger.error("No se pudo resolver el chat_id.")
            logger.error("  Alternativa: enviale el link del canal a @username_to_id_bot")
            logger.error("  y poné el ID numérico en chat_id.txt")
            sys.exit(1)

    telegram_ok = send_telegram(token, chat_id, pasquin_text)
    if not telegram_ok:
        logger.warning("No se pudo publicar en Telegram.")
        respuesta = input("  ¿Querés continuar igual (archivar + git)? [s/N]: ")
        if respuesta.lower() != "s":
            sys.exit(1)

    # --- 2b) Segundo mensaje (clima + fuentes + cierre ANCLA) ---
    segundo_text = ""
    if os.path.exists(SEGUNDO_MENSAJE_PATH):
        with open(SEGUNDO_MENSAJE_PATH, "r", encoding="utf-8") as f:
            segundo_text = f.read().strip()
    # Fallback: cierre.txt legacy
    if not segundo_text and os.path.exists(CIERRE_PATH):
        with open(CIERRE_PATH, "r", encoding="utf-8") as f:
            segundo_text = f.read().strip()
    # Auto-generar si no hay segundo mensaje (issue #10)
    if not segundo_text:
        try:
            from clima_smn import generar_bloque_clima
            clima = generar_bloque_clima()
            if clima:
                partes = [clima, "\u2501" * 37, "",
                          "\U0001f4e2 INFORMATIVORAW",
                          "Informaci\u00f3n cruda para gente cocida", "",
                          "\U0001f517 Telegram: t.me/INFORMATIVORAW",
                          "\U0001f4f1 WhatsApp: https://chat.whatsapp.com/INFORMATIVORAW", "",
                          "\u2615 Apoy\u00e1 este proyecto:",
                          "   Mercado Pago: MP_ALIAS_PLACEHOLDER",
                          "   Mandanos el comprobante y activamos tu membres\u00eda", "",
                          "Reproduzca esta informaci\u00f3n, comp\u00e1rtala, reenv\u00edela, "
                          "p\u00f3ngala a circular por todos los medios a su alcance.",
                          "Nueve de cada diez est\u00e1n esperando este informativo.",
                          "El terror se basa en la incomunicaci\u00f3n. Rompa el aislamiento."]
                segundo_text = "\n".join(partes)
                logger.info("Segundo mensaje auto-generado desde clima_smn.py")
        except Exception as e:
            logger.warning("No se pudo auto-generar segundo mensaje: %s", e)
    if segundo_text:
        segundo_ok = send_telegram(token, chat_id, segundo_text)
        if not segundo_ok:
            logger.warning("No se pudo enviar el segundo mensaje.")
        else:
            logger.info("Segundo mensaje enviado (clima + fuentes + cierre ANCLA)")
        # Limpiar después de enviar
        with open(SEGUNDO_MENSAJE_PATH, "w", encoding="utf-8") as f:
            f.write("")
        with open(CIERRE_PATH, "w", encoding="utf-8") as f:
            f.write("")

    # --- 3) Archivar ---
    if not args.solo_telegram:
        archive_pasquin(pasquin_text, date_str)

    # --- 4) GitHub Pages ---
    if not args.solo_telegram:
        update_docs(pasquin_text, date_str)
        update_archive_index()

    # --- 5) Git push ---
    if not args.solo_telegram:
        git_push()

    # --- 6) Limpiar borrador ---
    if not args.solo_telegram:
        with open(BORRADOR_PATH, "w", encoding="utf-8") as f:
            f.write("")
        logger.info("borrador.txt limpiado (listo para la próxima)")
        logger.info("Publicación completa — %s", date_iso)
    else:
        logger.info("Publicado solo en Telegram. El borrador queda en borrador.txt para re-publish.")


if __name__ == "__main__":
    main()
