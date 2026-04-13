"""Background worker: drain Redis queue, update simulated replication lag."""

import random
import time

import redis
from sqlalchemy import text

from app.config import get_settings
from app.db import get_engine, init_engine
from app.logging_conf import configure_logging, get_logger
from app.metrics import DB_REPLICATION_LAG_SECONDS, QUEUE_DEPTH, WORKER_JOBS_PROCESSED

configure_logging("worker")
log = get_logger(__name__)


def run_loop() -> None:
    s = get_settings()
    init_engine()
    r = redis.from_url(s.redis_url, decode_responses=True)
    engine = get_engine()

    log.info("worker_start", queue=s.redis_queue_key)
    while True:
        try:
            # Blocking pop with timeout for graceful idle
            item = r.brpop(s.redis_queue_key, timeout=5)
            if item is None:
                _update_lag_from_queue_depth(r, s, engine)
                continue
            _, job_id = item
            with engine.connect() as conn:
                conn.execute(
                    text(
                        "INSERT INTO storage_job_audit (record_id, processed_at) "
                        "VALUES (:rid, NOW()) ON CONFLICT (record_id) DO NOTHING"
                    ),
                    {"rid": int(job_id)},
                )
                conn.commit()
            WORKER_JOBS_PROCESSED.labels(status="success").inc()
            log.info("job_ok", record_id=job_id)
        except Exception as e:
            WORKER_JOBS_PROCESSED.labels(status="error").inc()
            log.error("job_error", error=str(e))
            time.sleep(1)
        _update_lag_from_queue_depth(r, s, engine)


def _update_lag_from_queue_depth(
    r: redis.Redis, s, engine
) -> None:
    depth = r.llen(s.redis_queue_key)
    QUEUE_DEPTH.set(depth)
    # Simulate lag growing with backlog + small jitter (demo)
    base = min(depth * 0.002, 2.0)
    jitter = random.uniform(0, s.lag_jitter_ms_max / 1000.0)
    lag = base + jitter
    DB_REPLICATION_LAG_SECONDS.set(lag)
    with engine.connect() as conn:
        conn.execute(
            text(
                "UPDATE sre_cluster_state SET simulated_lag_seconds = :lag, "
                "updated_at = NOW() WHERE id = 1"
            ),
            {"lag": lag},
        )
        conn.commit()


if __name__ == "__main__":
    run_loop()
