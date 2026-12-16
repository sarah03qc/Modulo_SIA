/*
 * Autora y responsable del proyecto: Sarah Priscilla Quesada Chaves.
 * Creación: 2026-11-26.
 * Recorre Posibles referencias hasta confirmar, y comprueba errores y reintento.
 * La sugerencia usa un id externo propio. No reutiliza personas de otra corrida.
 */
import { spawn, spawnSync } from 'node:child_process';
import { createRequire } from 'node:module';
import fs from 'node:fs';
import path from 'node:path';
import { expect, test } from '@playwright/test';

// CP-02: una referencia nueva documenta las tres categorías de riesgo.
const RIESGO_DOCUMENTADO = Object.freeze({
  INDIVIDUAL: 'NINGUNO_IDENTIFICADO',
  HOGAR_FAMILIAR: 'SE_DESCONOCE',
  COMUNITARIO: 'NO_APLICA'
});

const requerir = createRequire(path.join(process.cwd(), 'apps/api/package.json'));
const sql = requerir('mssql');

const API = 'http://127.0.0.1:4000';
const IDENTIDAD = 'dev-establecimiento-unico';
const OFICINA = 'dev-oficina-hatillo';
const MARCA = 'Dato sintético de la prueba de navegador.';
const ID_EXTERNO = 'E2E-POSIBLE-HATILLO';
const CARPETA = '.local/posibles-navegador';
const MANIFIESTO = `${CARPETA}/manifiesto-prueba.json`;
const BASE = 'DNCC-DRCS-OL101-1100102';
const CANDIDATAS = [
  'SYN-1100102-03',
  'SYN-1100102-05',
  'SYN-1100102-06',
  'SYN-1100102-08',
  'SYN-1100102-01',
  'SYN-1100102-02',
  'SYN-1100102-04',
  'SYN-1100102-07',
  'SYN-1100102-09',
  'SYN-1100102-10'
];

let preparado = null;
let consecutivoElegido = '';

function Encabezado(identidad) {
  return { Authorization: `Bearer ${identidad}` };
}

function LeerEntorno() {
  const texto = fs.readFileSync('apps/api/.env', 'utf8');
  const mapa = {};
  for (const linea of texto.split(/\r?\n/)) {
    if (!linea || linea.startsWith('#')) {
      continue;
    }
    const corte = linea.indexOf('=');
    if (corte > 0) {
      mapa[linea.slice(0, corte).trim()] = linea.slice(corte + 1).trim();
    }
  }
  return mapa;
}

async function LeerJson(respuesta) {
  const texto = await respuesta.text();
  return texto ? JSON.parse(texto) : {};
}

async function Consultar(request, identidad, ruta, parametros = {}) {
  const respuesta = await request.get(`${API}${ruta}`, {
    headers: Encabezado(identidad),
    params: parametros
  });
  return { status: respuesta.status(), cuerpo: await LeerJson(respuesta) };
}

function RetirarManifiesto() {
  if (!fs.existsSync(MANIFIESTO)) {
    return;
  }
  const resultado = spawnSync('node', [
    'scripts/retirar-residuo-referencia-prueba.js',
    MANIFIESTO
  ], { encoding: 'utf8' });
  if (resultado.status !== 0) {
    const detalle = resultado.stderr || resultado.stdout || 'No se retiró la corrida.';
    throw new Error(detalle.trim());
  }
}

function GuardarManifiesto(consecutivo) {
  fs.mkdirSync(CARPETA, { recursive: true });
  fs.writeFileSync(MANIFIESTO, JSON.stringify({
    marca: MARCA,
    consecutivos: [consecutivo]
  }, null, 2));
}

async function PersonaSinCasoActivo(request) {
  for (const persona of CANDIDATAS) {
    const ficha = await Consultar(
      request,
      IDENTIDAD,
      '/api/institutional/persons/search',
      { q: persona }
    );
    if (ficha.status !== 200 || ficha.cuerpo.result?.total !== 1) {
      continue;
    }
    const casos = await Consultar(request, OFICINA, '/api/proceso/casos', {
      identificacion: persona,
      estado: 'ACTIVO'
    });
    if (casos.status === 200 && Array.isArray(casos.cuerpo.items) && casos.cuerpo.items.length === 0) {
      return ficha.cuerpo.result.items[0];
    }
  }
  throw new Error('No hay persona sintética de Hatillo sin caso activo.');
}

