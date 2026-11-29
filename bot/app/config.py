"""Настройки бота: читаются из .env и переменных окружения.

Правило проекта: пустое значение переменной выключает функцию,
отсутствие обязательной переменной останавливает запуск с понятной ошибкой.
"""

from __future__ import annotations

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Все настройки приложения в одном объекте.

    pydantic-settings сам читает файл .env из рабочего каталога.
    Имена полей совпадают с именами переменных без учёта регистра:
    поле telegram_bot_token читает TELEGRAM_BOT_TOKEN.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Обязательное поле: без токена бот не стартует.
    telegram_bot_token: str = Field(min_length=10)

    # Необязательные поля: значения по умолчанию безопасны.
    telegram_admin_chat_id: int = 0
    admin_telegram_ids: str = ""
    log_level: str = "INFO"
    tz: str = "Europe/Moscow"

    @property
    def admin_ids(self) -> set[int]:
        """Разобрать ADMIN_TELEGRAM_IDS="1,2,3" в множество чисел.

        Пустая строка или лишние пробелы не должны ломать разбор.
        """

        return {
            int(value)
            for value in self.admin_telegram_ids.replace(" ", "").split(",")
            if value
        }
