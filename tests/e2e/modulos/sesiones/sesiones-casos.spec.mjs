/*
 * Autora y responsable del proyecto: Sarah Priscilla Quesada Chaves.
 * Creación: 2026-11-30.
 * Sesiones: validación de captura y permiso de creación.
 * HU-019, CU-07, RF-038, RF-039.
 */
import { expect, test } from '@playwright/test';
import { API, Consultar, Encabezado, Entrar } from '../../soporte/entorno-funcional.mjs';

test('TC-SES-003 no guarda una sesión sin fecha', async ({ page, request }) => {
  const antes = await Consultar(request, 'dev-oficina-hatillo', '/api/proceso/sesiones');
  expect(antes.status).toBe(200);
  const totalAntes = (antes.cuerpo.items || []).length;
  await Entrar(page, 'Oficina Local de demostración');
  await page.getByRole('button', { name: 'Sesiones' }).click();
  await page.getByRole('button', { name: 'Nueva sesión' }).click();
  await page.getByRole('button', { name: 'Guardar sesión' }).click();
  const mensaje = await page.locator('#fecha-sesion').evaluate(
    (campo) => campo.validationMessage
  );
  expect(mensaje.length).toBeGreaterThan(0);
  await expect(page.getByRole('heading', { name: 'Nueva sesión' })).toBeVisible();
  await expect(page.getByText('Sesión registrada.')).toHaveCount(0);
  const despues = await Consultar(request, 'dev-oficina-hatillo', '/api/proceso/sesiones');
  expect((despues.cuerpo.items || []).length).toBe(totalAntes);
});

test('TC-SES-004 el establecimiento no crea sesiones', async ({ page, request }) => {
  await Entrar(page, 'Establecimiento de demostración');
  await expect(page.getByRole('button', { name: 'Sesiones' })).toHaveCount(0);
  const respuesta = await request.post(`${API}/api/proceso/sesiones`, {
    headers: {
      ...Encabezado('dev-establecimiento-unico'),
      'Content-Type': 'application/json'
    },
    data: {
      fecha: '2026-11-18',
      horaInicio: '08:00',
      horaFin: '09:00',
      lugar: 'Sala sintética',
      disciplinas: [1]
    }
  });
  expect(respuesta.status()).toBe(403);
});
