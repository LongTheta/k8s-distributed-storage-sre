# Lessons Learned

Notes from building and exercising this stack: what broke in practice, what behaved differently than the diagram, and what we changed or documented afterward. For reviewers who care whether you have **run** the failure modes, not only read about them.

---

## What failed during testing

**CI without `psql` on the runner.** The workflow applied `db/init/01-schema.sql` before installing `postgresql-client`. Green local pytest is not enough—**integration steps assume binaries** you did not declare. Fix: install the client, then apply SQL. Obvious in hindsight; easy to ship broken until the first CI run on a clean VM.

**Helm and YAML that only breaks at render time.** Probe command strings, `toYaml` indentation, and worker one-liners failed `helm template` until fixed. Catching that in **CI** avoided “I applied it on minikube yesterday” drift. Lesson: **template validation is part of the build**, not an optional manual step.

**Load tests with nothing listening.** k6 and `ramp_load.py` against `:8080` while Compose was still pulling images—or forgetting `host.docker.internal` for Prometheus—produced **connection refused**, not “slow API.” We burned blame on the script until we enforced “stack healthy first” in `load-testing.md`.

**Cluster vs laptop mismatch.** Forgetting `kind load docker-image` (or equivalent) left API pods in **ImagePullBackOff** while we debugged “Helm is wrong.” Stateful discussions do not save you from **registry visibility**.

**Lint as CI gate.** Ruff `I001` (import order) failed the first green build. Annoying, but it kept review focused on behavior instead of style debt.

---

## What surprised us about system behavior

**Latency moved before error rate.** Under ramp, **p95** climbed while **5xx** stayed flat until the pool or primary snapped. Production teams see the same: **error dashboards look fine** while customers complain. That is why **histogram SLIs** sit next to counter-based availability—not instead of.

**Simulated lag followed backlog, not Postgres CPU.** `db_replication_lag_seconds` tracked **queue depth** by design. It made the narrative concrete: a “green” database node plus a **growing queue** is still a reliability problem—just not a CPU graph problem.

**Readiness vs liveness was not pedantry.** When Postgres restarted, we needed the API **out of the Service** without **restart storms**. `/health/live` vs `/health/ready` was the difference between shedding load and obscuring root cause behind CrashLoop noise.

---

## Limitations of scaling stateful workloads

**More API replicas did not linearly increase safe throughput.** HPA or manual scale added concurrent clients to **one primary**. Load tests showed **p95 plateau or worsen** while RPS hit a ceiling—connection wait and lock contention, not “need more pods” in the naive sense.

**The writer is the coordination point.** Until you shard, add read paths, or buy managed headroom, **vertical pressure** and **max connections** cap you. We kept a **single** Postgres replica on purpose: hiding that behind a bigger chart would have made the interview story worse, not better.

---

## Why observability mattered here

**Terminal output is not an incident timeline.** Without Prometheus timestamps and labels, we could not answer “did latency spike **before** or **after** the deploy?” Load tests need a **shared clock** with the rest of the system.

**Scrape traffic can lie.** Excluding `/metrics` from SLO ratios came from the real failure mode: **polluting** request rates and error math. Observability is **instrumentation design**, not only Grafana panels.

**Alerts had to match severity to story.** Warning vs breach thresholds only made sense once we walked **pod kill** and **DB restart** scenarios and asked who should page at 2am.

---

## How failure scenarios changed design decisions

**Pod deletes under load** exposed bad UX without **preStop** drain—requests dropped mid-flight. The chart’s short sleep before SIGTERM is there because we **saw** the gap, not because a checklist said so.

**DB pod failure** forced **readiness** to include Postgres. Liveness-only would have kept **bad traffic** flowing to a broken app tier.

**Runbooks and chaos scripts** made **PDB `minAvailable`** and **rolling `maxUnavailable: 0`** legible: voluntary disruption should not zero out all API pods at once when you care about availability.

**Alert split (e.g. 1% warning vs 0.1% breach)** came from asking how much **pager fatigue** we were willing to buy for early signal—failure rehearsal made that tradeoff concrete.

---

## Closing

This remains a **lab**. The value is **named tradeoffs** (simulated lag, single primary, insert-then-enqueue) and **artifacts**—runbooks, alerts, load scripts—that show reasoning under stress, not only a happy-path diagram.
