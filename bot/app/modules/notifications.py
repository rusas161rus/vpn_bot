"""Очередь уведомлений: постановка в БД и доставка через Telegram."""

from __future__ import annotations

import logging

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError

from app.config import Settings
from app.modules.database import Database

logger = logging.getLogger(__name__)


class NotificationService:
    """Единая точка отправки фоновых сообщений.

    Сообщение сначала попадает в notification_outbox, поэтому падение
    Telegram или перезапуск бота не теряет уведомление.
    """

    def __init__(self, db: Database, settings: Settings) -> None:
        self._db = db
        self._settings = settings

    async def notify(
        self,
        *,
        chat_id: int,
        text: str,
        kind: str,
        cooldown_key: str | None = None,
        delay_seconds: int = 0,
    ) -> bool:
        """Поставить сообщение в очередь. False — дубль по cooldown_key."""

        notification_id = await self._db.enqueue_notification(
            chat_id=chat_id,
            text=text,
            notification_type=kind,
            cooldown_key=cooldown_key,
            delay_seconds=delay_seconds,
            max_attempts=self._settings.outbox_max_attempts,
        )
        return notification_id is not None

    async def deliver(self, bot: Bot, limit: int | None = None) -> dict[str, int]:
        """Отправить пачку готовых сообщений и обновить их статусы."""

        batch = await self._db.claim_notifications(
            limit or self._settings.outbox_batch_size
        )
        sent = 0
        failed = 0

        for item in batch:
            try:
                await bot.send_message(
                    chat_id=int(item["chat_id"]),
                    text=str(item["message_text"]),
                    parse_mode="HTML",
                )
            except TelegramAPIError as exc:
                failed += 1
                delay = self._settings.outbox_retry_base_seconds * (
                    int(item["id"]) % 5 + 1
                )
                logger.warning(
                    "Не доставлено уведомление %s: %s",
                    item["id"],
                    exc,
                )
                await self._db.notification_retry(
                    int(item["id"]),
                    str(exc),
                    delay,
                )
            else:
                sent += 1
                await self._db.notification_sent(int(item["id"]))

        return {"claimed": len(batch), "sent": sent, "failed": failed}
