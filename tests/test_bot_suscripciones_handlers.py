"""Tests para handlers asincrónicos de bot_suscripciones.py.

Cubre los 6 CommandHandler/MessageHandler:
  - start
  - detectar_mail
  - recibir_comprobante (photo + document)
  - activar
  - rechazar
  - listar

Usa MagicMock para todo (no requiere python-telegram-bot instalado).
"""

import os
import sys
from unittest.mock import patch, MagicMock, AsyncMock, mock_open

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "publisher"))

pytestmark = pytest.mark.asyncio

# ── Helpers para construir mocks de Update/Context ────────────────────────


def _make_update(
    text: str = "",
    user_id: int = 12345,
    username: str = "testuser",
    chat_id: int = 99999,
    photo: bool = False,
    document: bool = False,
    doc_file_name: str | None = None,
) -> MagicMock:
    """Crea un MagicMock que simula un Update de Telegram."""
    update = MagicMock()
    update.message = MagicMock()
    update.message.text = text
    update.message.reply_text = AsyncMock()
    update.effective_user = MagicMock()
    update.effective_user.id = user_id
    update.effective_user.username = username
    update.effective_chat = MagicMock()
    update.effective_chat.id = chat_id

    if photo:
        photo_obj = MagicMock()
        photo_obj.get_file = AsyncMock()
        file_obj = MagicMock()
        file_obj.download_to_drive = AsyncMock()
        photo_obj[-1] = photo_obj
        photo_obj.get_file.return_value = file_obj
        update.message.photo = [photo_obj]
        update.message.document = None
    else:
        update.message.photo = None

    if document:
        doc_obj = MagicMock()
        doc_obj.get_file = AsyncMock()
        file_obj = MagicMock()
        file_obj.download_to_drive = AsyncMock()
        doc_obj.get_file.return_value = file_obj
        doc_obj.file_name = doc_file_name or "comprobante.pdf"
        update.message.document = doc_obj
    else:
        update.message.document = None

    return update


def _make_context() -> MagicMock:
    """Crea un MagicMock que simula un Context de Telegram."""
    context = MagicMock()
    context.user_data = {}
    context.bot = MagicMock()
    context.bot.send_message = AsyncMock()
    context.bot.send_photo = AsyncMock()
    return context


# ── Tests ─────────────────────────────────────────────────────────────────


class TestStart:
    """Tests para start() — /start handler."""

    @patch("bot_suscripciones.is_admin", return_value=True)
    @patch("bot_suscripciones.save_admin_chat_id")
    async def test_admin_path(self, mock_save, mock_is_admin):
        """Admin que manda /start → se registra su chat_id."""
        from bot_suscripciones import start

        update = _make_update(chat_id=777)
        context = _make_context()
        await start(update, context)

        mock_save.assert_called_once_with(777)
        update.message.reply_text.assert_awaited_once()
        reply = update.message.reply_text.call_args[0][0]
        assert "admin" in reply.lower()

    @patch("bot_suscripciones.is_admin", return_value=False)
    async def test_user_path(self, mock_is_admin):
        """Usuario normal que manda /start → mensaje de bienvenida."""
        from bot_suscripciones import start

        update = _make_update()
        context = _make_context()
        await start(update, context)

        update.message.reply_text.assert_awaited_once()
        reply = update.message.reply_text.call_args[0][0]
        assert "Bienvenide" in reply
        assert "$2600" in reply


