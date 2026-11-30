"""Синхронизация кэша подписок из Remnawave."""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

from app.modules.database import Database
from app.modules.remnawave import RemnawaveClient

logger = logging.getLogger(__name__)


def parse_datetime(value: Any) -> datetime | None:
    """ISO-строка панели → datetime с часовым поясом."""

    raw = str(value or "").strip()
    if not raw:
        return None
    try:
        return datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None


def row_from_user(user: dict[str, Any]) -> dict[str, Any]:
    """Привести объект пользователя Remnawave к строке таблицы subscriptions."""

    traffic = user.get("userTraffic") or {}
    telegram_id = user.get("telegramId")
    return {
        "remnawave_user_id": int(user["id"]),
        "telegram_id": int(telegram_id) if telegram_id else None,
        "username": str(user.get("username") or "") or None,
        "status": str(user.get("status") or "UNKNOWN"),
        "expire_at": parse_datetime(user.get("expireAt")),
        "used_bytes": float(traffic.get("usedTrafficBytes") or 0),
        "limit_bytes": float(user.get("trafficLimitBytes") or 0),
        "subscription_url": user.get("subscriptionUrl"),
        "short_uuid": user.get("shortUuid"),
    }


async def sync_subscriptions(
    remnawave: RemnawaveClient,
    db: Database,
) -> int:
    """Обновить кэш подписок и вернуть их количество."""

    users = await remnawave.users_stream()
    rows = [row_from_user(user) for user in users if user.get("id") is not None]

    await db.upsert_subscriptions(rows)
    await db.delete_subscriptions_except([row["remnawave_user_id"] for row in rows])

    logger.info("Кэш подписок обновлён: %s", len(rows))
    return len(rows)
