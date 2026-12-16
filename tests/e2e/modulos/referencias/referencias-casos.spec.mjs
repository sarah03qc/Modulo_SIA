/*
 * Autora y responsable del proyecto: Sarah Priscilla Quesada Chaves.
 * Creación: 2026-11-30.
 * Casos de Referencias y Posibles referencias que el recorrido general no cubre.
 * HU-013, HU-014, HU-015, HU-018, HU-049; CU-04, CU-05, CU-06, CU-37.
 * RF-021, RF-028, RF-030, RF-036, RF-098, RF-117, RF-127; RN-002, RN-028.
 */
import { expect, test } from '@playwright/test';
import {
  API,
  Consultar,
  ConsecutivoLibre,
  EliminarBorradoresDePrueba,
  Encabezado,
  Entrar,
  PersonaDisponible
} from '../../soporte/entorno-funcional.mjs';

const BASE = 'DNCC-DRCS-OL101-1100102';
const IDENTIDAD = 'dev-establecimiento-unico';

test.beforeEach(async ({ request }) => {
  await EliminarBorradoresDePrueba(request, IDENTIDAD);
});

test.afterEach(async ({ request }) => {
  await EliminarBorradoresDePrueba(request, IDENTIDAD);
});

test('TC-REF-007 guarda y recupera un borrador sin enviarlo', async ({ page, request }) => {
  const persona = await PersonaDisponible(request, IDENTIDAD);
  const consecutivo = await ConsecutivoLibre(request, IDENTIDAD, BASE, 860, 879);
  await Entrar(page, 'Establecimiento de demostración');
  await page.getByRole('button', { name: 'Referencias', exact: true }).click();
  await page.getByRole('button', { name: 'Nueva referencia' }).click();
  await page.getByLabel('Buscar por identificación o nombre').fill(persona);
  await page.getByRole('button', { name: 'Buscar en el ámbito' }).click();
  await page.getByRole('button', { name: persona }).click();
  await page.getByLabel('Fecha de la referencia').fill('2026-11-18');
  await page.getByLabel('Consecutivo institucional').fill(consecutivo);
  await page.getByRole('button', { name: 'Guardar borrador' }).click();
  await expect(page.getByText(
    'Borrador guardado. Todavía no es una referencia enviada.'
  )).toBeVisible();

  const enviadas = await Consultar(request, IDENTIDAD, '/api/references', {
    consecutive: consecutivo
  });
  expect(enviadas.status).toBe(200);
  expect(enviadas.cuerpo.result.total).toBe(0);

  await page.getByRole('button', { name: 'Salir' }).click();
  await Entrar(page, 'Establecimiento de demostración');
  await page.getByRole('button', { name: 'Referencias', exact: true }).click();
  await page.getByRole('button', { name: 'Nueva referencia' }).click();
  await expect(page.getByLabel('Recuperar borrador')).toBeVisible();
  const valor = await page.locator('#borrador option').filter({
    hasText: persona
  }).getAttribute('value');
  await page.getByLabel('Recuperar borrador').selectOption(valor);
  await expect(page.getByLabel('Consecutivo institucional')).toHaveValue(consecutivo);
  await expect(page.getByText(`Identificación: ${persona}`)).toBeVisible();
});

test('TC-REF-008 exige una persona antes de continuar', async ({ page }) => {
  await Entrar(page, 'Establecimiento de demostración');
  await page.getByRole('button', { name: 'Referencias', exact: true }).click();
  await page.getByRole('button', { name: 'Nueva referencia' }).click();
  await page.getByRole('button', { name: 'Continuar' }).click();
  await expect(page.getByText(
    'Seleccione una persona válida antes de continuar.'
  )).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Nueva referencia' })).toBeVisible();
});

test('TC-REF-015 filtra la bandeja y distingue el criterio vacío', async ({ page, request }) => {
  const inexistente = await ConsecutivoLibre(request, IDENTIDAD, BASE, 860, 879);
  await Entrar(page, 'Establecimiento de demostración');
  await page.getByRole('button', { name: 'Referencias', exact: true }).click();
  await page.getByRole('tab', { name: 'Pendientes' }).click();
  await page.getByLabel('Consecutivo').fill(inexistente);
  await expect(page.getByText('No hay referencias para ese criterio.')).toBeVisible();
});

test('TC-REF-019 descarga la plantilla y rechaza un archivo inválido', async ({ page }) => {
  await Entrar(page, 'Establecimiento de demostración');
  await page.getByRole('button', { name: 'Referencias', exact: true }).click();
  await page.getByRole('button', { name: 'Nueva referencia' }).click();
  const descarga = page.waitForResponse((respuesta) => (
    respuesta.url().includes('/api/references/template')
    && respuesta.request().method() === 'GET'
  ));
  await page.getByRole('button', { name: 'Descargar plantilla Excel' }).click();
  const respuesta = await descarga;
  expect(respuesta.status()).toBe(200);
  const tipo = respuesta.headers()['content-type'] || '';
  expect(tipo).toMatch(/sheet|excel|octet|zip|openxml/i);

  await page.locator('#archivo-plantilla').setInputFiles({
    name: 'plantilla-invalida.txt',
    mimeType: 'text/plain',
    buffer: Buffer.from('no es una plantilla')
  });
  await expect(page.getByText(
    'El archivo no es un libro de Excel compatible.'
  )).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Nueva referencia' })).toBeVisible();
});

