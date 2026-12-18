/*
 * Autora y responsable del proyecto: Sarah Priscilla Quesada Chaves.
 * Creación: 2026-11-26.
 * Recorre en el navegador un expediente sintético y lo contrasta con SQL.
 * Usa la aplicación de http://127.0.0.1:5174 y la API real de desarrollo.
 * Modificación: 2026-12-18. CP-05: la atención individual se registra con dos disciplinas
 * y se contrasta en ate_individual_disciplina.
 */
import { spawnSync } from 'node:child_process';
import fs from 'node:fs';
import { expect, test } from '@playwright/test';

const API = 'http://127.0.0.1:4000';
const CARPETA = '.local/expediente-critico';
const MANIFIESTO = `${CARPETA}/manifiesto-prueba.json`;
const MARCA = 'Dato sintético de la prueba de navegador.';
const HATILLO = [
  'SYN-1100102-01',
  'SYN-1100102-02',
  'SYN-1100102-03',
  'SYN-1100102-04',
  'SYN-1100102-06',
  'SYN-1100102-07',
  'SYN-1100102-09',
  'SYN-1100102-10',
  'SYN-1100102-05',
  'SYN-1100102-08'
];
const ACCIONES = 'Acompanamiento visible del expediente sintetico.';
const TEMA = 'Taller visible del expediente sintetico';

function FechaOperativa() {
  return new Intl.DateTimeFormat('en-CA', {
    timeZone: 'America/Costa_Rica'
  }).format(new Date());
}

function FechaSiguiente(fecha) {
  const partes = fecha.split('-').map((parte) => Number(parte));
  const siguiente = new Date(Date.UTC(partes[0], partes[1] - 1, partes[2] + 1));
  return siguiente.toISOString().slice(0, 10);
}

function PresentarFecha(fecha) {
  return `${fecha.slice(8, 10)}/${fecha.slice(5, 7)}/${fecha.slice(0, 4)}`;
}

function Encabezado(identidad) {
  return { Authorization: `Bearer ${identidad}` };
}

async function LeerJson(respuesta) {
  const texto = await respuesta.text();
  return texto ? JSON.parse(texto) : {};
}

async function Consultar(request, ruta, parametros = {}, identidad = 'dev-oficina-hatillo') {
  const respuesta = await request.get(`${API}${ruta}`, {
    headers: Encabezado(identidad),
    params: parametros
  });
  return { status: respuesta.status(), cuerpo: await LeerJson(respuesta) };
}

async function CambiarIdentidad(page, etiqueta) {
  await page.getByRole('button', { name: 'Salir' }).click();
  await page.getByLabel('Identidad de desarrollo').selectOption({ label: etiqueta });
  await page.getByRole('button', { name: 'Continuar' }).click();
}

function EjecutarSql(contenido, archivo) {
  const temporal = `${CARPETA}/${archivo}`;
  fs.writeFileSync(temporal, contenido, 'utf8');
  const copia = spawnSync('docker', [
    'cp',
    temporal,
    `sidinacc-local-sql:/tmp/${archivo}`
  ], { encoding: 'utf8' });
  if (copia.status !== 0) {
    throw new Error(copia.stderr || 'No se pudo copiar la consulta.');
  }
  const resultado = spawnSync('docker', [
    'exec',
    'sidinacc-local-sql',
    'bash',
    '-lc',
    'SQLCMD=/opt/mssql-tools18/bin/sqlcmd; '
      + '"$SQLCMD" -S localhost -U sa -P "$MSSQL_SA_PASSWORD" -C -b -I '
      + `-d SIA_CENCINAI -i /tmp/${archivo} -W -w 8000 -h-1`
  ], { encoding: 'utf8' });
  if (resultado.status !== 0) {
    throw new Error((resultado.stderr || resultado.stdout || 'SQL falló.').trim());
  }
  return resultado.stdout;
}

function ConsecutivoLibre() {
  const salida = EjecutarSql(`
SET NOCOUNT ON;
SELECT consecutivo
FROM dbo.ref_referencia
WHERE consecutivo LIKE N'DNCC-DRCS-OL101-1100102-REF-99%-2026';
`, 'consecutivos-ocupados.sql');
  const usados = new Set(salida.split(/\s+/).filter(Boolean));
  for (let numero = 990; numero <= 999; numero += 1) {
    const candidato = `DNCC-DRCS-OL101-1100102-REF-${numero}-2026`;
    if (!usados.has(candidato)) {
      return candidato;
    }
  }
  throw new Error('No queda consecutivo libre en el rango 990.');
}

