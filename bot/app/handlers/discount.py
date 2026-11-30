"""Раздел «Моя скидка»: данные приходят из кабинета, не из панели.

Бот ничего не выдумывает: нет веба — говорим «не удалось получить»,
нет скидки — «активной скидки нет».
"""

from __future__ import annotations

import html
from typing import Any

from aiogram import F, Router
from aiogram.types import Message

from app.modules import messages
from app.modules.keyboards import BTN_DISCOUNT, main_menu
from app.modules.subscriptions import format_date
from app.modules.webapi import WebApiClient

router = Router(name="discount")


def discount_card(discount: dict[str, Any]) -> str:
    """Карточка скидки для Telegram (HTML)."""

    try:
        percent = int(discount.get("percent") or 0)
    except (TypeError, ValueError):
        percent = 0

    lines = [
        messages.DISCOUNT_TITLE,
        "",
        messages.DISCOUNT_PERCENT.format(percent=percent),
    ]

    expires = format_date(discount.get("expires_at"))
    lines.append(
        messages.DISCOUNT_EXPIRES.format(date=expires)
        if expires
        else messages.DISCOUNT_NO_EXPIRY
    )

    reason = str(discount.get("reason") or "").strip()
    if reason:
        # Причину вводит админ — экранируем, чтобы не сломать разметку.
        lines.append(messages.DISCOUNT_REASON.format(reason=html.escape(reason)))

    lines += ["", messages.DISCOUNT_FOOTER]
    return "\n".join(lines)


@router.message(F.text == BTN_DISCOUNT)
async def discount_handler(message: Message, webapi: WebApiClient) -> None:
    """Показать скидку или объяснить, почему её нет."""

    if message.from_user is None:
        return

    discount = await webapi.fetch_discount(message.from_user.id)
    if discount is None:
        await message.answer(
            messages.DISCOUNT_UNAVAILABLE_TEXT,
            reply_markup=main_menu(),
        )
        return

    if not discount.get("has_discount"):
        await message.answer(
            messages.DISCOUNT_NONE_TEXT,
            parse_mode="HTML",
            reply_markup=main_menu(),
        )
        return

    await message.answer(
        discount_card(discount),
        parse_mode="HTML",
        reply_markup=main_menu(),
    )
