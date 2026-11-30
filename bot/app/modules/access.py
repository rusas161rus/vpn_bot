"""Правила доступа к персональным разделам бота."""

from __future__ import annotations

from typing import Any

from app.config import Settings
from app.modules import messages
from app.modules.remnawave import RemnawaveClient, RemnawaveError
from app.modules.subscriptions import is_active


def is_admin(telegram_id: int, settings: Settings) -> bool:
    """Администратор из ADMIN_TELEGRAM_IDS обходит проверку статуса."""

    return telegram_id in settings.admin_ids


def for_feature(
    users: list[dict[str, Any]],
    *,
    telegram_id: int,
    settings: Settings,
) -> list[dict[str, Any]]:
    """Подписки, с которыми разрешены устройства, перевыпуск и подобное.

    Обычному пользователю нужна хотя бы одна ACTIVE-подписка.
    Пустой список означает отказ, а не отсутствие подписок вообще.
    """

    if not settings.require_active_subscription:
        return list(users)
    if is_admin(telegram_id, settings):
        return list(users)
    return [user for user in users if is_active(user)]


async def load_users(
    telegram_id: int,
    remnawave: RemnawaveClient,
) -> list[dict[str, Any]] | None:
    """Подписки владельца или None, если панель недоступна."""

    try:
        return await remnawave.users_by_telegram_id(telegram_id)
    except RemnawaveError:
        return None


async def has_subscription(
    telegram_id: int,
    settings: Settings,
    remnawave: RemnawaveClient,
) -> bool | None:
    """Есть ли у пользователя подписка в панели.

    True — есть (или он админ), False — нет, None — панель недоступна.
    При None вызывающий решает сам: мы не запираем людей из-за сбоя панели.
    """

    if is_admin(telegram_id, settings):
        return True
    users = await load_users(telegram_id, remnawave)
    if users is None:
        return None
    return bool(users)


async def resolve_subscription(
    telegram_id: int,
    user_id: int,
    settings: Settings,
    remnawave: RemnawaveClient,
) -> tuple[dict[str, Any] | None, str | None]:
    """Подписка владельца с правом на действия либо текст отказа."""

    users = await load_users(telegram_id, remnawave)
    if users is None:
        return None, messages.REMNAWAVE_UNAVAILABLE_TEXT
    if not users:
        return None, messages.ACCESS_DENIED_TEXT

    allowed = for_feature(users, telegram_id=telegram_id, settings=settings)
    selected = next(
        (user for user in allowed if int(user.get("id") or 0) == user_id),
        None,
    )
    if selected is None:
        return None, messages.NO_ACTIVE_TEXT
    return selected, None
