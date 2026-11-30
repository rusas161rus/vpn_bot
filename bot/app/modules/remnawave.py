"""Клиент API Remnawave: подписки, устройства и ноды.

Все HTTP-вызовы собраны здесь: обработчики не знают про сеть и JSON.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

import httpx

from app.config import Settings

logger = logging.getLogger(__name__)

# Статусы, при которых GET имеет смысл повторить.
RETRYABLE_STATUSES = {429, 500, 502, 503, 504}


class RemnawaveError(RuntimeError):
    """Панель ответила ошибкой или недоступна."""

    def __init__(self, status_code: int, message: str) -> None:
        super().__init__(f"Remnawave ({status_code}): {message}")
        self.status_code = status_code
        self.message = message


class RemnawaveClient:
    """Тонкая обёртка над REST API панели."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._client = httpx.AsyncClient(
            base_url=settings.remnawave_base_url.rstrip("/"),
            headers={"Authorization": f"Bearer {settings.remnawave_api_token}"},
            verify=settings.remnawave_verify_tls,
            timeout=httpx.Timeout(15.0, connect=5.0),
        )

    async def close(self) -> None:
        """Закрыть соединения при остановке бота."""

        await self._client.aclose()

    async def _request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        payload: dict[str, Any] | None = None,
    ) -> Any:
        """Выполнить запрос: GET повторяется, изменяющие запросы — никогда."""

        attempts = self._settings.remnawave_get_max_attempts if method == "GET" else 1
        delay = self._settings.remnawave_retry_base_seconds

        for attempt in range(1, attempts + 1):
            try:
                response = await self._client.request(
                    method,
                    path,
                    params=params,
                    json=payload,
                )
            except httpx.HTTPError as exc:
                if attempt == attempts:
                    raise RemnawaveError(0, f"сеть: {exc}") from exc
                logger.warning(
                    "Remnawave %s %s: %s, попытка %s/%s",
                    method,
                    path,
                    exc,
                    attempt,
                    attempts,
                )
            else:
                if response.status_code < 400:
                    return response.json()
                if response.status_code in RETRYABLE_STATUSES and attempt < attempts:
                    logger.warning(
                        "Remnawave %s %s: HTTP %s, попытка %s/%s",
                        method,
                        path,
                        response.status_code,
                        attempt,
                        attempts,
                    )
                else:
                    raise RemnawaveError(
                        response.status_code,
                        response.text[:300],
                    )

            await asyncio.sleep(delay * attempt)

        raise RemnawaveError(0, "исчерпаны попытки запроса")

    async def users_by_telegram_id(
        self,
        telegram_id: int,
    ) -> list[dict[str, Any]]:
        """Все подписки, привязанные к Telegram ID.

        Панель отдаёт их курсорными страницами, поэтому идём по nextCursor.
        """

        users: list[dict[str, Any]] = []
        cursor: str | None = None

        for _ in range(self._settings.remnawave_max_pages):
            params: dict[str, Any] = {
                "telegramId": str(telegram_id),
                "size": 250,
            }
            if cursor:
                params["cursor"] = cursor

            data = await self._request(
                "GET",
                "/api/users/stream",
                params=params,
            )
            page = (data or {}).get("response") or {}
            users.extend(page.get("users") or [])

            cursor = page.get("nextCursor")
            if not page.get("hasMore") or not cursor:
                return users

        logger.warning(
            "Remnawave: достигнут предел страниц (%s) для telegram_id=%s",
            self._settings.remnawave_max_pages,
            telegram_id,
        )
        return users

    async def users_stream(self) -> list[dict[str, Any]]:
        """Все подписки панели — для фоновой синхронизации кэша."""

        users: list[dict[str, Any]] = []
        cursor: str | None = None

        for _ in range(self._settings.remnawave_max_pages):
            params: dict[str, Any] = {"size": 250}
            if cursor:
                params["cursor"] = cursor

            data = await self._request(
                "GET",
                "/api/users/stream",
                params=params,
            )
            page = (data or {}).get("response") or {}
            users.extend(page.get("users") or [])

            cursor = page.get("nextCursor")
            if not page.get("hasMore") or not cursor:
                return users

        logger.warning(
            "Remnawave: достигнут предел страниц (%s) при синхронизации",
            self._settings.remnawave_max_pages,
        )
        return users

    async def get_user(self, user_id: int) -> dict[str, Any]:
        """Одна подписка по числовому userId."""

        data = await self._request("GET", f"/api/users/{user_id}")
        return (data or {}).get("response") or {}

    async def devices(self, user_id: int) -> list[dict[str, Any]]:
        """Устройства (HWID) конкретной подписки."""

        data = await self._request("GET", f"/api/hwid/devices/{user_id}")
        return ((data or {}).get("response") or {}).get("devices") or []

    async def delete_device(self, user_id: int, hwid: str) -> None:
        """Удалить одно устройство."""

        await self._request(
            "POST",
            "/api/hwid/devices/delete",
            payload={"userId": user_id, "hwid": hwid},
        )

    async def delete_all_devices(self, user_id: int) -> None:
        """Удалить все устройства подписки."""

        await self._request(
            "POST",
            "/api/hwid/devices/delete-all",
            payload={"userId": user_id},
        )

    async def revoke_subscription(self, user_id: int) -> None:
        """Перевыпустить ключи, сохранив короткий UUID и ссылку."""

        await self._request(
            "POST",
            f"/api/users/{user_id}/actions/revoke",
            payload={"revokeOnlyPasswords": True},
        )

    async def nodes(self) -> list[dict[str, Any]]:
        """Список нод с состоянием и онлайном."""

        data = await self._request("GET", "/api/nodes")
        return (data or {}).get("response") or []

    async def nodes_metrics(self) -> list[dict[str, Any]]:
        """Метрики нод: онлайн и накопительные счётчики трафика."""

        data = await self._request("GET", "/api/system/nodes/metrics")
        response = (data or {}).get("response") or {}
        return response.get("nodes") or []
