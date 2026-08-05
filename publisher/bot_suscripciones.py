#!/usr/bin/env python3
"""Bot de Telegram para suscripciones a InformativoRaw.

Flujo sin comandos:
  1. Usuario manda mail → bot lo detecta con regex, pide comprobante
  2. Usuario manda foto del comprobante → bot guarda, avisa al admin
  3. Admin ve la foto, evalúa el monto y decide:
       /activar <id> [monto]  → activa membresía (monto opcional, default 2600)
       /rechazar <id> <monto> → rechaza y el bot responde según tier

Tiers de rechazo automático:
  Tier 1  ($1-$100)    → mensaje filoso
  Tier 2  ($101-$500)  → firme
  Tier 3  ($501-$1000) → recordatorio directo
  Tier 4  ($1001-$1500)→ recordatorio suave
  Tier 5  ($1501-$2599)→ flujo especial: pregunta si quiere continuar igual
  Tier 6  ($2600+)     → no aplica rechazo, activación normal

Requiere: python-telegram-bot (pip install python-telegram-bot)
Token: TELEGRAM_TOKEN (el mismo que el bot del canal, variable de entorno)
"""

import logging
import os
import re
import sqlite3
import sys
import unicodedata
from datetime import datetime

from telegram import Update
from telegram.ext import (
    Application,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

logger = logging.getLogger(__name__)

# ── Rutas ────────────────────────────────────────────────────────────────────
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "..", "noticias.db")  # misma BD del proyecto
COMPROBANTES_DIR = os.path.join(BASE_DIR, "comprobantes")
ADMIN_FILE = os.path.join(BASE_DIR, "admin_chat_id.txt")

# ── Config ───────────────────────────────────────────────────────────────────
ADMIN_USERNAME = "ADMIN_USERNAME"      # @admin, configurable
MP_ALIAS = "MP_ALIAS_PLACEHOLDER"         # alias de Mercado Pago
NEWSLETTER_INFO = (
    "Newsletter para Gente BIP (Bery Important People) "
    "+ Newsletter Mensual con análisis, contexto "
    "y verificación de datos"
)

# Regex para detectar emails
EMAIL_RE = re.compile(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}")

# ── Tiers de rechazo ─────────────────────────────────────────────────────────

TIER_1_MAX = 100
TIER_2_MAX = 500
TIER_3_MAX = 1000
TIER_4_MAX = 1500
TIER_5_MAX = 2599  # menor a 2600


def get_tier(monto: int) -> int:
    """Devuelve el tier (1-6) según el monto en ARS."""
    if monto <= 0:
        return 1
    if monto <= TIER_1_MAX:
        return 1
    if monto <= TIER_2_MAX:
        return 2
    if monto <= TIER_3_MAX:
        return 3
    if monto <= TIER_4_MAX:
        return 4
    if monto <= TIER_5_MAX:
        return 5
    return 6  # $2600+


def get_tier_message(tier: int) -> str:
    """Devuelve el mensaje de rechazo para cada tier.

    Siempre agrega el pie sobre devolución al final.
    """
    pie = (
        "\n\n(Montos mayores a $100 serán devueltos. "
        "De $100 para abajo, papita pa'l loro.)"
    )

    mensajes = {
        1: (
            "Con $1 no alcanza ni para el café, amigue. "
            "El canal es gratis, la membresía es para bancar el proyecto. "
            "Si en algún momento podés, estás invitade a sumarte."
        ),
        2: (
            "Gracias por el gesto. Pero esto no cubre ni cerca el costo "
            "del newsletter. Si querés ayudar, la membresía arranca en "
            "$2600. Si querés completar la diferencia, escribinos."
        ),
        3: (
            "Gracias por el aporte. Solo para que sepas: la suscripción "
            "mínima es de $2600. Si querés completar la diferencia, "
            "aceptamos sin problema. Si no, te devolvemos la plata."
        ),
        4: (
            "Gracias. Te recordamos que la membresía arranca en $2600. "
            "Si podés completarlo, genial. Si no, te devolvemos sin problema."
        ),
    }

    msg = mensajes.get(tier)
    if msg:
        return msg + pie

    # Tier 5 y 6 tienen mensajes especiales (no se rechazan así nomás)
    return ""


def get_tier_5_pregunta(monto: int) -> str:
    """Mensaje para tier 5: pregunta si quiere continuar con ese monto."""
    return (
        f"Gracias por el aporte de ${monto}. La membresía "
        f"arranca en $2600, ¿querés continuar con este monto igual?"
    )


