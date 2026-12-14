import http from 'k6/http';
import { check, sleep } from 'k6';

// Pruebas de escritura (crean datos). Ejecutar solo sobre la base de pruebas.
// Uso: k6 run -e PROFILE=smoke|load -e BASE_URL=http://localhost:8000 k6/retailqueue_k6_escritura.js
// Opcional: -e INCLUIR_WHATSAPP=1 -e TELEFONO=+54911xxxxxxx  (envia un WhatsApp real, una sola vez)
const BASE_URL = __ENV.BASE_URL || 'http://localhost:8000';
const PROFILE = __ENV.PROFILE || 'smoke';
const INCLUIR_WHATSAPP = __ENV.INCLUIR_WHATSAPP === '1';
const TELEFONO = __ENV.TELEFONO || '+5491155551234';

const ENDPOINTS = [
  'registro',
  'crear_empleado',
  'crear_tipo_evento',
  'crear_reserva',
  'checkin',
  'checkout',
  'cancelar',
  'cerrar_vencidas',
];

function buildThresholds(p95Ms, maxFailedRate, minChecksRate) {
  const thresholds = {
    http_req_duration: [`p(95)<${p95Ms}`],
    http_req_failed: [`rate<${maxFailedRate}`],
    checks: [`rate>${minChecksRate}`],
    'http_req_duration{name:whatsapp}': ['p(95)<2000'],
  };
  ENDPOINTS.forEach((name) => {
    thresholds[`http_req_duration{name:${name}}`] = [`p(95)<${p95Ms}`];
  });
  return thresholds;
}

const PROFILES = {
  smoke: {
    scenarios: {
      smoke: { executor: 'per-vu-iterations', vus: 1, iterations: 2, maxDuration: '1m' },
    },
    thresholds: buildThresholds(500, 0.01, 0.99),
  },
  load: {
    scenarios: {
      load: {
        executor: 'ramping-vus',
        startVUs: 0,
        stages: [
          { duration: '15s', target: 10 },
          { duration: '45s', target: 10 },
          { duration: '15s', target: 0 },
        ],
        gracefulRampDown: '10s',
      },
    },
    thresholds: buildThresholds(500, 0.01, 0.99),
  },
};

if (!PROFILES[PROFILE]) {
  throw new Error(`PROFILE invalido: ${PROFILE}. Usar smoke o load.`);
}

export const options = Object.assign(
  { summaryTrendStats: ['avg', 'min', 'med', 'max', 'p(90)', 'p(95)', 'p(99)'] },
  PROFILES[PROFILE]
);

const JSON_HEADERS = { 'Content-Type': 'application/json' };

function login(email, password) {
  const res = http.post(
    `${BASE_URL}/api/auth/login`,
    JSON.stringify({ email, password }),
    { headers: JSON_HEADERS, tags: { name: 'login_setup' } }
  );
  if (res.status !== 200) {
    throw new Error(`Login fallido para ${email}: status ${res.status}`);
  }
  return res.json('access_token');
}

// Los tokens se obtienen una sola vez; el login bajo carga ya lo mide retailqueue_k6.js
export function setup() {
  return {
    admin: login('admin@retail.com', 'admin1234'),
    operador: login('carlos.op@retail.com', 'op1234'),
    cliente: login('roberto@cliente.com', 'cli1234'),
  };
}

function params(token, name, expected) {
  return {
    headers: Object.assign({ Authorization: `Bearer ${token}` }, JSON_HEADERS),
    tags: { name },
    responseCallback: http.expectedStatuses(...expected),
  };
}

