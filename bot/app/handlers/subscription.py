"""«Моя подписка»: карточка и выбор при нескольких подписках."""

from __future__ import annotations

from typing import Any

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, LinkPreviewOptions, Message

from app.modules import messages
from app.modules.database import Database
from app.modules.keyboards import BTN_SUBSCRIPTION, subscription_picker
from app.modules.remnawave import RemnawaveClient, RemnawaveError
from app.modules.subscriptions import format_card

router = Router(name="subscription")

# Ссылка подписки отправляется текстом: карточку предпросмотра не показываем.
NO_PREVIEW = LinkPreviewOptions(is_disabled=True)


async def _load(
    telegram_id: int,
    remnawave: RemnawaveClient,
) -> list[dict[str, Any]] | None:
    """Подписки владельца или None, если панель недоступна."""

    try:
        return await remnawave.users_by_telegram_id(telegram_id)
    except RemnawaveError:
        return None


@router.message(Command("sub"))
@router.message(Command("subscription"))
@router.message(F.text == BTN_SUBSCRIPTION)
async def subscription_menu(
    message: Message,
    db: Database,
    remnawave: RemnawaveClient,
) -> None:
    """Показать карточку или предложить выбор подписки."""

    if message.chat.type != "private":
        await message.answer(messages.PRIVATE_ONLY_TEXT)
        return
    if message.from_user is None:
        return

    await db.clear_pending_input(message.from_user.id)

    users = await _load(message.from_user.id, remnawave)
    if users is None:
        await message.answer(messages.REMNAWAVE_UNAVAILABLE_TEXT)
        return
    if not users:
        await message.answer(messages.ACCESS_DENIED_TEXT)
        return
    if len(users) == 1:
        await message.answer(
            format_card(users[0]),
            parse_mode="HTML",
            link_preview_options=NO_PREVIEW,
        )
        return

    await message.answer(
        messages.PICK_SUBSCRIPTION_TEXT,
        reply_markup=subscription_picker(users),
    )


@router.callback_query(F.data.startswith("sub:"))
async def subscription_selected(
    callback: CallbackQuery,
    remnawave: RemnawaveClient,
) -> None:
    """Показать выбранную подписку.

    Владение проверяется заново: callback может прийти с устаревшего сообщения,
    а подписку могли отвязать от Telegram.
    """

    message = callback.message
    if not isinstance(message, Message):
        # Для очень старых сообщений Telegram отдаёт InaccessibleMessage.
        await callback.answer(
            "Сообщение устарело, откройте меню заново.", show_alert=True
        )
        return
    if message.chat.type != "private":
        await callback.answer(messages.PRIVATE_ONLY_TEXT, show_alert=True)
        return

    if callback.data is None:
        return

    try:
        user_id = int(callback.data.split(":", 1)[1])
    except (IndexError, ValueError):
        await callback.answer("Некорректная кнопка", show_alert=True)
        return

    users = await _load(callback.from_user.id, remnawave)
    if users is None:
        await callback.answer(
            messages.REMNAWAVE_UNAVAILABLE_TEXT,
            show_alert=True,
        )
        return

    selected = next(
        (user for user in users if int(user.get("id") or 0) == user_id),
        None,
    )
    if selected is None:
        await callback.answer("Подписка не найдена", show_alert=True)
        return

    await message.edit_text(
        format_card(selected),
        parse_mode="HTML",
        link_preview_options=NO_PREVIEW,
    )
    await callback.answer()
