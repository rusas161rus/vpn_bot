-- Ядро: пользователи бота, аудит, лимиты, флаги, диалоги.
-- Файл применяется один раз. Любое изменение схемы — новый файл с бо́льшим номером.

-- Кто писал боту. Telegram ID — bigint: у Telegram он не влезает в int32.
CREATE TABLE IF NOT EXISTS users (
    telegram_id   bigint PRIMARY KEY,
    username      text,
    first_name    text,
    last_name     text,
    language_code text,
    created_at    timestamptz NOT NULL DEFAULT now(),
    last_seen_at  timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS users_last_seen_idx
    ON users (last_seen_at DESC);

-- Журнал действий: кто, что, с каким результатом.
CREATE TABLE IF NOT EXISTS audit_events (
    id                bigserial PRIMARY KEY,
    created_at        timestamptz NOT NULL DEFAULT now(),
    actor_telegram_id bigint,
    action            text NOT NULL,
    status            text NOT NULL,
    subscription_name text,
    details           jsonb NOT NULL DEFAULT '{}'::jsonb
);

CREATE INDEX IF NOT EXISTS audit_events_created_idx
    ON audit_events (created_at DESC);

CREATE INDEX IF NOT EXISTS audit_events_actor_idx
    ON audit_events (actor_telegram_id, created_at DESC);

-- Персональные ограничения частоты: «Мой ID» раз в 5 минут и т.п.
CREATE TABLE IF NOT EXISTS user_rate_limits (
    telegram_id  bigint NOT NULL,
    action       text NOT NULL,
    last_used_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (telegram_id, action)
);

CREATE INDEX IF NOT EXISTS user_rate_limits_used_idx
    ON user_rate_limits (last_used_at DESC);

-- Оперативные выключатели функций без перезапуска бота.
CREATE TABLE IF NOT EXISTS feature_flags (
    feature    text PRIMARY KEY,
    enabled    boolean NOT NULL DEFAULT true,
    updated_by bigint,
    updated_at timestamptz NOT NULL DEFAULT now()
);

-- Одноразовые подтверждения: удалить устройство, перевыпустить подписку.
CREATE TABLE IF NOT EXISTS pending_actions (
    token       text PRIMARY KEY,
    telegram_id bigint NOT NULL,
    action      text NOT NULL,
    payload     jsonb NOT NULL,
    created_at  timestamptz NOT NULL DEFAULT now(),
    expires_at  timestamptz NOT NULL,
    consumed_at timestamptz
);

CREATE INDEX IF NOT EXISTS pending_actions_lookup_idx
    ON pending_actions (telegram_id, action, expires_at);

-- Многошаговые диалоги: примечание к устройству и другие вопросы бота.
CREATE TABLE IF NOT EXISTS pending_inputs (
    telegram_id bigint PRIMARY KEY,
    input_type  text NOT NULL,
    payload     jsonb NOT NULL DEFAULT '{}'::jsonb,
    created_at  timestamptz NOT NULL DEFAULT now(),
    expires_at  timestamptz NOT NULL
);

-- Флаги функций: строки есть всегда, включение меняется без рестарта.
INSERT INTO feature_flags (feature, enabled)
VALUES ('reissue', true), ('device_monitor', true)
ON CONFLICT (feature) DO NOTHING;