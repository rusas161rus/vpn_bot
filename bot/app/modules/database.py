"""PostgreSQL: пул соединений, миграции и запросы бота."""

from __future__ import annotations

import asyncio
import json
import logging
import secrets
import ssl
from pathlib import Path
from typing import Any

import asyncpg

from app.config import Settings

logger = logging.getLogger(__name__)

MIGRATIONS_DIR = Path(__file__).resolve().parent / "migrations"

# Один ключ на все процессы бота: миграции выполняются строго по очереди.
MIGRATION_LOCK_KEY = 4815162342


async def _init_connection(connection: asyncpg.Connection) -> None:
    """Отдавать jsonb как dict, а не как строку — меньше json.loads по коду."""

    await connection.set_type_codec(
        "jsonb",
        encoder=json.dumps,
        decoder=json.loads,
        schema="pg_catalog",
    )


def build_ssl(mode: str) -> ssl.SSLContext | bool:
    """Преобразовать DB_SSLMODE в значение для asyncpg."""

    normalized = mode.strip().lower()
    if normalized in {"disable", "false", "off"}:
        return False
    if normalized in {"require", "true", "on", "prefer"}:
        # Канал шифруется, цепочка сертификатов не проверяется — как libpq require.
        context = ssl.create_default_context()
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
        return context
    if normalized in {"verify-ca", "verify-full"}:
        return ssl.create_default_context()
    raise ValueError(f"DB_SSLMODE: неизвестное значение {mode!r}")