class TestDetectarMail:
    """Tests para detectar_mail() — MessageHandler de texto."""

    @patch("bot_suscripciones.is_admin", return_value=True)
    @patch("bot_suscripciones.save_admin_chat_id")
    async def test_admin_path(self, mock_save, mock_is_admin):
        """Admin manda texto → se registra chat_id."""
        from bot_suscripciones import detectar_mail

        update = _make_update(text="hola admin")
        context = _make_context()
        await detectar_mail(update, context)

        mock_save.assert_called_once()
        update.message.reply_text.assert_awaited_once()

    @patch("bot_suscripciones.is_admin", return_value=False)
    @patch("bot_suscripciones.check_rate_limit", return_value=True)
    @patch("bot_suscripciones.register_attempt")
    @patch("bot_suscripciones.get_suscriptor_por_user_id", return_value=None)
    async def test_registro_mail_exitoso(
        self,
        mock_get_sus,
        mock_register,
        mock_ratelimit,
        mock_is_admin,
    ):
        """Usuario manda un mail valido → se guarda en user_data, pide comprobante."""
        from bot_suscripciones import detectar_mail

        update = _make_update(text="usuario@ejemplo.com", user_id=111)
        context = _make_context()
        await detectar_mail(update, context)

        # El mail se guarda en user_data (guardar_suscriptor se llama en
        # recibir_comprobante, no aca)
        assert context.user_data.get("email") == "usuario@ejemplo.com"
        update.message.reply_text.assert_awaited_once()
        reply = update.message.reply_text.call_args[0][0]
        assert "comprobante" in reply.lower()

    @patch("bot_suscripciones.is_admin", return_value=False)
    @patch("bot_suscripciones.check_rate_limit", return_value=False)
    async def test_rate_limited(self, mock_ratelimit, mock_is_admin):
        """Rate limit activo → mensaje de espera."""
        from bot_suscripciones import detectar_mail

        update = _make_update(text="usuario@ejemplo.com")
        context = _make_context()
        await detectar_mail(update, context)

        update.message.reply_text.assert_awaited_once()
        reply = update.message.reply_text.call_args[0][0]
        assert "Esperá" in reply

    @patch("bot_suscripciones.is_admin", return_value=False)
    @patch("bot_suscripciones.check_rate_limit", return_value=True)
    @patch("bot_suscripciones.register_attempt")
    @patch("bot_suscripciones.get_suscriptor_por_user_id")
    @patch("bot_suscripciones.es_frase_magica", return_value=True)
    @patch("bot_suscripciones.set_esperando_confirmacion")
    @patch("bot_suscripciones._notify_admin_async", new_callable=AsyncMock)
    async def test_tier5_frase_magica(
        self,
        mock_notify,
        mock_set_espera,
        mock_frase,
        mock_get_sus,
        mock_register,
        mock_ratelimit,
        mock_is_admin,
    ):
        """Tier 5: usuario manda frase magica → pasa filtro."""
        from bot_suscripciones import detectar_mail

        # Simular suscriptor existente en tier 5
        mock_get_sus.return_value = (1, "usr@e.com", "pendiente_activacion", 2000, True)

        update = _make_update(text="si quiero")
        context = _make_context()
        await detectar_mail(update, context)

        mock_set_espera.assert_called_once_with(1, 0)
        mock_notify.assert_awaited_once()
        update.message.reply_text.assert_awaited_once()


