-- Уникальность «одно уведомление на новые HWID» должна действовать только
-- до доставки. Раньше индекс был уникальным по всей таблице, поэтому после
-- отправки тот же HWID больше никогда не мог получить уведомление — даже если
-- устройство удалили и подключили заново.
DROP INDEX IF EXISTS notification_outbox_new_device_key_idx;

CREATE UNIQUE INDEX IF NOT EXISTS notification_outbox_new_device_key_idx
    ON notification_outbox (cooldown_key)
    WHERE notification_type = 'new_device'
      AND cooldown_key IS NOT NULL
      AND status IN ('pending', 'processing');
