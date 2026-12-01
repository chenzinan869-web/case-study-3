import http from 'k6/http';
import { check, sleep } from 'k6';

export const options = {
  stages: [
    { duration: '30s', target: 20 },
    { duration: '1m', target: 50 },
    { duration: '30s', target: 100 },
    { duration: '30s', target: 0 },
  ],
  thresholds: {
    http_req_duration: ['p(95)<500'],
    http_req_failed: ['rate<0.01'],
  },
};

const BASE_URL = __ENV.TARGET_URL || 'https://hr.innovatech.local';

export default function () {
  const frontendRes = http.get(`${BASE_URL}/`, { tags: { endpoint: 'frontend' } });
  check(frontendRes, { 'frontend status is 200': (r) => r.status === 200 });

  const healthRes = http.get(`${BASE_URL}/api/health`, { tags: { endpoint: 'api_health' } });
  check(healthRes, { 'health status is 200': (r) => r.status === 200 });

  const unauthRes = http.get(`${BASE_URL}/api/employees`, { tags: { endpoint: 'zero_trust_rbac' } });
  check(unauthRes, { 'unauthenticated blocked (401/403)': (r) => r.status === 401 || r.status === 403 });

  sleep(1);
}