import { expect, test } from '@playwright/test';
import { mkdir, readFile, writeFile } from 'node:fs/promises';

const API = 'http://127.0.0.1:4000';
const ANALISIS = 'Lectura profesional de prueba. No interpreta un caso.';

const AMBITOS = [
  {
    identidad: 'dev-establecimiento-unico',
    ambito: 'ESTABLECIMIENTO',
    tituloEsperado: 'Referencias enviadas',
    rutaPropia: '/api/reporteria/establecimiento/informe',
    rutaAjena: '/api/reporteria/oficina/informe'
  },
  {
    identidad: 'dev-oficina-hatillo',
    ambito: 'OFICINA_LOCAL',
    tituloEsperado: 'Casos por establecimiento',
    rutaPropia: '/api/reporteria/oficina/informe',
    rutaAjena: '/api/reporteria/consulta/informe'
  },
  {
    identidad: 'dev-region-central-sur',
    ambito: 'REGION',
    tituloEsperado: 'Casos por Oficina Local',
    rutaPropia: '/api/reporteria/consulta/informe',
    rutaAjena: '/api/reporteria/establecimiento/informe'
  },
  {
    identidad: 'dev-nacional',
    ambito: 'NACIONAL',
    tituloEsperado: 'Casos por región',
    rutaPropia: '/api/reporteria/consulta/informe',
    rutaAjena: '/api/reporteria/oficina/informe'
  }
];

test.describe.configure({ mode: 'serial' });

test('genera, guarda y reintenta el informe en los cuatro ámbitos', async ({ page, request }) => {
  const emitidos = [];
  for (const ambito of AMBITOS) {
    const emitido = await GenerarDesdePantalla(page, ambito);
    emitidos.push(emitido);
    const reintento = await request.post(emitido.url, {
      headers: {
        Authorization: `Bearer ${ambito.identidad}`,
        'Content-Type': 'application/json'
      },
      data: emitido.cuerpo
    });
    expect(reintento.status(), ambito.ambito).toBe(200);
    expect(reintento.headers()['x-informe-id']).toBe(emitido.informeId);
    expect(reintento.headers()['x-origen-informe']).toBe('INSTANTANEA');
    const ajeno = await request.post(`${API}${ambito.rutaAjena}?anio=2026`, {
      headers: {
        Authorization: `Bearer ${ambito.identidad}`,
        'Content-Type': 'application/json'
      },
      data: emitido.cuerpo
    });
    expect(ajeno.status(), `${ambito.ambito} ruta ajena`).toBe(403);
  }

  const oficina = emitidos.find((item) => item.ambito === 'OFICINA_LOCAL');
  const historico = await request.get(
    `${API}/api/reporteria/oficina/informe/${oficina.informeId}`,
    { headers: { Authorization: 'Bearer dev-oficina-hatillo' } }
  );
  expect(historico.status()).toBe(200);
  expect(await historico.text()).toContain(oficina.titulo);
  const nacional = await request.get(
    `${API}/api/reporteria/oficina/informe/${oficina.informeId}`,
    { headers: { Authorization: 'Bearer dev-nacional' } }
  );
  expect(nacional.status()).toBe(403);

  await mkdir('.local/informes', { recursive: true });
  await writeFile(
    '.local/informes/e2e-resultado.json',
    JSON.stringify(emitidos, null, 2)
  );
});

async function GenerarDesdePantalla(page, ambito) {
  const titulo = `Informe e2e ${ambito.ambito} 2026-11-20`;
  await page.goto('/');
  await expect(page.getByLabel('Identidad de desarrollo')).toBeVisible();
  await page.getByLabel('Identidad de desarrollo').selectOption(ambito.identidad);
  await page.getByRole('button', { name: 'Continuar' }).click();
  await page.getByRole('button', { name: 'Reportería' }).click();
  const generar = page.getByRole('button', { name: 'Generar reporte' });
  await expect(generar).toBeEnabled();
  await generar.click();
  const dialogo = page.getByRole('dialog', { name: 'Generar reporte' });
  await expect(dialogo).toBeVisible();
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
    await dialogo.getByLabel('Análisis').fill(`${ANALISIS} ${ambito.ambito} ${paso + 1}.`);
    await dialogo.getByRole('button', { name: 'Siguiente' }).click();
  }
  await dialogo.getByLabel('Título').fill(titulo);
  await dialogo.getByRole('button', { name: 'Siguiente' }).click();
  const descarga = page.waitForEvent('download');
  const respuesta = page.waitForResponse((item) => (
    item.url().includes('/informe') && item.request().method() === 'POST'
  ));
  await dialogo.getByRole('button', { name: 'Confirmar y descargar' }).click();
  const archivo = await respuesta;
  expect(archivo.status(), ambito.ambito).toBe(200);
  const descargado = await descarga;
  await mkdir('.local/informes', { recursive: true });
  const destino = `.local/informes/${ambito.ambito}.pdf`;
  await descargado.saveAs(destino);
  const pdf = await readFile(destino);
  expect(pdf.subarray(0, 5).toString()).toBe('%PDF-');
  const texto = pdf.toString('latin1');
  expect(texto).toContain(titulo);
  expect(texto).toContain(ambito.tituloEsperado);
  expect(texto).toContain(ambito.ambito);
  expect(texto).not.toContain('Formato provisional');
  expect(texto).toContain('Direcci\u00f3n Nacional de CEN-CINAI');
  const informeId = archivo.headers()['x-informe-id'];
  expect(informeId).toMatch(/^[1-9]\d*$/);
  expect(archivo.headers()['x-persistencia-informe']).toBe('REGISTRADO');
  await expect(dialogo.getByRole('status')).toContainText(informeId);
  return {
    ambito: ambito.ambito,
    identidad: ambito.identidad,
    titulo,
    informeId,
    url: archivo.url(),
    cuerpo: archivo.request().postData()
  };
}