class TestRecibirComprobante:
    """Tests para recibir_comprobante() — MessageHandler de photo/document."""

    @patch("bot_suscripciones.is_admin", return_value=False)
    @patch("bot_suscripciones.check_rate_limit", return_value=True)
    @patch("bot_suscripciones.register_attempt")
    async def test_sin_email(self, mock_register, mock_ratelimit, mock_is_admin):
        """Usuario manda foto sin haber registrado mail → pide mail primero."""
        from bot_suscripciones import recibir_comprobante

        update = _make_update(photo=True)
        context = _make_context()
        context.user_data = {}  # sin email
        await recibir_comprobante(update, context)

        update.message.reply_text.assert_awaited_once()
        reply = update.message.reply_text.call_args[0][0]
        assert "mail" in reply.lower()

    @patch("bot_suscripciones.is_admin", return_value=True)
    @patch("bot_suscripciones.save_admin_chat_id")
    async def test_admin_path(self, mock_save, mock_is_admin):
        """Admin manda foto → mensaje corto."""
        from bot_suscripciones import recibir_comprobante

        update = _make_update(photo=True)
        context = _make_context()
        await recibir_comprobante(update, context)

        mock_save.assert_called_once()
        update.message.reply_text.assert_awaited_once()

    @patch("bot_suscripciones.is_admin", return_value=False)
    @patch("bot_suscripciones.check_rate_limit", return_value=True)
    @patch("bot_suscripciones.register_attempt")
    @patch("bot_suscripciones.guardar_suscriptor", return_value=42)
    @patch("bot_suscripciones.load_admin_chat_id", return_value=888)
    @patch("bot_suscripciones.STALE_SENTINEL_FILE", "/tmp/test_stale")
    @patch("os.path.exists", return_value=True)
    @patch("os.remove")
    @patch("builtins.open", new_callable=mock_open, read_data=b"fake")
    async def test_comprobante_photo(
        self,
        mock_builtins_open,
        mock_remove,
        mock_exists,
        mock_load_admin,
        mock_guardar,
        mock_register,
        mock_ratelimit,
        mock_is_admin,
    ):
        """Usuario manda foto del comprobante → guarda, notifica admin."""
        from bot_suscripciones import recibir_comprobante

        update = _make_update(photo=True, user_id=111)
        context = _make_context()
        context.user_data = {"email": "usr@ejemplo.com"}
        await recibir_comprobante(update, context)

        mock_guardar.assert_called_once()
        update.message.reply_text.assert_awaited_once()
        reply = update.message.reply_text.call_args[0][0]
        assert "Recibimos" in reply
        context.bot.send_photo.assert_awaited_once()


class TestActivar:
    """Tests para activar() — /activar command."""

    # Tupla de 7 elementos como devuelve la BD:
    # (id, telegram_user_id, telegram_username, mail, estado, monto, esperando_confirmacion)
    _SUSCRIPTOR_ROW = (1, 111, "@usr", "usr@e.com", "pendiente", 2600, 0)

    @patch("bot_suscripciones.is_admin", return_value=True)
    @patch("bot_suscripciones.activar_suscriptor")
    @patch("bot_suscripciones.actualizar_monto")
    @patch("bot_suscripciones.get_suscriptor_por_id", return_value=_SUSCRIPTOR_ROW)
    async def test_activar_sin_monto(
        self, mock_get, mock_actualizar, mock_activar, mock_is_admin
    ):
        """Admin activa sin monto → default 2600."""
        from bot_suscripciones import activar

        update = _make_update(text="/activar 1")
        context = _make_context()
        context.args = ["1"]
        await activar(update, context)

        mock_activar.assert_called_once()
        update.message.reply_text.assert_awaited_once()
        reply = update.message.reply_text.call_args[0][0]
        assert "activado" in reply.lower()

    @patch("bot_suscripciones.is_admin", return_value=True)
    @patch("bot_suscripciones.activar_suscriptor")
    @patch("bot_suscripciones.actualizar_monto")
    @patch("bot_suscripciones.get_suscriptor_por_id", return_value=_SUSCRIPTOR_ROW)
    async def test_activar_con_monto(
        self, mock_get, mock_actualizar, mock_activar, mock_is_admin
    ):
        """Admin activa con monto custom."""
        from bot_suscripciones import activar

        update = _make_update(text="/activar 1 1500")
        context = _make_context()
        context.args = ["1", "1500"]
        await activar(update, context)

        update.message.reply_text.assert_awaited_once()
        reply = update.message.reply_text.call_args[0][0]
        assert "1500" in reply

    @patch("bot_suscripciones.is_admin", return_value=False)
    async def test_no_admin(self, mock_is_admin):
        """Usuario no admin recibe mensaje de 'no tenés permiso'."""
        from bot_suscripciones import activar

        update = _make_update(text="/activar 1")
        context = _make_context()
        await activar(update, context)

        update.message.reply_text.assert_awaited_once()
        reply = update.message.reply_text.call_args[0][0]
        assert "permiso" in reply.lower()


