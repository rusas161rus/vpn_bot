"""Точка входа бота: настройки, сервисы, polling и фоновые задачи."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import time
from datetime import UTC, datetime

from aiogram import Bot, Dispatcher
from aiogram.client.session.aiohttp import AiohttpSession

from app.config import Settings
from app.handlers import devices as devices_handler
from app.handlers import discount as discount_handler
from app.handlers import reissue as reissue_handler
from app.handlers import servers as servers_handler
from app.handlers import start as start_handler
from app.handlers import subscription as subscription_handler
from app.handlers import text as text_handler
from app.logger import setup_logging
from app.middleware import PrivateChatMiddleware
from app.modules.database import Database
from app.modules.device_monitor import DeviceMonitorService
from app.modules.node_monitor import NodeMonitorService
from app.modules.node_traffic import NodeTrafficTracker
from app.modules.nodes import NodesCache
from app.modules.notifications import NotificationService
from app.modules.reminders import ReminderService
from app.modules.remnawave import RemnawaveClient
from app.modules.sync import sync_subscriptions
from app.modules.webapi import WebApiClient

logger = logging.getLogger(__name__)


def create_dispatcher() -> Dispatcher:
    """Собрать Dispatcher. Новый раздел добавляется одной строкой."""

    dispatcher = Dispatcher()
    # Группы игнорируются полностью: бот отвечает только в личных чатах.
    dispatcher.message.outer_middleware(PrivateChatMiddleware())
    dispatcher.callback_query.outer_middleware(PrivateChatMiddleware())
    dispatcher.include_router(start_handler.router)
    dispatcher.include_router(subscription_handler.router)
    dispatcher.include_router(devices_handler.router)
    dispatcher.include_router(reissue_handler.router)
    dispatcher.include_router(servers_handler.router)
    dispatcher.include_router(discount_handler.router)
    # Общий текстовый роутер всегда последний.
    dispatcher.include_router(text_handler.router)
    return dispatcher


async def _outbox_loop(notifications: NotificationService, bot: Bot) -> None:
    """Доставлять очередь: чаще, когда есть что отправлять."""

    while True:
        try:
            result = await notifications.deliver(bot)
        except Exception:
            logger.exception("Очередь уведомлений: ошибка")
            await asyncio.sleep(10)
            continue
        await asyncio.sleep(2 if result["claimed"] else 10)


async def _sync_loop(
    remnawave: RemnawaveClient,
    db: Database,
    interval: int,
) -> None:
    """Обновлять кэш подписок для напоминаний и монитора устройств."""

    while True:
        try:
            await sync_subscriptions(remnawave, db)
        except Exception:
            logger.exception("Синхронизация подписок не удалась")
        await asyncio.sleep(interval)


async def _cleanup_loop(db: Database, settings: Settings) -> None:
    """Раз в час удалять просроченные служебные записи."""

    await asyncio.sleep(120)
    while True:
        try:
            result = await db.cleanup_expired_state(
                audit_days=settings.audit_retention_days,
                outbox_days=settings.outbox_retention_days,
            )
            if any(result.values()):
                logger.info("Очистка старых записей: %s", result)
        except Exception:
            logger.exception("Очистка старых записей не удалась")
        await asyncio.sleep(3600)


async def _reminders_loop(service: ReminderService, interval: int) -> None:
    """Напоминания о сроке и трафике."""

    await asyncio.sleep(60)
    while True:
        try:
            result = await service.run_once()
            if result["queued"]:
                logger.info("Напоминания: %s", result)
        except Exception:
            logger.exception("Напоминания: ошибка")
        await asyncio.sleep(interval)


async def _devices_loop(service: DeviceMonitorService, interval: int) -> None:
    """Поиск новых устройств."""

    await asyncio.sleep(90)
    while True:
        try:
            result = await service.run_once()
            if result["new"]:
                logger.info("Новые устройства: %s", result)
        except Exception:
            logger.exception("Монитор устройств: ошибка")
        await asyncio.sleep(interval)


async def _nodes_loop(service: NodeMonitorService, interval: int) -> None:
    """Проверка доступности нод."""

    await asyncio.sleep(30)
    while True:
        try:
            await service.run_once()
        except Exception:
            logger.exception("Монитор нод: ошибка")
        await asyncio.sleep(interval)


async def _config_loop(webapi: WebApiClient, db: Database, interval: int) -> None:
    """Забирать флаги из админки кабинета.

    Веб недоступен — не меняем ничего: бот работает с последними
    известными значениями из своей БД (fail-open).
    """

    await asyncio.sleep(30)
    while True:
        try:
            config = await webapi.fetch_config()
            if config is not None:
                flags = config.get("flags") or {}
                changed: list[str] = []
                for name in ("reissue", "device_monitor"):
                    value = flags.get(name)
                    if not isinstance(value, bool):
                        continue
                    if value != await db.feature_enabled(name):
                        await db.set_feature_flag(name, value)
                        changed.append(f"{name}={value}")
                if changed:
                    logger.info("Флаги из кабинета: %s", ", ".join(changed))
        except Exception:
            logger.exception("Опрос флагов кабинета не удался")
        await asyncio.sleep(interval)


async def _heartbeat_loop(
    webapi: WebApiClient,
    db: Database,
    settings: Settings,
    started_at: float,
) -> None:
    """Раз в 5 минут отправлять в кабинет пульс для админки."""

    await asyncio.sleep(60)
    while True:
        try:
            stats = await db.subscription_stats()
            payload = {
                "version": settings.app_version,
                "subscriptions": stats["subscriptions"],
                "active": stats["active"],
                "outbox_failed": await db.failed_notifications(),
                "nodes_online": await db.nodes_online(),
                "uptime_seconds": int(time.monotonic() - started_at),
                "sent_at": datetime.now(UTC).isoformat(),
            }
            await webapi.send_heartbeat(payload)
        except Exception:
            logger.exception("Пульс кабинета не отправлен")
        await asyncio.sleep(settings.heartbeat_interval_seconds)


async def _stop(tasks: list[asyncio.Task[None]]) -> None:
    """Остановить фоновые задачи и дождаться их завершения."""

    for task in tasks:
        task.cancel()
    for task in tasks:
        with contextlib.suppress(asyncio.CancelledError):
            await task


async def main() -> None:
    """Работать до Ctrl+C."""

    # Значения приходят из .env, mypy об этом не знает.
    settings = Settings()  # type: ignore[call-arg]
    setup_logging(settings.log_level)

    started_at = time.monotonic()
    db = Database(settings)
    await db.start()

    remnawave = RemnawaveClient(settings)
    # Клиент кабинета: пока WEB_API_URL пуст, он просто выключен.
    webapi = WebApiClient(settings)
    notifications = NotificationService(db, settings)
    reminders = ReminderService(db, settings, notifications)
    device_monitor = DeviceMonitorService(db, settings, remnawave, notifications)
    node_traffic = NodeTrafficTracker()
    node_monitor = NodeMonitorService(
        db,
        settings,
        remnawave,
        notifications,
        node_traffic,
    )
    nodes_cache = NodesCache(settings.nodes_cache_ttl_seconds)

    # Прокси обязателен там, где api.telegram.org недоступен напрямую.
    session = (
        AiohttpSession(proxy=settings.telegram_proxy_url)
        if settings.telegram_proxy_url
        else AiohttpSession()
    )
    bot = Bot(token=settings.telegram_bot_token, session=session)
    dispatcher = create_dispatcher()
    # aiogram подставляет эти объекты в обработчики по имени аргумента.
    dispatcher["db"] = db
    dispatcher["settings"] = settings
    dispatcher["remnawave"] = remnawave
    dispatcher["webapi"] = webapi
    dispatcher["nodes_cache"] = nodes_cache
    dispatcher["node_traffic"] = node_traffic

    tasks: list[asyncio.Task[None]] = [
        asyncio.create_task(_outbox_loop(notifications, bot)),
        asyncio.create_task(_cleanup_loop(db, settings)),
        asyncio.create_task(
            _sync_loop(
                remnawave,
                db,
                settings.subscriptions_sync_interval_seconds,
            )
        ),
        asyncio.create_task(
            _reminders_loop(reminders, settings.reminder_check_interval_seconds)
        ),
        asyncio.create_task(
            _devices_loop(
                device_monitor,
                settings.new_device_check_interval_seconds,
            )
        ),
        asyncio.create_task(
            _nodes_loop(node_monitor, settings.node_monitor_interval_seconds)
        ),
        asyncio.create_task(
            _config_loop(webapi, db, settings.config_poll_interval_seconds)
        ),
        asyncio.create_task(
            _heartbeat_loop(
                webapi,
                db,
                settings,
                started_at,
            )
        ),
    ]

    try:
        await bot.delete_webhook(drop_pending_updates=False)
        logger.info("Бот запущен, получаю обновления")
        await dispatcher.start_polling(bot)
    finally:
        await _stop(tasks)
        await bot.session.close()
        await remnawave.close()
        await webapi.close()
        await db.close()
        logger.info("Бот остановлен")


if __name__ == "__main__":
    with contextlib.suppress(KeyboardInterrupt, SystemExit):
        asyncio.run(main())
