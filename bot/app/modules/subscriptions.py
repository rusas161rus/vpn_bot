"""Подписки Remnawave: статусы, названия и карточка для Telegram."""

from __future__ import annotations

import html
from datetime import datetime, timedelta, timezone
from typing import Any

from app.modules import messages

MSK = timezone(timedelta(hours=3), name="MSK")

STATUS_LABELS = {
    "ACTIVE": "активна",
    "DISABLED": "отключена",
    "LIMITED": "лимит исчерпан",
    "EXPIRED": "истекла",
}

_BYTE_UNITS = ("Б", "КБ", "МБ", "ГБ", "ТБ")


def is_active(user: dict[str, Any]) -> bool:
    """Активна только подписка с точным статусом ACTIVE."""

    return str(user.get("status") or "").upper() == "ACTIVE"


def title(user: dict[str, Any]) -> str:
    """Имя подписки: username, иначе начало короткого UUID."""

    username = str(user.get("username") or "").strip()
    if username:
        return username
    short_uuid = str(user.get("shortUuid") or "").strip()
    return short_uuid[:8] if short_uuid else "без имени"


def status_label(user: dict[str, Any]) -> str:
    """Русская подпись статуса; неизвестный статус показываем как есть."""

    raw = str(user.get("status") or "").strip()
    if not raw:
        return "неизвестно"
    return STATUS_LABELS.get(raw.upper(), raw.lower())


def format_datetime(value: Any, *, with_zone: bool = False) -> str:
    """ISO-время из панели → '01.12.2026 14:30' по Москве.

    with_zone добавляет суффикс 'MSK' — так даты выглядят в списке устройств.
    """

    raw = str(value or "").strip()
    if not raw:
        return "—"
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return "—"
    formatted = parsed.astimezone(MSK).strftime("%d.%m.%Y %H:%M")
    return f"{formatted} MSK" if with_zone else formatted


def humanize_bytes(value: Any) -> str:
    """Байты → '1.50 ГБ'; None и мусор → '0 Б'."""

    try:
        size = float(value or 0)
    except (TypeError, ValueError):
        return "0 Б"

    index = 0
    while size >= 1024 and index < len(_BYTE_UNITS) - 1:
        size /= 1024
        index += 1

    if index == 0:
        return f"{int(size)} Б"
    return f"{size:.2f} {_BYTE_UNITS[index]}"


def format_card(user: dict[str, Any]) -> str:
    """Карточка подписки в HTML; все подставляемые строки экранируются."""

    traffic = user.get("userTraffic") or {}
    limit = user.get("trafficLimitBytes")
    used = traffic.get("usedTrafficBytes")

    lines = [
        messages.SUBSCRIPTION_CARD_HEADER.format(title=html.escape(title(user))),
        messages.SUBSCRIPTION_STATUS_TEMPLATE.format(
            status=html.escape(status_label(user))
        ),
        messages.SUBSCRIPTION_EXPIRE_TEMPLATE.format(
            expire=format_datetime(user.get("expireAt"))
        ),
    ]

    if limit:
        lines.append(
            messages.SUBSCRIPTION_TRAFFIC_TEMPLATE.format(
                used=humanize_bytes(used),
                limit=humanize_bytes(limit),
            )
        )
    else:
        lines.append(
            messages.SUBSCRIPTION_TRAFFIC_UNLIMITED.format(
                used=humanize_bytes(used),
            )
        )

    url = str(user.get("subscriptionUrl") or "").strip()
    if url:
        lines.append(messages.SUBSCRIPTION_LINK_TEMPLATE.format(url=html.escape(url)))
    else:
        lines.append(messages.SUBSCRIPTION_NO_LINK)

    return "\n".join(lines)