def get_tier_5_aceptado() -> str:
    """Usuario confirmó que es su máximo."""
    return (
        "Buenísimo, tu mensaje pasó el filtro. Se lo mandamos "
        "al admin, esperá su respuesta."
    )


def get_tier_5_rechazado() -> str:
    """Usuario no confirmó → se rechaza."""
    return (
        "El mínimo es de $2600. Te vamos a devolver la plata, "
        "cualquier cosa escribinos."
    )


FRASES_MAGICAS = [
    "es al unico monto que llego",
    "es al unico monto que llegó",
    "es todo lo que tengo",
    "es todo lo que puedo",
    "no puedo pagar mas",
]


def _normalize(text: str) -> str:
    """Saca acentos y diacríticos, pasa a minúscula."""
    nfkd = unicodedata.normalize("NFKD", text)
    return "".join(c for c in nfkd if not unicodedata.combining(c)).lower().strip()


def es_frase_magica(texto: str) -> bool:
    """Chequea si el texto matchea alguna frase mágica.

    Case insensitive, ignora acentos, puntuación al final.
    """
    if not texto or not texto.strip():
        return False
    t = _normalize(texto).rstrip(".!?,")
    if not t:
        return False
    for frase in FRASES_MAGICAS:
        f = _normalize(frase)
        if t == f:
            return True
        # Una contenida en la otra (permite palabras extra)
        if f in t or t in f:
            return True
        # Match aproximado
        if abs(len(t) - len(f)) <= 5 and t.startswith(f[:8]) and t.endswith(f[-8:]):
            return True
    return False


# ── Base de datos ────────────────────────────────────────────────────────────

def init_db():
    """Crea las tablas necesarias si no existen, migra columnas nuevas."""
    conn = sqlite3.connect(DB_PATH)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS suscriptores (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            telegram_user_id INTEGER NOT NULL,
            telegram_username TEXT,
            mail TEXT NOT NULL,
            comprobante_path TEXT,
            estado TEXT DEFAULT 'pendiente_activacion',
            monto INTEGER,
            esperando_confirmacion INTEGER DEFAULT 0,
            created_at TEXT DEFAULT (datetime('now')),
            activado_at TEXT
        )
    """)
    # Tabla para rate limiting por usuario
    conn.execute("""
        CREATE TABLE IF NOT EXISTS suscripciones_intentos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            telegram_user_id INTEGER NOT NULL,
            timestamp TEXT DEFAULT (datetime('now'))
        )
    """)
    # Tabla para feedback de artículos (T2 — filter feedback)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS feedback (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            telegram_user_id INTEGER,
            url TEXT NOT NULL,
            razon TEXT,
            created_at TEXT DEFAULT (datetime('now'))
        )
    """)
    # Migración: agregar columnas si no existen (SQLite no tiene IF NOT EXISTS para ALTER)
    for col_sql in [
        "ALTER TABLE suscriptores ADD COLUMN monto INTEGER",
        "ALTER TABLE suscriptores ADD COLUMN esperando_confirmacion INTEGER DEFAULT 0",
    ]:
        try:
            conn.execute(col_sql)
        except sqlite3.OperationalError:
            pass  # ya existe
    conn.commit()
    conn.close()


def guardar_suscriptor(user_id, username, mail, comprobante_path):
    """Guarda un nuevo suscriptor en la BD."""
    conn = sqlite3.connect(DB_PATH)
    conn.execute(
        """INSERT INTO suscriptores
           (telegram_user_id, telegram_username, mail, comprobante_path, estado)
           VALUES (?, ?, ?, ?, 'pendiente_activacion')""",
        (user_id, username, mail, comprobante_path),
    )
    conn.commit()
    suscriptor_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
    conn.close()
    return suscriptor_id


def actualizar_monto(suscriptor_id, monto: int):
    """Actualiza el monto del suscriptor."""
    conn = sqlite3.connect(DB_PATH)
    conn.execute("UPDATE suscriptores SET monto = ? WHERE id = ?", (monto, suscriptor_id))
    conn.commit()
    conn.close()


def activar_suscriptor(suscriptor_id):
    """Activa un suscriptor (cambia estado a 'activo')."""
    conn = sqlite3.connect(DB_PATH)
    conn.execute(
        "UPDATE suscriptores SET estado = 'activo', activado_at = datetime('now'), esperando_confirmacion = 0 WHERE id = ?",
        (suscriptor_id,),
    )
    conn.commit()
    conn.close()


