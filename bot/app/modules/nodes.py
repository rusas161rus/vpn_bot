"""Список серверов: кэш ответа панели и текст для Telegram."""

from __future__ import annotations

import html
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from app.config import NodeConfig, Settings
from app.modules import messages
from app.modules.remnawave import RemnawaveClient, RemnawaveError
from app.modules.subscriptions import format_datetime

# Позиция неизвестной ноды в списке — после всех, что есть в карте.
UNKNOWN_POSITION = 10_000

EMOJI_ONLINE = "🟢"
EMOJI_DOWN = "🔴"
EMOJI_DISABLED = "⚪️"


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
        self._fetched_at = datetime.now(tz=None).astimezone()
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
    name = _config_by_uuid(settings).get(uuid)
    if name is not None:
        return name.name
    return str(node.get("name") or uuid or "без имени")


def _config_by_uuid(settings: Settings) -> dict[str, NodeConfig]:
    return {config.uuid: config for config in settings.node_map.values()}


def _memory_percent(node: dict[str, Any]) -> int | None:
    """Занятая память в процентах по данным самой ноды."""

    system = node.get("system") or {}
    stats = system.get("stats") or {}
    try:
        used = float(stats.get("memoryUsed") or 0)
        free = float(stats.get("memoryFree") or 0)
    except (TypeError, ValueError):
        return None
    total = used + free
    if total <= 0:
        return None
    return round(used / total * 100)


def _load_average(node: dict[str, Any]) -> float | None:
    """Первое значение load average (за одну минуту)."""

    system = node.get("system") or {}
    stats = system.get("stats") or {}
    values = stats.get("loadAvg")
    if not isinstance(values, list) or not values:
        return None
    try:
        return float(values[0])
    except (TypeError, ValueError):
        return None


def _details(node: dict[str, Any]) -> str:
    """Строка состояния: онлайн, нагрузка, память либо причина недоступности."""

    if bool(node.get("isDisabled")):
        return messages.SERVER_DISABLED_LINE
    if not bool(node.get("isConnected")):
        return messages.SERVER_DOWN_LINE

    parts = [
        messages.SERVER_ONLINE_PART.format(online=int(node.get("usersOnline") or 0))
    ]
    load = _load_average(node)
    if load is not None:
        parts.append(messages.SERVER_LOAD_PART.format(load=f"{load:.2f}"))
    memory = _memory_percent(node)
    if memory is not None:
        parts.append(messages.SERVER_MEMORY_PART.format(percent=memory))
    return " · ".join(parts)


def _emoji(node: dict[str, Any]) -> str:
    if bool(node.get("isDisabled")):
        return EMOJI_DISABLED
    return EMOJI_ONLINE if bool(node.get("isConnected")) else EMOJI_DOWN


def format_nodes(snapshot: NodesSnapshot, settings: Settings) -> str:
    """Готовый текст со списком серверов и общим онлайном."""

    header = messages.SERVERS_HEADER.format(
        updated=format_datetime(snapshot.fetched_at.isoformat())
    )
    blocks = [header]
    if not snapshot.fresh:
        blocks.append(messages.SERVERS_STALE_NOTE)

    total_online = 0
    seen: set[str] = set()
    for node in sorted(snapshot.nodes, key=lambda item: _order(settings, item)):
        uuid = str(node.get("uuid") or "")
        seen.add(uuid)
        total_online += int(node.get("usersOnline") or 0)
        blocks.append(
            messages.SERVER_LINE.format(
                emoji=_emoji(node),
                name=html.escape(_display_name(settings, node)),
                details=html.escape(_details(node)),
            )
        )

    missing = [
        config.name for config in settings.node_map.values() if config.uuid not in seen
    ]
    if missing:
        blocks.append(
            messages.SERVERS_MISSING.format(names=html.escape(", ".join(missing)))
        )

    blocks.append(messages.SERVERS_TOTAL.format(total=total_online))
    return "\n\n".join(blocks)
