"""«Перевыпуск подписки»: новая ссылка, новые ключи, без старых устройств."""

from __future__ import annotations

import html
import logging
from typing import Any

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, Message

from app.config import Settings
from app.modules import messages
from app.modules.access import (
    for_feature,
    is_admin,
    load_users,
    resolve_subscription,
)
from app.modules.database import Database
from app.modules.keyboards import BTN_REISSUE, confirm_action, subscription_picker
from app.modules.remnawave import RemnawaveClient, RemnawaveError
from app.modules.subscriptions import format_card, title
from app.modules.ui import edit_message, message_of

router = Router(name="reissue")
logger = logging.getLogger(__name__)


async def _enabled(
    db: Database,
    settings: Settings,
    telegram_id: int,
) -> bool:
    """Перевыпуск разрешён и настройкой .env, и оперативным флагом в БД."""

    if is_admin(telegram_id, settings):
        return True
    if not settings.allow_user_reissue:
        return False
    return await db.feature_enabled("reissue")


async def _ask(
    message: Message,
    db: Database,
    user: dict[str, Any],
    telegram_id: int,
) -> None:
    """Создать токен и показать предупреждение о смене ключей."""

    token = await db.create_action(
        telegram_id,
        "reissue",
        {"user_id": int(user["id"]), "title": title(user)},
    )
    await message.answer(
        messages.REISSUE_CONFIRM.format(title=html.escape(title(user))),
        parse_mode="HTML",
        reply_markup=confirm_action("reissue", token, prefix="r"),
    )


@router.message(Command("reissue"))
@router.message(F.text == BTN_REISSUE)
async def reissue_menu(
    message: Message,
    db: Database,
    settings: Settings,
    remnawave: RemnawaveClient,
) -> None:
    """Предложить перевыпуск для подходящей подписки."""

    if message.chat.type != "private":
        await message.answer(messages.PRIVATE_ONLY_TEXT)
        return
    if message.from_user is None:
        return

    telegram_id = message.from_user.id
    await db.clear_pending_input(telegram_id)

    users = await load_users(telegram_id, remnawave)
    if users is None:
        await message.answer(messages.REMNAWAVE_UNAVAILABLE_TEXT)
        return
    if not users:
        await message.answer(messages.ACCESS_DENIED_TEXT)
        return

    allowed = for_feature(users, telegram_id=telegram_id, settings=settings)
    if not allowed:
        await message.answer(messages.NO_ACTIVE_TEXT)
        return
    if not await _enabled(db, settings, telegram_id):
        await message.answer(messages.REISSUE_DISABLED)
        return

    if len(allowed) == 1:
        await _ask(message, db, allowed[0], telegram_id)
        return

    await message.answer(
        messages.REISSUE_PICK_TEXT,
        reply_markup=subscription_picker(allowed, prefix="ri"),
    )


@router.callback_query(F.data.startswith("ri:"))
async def reissue_selected(
    callback: CallbackQuery,
    db: Database,
    settings: Settings,
    remnawave: RemnawaveClient,
) -> None:
    """Выбрана конкретная подписка — показать подтверждение."""

    if callback.data is None:
        return
    try:
        user_id = int(callback.data.split(":", 1)[1])
    except (IndexError, ValueError):
        await callback.answer("Некорректная кнопка", show_alert=True)
        return

    selected, error = await resolve_subscription(
        callback.from_user.id,
        user_id,
        settings,
        remnawave,
    )
    if error or selected is None:
        await callback.answer(error or messages.NO_ACTIVE_TEXT, show_alert=True)
        return
    if not await _enabled(db, settings, callback.from_user.id):
        await callback.answer(messages.REISSUE_DISABLED, show_alert=True)
        return

    message = message_of(callback)
    if message is None:
        await callback.answer("Сообщение устарело", show_alert=True)
        return

    await _ask(message, db, selected, callback.from_user.id)
    await callback.answer()


@router.callback_query(F.data.startswith("rc:"))
async def confirm_reissue(
    callback: CallbackQuery,
    db: Database,
    settings: Settings,
    remnawave: RemnawaveClient,
) -> None:
    """Погасить токен, сменить ключи и показать обновлённую карточку."""

    if callback.data is None:
        return
    parts = callback.data.split(":", 2)
    if len(parts) != 3 or parts[1] != "reissue":
        await callback.answer("Некорректная кнопка", show_alert=True)
        return

    payload = await db.claim_action(parts[2], callback.from_user.id, "reissue")
    if payload is None:
        await callback.answer(messages.CONFIRM_EXPIRED, show_alert=True)
        return

    user_id = int(payload.get("user_id") or 0)
    selected, error = await resolve_subscription(
        callback.from_user.id,
        user_id,
        settings,
        remnawave,
    )
    if error or selected is None:
        await callback.answer(error or messages.NO_ACTIVE_TEXT, show_alert=True)
        return
    if not await _enabled(db, settings, callback.from_user.id):
        await callback.answer(messages.REISSUE_DISABLED, show_alert=True)
        return

    subscription = title(selected)
    try:
        await remnawave.revoke_subscription(user_id)
    except RemnawaveError:
        await db.audit(
            actor_telegram_id=callback.from_user.id,
            action="reissue",
            status="failed",
            subscription_name=subscription,
            details=payload,
        )
        await callback.answer(messages.REISSUE_FAILED, show_alert=True)
        return

    # Перевыпуск уже случился: старые HWID недействительны. Чистим их
    # в панели и в своей базе, чтобы лимит устройств не занимался мусором.
    try:
        await remnawave.delete_all_devices(user_id)
    except RemnawaveError:
        logger.warning("Не удалось удалить устройства подписки %s", user_id)
    await db.forget_subscription_devices(
        telegram_id=callback.from_user.id,
        user_id=user_id,
    )

    await db.audit(
        actor_telegram_id=callback.from_user.id,
        action="reissue",
        status="ok",
        subscription_name=subscription,
        details=payload,
    )

    text = messages.REISSUE_DONE
    try:
        fresh = await remnawave.get_user(user_id)
    except RemnawaveError:
        fresh = {}
    if fresh:
        text = f"{messages.REISSUE_DONE}\n\n{format_card(fresh)}"

    await edit_message(callback, text)
    await callback.answer(messages.REISSUE_DONE)


@router.callback_query(F.data.startswith("rx:"))
async def cancel_reissue(callback: CallbackQuery) -> None:
    """Отмена подтверждения."""

    if callback.data is None:
        return
    await edit_message(callback, messages.ACTION_CANCELLED)
    await callback.answer()
