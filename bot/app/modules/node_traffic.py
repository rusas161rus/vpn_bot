"""Скорость нод: прирост счётчиков трафика между двумя замерами.

Remnawave не отдаёт готовые Мбит/с — только накопительные счётчики байт.
Поэтому скорость считается как дельта между замерами:
    Мбит/с = Δбайт × 8 / Δсекунд / 1_000_000
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any

# Реже, чем раз в 20 секунд, дельта слишком шумная.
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


def node_counters(
    metrics: list[dict[str, Any]],
) -> dict[str, tuple[int, int]]:
    """Суммарные (upload, download) по каждой ноде из inboundsStats."""

    counters: dict[str, tuple[int, int]] = {}
    for node in metrics:
        uuid = str(node.get("nodeUuid") or "")
        if not uuid:
            continue
        upload = 0
        download = 0
        for inbound in node.get("inboundsStats") or []:
            upload += parse_bytes(inbound.get("upload"))
            download += parse_bytes(inbound.get("download"))
        counters[uuid] = (upload, download)
    return counters


def mbps(delta_bytes: int, seconds: float) -> float | None:
    """Перевести прирост байт за интервал в Мбит/с."""

    if seconds <= 0 or delta_bytes < 0:
        return None
    return delta_bytes * 8 / seconds / 1_000_000


class NodeTrafficTracker:
    """Хранит предыдущий замер и считает скорость при следующем."""

    def __init__(
        self,
        min_interval: float = MIN_INTERVAL_SECONDS,
        max_interval: float = MAX_INTERVAL_SECONDS,
    ) -> None:
        self._min_interval = min_interval
        self._max_interval = max_interval
        self._counters: dict[str, tuple[int, int]] = {}
        self._speeds: dict[str, NodeSpeed] = {}
        self._sampled_at: float = 0.0

    def speeds(self) -> dict[str, NodeSpeed]:
        """Последние рассчитанные скорости по uuid ноды."""

        return dict(self._speeds)

    def update(
        self,
        metrics: list[dict[str, Any]],
        *,
        now: float | None = None,
    ) -> dict[str, NodeSpeed]:
        """Принять новый замер; вернуть актуальные скорости."""

        current = time.monotonic() if now is None else now
        counters = node_counters(metrics)

        if not self._counters:
            self._counters = counters
            self._sampled_at = current
            return dict(self._speeds)

        elapsed = current - self._sampled_at
        if elapsed > self._max_interval:
            # Слишком давно: считаем это новым стартом, а не средней за сутки.
            self._counters = counters
            self._sampled_at = current
            self._speeds = {}
            return {}

        if elapsed < self._min_interval:
            return dict(self._speeds)

        speeds: dict[str, NodeSpeed] = {}
        for uuid, (upload, download) in counters.items():
            previous = self._counters.get(uuid)
            if previous is None:
                continue
            down_rate = mbps(download - previous[1], elapsed)
            up_rate = mbps(upload - previous[0], elapsed)
            if down_rate is None and up_rate is None:
                continue
            speeds[uuid] = NodeSpeed(
                download_mbps=down_rate or 0.0,
                upload_mbps=up_rate or 0.0,
            )

        self._counters = counters
        self._speeds = speeds
        self._sampled_at = current
        return dict(speeds)