export default function (tokens) {
  const unico = `${__VU}.${__ITER}.${Date.now()}`;

  // CP-01-E1: registro de usuario nuevo (correo unico por iteracion)
  const registro = http.post(
    `${BASE_URL}/api/auth/registro`,
    JSON.stringify({
      nombre: 'K6',
      apellido: 'Carga',
      email: `k6.${unico}@prueba.com`,
      password: 'test1234',
      rol: 'CLIENTE',
      telefono: '5491112345678',
    }),
    { headers: JSON_HEADERS, tags: { name: 'registro' }, responseCallback: http.expectedStatuses(201) }
  );
  check(registro, {
    'registro: status 201': (r) => r.status === 201,
    'registro: rol CLIENTE y activo': (r) =>
      r.status === 201 && r.json('rol') === 'CLIENTE' && r.json('activo') === true,
  });

  // CP-03-E4: crear empleado (admin)
  const empleado = http.post(
    `${BASE_URL}/api/empleados/`,
    JSON.stringify({
      nombre: 'Empleado',
      apellido: 'K6',
      email: `emp.k6.${unico}@retail.com`,
      telefono: '5491112345678',
      activo: true,
    }),
    params(tokens.admin, 'crear_empleado', [201])
  );
  check(empleado, {
    'crear_empleado: status 201': (r) => r.status === 201,
    'crear_empleado: legajo EMP-XXXX': (r) =>
      r.status === 201 && /^EMP-\d{4}$/.test(r.json('legajo')),
  });

  // CP-04-E4: crear tipo de evento (admin)
  const tipo = http.post(
    `${BASE_URL}/api/tipo-eventos/`,
    JSON.stringify({ nombre: `K6 ${unico}`, tiempo_base_min: 10 }),
    params(tokens.admin, 'crear_tipo_evento', [201])
  );
  check(tipo, {
    'crear_tipo_evento: status 201': (r) => r.status === 201,
    'crear_tipo_evento: activo': (r) => r.status === 201 && r.json('activo') === true,
  });

  // CP-05-E1 / CP-06-E5: crear reserva (cliente). Fuera de horario la API responde 400 y es un resultado valido.
  const reserva = http.post(
    `${BASE_URL}/api/reservas/`,
    JSON.stringify({ id_tipo_evento: 1, id_usuario: 8 }),
    params(tokens.cliente, 'crear_reserva', [201, 400])
  );
  check(reserva, {
    'crear_reserva: 201 o 400 por horario': (r) =>
      r.status === 201 ||
      (r.status === 400 && /horario|disponible|fines de semana|restricci|fuera/i.test(r.body)),
    'crear_reserva: estado PENDIENTE': (r) =>
      r.status !== 201 || r.json('estado') === 'PENDIENTE',
  });

  if (reserva.status === 201) {
    const id = reserva.json('id');

    if (__ITER % 2 === 0) {
      // CP-05-E4 y CP-05-E5: checkin y checkout (operador)
      const checkin = http.post(
        `${BASE_URL}/api/reservas/${id}/checkin`,
        null,
        params(tokens.operador, 'checkin', [200])
      );
      check(checkin, {
        'checkin: status 200': (r) => r.status === 200,
        'checkin: estado EN_CURSO': (r) => r.status === 200 && r.json('estado') === 'EN_CURSO',
      });

      const checkout = http.post(
        `${BASE_URL}/api/reservas/${id}/checkout`,
        null,
        params(tokens.operador, 'checkout', [200])
      );
      check(checkout, {
        'checkout: status 200': (r) => r.status === 200,
        'checkout: estado ATENDIDA': (r) => r.status === 200 && r.json('estado') === 'ATENDIDA',
      });
    } else {
      // CP-06-E4: cancelar reserva (cliente)
      const cancelar = http.patch(
        `${BASE_URL}/api/reservas/${id}/cancelar`,
        null,
        params(tokens.cliente, 'cancelar', [200])
      );
      check(cancelar, {
        'cancelar: status 200': (r) => r.status === 200,
        'cancelar: estado CANCELADA': (r) => r.status === 200 && r.json('estado') === 'CANCELADA',
      });
    }
  }

  // Operaciones que se ejecutan una sola vez por corrida
  if (__VU === 1 && __ITER === 0) {
    // CP-08-E4: cerrar reservas vencidas (admin)
    const cierre = http.post(
      `${BASE_URL}/api/admin/cerrar-reservas-vencidas`,
      null,
      params(tokens.admin, 'cerrar_vencidas', [200])
    );
    check(cierre, { 'cerrar_vencidas: status 200': (r) => r.status === 200 });

    // CP-08-E2: WhatsApp de prueba (envia un mensaje real; solo con INCLUIR_WHATSAPP=1)
    if (INCLUIR_WHATSAPP) {
      const wsp = http.post(
        `${BASE_URL}/api/notificaciones/enviar-test-whatsapp`,
        JSON.stringify({ telefono: TELEFONO }),
        params(tokens.admin, 'whatsapp', [200])
      );
      check(wsp, {
        'whatsapp: status 200': (r) => r.status === 200,
        'whatsapp: enviado true': (r) => r.status === 200 && r.json('enviado') === true,
      });
    }
  }

  sleep(1);
}
