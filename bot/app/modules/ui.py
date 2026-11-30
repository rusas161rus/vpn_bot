"""Мелкие помощники aiogram, общие для обработчиков."""

from __future__ import annotations

from aiogram.exceptions import TelegramBadRequest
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


def is_not_modified(exc: Exception) -> bool:
    """Telegram отверг правку, потому что текст и кнопки не изменились.

    Это не сбой: пользователь нажал «Обновить», когда обновлять было нечего.
    """

    return "message is not modified" in str(exc).lower()


async def edit_message(
    callback: CallbackQuery,
    text: str,
    markup: InlineKeyboardMarkup | None = None,
) -> None:
    """Заменить текст сообщения, на котором нажата кнопка.

    Идентичная правка молча игнорируется, остальные ошибки Telegram
    пробрасываются выше.
    """

    message = message_of(callback)
    if message is None:
        return
    try:
        await message.edit_text(
            text,
            parse_mode="HTML",
            reply_markup=markup,
            link_preview_options=NO_PREVIEW,
        )
    except TelegramBadRequest as exc:
        if is_not_modified(exc):
            return
        raise
