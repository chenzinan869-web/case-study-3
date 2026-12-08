import http from 'k6/http';
import { check, sleep } from 'k6';

export const options = {
  stages: [
    { duration: '15s', target: 20 },  // Ramp up to 20 virtual users
    { duration: '30s', target: 50 },  // Sustained load: 50 concurrent users
    { duration: '15s', target: 0 },   // Ramp down
  ],
  thresholds: {
    http_req_duration: ['p(95)<400'], // SLO: 95% of requests under 400ms
    http_req_failed: ['rate<0.01'],   // SLO: <1% failed requests
  },
};

const BASE_URL = __ENV.BASE_URL || 'http://localhost:8080';

http.setResponseCallback(http.expectedStatuses(200, 401, 403));

export default function () {
  // 1. Health & readiness probe load
  const healthRes = http.get(`${BASE_URL}/healthz`);
  check(healthRes, {
    'healthz status is 200': (r) => r.status === 200,
  });

  // 2. Zero Trust unauthorized endpoint rejection under load (must consistently return 401/403)
  const unauthRes = http.get(`${BASE_URL}/api/employees`);
  check(unauthRes, {
    'unauthenticated request blocked (401/403)': (r) => r.status === 401 || r.status === 403,
  });

  sleep(0.2);
}