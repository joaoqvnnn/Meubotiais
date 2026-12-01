"""Comando /start e tela inicial do membro BELLAMY (Aiogram 3).

Este modulo cria um Router independente. Inclua-o no Dispatcher principal
com dp.include_router(start_router).
"""

import logging
import os
import secrets
import sqlite3
from datetime import datetime

from aiogram import Bot, Router
from aiogram.filters import CommandStart
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton

import config
from handlers.access_check import has_required_access, send_access_gate

logger = logging.getLogger(__name__)
start_router = Router(name="bellamy_start")


def _env(name: str, default: str = "") -> str:
    return os.getenv(name, getattr(config, name, default)) or default


def _db_path() -> str:
    return _env("DB_PATH", "bellamy.db")


def _connect():
    conn = sqlite3.connect(_db_path(), timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def _money(value) -> str:
    return f"{float(value or 0):.2f}".replace(".", ",")


def _ensure_user(telegram_user, referrer_id: int | None = None) -> None:
    """Cria/atualiza o membro no mesmo esquema SQLite do bot.py atual."""
    now = datetime.now().astimezone().isoformat(timespec="seconds")
    with _connect() as conn:
        existing = conn.execute(
            "SELECT user_id FROM users WHERE user_id = ?", (telegram_user.id,)
        ).fetchone()
        if existing:
            conn.execute(
                "UPDATE users SET username = ?, full_name = ? WHERE user_id = ?",
                (telegram_user.username or "", telegram_user.full_name, telegram_user.id),
            )
            return

        valid_referrer = None
        if referrer_id and referrer_id != telegram_user.id:
            found = conn.execute(
                "SELECT user_id FROM users WHERE user_id = ?", (referrer_id,)
            ).fetchone()
            if found:
                valid_referrer = referrer_id

        wallet_id = "W" + secrets.token_hex(5).upper()
        conn.execute(
            """INSERT INTO users
               (user_id, username, full_name, joined_at, referrer, wallet_id)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (
                telegram_user.id,
                telegram_user.username or "",
                telegram_user.full_name,
                now,
                valid_referrer,
                wallet_id,
            ),
        )

        if valid_referrer:
            conn.execute(
                "INSERT OR IGNORE INTO referrals (inviter, invitee, created_at) VALUES (?, ?, ?)",
                (valid_referrer, telegram_user.id, now),
            )
            points_row = conn.execute(
                "SELECT value FROM settings WHERE key = 'referral_points'"
            ).fetchone()
            points = int(points_row[0]) if points_row and str(points_row[0]).isdigit() else 0
            if points > 0:
                conn.execute(
                    "UPDATE users SET points = points + ?, referral_count = referral_count + 1 WHERE user_id = ?",
                    (points, valid_referrer),
                )
                conn.execute(
                    "UPDATE referrals SET points_awarded = ? WHERE invitee = ?",
                    (points, telegram_user.id),
                )


def _get_user(user_id: int):
    with _connect() as conn:
        return conn.execute("SELECT * FROM users WHERE user_id = ?", (user_id,)).fetchone()


def _setting(key: str, default: str = "") -> str:
    with _connect() as conn:
        row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    return str(row[0]) if row else default


def _home_keyboard(user_id: int) -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(text="🛍️ Comprar", callback_data="catalog"), InlineKeyboardButton(text="👤 Perfil", callback_data="profile")],
        [InlineKeyboardButton(text="💳 Carteira", callback_data="wallet"), InlineKeyboardButton(text="🏆 Ranking", callback_data="ranking")],
        [InlineKeyboardButton(text="🤝 Afiliados", callback_data="affiliates"), InlineKeyboardButton(text="📦 Assinaturas", callback_data="subs")],
    ]
    with _connect() as conn:
        row = conn.execute(
            "SELECT COALESCE(SUM(qty), 0) FROM cart WHERE user_id = ?", (user_id,)
        ).fetchone()
    if row and row[0]:
        rows.append([InlineKeyboardButton(text=f"🛒 Carrinho ({row[0]})", callback_data="cart")])

    support_url = _env("SUPPORT_URL", "")
    if support_url and support_url != "https://t.me/":
        rows.append([InlineKeyboardButton(text="🆘 Suporte", url=support_url)])
    miniapp_url = _env("MINIAPP_URL", "")
    if miniapp_url:
        rows.append([InlineKeyboardButton(text="📱 Mini App", url=miniapp_url)])
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def show_member_home(target: Message | CallbackQuery, bot: Bot) -> None:
    user_id = target.from_user.id
    user = _get_user(user_id)
    if not user:
        return

    template = _setting(
        "welcome_text",
        "✨ <b>Bem-vindo ao {store}!</b>\n\n🆔 ID: <code>{id}</code>\n💰 Saldo: <b>R$ {balance}</b>\n\nEscolha uma opção abaixo.",
    )
    # Formata apenas as variaveis suportadas; evita erro com chaves literais no texto.
    text = template.replace("{store}", _setting("store_name", "BELLAMY"))
    text = text.replace("{id}", str(user_id)).replace("{balance}", _money(user["balance"]))
    markup = _home_keyboard(user_id)

    if isinstance(target, CallbackQuery):
        if target.message:
            try:
                await target.message.edit_text(text, reply_markup=markup, parse_mode="HTML")
            except Exception:
                await target.message.answer(text, reply_markup=markup, parse_mode="HTML")
        await target.answer()
    else:
        await target.answer(text, reply_markup=markup, parse_mode="HTML")


@start_router.message(CommandStart())
async def start_command(message: Message, bot: Bot):
    # /start ref_123456 permite atribuir indicacao apenas a um membro existente.
    args = (message.text or "").split(maxsplit=1)
    referrer_id = None
    if len(args) > 1 and args[1].startswith("ref_"):
        raw_id = args[1][4:]
        if raw_id.isdigit():
            referrer_id = int(raw_id)

    try:
        _ensure_user(message.from_user, referrer_id)
    except sqlite3.Error:
        logger.exception("Erro ao registrar/atualizar usuario no /start")
        await message.answer("Não foi possível acessar sua conta agora. Tente novamente em instantes.")
        return

    if not await has_required_access(bot, message.from_user.id):
        await send_access_gate(message, bot)
        return

    await show_member_home(message, bot)
