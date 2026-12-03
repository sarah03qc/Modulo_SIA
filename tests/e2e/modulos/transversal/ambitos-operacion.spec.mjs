/*
 * Autora y responsable del proyecto: Sarah Priscilla Quesada Chaves.
 * Creación: 2026-11-30.
 * Permisos de gestión en casos, programación y atenciones.
 * HU-033, HU-044, HU-045, RF-081. Regional consulta y no gestiona.
 */
import { expect, test } from '@playwright/test';
import { API, Encabezado, Entrar } from '../../soporte/entorno-funcional.mjs';

test('TC-CAS-003 Regional consulta casos y no cierra ni traslada', async ({ page, request }) => {
  await Entrar(page, 'Nivel regional, Región Central Sur');
  await page.getByRole('button', { name: 'Casos' }).click();
  await expect(page.getByRole('heading', {
    name: 'Casos de Atención Interdisciplinaria'
  })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Cerrar caso' })).toHaveCount(0);
  await expect(page.getByRole('button', { name: 'Trasladar caso' })).toHaveCount(0);
  const cierre = await request.post(`${API}/api/ciclo/cierres`, {
    headers: {
      ...Encabezado('dev-region-central-sur'),
      'Content-Type': 'application/json'
    },
    data: { motivo: 'ALTA', observaciones: 'No debe aplicarse.' }
  });
  expect(cierre.status()).toBe(403);
});

test('TC-PRG-002 Regional consulta programación y no crea actividades', async ({ page, request }) => {
  await Entrar(page, 'Nivel regional, Región Central Sur');
  await page.getByRole('button', { name: 'Programación' }).click();
  await expect(page.getByRole('heading', { name: 'Programación' })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Nueva actividad' })).toHaveCount(0);
  const alta = await request.post(`${API}/api/programacion/actividades`, {
    headers: {
      ...Encabezado('dev-region-central-sur'),
      'Content-Type': 'application/json'
    },
    data: { titulo: 'No debe crearse.' }
  });
  expect(alta.status()).toBe(403);
});

test('TC-ATE-002 el establecimiento no registra atenciones', async ({ page, request }) => {
  await Entrar(page, 'Establecimiento de demostración');
  await expect(page.getByRole('button', { name: 'Atenciones' })).toHaveCount(0);
  const respuesta = await request.post(`${API}/api/atenciones/individuales`, {
    headers: {
      ...Encabezado('dev-establecimiento-unico'),
      'Content-Type': 'application/json'
    },
    data: { casoId: 1 }
  });
  expect(respuesta.status()).toBe(403);
});
