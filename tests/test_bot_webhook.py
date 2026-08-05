"""Tests para bot_webhook.py — endpoint FastAPI para webhook de Telegram."""

import sys
import os
from unittest.mock import patch, MagicMock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "publisher"))

import pytest

# Verificar si fastapi está disponible
try:
    import fastapi  # noqa: F401
    HAS_FASTAPI = True
except ImportError:
    HAS_FASTAPI = False

# Solo importar bot_webhook si fastapi está disponible (evita ModuleNotFoundError
# irrecuperable antes de que skipif pueda actuar)
if HAS_FASTAPI:
    import bot_webhook  # noqa: F811


@pytest.mark.skipif(not HAS_FASTAPI, reason="fastapi no instalado")
class TestWebhookApp:
    def test_health_route(self):
        routes = [r.path for r in bot_webhook.app.routes]
        assert "/health" in routes

    def test_webhook_route(self):
        routes = [r.path for r in bot_webhook.app.routes]
        assert "/webhook" in routes

    def test_app_title(self):
        assert bot_webhook.app.title == "InformativoRaw Webhook"


@pytest.mark.skipif(not HAS_FASTAPI, reason="fastapi no instalado")
class TestTokenLoading:
    @patch("bot_webhook.os.environ.get", return_value=None)
    def test_load_token_missing_raises(self, mock_get):
        """Sin TELEGRAM_TOKEN, load_token() lanza RuntimeError."""
        with pytest.raises(RuntimeError, match="TELEGRAM_TOKEN no configurado"):
            bot_webhook.load_token()

    @patch("bot_webhook.os.environ.get", return_value="env_token_abc")
    def test_load_token_from_env(self, mock_environ):
        """TELEGRAM_TOKEN env var tiene prioridad."""
        token = bot_webhook.load_token()
        assert token == "env_token_abc"
