# k8s-stateful-sre-lab

A Kubernetes-oriented reference implementation of a **small distributed data path**: a stateful primary database, an asynchronous queue, a stateless API tier, and observability wired the way you would reason about it in production reviews. The point is **failure handling, recovery behavior, SLO thinking, and observability**—not a CRUD tutorial.

*If your local clone still uses the folder name `k8s-distributed-storage-sre`, that is fine; rename the GitHub repository to match this title when you publish.*

**In one sentence:** a stateful workload on Kubernetes under **real failure and load conditions**—recovery, SLOs, and observability—without pretending to ship a managed database product.

---

## Architecture overview

The control plane is **FastAPI**. Durable state lives in **PostgreSQL** (single primary, `StatefulSet`, PVC, headless `Service`). **Redis** backs a simple queue; a **worker** consumes jobs and writes audit metadata. Prometheus scrapes the API; Grafana can chart request latency, errors, and throughput alongside demo signals such as queue depth and a **simulated replication lag** gauge (queue-driven in this repo so lag-style alerts remain meaningful without operating a full replica fleet in every environment).

**Durable path (conceptual):**

```mermaid
flowchart LR
  Clients --> API[FastAPI]
  API --> PG[(PostgreSQL primary)]
  API -. async work .-> Q[(Redis)]
  Q --> W[Worker]
  W --> PG
  PG -. optional / simulated .-> R[Replica semantics]
```

**End-to-end data flow:** writes hit the API, commit to the primary, then enqueue follow-up work. The worker drains the queue and touches the database again for audit-style rows. Metrics and logs are structured for scrape and correlation, not for demo-only dashboards.

**Full stack (including observability and scale-out API):**

```mermaid
flowchart TB
  subgraph Edge
    C[Clients / load tests]
  end
  subgraph Cluster
    API[API Deployment]
    HPA[HPA]
    W[Worker]
    R[(Redis)]
    PG[(Postgres StatefulSet + PVC)]
    HPA --> API
  end
  subgraph Observability
    P[Prometheus]
    G[Grafana]
  end
  C --> API
  API --> PG
  API --> R
  R --> W
  W --> PG
  API --> P
  P --> G
```

Implementation detail that matters in interviews: **replica lag is simulated** here via backlog-driven metrics. In a real deployment you would derive lag from `pg_stat_replication`, WAL exporters, or managed-service metrics—the **operational questions** (who is behind, how far, under what load) stay the same.

---

## What breaks in stateful systems that does not break in stateless ones

Stateless pods are interchangeable: new pod, same image, no **disk story**. Stateful tiers fail on axes that never show up for typical HTTP workers.

| Stateless mental model | Stateful reality |
|------------------------|------------------|
| Restart clears bad state | Restart triggers **crash recovery**, replay, checkpoint timing—**latency and error spikes** until the engine is consistent again |
| Scale out = more capacity | Scale out the **writer** only with **replication and failover** design; otherwise you move contention, not remove it |
| Evict and reschedule freely | A PVC **binds identity and topology**; drains and PDBs interact badly with **single primaries** if you are not deliberate |
| “Healthy” = process up | **Ready** must mean “can serve correct data”—`pg_isready` vs accepting writes vs replication caught up are different bars |
| Incidents end when pods run | **RPO/RTO** and backup restore are in scope; data loss windows are a product question, not just a pod count |

What interviewers are really asking: whether you see **data and ordering** as part of the failure domain, not only CPU graphs and pod restarts.

---

## Why stateful systems are hard on Kubernetes

Stateless workloads are easy to reschedule: replace the pod, drain connections, move on. **Stateful** tiers couple **identity**, **storage**, and **ordering** in ways the scheduler does not fully understand.

- **Data survives pods.** A PVC ties you to topology, storage class behavior, and recovery time. Restarting Postgres is not equivalent to restarting a random microservice: crash recovery, checkpointing, and client backoff all show up in your SLIs.
- **Scale-out is asymmetric.** The API can scale horizontally; the primary database does not “just add replicas” without a replication and failover story. HPA on the API shifts load onto a **shared writer**—eventually pool saturation, lock contention, or I/O limits show up as latency and errors, not as a clean CPU graph.
- **Async paths create hidden coupling.** A queue decouples throughput at the edge from work completion, but **backlog and lag** become user-visible when secondaries or downstream consumers fall behind. This repo models that tension explicitly (queue depth and simulated lag) so monitoring and alerts have something honest to fire on.
- **Kubernetes primitives are necessary but not sufficient.** Probes, PDBs, rolling strategies, and graceful termination reduce footguns; they do not replace backup strategy, replication design, or capacity planning for the database tier.

---

## SLOs and metrics

SLIs are defined against **HTTP behavior** (non-5xx success, p95 latency, 5xx ratio), scoped so `/metrics` scrapes do not pollute service-level math. Documented objectives include **99.9%** availability (request-based definition), **p95 latency under 500 ms**, and **sub-0.1%** 5xx rate over an agreed window—plus alert rules that distinguish early warning from sustained breach.

