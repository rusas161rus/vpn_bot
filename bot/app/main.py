"""Точка входа бота: настройки, логирование, регистрация обработчиков, polling."""

from __future__ import annotations

import asyncio
import logging

from aiogram import Bot, Dispatcher, Router
from aiogram.filters import CommandStart
from aiogram.types import Message

from app.config import Settings

logger = logging.getLogger(__name__)

# Роутер — набор обработчиков одной темы.
# Дальше появятся handlers/subscriptions.py, handlers/devices.py и т.д.
router = Router(name="start")


@router.message(CommandStart())
async def start_handler(message: Message) -> None:
    """Ответить на /start.

    aiogram сам передаёт объект сообщения: в нём автор, чат и текст.
    """

    logger.info("Команда /start от telegram_id=%s", message.from_user.id)
    await message.answer(
        "Бот работает.\n"
        "Дальше здесь появятся подписка, устройства и скидка."
    )


def create_dispatcher() -> Dispatcher:
    """Собрать Dispatcher и подключить роутеры."""

    dispatcher = Dispatcher()
    dispatcher.include_router(router)
    return dispatcher


def configure_logging(level: str) -> None:
    """Настроить единый формат логов для консоли."""

    logging.basicConfig(
        level=level.upper(),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    # aiogram на INFO печатает каждое обновление — это шумно.
    logging.getLogger("aiogram.event").setLevel(logging.WARNING)


async def main() -> None:
    """Запустить бота и держать его до остановки процесса."""

    settings = Settings()
    configure_logging(settings.log_level)

    bot = Bot(token=settings.telegram_bot_token)
    dispatcher = create_dispatcher()

    try:
        # Удаляем webhook: иначе Telegram не отдаст обновления через getUpdates.
        await bot.delete_webhook(drop_pending_updates=False)
        logger.info("Бот запущен, начинаю получать обновления")
        await dispatcher.start_polling(bot)
    finally:
        # Закрываем HTTP-сессию, чтобы не оставлять висящие соединения.
        await bot.session.close()
        logger.info("Бот остановлен")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        # Ctrl+C — штатная остановка, без трассировки в консоли.
        pass
