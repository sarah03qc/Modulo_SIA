/*
 * Autora y responsable del proyecto: Sarah Priscilla Quesada Chaves.
 * Creación: 2026-11-30.
 * HU-050 y decisión 0004. El informe guardado se vuelve a descargar
 * con el mismo título, análisis y gráficos de la emisión.
 */
import { expect, test } from '@playwright/test';
import { mkdir, readFile } from 'node:fs/promises';
import { API, Encabezado } from '../../soporte/entorno-funcional.mjs';

const ANALISIS = 'Lectura profesional de prueba. No interpreta un caso.';
const IDENTIDAD = 'dev-oficina-hatillo';

test('TC-REP-002 la descarga posterior conserva análisis y gráficos', async ({ page, request }) => {
  const titulo = `Informe historico e2e ${Date.now()}`;
  await page.goto('/');
  await page.getByLabel('Identidad de desarrollo').selectOption(IDENTIDAD);
  await page.getByRole('button', { name: 'Continuar' }).click();
  await page.getByRole('button', { name: 'Reportería' }).click();
  await page.getByRole('button', { name: 'Generar reporte' }).click();
  const dialogo = page.getByRole('dialog', { name: 'Generar reporte' });
  const casillas = dialogo.getByRole('checkbox');
  const total = await casillas.count();
  let marcadas = 0;
  for (let indice = 0; indice < total && marcadas < 5; indice += 1) {
    const casilla = casillas.nth(indice);
    if (await casilla.isEnabled()) {
      await casilla.check();
      marcadas += 1;
    }
  }
  expect(marcadas).toBe(5);
  await dialogo.getByRole('button', { name: 'Siguiente' }).click();
  for (let paso = 0; paso < 5; paso += 1) {
    await dialogo.getByLabel('Análisis').fill(`${ANALISIS} paso ${paso + 1}.`);
    await dialogo.getByRole('button', { name: 'Siguiente' }).click();
  }
  await dialogo.getByLabel('Título').fill(titulo);
  await dialogo.getByRole('button', { name: 'Siguiente' }).click();
  const descarga = page.waitForEvent('download');
  const respuesta = page.waitForResponse((item) => (
    item.url().includes('/informe') && item.request().method() === 'POST'
  ));
  await dialogo.getByRole('button', { name: 'Confirmar y descargar' }).click();
  const emitido = await respuesta;
  expect(emitido.status()).toBe(200);
  const archivo = await descarga;
  await mkdir('.local/informes', { recursive: true });
  await archivo.saveAs('.local/informes/oficina-emision.pdf');
  const original = await readFile('.local/informes/oficina-emision.pdf');
  const informeId = emitido.headers()['x-informe-id'];
  expect(informeId).toMatch(/^[1-9]\d*$/);

  const historico = await request.get(
    `${API}/api/reporteria/oficina/informe/${informeId}`,
    { headers: Encabezado(IDENTIDAD) }
  );
  expect(historico.status()).toBe(200);
  expect(historico.headers()['x-origen-informe']).toBe('INSTANTANEA');
  const posterior = Buffer.from(await historico.body());
  await mkdir('.local/informes', { recursive: true });
  const textoOriginal = original.toString('latin1');
  const textoPosterior = posterior.toString('latin1');
  expect(textoPosterior.startsWith('%PDF-')).toBe(true);
  expect(textoPosterior).toContain(titulo);
  expect(textoPosterior).toContain(`${ANALISIS} paso 1.`);
  expect(textoPosterior).toContain('Direcci\u00f3n Nacional de CEN-CINAI');
  const imagenesOriginales = textoOriginal.split('/Subtype /Image').length - 1;
  const imagenesPosteriores = textoPosterior.split('/Subtype /Image').length - 1;
  expect(imagenesPosteriores).toBe(imagenesOriginales);
  expect(imagenesPosteriores).toBeGreaterThan(1);
});
