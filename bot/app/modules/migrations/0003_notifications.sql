-- Очередь исходящих сообщений: недоставленное не теряется при сбое Telegram.
CREATE TABLE IF NOT EXISTS notification_outbox (
    id                       bigserial PRIMARY KEY,
    created_at               timestamptz NOT NULL DEFAULT now(),
    updated_at               timestamptz NOT NULL DEFAULT now(),
    next_attempt_at          timestamptz NOT NULL DEFAULT now(),
    sent_at                  timestamptz,
    notification_type        text NOT NULL,
    chat_id                  bigint NOT NULL,
    message_text             text NOT NULL,
    parse_mode               text,
    reply_markup             jsonb,
    disable_web_page_preview boolean NOT NULL DEFAULT false,
    cooldown_key             text,
    status                   text NOT NULL DEFAULT 'pending'
                             CHECK (status IN (
                                 'pending', 'processing', 'sent', 'failed', 'cancelled'
                             )),
    attempts                 integer NOT NULL DEFAULT 0,
    max_attempts             integer NOT NULL DEFAULT 8,
    last_error               text
);

-- Что пора отправлять: pending и время пришло.
CREATE INDEX IF NOT EXISTS notification_outbox_due_idx
    ON notification_outbox (status, next_attempt_at, id);

CREATE INDEX IF NOT EXISTS notification_outbox_cooldown_idx
    ON notification_outbox (cooldown_key, status);

-- Одно уведомление о конкретном новом HWID, даже при повторе обхода.
CREATE UNIQUE INDEX IF NOT EXISTS notification_outbox_new_device_key_idx
    ON notification_outbox (cooldown_key)
    WHERE notification_type = 'new_device' AND cooldown_key IS NOT NULL;