async function AsegurarPosible(persona) {
  const entorno = LeerEntorno();
  const pool = new sql.ConnectionPool({
    server: entorno.SIA_DB_SERVER,
    port: Number(entorno.SIA_DB_PORT || 1433),
    database: entorno.SIA_DB_NAME,
    user: entorno.SIA_DB_USER,
    password: entorno.SIA_DB_PASSWORD,
    options: { encrypt: false, trustServerCertificate: true }
  });
  pool.on('error', () => {});
  await pool.connect();
  try {
    const existente = await pool.request()
      .input('idExterno', sql.NVarChar, ID_EXTERNO)
      .query(`
        SELECT posible_id, per_id_persona, estado
        FROM dbo.ref_posible
        WHERE id_externo = @idExterno
      `);
    const fila = existente.recordset[0];
    if (fila && fila.estado === 'PENDIENTE') {
      return { posibleId: Number(fila.posible_id), personId: fila.per_id_persona };
    }
    if (fila) {
      await pool.request()
        .input('idExterno', sql.NVarChar, ID_EXTERNO)
        .query(`
          UPDATE dbo.ref_posible
          SET estado = N'PENDIENTE', referencia_id = NULL
          WHERE id_externo = @idExterno
            AND referencia_id IS NULL
        `);
      const otra = await pool.request()
        .input('idExterno', sql.NVarChar, ID_EXTERNO)
        .query(`
          SELECT posible_id, per_id_persona, estado
          FROM dbo.ref_posible
          WHERE id_externo = @idExterno
        `);
      if (otra.recordset[0] && otra.recordset[0].estado === 'PENDIENTE') {
        return {
          posibleId: Number(otra.recordset[0].posible_id),
          personId: otra.recordset[0].per_id_persona
        };
      }
    }
    const insertada = await pool.request()
      .input('persona', sql.NVarChar, persona.personId)
      .input('establecimiento', sql.Int, persona.establishment.id)
      .input('oficina', sql.Int, persona.localOffice.id)
      .input('region', sql.Int, persona.region.id)
      .input('idExterno', sql.NVarChar, ID_EXTERNO)
      .query(`
        INSERT INTO dbo.ref_posible (
          per_id_persona, establecimiento_id, oficina_local_id, region_id,
          criterio_codigo, fecha_deteccion, id_externo, sistema_origen,
          estado, referencia_id
        )
        OUTPUT INSERTED.posible_id
        VALUES (
          @persona, @establecimiento, @oficina, @region,
          N'SYN_TEST', '2026-11-18', @idExterno, N'SIDINACC_LOCAL_SINTETICO',
          N'PENDIENTE', NULL
        );
      `);
    return {
      posibleId: Number(insertada.recordset[0].posible_id),
      personId: persona.personId
    };
  } finally {
    await pool.close();
  }
}

async function ConsecutivoLibre() {
  const entorno = LeerEntorno();
  const pool = new sql.ConnectionPool({
    server: entorno.SIA_DB_SERVER,
    port: Number(entorno.SIA_DB_PORT || 1433),
    database: entorno.SIA_DB_NAME,
    user: entorno.SIA_DB_USER,
    password: entorno.SIA_DB_PASSWORD,
    options: { encrypt: false, trustServerCertificate: true }
  });
  pool.on('error', () => {});
  await pool.connect();
  try {
    for (let numero = 910; numero <= 949; numero += 1) {
      const candidato = `${BASE}-REF-${String(numero).padStart(3, '0')}-2026`;
      const filas = await pool.request()
        .input('consecutivo', sql.NVarChar, candidato)
        .query(`
          SELECT COUNT(*) AS total
          FROM dbo.ref_referencia
          WHERE consecutivo = @consecutivo
        `);
      if (filas.recordset[0].total === 0) {
        return candidato;
      }
    }
  } finally {
    await pool.close();
  }
  throw new Error('No queda consecutivo libre en el rango 910.');
}

function PidEscucha() {
  const resultado = spawnSync('netstat', ['-ano'], { encoding: 'utf8' });
  const linea = (resultado.stdout || '').split(/\r?\n/).find((item) => (
    item.includes(':4000') && item.includes('LISTENING')
  ));
  if (!linea) {
    return null;
  }
  const partes = linea.trim().split(/\s+/);
  return Number(partes[partes.length - 1]);
}

async function Esperar(condicion, milisegundos) {
  const inicio = Date.now();
  while (Date.now() - inicio < milisegundos) {
    if (await condicion()) {
      return;
    }
    await new Promise((resolver) => {
      setTimeout(resolver, 400);
    });
  }
  throw new Error('La API no quedó en el estado esperado.');
}

async function Salud() {
  try {
    const respuesta = await fetch(`${API}/health`);
    return respuesta.status === 200;
  } catch {
    return false;
  }
}

async function ReiniciarApi() {
  const pid = PidEscucha();
  if (pid) {
    spawnSync('taskkill', ['/PID', String(pid), '/F']);
  }
  await Esperar(async () => !PidEscucha(), 15000).catch(() => {});
  if (!PidEscucha()) {
    const hijo = spawn(process.execPath, ['--env-file=.env', 'src/server.js'], {
      cwd: path.join(process.cwd(), 'apps/api'),
      detached: true,
      stdio: 'ignore',
      windowsHide: true
    });
    hijo.unref();
  }
  await Esperar(Salud, 20000);
}

