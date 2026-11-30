"""Напоминания о сроке подписки и расходе трафика."""

from __future__ import annotations

import math
from datetime import datetime
from typing import Any

from app.config import Settings
from app.modules import messages
from app.modules.database import Database
from app.modules.notifications import NotificationService
from app.modules.subscriptions import humanize_bytes


def days_left(expire_at: datetime | None, now: datetime) -> int | None:
    """Сколько полных дней осталось (с округлением вверх)."""

    if expire_at is None:
        return None
    seconds = (expire_at - now).total_seconds()
    return max(math.ceil(seconds / 86400), 0)


def traffic_percent(used: float, limit: float) -> int | None:
    """Процент израсходованного трафика; без лимита — None."""

    if limit <= 0:
        return None
    return int(used / limit * 100)


def next_cycle(
    previous: dict[str, Any] | None,
    used: float,
) -> tuple[float, int]:
    """Определить поколение счётчика.

    Панель сбрасывает usedTrafficBytes при продлении. Если значение упало
    больше чем вдвое — начинается новое поколение, и напоминания снова
    разрешены.
    """

    if previous is None:
        return used, 1

    last = float(previous.get("last_used_bytes") or 0)
    cycle = int(previous.get("cycle") or 1)

    if last > 0 and used < last / 2:
        return used, cycle + 1
    return used, cycle


def reminder_title(subscription: dict[str, Any]) -> str:
    """Имя подписки для текста напоминания."""

    return str(subscription.get("username") or subscription.get("remnawave_user_id"))


class ReminderService:
    """Проверяет активные подписки и ставит напоминания в очередь."""

    def __init__(
        self,
        db: Database,
        settings: Settings,
        notifications: NotificationService,
    ) -> None:
        self._db = db
        self._settings = settings
        self._notifications = notifications

    async def run_once(self, now: datetime | None = None) -> dict[str, int]:
        """Один проход по активным подпискам."""

        if not self._settings.reminders_enabled:
            return {"checked": 0, "queued": 0}

        current_time = now or datetime.now().astimezone()
        subscriptions = await self._db.active_subscriptions()

        queued = 0
        for subscription in subscriptions:
            queued += await self._expiry_reminder(subscription, current_time)
            queued += await self._traffic_reminder(subscription)

        return {"checked": len(subscriptions), "queued": queued}

    async def _expiry_reminder(
        self,
        subscription: dict[str, Any],
        now: datetime,
    ) -> int:
        """Напоминание за 7, 3 и 1 день до окончания."""

        user_id = int(subscription["remnawave_user_id"])
        telegram_id = subscription.get("telegram_id")
        expire_at = subscription.get("expire_at")

        if telegram_id is None or expire_at is None:
            return 0

        left = days_left(expire_at, now)
        if left is None or left not in self._settings.expiry_reminder_days:
            return 0

        key = f"expiry:{user_id}:{left}:{expire_at.date().isoformat()}"
        if await self._db.reminder_exists(key):
            return 0

        text = messages.EXPIRY_REMINDER.format(
            title=reminder_title(subscription),
            date=expire_at.strftime("%d.%m.%Y"),
            days=left,
        )
        await self._notifications.notify(
            chat_id=int(telegram_id),
            text=text,
            kind="reminder",
            cooldown_key=key,
        )
        await self._db.save_reminder(key, int(telegram_id), "expiry")
        return 1

    async def _traffic_reminder(self, subscription: dict[str, Any]) -> int:
        """Напоминание при достижении 80% и 95% лимита."""

        user_id = int(subscription["remnawave_user_id"])
        telegram_id = subscription.get("telegram_id")
        if telegram_id is None:
            return 0

        used = float(subscription.get("used_bytes") or 0)
        limit = float(subscription.get("limit_bytes") or 0)

        previous = await self._db.traffic_state(user_id)
        used_now, cycle = next_cycle(previous, used)
        await self._db.save_traffic_state(user_id, used_now, cycle)

        percent = traffic_percent(used, limit)
        if percent is None:
            return 0

        reached = [
            value
            for value in self._settings.traffic_reminder_percent
            if percent >= value
        ]
        if not reached:
            return 0

        threshold = max(reached)
        key = f"traffic:{user_id}:{threshold}:{cycle}"
        if await self._db.reminder_exists(key):
            return 0

        text = messages.TRAFFIC_REMINDER.format(
            title=reminder_title(subscription),
            percent=percent,
            used=humanize_bytes(used),
            limit=humanize_bytes(limit),
        )
        await self._notifications.notify(
            chat_id=int(telegram_id),
            text=text,
            kind="reminder",
            cooldown_key=key,
        )
        await self._db.save_reminder(key, int(telegram_id), "traffic")
        return 1
