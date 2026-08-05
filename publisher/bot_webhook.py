#!/usr/bin/env python3
"""Webhook endpoint para el bot de suscripciones.

Alternativa a polling para entornos con dominio público o ngrok.

Uso:
    pip install fastapi uvicorn python-telegram-bot
    python3 bot_webhook.py [--port 8443]

Configuración vía environ:
    TELEGRAM_TOKEN  — token del bot (variable de entorno)
    WEBHOOK_URL     — URL pública donde escucha este servidor
                      (ej: https://midominio.com/webhook)
"""

import asyncio
import json
import logging
import os
import sys
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
_app_instance: Application | None = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Lifespan manager: startup (yield) and shutdown (after yield)."""
    # Startup — nada que inicializar acá, se hace lazy en get_app()
    yield
    # Shutdown
    global _app_instance
    if _app_instance:
        await _app_instance.shutdown()


app = FastAPI(title="InformativoRaw Webhook", lifespan=lifespan)
logger = logging.getLogger("bot_webhook")


def load_token() -> str:
    token = os.environ.get("TELEGRAM_TOKEN")
    if token:
        return token
    raise RuntimeError("TELEGRAM_TOKEN no configurado")


# Importar bot handlers
from bot_suscripciones import (
    init_db,
    start,
    activar,
    rechazar,
    listar,
    recibir_comprobante,
    detectar_mail,
    error_handler,
)

from telegram import Update
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    filters,
)


async def get_app() -> Application:
    global _app_instance
    if _app_instance is not None:
        return _app_instance

    init_db()
    token = load_token()

    from telegram.request import HTTPXRequest
    request = HTTPXRequest(connect_timeout=30, read_timeout=30, write_timeout=30)
    app_bot = Application.builder().token(token).request(request).build()

    app_bot.add_handler(CommandHandler("start", start))
    app_bot.add_handler(CommandHandler("activar", activar))
    app_bot.add_handler(CommandHandler("rechazar", rechazar))
    app_bot.add_handler(CommandHandler("listar", listar))
    app_bot.add_handler(MessageHandler(filters.PHOTO | filters.Document.ALL, recibir_comprobante))
    app_bot.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, detectar_mail))
    app_bot.add_error_handler(error_handler)

    await app_bot.initialize()
    _app_instance = app_bot
    return app_bot


@app.post("/webhook")
async def webhook(request: Request):
    """Endpoint que recibe updates de Telegram."""
    try:
        body = await request.body()
        data = json.loads(body)
    except Exception as e:
        logger.error("Error parseando request: %s", e)
        return Response(status_code=400)

    app_bot = await get_app()
    update = Update.de_json(data, app_bot.bot)

    if update is None:
        return Response(status_code=400)

    try:
        await app_bot.process_update(update)
    except Exception as e:
        logger.error("Error procesando update: %s", e)
        # 200 para que Telegram no reintente
        return Response(status_code=200)

    return Response(status_code=200)


@app.get("/health")
async def health():
    return {"status": "ok"}


def main():
    import argparse
    import uvicorn

    parser = argparse.ArgumentParser(description="InformativoRaw Webhook")
    parser.add_argument("--port", type=int, default=8443, help="Puerto (default: 8443)")
    parser.add_argument("--host", default="0.0.0.0", help="Host (default: 0.0.0.0)")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO)
    logger.info("Iniciando webhook en %s:%s", args.host, args.port)

    webhook_url = os.environ.get("WEBHOOK_URL")
    if webhook_url:
        logger.info("WEBHOOK_URL configurada: %s", webhook_url)
        logger.info("Configurá el webhook de Telegram apuntando a: %s/webhook", webhook_url)

    uvicorn.run(app, host=args.host, port=args.port)


if __name__ == "__main__":
    main()
