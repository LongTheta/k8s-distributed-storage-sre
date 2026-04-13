"""Prometheus metrics for API and dependency health.

HTTP metrics support SRE dashboards: ``http_request_duration_seconds`` (latency
percentiles) and ``http_requests_total`` (throughput and error rate by status).
"""

from prometheus_client import Counter, Gauge, Histogram

REQUEST_LATENCY = Histogram(
    "http_request_duration_seconds",
    "HTTP request latency",
    ["method", "path", "status"],
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0),
)

REQUESTS_TOTAL = Counter(
    "http_requests_total",
    "Total HTTP requests",
    ["method", "path", "status"],
)

DB_REPLICATION_LAG_SECONDS = Gauge(
    "db_replication_lag_seconds",
    "Observed replication lag (simulated in this demo; wire to pg_stat in prod)",
)

QUEUE_DEPTH = Gauge(
    "storage_queue_depth",
    "Approximate depth of the background job queue",
)

WORKER_JOBS_PROCESSED = Counter(
    "storage_worker_jobs_processed_total",
    "Jobs processed by the worker",
    ["status"],
)
