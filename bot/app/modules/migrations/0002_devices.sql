-- Примечания к устройствам конкретной подписки.
-- Хранится по remnawave_user_id: у человека может быть несколько подписок.
CREATE TABLE IF NOT EXISTS device_notes (
    telegram_id       bigint NOT NULL,
    remnawave_user_id bigint NOT NULL,
    hwid              text NOT NULL,
    note              text NOT NULL,
    created_at        timestamptz NOT NULL DEFAULT now(),
    updated_at        timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (telegram_id, remnawave_user_id, hwid)
);

CREATE INDEX IF NOT EXISTS device_notes_user_idx
    ON device_notes (telegram_id, remnawave_user_id);

-- Снимок устройств для уведомлений о новом HWID.
CREATE TABLE IF NOT EXISTS known_devices (
    remnawave_user_id bigint NOT NULL,
    hwid              text NOT NULL,
    telegram_id       bigint NOT NULL,
    subscription_name text NOT NULL,
    device            jsonb NOT NULL DEFAULT '{}'::jsonb,
    first_seen_at     timestamptz NOT NULL DEFAULT now(),
    last_seen_at      timestamptz NOT NULL DEFAULT now(),
    missing_checks    integer NOT NULL DEFAULT 0,
    active            boolean NOT NULL DEFAULT true,
    notified_at       timestamptz,
    PRIMARY KEY (remnawave_user_id, hwid)
);

CREATE INDEX IF NOT EXISTS known_devices_active_idx
    ON known_devices (active, last_seen_at DESC);

CREATE INDEX IF NOT EXISTS known_devices_telegram_idx
    ON known_devices (telegram_id);

-- Первый полный обход только запоминает устройства, без рассылки.
CREATE TABLE IF NOT EXISTS device_monitor_state (
    singleton             boolean PRIMARY KEY DEFAULT true CHECK (singleton),
    baseline_completed_at timestamptz
);

INSERT INTO device_monitor_state (singleton)
VALUES (true)
ON CONFLICT (singleton) DO NOTHING;

-- Обход берёт подписки порциями по времени последней попытки.
CREATE TABLE IF NOT EXISTS device_monitor_attempts (
    remnawave_user_id bigint PRIMARY KEY,
    last_attempted_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS device_monitor_attempts_updated_idx
    ON device_monitor_attempts (last_attempted_at ASC);

-- Дедупликация напоминаний: один ключ = одно сообщение навсегда.
CREATE TABLE IF NOT EXISTS reminder_deliveries (
    reminder_key  text PRIMARY KEY,
    telegram_id   bigint NOT NULL,
    reminder_type text NOT NULL,
    created_at    timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS reminder_deliveries_created_idx
    ON reminder_deliveries (created_at DESC);

-- Поколение счётчика трафика: после сброса лимита напоминания снова доступны.
CREATE TABLE IF NOT EXISTS traffic_reminder_state (
    remnawave_user_id bigint PRIMARY KEY,
    last_used_bytes   numeric(24, 2) NOT NULL DEFAULT 0,
    cycle             bigint NOT NULL DEFAULT 1,
    updated_at        timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS traffic_reminder_state_updated_idx
    ON traffic_reminder_state (updated_at DESC);