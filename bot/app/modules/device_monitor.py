"""Монитор новых устройств: снимок в БД против ответа панели."""

from __future__ import annotations

import html
import logging
from datetime import UTC, datetime
from typing import Any

from app.config import Settings
from app.modules import messages
from app.modules.database import Database
from app.modules.devices import device_fields, device_title
from app.modules.notifications import NotificationService
from app.modules.remnawave import RemnawaveClient, RemnawaveError
from app.modules.subscriptions import format_datetime

logger = logging.getLogger(__name__)


def missing_hwids(known: set[str], current: set[str]) -> set[str]:
    """HWID, которые были и исчезли."""

    return known - current


class DeviceMonitorService:
    """Ищет новые устройства и уведомляет владельца.

    Первый полный обход только запоминает устройства: иначе после установки
    прилетело бы по сообщению на каждое уже подключённое устройство.
    """

    def __init__(
        self,
        db: Database,
        settings: Settings,
        remnawave: RemnawaveClient,
        notifications: NotificationService,
    ) -> None:
        self._db = db
        self._settings = settings
        self._remnawave = remnawave
        self._notifications = notifications

    async def run_once(self) -> dict[str, int]:
        """Один проход: либо базовая линия, либо порция активных подписок."""

        if not self._settings.new_device_notifications_enabled:
            return {"checked": 0, "new": 0}

        # Оперативный выключатель из feature_flags: можно снять без рестарта.
        if not await self._db.feature_enabled("device_monitor"):
            return {"checked": 0, "new": 0}

        baseline_done = await self._db.baseline_completed()
        if baseline_done:
            subscriptions = await self._db.device_candidates(
                self._settings.device_monitor_batch_size
            )
        else:
            subscriptions = await self._db.active_subscriptions()

        checked = 0
        found = 0
        checked_ids: list[int] = []

        for subscription in subscriptions:
            user_id = int(subscription["remnawave_user_id"])
            telegram_id = subscription.get("telegram_id")
            if telegram_id is None:
                continue

            try:
                devices = await self._remnawave.devices(user_id)
            except RemnawaveError:
                logger.warning(
                    "Не удалось получить устройства подписки %s",
                    user_id,
                )
                continue

            checked += 1
            checked_ids.append(user_id)
            # В режиме базовой линии только запоминаем: уведомлений нет.
            found += await self._process(
                subscription,
                devices,
                notify=baseline_done,
            )

        await self._db.mark_device_checks(checked_ids)

        if not baseline_done and checked:
            await self._db.complete_baseline()
            logger.info(
                "Базовая линия устройств записана: %s подписок, уведомлений нет",
                checked,
            )

        return {"checked": checked, "new": found}

    async def _process(
        self,
        subscription: dict[str, Any],
        devices: list[dict[str, Any]],
        *,
        notify: bool,
    ) -> int:
        user_id = int(subscription["remnawave_user_id"])
        telegram_id = int(subscription["telegram_id"])
        name = str(subscription.get("username") or user_id)

        known_rows = await self._db.known_devices(user_id)
        known = {row["hwid"]: row for row in known_rows}
        current = {
            str(device.get("hwid") or ""): device
            for device in devices
            if device.get("hwid")
        }

        created = 0
        for hwid, device in current.items():
            await self._db.upsert_known_device(
                user_id=user_id,
                telegram_id=telegram_id,
                subscription_name=name,
                device=device,
            )
            if not notify:
                continue
            if hwid in known:
                continue
            if await self._notify_new(telegram_id, user_id, name, device):
                created += 1

        for hwid in missing_hwids(set(known), set(current)):
            if await self._db.bump_missing_device(user_id, hwid):
                logger.info(
                    "Устройство %s исчезло у подписки %s",
                    hwid[:8],
                    user_id,
                )

        return created

    async def _notify_new(
        self,
        telegram_id: int,
        user_id: int,
        subscription_name: str,
        device: dict[str, Any],
    ) -> bool:
        hwid = str(device.get("hwid") or "")
        block = "\n".join([device_title(device), *device_fields(device)])
        text = messages.NEW_DEVICE_NOTICE.format(
            title=html.escape(subscription_name),
            device=block,
            detected=format_datetime(datetime.now(UTC), with_zone=True),
        )
        return await self._notifications.notify(
            chat_id=telegram_id,
            text=text,
            kind="new_device",
            cooldown_key=f"new_device:{user_id}:{hwid}",
        )