async function Entrar(page) {
  await page.goto('/');
  await page.getByLabel('Identidad de desarrollo').selectOption({
    label: 'Establecimiento de demostración'
  });
  await page.getByRole('button', { name: 'Continuar' }).click();
  await expect(page.getByRole('button', { name: 'Posibles referencias' })).toBeVisible();
}

async function LlenarHastaRevision(page, persona, consecutivo) {
  await page.getByLabel('Buscar por identificación o nombre').fill(persona);
  await page.getByRole('button', { name: 'Buscar en el ámbito' }).click();
  await page.getByRole('button', { name: persona }).click();
  await page.getByLabel('Fecha de la referencia').fill('2026-11-18');
  await page.getByLabel('Vía de Atención').selectOption('NO_INMEDIATA');
  await page.getByLabel('Origen').selectOption('VIGILANCIA_TAMIZAJE');
  await page.getByLabel('Consecutivo institucional').fill(consecutivo);
  await page.getByRole('button', { name: 'Continuar' }).click();
  await page.getByRole('checkbox', { name: 'Condición de malnutrición' }).check();
  // CP-03: el motivo exige al menos una condición específica.
  await page.getByRole('checkbox', { name: 'Bajo peso', exact: true }).check();
  // CP-02: las tres categorías de riesgo se documentan sin declarar factores.
  for (const grupo of [
    'Factores de riesgo individuales',
    'Factores de riesgo del hogar o familiares',
    'Factores de riesgo comunitarios'
  ]) {
    await page.getByRole('radiogroup', { name: grupo })
      .getByRole('radio', { name: 'Ninguno identificado' }).check();
  }
  await page.getByRole('button', { name: 'Continuar' }).click();
  await page.getByLabel('Acciones realizadas previo a la referencia').fill(
    'Observación sintética en el establecimiento.'
  );
  await page.getByLabel('Resultados obtenidos previo a la referencia').fill(
    'El hallazgo sintético se mantiene.'
  );
  await page.locator('#informacion-complementaria').fill(MARCA);
  await page.getByRole('button', { name: 'Continuar' }).click();
  await expect(page.getByRole('heading', { name: 'Revisar' })).toBeVisible();
}

function Cuerpo(persona, consecutivo, posibleId) {
  return {
    personId: persona,
    referenceDate: '2026-11-18',
    attentionRouteCode: 'NO_INMEDIATA',
    originCode: 'VIGILANCIA_TAMIZAJE',
    consecutive: consecutivo,
    motives: [{ code: 'CONDICION_MALNUTRICION', specification: '', conditions: [{ code: 'BAJO_PESO' }] }],
    previousActions: 'Observación sintética en el establecimiento.',
    previousResults: 'El hallazgo sintético se mantiene.',
    complementaryInformation: MARCA,
    riskContext: RIESGO_DOCUMENTADO,
    captureOrigin: 'MANUAL',
    templateVersion: null,
    posibleId
  };
}

test.beforeAll(async ({ request }) => {
  RetirarManifiesto();
  const persona = await PersonaSinCasoActivo(request);
  const posible = await AsegurarPosible(persona);
  const ficha = persona.personId === posible.personId
    ? persona
    : (await Consultar(request, IDENTIDAD, '/api/institutional/persons/search', {
      q: posible.personId
    })).cuerpo.result.items[0];
  preparado = { ...posible, persona: ficha };
});

test.afterAll(() => {
  if (consecutivoElegido) {
    GuardarManifiesto(consecutivoElegido);
    RetirarManifiesto();
  }
});

