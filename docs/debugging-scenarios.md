# Debugging scenarios

Operational guide for triaging symptoms on this stack in a cluster or lab. Assumes Prometheus scrapes the API and kubectl access to the workload namespace (`storage-sre` unless overridden). Deeper single-topic runbooks: [`runbooks/api-latency-spike.md`](runbooks/api-latency-spike.md), [`runbooks/db-pod-failure.md`](runbooks/db-pod-failure.md).

---

## 1. API latency spike

### Symptoms

- Grafana or ad-hoc queries: **p95/p99** on `http_request_duration_seconds` climb; users or load generators report slow responses.
- **5xx** may still be low; timeouts and pool waits often show up as **latency first**.

### Metrics to check

- `histogram_quantile(0.95, sum(rate(http_request_duration_seconds_bucket{path!="/metrics"}[5m])) by (le))`
- `sum(rate(http_requests_total{path!="/metrics"}[5m]))` — traffic correlation
- `sum(rate(http_requests_total{status=~"5..",path!="/metrics"}[5m]))` — errors lagging latency
- `storage_queue_depth`, `db_replication_lag_seconds` — backlog if worker/DB path is slow

### Likely root causes

| Cause | Context |
|-------|---------|
| Primary DB saturated | Lock wait, disk I/O, checkpoint, max connections |
| API pool too small | SQLAlchemy waiting on connections |
| Single hot node | CPU steal, noisy neighbor |
| Recent deploy | Regression in app or dependency |
| Redis slow | Rare for `PING`/queue; check if Redis pod throttled |

### Steps to investigate

1. Confirm spike in Prometheus/Grafana; note **start time** vs deploy (`kubectl rollout history`).
2. `kubectl top pods -n <ns>` for API, worker, Postgres, Redis.
3. If Postgres accessible: `SELECT count(*), state FROM pg_stat_activity GROUP BY state;` — look for `active` pile-up or `idle in transaction`.
4. Compare **RPS** to baseline; rule out load-test artifact vs organic traffic.

### Resolution / mitigation

- If **deploy-correlated**: rollback API after change control.
- If **DB-bound**: reduce API concurrency (HPA max, client backoff), tune pool size cautiously, vertical scale primary or fix slow query (out of scope here without query text).
- If **node-bound**: cordon/drain or reschedule (platform-dependent).

---

## 2. Database slow response

### Symptoms

- API **readiness** failures or elevated latency on paths that hit Postgres; worker logs show DB timeouts.
- Postgres pod **Running** but high **CPU**, **memory**, or **disk** wait; clients see **connection errors** or long-running queries.

### Metrics to check

- API: same latency histogram; **503** on `/health/ready` if readiness includes DB check.
- Node/Pod: `kubectl top pod` on postgres workload.
- Application: connection error rate in logs (if aggregated).
- Queue: `storage_queue_depth` rising if API still accepts writes but worker cannot commit fast enough.

### Likely root causes

| Cause | Clue |
|-------|------|
| Disk latency / full volume | `kubectl describe pvc`, node disk pressure events |
| Checkpoint / autovacuum spike | Postgres logs, `pg_stat_activity` |
| Lock contention | Long `active` queries blocking others |
| Too many connections | `pg_stat_activity` count vs `max_connections` |
| Memory pressure | OOM risk, host swapping |

### Steps to investigate

1. `kubectl describe pod -n <ns> -l app.kubernetes.io/component=postgres` — events, restarts.
2. `kubectl logs` on postgres pod — errors, recovery messages.
3. `pg_isready` from exec probe path; manual `psql` latency on `SELECT 1`.
4. PVC status and storage class; node conditions if attach is slow.

### Resolution / mitigation

- **Capacity:** increase CPU/memory **requests** if under-provisioned (chart `values.yaml`); avoid flapping limits that cause throttling without visibility.
- **I/O:** move to faster storage class or reduce write burst from app (batching)—product decision.
- **Locks:** identify holding query; kill or fix in controlled window (runbook with DB owner).
- **Restart loop:** see **Scenario 4**; do not delete PVC to “fix” without understanding data implications.

---

## 3. Partial outage (some pods failing)

### Symptoms

- **Fraction** of requests succeed; ingress or Service returns mixed **200/503/502** depending on which backend endpoint is hit.
- `kubectl get pods` shows **some** API pods **Not Ready** or **Error** while others **Running**.

### Metrics to check

- `sum(rate(http_requests_total[5m]))` by `status` — split of successes vs failures.
- Per-pod readiness: `kubectl get endpoints -n <ns>` — subset of ready addresses.
- HPA: `kubectl get hpa` — pending scale or max replicas reached.

### Likely root causes

