"""Устройства подписки: человекочитаемое имя и список для Telegram."""

from __future__ import annotations

import html
from typing import Any

from app.modules import messages
from app.modules.subscriptions import format_datetime

# Длина примечания в списке: длинный текст рвёт читаемость сообщения.
NOTE_PREVIEW_LIMIT = 60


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


def format_device_list(
    subscription_title: str,
    devices: list[dict[str, Any]],
    notes: dict[str, str],
) -> str:
    """Список устройств в HTML: номер, имя, HWID, IP, дата и примечание."""

    header = messages.DEVICES_HEADER.format(
        title=html.escape(subscription_title),
        count=len(devices),
    )
    if not devices:
        return f"{header}\n\n{messages.DEVICES_EMPTY}"

    blocks = [header]
    for index, device in enumerate(devices, 1):
        block = messages.DEVICE_LINE.format(
            index=index,
            name=html.escape(device_name(device)),
            hwid=html.escape(str(device.get("hwid") or "")),
            ip=html.escape(device_ip(device)),
            created=format_datetime(device.get("createdAt")),
        )
        note = notes.get(str(device.get("hwid") or ""))
        if note:
            preview = note[:NOTE_PREVIEW_LIMIT]
            if len(note) > NOTE_PREVIEW_LIMIT:
                preview += "…"
            block += "\n" + messages.DEVICE_NOTE_LINE.format(note=html.escape(preview))
        blocks.append(block)

    return "\n\n".join(blocks)
