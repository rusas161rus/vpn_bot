"""Настройки бота: единственное место, где читается .env.

Правило: поле без значения по умолчанию обязательно — без него бот не стартует.
Пустое значение необязательного поля = функция выключена.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote_plus

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# bot/ — корень проекта; .env лежит там же.
BASE_DIR = Path(__file__).resolve().parent.parent
ENV_FILE = BASE_DIR / ".env"


@dataclass(frozen=True, slots=True)
class NodeConfig:
    """Одна нода: UUID в Remnawave и человекочитаемое имя."""

    uuid: str
    name: str


def _parse_node_map(raw: str) -> dict[str, NodeConfig]:
    """Разобрать REMNAWAVE_NODE_MAP с понятными ошибками.

    Поддерживаются оба формата:
        {"vps-msk-1": {"uuid": "...", "name": "Москва"}}
        {"vps-msk-1": "uuid"}   — старое, имя = метка
    """

    try:
        data = json.loads(raw or "{}")
    except json.JSONDecodeError as exc:
        raise ValueError(
            f"REMNAWAVE_NODE_MAP: некорректный JSON ({exc.msg}, позиция {exc.pos})"
        ) from exc

    if not isinstance(data, dict):
        raise ValueError(
            "REMNAWAVE_NODE_MAP: ожидается JSON-объект {метка: {uuid, name}}"
        )

    result: dict[str, NodeConfig] = {}
    for label, value in data.items():
        if isinstance(value, str):
            uuid, name = value.strip(), label
        elif isinstance(value, dict):
            uuid = str(value.get("uuid") or "").strip()
            name = str(value.get("name") or label).strip()
        else:
            raise ValueError(
                f"REMNAWAVE_NODE_MAP: значение {label!r} должно быть строкой или объектом"
            )
        if not uuid:
            raise ValueError(f"REMNAWAVE_NODE_MAP: у ноды {label!r} не указан uuid")
        result[label] = NodeConfig(uuid=uuid, name=name)

    return result


class Settings(BaseSettings):
    """Все настройки приложения в одном объекте."""

    model_config = SettingsConfigDict(
        env_file=ENV_FILE,
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # --- Telegram ---
    telegram_bot_token: str = Field(min_length=20)
    telegram_admin_chat_id: int | None = None
    admin_telegram_ids: str = ""
    telegram_proxy_url: str | None = None
    # Секунды между показами «Мой Telegram ID» одному пользователю.
    telegram_id_cooldown_seconds: int = 300

    # --- PostgreSQL (своя БД бота) ---
    db_host: str = "127.0.0.1"
    db_port: int = 5432
    db_name: str = "vpn_bot"
    db_user: str = "vpn_bot"
    db_password: str = ""
    db_sslmode: str = "require"
    db_min_pool: int = 1
    db_max_pool: int = 10

    # --- Remnawave ---
    remnawave_base_url: str
    remnawave_api_token: str
    remnawave_verify_tls: bool = True
    remnawave_users_cache_ttl_seconds: int = 300
    remnawave_get_max_attempts: int = 3
    remnawave_retry_base_seconds: float = 0.5
    remnawave_max_pages: int = 100

    # Карта нод: JSON-строка из .env, метка → uuid и отображаемое имя.
    remnawave_node_map: str = "{}"

    # --- Доступ и поведение ---
    require_active_subscription: bool = True
    allow_user_reissue: bool = True
    support_email: str | None = None
    web_app_base_url: str | None = None

    # --- Веб-приложение (скидки), пока не запущено — пусто ---
    web_api_url: str | None = None
    web_api_token: str | None = None
    web_api_timeout_seconds: float = 5.0
    web_api_cache_ttl_seconds: int = 60

    # --- Уведомления и напоминания ---
    new_device_notifications_enabled: bool = True
    new_device_check_interval_seconds: int = 300
    reminders_enabled: bool = True
    reminder_check_interval_seconds: int = 21600
    subscription_expiry_reminder_days: str = "7,3,1"
    traffic_usage_reminder_percent: str = "80,95"
    # Кэш подписок обновляется фоновой синхронизацией.
    subscriptions_sync_interval_seconds: int = 1800
    device_monitor_batch_size: int = 250

    # --- Доступность нод (без Grafana) ---
    node_monitor_enabled: bool = True
    node_monitor_interval_seconds: int = 60
    node_down_threshold_checks: int = 3
    # Список серверов кэшируется: частые нажатия не должны дёргать панель.
    nodes_cache_ttl_seconds: int = 30

    # --- Outbox ---
    outbox_max_attempts: int = 8
    outbox_retry_base_seconds: int = 15
    outbox_batch_size: int = 20

    # --- Хранение ---
    audit_retention_days: int = 30
    outbox_retention_days: int = 30

    # --- Задел на мониторинг (Grafana/VM). Сейчас выключен. ---
    monitoring_enabled: bool = False

    # --- Прочее ---
    log_level: str = "INFO"
    tz: str = "Europe/Moscow"

    @field_validator("remnawave_node_map")
    @classmethod
    def valid_node_map(cls, value: str) -> str:
        """Проверить JSON при старте, а не при первом показе серверов."""

        _parse_node_map(value)
        return value

    @field_validator("telegram_admin_chat_id", mode="before")
    @classmethod
    def empty_int_to_none(cls, value: object) -> object:
        """Пустое значение в .env считать отсутствующим, а не ошибкой."""

        if value is None or value == "":
            return None
        return value

    @property
    def node_map(self) -> dict[str, NodeConfig]:
        """Разобранная карта нод с сохранением порядка из .env."""

        return _parse_node_map(self.remnawave_node_map)

    def node_uuid(self, label: str) -> str | None:
        """UUID ноды по технической метке; None, если метки нет в карте."""

        node = self.node_map.get(label)
        return node.uuid if node else None

    def node_display_name(self, label: str) -> str:
        """Отображаемое имя; неизвестная метка возвращается как есть."""

        node = self.node_map.get(label)
        return node.name if node else label

    @property
    def admin_ids(self) -> set[int]:
        """ADMIN_TELEGRAM_IDS="111,222" → {111, 222}."""

        return {
            int(value.strip())
            for value in self.admin_telegram_ids.split(",")
            if value.strip()
        }

    @property
    def expiry_reminder_days(self) -> tuple[int, ...]:
        """SUBSCRIPTION_EXPIRY_REMINDER_DAYS="7,3,1" → (7, 3, 1)."""

        return tuple(
            int(value.strip())
            for value in self.subscription_expiry_reminder_days.split(",")
            if value.strip()
        )

    @property
    def traffic_reminder_percent(self) -> tuple[int, ...]:
        """TRAFFIC_USAGE_REMINDER_PERCENT="80,95" → (80, 95)."""

        return tuple(
            int(value.strip())
            for value in self.traffic_usage_reminder_percent.split(",")
            if value.strip()
        )

    @property
    def database_dsn(self) -> str:
        """Строка подключения; пароль экранируется от @ : / ? #."""

        return (
            f"postgresql://{self.db_user}:{quote_plus(self.db_password)}"
            f"@{self.db_host}:{self.db_port}/{self.db_name}"
        )

    def public_summary(self) -> dict[str, object]:
        """Безопасная сводка для /diag — без токенов и паролей."""

        return {
            "db_host": self.db_host,
            "db_name": self.db_name,
            "remnawave_base_url": self.remnawave_base_url,
            "remnawave_verify_tls": self.remnawave_verify_tls,
            "node_monitor_enabled": self.node_monitor_enabled,
            "nodes": len(self.node_map),
            "monitoring_enabled": self.monitoring_enabled,
            "reminders_interval": self.reminder_check_interval_seconds,
        }