function ContarCaso(casoId) {
  const id = Number(casoId);
  if (!Number.isInteger(id) || id <= 0) {
    throw new Error('El caso para contrastar no es válido.');
  }
  const salida = EjecutarSql(`
SET NOCOUNT ON;
SELECT CONCAT(
  (SELECT estado FROM dbo.caso_ai WHERE caso_id = ${id}), '|',
  (SELECT COUNT(*) FROM dbo.ses_valoracion WHERE caso_id = ${id}), '|',
  (SELECT COUNT(*) FROM dbo.caso_plan WHERE caso_id = ${id}), '|',
  (SELECT COUNT(*) FROM dbo.ate_individual WHERE caso_id = ${id}), '|',
  (SELECT COUNT(*) FROM dbo.ate_individual_disciplina AS disciplina
    INNER JOIN dbo.ate_individual AS atencion
      ON atencion.atencion_individual_id = disciplina.atencion_individual_id
    WHERE atencion.caso_id = ${id}), '|',
  (SELECT COUNT(*) FROM dbo.ate_grupal_participante WHERE caso_id = ${id}), '|',
  (SELECT COUNT(*) FROM dbo.doc_documento WHERE caso_id = ${id}), '|',
  (SELECT COUNT(*) FROM dbo.doc_coordinacion WHERE caso_id = ${id}), '|',
  (SELECT COUNT(*) FROM dbo.caso_cierre WHERE caso_id = ${id}), '|',
  (SELECT COUNT(*) FROM dbo.prog_cambio AS cambio
    INNER JOIN dbo.prog_persona AS persona
      ON persona.actividad_id = cambio.actividad_id
    WHERE persona.caso_id = ${id}
      AND cambio.estado_nuevo = N'REPROGRAMADA'), '|',
  (SELECT COUNT(*) FROM dbo.prog_actividad AS actividad
    INNER JOIN dbo.prog_persona AS persona
      ON persona.actividad_id = actividad.actividad_id
    WHERE persona.caso_id = ${id} AND actividad.estado = N'CANCELADA'), '|',
  (SELECT COUNT(*) FROM dbo.prog_cambio AS cambio
    INNER JOIN dbo.prog_persona AS persona
      ON persona.actividad_id = cambio.actividad_id
    WHERE persona.caso_id = ${id})
);
`, 'conteo-expediente.sql');
  const linea = salida.split(/\r?\n/).map((item) => item.trim()).find(Boolean);
  const partes = (linea || '').split('|');
  return {
    estado: partes[0],
    valoraciones: Number(partes[1]),
    planes: Number(partes[2]),
    individuales: Number(partes[3]),
    disciplinasIndividuales: Number(partes[4]),
    grupales: Number(partes[5]),
    documentos: Number(partes[6]),
    coordinaciones: Number(partes[7]),
    cierres: Number(partes[8]),
    reprogramadas: Number(partes[9]),
    canceladas: Number(partes[10]),
    cambios: Number(partes[11])
  };
}

function LeerInstantanea(casoId) {
  const id = Number(casoId);
  const salida = EjecutarSql(`
SET NOCOUNT ON;
SELECT TOP (1) CONCAT(
  reporte_id, N'|',
  CONVERT(varchar(64), HASHBYTES('SHA2_256', instantanea_json), 2), N'|',
  CASE
    WHEN instantanea_json LIKE N'%Consulta visible del expediente sintetico.%'
      THEN 1 ELSE 0
  END
)
FROM dbo.doc_reporte_caso
WHERE caso_id = ${id}
ORDER BY reporte_id DESC;
`, 'instantanea-reporte.sql');
  const linea = salida.split(/\r?\n/).map((item) => item.trim()).find(Boolean) || '';
  const partes = linea.split('|');
  return {
    reporteId: Number(partes[0]),
    hash: partes[1] || '',
    incluyeCoordinacion: partes[2] === '1'
  };
}

async function PersonaDisponible(request) {
  for (const persona of HATILLO) {
    const ficha = await Consultar(request, '/api/institutional/persons/search', {
      q: persona
    });
    if (ficha.status !== 200 || ficha.cuerpo.result?.total !== 1) {
      continue;
    }
    const pendientes = await Consultar(request, '/api/references', {
      identification: persona,
      status: 'PENDIENTE_REVISION',
      pageSize: 5
    });
    const casos = await Consultar(request, '/api/proceso/casos', {
      identificacion: persona,
      estado: 'ACTIVO'
    });
    const sinPendiente = pendientes.cuerpo.result?.total === 0;
    const sinCaso = Array.isArray(casos.cuerpo.items) && casos.cuerpo.items.length === 0;
    if (pendientes.status === 200 && casos.status === 200 && sinPendiente && sinCaso) {
      return persona;
    }
  }
  throw new Error('No hay persona sintética libre para el expediente.');
}

