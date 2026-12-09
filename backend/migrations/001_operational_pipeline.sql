BEGIN;

CREATE TABLE IF NOT EXISTS containers (
    container_id TEXT PRIMARY KEY,
    product TEXT NOT NULL,
    quantity_kg NUMERIC(14, 3) NOT NULL CHECK (quantity_kg > 0),
    origin TEXT NOT NULL,
    destination TEXT NOT NULL,
    currency CHAR(3) NOT NULL DEFAULT 'USD',
    min_temp_c NUMERIC(8, 3) NOT NULL,
    max_temp_c NUMERIC(8, 3) NOT NULL,
    max_humidity_pct NUMERIC(8, 3) NOT NULL CHECK (max_humidity_pct BETWEEN 0 AND 100),
    max_vibration_g NUMERIC(8, 4) NOT NULL CHECK (max_vibration_g >= 0),
    contract_price_per_kg NUMERIC(14, 4) NOT NULL CHECK (contract_price_per_kg >= 0),
    logistics_cost NUMERIC(14, 2) NOT NULL DEFAULT 0 CHECK (logistics_cost >= 0),
    registered_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CHECK (min_temp_c <= max_temp_c)
);

CREATE TABLE IF NOT EXISTS sensor_readings (
    event_id UUID PRIMARY KEY,
    container_id TEXT NOT NULL REFERENCES containers(container_id),
    product TEXT NOT NULL,
    event_time TIMESTAMPTZ NOT NULL,
    temperature_c DOUBLE PRECISION NOT NULL,
    humidity_pct DOUBLE PRECISION NOT NULL CHECK (humidity_pct BETWEEN 0 AND 100),
    vibration_g DOUBLE PRECISION NOT NULL CHECK (vibration_g BETWEEN 0 AND 100),
    source TEXT NOT NULL CHECK (source IN ('device', 'simulation', 'manual')),
    payload JSONB NOT NULL,
    payload_sha256 CHAR(64) NOT NULL,
    received_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Existing Rushi schemas already have sensor_readings; retain their rows and
-- add only the fields needed by the durable outbox worker.
ALTER TABLE sensor_readings
    ADD COLUMN IF NOT EXISTS payload JSONB;
ALTER TABLE sensor_readings
    ADD COLUMN IF NOT EXISTS payload_sha256 CHAR(64);

CREATE INDEX IF NOT EXISTS ix_sensor_readings_container_time
    ON sensor_readings(container_id, event_time DESC);

CREATE TABLE IF NOT EXISTS event_outbox (
    outbox_id BIGSERIAL PRIMARY KEY,
    event_id TEXT NOT NULL,
    destination TEXT NOT NULL CHECK (
        destination IN ('snowflake', 'kafka:sensor.dead_letter', 'kafka:sensor.raw')
    ),
    message_key TEXT NOT NULL,
    payload JSONB NOT NULL,
    attempts INTEGER NOT NULL DEFAULT 0,
    available_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    locked_until TIMESTAMPTZ,
    delivered_at TIMESTAMPTZ,
    last_error TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (destination, event_id)
);
CREATE INDEX IF NOT EXISTS ix_event_outbox_ready
    ON event_outbox(available_at, outbox_id)
    WHERE delivered_at IS NULL;

CREATE TABLE IF NOT EXISTS dead_letter_events (
    dead_letter_id BIGSERIAL PRIMARY KEY,
    source_topic TEXT NOT NULL,
    source_partition INTEGER NOT NULL,
    source_offset BIGINT NOT NULL,
    raw_payload TEXT,
    event_id TEXT,
    replay_event_id TEXT,
    error_type TEXT NOT NULL,
    error_message TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'open'
        CHECK (status IN ('open', 'replay_queued', 'resolved')),
    replay_count INTEGER NOT NULL DEFAULT 0,
    resolution_note TEXT,
    resolved_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    last_replayed_at TIMESTAMPTZ,
    UNIQUE (source_topic, source_partition, source_offset)
);
CREATE INDEX IF NOT EXISTS ix_dead_letter_events_status
    ON dead_letter_events(status, created_at DESC);

CREATE OR REPLACE VIEW mart_live_monitoring AS
WITH latest_reading AS (
    SELECT DISTINCT ON (container_id) *
    FROM sensor_readings
    ORDER BY container_id, event_time DESC, received_at DESC
)
SELECT
    c.container_id,
    c.product,
    c.origin,
    c.destination,
    r.event_id AS latest_event_id,
    r.event_time AS last_reading_at,
    r.temperature_c,
    r.humidity_pct,
    r.vibration_g,
    CASE WHEN r.event_id IS NULL THEN 'no_data' ELSE 'sensor_data_available' END
        AS operational_status
FROM containers c
LEFT JOIN latest_reading r USING (container_id);

COMMIT;
