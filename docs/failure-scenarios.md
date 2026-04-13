# Failure simulation scenarios

Use a **non-production** cluster (`kind`, `minikube`, or a disposable namespace). Replace `storage-sre` if your Helm release uses another namespace.

**Watch during any run:**

```bash
kubectl get pods -n storage-sre -w
```

In another terminal, follow API readiness:

```bash
kubectl port-forward -n storage-sre svc/distributed-storage-sre-api 8080:80
curl -s -o /dev/null -w "%{http_code}\n" http://localhost:8080/health/ready
```

Helm release name affects resource names; examples use chart defaults like `distributed-storage-sre-api`.

---

## 1. Kill the database pod (StatefulSet)

**Goal:** Simulate Postgres process death or node loss; observe recovery and PVC behavior.

### Instructions

```bash
# Optional: note the pod name
kubectl get pods -n storage-sre -l app.kubernetes.io/component=postgres

# Delete the pod (StatefulSet recreates it; same ordinal, same PVC)
kubectl delete pod -n storage-sre -l app.kubernetes.io/component=postgres
```

Or use the helper:

- Bash: `scripts/chaos/kill-postgres-pod.sh [namespace]`
- PowerShell: `scripts/chaos/kill-postgres-pod.ps1`

### What happens during failure

- The **API** `/health/ready` begins failing (cannot connect to Postgres).
- **Kubernetes** terminates the pod and starts a **replacement** with the same identity (`…-postgres-0`). The **PVC** is reattached to the new pod.
- **Postgres** performs **crash recovery** on startup using WAL on the volume (standard single-instance behavior).
- The **worker** may log errors while Postgres is down; readiness for the worker should fail until Redis and DB respond.

### How the system recovers

- When `pg_isready` succeeds, Postgres **readiness** passes.
- API pods that were running may **retry** connections (pool pre-ping); new requests succeed once the DB accepts connections.
- **HPA** does not manage Postgres; recovery time is **RTO** for the database tier alone.

### Data consistency concerns

- **Committed** transactions persisted to the volume are **durable** across pod restart (same PVC, single primary).
- **In-flight** transactions at crash time follow PostgreSQL durability rules; clients may see **connection errors** and must **retry** idempotently for writes where applicable.
- This demo does **not** run a **standby replica**; there is no cross-node replication lag to validate—only the **simulated** lag metric for exercises.

---

## 2. Simulate API failure

**Goal:** Partial outage (one pod) vs total outage (no API pods).

### 2a — Single API pod crash (rolling replacement)

Mirrors a bad deploy or OOM kill on one replica.

```bash
scripts/chaos/kill-api-pod.sh
# or: scripts/chaos/kill-api-pod.ps1
```

Or:

```bash
kubectl delete pod -n storage-sre -l app.kubernetes.io/component=api --field-selector=status.phase=Running
```

**What happens:** The **Deployment** creates another pod. With **2+ replicas** and `maxUnavailable: 0`, traffic should stay on surviving pods once endpoints update.

**Recovery:** New pod passes **startup → readiness**; Service endpoints include it.

**Consistency:** Clients should use **timeouts/retries**; duplicate POSTs may create duplicate rows unless the client sends idempotency keys (not implemented in this demo).

### 2b — Total API outage (scale to zero)

**Instructions:**

```bash
scripts/chaos/scale-api-replicas.sh storage-sre 0
# PowerShell: .\scripts\chaos\scale-api-replicas.ps1 -Replicas 0
```

**What happens:** **No** API pods; all requests fail at the Service layer.

**Recovery:**

```bash
scripts/chaos/scale-api-replicas.sh storage-sre 2
# Match values.yaml / HPA minReplicas
```

**Consistency:** **No writes** accepted while scaled to zero. **Postgres and Redis** keep existing data; **queue depth** is unchanged except for whatever the worker consumes.

---

## 3. Simulate restart behavior (controlled rollouts)

**Goal:** Distinguish **accidental** pod death from an **intentional** rolling restart (deploy, config change).

### API rolling restart

```bash
scripts/chaos/restart-api-rollout.sh storage-sre
# or: .\scripts\chaos\restart-api-rollout.ps1
```

Equivalent:

```bash
kubectl rollout restart deployment/distributed-storage-sre-api -n storage-sre
kubectl rollout status deployment/distributed-storage-sre-api -n storage-sre
```

**What happens:** New ReplicaSet rolls pods with your **Deployment strategy** (`maxSurge` / `maxUnavailable`); **preStop** sleep helps endpoint drain.

**Recovery:** `kubectl rollout status` completes when the new pods are ready.

### Postgres “restart” via pod delete

Same as [section 1](#1-kill-the-database-pod-statefulset); StatefulSets **recreate** the pod rather than changing an image.

### Worker restart

```bash
kubectl delete pod -n storage-sre -l app.kubernetes.io/component=worker
```

**What happens:** Queue items are **not** lost (Redis); the new worker resumes **BRPOP**. Audit inserts use **`ON CONFLICT DO NOTHING`** so duplicate job IDs do not duplicate audit rows.

---

## 4. Data consistency model (this repository)

| Concern | Behavior in this demo |
|--------|------------------------|
| **Postgres durability** | Single primary + PVC; crash recovery on restart. |
| **API write path** | Insert row, then **LPUSH** job ID. A crash **between** commit and enqueue could leave a row **without** a matching queue job (orphan processing)—production systems often use **outbox** or **transactional** enqueue. |
| **Queue processing** | At-least-once **delivery** is possible if a worker dies after read but before ack; here processing is “read ID → insert audit,” with **idempotent** conflict handling on `record_id`. |
| **Simulated replication lag** | **Not** transactional truth; for dashboards and SLO drills only. |

Use this table in interviews to show you understand **end-to-end** consistency vs **component** health.

---

## 5. Other scenarios (brief)

| Scenario | Inject | Notes |
|----------|--------|--------|
| Network partition | `tc`, Chaos Mesh, mesh faults | Latency and timeouts; queue backlog grows. |
| Disk pressure | Fill volume / throttle I/O | Postgres slow or `CrashLoopBackOff`; watch PVC free space. |
| Load | `k6 run tests/load/k6-smoke.js` | HPA scales API; watch DB connection limits. |

---

## 6. Optional verification

After recovery (with port-forward to the API Service):

```bash
curl -s http://localhost:8080/api/v1/stats
```

If no writes ran during the outage, `records_total` should match your pre-failure expectation; compare with Postgres if needed:

```bash
kubectl exec -n storage-sre distributed-storage-sre-postgres-0 -- \
  psql -U storage -d storage -c "SELECT COUNT(*) FROM storage_records;"
```
