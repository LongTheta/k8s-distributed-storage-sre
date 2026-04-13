import http from "k6/http";
import { check, sleep } from "k6";

export const options = {
  vus: 10,
  duration: "60s",
  thresholds: {
    http_req_failed: ["rate<0.05"],
    http_req_duration: ["p(95)<800"],
  },
};

const BASE = __ENV.BASE_URL || "http://localhost:8080";

export default function () {
  const res = http.post(
    `${BASE}/api/v1/records`,
    JSON.stringify({ payload: `k6-${__VU}-${__ITER}` }),
    { headers: { "Content-Type": "application/json" } }
  );
  check(res, { "201": (r) => r.status === 201 });
  sleep(0.1);
}
