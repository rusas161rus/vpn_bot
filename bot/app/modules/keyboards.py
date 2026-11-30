"""Клавиатуры бота. Все надписи кнопок — только здесь."""

from __future__ import annotations

from typing import Any

from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
)

from app.modules.devices import DEVICES_PAGE_SIZE, clamp_page, page_count
from app.modules.subscriptions import title

BTN_SUBSCRIPTION = "🔗 Моя подписка"
BTN_DEVICES = "📱 Мои устройства"
BTN_REISSUE = "♻️ Перевыпуск подписки"
BTN_DISCOUNT = "🎁 Моя скидка"
BTN_SERVERS = "🌍 Доступные сервера"
BTN_TELEGRAM_ID = "🪪 Мой Telegram ID"


def main_menu(*, full: bool = True) -> ReplyKeyboardMarkup:
    """Постоянное меню под полем ввода.

    Без подписки в Remnawave доступна только кнопка с Telegram ID:
    остальные разделы всё равно откажут, поэтому и не показываем их.
    """

    if not full:
        return ReplyKeyboardMarkup(
            keyboard=[[KeyboardButton(text=BTN_TELEGRAM_ID)]],
            resize_keyboard=True,
            is_persistent=True,
        )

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
    *,
    page: int = 0,
) -> InlineKeyboardMarkup:
    """Кнопки для одной страницы устройств и переходы между страницами."""

    total = len(devices)
    pages = page_count(total)
    current = clamp_page(page, total)
    start = current * DEVICES_PAGE_SIZE

    rows: list[list[InlineKeyboardButton]] = []
    for offset, device in enumerate(devices[start : start + DEVICES_PAGE_SIZE]):
        absolute = start + offset
        prefix = str(device.get("hwid") or "")[:8]
        rows.append(
            [
                InlineKeyboardButton(
                    text=f"🗑 Удалить {absolute + 1}",
                    callback_data=f"dd:{user_id}:{absolute}:{prefix}",
                ),
                InlineKeyboardButton(
                    text=f"✏️ Примечание {absolute + 1}",
                    callback_data=f"dn:{user_id}:{absolute}:{prefix}",
                ),
            ]
        )

    navigation: list[InlineKeyboardButton] = []
    if current > 0:
        navigation.append(
            InlineKeyboardButton(
                text="◀️ Назад",
                callback_data=f"dpage:{user_id}:{current - 1}",
            )
        )
    if current < pages - 1:
        navigation.append(
            InlineKeyboardButton(
                text="Вперёд ▶️",
                callback_data=f"dpage:{user_id}:{current + 1}",
            )
        )
    if navigation:
        rows.append(navigation)

    rows.append(
        [
            InlineKeyboardButton(
                text="♻️ Обновить",
                callback_data=f"dref:{user_id}:{current}",
            )
        ]
    )
    if total:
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