def rechazar_suscriptor(suscriptor_id):
    """Marca un suscriptor como rechazado."""
    conn = sqlite3.connect(DB_PATH)
    conn.execute(
        "UPDATE suscriptores SET estado = 'rechazado', esperando_confirmacion = 0 WHERE id = ?",
        (suscriptor_id,),
    )
    conn.commit()
    conn.close()


def set_esperando_confirmacion(suscriptor_id, valor: bool):
    """Marca si estamos esperando confirmación del usuario (tier 5)."""
    conn = sqlite3.connect(DB_PATH)
    conn.execute(
        "UPDATE suscriptores SET esperando_confirmacion = ? WHERE id = ?",
        (1 if valor else 0, suscriptor_id),
    )
    conn.commit()
    conn.close()


def get_suscriptor_por_id(suscriptor_id):
    """Devuelve datos completos de un suscriptor."""
    conn = sqlite3.connect(DB_PATH)
    cur = conn.execute(
        """SELECT id, telegram_user_id, telegram_username, mail, estado, monto,
                  esperando_confirmacion
           FROM suscriptores WHERE id = ?""",
        (suscriptor_id,),
    )
    row = cur.fetchone()
    conn.close()
    return row


def get_suscriptor_por_user_id(user_id):
    """Devuelve el suscriptor activo más reciente para un user_id, o None."""
    conn = sqlite3.connect(DB_PATH)
    cur = conn.execute(
        """SELECT id, mail, estado, monto, esperando_confirmacion
           FROM suscriptores WHERE telegram_user_id = ?
           ORDER BY id DESC LIMIT 1""",
        (user_id,),
    )
    row = cur.fetchone()
    conn.close()
    return row


# ── Rate limiting ─────────────────────────────────────────────────────────────

RATE_LIMIT_MAX_ATTEMPTS = 3
RATE_LIMIT_WINDOW_HOURS = 1


def check_rate_limit(user_id: int) -> bool:
    """Chequea si el usuario excedió el límite de intentos.

    Returns:
        True si puede pasar, False si está rate-limited.
    """
    conn = sqlite3.connect(DB_PATH)
    # Limpiar intentos expirados
    conn.execute(
        """DELETE FROM suscripciones_intentos
           WHERE timestamp < datetime('now', ?)""",
        (f"-{RATE_LIMIT_WINDOW_HOURS} hours",),
    )
    # Contar intentos recientes
    cur = conn.execute(
        """SELECT COUNT(*) FROM suscripciones_intentos
           WHERE telegram_user_id = ?
           AND timestamp >= datetime('now', ?)""",
        (user_id, f"-{RATE_LIMIT_WINDOW_HOURS} hours"),
    )
    count = cur.fetchone()[0]
    conn.close()
    return count < RATE_LIMIT_MAX_ATTEMPTS


def register_attempt(user_id: int):
    """Registra un intento de suscripción."""
    conn = sqlite3.connect(DB_PATH)
    conn.execute(
        "INSERT INTO suscripciones_intentos (telegram_user_id) VALUES (?)",
        (user_id,),
    )
    conn.commit()
    conn.close()


# ── Admin detection ──────────────────────────────────────────────────────────

STALE_SENTINEL_FILE = ADMIN_FILE + ".stale"


def load_admin_chat_id() -> int | None:
    """Carga el chat_id del admin desde archivo."""
    if os.path.exists(ADMIN_FILE):
        with open(ADMIN_FILE) as f:
            val = f.read().strip()
            if val:
                return int(val)
    return None


def save_admin_chat_id(chat_id: int):
    """Guarda el chat_id del admin y limpia marca de stale."""
    with open(ADMIN_FILE, "w") as f:
        f.write(str(chat_id))
    if os.path.exists(STALE_SENTINEL_FILE):
        os.remove(STALE_SENTINEL_FILE)


def is_admin_configured() -> bool:
    """Devuelve True si hay un chat_id de admin configurado."""
    return load_admin_chat_id() is not None


def mark_admin_stale():
    """Marca al admin como no-contactable (chat borrado / bot b0leado)."""
    with open(STALE_SENTINEL_FILE, "w") as f:
        f.write("1")


def is_admin_stale() -> bool:
    """Devuelve True si el admin fue marcado como no-contactable."""
    return os.path.exists(STALE_SENTINEL_FILE)


def is_admin(update: Update) -> bool:
    """Chequea si el usuario que mandó el mensaje es el admin."""
    user = update.effective_user
    if not user:
        return False
    return user.username and user.username.lower() == ADMIN_USERNAME


