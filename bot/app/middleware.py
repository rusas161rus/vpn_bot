"""Отсечка обновлений из групповых чатов.

Бот работает только в личных сообщениях: в группе он не должен ни отвечать,
ни публиковать персональные данные. Когда появятся разрешённые группы,
фильтр заменится проверкой по таблице allowed_groups.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery, Message, TelegramObject


def chat_type_of(event: Any) -> str | None:
    """Тип чата у сообщения или у кнопки; None, если определить нельзя."""

    if isinstance(event, Message):
        return event.chat.type
    if isinstance(event, CallbackQuery) and event.message is not None:
        chat = getattr(event.message, "chat", None)
        if chat is not None:
            return str(chat.type)
    return None


class PrivateChatMiddleware(BaseMiddleware):
    """Пропускать дальше только события из личных чатов."""

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        chat_type = chat_type_of(event)
        if chat_type is not None and chat_type != "private":
            return None
        return await handler(event, data)