test(' conserva la captura ante 400, 500 y corte de red', async ({ page }) => {
  const consecutivoMal = `${BASE}-REF-15-2026`;
  const consecutivo = await ConsecutivoLibre();
  await Entrar(page);
  await page.getByRole('button', { name: 'Referencias', exact: true }).click();
  await page.getByRole('button', { name: 'Nueva referencia' }).click();
  await LlenarHastaRevision(page, preparado.personId, consecutivoMal);
  await page.getByRole('checkbox', { name: 'Confirmo el envío de esta referencia.' }).check();
  await page.getByRole('button', { name: 'Validar consecutivo y datos' }).click();
  await expect(page.getByText(/patrón/)).toBeVisible();
  await expect(page.getByText(`Consecutivo: ${consecutivoMal}`)).toBeVisible();

  await page.getByRole('button', { name: 'Atrás' }).click();
  await page.getByRole('button', { name: 'Atrás' }).click();
  await page.getByRole('button', { name: 'Atrás' }).click();
  await page.getByLabel('Consecutivo institucional').fill(consecutivo);
  await page.getByRole('button', { name: 'Continuar' }).click();
  await page.getByRole('button', { name: 'Continuar' }).click();
  await page.getByRole('button', { name: 'Continuar' }).click();
  await page.getByRole('checkbox', { name: 'Confirmo el envío de esta referencia.' }).check();
  await page.getByRole('button', { name: 'Validar consecutivo y datos' }).click();
  const enviar = page.getByRole('button', { name: 'Confirmar y enviar referencia' });
  await expect(enviar).toBeEnabled();

  await page.route('**/api/references', async (ruta) => {
    const url = new URL(ruta.request().url());
    if (ruta.request().method() === 'POST' && url.pathname === '/api/references') {
      await ruta.fulfill({
        status: 500,
        contentType: 'application/json',
        body: JSON.stringify({ error: { message: 'Fallo controlado de prueba.' } })
      });
      return;
    }
    await ruta.fallback();
  });
  await enviar.click();
  await expect(page.getByText('Fallo controlado de prueba.')).toBeVisible();
  await expect(page.getByText(`Consecutivo: ${consecutivo}`)).toBeVisible();
  await expect(enviar).toBeEnabled();
  await page.unroute('**/api/references');

  await page.route('**/api/references', async (ruta) => {
    const url = new URL(ruta.request().url());
    if (ruta.request().method() === 'POST' && url.pathname === '/api/references') {
      await ruta.abort('failed');
      return;
    }
    await ruta.fallback();
  });
  await enviar.click();
  await expect(page.getByText('No fue posible comunicarse con la API.')).toBeVisible();
  await expect(page.getByText(`Consecutivo: ${consecutivo}`)).toBeVisible();
  await page.unroute('**/api/references');
  const lista = await Consultar(page.request, IDENTIDAD, '/api/references', {
    consecutive: consecutivo
  });
  expect(lista.cuerpo.result.total).toBe(0);
});

test('confirma la sugerencia, persiste una vez y no duplica al reintentar', async ({ page }) => {
  const consecutivo = await ConsecutivoLibre();
  await Entrar(page);
  await page.getByRole('button', { name: 'Posibles referencias' }).click();
  await page.getByLabel('Nombre o identificación').fill(preparado.personId);
  await page.getByRole('button', { name: 'Aplicar filtros' }).click();
  const fila = page.getByRole('row', { name: preparado.personId });
  await expect(fila).toBeVisible();
  await fila.getByRole('button', { name: 'Crear referencia' }).click();
  await expect(page.getByText('La persona viene de una posible referencia.')).toBeVisible();
  await LlenarHastaRevision(page, preparado.personId, consecutivo);
  await page.getByRole('checkbox', { name: 'Confirmo el envío de esta referencia.' }).check();
  await page.getByRole('button', { name: 'Validar consecutivo y datos' }).click();
  await page.getByRole('button', { name: 'Confirmar y enviar referencia' }).click();
  await expect(page.getByText('Referencia enviada.')).toBeVisible();
  consecutivoElegido = consecutivo;
  GuardarManifiesto(consecutivo);
  await expect(page.getByText(consecutivo)).toBeVisible();

  const guardada = await Consultar(page.request, IDENTIDAD, '/api/references', {
    consecutive: consecutivo
  });
  expect(guardada.cuerpo.result.total).toBe(1);
  const sugerencias = await Consultar(page.request, IDENTIDAD, '/api/posibles-referencias', {
    q: preparado.personId,
    estado: 'REFERENCIA_CREADA',
    pageSize: 20
  });
  const sugerencia = (sugerencias.cuerpo.items || []).find(
    (item) => item.posibleId === preparado.posibleId
  );
  expect(sugerencia && sugerencia.estado).toBe('REFERENCIA_CREADA');

  const repetida = await page.request.post(`${API}/api/references`, {
    headers: { ...Encabezado(IDENTIDAD), 'Content-Type': 'application/json' },
    data: Cuerpo(preparado.personId, consecutivo, preparado.posibleId)
  });
  expect(repetida.status()).toBe(409);
  const trasReintento = await Consultar(page.request, IDENTIDAD, '/api/references', {
    consecutive: consecutivo
  });
  expect(trasReintento.cuerpo.result.total).toBe(1);

  await ReiniciarApi();
  const trasReinicio = await page.request.post(`${API}/api/references`, {
    headers: { ...Encabezado(IDENTIDAD), 'Content-Type': 'application/json' },
    data: Cuerpo(preparado.personId, consecutivo)
  });
  expect(trasReinicio.status()).toBe(409);
  const final = await Consultar(page.request, IDENTIDAD, '/api/references', {
    consecutive: consecutivo
  });
  expect(final.cuerpo.result.total).toBe(1);
  expect(await Salud()).toBe(true);
});
