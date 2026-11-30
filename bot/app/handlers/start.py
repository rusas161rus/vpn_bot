"""Команды /start, /help, /id и показ главного меню."""

from __future__ import annotations

from aiogram import F, Router
from aiogram.filters import Command, CommandStart
from aiogram.types import Message

from app.config import Settings
from app.modules.database import Database
from app.modules.keyboards import BTN_TELEGRAM_ID, main_menu
from app.modules.messages import (
    HELP_TEXT,
    MENU_HINT,
    TELEGRAM_ID_COOLDOWN_TEMPLATE,
    TELEGRAM_ID_TEMPLATE,
    humanize_seconds,
)

router = Router(name="start")


@router.message(CommandStart())
async def start_handler(message: Message, db: Database) -> None:
    """Показать меню и обновить профиль пользователя в БД."""

    user = message.from_user
    if user is not None:
        # Любая команда выхода прерывает незавершённый ввод.
        await db.clear_pending_input(user.id)
        await db.register_user(
            user.id,
            username=user.username,
            first_name=user.first_name,
            last_name=user.last_name,
            language_code=user.language_code,
        )
    await message.answer(MENU_HINT, reply_markup=main_menu())


@router.message(Command("help"))
async def help_handler(message: Message) -> None:
    """Краткая справка по кнопкам."""

    await message.answer(HELP_TEXT, reply_markup=main_menu(), parse_mode="HTML")


@router.message(Command("id"))
@router.message(F.text == BTN_TELEGRAM_ID)
async def telegram_id_handler(
    message: Message,
    db: Database,
    settings: Settings,
) -> None:
    """Показать Telegram ID не чаще одного раза в cooldown секунд."""

    if message.from_user is None:
        return

    wait = await db.claim_rate_limit(
        message.from_user.id,
        "telegram_id",
        settings.telegram_id_cooldown_seconds,
    )
    if wait:
        await message.answer(
            TELEGRAM_ID_COOLDOWN_TEMPLATE.format(
                cooldown_minutes=settings.telegram_id_cooldown_seconds // 60,
                remaining=humanize_seconds(wait),
            )
        )
        return

    await message.answer(
        TELEGRAM_ID_TEMPLATE.format(telegram_id=message.from_user.id),
        parse_mode="HTML",
    )
