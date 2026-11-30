"""Мониторинг доступности нод: алерты админу о падении и восстановлении."""

from __future__ import annotations

import logging
from typing import Any

from app.config import Settings
from app.modules import messages
from app.modules.database import Database
from app.modules.node_traffic import NodeTrafficTracker
from app.modules.notifications import NotificationService
from app.modules.remnawave import RemnawaveClient, RemnawaveError

logger = logging.getLogger(__name__)


def node_transition(
    *,
    connected: bool,
    streak: int,
    alerted: bool,
    threshold: int,
) -> tuple[int, bool, bool]:
    """Вернуть (новый streak, алерт о падении, алерт о восстановлении).

    Алерт о падении — только после threshold подряд неудачных проверок:
    одиночный таймаут не должен будить админа.
    """

    if connected:
        return 0, False, alerted

    streak += 1
    return streak, streak >= threshold and not alerted, False


class NodeMonitorService:
    """Проверяет ноды из карты .env и помнит их состояние между запусками."""

    def __init__(
        self,
        db: Database,
        settings: Settings,
        remnawave: RemnawaveClient,
        notifications: NotificationService,
        traffic: NodeTrafficTracker,
    ) -> None:
        self._db = db
        self._settings = settings
        self._remnawave = remnawave
        self._notifications = notifications
        self._traffic = traffic

    async def run_once(self) -> dict[str, int]:
        """Один проход по всем нодам из карты."""

        if not self._settings.node_monitor_enabled:
            return {"checked": 0, "alerts": 0}

        # Метрики обновляем на каждом проходе: по ним считается скорость.
        try:
            metrics = await self._remnawave.nodes_metrics()
            self._traffic.update(metrics)
        except RemnawaveError:
            logger.warning("Не удалось получить метрики нод")

        try:
            nodes = await self._remnawave.nodes()
        except RemnawaveError:
            logger.warning("Не удалось получить список нод для мониторинга")
            return {"checked": 0, "alerts": 0}

        by_uuid: dict[str, dict[str, Any]] = {
            str(node.get("uuid") or ""): node for node in nodes
        }
        checked = 0
        alerts = 0

        for label, config in self._settings.node_map.items():
            node = by_uuid.get(config.uuid)
            if node is None:
                continue

            checked += 1
            await self._db.add_node_status(label, node)

            state = await self._db.node_state(label) or {}
            connected = bool(node.get("isConnected"))
            streak, alert, recover = node_transition(
                connected=connected,
                streak=int(state.get("down_streak") or 0),
                alerted=state.get("alerted_at") is not None,
                threshold=self._settings.node_down_threshold_checks,
            )
            await self._db.save_node_state(
                label,
                is_connected=connected,
                down_streak=streak,
                alerted=alert,
            )

            if alert:
                alerts += 1
                logger.warning("Нода %s недоступна (%s проверок)", label, streak)
                await self._notify(
                    messages.NODE_DOWN_ADMIN.format(
                        name=config.name,
                        checks=streak,
                    )
                )
            elif recover:
                alerts += 1
                logger.info("Нода %s снова доступна", label)
                await self._notify(messages.NODE_UP_ADMIN.format(name=config.name))

        return {"checked": checked, "alerts": alerts}

    async def _notify(self, text: str) -> None:
        """Алерты идут только администратору из .env."""

        chat_id = self._settings.telegram_admin_chat_id
        if chat_id is None:
            logger.warning("TELEGRAM_ADMIN_CHAT_ID не задан: алерт не отправлен")
            return

        await self._notifications.notify(
            chat_id=chat_id,
            text=text,
            kind="node_status",
        )
