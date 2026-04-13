# Architecture

This project explores how stateful distributed systems behave in Kubernetes environments, with a focus on failure modes, recovery, and reliability engineering practices. This document describes the system boundaries, data flows, and operational surfaces. It assumes familiarity with Kubernetes workload types and with why stateful tiers differ from stateless ones.

## Problem framing

The workload models a **durable write path** with **asynchronous follow-up**: clients hit an HTTP API; the API commits to a relational primary and hands work to a queue; a worker completes secondary processing. That pattern appears wherever “ack the user quickly” and “finish work eventually” diverge—ingestion pipelines, metadata indexing, chunk commit records, etc.

The implementation is intentionally small so that **failure modes, SLIs, and recovery** remain legible. A larger surface area would obscure the same tradeoffs.

## Logical components

| Component | Responsibility | Kubernetes object |
|-----------|----------------|-------------------|
| API | HTTP API, health, Prometheus scrape, DB + Redis clients | `Deployment`, `Service`, optional `HPA` |
| Primary database | Durable rows, transactional semantics | `StatefulSet`, `PersistentVolumeClaim`, headless `Service` |
| Queue | Buffer between API latency SLO and processing throughput | `Deployment` (Redis) |
| Worker | Drain queue, write audit rows, update demo lag gauge | `Deployment` |
| Observability | Time-series and dashboards | Prometheus + Grafana (Compose or cluster-side) |

Nothing in this split assumes a second Postgres instance. **Replica semantics** for monitoring are **simulated** so lag-style signals exist without operating streaming replication in every lab.

## Data flow

1. **Write request:** API opens a DB transaction (via session), inserts a row, commits, then **pushes** a job identifier to Redis. Ordering matters for reasoning about partial failure: if the process dies after commit but before enqueue, you have a row without a queue entry (documented in `docs/failure-scenarios.md` and `design-decisions.md`).

2. **Async path:** Worker **blocking-pops** from Redis, then inserts into an audit table. `ON CONFLICT` on `record_id` keeps replays from duplicating audit rows under at-least-once assumptions.

3. **Metrics:** API middleware records latency and status histograms/counters; `/metrics` is excluded from those series so scrape traffic does not distort SLO math. Gauges for queue depth and simulated lag are refreshed on scrape or worker loop for Grafana compatibility.

## Network and discovery

- **API Service:** ClusterIP for stable virtual IP to the API `Deployment`.
- **Postgres headless Service:** Provides **DNS records per pod** (`pod-name.service.namespace.svc.cluster.local`) so the API can target the **ordinal zero** primary by FQDN without hard-coding ClusterIPs. See `design-decisions.md` for rationale.
- **Redis Service:** Standard ClusterIP; single replica in the default chart.

## Failure domains

| Domain | What breaks independently | What this repo does about it |
|--------|---------------------------|------------------------------|
| API process | HTTP errors, no writes | Deployment replaces pods; readiness drops traffic until DB/Redis OK |
| Primary Postgres | All writes and strong reads | StatefulSet + PVC; crash recovery on volume |
| Redis | Enqueue/dequeue; not durable like Postgres unless configured | Deployment; loss of queue is a separate RPO discussion |
| Worker | Audit lag, backlog growth | Deployment; queue retains jobs until consumed |

Cross-domain failures (e.g. slow disk on the node hosting Postgres) show up as **latency** and **5xx** before raw CPU alerts fire—hence SLO-oriented HTTP metrics.

## Observability touchpoints

- **Prometheus:** scrapes `/metrics` on the API; alert rules in `observability/alerts.yml` align with `docs/slos.md`.
- **Grafana:** dashboard JSON under `observability/grafana/dashboards/` charts golden-signal style panels.

## Out of scope (deliberate)

- Multi-primary Postgres, automatic failover, or operators (Patroni, etc.)
- TLS everywhere, network policies, and secrets management beyond a Helm `Secret` template
- Exactly-once semantics end-to-end (would require transactional outbox or idempotency keys on the API)

These are **documented gaps**, not oversights—they keep the repo reviewable in a single sitting.

## Related documents

- `design-decisions.md` — Rationale for StatefulSet, PVC, headless Service, probes, scaling tradeoffs
- `slos.md` — SLIs and SLOs
- `k8s-reliability.md` — Probe and rollout behavior
- `failure-scenarios.md` — Injected failures and consistency notes
- `lessons-learned.md` — What broke in testing, surprises under load, failure-driven changes
- `debugging-scenarios.md` — Triaging latency, DB slowness, partial outage, restart loops, errors under load
- `stateful-vs-stateless.md` — Persistence, recovery, startup, ordering, scaling vs StatefulSet