test('TC-REF-024 niega la bandeja operativa fuera de Establecimiento y Oficina Local', async ({
  page,
  request
}) => {
  await Entrar(page, 'Nivel regional, Región Central Sur');
  await expect(page.getByRole('button', { name: 'Referencias', exact: true })).toHaveCount(0);
  await expect(page.getByRole('button', { name: 'Posibles referencias' })).toHaveCount(0);
  const regional = await request.get(`${API}/api/references`, {
    headers: Encabezado('dev-region-central-sur')
  });
  expect(regional.status()).toBe(403);
  const nacional = await request.get(`${API}/api/posibles-referencias`, {
    headers: Encabezado('dev-nacional')
  });
  expect(nacional.status()).toBe(403);
  const sinCapacidad = await request.get(`${API}/api/references`, {
    headers: Encabezado('dev-sin-capacidades')
  });
  expect(sinCapacidad.status()).toBe(403);
});

test('TC-REF-020 filtra Posibles referencias dentro del ámbito', async ({ page }) => {
  await Entrar(page, 'Establecimiento de demostración');
  await page.getByRole('button', { name: 'Posibles referencias' }).click();
  await page.getByLabel('Nombre o identificación').fill('SYN-INEXISTENTE-QA');
  await page.getByRole('button', { name: 'Aplicar filtros' }).click();
  await expect(page.getByText(
    'No hay posibles referencias para este criterio.'
  )).toBeVisible();
});

test('TC-REF-011 exige un motivo antes de continuar', async ({ page, request }) => {
  const persona = await PersonaDisponible(request, IDENTIDAD);
  const consecutivo = await ConsecutivoLibre(request, IDENTIDAD, BASE, 880, 889);
  await Entrar(page, 'Establecimiento de demostración');
  await page.getByRole('button', { name: 'Referencias', exact: true }).click();
  await page.getByRole('button', { name: 'Nueva referencia' }).click();
  await page.getByLabel('Buscar por identificación o nombre').fill(persona);
  await page.getByRole('button', { name: 'Buscar en el ámbito' }).click();
  await page.getByRole('button', { name: persona }).click();
  await page.getByLabel('Fecha de la referencia').fill('2026-11-18');
  await page.getByLabel('Vía de Atención').selectOption('NO_INMEDIATA');
  await page.getByLabel('Origen').selectOption('VIGILANCIA_TAMIZAJE');
  await page.getByLabel('Consecutivo institucional').fill(consecutivo);
  await page.getByRole('button', { name: 'Continuar' }).click();
  await expect(page.getByRole('heading', { name: 'Motivo' })).toBeVisible();
  await page.getByRole('button', { name: 'Continuar' }).click();
  await expect(page.getByText(
    'Seleccione al menos un motivo del catálogo vigente.'
  )).toBeVisible();
  // CP-02: un motivo no sustituye la documentación del contexto de riesgo.
  await page.getByRole('checkbox', { name: 'Condición de malnutrición' }).check();
  await page.getByRole('button', { name: 'Continuar' }).click();
  await expect(page.getByText(
    'Falta documentar factores de riesgo individuales, factores de riesgo del hogar o familiares, '
    + 'factores de riesgo comunitarios.'
  )).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Motivo' })).toBeVisible();
  // CP-03: el motivo despliega sus condiciones y exige al menos una.
  await expect(page.getByText(
    'Seleccione al menos una condición específica de «Condición de malnutrición».'
  ).first()).toBeVisible();
  const lista = page.locator('details', { has: page.getByText('Condiciones de malnutrición') });
  await lista.getByRole('checkbox', { name: 'Obesidad' }).check();
  await lista.getByRole('checkbox', { name: 'Baja talla', exact: true }).check();
  await expect(lista.getByText('2 seleccionadas')).toBeVisible();
  await lista.locator('summary').click();
  await expect(lista.getByRole('checkbox', { name: 'Obesidad' })).toBeHidden();
  await lista.locator('summary').click();
  await expect(lista.getByRole('checkbox', { name: 'Obesidad' })).toBeChecked();
});

test('TC-REF-026 imprime la referencia sin cambiar su estado', async ({ page, request }) => {
  const lista = await Consultar(request, IDENTIDAD, '/api/references', {
    status: 'PENDIENTE_REVISION',
    pageSize: 1
  });
  expect(lista.status).toBe(200);
  expect(lista.cuerpo.result.total).toBeGreaterThan(0);
  const item = lista.cuerpo.result.items[0];
  await Entrar(page, 'Establecimiento de demostración');
  await page.getByRole('button', { name: 'Referencias', exact: true }).click();
  await page.getByRole('tab', { name: 'Pendientes' }).click();
  await page.getByLabel('Consecutivo').fill(item.consecutive);
  await page.getByRole('row', { name: item.consecutive })
    .getByRole('button', { name: 'Ver referencia' })
    .click();
  const documento = page.waitForResponse((respuesta) => (
    respuesta.url().includes('/document') && respuesta.request().method() === 'GET'
  ));
  await page.getByRole('button', { name: 'Imprimir referencia' }).click();
  const archivo = await documento;
  expect(archivo.status()).toBe(200);
  expect(archivo.url()).toContain('/document');
  const directo = await request.get(archivo.url(), {
    headers: Encabezado(IDENTIDAD)
  });
  expect(directo.status()).toBe(200);
  expect(await directo.text()).toContain(item.consecutive);
  const despues = await Consultar(request, IDENTIDAD, '/api/references', {
    consecutive: item.consecutive,
    status: 'PENDIENTE_REVISION'
  });
  expect(despues.cuerpo.result.total).toBe(1);
});