class TestRechazar:
    """Tests para rechazar() — /rechazar command."""

    _SUSCRIPTOR_ROW = (1, 111, "@usr", "usr@e.com", "pendiente", 100, 0)

    @patch("bot_suscripciones.is_admin", return_value=True)
    @patch("bot_suscripciones.rechazar_suscriptor")
    @patch("bot_suscripciones.actualizar_monto")
    @patch("bot_suscripciones.get_suscriptor_por_id", return_value=_SUSCRIPTOR_ROW)
    @patch("bot_suscripciones.get_tier_message", return_value="Mensaje de rechazo")
    @patch("bot_suscripciones.get_tier", return_value=1)
    async def test_rechazo_tier1(
        self, mock_tier, mock_msg, mock_get, mock_actualizar, mock_rechazar, mock_is_admin
    ):
        """Admin rechaza monto $100 → tier 1, mensaje filoso."""
        from bot_suscripciones import rechazar

        update = _make_update(text="/rechazar 1 100")
        context = _make_context()
        context.args = ["1", "100"]
        await rechazar(update, context)

        mock_rechazar.assert_called_once_with(1)
        update.message.reply_text.assert_awaited_once()
        assert mock_msg.call_args[0][0] == 1

    @patch("bot_suscripciones.is_admin", return_value=False)
    async def test_no_admin(self, mock_is_admin):
        """Usuario no admin recibe mensaje de 'no tenés permiso'."""
        from bot_suscripciones import rechazar

        update = _make_update(text="/rechazar 1 100")
        context = _make_context()
        await rechazar(update, context)

        update.message.reply_text.assert_awaited_once()
        reply = update.message.reply_text.call_args[0][0]
        assert "permiso" in reply.lower()


class TestListar:
    """Tests para listar() — /listar command.
    
    Nota: listar() usa sqlite3.connect() directamente, no un helper.
    Mockeamos la conexion.
    """

    def _mock_db_rows(self, rows: list):
        """Crea un mock de sqlite3.connect que devuelve rows."""
        mock_conn = MagicMock()
        mock_cur = MagicMock()
        mock_cur.fetchall.return_value = rows
        mock_conn.execute.return_value = mock_cur
        return patch("bot_suscripciones.sqlite3.connect", return_value=mock_conn)

    @patch("bot_suscripciones.is_admin", return_value=True)
    async def test_listar_con_suscriptores(self, mock_is_admin):
        """Admin lista suscriptores activos."""
        from bot_suscripciones import listar

        rows = [
            (1, "@user1", "a@b.com", "activo", 2600, "2026-06-01"),
            (2, "@user2", "c@d.com", "pendiente_activacion", 1500, "2026-06-02"),
        ]

        with self._mock_db_rows(rows):
            update = _make_update(text="/listar")
            context = _make_context()
            await listar(update, context)

        update.message.reply_text.assert_awaited_once()
        reply = update.message.reply_text.call_args[0][0]
        assert "@user1" in reply
        assert "@user2" in reply
        assert "✅" in reply  # emoji para activo
        assert "⏳" in reply  # emoji para pendiente_activacion

    @patch("bot_suscripciones.is_admin", return_value=True)
    async def test_listar_vacio(self, mock_is_admin):
        """Admin lista sin suscriptores."""
        from bot_suscripciones import listar

        with self._mock_db_rows([]):
            update = _make_update(text="/listar")
            context = _make_context()
            await listar(update, context)

        update.message.reply_text.assert_awaited_once()
        reply = update.message.reply_text.call_args[0][0]
        assert "no hay" in reply.lower()

    @patch("bot_suscripciones.is_admin", return_value=False)
    async def test_no_admin(self, mock_is_admin):
        """Usuario no admin → no responde."""
        from bot_suscripciones import listar

        update = _make_update(text="/listar")
        context = _make_context()
        await listar(update, context)

        update.message.reply_text.assert_not_awaited()
