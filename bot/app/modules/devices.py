"""Устройства подписки: человекочитаемое имя и список для Telegram."""

from __future__ import annotations

import html
from typing import Any

from app.modules import messages
from app.modules.subscriptions import format_datetime

# Длина примечания в списке: длинный текст рвёт читаемость сообщения.
NOTE_PREVIEW_LIMIT = 60

# Сколько устройств показываем на одной странице: 5 карточек и 5 рядов кнопок.
DEVICES_PAGE_SIZE = 5


def page_count(total: int) -> int:
    """Сколько страниц нужно для такого количества устройств."""

    return max((total + DEVICES_PAGE_SIZE - 1) // DEVICES_PAGE_SIZE, 1)


def clamp_page(page: int, total: int) -> int:
    """Не дать странице выйти за пределы: после удалений их может стать меньше."""

    return min(max(page, 0), page_count(total) - 1)


def device_name(device: dict[str, Any]) -> str:
    """Имя устройства из полей панели, иначе — начало HWID."""

    parts = [
        str(device.get("deviceModel") or "").strip(),
        str(device.get("platform") or "").strip(),
        str(device.get("osVersion") or "").strip(),
    ]
    name = " · ".join(part for part in parts if part)
    if name:
        return name

    agent = str(device.get("userAgent") or "").strip()
    if agent:
        return agent[:40]

    hwid = str(device.get("hwid") or "").strip()
    return f"Устройство {hwid[:8]}" if hwid else "Неизвестное устройство"


def device_ip(device: dict[str, Any]) -> str:
    """IP последнего подключения или прочерк."""

    return str(device.get("requestIp") or "").strip() or "—"


def hwid_short(device: dict[str, Any]) -> str:
    """Первые 8 символов HWID — для callback_data и проверки актуальности."""

    return str(device.get("hwid") or "").strip()[:8]


def find_device(
    devices: list[dict[str, Any]],
    index: int,
    hwid_prefix: str,
) -> dict[str, Any] | None:
    """Найти устройство по номеру в списке и префиксу HWID.

    Номер один может указывать на другое устройство, если список обновился,
    поэтому префикс обязателен.
    """

    if index < 0 or index >= len(devices):
        return None
    device = devices[index]
    if not str(device.get("hwid") or "").startswith(hwid_prefix):
        return None
    return device


def _field(device: dict[str, Any], name: str) -> str:
    return str(device.get(name) or "").strip()


def format_device_block(
    index: int,
    device: dict[str, Any],
    note: str | None,
) -> str:
    """Одна карточка: значения в <code>, чтобы их можно было скопировать тапом."""

    platform = _field(device, "platform")
    model = _field(device, "deviceModel")

    if platform and model:
        title = messages.DEVICE_HEADER_PAIR.format(
            index=index,
            label=html.escape(platform),
            value=html.escape(model),
        )
    elif model or platform:
        title = messages.DEVICE_HEADER_SINGLE.format(
            index=index,
            value=html.escape(model or platform),
        )
    else:
        title = messages.DEVICE_HEADER_PLAIN.format(
            index=index,
            title=html.escape(device_name(device)),
        )

    lines = [title]

    os_version = _field(device, "osVersion")
    if os_version:
        lines.append(messages.DEVICE_OS.format(value=html.escape(os_version)))

    application = _field(device, "userAgent")
    if application:
        lines.append(messages.DEVICE_APP.format(value=html.escape(application)))

    ip_address = _field(device, "requestIp")
    if ip_address:
        lines.append(messages.DEVICE_IP.format(value=html.escape(ip_address)))
    else:
        lines.append(messages.DEVICE_IP_EMPTY)

    lines.append(messages.DEVICE_HWID.format(value=html.escape(_field(device, "hwid"))))
    lines.append(
        messages.DEVICE_ADDED.format(
            value=format_datetime(device.get("createdAt"), with_zone=True)
        )
    )
    lines.append(
        messages.DEVICE_UPDATED.format(
            value=format_datetime(device.get("updatedAt"), with_zone=True)
        )
    )

    if note:
        preview = note[:NOTE_PREVIEW_LIMIT]
        if len(note) > NOTE_PREVIEW_LIMIT:
            preview += "…"
        lines.append(messages.DEVICE_NOTE_LINE.format(note=html.escape(preview)))

    return "\n".join(lines)


def device_limit(user: dict[str, Any]) -> int | None:
    """Лимит устройств из панели; None — лимит не задан."""

    try:
        value = int(user.get("hwidDeviceLimit") or 0)
    except (TypeError, ValueError):
        return None
    return value if value > 0 else None


def format_device_list(
    subscription_title: str,
    devices: list[dict[str, Any]],
    notes: dict[str, str],
    *,
    page: int = 0,
    limit: int | None = None,
) -> str:
    """Одна страница списка устройств в HTML."""

    total = len(devices)
    if limit:
        header = messages.DEVICES_HEADER_LIMIT.format(
            title=html.escape(subscription_title),
            count=total,
            limit=limit,
        )
    else:
        header = messages.DEVICES_HEADER.format(
            title=html.escape(subscription_title),
            count=total,
        )
    if not total:
        return f"{header}\n\n{messages.DEVICES_EMPTY}"

    pages = page_count(total)
    current = clamp_page(page, total)
    start = current * DEVICES_PAGE_SIZE
    shown = devices[start : start + DEVICES_PAGE_SIZE]

    blocks = [header]
    if pages > 1:
        blocks.append(messages.DEVICES_PAGE.format(page=current + 1, pages=pages))

    for offset, device in enumerate(shown):
        index = start + offset + 1
        note = notes.get(str(device.get("hwid") or ""))
        blocks.append(format_device_block(index, device, note))

    return "\n\n".join(blocks)
