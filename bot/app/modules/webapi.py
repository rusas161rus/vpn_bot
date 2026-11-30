"""Клиент web API кабинета: подтверждение входа по deep link.

У бота нет входящих портов, поэтому браузер не может «позвонить» боту.
Схема обратная: браузер открывает deep link, бот сам сообщает вебу,
что этот telegram_id действительно нажал Start. Токен бота остаётся
на сервере A и на веб не попадает.
"""

from __future__ import annotations

import logging
from typing import Any

import httpx

from app.config import Settings

logger = logging.getLogger(__name__)

# Префикс полезной нагрузки в /start: `web_<32 hex>`.
WEB_LOGIN_PREFIX = "web_"

# Границы длины токена: 16..128 символов. Всё остальное — не наш случай.
MIN_TOKEN_LENGTH = 16
MAX_TOKEN_LENGTH = 128


def parse_web_login(args: str | None) -> str | None:
    """Достать токен из `web_<token>`; None — обычный /start или мусор."""

    if not args or not args.startswith(WEB_LOGIN_PREFIX):
        return None

    token = args[len(WEB_LOGIN_PREFIX) :].strip()
    if not MIN_TOKEN_LENGTH <= len(token) <= MAX_TOKEN_LENGTH:
        return None
    return token


class WebApiClient:
    """Тонкая обёртка над web API: без повторов для изменяющих запросов."""

    def __init__(
        self,
        settings: Settings,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._settings = settings
        self._client = httpx.AsyncClient(
            base_url=(settings.web_api_url or "").rstrip("/"),
            headers={"Authorization": f"Bearer {settings.web_api_token}"},
            timeout=httpx.Timeout(settings.web_api_timeout_seconds, connect=5.0),
            transport=transport,
        )

    @property
    def enabled(self) -> bool:
        """Функция включена, только если заданы и адрес, и токен."""

        return bool(self._settings.web_api_url and self._settings.web_api_token)

    async def close(self) -> None:
        """Закрыть соединения при остановке бота."""

        await self._client.aclose()

    async def confirm_web_login(
        self,
        token: str,
        telegram_id: int,
        username: str | None,
    ) -> bool:
        """Сообщить вебу, что вход подтверждён именно этим пользователем.

        Ошибки веба не должны ломать бота: возвращаем False и пишем в лог,
        а пользователь видит понятный текст, а не стектрейс.
        """

        if not self.enabled:
            return False

        try:
            response = await self._client.post(
                "/api/v1/auth/telegram/confirm",
                json={
                    "token": token,
                    "telegram_id": telegram_id,
                    "username": username,
                },
            )
        except httpx.HTTPError as exc:
            logger.warning("Web API: подтверждение входа не отправлено: %s", exc)
            return False

        if response.status_code == 204:
            return True

        logger.warning("Web API: confirm ответил HTTP %s", response.status_code)
        return False

    async def fetch_discount(self, telegram_id: int) -> dict[str, Any] | None:
        """Скидка пользователя из кабинета.

        None — API выключен или недоступен: бот не выдумывает скидку,
        а честно говорит «не удалось получить». Ответ без скидки приходит
        как `{"has_discount": false}` и это не None.
        """

        if not self.enabled:
            return None

        try:
            response = await self._client.get(
                f"/api/v1/discounts/by-telegram/{telegram_id}"
            )
        except httpx.HTTPError as exc:
            logger.warning("Web API: скидка недоступна: %s", exc)
            return None

        if response.status_code != 200:
            logger.warning("Web API: скидка ответила HTTP %s", response.status_code)
            return None

        try:
            data = response.json()
        except ValueError:
            logger.warning("Web API: скидка вернула не JSON")
            return None

        return data if isinstance(data, dict) else None

    async def fetch_config(self) -> dict[str, Any] | None:
        """Флаги бота из кабинета.

        None — API выключен или недоступен. Это не ошибка: бот продолжает
        работать с последними известными значениями из своей БД.
        """

        if not self.enabled:
            return None

        try:
            response = await self._client.get("/api/v1/bot/config")
        except httpx.HTTPError as exc:
            logger.warning("Web API: конфигурация недоступна: %s", exc)
            return None

        if response.status_code != 200:
            logger.warning("Web API: config ответил HTTP %s", response.status_code)
            return None

        try:
            data = response.json()
        except ValueError:
            logger.warning("Web API: config вернул не JSON")
            return None

        return data if isinstance(data, dict) else None

    async def send_heartbeat(self, payload: dict[str, Any]) -> bool:
        """Отправить пульс для админки; False — не получилось."""

        if not self.enabled:
            return False

        try:
            response = await self._client.post("/api/v1/bot/heartbeat", json=payload)
        except httpx.HTTPError as exc:
            logger.warning("Web API: пульс не отправлен: %s", exc)
            return False

        if response.status_code != 204:
            logger.warning("Web API: пульс ответил HTTP %s", response.status_code)
            return False

        return True
