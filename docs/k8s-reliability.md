# Kubernetes reliability features (this chart)

The Helm chart configures **liveness/readiness probes**, **resource requests/limits**, **rolling update strategies**, **graceful termination**, and a **PodDisruptionBudget** for the API. Together they define how the cluster behaves under deploys, load, and failures—especially important when **state** (Postgres PVC, Redis memory, queued work) is involved.

## Liveness and readiness probes

| Probe | Role here |
|-------|-----------|
| **Startup** (API) | HTTP check on `/health/live` with a generous failure budget so slow starts (image pull, Python import) do not trigger **liveness** kills. |
| **Liveness** | Answers “should this container be restarted?” Uses `/health/live` for the API (no DB/Redis), `pg_isready` for Postgres, TCP for Redis, and a lightweight Redis ping for the worker. **Must stay cheap** and avoid depending on the whole world, or a flaky dependency will cause restart storms. |
| **Readiness** | Answers “should this pod receive traffic?” Uses `/health/ready` for the API (DB + Redis), `pg_isready` for Postgres, `redis-cli ping` for Redis, and a Python check that can reach **both** Redis and Postgres for the worker. |

**Why it matters for stateful systems**

- **Data services** (Postgres): readiness should reflect “can serve queries,” not just “process up.” Premature traffic during recovery can amplify errors and obscure real outages.
- **Queues / workers**: readiness tied to Redis + DB means Kubernetes does not mark the pod ready until it can actually process jobs—reducing “ready but useless” pods.
- **Splitting liveness vs readiness**: avoids killing a pod that is **slow** (backoff, lock wait) when it is still **recoverable**—critical when restarts are expensive (replay, cache cold, replication catch-up).

## Resource requests and limits

Every container sets **requests** (scheduling, HPA, fair share) and **limits** (upper bound on CPU/memory).

**Why it matters for stateful systems**

- **Predictable scheduling**: the kube-scheduler places pods where the **declared** working set fits; stateful pods tied to volumes are harder to move—accurate requests reduce eviction and OOM surprises.
- **Noisy neighbor control**: DB and cache workloads are sensitive to memory pressure; limits bound blast radius on shared nodes.
- **Autoscaling**: the HPA for the API uses CPU; requests must be honest or scaling decisions lie.

Tune `values.yaml` per environment; the defaults are a **lab baseline**, not a capacity plan.

## Rolling update strategy

- **Deployments** (API, worker, Redis): `RollingUpdate` with `maxUnavailable: 0` and `maxSurge: 1` so rollouts prefer **adding** a new pod before terminating an old one (when the scheduler allows), preserving capacity during deploys.
- **StatefulSet** (Postgres): `RollingUpdate` with `partition: 0` (ordered rollout from the highest ordinal downward is the default behavior for stateful apps; adjust `partition` for canary-style migrations if you add more replicas later).
- **`progressDeadlineSeconds`**: surfaces stuck rollouts (bad image, failing readiness) instead of silently wedging.

**Why it matters for stateful systems**

- **Single-writer databases** need **one healthy primary** before cutting over; ordered, one-at-a-time updates reduce the chance of two writers or split-brain in misconfigured setups.
- **Zero / minimal unavailable replicas** for the API keeps **write load** from hammering a recovering database during a deploy.

## Pod restart behavior and graceful shutdown

- **`terminationGracePeriodSeconds`**: time between **SIGTERM** and **SIGKILL**. Longer for Postgres (checkpoint / shutdown) and the worker (finish a blocking `BRPOP` or in-flight DB work).
- **`preStop` hooks**: short `sleep` on API/worker before SIGTERM so **Endpoints** can drain; Redis runs `redis-cli shutdown save` to favor a clean persist where possible.
- **`restartPolicy`**: Deployments always use **`Always`** (implicit); failed containers are restarted by the kubelet—documented here because interviewers often ask.

**PodDisruptionBudget (API)**: `minAvailable: 1` limits **voluntary** evictions (node drain, cluster upgrades) so you do not drop **all** API pods at once when multiple replicas exist. With a **single** Postgres replica, **involuntary** failure is a different class of problem—backups, RTO, and runbooks still apply.

**Why it matters for stateful systems**

- **Unclean DB shutdown** risks recovery time and torn state; grace + readiness gates align with how PostgreSQL expects shutdown.
- **Queue consumers** need time to stop between “remove from Service” and SIGKILL so work is not duplicated blindly (exactly-once still needs app semantics; grace helps).

## Tuning pointers

- If **readiness** flaps during load, widen intervals or fix **connection pool** / DB saturation—not just probe timings.
- If **HPA + PDB** block drains, revisit `minAvailable` vs maintenance windows.
- For production Postgres HA, add **operator / Patroni** patterns; this chart stays intentionally small.
