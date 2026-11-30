-- История проверок доступности нод: для /diag и будущих графиков.
CREATE TABLE IF NOT EXISTS node_status (
    node_label   text NOT NULL,
    checked_at   timestamptz NOT NULL DEFAULT now(),
    is_connected boolean NOT NULL,
    users_online integer,
    load_avg     double precision,
    memory_used  bigint,
    memory_total bigint,
    PRIMARY KEY (node_label, checked_at)
);

CREATE INDEX IF NOT EXISTS node_status_recent_idx
    ON node_status (node_label, checked_at DESC);

-- Текущее состояние: чтобы не присылать алерт о падении каждую минуту.
CREATE TABLE IF NOT EXISTS node_state (
    node_label   text PRIMARY KEY,
    is_connected boolean NOT NULL DEFAULT true,
    down_streak  integer NOT NULL DEFAULT 0,
    alerted_at   timestamptz,
    updated_at   timestamptz NOT NULL DEFAULT now()
);