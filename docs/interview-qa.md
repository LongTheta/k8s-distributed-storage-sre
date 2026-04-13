# Interview Q&A (mapped to this repository)

Concise talking points with pointers back to the tree. Use as a crib sheet, not a script to read verbatim.

---

**Question:** Why use a StatefulSet for Postgres instead of a Deployment?

**Short answer:** The database needs **stable identity** and **PVC-bound storage** per ordinal. StatefulSets match how you operate a primary: predictable pod names, ordered rollout, and volumes that follow the instance—not fungible replicas.

**Evidence in repo:** `helm/distributed-storage-sre/templates/statefulset-postgres.yaml`; `docs/design-decisions.md` (StatefulSet section).

---

**Question:** What breaks in stateful systems that does not break in stateless ones?

**Short answer:** **Disk-backed recovery and identity.** Restarts imply crash recovery and client-visible slowness or errors until the engine is consistent. Scheduling and PDB semantics for a **single writer** differ from N identical stateless pods.

**Evidence in repo:** `README.md` (stateful vs stateless table); [`docs/stateful-vs-stateless.md`](stateful-vs-stateless.md); `docs/failure-scenarios.md`; `docs/k8s-reliability.md`.

---

**Question:** How are SLIs and SLOs defined here?

**Short answer:** HTTP **non-5xx** success, **p95 latency**, and **5xx ratio** from Prometheus, with `/metrics` excluded from ratios. Documented targets include **99.9%**-class availability (request-based), **p95 &lt; 500 ms**, **&lt; 0.1%** 5xx; alerts separate early warning from breach.

**Evidence in repo:** `docs/slos.md`; `app/metrics.py`, `app/main.py`; `observability/alerts.yml`.

---

**Question:** Why separate liveness and readiness?

**Short answer:** **Liveness** triggers restarts and must stay narrow. **Readiness** gates Service traffic—if Postgres is down, the API should not receive requests even if the process is alive.

**Evidence in repo:** `helm/distributed-storage-sre/templates/deployment-api.yaml`; `app/main.py` (`/health/live` vs `/health/ready`); `docs/k8s-reliability.md`.

---

**Question:** What happens when the Postgres pod is deleted?

**Short answer:** StatefulSet recreates ordinal **0**; **PVC reattaches**; Postgres runs crash recovery. API readiness stays red until the primary accepts connections.

**Evidence in repo:** `docs/failure-scenarios.md`; `scripts/chaos/kill-postgres-pod.sh`; `docs/runbooks/db-pod-failure.md`.

---

**Question:** How does scaling the API affect the database?

**Short answer:** More API pods add **concurrent load on one primary**. You hit pool limits, locks, and I/O before “linear scale.” HPA helps until the writer saturates—then latency rises.

**Evidence in repo:** `README.md` (scaling); `helm/distributed-storage-sre/templates/hpa.yaml`; `docs/load-testing.md`; `docs/design-decisions.md` (scaling tradeoffs).

---

**Question:** What is simulated replication lag?

**Short answer:** No hot standby in the default chart. **`db_replication_lag_seconds`** is driven by **queue backlog** so lag-style monitoring and interviews stay honest without running full replication everywhere.

**Evidence in repo:** `app/worker.py`; `docs/architecture.md`; `docs/design-decisions.md`.

---

**Question:** What failure injections exist?

**Short answer:** Documented **Postgres kill**, **API pod kill**, **API scale to zero**, **rollout restart**, **worker delete**—each with recovery and consistency notes.

**Evidence in repo:** `docs/failure-scenarios.md`; `scripts/chaos/`; `docs/runbooks/`.

---

**Question:** How do you triage an API latency spike?

**Short answer:** Confirm **histogram p95/p99**, **RPS**, and **5xx**; check **deploy time**, **Postgres** saturation, **pools**, **Redis**, then **nodes**. Mitigate with rollback, capacity, or DB tuning—not blind API scale.

**Evidence in repo:** `observability/grafana/dashboards/api-golden-signals.json`; `docs/runbooks/api-latency-spike.md`; `docs/observability-sre.md`.
