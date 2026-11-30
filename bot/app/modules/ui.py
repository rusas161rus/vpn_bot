"""Мелкие помощники aiogram, общие для обработчиков."""

from __future__ import annotations

from aiogram.types import (
    CallbackQuery,
    InlineKeyboardMarkup,
    LinkPreviewOptions,
    Message,
)

# Ссылки подписки отправляются текстом: предпросмотр только мешает.
NO_PREVIEW = LinkPreviewOptions(is_disabled=True)


def message_of(callback: CallbackQuery) -> Message | None:
    """Сообщение под кнопкой; для очень старых сообщений Telegram его не отдаёт."""

    return callback.message if isinstance(callback.message, Message) else None


async def edit_message(
    callback: CallbackQuery,
    text: str,
    markup: InlineKeyboardMarkup | None = None,
) -> None:
    """Заменить текст сообщения, на котором нажата кнопка."""

    message = message_of(callback)
    if message is None:
        return
    await message.edit_text(
        text,
        parse_mode="HTML",
        reply_markup=markup,
        link_preview_options=NO_PREVIEW,
    )
