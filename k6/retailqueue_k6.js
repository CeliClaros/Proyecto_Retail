import http from 'k6/http';
import { check, sleep } from 'k6';

// Uso: k6 run -e PROFILE=smoke|load|stress -e BASE_URL=http://localhost:8000 k6/retailqueue_k6.js
const BASE_URL = __ENV.BASE_URL || 'http://localhost:8000';
const PROFILE = __ENV.PROFILE || 'smoke';

const ENDPOINTS = ['login', 'tipos_evento', 'reservas_hoy', 'ranking', 'performance_general'];

// RNF-01: la API responde en menos de 500 ms para el 95 % de las peticiones.
function buildThresholds(p95Ms, maxFailedRate, minChecksRate) {
  const thresholds = {
    http_req_duration: [`p(95)<${p95Ms}`],
    http_req_failed: [`rate<${maxFailedRate}`],
    checks: [`rate>${minChecksRate}`],
  };
  ENDPOINTS.forEach((name) => {
    thresholds[`http_req_duration{name:${name}}`] = [`p(95)<${p95Ms}`];
  });
  return thresholds;
}

const PROFILES = {
  smoke: {
    scenarios: {
      smoke: { executor: 'constant-vus', vus: 1, duration: '30s' },
    },
    thresholds: buildThresholds(500, 0.01, 0.99),
  },
  load: {
    scenarios: {
      load: {
        executor: 'ramping-vus',
        startVUs: 0,
        stages: [
          { duration: '30s', target: 50 },
          { duration: '2m', target: 50 },
          { duration: '30s', target: 0 },
        ],
        gracefulRampDown: '10s',
      },
    },
    thresholds: buildThresholds(500, 0.01, 0.99),
  },
  stress: {
    scenarios: {
      stress: {
        executor: 'ramping-vus',
        startVUs: 0,
        stages: [
          { duration: '10s', target: 200 },
          { duration: '30s', target: 200 },
          { duration: '10s', target: 0 },
        ],
        gracefulRampDown: '10s',
      },
    },
    thresholds: buildThresholds(2000, 0.05, 0.95),
  },
};

if (!PROFILES[PROFILE]) {
  throw new Error(`PROFILE invalido: ${PROFILE}. Usar smoke, load o stress.`);
}

export const options = Object.assign(
  { summaryTrendStats: ['avg', 'min', 'med', 'max', 'p(90)', 'p(95)', 'p(99)'] },
  PROFILES[PROFILE]
);

const JSON_HEADERS = { 'Content-Type': 'application/json' };

export default function () {
  // 1. Login (POST) con el usuario administrador
  const loginRes = http.post(
    `${BASE_URL}/api/auth/login`,
    JSON.stringify({ email: 'admin@retail.com', password: 'admin1234' }),
    { headers: JSON_HEADERS, tags: { name: 'login' } }
  );

  const loginOk = check(loginRes, {
    'login: status 200': (r) => r.status === 200,
    'login: devuelve access_token': (r) => r.status === 200 && !!r.json('access_token'),
  });

  if (!loginOk) {
    sleep(1);
    return;
  }

  const token = loginRes.json('access_token');
  const authParams = (name) => ({
    headers: { Authorization: `Bearer ${token}` },
    tags: { name },
  });

  // 2. Lecturas autenticadas
  const tipos = http.get(`${BASE_URL}/api/tipo-eventos/`, authParams('tipos_evento'));
  check(tipos, {
    'tipos_evento: status 200': (r) => r.status === 200,
    'tipos_evento: devuelve lista': (r) => r.status === 200 && Array.isArray(r.json()),
  });

  const reservas = http.get(`${BASE_URL}/api/reservas/hoy`, authParams('reservas_hoy'));
  check(reservas, {
    'reservas_hoy: status 200': (r) => r.status === 200,
    'reservas_hoy: devuelve lista': (r) => r.status === 200 && Array.isArray(r.json()),
  });

  const ranking = http.get(`${BASE_URL}/api/asignaciones/ranking/1`, authParams('ranking'));
  check(ranking, {
    'ranking: status 200': (r) => r.status === 200,
    'ranking: devuelve lista': (r) => r.status === 200 && Array.isArray(r.json()),
  });

  const performance = http.get(
    `${BASE_URL}/api/asignaciones/performance-general`,
    authParams('performance_general')
  );
  check(performance, {
    'performance_general: status 200': (r) => r.status === 200,
  });

  sleep(1); // tiempo de pensamiento entre iteraciones
}