async function Entrar(page) {
  await page.goto('/');
  await page.getByLabel('Identidad de desarrollo').selectOption({
    label: 'Oficina Local de demostración'
  });
  await page.getByRole('button', { name: 'Continuar' }).click();
  await expect(page.getByRole('button', { name: 'Casos', exact: true })).toBeVisible();
}

async function EnviarReferencia(page, persona, consecutivo) {
  await page.getByRole('button', { name: 'Salir' }).click();
  await page.getByLabel('Identidad de desarrollo').selectOption({
    label: 'Establecimiento de demostración'
  });
  await page.getByRole('button', { name: 'Continuar' }).click();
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
  await page.getByRole('checkbox', { name: 'Confirmo el envío de esta referencia.' }).check();
  const validacion = page.waitForResponse((respuesta) => (
    respuesta.url().includes('/api/references/validation')
    && respuesta.request().method() === 'POST'
  ));
  await page.getByRole('button', { name: 'Validar consecutivo y datos' }).click();
  const cuerpoValidacion = await (await validacion).json();
  expect(cuerpoValidacion.valid, JSON.stringify({
    valid: cuerpoValidacion.valid,
    message: cuerpoValidacion.message,
    activeCaseBlocked: cuerpoValidacion.activeCaseBlocked
  })).toBe(true);
  const enviar = page.getByRole('button', { name: 'Confirmar y enviar referencia' });
  await expect(enviar).toBeEnabled();
  await enviar.click();
  await expect(page.getByText('Referencia enviada.')).toBeVisible();
}

async function MarcarNinguno(page) {
  const categorias = page.locator('details.categoria');
  const cantidad = await categorias.count();
  expect(cantidad).toBeGreaterThanOrEqual(9);
  for (let indice = 0; indice < cantidad; indice += 1) {
    const bloque = categorias.nth(indice);
    await bloque.locator('summary').click();
    await bloque.getByRole('checkbox', { name: 'Ninguno' }).check();
  }
}

async function AbrirCaso(page, persona, consecutivo) {
  await page.getByRole('button', { name: 'Salir' }).click();
  await Entrar(page);
  await page.getByRole('button', { name: 'Referencias', exact: true }).click();
  await page.getByRole('tab', { name: 'Pendientes' }).click();
  await page.getByLabel('Consecutivo').fill(consecutivo);
  await page.getByRole('row', { name: consecutivo })
    .getByRole('button', { name: 'Ver referencia' })
    .click();
  await page.getByRole('button', { name: 'Llevar a una sesión' }).click();
  await page.getByRole('button', { name: 'Nueva sesión' }).click();
  await page.getByLabel('Fecha', { exact: true }).fill('2026-11-18');
  await page.getByLabel('Hora de inicio').fill('08:00');
  await page.getByLabel('Hora de finalización').fill('09:00');
  const numero = consecutivo.match(/REF-(\d{3})-/)[1];
  const lugar = `Sala expediente REF-${numero}-2026`;
  await page.getByLabel('Lugar').fill(lugar);
  await page.getByRole('checkbox', { name: 'Nutrición' }).check();
  await page.getByRole('button', { name: 'Guardar sesión' }).click();
  await expect(page.getByText('Sesión registrada.')).toBeVisible();
  let sesionEncontrada = false;
  for (let pagina = 0; pagina < 12 && !sesionEncontrada; pagina += 1) {
    const fila = page.getByRole('row', { name: lugar });
    if (await fila.count()) {
      await fila.first().getByRole('button', { name: 'Ver sesión' }).click();
      sesionEncontrada = true;
    } else {
      const siguiente = page.getByRole('button', { name: 'Página siguiente' });
      await expect(siguiente).toBeEnabled();
      await siguiente.click();
    }
  }
  if (!sesionEncontrada) {
    throw new Error(`No apareció la sesión ${lugar}.`);
  }
  await page.getByRole('button', { name: 'Asociar a la sesión' }).click();
  await expect(page.getByText('Situación asociada.')).toBeVisible();
  await MarcarNinguno(page);
  await page.getByLabel('Nivel de riesgo').selectOption('BAJO');
  await page.getByLabel('Nivel de protección').selectOption('MODERADA');
  await page.getByRole('button', { name: 'Registrar valoración' }).click();
  await expect(page.getByText('Valoración registrada.')).toBeVisible();
  await page.getByRole('button', { name: 'Registrar decisión' }).click();
  await page.getByLabel('Propósitos, uno por línea').fill(
    'Acompañar el hallazgo sintético de malnutrición.'
  );
  await page.getByRole('group', { name: 'Estrategias' })
    .getByRole('checkbox', { name: 'Consejería' })
    .check();
  await page.getByRole('group', { name: 'Disciplinas del abordaje' })
    .getByRole('checkbox', { name: 'Nutrición' })
    .check();
  await page.getByLabel('Frecuencia planificada').selectOption({ index: 1 });
  await page.getByRole('checkbox', {
    name: 'Confirmo la apertura del caso de Atención Interdisciplinaria.'
  }).check();
  await page.getByRole('button', { name: 'Abrir caso' }).click();
  const aviso = page.getByText(/Caso \d+ abierto/);
  await expect(aviso).toBeVisible();
  const texto = await aviso.textContent();
  const casoId = Number((texto || '').match(/Caso (\d+)/)[1]);
  await page.getByRole('button', { name: 'Casos', exact: true }).click();
  await page.locator('#caso-identificacion').fill(persona);
  await page.getByLabel('Estado del caso').selectOption('ACTIVO');
  await page.getByRole('button', { name: 'Aplicar filtros' }).click();
  await expect(page.getByRole('row', { name: persona })).toHaveCount(1);
  return casoId;
}

