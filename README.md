# k8s-stateful-sre-lab

**FastAPI** → **Postgres** (single primary) → **Redis** queue → **worker** writes audit rows back to Postgres. Prometheus hits `/metrics`; Grafana is optional. There’s a Helm chart.

Useful for breaking things on purpose: Postgres restart, load, bad readiness, PVC behavior. Not shipping anything.

(Some checkouts still use the folder name `k8s-distributed-storage-sre`—same repo.)

---

## What’s running

| Piece | Does | K8s |
|-------|------|-----|
| API | HTTP, `/health/*`, `/metrics` | Deployment, Service, HPA if you turn it on |
| Postgres | Holds data | StatefulSet + PVC + headless Service |
| Redis | Queue | Deployment |
| Worker | `BRPOP`, audit rows | Deployment |

Write path: commit row, `LPUSH` job id, worker `BRPOP` + audit insert. Default chart = one Postgres.

**`db_replication_lag_seconds`** is driven off queue depth, not WAL. Lets you practice lag-style dashboards without standing up a replica. Real HA: swap the signal for `pg_stat_replication` (or your cloud’s metric) and throw away the fake gauge.

```mermaid
flowchart LR
  C[Clients] --> API[FastAPI]
  API --> PG[(PostgreSQL)]
  API --> Q[(Redis)]
  Q --> W[Worker]
  W --> PG
  API --> M[/metrics/]
```

---

## Why it’s shaped this way

Postgres is a **StatefulSet** so the pod has a name and a disk that survive restarts. API talks to something like `…-postgres-0.….svc` via the headless service—no pretending five identical replicas sit behind one VIP.

Kill pod → StatefulSet recreates ordinal 0, PVC usually reattaches. Kill PVC → you’re not debugging Kubernetes anymore.

Scaling the API adds clients to **one** writer. Past a point you’re fighting the DB (pool, locks, I/O), not “needing more API pods.”

[`docs/design-decisions.md`](docs/design-decisions.md), [`docs/stateful-vs-stateless.md`](docs/stateful-vs-stateless.md) go deeper.

---

## Failures we actually poked

Lab only—scripts + manual `kubectl`, not an incident log.

- **Postgres pod deleted:** new `…-0`, volume back, crash recovery. API stays not-ready until Postgres answers.
- **API:** delete pods, scale to 0, `rollout restart` vs yanking a pod—different mess.
- **Load:** k6 + Python ramp under `tests/load/`.
- **Disk / node stuff:** described in docs; no chaos controller in-tree.

Split transaction: insert commits, enqueue is separate. API can die in the gap → row exists, job never queued. [`docs/failure-scenarios.md`](docs/failure-scenarios.md). Outbox pattern fixes that for real money.

[`scripts/chaos/`](scripts/chaos/), [`docs/k8s-reliability.md`](docs/k8s-reliability.md), [`docs/runbooks/`](docs/runbooks/).

---

## Metrics and SLOs

Middleware emits `http_request_duration_seconds` and `http_requests_total`. Queue depth + fake lag gauge for backlog. **`/metrics` scraped but not folded into the same ratios as user paths**—otherwise your denominators are nonsense.

Numbers we wrote down: [`docs/slos.md`](docs/slos.md) (~99.9% success-ish, p95 &lt; 500ms, low 5xx). Alerts split “getting bad” vs “already bad”: [`observability/alerts.yml`](observability/alerts.yml).

Dashboard JSON: [`observability/grafana/dashboards/api-golden-signals.json`](observability/grafana/dashboards/api-golden-signals.json). Rationale on histograms vs averages: [`docs/observability-sre.md`](docs/observability-sre.md).

---

## Load and scaling

Ramp tests: p95 jumped while 5xx stayed flat for a while. If you only alert on errors you’ll be late.

More API pods ≠ more write capacity on one Postgres. You’ll see pool timeouts and lock pain before CPU pegs.

HPA on the chart needs **metrics-server** on the cluster. Compose won’t simulate that.

[`tests/load/`](tests/load/), [`docs/load-testing.md`](docs/load-testing.md).

---

## Debugging

Usually: figure out what broke visually (Grafana or `curl`), then `kubectl`, then poke Postgres/Redis/node. Details: [`docs/debugging-scenarios.md`](docs/debugging-scenarios.md).

Narrow paths: [latency](docs/runbooks/api-latency-spike.md), [DB pod](docs/runbooks/db-pod-failure.md).

---

## Lessons learned

CI: schema apply needed **`psql`** on the runner—worked locally, failed in GitHub until we installed `postgresql-client`. Helm: broken probe YAML didn’t show up until **`helm template`** in CI. Load testing empty `:8080` gives connection refused (looks like a bad script). Forgot **`kind load docker-image`** → `ImagePullBackOff`; spent time blaming the chart.

Load runs: latency moved first; errors caught up later. Fake lag followed the queue, not Postgres CPU—expected, still useful for “backlog hurts” demos. Postgres bounce: readiness dropped; liveness alone would have been noisier.

Prod would want outbox/idempotency, real replication signals, TLS/secrets done right, restore drills, net policy / PSS as applicable. This tree doesn’t do that.

[`docs/lessons-learned.md`](docs/lessons-learned.md).

---

## If you extend this

- Real lag signal when you add a replica; drop the gauge hack.
- Outbox / idempotency if retries matter.
- Backup + restore against the PVC story (chart has neither).
- Tighter network + identity if this leaves your laptop.

---

## Repo layout & how to run

| Path | What |
|------|------|
| [`app/`](app/) | API + worker + metrics |
| [`helm/distributed-storage-sre`](helm/distributed-storage-sre) | Helm |
| [`observability/`](observability/) | Prometheus, alerts, Grafana files |
| [`docs/`](docs/) | Everything else (SLOs, architecture, debugging, etc.) |

**Local:** `docker compose up --build`. API listens on **8080**.

**Observability:** `docker compose -f docker-compose.yml -f observability/docker-compose.observability.yml up -d`

**Cluster:** build image, `kind load …` if you use kind, then `helm upgrade --install` from [`helm/distributed-storage-sre`](helm/distributed-storage-sre). CI: [`.github/workflows/ci.yml`](.github/workflows/ci.yml).

**Dev:** `pip install -r requirements-dev.txt`, set `DATABASE_URL` / `REDIS_URL`, run `pytest && ruff check app tests`.

---

## License

MIT — [`LICENSE`](LICENSE).
