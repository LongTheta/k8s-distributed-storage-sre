# SLIs and SLOs for this system

This document defines **Service Level Indicators** (measurable signals) and **Service Level Objectives** (targets over time) for the **API** tier. Values are sensible defaults for a portfolio / lab; production teams calibrate windows, scopes, and budgets to customer expectations.

---

## Scope

| In scope | Out of scope (extend separately) |
|----------|----------------------------------|
| HTTP API (`FastAPI`), paths recorded by middleware | Worker-only failures without HTTP impact |
| Metrics from `GET /metrics` (Prometheus) | End-user browser / WAN (unless you add RUM) |
| Excludes scrape noise: `path != "/metrics"` in PromQL | Postgres/Redis **process** uptime unless exported |

---

## Service Level Indicators (SLIs)

An **SLI** is a ratio or statistic you can compute from telemetry. These match the metrics emitted in `app/metrics.py` and the middleware in `app/main.py`.

### 1. Availability (request success)

**Definition:** Fraction of HTTP requests that complete **without server error** (not 5xx), excluding `/metrics`.

**SLI (availability)** ≈ `1 - (rate of 5xx) / (rate of all requests)`, with both sides scoped to `path != "/metrics"`.

**Notes:**

- Treating **4xx** as success means “the service was available; the client sent a bad request.” If your product treats certain 4xx as service defects, narrow the numerator.
- This is **request-based** availability, not pure **time-based** uptime. Time-based SLOs usually need **synthetic probes** or **uptime checks** (black-box). You can add a periodic `GET /health/ready` from outside the cluster and alert on probe failure for a **time-based** SLI alongside this one.

### 2. Latency (p95)

**Definition:** 95th percentile of **request duration** over successful handling paths (all recorded routes except `/metrics`).

**Prometheus:** `histogram_quantile(0.95, sum(rate(http_request_duration_seconds_bucket{path!="/metrics"}[5m])) by (le))`

**Notes:**

- **p95** ignores the worst 5% of requests; it tracks “typical bad” experience. **p99** is stricter and often used for internal/admin endpoints.
- Compare against a **fixed threshold** (e.g. 500 ms), not a relative drop, unless you use relative alerts for regression detection.

### 3. Error rate (5xx ratio)

**Definition:** Share of requests that return **HTTP 5xx**, excluding `/metrics`.

**SLI (error rate)** = `(rate of 5xx) / (rate of all requests)` with the same path filter.

**Relationship to availability:** If “available” means “did not return 5xx,” then availability ≈ `1 - error_rate`. A **0.1%** error-rate cap matches a **99.9%** success ratio when failures are predominantly 5xx and the SLI scope matches.

---

## Service Level Objectives (SLOs)

SLOs are **targets** over an agreed **window** (rolling 30 days is common; monthly is easy to explain in interviews).

| SLO | Target | Window (example) | Maps to SLI |
|-----|--------|-------------------|-------------|
| **Availability** | **≥ 99.9%** successful requests (non-5xx / all, scoped as above) | 30 rolling days | Availability SLI |
| **Latency** | **p95 < 500 ms** on API traffic | same window | p95 histogram |
| **Error rate** | **< 0.1%** of requests return 5xx | same window | Error-rate SLI |

**Budget (intuition):** 99.9% over ~30 days leaves roughly **43 minutes** of “bad” equivalence **if** you measure **time-based** downtime. For **request-based** SLOs, the budget is **0.1% failed requests** in the window—translate to business impact with traffic volume (e.g. 1M requests/day → 1k errors/day at the edge of budget).

**Demo / simulated lag:** `db_replication_lag_seconds` is **not** a customer-facing SLO in this repo; use it for drills only. In production, lag SLOs apply when reads depend on replicas.

---

## Example alert conditions

Alerts are **operational guardrails**; they should fire **before** the monthly SLO is obviously broken, without paging on every blip. Example rules live in `observability/alerts.yml`.

| Alert (concept) | Idea | Typical `for` duration |
|-----------------|------|---------------------------|
| **SLO error rate breach** | 5xx ratio **>** **0.1%** (matches SLO threshold) | 10–15m sustained |
| **Early warning (error rate)** | 5xx ratio **>** **1%** | 5m (faster feedback, not yet SLO breach) |
| **SLO latency breach** | p95 **>** **500 ms** | 15m |
| **Replication / backlog (demo)** | `db_replication_lag_seconds` **>** **1.5 s** | 10m |

PromQL examples (align with `observability/alerts.yml`):

```promql
# Error ratio (exclude /metrics)
sum(rate(http_requests_total{status=~"5..",path!="/metrics"}[5m]))
/ sum(rate(http_requests_total{path!="/metrics"}[5m]))

# p95 latency (seconds)
histogram_quantile(0.95,
  sum(rate(http_request_duration_seconds_bucket{path!="/metrics"}[5m])) by (le)
)
```

**Multi-window / burn-rate alerts** (Google SRE book style) compare short vs long windows to catch **fast** vs **slow** budget burn; add them when you run Alertmanager in production.

---

## Why this matters in production

**Customer trust and contracts**  
SLOs encode what “good” means. Sales and support can align on **error budgets**: if latency SLO burns fast, you defer features and fix performance instead of shipping new risk.

**Prioritization under pressure**  
Without SLIs, on-call optimizes for “stops paging.” With SLOs, you optimize for **user-visible** reliability: a pod restart that drops **availability** matters more than a log warning.

**Aligned incentives**  
Engineering, product, and leadership share a **numeric** tradeoff: shipping risky changes spends **error budget**; budget exhaustion triggers **policy** (freeze, review, or staffing).

**Operational signal quality**  
**Latency + errors + throughput** together distinguish overload (traffic up, latency up, errors may follow) from dependency failure (errors up, latency may spike). Alerts tied to SLIs reduce false positives from raw CPU metrics alone.

**Stateful systems**  
For databases and queues, **saturation** (pool exhaustion, replication lag) often shows up first as **latency** or **5xx** from timeouts—your SLIs catch user-visible symptoms while you drill into PVC, replication, and pool sizing.

---

## Error budget policy (example)

- **Burn &lt; 50%** of monthly budget in a week: note in review; no hard gate.
- **Burn &gt; 50%** in a week: prioritize reliability work on the hot path; slow feature work that touches latency or error paths.
- **SLO breach** in-window or projected: incident review, postmortem if customer-visible; adjust SLO or invest in capacity/automation.

---

## References in this repo

- Metrics: `app/metrics.py`, `GET /metrics`
- Grafana panels: `observability/grafana/dashboards/api-golden-signals.json`
- Alert rules: `observability/alerts.yml`
- Narrative: `docs/observability-sre.md`
