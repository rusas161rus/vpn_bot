-- Кэш подписок: напоминания и монитор устройств работают по своей БД,
-- а не выкачивают всех пользователей из панели на каждый проход.
-- Источник истины по-прежнему Remnawave: кэш обновляется фоновой синхронизацией.
CREATE TABLE IF NOT EXISTS subscriptions (
    remnawave_user_id bigint PRIMARY KEY,
    telegram_id       bigint,
    username          text,
    status            text NOT NULL,
    expire_at         timestamptz,
    used_bytes        numeric(24, 2) NOT NULL DEFAULT 0,
    limit_bytes       numeric(24, 2) NOT NULL DEFAULT 0,
    subscription_url  text,
    short_uuid        text,
    updated_at        timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS subscriptions_telegram_idx
    ON subscriptions (telegram_id);

CREATE INDEX IF NOT EXISTS subscriptions_status_idx
    ON subscriptions (status, updated_at DESC);
