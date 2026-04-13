# Runbook: Postgres primary pod failure

**Scope:** Primary PostgreSQL running as `StatefulSet` in namespace `storage-sre` (adjust if your release differs). **Severity:** typically high—writes and strong reads fail until recovery completes.

---

## Symptoms

- API **`/health/ready`** returns **503** or clients see **5xx** / connection errors on write paths.
- Grafana/Prometheus: spike in **`http_requests_total{status=~"5.."}`**, possible gap in successful series.
- `kubectl get pods`: Postgres pod **Running** but **not Ready**, or pod **ContainerCreating** / **CrashLoopBackOff** during replacement.
- Application logs: DB connection errors from API or worker.

---

## Likely causes

| Cause | Clue |
|-------|------|
| Pod deleted or evicted (chaos, drain, node loss) | Event on Pod with reason **Killing** / **Evicted** |
| Node or kubelet issue | Multiple pods on same node unhealthy |
| Storage attach delay | Pod stuck **ContainerCreating**; PVC bind issues |
| Postgres crash loop | **CrashLoopBackOff**, logs show config or corruption (rare in lab) |
| Resource pressure | OOMKilled on postgres container |

---

## Verification

1. **Identify workload and ordinal**

   ```bash
   kubectl get pods -n storage-sre -l app.kubernetes.io/component=postgres -o wide
   kubectl describe pod -n storage-sre -l app.kubernetes.io/component=postgres
   ```

2. **PVC still bound**

   ```bash
   kubectl get pvc -n storage-sre
   ```

3. **Events**

   ```bash
   kubectl get events -n storage-sre --sort-by='.lastTimestamp' | tail -30
   ```

4. **Postgres readiness from inside (when pod is Running)**

   ```bash
   kubectl exec -n storage-sre <postgres-pod-name> -- pg_isready -U storage -d storage
   ```

5. **API path**

   ```bash
   kubectl port-forward -n storage-sre svc/<api-service> 8080:80
   curl -s -o /dev/null -w "%{http_code}" http://127.0.0.1:8080/health/ready
   ```

6. **Metrics (if Prometheus scrapes API)**

   Confirm 5xx rate and latency in Grafana or `curl` `/metrics` for recent counters.

---

## Mitigation

1. **Let Kubernetes replace the pod** if you intentionally deleted it: StatefulSet recreates ordinal `0`; wait for **Ready** and **pg_isready** success.

2. **If stuck ContainerCreating:** check PVC events, storage class, node disk; escalate to platform if volume cannot attach.

3. **If CrashLoopBackOff:** inspect `kubectl logs` for Postgres; verify `Secret` and env; do **not** delete PVC without understanding data loss implications.

4. **API tier:** do not scale API to “fix” DB—ensure primary is healthy first; API readiness will clear when DB and Redis respond.

5. **Traffic:** if load is hammering reconnects, consider temporary rate limit at edge (ingress) or client backoff—**after** confirming DB is the bottleneck.

---

## Follow-up actions

- **Post-incident:** duration of unavailability vs **error budget** (`docs/slos.md`); capture p95 and 5xx timeline.
- **Root cause:** eviction policy, node maintenance, resource limits too low, disk full—document in ticket.
- **Corrective:** adjust **requests/limits**, **PDB** (if too aggressive for single replica), **backup/restore drill** if RPO was at risk.
- **Chaos replay:** `scripts/chaos/kill-postgres-pod.sh` in lower environment to verify detection and runbook.

**Related:** `docs/failure-scenarios.md`, `docs/design-decisions.md` (PVC, StatefulSet), `helm/distributed-storage-sre/templates/statefulset-postgres.yaml`.
