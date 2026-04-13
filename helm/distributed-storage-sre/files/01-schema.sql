-- Core durable storage table (simulates a distributed storage metadata / chunk index).
CREATE TABLE IF NOT EXISTS storage_records (
    id SERIAL PRIMARY KEY,
    payload TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Demo-only: simulated replication lag for Grafana / SLO exercises.
CREATE TABLE IF NOT EXISTS sre_cluster_state (
    id INT PRIMARY KEY,
    simulated_lag_seconds DOUBLE PRECISION NOT NULL DEFAULT 0,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

INSERT INTO sre_cluster_state (id, simulated_lag_seconds)
VALUES (1, 0)
ON CONFLICT (id) DO NOTHING;

CREATE TABLE IF NOT EXISTS storage_job_audit (
    id SERIAL PRIMARY KEY,
    record_id INT NOT NULL REFERENCES storage_records (id),
    processed_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (record_id)
);

CREATE INDEX IF NOT EXISTS idx_storage_records_created_at ON storage_records (created_at);
