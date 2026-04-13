# Observability and SRE practice

This project exposes **Prometheus** metrics from the API (`GET /metrics`) and ships a **Grafana** dashboard JSON that charts the three signals most often tied to **SLIs** and **SLOs**: **latency**, **errors**, and **traffic** (throughput).

## Metrics exposed by the API

| Metric | Type | Use |
|--------|------|-----|
| `http_request_duration_seconds` | Histogram (`_bucket`, `_sum`, `_count`) | **Latency** SLIs (p50 / p95 / p99) |
| `http_requests_total` | Counter (`method`, `path`, `status`) | **Throughput** and **error rate** |
| `db_replication_lag_seconds` | Gauge | Demo lag (see README) |
| `storage_queue_depth` | Gauge | Backlog / async path |

The HTTP middleware **does not** record `/metrics` itself, so scrape traffic does not skew application SLIs.

## Grafana dashboard

- **File:** `observability/grafana/dashboards/api-golden-signals.json`
- **Panels:** throughput (req/s), 5xx ratio, latency (p50 / p95 / p99)

Load it automatically via Docker Compose provisioning (see below) or **Dashboards → Import** in Grafana and paste the JSON.

## How this maps to SRE practices

### 1. Request latency (histogram → percentiles)

- **Practice:** Latency is an **SLI** for user-perceived quality; **SLOs** often cite **p95** or **p99** over a rolling window.
- **Why percentiles:** Means hide tail behavior; **histogram_quantile** over Prometheus buckets tracks “most users” vs **worst-case** slices for capacity and incident triage.
- **Action:** Sustained SLO burn triggers **error-budget policy** (freeze features, focus on performance work).

### 2. Error rate (5xx / total requests)

- **Practice:** Errors drive **availability** SLOs and **alerting** (e.g. burn rate alerts in `observability/alerts.yml`).
- **Why ratio:** Raw 5xx counts scale with traffic; **rate()** makes the signal comparable under load.
- **Action:** Separate **availability** (success ratio) from **latency**—you can be “up” but unusably slow.

### 3. Throughput (requests per second)

- **Practice:** Traffic is context for saturation, autoscaling, and incident analysis (**“is it broken or just busy?”**).
- **Why RPS:** Compare to **HPA**, connection pools, and DB QPS limits; spikes explain latency without code changes.
- **Action:** Capacity planning and **load tests** (e.g. `tests/load/k6-smoke.js`) validate SLOs under realistic **throughput**.

Together, these align with **Google’s “four golden signals”** (latency, traffic, errors, saturation)—this dashboard covers the first three explicitly; **saturation** appears indirectly (latency rising under load) and via `storage_queue_depth` / DB metrics elsewhere.

## Run Prometheus + Grafana locally

From the repo root (API on host port **8080** so Prometheus can scrape `host.docker.internal:8080`):

```bash
docker compose -f docker-compose.yml up -d
docker compose -f docker-compose.yml -f observability/docker-compose.observability.yml up -d
```

Open **Grafana** at `http://localhost:3000` (default `admin` / `admin`). The **Prometheus** data source and **Distributed Storage API — Golden signals** dashboard should appear automatically.

**Prometheus:** `http://localhost:9090` — use **Graph** to debug the same PromQL as Grafana.

## Kubernetes

Point your Prometheus (or ServiceMonitor) at the API Service on port **80 → targetPort http**, path `/metrics`. Import the same JSON into your org’s Grafana or sync via ConfigMap sidecar—UID `prometheus` in the JSON may need to match your data source UID.
