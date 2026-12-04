import http from "k6/http";
import { check, sleep } from "k6";
import { Rate, Trend } from "k6/metrics";

const failures = new Rate("gc_search_failures");
const latency = new Trend("gc_search_latency", true);
const baseUrl = __ENV.BASE_URL || "http://localhost:8000";
const token = __ENV.ACCESS_TOKEN || "";
const hospitalId = __ENV.HOSPITAL_ID || "";

export const options = {
  scenarios: {
    search_500_users: {
      executor: "constant-vus",
      vus: Number(__ENV.VUS || 500),
      duration: __ENV.DURATION || "3m",
      gracefulStop: "30s",
    },
  },
  thresholds: {
    http_req_failed: ["rate<0.01"],
    gc_search_failures: ["rate<0.01"],
    gc_search_latency: ["p(95)<500"],
  },
};

export default function () {
  const headers = { Accept: "application/json" };
  if (token) headers.Authorization = `Bearer ${token}`;
  if (hospitalId) headers["X-Hospital-Id"] = hospitalId;
  const response = http.get(`${baseUrl}/api/v1/search?q=teste`, { headers, tags: { endpoint: "global-search" } });
  latency.add(response.timings.duration);
  const ok = check(response, {
    "search responds successfully": (r) => r.status === 200,
    "search latency under 500ms": (r) => r.timings.duration < 500,
  });
  failures.add(!ok);
  sleep(1);
}
