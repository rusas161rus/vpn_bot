"""Свободный текст: примечания к устройствам и подсказки по меню."""

from __future__ import annotations

from typing import Any

from aiogram import F, Router
from aiogram.types import Message

from app.config import Settings
from app.handlers.devices import build_list
from app.modules import messages
from app.modules.access import has_subscription
from app.modules.database import Database
from app.modules.keyboards import BTN_DISCOUNT, main_menu
from app.modules.remnawave import RemnawaveClient

router = Router(name="text")

# Разделы, которые ещё не реализованы: отвечаем честно, а не молчим.
SOON_BUTTONS = frozenset({BTN_DISCOUNT})

# Длинное примечание не влезает в список устройств.
MAX_NOTE_LENGTH = 120


@router.message(F.text)
async def text_message(
    message: Message,
    db: Database,
    settings: Settings,
    remnawave: RemnawaveClient,
) -> None:
    """Обработать ввод примечания либо подсказать, что делать дальше."""

    if message.from_user is None or not message.text:
        return

    text = message.text.strip()

    # Без подписки в панели доступна только кнопка с Telegram ID.
    access = await has_subscription(
        message.from_user.id,
        settings,
        remnawave,
    )
    if access is False:
        await db.clear_pending_input(message.from_user.id)
        await message.answer(
            messages.ACCESS_PENDING_TEXT,
            reply_markup=main_menu(full=False),
        )
        return

    if text.startswith("/"):
        await message.answer(messages.UNKNOWN_TEXT, reply_markup=main_menu())
        return

    pending = await db.get_pending_input(message.from_user.id)
    if pending is not None and pending["input_type"] == "device_note":
        await _save_note(message, db, remnawave, pending["payload"], text)
        return

    if text in SOON_BUTTONS:
        await message.answer(
            messages.FEATURE_SOON_TEXT,
            reply_markup=main_menu(),
        )
        return

    await message.answer(messages.UNKNOWN_TEXT, reply_markup=main_menu())


async def _save_note(
    message: Message,
    db: Database,
    remnawave: RemnawaveClient,
    payload: dict[str, Any],
    text: str,
) -> None:
    """Сохранить или удалить примечание и показать обновлённый список."""

    if message.from_user is None:
        return
    telegram_id = message.from_user.id

    user_id = int(payload.get("user_id") or 0)
    hwid = str(payload.get("hwid") or "")
    subscription = str(payload.get("subscription") or "")
    limit = int(payload.get("limit") or 0) or None

    await db.clear_pending_input(telegram_id)

    if not user_id or not hwid:
        await message.answer(messages.UNKNOWN_TEXT, reply_markup=main_menu())
        return

    if text == "-":
        await db.delete_device_note(telegram_id, user_id, hwid)
        await message.answer(messages.NOTE_DELETED)
    else:
        await db.save_device_note(
            telegram_id,
            user_id,
            hwid,
            text[:MAX_NOTE_LENGTH],
        )
        await message.answer(messages.NOTE_SAVED)

    built = await build_list(
        db,
        remnawave,
        telegram_id,
        user_id,
        subscription,
        page=int(payload.get("page") or 0),
        limit=limit,
    )
    if built is not None:
        text_out, markup = built
        await message.answer(
            text_out,
            parse_mode="HTML",
            reply_markup=markup,
        )
