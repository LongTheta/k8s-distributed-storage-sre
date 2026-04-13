# Stateful vs stateless on Kubernetes (StatefulSet lens)

For experienced readers: what the platform **guarantees**, what it **does not**, and why `Deployment` semantics are the wrong mental model for data-bearing pods.

---

## Data persistence

**Stateless:** Ephemeral filesystem. If the pod dies, **nothing unique** is lost; a replacement mounts an empty `emptyDir` or nothing at all. Images and config carry the behavior.

**Stateful (StatefulSet):** Durable state lives on a **PersistentVolumeClaim** bound to a **volume identity** (typically per pod ordinal). The pod is **not** fungible: the files on disk are the product. Deleting the pod does not delete the PVC by default—the next pod with the same name **reattaches** the same volume.

**StatefulSet tie-in:** `volumeClaimTemplates` creates PVC names derived from the StatefulSet and ordinal (`data-postgres-0`, etc.). The scheduler places pods where the volume can attach; **topology and zones** become constraints stateless pods rarely hit.

**Failure mode:** Treating a stateful pod like cattle—**deleting PVCs** to “fix” issues—is data loss. Stateless workflows rarely teach that reflex.

---

## Recovery behavior

**Stateless:** Restart = new process, same image. No **crash recovery** phase beyond application boot.

**Stateful:** Restart = engine-specific **recovery** (e.g. Postgres replay, consistency checks). Until that completes, the instance may refuse connections or serve errors even if the container is “running.” **Readiness** must reflect “can serve correct data,” not merely “process started.”

**StatefulSet tie-in:** Stable pod identity means **operators and clients** target `name-ordinal.service` consistently; recovery is tied to **that** volume and identity. A Deployment replacing pods does not preserve the same disk story.

**Failure mode:** Liveness-only probes that restart during long recovery **widen** outages. StartupProbe + readiness separation exists partly for this gap.

---

## Startup time

**Stateless:** Bounded by image pull + process init—usually seconds unless the app is pathological.

**Stateful:** Startup includes **I/O-heavy** work: replay WAL, rebuild indexes in edge cases, attach and fsck storage in slow paths. **Time-to-ready** is longer and **variable** under disk or load.

**StatefulSet tie-in:** `podManagementPolicy: OrderedReady` creates ordinals in order; **rolling updates** respect partition when you use them for canary-style cutovers. You wait for **N-1** before **N** in strict ordering—startup latency stacks in multi-replica stateful apps (this repo defaults to a **single** primary for simplicity).

**Failure mode:** HPA and SLO dashboards that assume **uniform** pod readiness times mis-plan capacity during storage or recovery incidents.

---

## Ordering dependencies

**Stateless:** Pods behind a Service are **interchangeable**; load balancing does not require order.

**Stateful:** **Ordinals** matter when bootstrapping clusters (etcd, Kafka, old-school MySQL)—peer discovery uses predictable hostnames. Even with one replica, **naming** (`statefulset-0`) is part of the contract for scripts and clients.

**StatefulSet tie-in:** Headless `Service` gives **per-pod DNS** (`pod-name.headless.namespace.svc.cluster.local`). A regular ClusterIP Service fronting identical backends is the wrong abstraction for “which replica am I talking to.” This repo’s API targets the **primary by FQDN** to that pattern.

**Failure mode:** Clients that round-robin across primaries without coordination—**not applicable** here with one writer, but it is why StatefulSet identity exists for multi-node data systems.

---

## Scaling limitations

**Stateless:** Horizontal scale is the default story: more pods, more capacity, subject to shared backends.

**Stateful:** **Writers do not scale out** by adding StatefulSet replicas without a **replication and failover** design. Adding ordinals for Postgres means **cluster configuration**, not `kubectl scale`. Read scaling often needs **read replicas** or caches—another topology.

**StatefulSet tie-in:** `replicas: N` on a StatefulSet **creates N pods with N PVCs**—expensive and dangerous for databases if you meant “more app servers.” In production, operators often run **one** primary StatefulSet and scale **stateless consumers** against it.

**Failure mode:** Scaling the **API** Deployment under HPA increases **concurrent load on one primary**; the StatefulSet does not absorb that linearly. The bottleneck moves to **connections, locks, and I/O** on the stateful tier.

---

## Summary

| Dimension | Stateless (`Deployment`) | Stateful (`StatefulSet` + PVC) |
|-----------|--------------------------|----------------------------------|
| Disk | Disposable | Durable, identity-bound |
| Recovery | Boot | Engine + volume consistency |
| Startup | Predictably short | Variable (I/O, replay) |
| Ordering / naming | Fungible | Ordinals, headless DNS |
| Scale-out | Horizontal for replicas | Writers: design problem, not replica count |

**In this repository:** Postgres is a **StatefulSet** with a single ordinal; the API scales with a **Deployment**. That split is intentional—it keeps the **hard** part of distributed systems visible.

**See also:** [`design-decisions.md`](design-decisions.md), [`README.md`](../README.md) (stateful vs stateless table), Helm templates under `helm/distributed-storage-sre/templates/statefulset-postgres.yaml`.
