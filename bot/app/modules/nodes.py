"""Список серверов: кэш ответа панели и текст для Telegram."""

from __future__ import annotations

import html
import time
import unicodedata
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from app.config import NodeConfig, Settings
from app.modules import messages
from app.modules.node_traffic import NodeSpeed
from app.modules.remnawave import RemnawaveClient, RemnawaveError
from app.modules.subscriptions import format_datetime

# Позиция неизвестной ноды в списке — после всех, что есть в карте.
UNKNOWN_POSITION = 10_000


@dataclass(frozen=True, slots=True)
class NodesSnapshot:
    """Снимок ответа панели и признак свежести данных."""

    nodes: list[dict[str, Any]]
    fetched_at: datetime
    fresh: bool


class NodesCache:
    """Короткоживущий кэш: частые нажатия не должны дёргать панель."""

    def __init__(self, ttl_seconds: int) -> None:
        self._ttl = max(ttl_seconds, 0)
        self._nodes: list[dict[str, Any]] | None = None
        self._fetched_at: datetime | None = None
        self._monotonic: float = 0.0

    async def get(self, remnawave: RemnawaveClient) -> NodesSnapshot | None:
        """Свежие данные, прошлый удачный ответ или None, если их нет вовсе."""

        if (
            self._nodes is not None
            and self._fetched_at is not None
            and time.monotonic() - self._monotonic < self._ttl
        ):
            return NodesSnapshot(self._nodes, self._fetched_at, fresh=True)

        try:
            nodes = await remnawave.nodes()
        except RemnawaveError:
            if self._nodes is not None and self._fetched_at is not None:
                return NodesSnapshot(self._nodes, self._fetched_at, fresh=False)
            return None

        self._nodes = nodes
        self._fetched_at = datetime.now().astimezone()
        self._monotonic = time.monotonic()
        return NodesSnapshot(nodes, self._fetched_at, fresh=True)


def _order(settings: Settings, node: dict[str, Any]) -> tuple[int, str]:
    """Порядок серверов как в .env; неизвестные — в конце по имени."""

    uuid = str(node.get("uuid") or "")
    for position, config in enumerate(settings.node_map.values()):
        if config.uuid == uuid:
            return position, ""
    return UNKNOWN_POSITION, str(node.get("name") or uuid)


def _display_name(settings: Settings, node: dict[str, Any]) -> str:
    """Имя из .env по uuid; иначе имя из панели."""

    uuid = str(node.get("uuid") or "")
    config = _config_by_uuid(settings).get(uuid)
    if config is not None:
        return config.name
    return str(node.get("name") or uuid or "без имени")


def _config_by_uuid(settings: Settings) -> dict[str, NodeConfig]:
    return {config.uuid: config for config in settings.node_map.values()}


def country_flag(code: Any) -> str:
    """'NL' → 🇳🇱. Пустая строка, если код не похож на ISO-3166."""

    letters = str(code or "").strip().upper()
    if len(letters) != 2 or not letters.isalpha():
        return ""
    return "".join(chr(0x1F1E6 + ord(letter) - ord("A")) for letter in letters)


def display_name_with_flag(settings: Settings, node: dict[str, Any]) -> str:
    """Имя ноды с флагом страны, без дублирования, если флаг уже в .env."""

    name = _display_name(settings, node)
    flag = country_flag(node.get("countryCode"))
    if not flag or name.startswith(flag):
        return name
    if len(name) >= 2 and all(0x1F1E6 <= ord(char) <= 0x1F1FF for char in name[:2]):
        return name
    return f"{flag} {name}"


def display_width(text: str) -> int:
    """Ширина строки в колонках моноширинного шрифта.

    Эмодзи и иероглифы занимают две колонки, флаг из двух региональных
    индикаторов — тоже две, а не две по отдельности.
    """

    width = 0
    index = 0
    while index < len(text):
        char = text[index]
        code = ord(char)

        if code == 0xFE0F or unicodedata.combining(char):
            index += 1
            continue

        if 0x1F1E6 <= code <= 0x1F1FF:
            # Пара региональных индикаторов рисуется одним флагом.
            if index + 1 < len(text) and 0x1F1E6 <= ord(text[index + 1]) <= 0x1F1FF:
                index += 2
            else:
                index += 1
            width += 2
            continue

        wide = unicodedata.east_asian_width(char) in {"W", "F"}
        width += 2 if wide else 1
        index += 1

    return width