| Cause | Pattern |
|-------|---------|
| Rolling update stuck | Old pods terminating, new not Ready |
| Dependency only on subset | One API pod’s node cannot reach Postgres/Redis |
| Image pull / crash on new replicas | New pods CrashLoop, old still serve |
| PDB + drain deadlock | Too few ready pods for eviction policy |

### Steps to investigate

1. `kubectl get pods -n <ns> -o wide` — node distribution, readiness.
2. `kubectl describe deployment <api>` — ReplicaSet, conditions, events.
3. Compare **failing pod logs** vs healthy pod — same DB URL, same secrets?
4. **NetworkPolicy** or firewall if only certain nodes affected (if enabled in cluster).

### Resolution / mitigation

- **Stuck rollout:** `kubectl rollout status`; if bad revision, `kubectl rollout undo`.
- **Split brain not applicable** here (single Service); focus on **uniform readiness** — fix why **some** pods fail readiness (DB intermittency, DNS).
- **PDB:** temporarily relax only with explicit risk acceptance if drains block incident recovery.

---

## 4. Pod restart loop

### Symptoms

- `kubectl get pods` shows **RESTARTS** incrementing; **CrashLoopBackOff** or rapid **Running** → **Error** cycles.
- Metrics gaps or noisy **http_requests_total** if only some pods loop.

### Metrics to check

- `kube_pod_container_status_restarts_total` if kube-state-metrics available; else **`kubectl describe pod`** restart count and **Last State**.
- Container **exit code** and **OOMKilled** in describe output.

### Likely root causes

| Component | Common triggers |
|-----------|-----------------|
| API | Missing env (`DATABASE_URL`), import error, bind address |
| Worker | Same; Python exception on startup |
| Postgres | Bad `PGDATA`, permissions, corrupt volume (rare) |
| Redis | Config error |

### Steps to investigate

1. `kubectl logs <pod> --previous` — last crash output.
2. `kubectl describe pod` — **OOM**, **exit code**, probe failures killing container.
3. **Liveness** too aggressive vs **startup** — if app starts slow, liveness kills before ready (this chart uses **startupProbe** on API to mitigate).

### Resolution / mitigation

- **Fix config:** Secret, ConfigMap, image tag.
- **OOM:** raise memory **request/limit** or reduce workload; verify not a leak.
- **Probes:** widen `initialDelaySeconds` / `failureThreshold` only after proving slow start—not to hide real failures.
- **Postgres data dir:** do not wipe PVC without backup; escalate if corruption suspected.

---

## 5. Increased error rate under load

### Symptoms

- `sum(rate(http_requests_total{status=~"5.."}[5m])) / sum(rate(http_requests_total[5m]))` rises with **traffic**.
- Alerts **`SLOErrorRateBreach`** or **`HighErrorRateWarning`** may fire from `observability/alerts.yml`.

### Metrics to check

- Error ratio by **status code** if labels exist: `sum(rate(http_requests_total[5m])) by (status)`.
- Latency histogram — often **timeouts** manifest as 502/504 or application **500** depending on gateway.
- **Postgres**: connection refused vs timeout vs `500` from app — use API logs.
- **HPA** current replicas vs max — saturation.

### Likely root causes

| Cause | Signature |
|-------|-----------|
| Connection pool exhausted | 500 from app, logs “too many connections” or pool timeout |
| Postgres `max_connections` | DB logs rejections |
| Timeouts | p95 high, 5xx cluster around timeout threshold |
| Redis unavailable | Readiness might fail; enqueue path errors |
| Cascading overload | CPU maxed, GC, thread starvation |

### Steps to investigate

1. Separate **502/503/504** (ingress/gateway) from **500** (application) if your edge exposes codes.
2. Tail API logs during load test; correlate with **RPS** from metrics or k6 output.
3. Postgres: `pg_stat_activity`, `max_connections`, disk.
4. Roll back recent deploy if error rate **step-changed** with release.

### Resolution / mitigation

- **Throttle ingress** or **rate-limit clients** short term to protect the primary.
- **Scale API** only if CPU-bound **and** DB has headroom; otherwise **reduce** concurrency or **scale DB vertically**.
- **Tune timeouts** so clients fail fast with clear errors—not infinite hang.
- **Load test in staging** with `docs/load-testing.md` scripts to find knee before production peaks.

---

## Cross-cutting references

| Topic | Document |
|-------|----------|
| SLIs / SLOs | [`slos.md`](slos.md) |
| Alert definitions | [`../observability/alerts.yml`](../observability/alerts.yml) |
| Failure injection | [`failure-scenarios.md`](failure-scenarios.md) |
| Design tradeoffs | [`design-decisions.md`](design-decisions.md) |
