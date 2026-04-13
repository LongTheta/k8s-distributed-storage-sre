#!/usr/bin/env python3
"""
Simple ramp load test (stdlib + httpx): increasing concurrency per phase.

  pip install -r requirements-dev.txt
  python tests/load/ramp_load.py
  set BASE_URL=http://localhost:8080  # Windows
  BASE_URL=http://127.0.0.1:8080 python tests/load/ramp_load.py

Observe printed latency percentiles and error rate per phase; compare with
Grafana or curl http://localhost:8080/metrics during the run.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import time

import httpx

DEFAULT_BASE = os.environ.get("BASE_URL", "http://127.0.0.1:8080")


async def post_record(
    client: httpx.AsyncClient, base: str, sem: asyncio.Semaphore, i: int
) -> tuple[int, float]:
    async with sem:
        t0 = time.perf_counter()
        try:
            r = await client.post(
                f"{base}/api/v1/records",
                json={"payload": f"py-ramp-{i}-{time.time()}"},
                timeout=30.0,
            )
            dt = time.perf_counter() - t0
            return r.status_code, dt
        except Exception:
            dt = time.perf_counter() - t0
            return 0, dt


async def run_phase(
    base: str, concurrency: int, requests: int
) -> dict[str, float | int]:
    sem = asyncio.Semaphore(concurrency)
    limits = httpx.Limits(max_connections=concurrency + 5, max_keepalive_connections=concurrency)
    async with httpx.AsyncClient(limits=limits) as client:
        tasks = [post_record(client, base, sem, i) for i in range(requests)]
        results = await asyncio.gather(*tasks)

    codes, latencies = zip(*results, strict=True)
    errors = sum(1 for c in codes if c == 0 or c >= 500)
    client_err = sum(1 for c in codes if 400 <= c < 500)
    ok = sum(1 for c in codes if 200 <= c < 300)
    lat_ms = [x * 1000 for x in latencies]

    def pct(p: float) -> float:
        if not lat_ms:
            return 0.0
        s = sorted(lat_ms)
        k = (len(s) - 1) * p
        f = int(k)
        c = min(f + 1, len(s) - 1)
        return s[f] + (k - f) * (s[c] - s[f]) if f != c else s[f]

    return {
        "concurrency": concurrency,
        "requests": requests,
        "ok_2xx": ok,
        "errors_5xx_or_net": errors,
        "errors_4xx": client_err,
        "error_rate_pct": 100.0 * (errors + client_err) / max(len(codes), 1),
        "latency_p50_ms": pct(0.50),
        "latency_p95_ms": pct(0.95),
        "latency_max_ms": max(lat_ms) if lat_ms else 0.0,
    }


async def main_async(base: str) -> None:
    # (concurrency, total requests in phase)
    phases = [(5, 25), (15, 75), (30, 150)]
    print(f"Target: {base}\n")
    for conc, n in phases:
        print(f"Phase: concurrency={conc}, requests={n} …")
        t0 = time.perf_counter()
        stats = await run_phase(base, conc, n)
        wall = time.perf_counter() - t0
        rps = n / wall if wall > 0 else 0
        p50 = stats["latency_p50_ms"]
        p95 = stats["latency_p95_ms"]
        mx = stats["latency_max_ms"]
        print(
            f"  wall_s={wall:.2f}  approx_rps={rps:.1f}\n"
            f"  p50_ms={p50:.1f}  p95_ms={p95:.1f}  max_ms={mx:.1f}\n"
            f"  2xx={stats['ok_2xx']}  4xx={stats['errors_4xx']}  "
            f"5xx_or_fail={stats['errors_5xx_or_net']}  "
            f"error_rate_pct={stats['error_rate_pct']:.2f}\n"
        )


def main() -> None:
    p = argparse.ArgumentParser(description="Ramp load test against the API")
    p.add_argument("--base-url", default=DEFAULT_BASE, help="API base URL")
    args = p.parse_args()
    asyncio.run(main_async(args.base_url.rstrip("/")))


if __name__ == "__main__":
    main()