async function AbrirExpediente(page, persona) {
  await page.getByRole('button', { name: 'Casos', exact: true }).click();
  await page.locator('#caso-identificacion').fill(persona);
  await page.getByLabel('Estado del caso').selectOption('');
  await page.getByRole('button', { name: 'Aplicar filtros' }).click();
  await page.getByRole('row', { name: persona })
    .getByRole('button', { name: 'Ver expediente' })
    .click();
  await expect(page.getByRole('heading', { name: persona }).or(
    page.getByText(persona)
  ).first()).toBeVisible();
}

function RetirarSesionSuelta(lugar) {
  if (!lugar || !/^Sala expediente (REF-[0-9]{3}-2026|90-2026)$/.test(lugar)) {
    return;
  }
  EjecutarSql(`
SET NOCOUNT ON;
DECLARE @lugar nvarchar(200) = N'${lugar}';
DELETE disciplina
FROM dbo.ses_disciplina AS disciplina
INNER JOIN dbo.ses_sesion AS sesion ON sesion.sesion_id = disciplina.sesion_id
WHERE sesion.lugar = @lugar
  AND NOT EXISTS (
    SELECT 1 FROM dbo.ses_situacion AS situacion
    WHERE situacion.sesion_id = sesion.sesion_id
  )
  AND NOT EXISTS (
    SELECT 1 FROM dbo.ses_resolucion AS resolucion
    WHERE resolucion.sesion_id = sesion.sesion_id
  );
DELETE sesion
FROM dbo.ses_sesion AS sesion
WHERE sesion.lugar = @lugar
  AND NOT EXISTS (
    SELECT 1 FROM dbo.ses_situacion AS situacion
    WHERE situacion.sesion_id = sesion.sesion_id
  )
  AND NOT EXISTS (
    SELECT 1 FROM dbo.ses_resolucion AS resolucion
    WHERE resolucion.sesion_id = sesion.sesion_id
  );
`, 'sesion-suelta.sql');
}