async def _notify_admin_async(context, text: str, parse_mode: str = "Markdown"):
    """Envía un mensaje de texto al admin. Marca stale si falla."""
    admin_chat_id = load_admin_chat_id()
    if not admin_chat_id:
        logger.warning("Admin no configurado — no se pudo enviar notificación")
        return
    try:
        await context.bot.send_message(
            chat_id=admin_chat_id,
            text=text,
            parse_mode=parse_mode,
        )
        # Si llegamos acá, admin contactable — limpiar stale si existía
        if os.path.exists(STALE_SENTINEL_FILE):
            os.remove(STALE_SENTINEL_FILE)
    except Exception:
        mark_admin_stale()
        logger.warning("Admin chat_id stale — no se pudo enviar notificación")


# ── Handlers ─────────────────────────────────────────────────────────────────

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Mensaje de bienvenida cuando alguien manda /start."""
    if is_admin(update):
        save_admin_chat_id(update.effective_chat.id)
        await update.message.reply_text(
            "✅ Estás identificado como admin. Te van a llegar las "
            "notificaciones de nuevos suscriptores acá.\n\n"
            "Comandos:\n"
            "  /activar ID [monto]  — activar suscriptor\n"
            "  /rechazar ID monto   — rechazar con mensaje según tier\n"
            "  /listar              — ver todos los suscriptores"
        )
        return

    await update.message.reply_text(
        "👋 Bienvenide a InformativoRaw.\n\n"
        "Somos un sistema que junta noticias de más de 50 fuentes "
        "—agencias, medios zonales, comunitarios— y las muestra "
        "como son, con mirada popular y latinoamericana. "
        "La información es un derecho, no un privilegio. "
        "Software libre.\n\n"
        "Si querés recibir el contenido extra, tenemos una membresía "
        f"con el **Newsletter para Gente BIP** (Bery Important People) "
        "+ el Newsletter Mensual.\n\n"
        f"La suscripción es de $2600 por mes —o lo que consideres "
        "que vale este proyecto o que puedas aportar— y con eso "
        "ya estás ayudando a hacerlo crecer. El alias te lo damos "
        "cuando nos escribas.\n\n"
        "El proceso es simple:\n"
        "1️⃣ Mandanos tu mail\n"
        "2️⃣ Mandanos la captura del comprobante\n"
        "3️⃣ Te activamos y arrancás\n\n"
        "Publicamos tres cosas:\n\n"
        "📰 **InformativoRaw** — el resumen diario con las noticias "
        "del día. Eso es libre, abierto, y se publica todos los días "
        "en este canal.\n\n"
        "🔍 **Me Enteré Por Twitter** — cuando encontramos un hilo "
        "que cuenta una historia que no se está contando en los "
        "medios, armamos una crónica con todo: lo que dice el hilo, "
        "lo que muestran las capturas y los videos, y lo que "
        "encontramos en otras fuentes.\n\n"
        "⚡ **Último momento** — lo que se cuela entre el "
        "InformativoRaw del viernes y el Newsletter para Gente BIP "
        "del sábado. Sale en el newsletter y también acá en el "
        "canal.\n\n"
        "📡 **InformativoRaw es de libre circulación.** "
        "Reproducilo, compartilo, modificalo a tu antojo. "
        "La información es un derecho, no un privilegio.\n\n"
        "El proceso es simple:\n"
        "1️⃣ Mandanos tu mail\n"
        "2️⃣ Mandanos la captura del comprobante\n"
        "3️⃣ Te activamos y arrancás\n\n"
        "Si no es lo que buscás, no pasa nada. "
        "El canal sigue estando abierto para todos."
    )


async def detectar_mail(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Detecta emails en mensajes de texto. También maneja tier 5."""
    # Si es el admin, registrar chat_id y no procesar como suscripción
    if is_admin(update):
        save_admin_chat_id(update.effective_chat.id)
        await update.message.reply_text(
            "✅ Admin activo.\n\n"
            "Comandos:\n"
            "  /activar ID [monto]  — activar suscriptor\n"
            "  /rechazar ID monto   — rechazar con mensaje según tier\n"
            "  /listar              — ver todos los suscriptores"
        )
        return

    text = update.message.text or ""
    user = update.effective_user

    # ── Rate limiting ────────────────────────────────────────────────
    if not check_rate_limit(user.id):
        await update.message.reply_text(
            "⏳ Ya hiciste varios intentos de suscripción en la última hora. "
            "Esperá un rato antes de volver a intentar."
        )
        return
    register_attempt(user.id)

    # ── Tier 5: esperando confirmación ───────────────────────────────
    suscriptor = get_suscriptor_por_user_id(user.id)
    if suscriptor:
        sid, mail, estado, monto, esperando = suscriptor
        if esperando and estado == "pendiente_activacion":
            if es_frase_magica(text):
                # Pasó el filtro
                set_esperando_confirmacion(sid, 0)

                # Notificar al admin
                try:
                    await _notify_admin_async(
                        context,
                        f"🔶 **Filtro superado — tier 5**\n\n"
                        f"**Suscriptor:** `{sid}`\n"
                        f"**Mail:** `{mail}`\n"
                        f"**Monto:** ${monto}\n"
                        f"**Respuesta:** \"{text.strip()[:200]}\"\n\n"
                        "El usuario confirmó que es su máximo. "
                        "Activá con `/activar` o ignorá.",
                    )
                except Exception:
                    pass  # ya loggeado por _notify_admin_async

                await update.message.reply_text(get_tier_5_aceptado())
            else:
                # No pasó
                rechazar_suscriptor(sid)
                await update.message.reply_text(get_tier_5_rechazado())

                # Notificar al admin
                try:
                    await _notify_admin_async(
                        context,
                        f"❌ **Tier 5 rechazado**\n\n"
                        f"**Suscriptor:** `{sid}`\n"
                        f"**Mail:** `{mail}`\n"
                        f"**Monto:** ${monto}\n"
                        f"**Respuesta:** \"{text.strip()[:200]}\"\n\n"
                        "No matcheó las frases mágicas. "
                        "Devolvé la plata por MP.",
                    )
                except Exception:
                    pass  # notificación admin no crítica
            return

    # ── Detección de mail normal ────────────────────────────────────
    match = EMAIL_RE.search(text)

    if not match:
        await update.message.reply_text(
            "👋 Gracias por escribir.\n\n"
            "Si querés sumarte a la membresía de InformativoRaw "
            "necesitamos:\n\n"
            f"1️⃣ Tu mail\n"
            f"2️⃣ La captura del comprobante de pago a Mercado Pago "
            f"(alias: {MP_ALIAS})\n\n"
            f"Incluye {NEWSLETTER_INFO}.\n\n"
            "Mandanos las dos cosas y te registramos."
        )
        return

    email = match.group(0)
    context.user_data["email"] = email

    await update.message.reply_text(
        f"📩 Recibimos tu mail ({email}).\n\n"
        f"Ahora mandanos la captura del comprobante de pago "
        f"a Mercado Pago (alias: {MP_ALIAS}) y con eso te "
        "registramos."
    )


