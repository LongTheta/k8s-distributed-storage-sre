/**
 * Ramping load: gradually increases virtual users, then ramps down.
 * Watch terminal summary for http_req_duration (p95) and http_req_failed rate.
 *
 *   BASE_URL=http://localhost:8080 k6 run tests/load/k6-ramp.js
 */
import http from "k6/http";
import { check, sleep } from "k6";

export const options = {
  stages: [
    { duration: "20s", target: 5 },
    { duration: "30s", target: 20 },
    { duration: "30s", target: 50 },
    { duration: "20s", target: 0 },
  ],
  thresholds: {
    // Soft gates for local dev — tighten for CI or production baselines
    http_req_failed: ["rate<0.05"],
    http_req_duration: ["p(95)<2000"],
  },
};

const BASE = __ENV.BASE_URL || "http://localhost:8080";

export default function () {
  const res = http.post(
    `${BASE}/api/v1/records`,
    JSON.stringify({ payload: `k6-ramp-${__VU}-${__ITER}-${Date.now()}` }),
    { headers: { "Content-Type": "application/json" } }
  );
  check(res, {
    "201": (r) => r.status === 201,
    "no server error": (r) => r.status < 500,
  });
  sleep(0.05);
}
