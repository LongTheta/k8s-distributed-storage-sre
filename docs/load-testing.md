# Load testing

Use these scripts to **increase traffic** against the API and **observe latency and errors** in the test output and in Prometheus/Grafana.

## Prerequisites

1. Run the stack (Compose is easiest):

   ```bash
   docker compose up --build -d
   ```

2. Optional: Grafana + Prometheus for live charts:

   ```bash
   docker compose -f docker-compose.yml -f observability/docker-compose.observability.yml up -d
   ```

3. Default target URL: `http://localhost:8080` (Compose maps API to host port 8080).

---

## Option A — k6 (ramping VUs)

Install [k6](https://k6.io/docs/get-started/installation/).

```bash
k6 run tests/load/k6-ramp.js
```

Custom base URL:

```bash
k6 run -e BASE_URL=http://127.0.0.1:8080 tests/load/k6-ramp.js
```

**What to watch in the k6 summary**

- **http_req_duration** — avg, p95, max (latency under load).
- **http_req_failed** — fraction of failed requests (network or HTTP).
- **checks** — `201` and `no server error` pass rate.

Stages ramp **5 → 20 → 50** virtual users, then back to 0. Thresholds are lenient for laptops; tighten in CI if you gate merges on performance.

**Smoke (fixed load):** `k6 run tests/load/k6-smoke.js`

---

## Option B — Python (ramping concurrency)

Uses `httpx` (already in `requirements-dev.txt`).

```bash
pip install -r requirements-dev.txt
python tests/load/ramp_load.py
```

```bash
# Windows PowerShell
$env:BASE_URL="http://localhost:8080"; python tests/load/ramp_load.py
```

```bash
python tests/load/ramp_load.py --base-url http://localhost:8080
```

**Output:** For each phase (increasing concurrency and request count), the script prints **p50 / p95 / max** latency (ms), **approximate RPS**, and **error rate** (4xx, 5xx, network failures).

---

## What to correlate (latency + error rate)

| Signal | Where |
|--------|--------|
| Latency percentiles | k6 summary, Python stdout, Grafana panel “Request latency” |
| Error rate | k6 `http_req_failed`, Python `error_rate_pct`, Grafana “Error rate” |
| Saturation / backlog | `storage_queue_depth`, `db_replication_lag_seconds` on `/metrics` |

Under **rising load**, you often see **latency climb first**, then **5xx** if the DB pool, CPU, or downstream limits break.

---

## Findings (fill in after a run)

Use this table for interviews or postmortems. Copy a row per run.

| Date | Tool | Env (e.g. laptop / CI) | Peak VUs or max concurrency | p95 latency (ms) | Error rate / failed req | Notes (e.g. CPU, DB wait) |
|------|------|--------------------------|-----------------------------|------------------|-------------------------|---------------------------|
| | k6 / Python | | | | | |
| | | | | | | |

**Example narrative (typical local run):**

- p95 stays below a few hundred ms until concurrency exceeds what a single API + single Postgres can sustain; errors may stay near zero until timeouts or connection limits appear.
- HPA (in Kubernetes) only helps if **metrics-server** is installed and CPU crosses the target—Compose has no HPA.

---

## CI

You can add `k6 run tests/load/k6-smoke.js` to a pipeline with a short duration; keep ramp tests manual or nightly to avoid flaky laptops.