def _load_block(
    settings: Settings,
    speeds: dict[str, NodeSpeed] | None,
) -> str:
    """Секция со скоростями: названия выровнены, стрелка вплотную к числу."""

    title = messages.SERVERS_LOAD_TITLE
    if not speeds:
        return f"{title}\n{messages.SERVERS_LOAD_PENDING}"

    entries: list[tuple[str, NodeSpeed]] = []
    width = 0
    for config in settings.node_map.values():
        speed = speeds.get(config.uuid)
        if speed is None:
            continue
        name = html.escape(config.name)
        entries.append((name, speed))
        width = max(width, display_width(name))

    if not entries:
        return f"{title}\n{messages.SERVERS_LOAD_PENDING}"

    total_down = sum(speed.download_mbps for _, speed in entries)
    total_up = sum(speed.upload_mbps for _, speed in entries)

    # Ширина колонок — по самому длинному числу, включая итог:
    # стрелка приклеена к числу, а колонки выровнены по левому краю.
    down_width = max(
        len(f"↓{value:.1f}")
        for value in [total_down, *(speed.download_mbps for _, speed in entries)]
    )

    rows: list[str] = []

    def line(label: str, down: float, up: float) -> str:
        padding = " " * max(width - display_width(label), 0)
        down_token = f"↓{down:.1f}".ljust(down_width)
        return f"{label}{padding}  {down_token} · ↑{up:.1f}".rstrip()

    for name, speed in entries:
        rows.append(line(name, speed.download_mbps, speed.upload_mbps))

    rows.append(line(messages.SERVERS_LOAD_TOTAL, total_down, total_up))
    return f"{title}\n<pre>{chr(10).join(rows)}</pre>"


def format_nodes(
    snapshot: NodesSnapshot,
    settings: Settings,
    speeds: dict[str, NodeSpeed] | None = None,
) -> str:
    """Два списка — доступные и недоступные — плюс фактическая нагрузка."""

    available: list[str] = []
    unavailable: list[str] = []
    connected_uuids: set[str] = set()
    total_online = 0
    seen: set[str] = set()

    for node in sorted(snapshot.nodes, key=lambda item: _order(settings, item)):
        uuid = str(node.get("uuid") or "")
        seen.add(uuid)
        name = html.escape(display_name_with_flag(settings, node))

        if bool(node.get("isDisabled")):
            unavailable.append(
                messages.SERVER_UNAVAILABLE_REASON.format(
                    name=name,
                    reason=messages.SERVER_REASON_DISABLED,
                )
            )
        elif not bool(node.get("isConnected")):
            unavailable.append(messages.SERVER_UNAVAILABLE_LINE.format(name=name))
        else:
            connected_uuids.add(uuid)
            online = int(node.get("usersOnline") or 0)
            total_online += online
            available.append(
                messages.SERVER_AVAILABLE_LINE.format(name=name, online=online)
            )

    for config in settings.node_map.values():
        if config.uuid in seen:
            continue
        unavailable.append(
            messages.SERVER_UNAVAILABLE_REASON.format(
                name=html.escape(config.name),
                reason=messages.SERVER_REASON_NO_DATA,
            )
        )

    blocks: list[str] = []
    if available:
        blocks.append(messages.SERVERS_AVAILABLE_TITLE + "\n" + "\n".join(available))
    if unavailable:
        blocks.append(
            messages.SERVERS_UNAVAILABLE_TITLE + "\n" + "\n".join(unavailable)
        )
    blocks.append(messages.SERVERS_ONLINE_TOTAL.format(total=total_online))
    # Нагрузку показываем только по доступным нодам: у упавшей её нет.
    load_speeds = {
        uuid: speed for uuid, speed in (speeds or {}).items() if uuid in connected_uuids
    }
    blocks.append(_load_block(settings, load_speeds))
    blocks.append(
        messages.SERVERS_UPDATED.format(
            updated=format_datetime(snapshot.fetched_at.isoformat())
        )
    )
    if not snapshot.fresh:
        blocks.insert(0, messages.SERVERS_STALE_NOTE)

    return "\n\n".join(blocks)