function RetirarCorrida() {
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

test('recorre el expediente y lo contrasta con SQL', async ({ page }) => {
  test.setTimeout(360000);
  fs.mkdirSync(CARPETA, { recursive: true });
  RetirarCorrida();
  RetirarSesionSuelta('Sala expediente 90-2026');
  const persona = await PersonaDisponible(page.request);
  const consecutivo = ConsecutivoLibre();
  const hoy = FechaOperativa();
  const manana = FechaSiguiente(hoy);
  fs.writeFileSync(MANIFIESTO, JSON.stringify({
    marca: MARCA,
    consecutivos: [consecutivo]
  }, null, 2));
  const tituloReprogramar = `Actividad visible ${consecutivo.slice(-7)}`;
  const tituloCancelar = `Actividad cancelable ${consecutivo.slice(-7)}`;
  let casoId = 0;
  let falloPrueba = null;
  page.setDefaultTimeout(20000);
  try {
    await Entrar(page);
    await EnviarReferencia(page, persona, consecutivo);
    casoId = await AbrirCaso(page, persona, consecutivo);
    await page.getByRole('row', { name: persona })
      .getByRole('button', { name: 'Ver expediente' })
      .click();
    await page.getByRole('tab', { name: 'Valoración' }).click();
    await expect(page.getByText('(vigente)')).toBeVisible();
    await page.getByRole('tab', { name: 'Plan de atención' }).click();
    await expect(page.getByText(
      'Acompañar el hallazgo sintético de malnutrición.'
    )).toBeVisible();

    await page.getByRole('button', { name: 'Salir' }).click();
    await page.getByLabel('Identidad de desarrollo').selectOption({
      label: 'Oficina Local 504'
    });
    await page.getByRole('button', { name: 'Continuar' }).click();
    await page.getByRole('button', { name: 'Casos', exact: true }).click();
    await page.locator('#caso-identificacion').fill(persona);
    await page.getByRole('button', { name: 'Aplicar filtros' }).click();
    await expect(page.getByText(
      'No hay casos que coincidan con el criterio.'
    )).toBeVisible();
    const ajena = await page.request.get(
      `${API}/api/ciclo/casos/${casoId}/exportacion`,
      { headers: Encabezado('dev-oficina-504') }
    );
    expect(ajena.status()).toBeGreaterThanOrEqual(400);

    await page.getByRole('button', { name: 'Salir' }).click();
    await Entrar(page);
    await page.getByRole('button', { name: 'Atenciones' }).click();
    const registroIndividual = page.locator('#panel-atencion-individual')
      .getByRole('button', { name: 'Registrar atención individual' });
    await page.locator('h2').getByRole('button', { name: 'Registrar atención individual' })
      .click();
    await expect(registroIndividual).toBeDisabled();
    await expect(page.getByText(
      'Seleccione un caso activo con «Buscar caso activo» para habilitar el registro.'
    )).toBeVisible();
    await page.getByRole('button', { name: 'Buscar caso activo' }).click();
    await page.getByLabel('Buscar por').selectOption('identificacion');
    await page.getByLabel('Identificación de la persona').fill(persona);
    await page.getByRole('button', { name: 'Buscar', exact: true }).click();
    await page.getByRole('button', { name: new RegExp(`Seleccionar caso:`) }).click();
    await page.getByLabel('Fecha real de atención').fill(hoy);
    // CP-05: una sola atención con dos disciplinas.
    const disciplinasIndividual = page.locator('#panel-atencion-individual')
      .getByRole('group', { name: /Disciplinas participantes/ });
    await disciplinasIndividual.getByRole('checkbox', { name: 'Nutrición' }).check();
    await disciplinasIndividual.getByRole('checkbox', { name: 'Psicología' }).check();
    await expect(disciplinasIndividual).toContainText('2 seleccionadas');
    await page.locator('#estrategia-atencion').selectOption({ index: 1 });
    await page.getByLabel('Acciones realizadas').fill(ACCIONES);
    await page.locator('#recomendaciones-atencion').fill('Volver a observar el hallazgo.');
    await page.locator('#panel-atencion-individual')
      .getByRole('button', { name: 'Registrar atención individual' })
      .click();
    await expect(page.getByText('La atención individual quedó registrada.')).toBeVisible();

    await page.locator('h2').getByRole('button', { name: 'Registrar atención grupal' })
      .click();
    await page.getByLabel('Fecha real de la actividad').fill(hoy);
    await page.locator('#tipo-grupal').selectOption({ index: 1 });
    await page.getByLabel('Tema u objetivo').fill(TEMA);
    await page.locator('#lugar-grupal').fill('Sala sintetica');
    await page.locator('#panel-atencion-grupal').getByRole('checkbox', { name: 'Nutrición' })
      .check();
    await page.locator('#acciones-grupal').fill('Conversacion guiada del expediente.');
    await page.locator('#recomendaciones-grupal').fill('Continuar el acompanamiento.');
    await page.getByRole('button', { name: 'Agregar participante' }).click();
    await page.getByLabel('Buscar por').selectOption('identificacion');
    await page.getByLabel('Identificación de la persona').fill(persona);
    await page.getByRole('button', { name: 'Buscar', exact: true }).click();
    await page.getByRole('button', { name: /^Agregar:/ }).click();
    await expect(page.getByRole('list', { name: 'Participantes de la actividad' }))
      .toContainText('Presente');
    await page.getByRole('button', { name: 'Agregar participante' }).click();
    await page.getByLabel('Buscar por').selectOption('identificacion');
    await page.getByLabel('Identificación de la persona').fill(persona);
    await page.getByRole('button', { name: 'Buscar', exact: true }).click();
    await expect(page.getByText(
      'No se encontraron personas con un caso activo de '
      + 'Atención Interdisciplinaria que coincidan con los criterios de búsqueda'
    )).toBeVisible();
    await page.getByRole('dialog').getByRole('button', { name: 'Cancelar' }).click();
    await page.getByRole('button', { name: 'Registrar actividad grupal' }).click();
    await expect(page.getByText(/actividad grupal quedó registrada/)).toBeVisible();

    await AbrirExpediente(page, persona);
    await page.getByRole('tab', { name: 'Atenciones y seguimiento' }).click();
    await expect(page.getByText(ACCIONES)).toBeVisible();
    await expect(page.locator('li').filter({ hasText: ACCIONES }))
      .toContainText('Nutrición, Psicología.');
    const enSql = ContarCaso(casoId);
    expect(enSql.individuales).toBe(1);
    expect(enSql.disciplinasIndividuales).toBe(2);
    await page.getByRole('tab', { name: 'Documentos' }).click();
    await page.getByRole('button', { name: 'Agregar documento' }).click();
    await page.getByRole('button', { name: 'Cargar documento' }).click();
    await expect(page.getByText('Seleccione un archivo.')).toBeVisible();
    const rutaPdf = `${CARPETA}/nota-expediente.pdf`;
    fs.writeFileSync(rutaPdf, '%PDF-1.4 expediente visible');
    await page.locator('#archivo-documento').setInputFiles(rutaPdf);
    await page.getByRole('button', { name: 'Cargar documento' }).click();
    await expect(page.getByText('Documento asociado al caso.')).toBeVisible();
    await expect(page.getByText('nota-expediente.pdf')).toBeVisible();
    const descarga = page.waitForResponse((respuesta) => (
      respuesta.url().includes(`/api/ciclo/casos/${casoId}/documentos/`)
      && respuesta.request().method() === 'GET'
    ));
    await page.getByRole('button', { name: 'Abrir documento' }).click();
    const respuestaDescarga = await descarga;
    expect(respuestaDescarga.status()).toBe(200);
    let bytes = await respuestaDescarga.body();
    if (bytes.length === 0) {
      const repetida = await page.request.get(respuestaDescarga.url(), {
        headers: Encabezado('dev-oficina-hatillo')
      });
      bytes = await repetida.body();
    }
    expect(bytes.slice(0, 8).toString()).toBe('%PDF-1.4');
    const exportacion = page.waitForResponse((respuesta) => (
      respuesta.url().includes(`/api/ciclo/casos/${casoId}/exportacion`)
    ));
    await page.getByRole('button', { name: 'Exportar expediente' }).click();
    const respuestaExportacion = await exportacion;
    expect(respuestaExportacion.status()).toBe(200);
    let pdf = await respuestaExportacion.body();
    if (pdf.length === 0) {
      const repetida = await page.request.get(respuestaExportacion.url(), {
        headers: Encabezado('dev-oficina-hatillo')
      });
      pdf = await repetida.body();
    }
    expect(pdf.slice(0, 5).toString()).toBe('%PDF-');
    expect(pdf.toString('latin1')).not.toContain('Formato provisional');
    expect(pdf.toString('latin1')).toContain('Direcci\u00f3n Nacional de CEN-CINAI');
    await expect(page.getByRole('tab', { name: 'Reportes' })).toHaveCount(0);

    const proposito = `Informe visible ${consecutivo.slice(-7)}`;
    const altaReporte = await page.request.post(`${API}/api/ciclo/reportes`, {
      headers: {
        ...Encabezado('dev-oficina-hatillo'),
        'Content-Type': 'application/json'
      },
      data: {
        casoId,
        tipoProposito: proposito,
        motivo: 'Motivo visible del reporte sintetico.',
        claveOperacion: `rep-${casoId}-${Date.now()}`
      }
    });
    expect(altaReporte.status()).toBe(201);
    const instantaneaInicial = LeerInstantanea(casoId);
    expect(instantaneaInicial.reporteId).toBeGreaterThan(0);
    expect(instantaneaInicial.hash).toHaveLength(64);
    expect(instantaneaInicial.incluyeCoordinacion).toBe(false);

    await page.locator('#pestana-expediente-coordinaciones').click();
    const panelCiclo = page.locator('.ciclo-caso');
    await expect(panelCiclo).toBeVisible();
    const abrirCoordinacion = panelCiclo.getByRole('button', {
      name: 'Registrar coordinación interinstitucional'
    });
    if (await abrirCoordinacion.count() === 0) {
      throw new Error(await panelCiclo.innerText());
    }
    await abrirCoordinacion.click();
    await page.locator('#coordinacion-institucion').selectOption({ index: 1 });
    await page.locator('#coordinacion-modalidad').selectOption({ index: 1 });
    await page.getByLabel('Fecha', { exact: true }).fill(hoy);
    await page.locator('#coordinacion-motivo').fill(
      'Consulta visible del expediente sintetico.'
    );
    await page.locator('#coordinacion-estado').selectOption({ index: 1 });
    await page.getByRole('button', { name: 'Registrar coordinación interinstitucional' }).click();
    await expect(page.getByText('La operación quedó registrada.')).toBeVisible();
    await expect(page.getByText('Consulta visible del expediente sintetico.')).toBeVisible();
    const instantaneaPosterior = LeerInstantanea(casoId);
    expect(instantaneaPosterior.hash).toBe(instantaneaInicial.hash);
    expect(instantaneaPosterior.incluyeCoordinacion).toBe(false);
    const documento = await page.request.get(
      `${API}/api/ciclo/reportes/${instantaneaInicial.reporteId}/documento`,
      { headers: Encabezado('dev-oficina-hatillo') }
    );
    expect(documento.status()).toBe(200);
    const html = await documento.text();
    expect(html).toContain(proposito);
    expect(html).not.toContain('Consulta visible del expediente sintetico.');

    await page.getByRole('button', { name: 'Programación' }).click();
    await page.getByRole('button', { name: 'Nueva actividad' }).click();
    await page.getByRole('button', { name: 'Programar' }).click();
    await expect(page.getByRole('heading', { name: 'Nueva actividad' })).toBeVisible();
    await page.getByLabel('Fecha', { exact: true }).fill(hoy);
    await page.locator('#actividad-tipo').selectOption({ index: 1 });
    await page.getByLabel('Título o propósito').fill(tituloReprogramar);
    await page.getByLabel('Casos, separados por coma').fill(String(casoId));
    await page.getByRole('button', { name: 'Programar' }).click();
    await expect(page.getByText('La actividad quedó programada.')).toBeVisible();
    await page.getByRole('tab', { name: 'Lista' }).click();
    await page.getByRole('row', { name: tituloReprogramar })
      .getByRole('button', { name: 'Resolver' })
      .click();
    await page.getByLabel('Resolución').selectOption('REPROGRAMADA');
    await page.getByLabel('Nueva fecha').fill(manana);
    await page.getByLabel('Motivo').fill('Cambio de horario visible.');
    await page.getByRole('button', { name: 'Confirmar resolución' }).click();
    await expect(page.getByText('La actividad conservó su historial.')).toBeVisible();
    const pasadoManana = FechaSiguiente(manana);
    await page.getByRole('row', { name: tituloReprogramar })
      .getByRole('button', { name: 'Resolver' })
      .click();
    await page.getByLabel('Resolución').selectOption('REPROGRAMADA');
    await page.getByLabel('Nueva fecha').fill(pasadoManana);
    await page.getByLabel('Motivo').fill('Segundo cambio de horario visible.');
    await page.getByRole('button', { name: 'Confirmar resolución' }).click();
    await expect(page.getByText('La actividad conservó su historial.')).toBeVisible();
    await expect(page.getByRole('row', { name: tituloReprogramar }))
      .toContainText(PresentarFecha(pasadoManana));
    await page.getByLabel('Estado').selectOption('REPROGRAMADA');
    await page.getByRole('button', { name: 'Aplicar filtros' }).click();
    await page.getByRole('row', { name: tituloReprogramar })
      .getByRole('button', { name: 'Resolver' })
      .click();
    await expect(page.getByText('Segundo cambio de horario visible.')).toBeVisible();
    await expect(page.getByText('Cambio de horario visible.', { exact: false }).nth(0))
      .toBeVisible();
    await page.getByLabel('Resolución').selectOption('REALIZADA');
    await page.getByRole('button', { name: 'Confirmar resolución' }).click();
    await expect(page.getByText('La actividad conservó su historial.')).toBeVisible();
    await page.getByLabel('Estado').selectOption('');
    await page.getByRole('button', { name: 'Aplicar filtros' }).click();
    await page.getByRole('button', { name: 'Nueva actividad' }).click();
    await expect(page.getByText('Vencida').first()).toBeVisible();
    await page.getByLabel('Fecha', { exact: true }).fill(hoy);
    await page.locator('#actividad-tipo').selectOption({ index: 1 });
    await page.getByLabel('Título o propósito').fill(tituloCancelar);
    await page.getByLabel('Casos, separados por coma').fill(String(casoId));
    await page.getByRole('button', { name: 'Programar' }).click();
    await expect(page.getByText('La actividad quedó programada.')).toBeVisible();
    await page.getByRole('row', { name: tituloCancelar })
      .getByRole('button', { name: 'Resolver' })
      .click();
    await page.getByLabel('Resolución').selectOption('CANCELADA');
    await page.getByLabel('Motivo').fill('La actividad visible ya no aplica.');
    await page.getByRole('button', { name: 'Confirmar resolución' }).click();
    await expect(page.getByText('La actividad conservó su historial.')).toBeVisible();

    await CambiarIdentidad(page, 'Nivel regional, Región Central Sur');
    await page.getByRole('button', { name: 'Programación' }).click();
    await expect(page.getByText('Consulta de solo lectura.')).toBeVisible();
    await expect(page.getByRole('button', { name: 'Nueva actividad' })).toHaveCount(0);
    const altaRegional = await page.request.post(`${API}/api/programacion/actividades`, {
      headers: {
        ...Encabezado('dev-region-central-sur'),
        'Content-Type': 'application/json'
      },
      data: { titulo: 'No debe crearse' }
    });
    expect(altaRegional.status()).toBe(403);
    const regional = await Consultar(page.request, '/api/programacion/actividades', {
      pagina: 1,
      tamano: 25,
      estado: 'REALIZADA'
    }, 'dev-region-central-sur');
    expect(regional.status).toBe(200);
    expect(regional.cuerpo.soloLectura).toBe(true);

    await CambiarIdentidad(page, 'Nivel nacional');
    await page.getByRole('button', { name: 'Programación' }).click();
    await expect(page.getByText('Consulta de solo lectura.')).toBeVisible();
    await expect(page.getByRole('button', { name: 'Nueva actividad' })).toHaveCount(0);
    const nacional = await Consultar(page.request, '/api/programacion/actividades', {
      pagina: 1,
      tamano: 25
    }, 'dev-nacional');
    expect(nacional.status).toBe(200);
    expect(nacional.cuerpo.soloLectura).toBe(true);

    await CambiarIdentidad(page, 'Nivel regional, Región Brunca');
    await page.getByRole('button', { name: 'Programación' }).click();
    await expect(page.getByText('Consulta de solo lectura.')).toBeVisible();
    const brunca = await Consultar(page.request, '/api/programacion/actividades', {
      pagina: 1,
      tamano: 100
    }, 'dev-region-brunca');
    expect(brunca.status).toBe(200);
    expect((brunca.cuerpo.actividades || []).some(
      (item) => item.titulo === tituloReprogramar
    )).toBe(false);
    const ambito = EjecutarSql(`
SET NOCOUNT ON;
SELECT CONCAT(region_id, N'|', estado, N'|', CONVERT(char(10), fecha_vigente, 23))
FROM dbo.prog_actividad
WHERE titulo = N'${tituloReprogramar}';
`, 'ambito-actividad.sql');
    const lineaAmbito = ambito.split(/\r?\n/).map((item) => item.trim()).find(Boolean);
    expect(lineaAmbito).toBe(`1|REALIZADA|${pasadoManana}`);

    await CambiarIdentidad(page, 'Oficina Local de demostración');
    await AbrirExpediente(page, persona);
    await page.getByRole('tab', { name: 'Cierre y traslado' }).click();
    await page.getByRole('button', { name: 'Cerrar caso' }).click();
    await page.locator('#cierre-motivo').selectOption({ index: 1 });
    await page.getByLabel('Fecha de cierre').fill(hoy);
    await page.getByRole('checkbox', {
      name: 'Confirmo el cierre de la Atención Interdisciplinaria.'
    }).check();
    await page.getByRole('button', { name: 'Confirmar cierre' }).click();
    await expect(page.getByText('CERRADO', { exact: true })).toBeVisible();

    const conteo = ContarCaso(casoId);
    expect(conteo.estado).toBe('CERRADO');
    expect(conteo.valoraciones).toBeGreaterThan(0);
    expect(conteo.planes).toBeGreaterThan(0);
    expect(conteo.individuales).toBe(1);
    expect(conteo.disciplinasIndividuales).toBe(2);
    expect(conteo.grupales).toBe(1);
    expect(conteo.documentos).toBe(1);
    expect(conteo.coordinaciones).toBe(1);
    expect(conteo.cierres).toBe(1);
    expect(conteo.reprogramadas).toBe(2);
    expect(conteo.canceladas).toBe(1);
    expect(conteo.cambios).toBeGreaterThan(0);
    const persistido = await Consultar(page.request, `/api/proceso/casos/${casoId}`);
    expect(persistido.status).toBe(200);
    expect(persistido.cuerpo.estado).toBe('CERRADO');
    expect(persistido.cuerpo.identificacion).toBe(persona);
    expect(persistido.cuerpo.atenciones.some((item) => item.acciones === ACCIONES)).toBe(true);
    const conjunta = persistido.cuerpo.atenciones.find((item) => item.acciones === ACCIONES);
    expect(conjunta.disciplinas.map((item) => item.etiqueta)).toEqual(['Nutrición', 'Psicología']);
    expect(persistido.cuerpo.documentos.registros.some(
      (item) => item.nombre === 'nota-expediente.pdf'
    )).toBe(true);
    await expect(page.getByText(persona).first()).toBeVisible();
    await expect(page.getByText('CERRADO', { exact: true })).toBeVisible();
  } catch (fallo) {
    falloPrueba = fallo;
    await page.screenshot({
      path: `${CARPETA}/fallo-expediente.png`,
      fullPage: true
    }).catch(() => {});
  } finally {
    try {
      RetirarCorrida();
      RetirarSesionSuelta(
        `Sala expediente REF-${consecutivo.match(/REF-(\d{3})-/)[1]}-2026`
      );
      if (casoId && !falloPrueba) {
        const restante = ContarCaso(casoId);
        if (restante.estado) {
          throw new Error('El caso de la prueba sigue en SQL después de la limpieza.');
        }
      }
    } catch (limpieza) {
      if (!falloPrueba) {
        falloPrueba = limpieza;
      }
    }
  }
  if (falloPrueba) {
    throw falloPrueba;
  }
});
