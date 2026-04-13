# Design decisions

Internal-style record of why the stack looks the way it does. Tuned for reviewers who care about **state**, **Kubernetes semantics**, and **operational cost**.

## StatefulSet for PostgreSQL

**Decision:** Run the primary database as a `StatefulSet` with a single replica (ordinal `0`) in the default chart.

**Rationale:** Postgres is not an interchangeable replica set. The workload needs **stable network identity** and **stable storage** per ordinal. `Deployments` are a poor fit: they do not provide predictable pod names or ordered rollout semantics that operators expect when reasoning about primaries and volumes.

**Tradeoff:** Operational complexity versus `Deployment`. You accept StatefulSet semantics (ordered creation, identity) to avoid pretending the database is stateless.

## PersistentVolumeClaims (PVCs)

**Decision:** One PVC per Postgres pod via `volumeClaimTemplates`.

**Rationale:** Durability is the point. Without a PVC, pod deletion is **data loss** unless an external restore exists. The PVC binds the database files to a volume that survives pod restart and reattachment to the replacement pod with the same identity.

**Tradeoff:** **Topology and capacity** become scheduling constraints. The cluster must have a storage class that satisfies access mode and size; zone pinning and volume binding affect failover stories in cloud environments.

## Headless Service for Postgres

**Decision:** `clusterIP: None` for the Postgres backing service, with `publishNotReadyAddresses` where appropriate for discovery patterns.

**Rationale:** Clients (here, the API) need a **DNS name that resolves to pod IPs** for the primary, not a single virtual IP that load-balances across identical backends. For a single writer, you target `statefulset-name-0.headless-service.namespace.svc.cluster.local`. A normal ClusterIP Service would still work for one pod but obscures the **per-pod DNS** contract you rely on when adding ordinals or debugging.

**Tradeoff:** Callers must construct FQDNs or use stable service abstractions; you gain clarity of **who is the primary ordinal** in multi-replica designs.

## Readiness and liveness probes

**Decision:** Distinct probes on API (HTTP), Postgres (`pg_isready`), Redis (TCP / `PING`), and worker (exec checks). API uses a **startupProbe** so slow dependency readiness does not trigger liveness kills.

**Rationale:**

- **Liveness** answers: “Should kubelet restart this container?” It must not depend on every dependency, or flaky peers cause restart storms.
- **Readiness** answers: “Should this pod receive traffic?” For the API, that includes database and Redis reachability—traffic to a “live” but useless pod burns error budget.

**Tradeoff:** Stricter readiness reduces ready pod count during incidents (good for users, bad for naive availability counts). Probe frequency adds steady load on Postgres; intervals are tuned in Helm values to balance detection speed vs overhead.

## Scaling stateful systems (tradeoffs)

| Direction | What works | What breaks or complicates |
|-----------|------------|----------------------------|
| Scale **API** out | HPA on CPU; more request concurrency | All pods share **one primary**; connection pools and lock contention move to the database; p95 rises before CPU maxes |
| Scale **worker** out | More consumers if jobs are parallelizable | Write load on Postgres increases; duplicate processing requires idempotent design |
| Scale **Postgres** “out” | Not without replication / sharding / operator | Adding replicas is a **data plane** project, not a `kubectl scale` exercise |

**Decision in this repo:** Single primary, horizontal API and optional multiple workers within limits. The chart documents **resource requests/limits** and **PDB** for the API so voluntary disruption does not zero out all replicas at once.

## Simulated replication lag

**Decision:** Expose `db_replication_lag_seconds` driven by queue backlog and jitter instead of operating a hot standby in the default install.

**Rationale:** Real HA Postgres requires replication setup, secrets, base backups, and more moving parts than a portfolio baseline needs. The **operational questions**—alert on lag, correlate with load, discuss RPO—remain valid with a **documented simulation**.

**Tradeoff:** Metrics are not ground truth for production cutover; swap the gauge source when real replicas exist.

## Queue (Redis) vs transactional outbox

**Decision:** Insert then `LPUSH` after commit, not a single transactional span across Postgres and Redis.

**Rationale:** Simplicity and broad driver support. Production systems often introduce an **outbox table** in the same transaction as the business row, then a publisher reads the outbox—eliminating the commit-enqueue gap at the cost of more application code.

**Tradeoff:** Documented orphan-row edge case under process crash between commit and enqueue.