async def recibir_comprobante(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Recibe la foto o PDF del comprobante."""
    if is_admin(update):
        save_admin_chat_id(update.effective_chat.id)
        await update.message.reply_text("✅ Recibido (admin).")
        return

    # Rate limiting
    user = update.effective_user
    if not check_rate_limit(user.id):
        await update.message.reply_text(
            "⏳ Ya hiciste varios intentos de suscripción en la última hora. "
            "Esperá un rato antes de volver a intentar."
        )
        return
    register_attempt(user.id)

    # Verificar que tenemos el mail primero
    email = context.user_data.get("email")

    if not email:
        await update.message.reply_text(
            "📸 Gracias por la imagen. Antes necesitamos tu mail "
            "para registrarte. Mandanos la dirección de correo "
            f"y el comprobante del pago a Mercado Pago ({MP_ALIAS}) "
            "y te activamos."
        )
        return

    # Tiene mail, ahora manda el comprobante → guardar
    user_id = user.id
    username = f"@{user.username}" if user.username else "sin username"
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

    # Photo o Document
    if update.message.photo:
        photo = update.message.photo[-1]  # la de mayor resolución
        file = await photo.get_file()
        ext = "jpg"
    elif update.message.document:
        doc = update.message.document
        file = await doc.get_file()
        orig_name = doc.file_name or "comprobante.pdf"
        ext = orig_name.rsplit(".", 1)[-1] if "." in orig_name else "pdf"
    else:
        return

    filename = f"{user_id}_{timestamp}.{ext}"
    filepath = os.path.join(COMPROBANTES_DIR, filename)
    await file.download_to_drive(filepath)

    # Guardar en BD
    suscriptor_id = guardar_suscriptor(user_id, username, email, filepath)
    context.user_data["suscriptor_id"] = suscriptor_id

    # Confirmar al usuario
    await update.message.reply_text(
        "🎉 Recibimos tu mail y el comprobante. En las próximas horas "
        "te confirmamos la activación de la membresía.\n\n"
        "Cualquier cosa, escribinos por acá. Bienvenide a InformativoRaw."
    )

    # ── Notificar al admin ───────────────────────────────────────────
    try:
        admin_chat_id = load_admin_chat_id()
        if admin_chat_id:
            monto_ayuda = (
                "\n\nDespués de ver el comprobante:\n"
                f"`/activar {suscriptor_id} 2600` — activar\n"
                f"`/activar {suscriptor_id} MONTO` — activar con monto custom\n"
                f"`/rechazar {suscriptor_id} MONTO` — rechazar"
            )
            msg = (
                f"📩 **Nueva suscripción pendiente**\n\n"
                f"**Mail:** `{email}`\n"
                f"**Usuario:** {username} (id `{user_id}`)\n"
                f"**ID suscriptor:** `{suscriptor_id}`{monto_ayuda}"
            )
            await context.bot.send_photo(
                chat_id=admin_chat_id,
                photo=open(filepath, "rb"),
                caption=msg,
                parse_mode="Markdown",
            )
            # Si llegamos acá, el admin está contactable — limpiar stale si existía
            if os.path.exists(STALE_SENTINEL_FILE):
                os.remove(STALE_SENTINEL_FILE)
    except Exception:
        mark_admin_stale()
        logger.warning("Admin chat_id stale — no se pudo notificar comprobante")

    # Limpiar estado
    context.user_data.clear()


async def activar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Comando /activar <id> [monto] — solo para el admin.

    /activar 123          → activa con monto default ($2600)
    /activar 123 1500     → activa con monto custom
    """
    if not is_admin(update):
        await update.message.reply_text("❌ No tenés permiso para usar este comando.")
        return

    save_admin_chat_id(update.effective_chat.id)

    args = context.args
    if not args:
        await update.message.reply_text(
            "Usá: `/activar ID [monto]`\n\n"
            "Ejemplos:\n"
            "  /activar 123         — activa ($2600)\n"
            "  /activar 123 1500    — activa con monto custom\n\n"
            "El ID lo recibís en la notificación."
        )
        return

    try:
        suscriptor_id = int(args[0])
    except ValueError:
        await update.message.reply_text("❌ El ID debe ser un número.")
        return

    # Monto opcional
    monto = 2600
    if len(args) > 1:
        try:
            monto = int(args[1])
            if monto <= 0:
                await update.message.reply_text("❌ El monto debe ser positivo.")
                return
        except ValueError:
            await update.message.reply_text("❌ El monto debe ser un número (sin $).")
            return

    # Buscar suscriptor
    row = get_suscriptor_por_id(suscriptor_id)
    if not row:
        await update.message.reply_text(
            f"❌ No existe suscriptor con ID `{suscriptor_id}`."
        )
        return

    _, user_id, username, mail, estado, _, _ = row
    if estado == "activo":
        await update.message.reply_text(
            f"ℹ️ El suscriptor `{suscriptor_id}` ya estaba activo."
        )
        return

    # Guardar monto
    actualizar_monto(suscriptor_id, monto)

    # Activar
    activar_suscriptor(suscriptor_id)

    # Avisar al usuario (si tiene Telegram ID real)
    if user_id and user_id > 0:
        try:
            await context.bot.send_message(
                chat_id=user_id,
                text=(
                    "🎉 Ya estás adentro. Tu membresía de InformativoRaw "
                    "está activada. A partir de ahora te van a llegar "
                    f"{NEWSLETTER_INFO}.\n\n"
                    "Bienvenide."
                ),
            )
        except Exception as e:
            await update.message.reply_text(
                f"⚠️ Suscriptor activado, pero no se pudo notificar: {e}"
            )

    await update.message.reply_text(
        f"✅ Suscriptor `{suscriptor_id}` activado.\n"
        f"   Mail: `{mail}`\n"
        f"   Monto: ${monto}\n"
        f"   Usuario: {username or user_id}"
    )


async def rechazar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Comando /rechazar <id> <monto> — solo para el admin.

    El bot manda el mensaje correspondiente al tier del monto.
    Para tier 5 arranca flujo de confirmación con el usuario.
    """
    if not is_admin(update):
        await update.message.reply_text("❌ No tenés permiso para usar este comando.")
        return

    save_admin_chat_id(update.effective_chat.id)

    args = context.args
    if len(args) < 2:
        await update.message.reply_text(
            "Usá: `/rechazar ID MONTO`\n\n"
            "Ejemplos:\n"
            "  /rechazar 123 50     → rechaza con tier 1 ($1-$100)\n"
            "  /rechazar 123 500    → rechaza con tier 2 ($101-$500)\n"
            "  /rechazar 123 2000   → rechaza con tier 5 (flujo especial)\n\n"
            "El monto es lo que pagó la persona (sin $)."
        )
        return

    try:
        suscriptor_id = int(args[0])
    except ValueError:
        await update.message.reply_text("❌ El ID debe ser un número.")
        return

    try:
        monto = int(args[1])
        if monto <= 0:
            await update.message.reply_text("❌ El monto debe ser positivo.")
            return
    except ValueError:
        await update.message.reply_text("❌ El monto debe ser un número (sin $).")
        return

    # Buscar suscriptor
    row = get_suscriptor_por_id(suscriptor_id)
    if not row:
        await update.message.reply_text(
            f"❌ No existe suscriptor con ID `{suscriptor_id}`."
        )
        return

    _, user_id, username, mail, estado, _, _ = row

    # Calcular tier
    tier = get_tier(monto)

    # Guardar monto
    actualizar_monto(suscriptor_id, monto)

    if tier == 6:
        # $2600+ no se rechaza
        await update.message.reply_text(
            f"ℹ️ ${monto} está en tier 6 ($2600+). "
            "No se rechaza. Usá `/activar` para activar."
        )
        return

    if not user_id or user_id <= 0:
        # Suscriptor manual sin Telegram ID real
        rechazar_suscriptor(suscriptor_id)
        await update.message.reply_text(
            f"✅ Suscriptor `{suscriptor_id}` rechazado (tier {tier}).\n"
            f"   Mail: `{mail}`\n"
            f"   Monto: ${monto}\n\n"
            "No se pudo notificar al usuario (es un registro manual "
            "sin ID de Telegram). Te avisamos igual para que le "
            "devuelvas la plata por MP."
        )
        return

    if tier == 5:
        # Flujo especial: preguntar al usuario
        set_esperando_confirmacion(suscriptor_id, True)
        try:
            await context.bot.send_message(
                chat_id=user_id,
                text=get_tier_5_pregunta(monto),
            )
        except Exception as e:
            set_esperando_confirmacion(suscriptor_id, False)
            await update.message.reply_text(
                f"⚠️ No se pudo contactar al usuario: {e}"
            )
            return

        await update.message.reply_text(
            f"❓ Tier 5 — Le preguntamos al usuario si quiere "
            f"continuar con ${monto}.\n\n"
            "Si responde \"es todo lo que tengo\" o \"es al único "
            "monto que llego\", te avisamos.\n"
            "Si no, se rechaza automáticamente."
        )
        return

    # Tiers 1-4: mensaje directo
    mensaje = get_tier_message(tier)
    rechazar_suscriptor(suscriptor_id)

    try:
        await context.bot.send_message(
            chat_id=user_id,
            text=mensaje,
        )
    except Exception as e:
        await update.message.reply_text(
            f"⚠️ Suscriptor rechazado, pero no se pudo notificar: {e}"
        )
        return

    await update.message.reply_text(
        f"✅ Suscriptor `{suscriptor_id}` rechazado (tier {tier}).\n"
        f"   Mail: `{mail}`\n"
        f"   Monto: ${monto}\n"
        f"   Mensaje enviado al usuario.\n\n"
        "No te olvides de devolverle la plata por MP."
    )


async def listar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Comando /listar — lista suscriptores (solo admin)."""
    if not is_admin(update):
        return

    save_admin_chat_id(update.effective_chat.id)

    conn = sqlite3.connect(DB_PATH)
    cur = conn.execute(
        """SELECT id, telegram_username, mail, estado, monto, created_at
           FROM suscriptores ORDER BY id DESC"""
    )
    rows = cur.fetchall()
    conn.close()

    if not rows:
        await update.message.reply_text("📭 No hay suscriptores todavía.")
        return

    emojis = {
        "pendiente_activacion": "⏳",
        "activo": "✅",
        "rechazado": "❌",
    }
    partes = ["📋 **Suscriptores**\n"]
    for r in rows:
        sid, uname, mail, estado, monto, fecha = r
        emoji = emojis.get(estado, "❓")
        user_str = uname or f"id {sid}"
        monto_str = f" ${monto}" if monto else ""
        partes.append(
            f"  `{sid}` {emoji} {user_str} — {mail}{monto_str} ({fecha[:10]})"
        )

    msg = "\n".join(partes)
    if len(msg) > 4000:
        msg = msg[:4000] + "\n... (truncado)"

    await update.message.reply_text(msg, parse_mode="Markdown")


async def error_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Maneja errores no capturados."""
    print(f"[bot] Error: {context.error}", file=sys.stderr)


# ── Feedback loop: reportar artículos como basura (T2) ─────────────────────

async def setadmin(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Comando /setadmin — re-registra el chat_id del admin manualmente.
    
    También informa el estado actual de la configuración.
    """
    if not is_admin(update):
        await update.message.reply_text("❌ No tenés permiso para usar este comando.")
        return

    chat_id = update.effective_chat.id
    save_admin_chat_id(chat_id)

    msg = "✅ Admin configurado correctamente.\n"
    if is_admin_stale():
        msg += "   ⚠️ Había una marca de no-contactable — ahora resuelta.\n"
    msg += f"   Chat ID: `{chat_id}`"
    await update.message.reply_text(msg, parse_mode="Markdown")


async def reportar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Permite a usuarios reportar un artículo como basura.
    
    Uso: /reportar <URL> [razón opcional]
    """
    text = (update.message.text or "").strip()
    parts = text.split(maxsplit=2)
    if len(parts) < 2:
        await update.message.reply_text(
            "❓ Usá: `/reportar <URL> [razón]`\n"
            "Ej: `/reportar https://ejemplo.com/noticia clickbait`",
            parse_mode="Markdown",
        )
        return
    
    url = parts[1]
    razon = parts[2] if len(parts) > 2 else ""
    
    user_id = update.effective_user.id
    username = update.effective_user.username or ""
    
    try:
        conn = sqlite3.connect(DB_PATH)
        conn.execute(
            "INSERT INTO feedback (telegram_user_id, url, razon) VALUES (?, ?, ?)",
            (user_id, url, razon),
        )
        conn.commit()
        conn.close()
        await update.message.reply_text(
            f"✅ Reportado. Gracias por la ayuda a mejorar el filtro 🙌\n"
            f"  URL: `{url[:80]}{'...' if len(url)>80 else ''}`"
            + (f"\n  Razón: {razon}" if razon else ""),
            parse_mode="Markdown",
        )
        
        # Notificar al admin
        try:
            admin_msg = (
                f"🗑️ Reporte de artículo\n"
                f"Usuario: @{username} (id {user_id})\n"
                f"URL: {url}\n"
            )
            if razon:
                admin_msg += f"Razón: {razon}"
            await _notify_admin_async(context, admin_msg, parse_mode=None)
        except Exception:
            pass  # ya loggeado por _notify_admin_async
    except Exception as e:
        await update.message.reply_text(f"❌ Error al guardar reporte: {e}")


# ── Main ─────────────────────────────────────────────────────────────────────

def load_token() -> str:
    """Carga el token de Telegram con fallback a archivo."""
    token = os.environ.get("TELEGRAM_TOKEN")
    if token:
        return token
    # Fallback: archivo ~/.opencode/telegram_token.txt
    token_path = os.path.expanduser("~/.opencode/telegram_token.txt")
    if os.path.exists(token_path):
        token = open(token_path).read().strip()
        if token:
            return token
    print("ERROR: TELEGRAM_TOKEN no configurado")
    print("  Opción 1: export TELEGRAM_TOKEN='tu-token-aqui'")
    print("  Opción 2: creá ~/.opencode/telegram_token.txt con el token")
    sys.exit(1)


def main():
    init_db()
    os.makedirs(COMPROBANTES_DIR, exist_ok=True)

    token = load_token()

    from telegram.request import HTTPXRequest
    request = HTTPXRequest(connect_timeout=30, read_timeout=30, write_timeout=30)
    app = Application.builder().token(token).request(request).build()

    # Handlers (orden importa)
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("setadmin", setadmin))
    app.add_handler(CommandHandler("activar", activar))
    app.add_handler(CommandHandler("rechazar", rechazar))
    app.add_handler(CommandHandler("listar", listar))
    app.add_handler(CommandHandler("reportar", reportar))
    app.add_handler(MessageHandler(filters.PHOTO | filters.Document.ALL, recibir_comprobante))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, detectar_mail))

    app.add_error_handler(error_handler)

    print("🤖 Bot de suscripciones InformativoRaw iniciado.")
    print("   Presioná Ctrl+C para detener.")
    print(f"   Admin: @{ADMIN_USERNAME}")
    if is_admin_stale():
        print("   ⚠️⚠️⚠️ ADMIN MARCADO COMO NO-CONTACTABLE ⚠️⚠️⚠️")
        print("   Mandá /setadmin para re-registrar el chat.")
    elif not is_admin_configured():
        print("   ⚠️ Admin no configurado. Mandá /start o /setadmin desde tu chat.")
    print()

    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
