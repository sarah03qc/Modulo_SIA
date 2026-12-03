/*
 * Autora y responsable del proyecto: Sarah Priscilla Quesada Chaves.
 * Creación: 2026-11-30.
 * Ayudas compartidas de las pruebas E2E contra la aplicación y la API reales.
 * Solo usa identidades y personas sintéticas de desarrollo.
 */
import fs from 'node:fs';
import { spawnSync } from 'node:child_process';
import { expect } from '@playwright/test';

export const API = 'http://127.0.0.1:4000';
export const MARCA = 'Dato sintético de la prueba de navegador.';

const PERSONAS_HATILLO = [
  'SYN-1100102-01',
  'SYN-1100102-02',
  'SYN-1100102-03',
  'SYN-1100102-04',
  'SYN-1100102-05',
  'SYN-1100102-06',
  'SYN-1100102-07',
  'SYN-1100102-08',
  'SYN-1100102-09',
  'SYN-1100102-10',
  'SYN-1100102-99'
];

export function Encabezado(identidad) {
  return { Authorization: `Bearer ${identidad}` };
}

export async function LeerJson(respuesta) {
  const texto = await respuesta.text();
  return texto ? JSON.parse(texto) : {};
}

export async function Consultar(request, identidad, ruta, parametros = {}) {
  const respuesta = await request.get(`${API}${ruta}`, {
    headers: Encabezado(identidad),
    params: parametros
  });
  return { status: respuesta.status(), cuerpo: await LeerJson(respuesta) };
}

export async function Entrar(page, etiqueta) {
  await page.goto('/');
  await page.getByLabel('Identidad de desarrollo').selectOption({ label: etiqueta });
  await page.getByRole('button', { name: 'Continuar' }).click();
  await expect(page.getByRole('button', { name: 'Inicio' })).toBeVisible();
}

export async function Salir(page) {
  await page.getByRole('button', { name: 'Salir' }).click();
  await expect(page.getByLabel('Identidad de desarrollo')).toBeVisible();
}

export async function PersonaDisponible(request, identidad, candidatos = PERSONAS_HATILLO) {
  for (const persona of candidatos) {
    const ficha = await Consultar(
      request,
      identidad,
      '/api/institutional/persons/search',
      { q: persona }
    );
    if (ficha.status !== 200 || ficha.cuerpo.result?.total !== 1) {
      continue;
    }
    const pendientes = await Consultar(request, identidad, '/api/references', {
      identification: persona,
      status: 'PENDIENTE_REVISION',
      pageSize: 5
    });
    const casos = await Consultar(request, 'dev-oficina-hatillo', '/api/proceso/casos', {
      identificacion: persona,
      estado: 'ACTIVO'
    });
    const sinPendiente = pendientes.cuerpo.result?.total === 0;
    const sinCaso = Array.isArray(casos.cuerpo.items) && casos.cuerpo.items.length === 0;
    if (pendientes.status === 200 && casos.status === 200 && sinPendiente && sinCaso) {
      return persona;
    }
  }
  throw new Error(`No hay persona sintética disponible para ${identidad}.`);
}

export async function ConsecutivoLibre(request, identidad, base, desde, hasta) {
  const lista = await Consultar(request, identidad, '/api/references', {
    consecutive: base,
    pageSize: 50
  });
  if (lista.status !== 200) {
    throw new Error(`No se pudo consultar consecutivos de ${base}: ${lista.status}.`);
  }
  const usados = new Set((lista.cuerpo.result?.items || []).map((item) => item.consecutive));
  for (let numero = desde; numero <= hasta; numero += 1) {
    const candidato = `${base}-REF-${String(numero).padStart(3, '0')}-2026`;
    if (!usados.has(candidato)) {
      return candidato;
    }
  }
  throw new Error(`No queda consecutivo libre para ${base} entre ${desde} y ${hasta}.`);
}

export function GuardarManifiesto(carpeta, consecutivos) {
  fs.mkdirSync(carpeta, { recursive: true });
  const manifiesto = `${carpeta}/manifiesto-prueba.json`;
  fs.writeFileSync(manifiesto, JSON.stringify({
    marca: MARCA,
    consecutivos
  }, null, 2));
  return manifiesto;
}

export function RetirarManifiesto(manifiesto) {
  if (!manifiesto || !fs.existsSync(manifiesto)) {
    return;
  }
  const resultado = spawnSync('node', [
    'scripts/retirar-residuo-referencia-prueba.js',
    manifiesto
  ], { encoding: 'utf8' });
  if (resultado.status !== 0) {
    const detalle = resultado.stderr || resultado.stdout || 'No se retiró la corrida.';
    throw new Error(detalle.trim());
  }
}

export async function EliminarBorradoresDePrueba(request, identidad) {
  const lista = await Consultar(request, identidad, '/api/references/drafts');
  if (lista.status !== 200) {
    return;
  }
  for (const item of lista.cuerpo.items || []) {
    const contenido = item.content || {};
    const texto = JSON.stringify(contenido);
    const consecutivo = String(contenido.consecutive || '');
    const esCorrida = texto.includes(MARCA) || /REF-8[6-8]\d-2026$/.test(consecutivo);
    if (!esCorrida) {
      continue;
    }
    const respuesta = await request.delete(`${API}/api/references/drafts/${item.draftId}`, {
      headers: Encabezado(identidad)
    });
    if (respuesta.status() !== 204 && respuesta.status() !== 404) {
      throw new Error(`No se eliminó el borrador ${item.draftId}: ${respuesta.status()}.`);
    }
  }
}
