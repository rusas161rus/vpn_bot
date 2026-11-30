"""Скорость нод из статистики интерфейса Remnawave.

`GET /api/nodes` отдаёт готовые значения в `system.stats.interface`:

    rxBytesPerSec / txBytesPerSec — байты в секунду;
    rxTotal / txTotal            — накопительные счётчики.

Для VPN-ноды трафик от клиентов — это приём (rx), клиентам — передача (tx).
Поэтому «скачивание» считается из tx, «отдача» — из rx.

Если нода не отдаёт интерфейс, используется резервный расчёт по приросту
rxTotal/txTotal между двумя замерами.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any

# Реже, чем раз в 20 секунд, дельта слишком шумная (только для резерва).
MIN_INTERVAL_SECONDS = 20.0

# Если между замерами прошло больше трёх минут, средняя ничего не значит.
MAX_INTERVAL_SECONDS = 180.0


@dataclass(frozen=True, slots=True)
class NodeSpeed:
    """Скорость ноды в Мбит/с по направлениям."""

    download_mbps: float
    upload_mbps: float


def parse_bytes(value: Any) -> int:
    """Счётчики панели приходят строками: '123456' → 123456."""

    try:
        return int(float(str(value or "0").strip() or 0))
    except (TypeError, ValueError):
        return 0


def bytes_per_sec_to_mbps(value: Any) -> float | None:
    """Байты в секунду → Мбит/с; None, если значение не число."""

    try:
        rate = float(value)
    except (TypeError, ValueError):
        return None
    if rate < 0:
        return None
    return rate * 8 / 1_000_000


def mbps(delta_bytes: int, seconds: float) -> float | None:
    """Прирост байт за интервал → Мбит/с."""

    if seconds <= 0 or delta_bytes < 0:
        return None
    return delta_bytes * 8 / seconds / 1_000_000


def _interface(node: dict[str, Any]) -> dict[str, Any] | None:
    system = node.get("system") or {}
    stats = system.get("stats") or {}
    interface = stats.get("interface")
    return interface if isinstance(interface, dict) else None


def interface_speed(node: dict[str, Any]) -> NodeSpeed | None:
    """Мгновенная скорость из rxBytesPerSec/txBytesPerSec."""

    interface = _interface(node)
    if interface is None:
        return None

    download = bytes_per_sec_to_mbps(interface.get("txBytesPerSec"))
    upload = bytes_per_sec_to_mbps(interface.get("rxBytesPerSec"))
    if download is None and upload is None:
        return None
    return NodeSpeed(download_mbps=download or 0.0, upload_mbps=upload or 0.0)


def interface_totals(node: dict[str, Any]) -> tuple[int, int] | None:
    """Накопительные (rx, tx) для резервного расчёта."""

    interface = _interface(node)
    if interface is None:
        return None
    try:
        return (
            int(interface.get("rxTotal") or 0),
            int(interface.get("txTotal") or 0),
        )
    except (TypeError, ValueError):
        return None


class NodeTrafficTracker:
    """Хранит последние скорости и накопительные счётчики нод."""

    def __init__(
        self,
        min_interval: float = MIN_INTERVAL_SECONDS,
        max_interval: float = MAX_INTERVAL_SECONDS,
    ) -> None:
        self._min_interval = min_interval
        self._max_interval = max_interval
        self._speeds: dict[str, NodeSpeed] = {}
        self._totals: dict[str, tuple[int, int]] = {}
        self._sampled_at: float = 0.0

    def speeds(self) -> dict[str, NodeSpeed]:
        """Последние рассчитанные скорости по uuid ноды."""

        return dict(self._speeds)

    def update(
        self,
        nodes: list[dict[str, Any]],
        *,
        now: float | None = None,
    ) -> dict[str, NodeSpeed]:
        """Принять ответ /api/nodes и вернуть скорости."""

        current = time.monotonic() if now is None else now
        speeds: dict[str, NodeSpeed] = {}
        totals: dict[str, tuple[int, int]] = {}

        for node in nodes:
            uuid = str(node.get("uuid") or "")
            if not uuid:
                continue

            totals_now = interface_totals(node)
            if totals_now is not None:
                totals[uuid] = totals_now

            speed = interface_speed(node)
            if speed is not None:
                speeds[uuid] = speed

        # Резерв: только для нод, у которых нет мгновенных значений.
        elapsed = current - self._sampled_at
        if self._totals and self._min_interval <= elapsed <= self._max_interval:
            for uuid, (rx, tx) in totals.items():
                if uuid in speeds:
                    continue
                previous = self._totals.get(uuid)
                if previous is None:
                    continue
                download = mbps(tx - previous[1], elapsed)
                upload = mbps(rx - previous[0], elapsed)
                if download is None and upload is None:
                    continue
                speeds[uuid] = NodeSpeed(
                    download_mbps=download or 0.0,
                    upload_mbps=upload or 0.0,
                )

        self._totals = totals
        self._sampled_at = current
        self._speeds = speeds
        return dict(speeds)
