"""Клавиатуры бота. Все надписи кнопок — только здесь."""

from __future__ import annotations

from typing import Any

from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
)

from app.modules.subscriptions import title

BTN_SUBSCRIPTION = "🔗 Моя подписка"
BTN_DEVICES = "📱 Мои устройства"
BTN_REISSUE = "♻️ Перевыпуск подписки"
BTN_DISCOUNT = "🎁 Моя скидка"
BTN_SERVERS = "🌍 Доступные сервера"
BTN_TELEGRAM_ID = "🪪 Мой Telegram ID"

# Столько устройств показываем кнопками; остальные видны в тексте.
MAX_DEVICE_BUTTONS = 10


def main_menu() -> ReplyKeyboardMarkup:
    """Постоянное меню под полем ввода."""

    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text=BTN_SUBSCRIPTION), KeyboardButton(text=BTN_DEVICES)],
            [KeyboardButton(text=BTN_SERVERS), KeyboardButton(text=BTN_DISCOUNT)],
            [KeyboardButton(text=BTN_REISSUE), KeyboardButton(text=BTN_TELEGRAM_ID)],
        ],
        resize_keyboard=True,
        is_persistent=True,
    )


def subscription_picker(
    users: list[dict[str, Any]],
    prefix: str = "sub",
) -> InlineKeyboardMarkup:
    """Кнопки выбора подписки, когда их несколько.

    callback_data ограничена 64 байтами, поэтому передаём только числовой id.
    """

    rows = [
        [
            InlineKeyboardButton(
                text=title(user),
                callback_data=f"{prefix}:{int(user['id'])}",
            )
        ]
        for user in users
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)


def devices_keyboard(
    devices: list[dict[str, Any]],
    user_id: int,
) -> InlineKeyboardMarkup:
    """Кнопки действий по каждому устройству и общие действия."""

    rows: list[list[InlineKeyboardButton]] = []
    for index, device in enumerate(devices[:MAX_DEVICE_BUTTONS]):
        prefix = str(device.get("hwid") or "")[:8]
        rows.append(
            [
                InlineKeyboardButton(
                    text=f"🗑 Удалить {index + 1}",
                    callback_data=f"dd:{user_id}:{index}:{prefix}",
                ),
                InlineKeyboardButton(
                    text=f"✏️ Примечание {index + 1}",
                    callback_data=f"dn:{user_id}:{index}:{prefix}",
                ),
            ]
        )

    rows.append(
        [
            InlineKeyboardButton(
                text="♻️ Обновить",
                callback_data=f"dref:{user_id}",
            )
        ]
    )
    if devices:
        rows.append(
            [
                InlineKeyboardButton(
                    text="🗑 Удалить все",
                    callback_data=f"dall:{user_id}",
                )
            ]
        )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def confirm_action(
    action: str,
    token: str,
    *,
    prefix: str = "d",
) -> InlineKeyboardMarkup:
    """Подтверждение одноразового действия.

    prefix разводит потоки: "d" — устройства, "r" — перевыпуск.
    """

    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="✅ Подтвердить",
                    callback_data=f"{prefix}c:{action}:{token}",
                ),
                InlineKeyboardButton(
                    text="❌ Отмена",
                    callback_data=f"{prefix}x:{action}:{token}",
                ),
            ]
        ]
    )