| Concern | Primary signals |
|--------|------------------|
| Latency | `http_request_duration_seconds` histogram → p50/p95/p99 |
| Errors / availability | `http_requests_total` by `status` |
| Backlog / “lag” story | `storage_queue_depth`, `db_replication_lag_seconds` (demo) |

**References:** [`docs/slos.md`](docs/slos.md) (SLIs, SLOs, error budget framing), [`docs/observability-sre.md`](docs/observability-sre.md), [`observability/alerts.yml`](observability/alerts.yml), Grafana dashboard [`observability/grafana/dashboards/api-golden-signals.json`](observability/grafana/dashboards/api-golden-signals.json).

---

## Failure scenarios and recovery

Failure is treated as **expected**: the docs and scripts describe what breaks, what Kubernetes does about it, and what consistency guarantees the application actually provides (including the insert-then-enqueue ordering and idempotent audit handling).

Representative exercises:

- **Primary database pod loss:** StatefulSet recreation, PVC reattach, Postgres crash recovery; API readiness fails until the primary accepts connections again.
- **API pod loss or full API scale-down:** Deployment rescheduling vs intentional zero replicas; impact on write path and queue producers.
- **Controlled restarts:** `rollout restart` vs chaotic delete—difference between graceful drain and hard failure.

**Reference:** [`docs/failure-scenarios.md`](docs/failure-scenarios.md). Automation for injections lives under [`scripts/chaos/`](scripts/chaos/). Reliability-oriented Kubernetes settings (probes, rollout strategy, PDB) are summarized in [`docs/k8s-reliability.md`](docs/k8s-reliability.md).

---

## Scaling behavior

- **API:** Horizontal scaling via `Deployment` and **HPA** (CPU-targeted in the chart). Scaling adds concurrent clients to the **same** primary and shared Redis; expect **latency to rise** and **error budgets to burn** when the database or pool becomes the bottleneck. Metrics-server is a prerequisite in-cluster; local Compose does not replicate HPA.
- **Worker:** Tunable replica count; queue consumers scale only when work is parallelizable and the database can absorb the write load.
- **Postgres:** Single replica in the default chart—vertical pressure and connection limits dominate before “add another API pod” fixes the problem.

Load tests (`tests/load/`, [`docs/load-testing.md`](docs/load-testing.md)) are meant to make that **API vs data tier** tension visible in numbers, not to claim linear scale.

---

## Key lessons learned

1. **Reliability is a property of the whole path.** Probes and rollouts buy time and reduce blast radius; they do not fix an undersized primary or a missing replication story.
2. **Backpressure looks like “lag.”** Whether you measure replica lag or queue depth, the SRE-relevant question is how far behind **user-visible** work is allowed to get before policy and paging change.
3. **SLOs need honest SLIs.** If metrics include scrape traffic or conflate client errors with server outages, your error budget lies to you.
4. **Automation carries judgment.** Helm and CI encode **how** you deploy; the README and docs encode **why** the knobs exist—together they are what a reviewer actually reads.

---

## Repository map

| Path | Role |
|------|------|
| [`app/`](app/) | API, worker, Prometheus metrics, structured logging |
| [`db/init/`](db/init/) | Schema applied on Postgres init |
| [`helm/distributed-storage-sre`](helm/distributed-storage-sre) | StatefulSet, Deployments, HPA, Services, PDB |
| [`observability/`](observability/) | Prometheus, alerts, Grafana provisioning and dashboard JSON |
| [`tests/`](tests/), [`tests/load/`](tests/load/) | Smoke tests; k6 and Python load scripts |
| [`scripts/chaos/`](scripts/chaos/) | Pod kill, rollout restart, scale helpers |
| [`docs/`](docs/) | Architecture, design decisions, SLIs/SLOs, observability, failure playbooks, load testing, k8s reliability, interview Q&A |
| [`docs/runbooks/`](docs/runbooks/) | DB pod failure, API latency spike |

---

## Running and deploying

**Local stack:** `docker compose up --build` — API on port 8080, Postgres and Redis as defined in [`docker-compose.yml`](docker-compose.yml).

**Observability sidecar stack:** `docker compose -f docker-compose.yml -f observability/docker-compose.observability.yml up -d` — Prometheus scrapes the API via `host.docker.internal`; Grafana loads the datasource and golden-signals dashboard from [`observability/grafana/`](observability/grafana/).

**Kubernetes:** build the image, load it into your cluster if needed (`kind load docker-image`, etc.), then `helm upgrade --install` using [`helm/distributed-storage-sre`](helm/distributed-storage-sre). Post-install notes: `helm get notes`.

**CI:** [`.github/workflows/ci.yml`](.github/workflows/ci.yml) runs tests, Ruff, Docker build, and `helm template` validation.

---

## Development

```bash
pip install -r requirements-dev.txt
set DATABASE_URL=postgresql://storage:storage@localhost:5432/storage
set REDIS_URL=redis://localhost:6379/0
pytest && ruff check app tests
```

---

## License

MIT — see [`LICENSE`](LICENSE).
