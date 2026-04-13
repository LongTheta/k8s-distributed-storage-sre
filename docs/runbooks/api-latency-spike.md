# Runbook: API latency spike (p95 / p99 elevated)

**Scope:** HTTP API served by `Deployment` in `storage-sre` (or your namespace). **Symptom:** sustained increase in **request duration** percentiles without necessarily a full outage.

---

## Symptoms

- Grafana: **`http_request_duration_seconds`** p95/p99 up; golden signals dashboard shows latency panel climbing.
- Error rate may still be **low** initially; later **5xx** if timeouts or pool exhaustion occur.
- Users or load tests report slow responses; HPA may scale API pods if CPU crosses target.

---

## Likely causes

| Layer | Cause |
|-------|--------|
| **Database** | Primary saturated—connections, locks, slow disk, checkpoint pressure |
| **API** | CPU throttling, GC pauses (less common in CPython), thread pool exhaustion |
| **Pool** | SQLAlchemy pool too small for concurrent requests; connection wait dominates |
| **Redis** | Slow `PING` or queue ops; network to Redis Service |
| **Downstream** | Worker backlog indirect effect not visible on API path except via DB load |
| **Cluster** | Node CPU/memory pressure, noisy neighbor, network CNI issues |
| **Deploy** | New version regression—compare deploy timestamp to metric shift |

---

## Verification

1. **Confirm the signal**

   Prometheus / Grafana:

   ```promql
   histogram_quantile(0.95,
     sum(rate(http_request_duration_seconds_bucket{path!="/metrics"}[5m])) by (le)
   )
   ```

   Compare to **throughput**:

   ```promql
   sum(rate(http_requests_total{path!="/metrics"}[5m]))
   ```

2. **Rule out scrape / path skew**

   Ensure dashboards exclude `/metrics` (see `observability/grafana/dashboards/api-golden-signals.json`).

3. **API pods**

   ```bash
   kubectl get pods -n storage-sre -l app.kubernetes.io/component=api -o wide
   kubectl top pods -n storage-sre -l app.kubernetes.io/component=api
   ```

4. **Postgres**

   ```bash
   kubectl top pod -n storage-sre -l app.kubernetes.io/component=postgres
   kubectl exec -n storage-sre <postgres-pod> -- psql -U storage -d storage -c "SELECT count(*) FROM pg_stat_activity;"
   ```

5. **Recent change**

   ```bash
   kubectl rollout history deployment/<api-deploy> -n storage-sre
   ```

6. **Load test correlation**

   If k6 or `tests/load/ramp_load.py` is running, expect latency rise under deliberate ramp—distinguish **test-induced** from **regression**.

---

## Mitigation

1. **Capacity (short term)**

   - If CPU-bound and HPA exists: confirm **metrics-server** and HPA max replicas; scale API if safe for the primary.
   - If **DB-bound**: adding API replicas alone may **worsen** DB contention—prefer **rate limiting**, **queueing**, or **DB scale** (vertical or read path split) per architecture.

2. **Database**

   - Check active connections vs pool size in app config (`app/config.py` pool settings).
   - Inspect slow queries if logging enabled; add indexes only with change control.

3. **Rollback**

   - If spike correlates with deploy: `kubectl rollout undo deployment/<api-deploy> -n storage-sre` after change approval.

4. **Redis**

   - Verify Redis pod healthy; `kubectl exec` redis-cli `PING`.

5. **Node**

   - If single node hot, consider **pod anti-affinity** or move workload (longer lead time).

---

## Follow-up actions

- **SLO:** document whether p95 breached **latency SLO** (`docs/slos.md`) and for how long—error budget accounting.
- **Postmortem (if customer-visible):** contributing factors, detection gap, action items (pool tuning, HPA limits, DB vertical scale).
- **Dashboards:** add saturation panels (DB connections, queue depth) if missing from incident review.
- **Load testing:** reproduce in staging with `docs/load-testing.md` scripts to find knee in the curve.

**Related:** `docs/observability-sre.md`, `docs/load-testing.md`, `helm/distributed-storage-sre/templates/hpa.yaml`, `app/main.py` (middleware latency).