class Database:
    """Пул соединений и операции, которым место вне Telegram-обработчиков."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._pool: asyncpg.Pool | None = None

    @property
    def pool(self) -> asyncpg.Pool:
        """Пул; обращение до start() — ошибка конфигурации, а не сетевой сбой."""

        if self._pool is None:
            raise RuntimeError("База не запущена: вызовите Database.start()")
        return self._pool

    async def start(self) -> None:
        """Подключиться и привести схему к актуальной версии."""

        await self._connect()
        await self.run_migrations()
        logger.info(
            "PostgreSQL подключён: %s:%s/%s",
            self._settings.db_host,
            self._settings.db_port,
            self._settings.db_name,
        )
        await self.recover_notifications()

    async def _connect(self) -> None:
        """Пять попыток с нарастающей паузой: база может стартовать позже."""

        attempts = 5
        for attempt in range(1, attempts + 1):
            try:
                self._pool = await asyncpg.create_pool(
                    dsn=self._settings.database_dsn,
                    min_size=self._settings.db_min_pool,
                    max_size=self._settings.db_max_pool,
                    ssl=build_ssl(self._settings.db_sslmode),
                    command_timeout=30,
                    init=_init_connection,
                )
                return
            except (OSError, asyncpg.PostgresError) as exc:
                if attempt == attempts:
                    raise
                logger.warning(
                    "PostgreSQL недоступен (%s/%s): %s",
                    attempt,
                    attempts,
                    exc,
                )
                await asyncio.sleep(2 * attempt)

    async def close(self) -> None:
        """Закрыть пул; повторный вызов безопасен."""

        if self._pool is not None:
            await self._pool.close()
            self._pool = None
            logger.info("Соединения с PostgreSQL закрыты")

    async def ping(self) -> bool:
        """Проверка живости БД для /diag."""

        try:
            await self.pool.fetchval("SELECT 1")
        except Exception:
            logger.exception("Проверка PostgreSQL не удалась")
            return False
        return True

    async def run_migrations(self) -> None:
        """Применить отсутствующие .sql из migrations/ по возрастанию номера."""

        versions: dict[int, Path] = {}
        for path in sorted(MIGRATIONS_DIR.glob("*.sql")):
            version = self._version_of(path)
            if version in versions:
                raise ValueError(
                    f"Дублируется номер миграции {version}: "
                    f"{versions[version].name} и {path.name}"
                )
            versions[version] = path

        async with self.pool.acquire() as connection:
            # Блокировка сессии: второй процесс ждёт, а не ломает схему.
            await connection.execute(
                "SELECT pg_advisory_lock($1::bigint)", MIGRATION_LOCK_KEY
            )
            try:
                await connection.execute(
                    """
                    CREATE TABLE IF NOT EXISTS schema_migrations (
                        version    integer PRIMARY KEY,
                        name       text NOT NULL,
                        applied_at timestamptz NOT NULL DEFAULT now()
                    )
                    """
                )
                applied = {
                    row["version"]
                    for row in await connection.fetch(
                        "SELECT version FROM schema_migrations"
                    )
                }
                for version, path in sorted(versions.items()):
                    if version in applied:
                        continue
                    sql = path.read_text(encoding="utf-8")
                    async with connection.transaction():
                        await connection.execute(sql)
                        await connection.execute(
                            """
                            INSERT INTO schema_migrations (version, name)
                            VALUES ($1, $2)
                            """,
                            version,
                            path.name,
                        )
                    logger.info("Применена миграция %s", path.name)
            finally:
                await connection.execute(
                    "SELECT pg_advisory_unlock($1::bigint)", MIGRATION_LOCK_KEY
                )

    @staticmethod
    def _version_of(path: Path) -> int:
        """0001_core.sql → 1."""

        try:
            return int(path.name.split("_", 1)[0])
        except ValueError as exc:
            raise ValueError(
                f"Имя миграции должно начинаться с номера: {path.name}"
            ) from exc

    # --- Пользователи ---

    async def register_user(
        self,
        telegram_id: int,
        *,
        username: str | None = None,
        first_name: str | None = None,
        last_name: str | None = None,
        language_code: str | None = None,
    ) -> None:
        """Запомнить пользователя и обновить время последней активности."""

        await self.pool.execute(
            """
            INSERT INTO users (
                telegram_id, username, first_name, last_name, language_code
            )
            VALUES ($1, $2, $3, $4, $5)
            ON CONFLICT (telegram_id) DO UPDATE
               SET username      = EXCLUDED.username,
                   first_name    = EXCLUDED.first_name,
                   last_name     = EXCLUDED.last_name,
                   language_code = EXCLUDED.language_code,
                   last_seen_at  = now()
            """,
            telegram_id,
            username,
            first_name,
            last_name,
            language_code,
        )

    # --- Аудит ---

    async def feature_enabled(self, feature: str) -> bool:
        """Оперативный флаг функции; отсутствие строки считаем включённым."""

        value = await self.pool.fetchval(
            "SELECT enabled FROM feature_flags WHERE feature = $1",
            feature,
        )
        return True if value is None else bool(value)

    async def set_feature_flag(self, feature: str, enabled: bool) -> None:
        """Записать флаг, пришедший из админки кабинета."""

        await self.pool.execute(
            """
            INSERT INTO feature_flags (feature, enabled, updated_at)
            VALUES ($1, $2, now())
            ON CONFLICT (feature) DO UPDATE
               SET enabled    = EXCLUDED.enabled,
                   updated_at = now()
            """,
            feature,
            enabled,
        )

    async def subscription_stats(self) -> dict[str, int]:
        """Сколько подписок в кэше: всего и активных — для пульса."""

        row = await self.pool.fetchrow(
            """
            SELECT count(*) AS total,
                   count(*) FILTER (WHERE status = 'ACTIVE') AS active
              FROM subscriptions
            """
        )
        if row is None:
            return {"subscriptions": 0, "active": 0}
        return {"subscriptions": int(row["total"]), "active": int(row["active"])}

    async def failed_notifications(self) -> int:
        """Сколько уведомлений сдалось после всех попыток."""

        failed = await self.pool.fetchval(
            "SELECT count(*) FROM notification_outbox WHERE status = 'failed'"
        )
        return int(failed or 0)

    async def nodes_online(self) -> int:
        """Сколько нод считаются подключёнными по последней проверке."""

        online = await self.pool.fetchval(
            "SELECT count(*) FROM node_state WHERE is_connected"
        )
        return int(online or 0)

    async def cleanup_expired_state(
        self,
        *,
        audit_days: int,
        outbox_days: int,
    ) -> dict[str, int]:
        """Удалить просроченные служебные записи и вернуть счётчики.

        Чистятся: журнал аудита, доставленная очередь, отметки напоминаний,
        отработавшие токены и диалоги, история проверок нод.
        """

        async with self.pool.acquire() as connection, connection.transaction():
            results = {
                "audit": await connection.execute(
                    """
                        DELETE FROM audit_events
                         WHERE created_at < now() - make_interval(days => $1)
                        """,
                    audit_days,
                ),
                "outbox": await connection.execute(
                    """
                        DELETE FROM notification_outbox
                         WHERE status IN ('sent', 'failed', 'cancelled')
                           AND updated_at < now() - make_interval(days => $1)
                        """,
                    outbox_days,
                ),
                "reminders": await connection.execute(
                    """
                        DELETE FROM reminder_deliveries
                         WHERE created_at < now() - make_interval(days => $1)
                        """,
                    audit_days,
                ),
                "actions": await connection.execute(
                    """
                        DELETE FROM pending_actions
                         WHERE (consumed_at IS NOT NULL OR expires_at < now())
                           AND created_at < now() - interval '1 day'
                        """
                ),
                "inputs": await connection.execute(
                    """
                        DELETE FROM pending_inputs
                         WHERE expires_at < now() - interval '1 day'
                        """
                ),
                "node_status": await connection.execute(
                    """
                        DELETE FROM node_status
                         WHERE checked_at < now() - make_interval(days => $1)
                        """,
                    audit_days,
                ),
            }

        def deleted(result: str) -> int:
            try:
                return int(result.split()[-1])
            except (IndexError, ValueError):
                return 0

        return {name: deleted(result) for name, result in results.items()}

    async def audit(
        self,
        *,
        actor_telegram_id: int | None,
        action: str,
        status: str,
        subscription_name: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        """Записать действие в журнал. Сбой журнала не ломает сценарий."""

        try:
            await self.pool.execute(
                """
                INSERT INTO audit_events (
                    actor_telegram_id, action, status, subscription_name, details
                )
                VALUES ($1, $2, $3, $4, $5::jsonb)
                """,
                actor_telegram_id,
                action,
                status,
                subscription_name,
                details or {},
            )
        except Exception:
            logger.exception("Не удалось записать событие аудита")

    # --- Одноразовые действия ---

    async def create_action(
        self,
        telegram_id: int,
        action: str,
        payload: dict[str, Any],
        *,
        ttl_seconds: int = 900,
    ) -> str:
        """Создать токен подтверждения и вернуть его."""

        token = secrets.token_urlsafe(16)
        await self.pool.execute(
            """
            INSERT INTO pending_actions (
                token, telegram_id, action, payload, expires_at
            )
            VALUES ($1, $2, $3, $4::jsonb, now() + make_interval(secs => $5))
            """,
            token,
            telegram_id,
            action,
            payload,
            ttl_seconds,
        )
        return token

    async def claim_action(
        self,
        token: str,
        telegram_id: int,
        action: str,
    ) -> dict[str, Any] | None:
        """Погасить токен и вернуть его payload; None — токен недействителен."""

        payload = await self.pool.fetchval(
            """
            UPDATE pending_actions
               SET consumed_at = now()
             WHERE token = $1
               AND telegram_id = $2
               AND action = $3
               AND consumed_at IS NULL
               AND expires_at > now()
            RETURNING payload
            """,
            token,
            telegram_id,
            action,
        )
        return payload if isinstance(payload, dict) else None

    # --- Многошаговый ввод ---

    async def set_pending_input(
        self,
        telegram_id: int,
        input_type: str,
        payload: dict[str, Any],
        *,
        ttl_seconds: int = 600,
    ) -> None:
        """Запомнить, какого текста ждёт бот от пользователя."""

        await self.pool.execute(
            """
            INSERT INTO pending_inputs (
                telegram_id, input_type, payload, expires_at
            )
            VALUES ($1, $2, $3::jsonb, now() + make_interval(secs => $4))
            ON CONFLICT (telegram_id) DO UPDATE
               SET input_type = EXCLUDED.input_type,
                   payload    = EXCLUDED.payload,
                   created_at = now(),
                   expires_at = EXCLUDED.expires_at
            """,
            telegram_id,
            input_type,
            payload,
            ttl_seconds,
        )

    async def get_pending_input(self, telegram_id: int) -> dict[str, Any] | None:
        """Незавершённый диалог или None, если его нет либо истёк срок."""

        row = await self.pool.fetchrow(
            """
            SELECT input_type, payload
              FROM pending_inputs
             WHERE telegram_id = $1 AND expires_at > now()
            """,
            telegram_id,
        )
        if row is None:
            return None
        return {
            "input_type": row["input_type"],
            "payload": row["payload"] if isinstance(row["payload"], dict) else {},
        }

    async def clear_pending_input(self, telegram_id: int) -> None:
        """Прервать диалог."""

        await self.pool.execute(
            "DELETE FROM pending_inputs WHERE telegram_id = $1",
            telegram_id,
        )

    # --- Примечания к устройствам ---

    async def device_notes(
        self,
        telegram_id: int,
        user_id: int,
    ) -> dict[str, str]:
        """Примечания подписки: hwid → текст."""

        rows = await self.pool.fetch(
            """
            SELECT hwid, note
              FROM device_notes
             WHERE telegram_id = $1 AND remnawave_user_id = $2
            """,
            telegram_id,
            user_id,
        )
        return {row["hwid"]: row["note"] for row in rows}

    async def save_device_note(
        self,
        telegram_id: int,
        user_id: int,
        hwid: str,
        note: str,
    ) -> None:
        """Сохранить или обновить примечание к устройству."""

        await self.pool.execute(
            """
            INSERT INTO device_notes (
                telegram_id, remnawave_user_id, hwid, note
            )
            VALUES ($1, $2, $3, $4)
            ON CONFLICT (telegram_id, remnawave_user_id, hwid) DO UPDATE
               SET note       = EXCLUDED.note,
                   updated_at = now()
            """,
            telegram_id,
            user_id,
            hwid,
            note,
        )

    async def delete_device_note(
        self,
        telegram_id: int,
        user_id: int,
        hwid: str,
    ) -> None:
        """Удалить примечание одного устройства."""

        await self.pool.execute(
            """
            DELETE FROM device_notes
             WHERE telegram_id = $1 AND remnawave_user_id = $2 AND hwid = $3
            """,
            telegram_id,
            user_id,
            hwid,
        )

    async def delete_all_device_notes(self, telegram_id: int, user_id: int) -> None:
        """Удалить примечания всех устройств подписки."""

        await self.pool.execute(
            """
            DELETE FROM device_notes
             WHERE telegram_id = $1 AND remnawave_user_id = $2
            """,
            telegram_id,
            user_id,
        )

    async def forget_subscription_devices(
        self,
        *,
        telegram_id: int,
        user_id: int,
    ) -> None:
        """Забыть все устройства подписки: снимок, примечания, историю проверок.

        Нужно после полного перевыпуска: старые HWID больше не существуют,
        и монитор не должен слать уведомления об их пропаже.
        """

        async with self.pool.acquire() as connection, connection.transaction():
            await connection.execute(
                "DELETE FROM known_devices WHERE remnawave_user_id = $1",
                user_id,
            )
            await connection.execute(
                """
                DELETE FROM device_notes
                 WHERE telegram_id = $1 AND remnawave_user_id = $2
                """,
                telegram_id,
                user_id,
            )
            await connection.execute(
                "DELETE FROM device_monitor_attempts WHERE remnawave_user_id = $1",
                user_id,
            )

    # --- Кэш подписок ---

    async def upsert_subscriptions(self, rows: list[dict[str, Any]]) -> None:
        """Обновить кэш подписок одним пакетом."""

        if not rows:
            return

        await self.pool.executemany(
            """
            INSERT INTO subscriptions (
                remnawave_user_id, telegram_id, username, status,
                expire_at, used_bytes, limit_bytes, subscription_url, short_uuid
            )
            VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9)
            ON CONFLICT (remnawave_user_id) DO UPDATE
               SET telegram_id      = EXCLUDED.telegram_id,
                   username         = EXCLUDED.username,
                   status           = EXCLUDED.status,
                   expire_at        = EXCLUDED.expire_at,
                   used_bytes       = EXCLUDED.used_bytes,
                   limit_bytes      = EXCLUDED.limit_bytes,
                   subscription_url = EXCLUDED.subscription_url,
                   short_uuid       = EXCLUDED.short_uuid,
                   updated_at       = now()
            """,
            [
                (
                    row["remnawave_user_id"],
                    row["telegram_id"],
                    row["username"],
                    row["status"],
                    row["expire_at"],
                    row["used_bytes"],
                    row["limit_bytes"],
                    row["subscription_url"],
                    row["short_uuid"],
                )
                for row in rows
            ],
        )

    async def delete_subscriptions_except(self, user_ids: list[int]) -> None:
        """Убрать из кэша подписки, которых больше нет в панели."""

        if not user_ids:
            return

        await self.pool.execute(
            "DELETE FROM subscriptions WHERE remnawave_user_id <> ALL($1::bigint[])",
            user_ids,
        )

    async def active_subscriptions(self) -> list[dict[str, Any]]:
        """Активные подписки с привязанным Telegram — для напоминаний."""

        rows = await self.pool.fetch(
            """
            SELECT remnawave_user_id, telegram_id, username,
                   expire_at, used_bytes, limit_bytes
              FROM subscriptions
             WHERE status = 'ACTIVE' AND telegram_id IS NOT NULL
             ORDER BY remnawave_user_id
            """
        )
        return [dict(row) for row in rows]

    # --- Очередь уведомлений ---

    async def enqueue_notification(
        self,
        *,
        chat_id: int,
        text: str,
        notification_type: str,
        cooldown_key: str | None = None,
        delay_seconds: int = 0,
        max_attempts: int = 8,
    ) -> int | None:
        """Поставить сообщение в очередь; дубль по cooldown_key отбрасывается."""

        return await self.pool.fetchval(
            """
            INSERT INTO notification_outbox (
                chat_id, message_text, notification_type,
                cooldown_key, next_attempt_at, max_attempts
            )
            VALUES ($1, $2, $3, $4, now() + make_interval(secs => $5), $6)
            ON CONFLICT DO NOTHING
            RETURNING id
            """,
            chat_id,
            text,
            notification_type,
            cooldown_key,
            delay_seconds,
            max_attempts,
        )

    async def claim_notifications(self, limit: int) -> list[dict[str, Any]]:
        """Забрать пачку готовых к отправке сообщений и пометить processing."""

        # Сообщение, застрявшее в processing (падение, зависшая отправка),
        # возвращаем в очередь: иначе оно не отправится уже никогда.
        await self.pool.execute(
            """
            UPDATE notification_outbox
               SET status = 'pending', updated_at = now()
             WHERE status = 'processing'
               AND updated_at < now() - interval '10 minutes'
            """
        )

        rows = await self.pool.fetch(
            """
            WITH due AS (
                SELECT id
                  FROM notification_outbox
                 WHERE status = 'pending' AND next_attempt_at <= now()
                 ORDER BY id
                 LIMIT $1
                 FOR UPDATE SKIP LOCKED
            )
            UPDATE notification_outbox AS outbox
               SET status = 'processing', updated_at = now()
              FROM due
             WHERE outbox.id = due.id
            RETURNING outbox.id, outbox.chat_id, outbox.message_text
            """,
            limit,
        )
        return [dict(row) for row in rows]

    async def recover_notifications(self) -> int:
        """Вернуть в очередь сообщения, застрявшие в processing при прошлом запуске."""

        result = await self.pool.execute(
            """
            UPDATE notification_outbox
               SET status = 'pending', updated_at = now()
             WHERE status = 'processing'
            """
        )
        try:
            recovered = int(result.split()[-1])
        except (IndexError, ValueError):
            recovered = 0
        if recovered:
            logger.warning("Очередь: возвращено в работу %s сообщений", recovered)
        return recovered

    async def notification_sent(self, notification_id: int) -> None:
        """Отметить успешную доставку."""

        await self.pool.execute(
            """
            UPDATE notification_outbox
               SET status = 'sent', sent_at = now(), updated_at = now()
             WHERE id = $1
            """,
            notification_id,
        )

    async def notification_retry(
        self,
        notification_id: int,
        error: str,
        delay_seconds: int,
    ) -> None:
        """Увеличить счётчик попыток; после предела — failed."""

        await self.pool.execute(
            """
            UPDATE notification_outbox
               SET attempts        = attempts + 1,
                   status          = CASE
                                       WHEN attempts + 1 >= max_attempts
                                       THEN 'failed'
                                       ELSE 'pending'
                                     END,
                   next_attempt_at = now() + make_interval(secs => $2),
                   last_error      = $3,
                   updated_at      = now()
             WHERE id = $1
            """,
            notification_id,
            delay_seconds,
            error[:500],
        )

    # --- Напоминания ---

    async def reminder_exists(self, reminder_key: str) -> bool:
        """Отправляли ли уже такое напоминание."""

        return bool(
            await self.pool.fetchval(
                "SELECT 1 FROM reminder_deliveries WHERE reminder_key = $1",
                reminder_key,
            )
        )

    async def save_reminder(
        self,
        reminder_key: str,
        telegram_id: int,
        reminder_type: str,
    ) -> None:
        """Запомнить отправленное напоминание."""

        await self.pool.execute(
            """
            INSERT INTO reminder_deliveries (reminder_key, telegram_id, reminder_type)
            VALUES ($1, $2, $3)
            ON CONFLICT (reminder_key) DO NOTHING
            """,
            reminder_key,
            telegram_id,
            reminder_type,
        )

    async def traffic_state(self, user_id: int) -> dict[str, Any] | None:
        """Поколение счётчика трафика для подписки."""

        row = await self.pool.fetchrow(
            """
            SELECT last_used_bytes, cycle
              FROM traffic_reminder_state
             WHERE remnawave_user_id = $1
            """,
            user_id,
        )
        return dict(row) if row is not None else None

    async def save_traffic_state(
        self,
        user_id: int,
        used_bytes: float,
        cycle: int,
    ) -> None:
        """Сохранить текущее значение и поколение."""

        await self.pool.execute(
            """
            INSERT INTO traffic_reminder_state (
                remnawave_user_id, last_used_bytes, cycle
            )
            VALUES ($1, $2, $3)
            ON CONFLICT (remnawave_user_id) DO UPDATE
               SET last_used_bytes = EXCLUDED.last_used_bytes,
                   cycle           = EXCLUDED.cycle,
                   updated_at      = now()
            """,
            user_id,
            used_bytes,
            cycle,
        )

    # --- Монитор устройств ---

    async def baseline_completed(self) -> bool:
        """Завершён ли первый полный обход устройств."""

        return bool(
            await self.pool.fetchval(
                """
                SELECT baseline_completed_at IS NOT NULL
                  FROM device_monitor_state
                 WHERE singleton = TRUE
                """
            )
        )

    async def complete_baseline(self) -> None:
        """Отметить, что исходное состояние устройств записано."""

        await self.pool.execute(
            """
            UPDATE device_monitor_state
               SET baseline_completed_at = now()
             WHERE singleton = TRUE
            """
        )

    async def known_devices(self, user_id: int) -> list[dict[str, Any]]:
        """Снимок устройств подписки из БД."""

        rows = await self.pool.fetch(
            """
            SELECT hwid, active, missing_checks
              FROM known_devices
             WHERE remnawave_user_id = $1
            """,
            user_id,
        )
        return [dict(row) for row in rows]

    async def upsert_known_device(
        self,
        *,
        user_id: int,
        telegram_id: int,
        subscription_name: str,
        device: dict[str, Any],
    ) -> None:
        """Записать или обновить устройство в снимке."""

        await self.pool.execute(
            """
            INSERT INTO known_devices (
                remnawave_user_id, hwid, telegram_id, subscription_name, device
            )
            VALUES ($1, $2, $3, $4, $5::jsonb)
            ON CONFLICT (remnawave_user_id, hwid) DO UPDATE
               SET telegram_id       = EXCLUDED.telegram_id,
                   subscription_name = EXCLUDED.subscription_name,
                   device            = EXCLUDED.device,
                   last_seen_at      = now(),
                   missing_checks    = 0,
                   active            = TRUE
            """,
            user_id,
            str(device.get("hwid") or ""),
            telegram_id,
            subscription_name,
            device,
        )

    async def bump_missing_device(self, user_id: int, hwid: str) -> bool:
        """Отметить отсутствие устройства; True — если пора считать удалённым."""

        active = await self.pool.fetchval(
            """
            UPDATE known_devices
               SET missing_checks = missing_checks + 1,
                   active = (missing_checks + 1) < 2
             WHERE remnawave_user_id = $1 AND hwid = $2
            RETURNING active
            """,
            user_id,
            hwid,
        )
        return active is False

    async def device_candidates(self, limit: int) -> list[dict[str, Any]]:
        """Активные подписки, которые дольше всех не проверялись."""

        rows = await self.pool.fetch(
            """
            SELECT subs.remnawave_user_id, subs.telegram_id, subs.username
              FROM subscriptions AS subs
              LEFT JOIN device_monitor_attempts AS attempts
                     ON attempts.remnawave_user_id = subs.remnawave_user_id
             WHERE subs.status = 'ACTIVE' AND subs.telegram_id IS NOT NULL
             ORDER BY COALESCE(attempts.last_attempted_at, 'epoch'::timestamptz)
             LIMIT $1
            """,
            limit,
        )
        return [dict(row) for row in rows]

    async def mark_device_checks(self, user_ids: list[int]) -> None:
        """Запомнить время последней проверки подписок."""

        if not user_ids:
            return

        await self.pool.executemany(
            """
            INSERT INTO device_monitor_attempts (remnawave_user_id)
            VALUES ($1)
            ON CONFLICT (remnawave_user_id) DO UPDATE
               SET last_attempted_at = now()
            """,
            [(user_id,) for user_id in user_ids],
        )

    async def forget_known_device(self, user_id: int, hwid: str) -> None:
        """Удалить устройство из снимка и снять его уведомление.

        Нужно после удаления устройства в панели: повторное подключение
        снова считается новым устройством.
        """

        await self.pool.execute(
            """
            DELETE FROM known_devices
             WHERE remnawave_user_id = $1 AND hwid = $2
            """,
            user_id,
            hwid,
        )
        await self.pool.execute(
            """
            DELETE FROM notification_outbox
             WHERE cooldown_key = $1 AND status = 'pending'
            """,
            f"new_device:{user_id}:{hwid}",
        )

    # --- Состояние нод ---

    async def node_state(self, node_label: str) -> dict[str, Any] | None:
        """Сохранённое состояние ноды."""

        row = await self.pool.fetchrow(
            """
            SELECT is_connected, down_streak, alerted_at
              FROM node_state
             WHERE node_label = $1
            """,
            node_label,
        )
        return dict(row) if row is not None else None

    async def save_node_state(
        self,
        node_label: str,
        *,
        is_connected: bool,
        down_streak: int,
        alerted: bool,
    ) -> None:
        """Обновить состояние ноды."""

        await self.pool.execute(
            """
            INSERT INTO node_state (
                node_label, is_connected, down_streak, alerted_at, updated_at
            )
            VALUES ($1, $2, $3, CASE WHEN $4 THEN now() ELSE NULL END, now())
            ON CONFLICT (node_label) DO UPDATE
               SET is_connected = EXCLUDED.is_connected,
                   down_streak  = EXCLUDED.down_streak,
                   alerted_at   = CASE
                                    WHEN $4 THEN now()
                                    WHEN EXCLUDED.is_connected THEN NULL
                                    ELSE node_state.alerted_at
                                  END,
                   updated_at   = now()
            """,
            node_label,
            is_connected,
            down_streak,
            alerted,
        )

    async def add_node_status(self, node_label: str, node: dict[str, Any]) -> None:
        """История проверок: для /diag и будущих графиков."""

        system = node.get("system") or {}
        stats = system.get("stats") or {}
        load_values = stats.get("loadAvg") or []
        load_avg = None
        if isinstance(load_values, list) and load_values:
            try:
                load_avg = float(load_values[0])
            except (TypeError, ValueError):
                load_avg = None

        await self.pool.execute(
            """
            INSERT INTO node_status (
                node_label, is_connected, users_online,
                load_avg, memory_used, memory_total
            )
            VALUES ($1, $2, $3, $4, $5, $6)
            """,
            node_label,
            bool(node.get("isConnected")),
            int(node.get("usersOnline") or 0),
            load_avg,
            int(stats.get("memoryUsed") or 0) or None,
            int(stats.get("memoryUsed") or 0) + int(stats.get("memoryFree") or 0)
            or None,
        )
