/*
 * Autora y responsable del proyecto: Sarah Priscilla Quesada Chaves.
 * Creación: 2026-11-26.
 * Modificación: 2026-11-27. Reprogramar deja la actividad pendiente de realización.
 * Ejecuta apertura y cierre concurrentes, expediente, atenciones,
 * programación, documentos y recuperación del pool contra SQL Server local.
 */
'use strict';

const { spawnSync } = require('node:child_process');
const fs = require('node:fs');
const path = require('node:path');
const request = require('supertest');
const { CrearAplicacion } = require('../src/app');
const { CargarConfiguracion } = require('../src/config/load-config');
const { CrearPasarelaBases } = require('../src/infrastructure/database/sql-client');
const { CrearAdaptadorSidinacc } = require('../src/infrastructure/integrations/sidinacc-adapter');
const { PermitirEscriturasSqlLocales } = require('./escrituras-sql-locales');

// CP-02: una referencia nueva documenta las tres categorías de riesgo.
const RIESGO_DOCUMENTADO = Object.freeze({
  INDIVIDUAL: 'NINGUNO_IDENTIFICADO',
  HOGAR_FAMILIAR: 'SE_DESCONOCE',
  COMUNITARIO: 'NO_APLICA'
});

const credenciales = Boolean(process.env.SIA_DB_PASSWORD)
  && process.env.SIA_DB_PASSWORD !== 'CHANGE_ME'
  && Boolean(process.env.SIDINACC_DB_PASSWORD)
  && process.env.SIDINACC_DB_PASSWORD !== 'CHANGE_ME'
  && Boolean(process.env.SIDINACC_PERIOD_ID);
const describeLive = credenciales && PermitirEscriturasSqlLocales(process.env)
  ? describe
  : describe.skip;

const MARCA = 'Dato sintético de la prueba de navegador.';
const OFICINA = 'dev-oficina-hatillo';
const ESTABLECIMIENTO = 'dev-establecimiento-unico';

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

function Numero(items, catalogo, codigo) {
  const fila = items.find((item) => item.codigo_catalogo === catalogo && item.codigo === codigo);
  if (!fila) {
    throw new Error(`Falta ${catalogo} ${codigo}.`);
  }
  return Number(fila.cat_item_id);
}

function CuerpoReferencia(persona, consecutivo) {
  return {
    personId: persona,
    referenceDate: '2026-11-18',
    attentionRouteCode: 'NO_INMEDIATA',
    originCode: 'VIGILANCIA_TAMIZAJE',
    consecutive: consecutivo,
    motives: [{ code: 'CONDICION_MALNUTRICION', conditions: [{ code: 'BAJO_PESO' }], specification: '' }],
    previousActions: 'Observación sintética en el establecimiento.',
    previousResults: 'El hallazgo sintético se mantiene.',
    complementaryInformation: MARCA,
    riskContext: RIESGO_DOCUMENTADO,
    captureOrigin: 'MANUAL'
  };
}

function Retirar(consecutivos) {
  if (consecutivos.length === 0) {
    return;
  }
  const carpeta = path.resolve(__dirname, '../../../.local/escenarios-criticos');
  fs.mkdirSync(carpeta, { recursive: true });
  const manifiesto = path.join(carpeta, 'manifiesto-prueba.json');
  fs.writeFileSync(manifiesto, JSON.stringify({ marca: MARCA, consecutivos }, null, 2));
  const resultado = spawnSync(process.execPath, [
    path.resolve(__dirname, '../../../scripts/retirar-residuo-referencia-prueba.js'),
    manifiesto
  ], { encoding: 'utf8' });
  if (resultado.status !== 0) {
    const detalle = resultado.stderr || resultado.stdout || 'No se retiró el residuo.';
    throw new Error(detalle.trim());
  }
}

describeLive('escenarios críticos contra SQL Server local', () => {
  jest.setTimeout(180000);

  let app;
  let gateway;
  let catalogo;
  let tipoGrupal;
  let tipoActividad;
  const creados = [];
  const estado = {};

  function Oficina() {
    const encabezado = { Authorization: `Bearer ${OFICINA}` };
    return {
      get(ruta) {
        return request(app).get(ruta).set(encabezado);
      },
      post(ruta) {
        return request(app).post(ruta).set(encabezado);
      }
    };
  }

  beforeAll(async () => {
    const config = CargarConfiguracion(process.env);
    gateway = CrearPasarelaBases(config, { registrarFallo: () => {} });
    app = CrearAplicacion({
      config,
      databases: gateway,
      adapter: CrearAdaptadorSidinacc(gateway.sidinacc),
      logger: { error: jest.fn(), warn: jest.fn(), info: jest.fn() }
    });
    const activas = new Set((await gateway.sia.query(`
      SELECT per_id_persona FROM dbo.caso_ai WHERE estado = N'ACTIVO'
    `)).map((fila) => fila.per_id_persona));
    const candidatas = await gateway.sidinacc.query(`
      SELECT person.PER_idPersona AS persona
      FROM dbo.CAF_PERSONA AS person
      INNER JOIN dbo.CAF_FAMILIA_DETALLE AS detalle
        ON detalle.FAM_idFamilia = person.FAM_idFamilia
       AND detalle.RCS_idPeriodo = @periodo
      WHERE detalle.EST_idEstablecimientoActual = 1100102
        AND person.PER_idPersona LIKE N'SYN-1100102-%'
        AND ISNULL(person.BIT_eliminado, 0) = 0
      ORDER BY person.PER_idPersona
    `, { periodo: Number(config.sidinaccPeriodId) });
    const libres = [];
    for (const fila of candidatas) {
      if (activas.has(fila.persona) || libres.length === 2) {
        continue;
      }
      const ficha = await request(app)
        .get('/api/institutional/persons/search')
        .query({ q: fila.persona })
        .set('Authorization', `Bearer ${OFICINA}`);
      if (ficha.status === 200 && ficha.body.result && ficha.body.result.total === 1) {
        libres.push(fila.persona);
      }
    }
    if (libres.length < 2) {
      throw new Error('Hacen falta dos personas sintéticas de Hatillo sin caso activo.');
    }
    estado.personaA = libres[0];
    estado.personaB = libres[1];
    const ocupados = new Set((await gateway.sia.query(`
      SELECT consecutivo FROM dbo.ref_referencia
      WHERE consecutivo LIKE N'DNCC-DRCS-OL101-1100102-REF-98%-2026'
    `)).map((fila) => fila.consecutivo));
    const elegidos = [];
    for (let numero = 980; numero <= 989 && elegidos.length < 2; numero += 1) {
      const candidato = `DNCC-DRCS-OL101-1100102-REF-${String(numero).padStart(3, '0')}-2026`;
      if (!ocupados.has(candidato)) {
        elegidos.push(candidato);
      }
    }
    if (elegidos.length < 2) {
      throw new Error('No quedan consecutivos libres en el rango 980.');
    }
    estado.consecutivoA = elegidos[0];
    estado.consecutivoB = elegidos[1];
    const items = await gateway.sia.query(`
      SELECT i.cat_item_id, i.codigo, i.codigo_catalogo
      FROM dbo.cat_item AS i
      INNER JOIN dbo.cat_version AS v
        ON v.cat_version_id = i.cat_version_id AND v.vigente = 1
      WHERE i.activo = 1
        AND i.codigo_catalogo IN (
          N'DISCIPLINA', N'ESTRATEGIA', N'FRECUENCIA',
          N'MODALIDAD_COORDINACION', N'ESTADO_COORDINACION',
          N'INSTITUCION_COORDINACION', N'MOTIVO_CIERRE', N'TIPO_ATENCION',
          N'TIPO_ACTIVIDAD_PROGRAMADA'
        )
    `);
    catalogo = {
      nutricion: Numero(items, 'DISCIPLINA', 'NUTRICION'),
      estrategia: Numero(items, 'ESTRATEGIA', 'ATENCION_INDIVIDUALIZADA'),
      frecuencia: items.find((item) => item.codigo_catalogo === 'FRECUENCIA').codigo,
      llamada: Numero(items, 'MODALIDAD_COORDINACION', 'LLAMADA'),
      seguimiento: Numero(items, 'ESTADO_COORDINACION', 'EN_SEGUIMIENTO'),
      ccss: Numero(items, 'INSTITUCION_COORDINACION', 'CCSS'),
      satisfactorio: Numero(items, 'MOTIVO_CIERRE', 'CIERRE_SATISFACTORIO')
    };
    const grupal = items.find((item) => item.codigo_catalogo === 'TIPO_ATENCION');
    tipoGrupal = grupal ? Number(grupal.cat_item_id) : null;
    const actividad = items.find((item) => (
      item.codigo_catalogo === 'TIPO_ACTIVIDAD_PROGRAMADA'
    ));
    tipoActividad = actividad ? Number(actividad.cat_item_id) : null;
  });

  afterAll(async () => {
    try {
      Retirar(creados);
    } finally {
      if (gateway) {
        await gateway.close();
      }
    }
  });

  async function Enviar(persona, consecutivo) {
    const respuesta = await request(app)
      .post('/api/references')
      .set('Authorization', `Bearer ${ESTABLECIMIENTO}`)
      .send(CuerpoReferencia(persona, consecutivo));
    if (respuesta.status !== 201) {
      const mensaje = respuesta.body && respuesta.body.error
        ? respuesta.body.error.message
        : 'sin mensaje';
      throw new Error(`El envío respondió ${respuesta.status}: ${mensaje}`);
    }
    creados.push(consecutivo);
    return respuesta.body;
  }

  async function Evaluar(referenciaId) {
    const sesion = await Oficina().post('/api/proceso/sesiones').send({
      fecha: '2026-11-18',
      horaInicio: '08:00',
      horaFin: '09:00',
      lugar: `Sala ${referenciaId}`,
      disciplinas: [catalogo.nutricion]
    });
    expect(sesion.status).toBe(201);
    const situacion = await Oficina()
      .post(`/api/proceso/sesiones/${sesion.body.sesionId}/situaciones`)
      .send({ referenciaId });
    expect(situacion.status).toBe(201);
    const categorias = [3, 4, 5, 6, 7, 8, 9, 10, 11].map((categoriaId) => ({
      categoriaId,
      respuesta: 'NINGUNO',
      factores: []
    }));
    const valoracion = await Oficina().post('/api/proceso/valoraciones').send({
      situacionId: situacion.body.situacionId,
      categorias,
      riesgoCodigo: 'BAJO',
      proteccionCodigo: 'MODERADA'
    });
    expect(valoracion.status).toBe(201);
    const resolucion = await Oficina().post('/api/proceso/resoluciones').send({
      referenciaId,
      sesionId: sesion.body.sesionId,
      valoracionId: valoracion.body.valoracionId,
      decision: 'REQUIERE_AI',
      justificacion: null
    });
    expect(resolucion.status).toBe(201);
    return { sesionId: sesion.body.sesionId, valoracionId: valoracion.body.valoracionId };
  }

  function Apertura(referenciaId) {
    return {
      referenciaId,
      propositos: ['Acompañar la situación identificada en la referencia.'],
      estrategias: [catalogo.estrategia],
      disciplinas: [catalogo.nutricion],
      frecuenciaCodigo: catalogo.frecuencia
    };
  }

  test('dos aperturas simultáneas dejan un solo caso activo', async () => {
    const referencia = await Enviar(estado.personaA, estado.consecutivoA);
    await Evaluar(referencia.referenceId);
    const envios = await Promise.all([
      Oficina().post('/api/proceso/casos').send(Apertura(referencia.referenceId)),
      Oficina().post('/api/proceso/casos').send(Apertura(referencia.referenceId))
    ]);
    const estados = envios.map((respuesta) => respuesta.status).sort();
    expect(estados).toEqual([201, 409]);
    const abierta = envios.find((respuesta) => respuesta.status === 201);
    estado.casoA = abierta.body.casoId;
    const activos = await gateway.sia.query(`
      SELECT caso_id FROM dbo.caso_ai
      WHERE per_id_persona = @persona AND estado = N'ACTIVO'
    `, { persona: estado.personaA });
    expect(activos).toHaveLength(1);
    expect(Number(activos[0].caso_id)).toBe(estado.casoA);
    const expediente = await Oficina().get(`/api/proceso/casos/${estado.casoA}`);
    expect(expediente.status).toBe(200);
    expect(expediente.body.estado).toBe('ACTIVO');
    expect(expediente.body.identificacion).toBe(estado.personaA);
    expect(expediente.body.valoraciones.length).toBeGreaterThan(0);
    expect(expediente.body.planes.length).toBeGreaterThan(0);
  });

  test('el expediente persiste atención, documento, coordinación y programación', async () => {
    const fecha = FechaOperativa();
    const individual = await Oficina().post('/api/atenciones/individuales').send({
      casoId: estado.casoA,
      fechaAtencion: fecha,
      disciplinas: [catalogo.nutricion],
      estrategiaId: catalogo.estrategia,
      acciones: 'Acompañamiento sintético de la prueba crítica.',
      recomendaciones: 'Volver a observar en el establecimiento.'
    });
    expect(individual.status).toBe(201);
    if (tipoGrupal) {
      const grupal = await Oficina().post('/api/atenciones/grupales').send({
        fechaAtencion: fecha,
        tipoId: tipoGrupal,
        tema: 'Taller sintético de la prueba crítica',
        lugar: 'Sala sintética',
        acciones: 'Conversación guiada.',
        recomendaciones: 'Continuar el acompañamiento.',
        disciplinas: [catalogo.nutricion],
        profesionales: [],
        participantes: [{ casoId: estado.casoA, asistio: true }]
      });
      expect(grupal.status).toBe(201);
    }
    const coordinacion = await Oficina().post('/api/ciclo/coordinaciones').send({
      casoId: estado.casoA,
      institucionItemId: catalogo.ccss,
      modalidadItemId: catalogo.llamada,
      fecha,
      motivo: 'Consulta sintética de la prueba crítica.',
      observaciones: 'La familia confirma la cita.',
      estadoItemId: catalogo.seguimiento,
      claveOperacion: `coord-critica-${estado.casoA}`
    });
    expect(coordinacion.status).toBe(201);
    const archivo = Buffer.from('%PDF-1.4 prueba critica').toString('base64');
    const documento = await Oficina()
      .post(`/api/ciclo/casos/${estado.casoA}/documentos`)
      .send({
        nombre: 'nota-critica.pdf',
        tipoTexto: 'Documento asociado',
        contenidoBase64: archivo,
        claveOperacion: `doc-critica-${estado.casoA}`
      });
    expect(documento.status).toBe(201);
    const descarga = await Oficina()
      .get(`/api/ciclo/casos/${estado.casoA}/documentos/${documento.body.documentoId}`)
      .buffer(true)
      .parse((respuesta, devolver) => {
        const partes = [];
        respuesta.on('data', (parte) => partes.push(parte));
        respuesta.on('end', () => devolver(null, Buffer.concat(partes)));
      });
    expect(descarga.status).toBe(200);
    expect(descarga.body.slice(0, 8).toString()).toBe('%PDF-1.4');
    const ajena = await request(app)
      .get(`/api/ciclo/casos/${estado.casoA}/documentos/${documento.body.documentoId}`)
      .set('Authorization', 'Bearer dev-oficina-504');
    expect(ajena.status).toBeGreaterThanOrEqual(400);
    const filas = await gateway.sia.query(`
      SELECT
        (SELECT COUNT(*) FROM dbo.ate_individual WHERE caso_id = @caso) AS individuales,
        (SELECT COUNT(*) FROM dbo.doc_documento WHERE caso_id = @caso) AS documentos,
        (SELECT COUNT(*) FROM dbo.doc_coordinacion WHERE caso_id = @caso) AS coordinaciones
    `, { caso: estado.casoA });
    expect(Number(filas[0].individuales)).toBe(1);
    expect(Number(filas[0].documentos)).toBe(1);
    expect(Number(filas[0].coordinaciones)).toBe(1);
    const visto = await Oficina().get(`/api/proceso/casos/${estado.casoA}`);
    expect(visto.body.atenciones.some((item) => item.acciones.includes('Acompañamiento sintético')))
      .toBe(true);
    expect(visto.body.documentos.registros.some((item) => item.nombre === 'nota-critica.pdf'))
      .toBe(true);
    const exportacion = await Oficina()
      .get(`/api/ciclo/casos/${estado.casoA}/exportacion`)
      .buffer(true)
      .parse((respuesta, devolver) => {
        const partes = [];
        respuesta.on('data', (parte) => partes.push(parte));
        respuesta.on('end', () => devolver(null, Buffer.concat(partes)));
      });
    expect(exportacion.status).toBe(200);
    expect(exportacion.body.slice(0, 5).toString()).toBe('%PDF-');
    const exportacionAjena = await request(app)
      .get(`/api/ciclo/casos/${estado.casoA}/exportacion`)
      .set('Authorization', 'Bearer dev-oficina-504');
    expect(exportacionAjena.status).toBeGreaterThanOrEqual(400);
    const documentoAjeno = await Oficina()
      .get(`/api/ciclo/casos/${estado.casoA}/documentos/999999999`);
    expect(documentoAjeno.status).toBeGreaterThanOrEqual(400);

    expect(tipoActividad).toBeGreaterThan(0);
    const clave = `prog-critica-${estado.casoA}`;
    const cuerpoActividad = {
      fecha,
      tipoItemId: tipoActividad,
      titulo: `Actividad critica ${estado.casoA}`,
      establecimientoId: null,
      observaciones: null,
      casos: [estado.casoA],
      claveOperacion: clave
    };
    const creada = await Oficina().post('/api/programacion/actividades').send(cuerpoActividad);
    expect(creada.status).toBe(201);
    const repetida = await Oficina().post('/api/programacion/actividades').send(cuerpoActividad);
    expect(repetida.status).toBe(200);
    const actividadId = creada.body.actividad.actividadId;
    const reprogramada = await Oficina()
      .post(`/api/programacion/actividades/${actividadId}/resoluciones`)
      .send({
        efecto: 'REPROGRAMADA',
        motivo: 'Cambio de horario sintetico.',
        nuevaFecha: FechaSiguiente(fecha),
        claveOperacion: `${clave}-reprogramar`
      });
    expect(reprogramada.status).toBe(201);
    expect(reprogramada.body.actividad.estado).toBe('REPROGRAMADA');
    const cambiosAntes = await gateway.sia.query(`
      SELECT COUNT(*) AS total FROM dbo.prog_cambio WHERE actividad_id = @actividad
    `, { actividad: actividadId });
    const regional = await request(app)
      .post(`/api/programacion/actividades/${actividadId}/resoluciones`)
      .set('Authorization', 'Bearer dev-region-central-sur')
      .send({
        efecto: 'REALIZADA',
        claveOperacion: `${clave}-regional`
      });
    expect(regional.status).toBe(403);
    expect(regional.body.error.code).toBe('FORBIDDEN');
    const consultaRegional = await request(app)
      .get('/api/programacion/actividades?pagina=1&tamano=25')
      .set('Authorization', 'Bearer dev-region-central-sur');
    expect(consultaRegional.status).toBe(200);
    expect(consultaRegional.body.soloLectura).toBe(true);
    const consultaNacional = await request(app)
      .get('/api/programacion/actividades?pagina=1&tamano=25')
      .set('Authorization', 'Bearer dev-nacional');
    expect(consultaNacional.status).toBe(200);
    expect(consultaNacional.body.soloLectura).toBe(true);
    const mismaClave = await Oficina()
      .post(`/api/programacion/actividades/${actividadId}/resoluciones`)
      .send({
        efecto: 'REPROGRAMADA',
        motivo: 'Cambio de horario sintetico.',
        nuevaFecha: FechaSiguiente(fecha),
        claveOperacion: `${clave}-reprogramar`
      });
    expect(mismaClave.status).toBe(200);
    expect(mismaClave.body.repetida).toBe(true);
    const segunda = await Oficina()
      .post(`/api/programacion/actividades/${actividadId}/resoluciones`)
      .send({
        efecto: 'REPROGRAMADA',
        motivo: 'Segunda reprogramacion sintetica.',
        nuevaFecha: FechaSiguiente(FechaSiguiente(fecha)),
        claveOperacion: `${clave}-reprogramar-2`
      });
    expect(segunda.status).toBe(201);
    expect(segunda.body.actividad.estado).toBe('REPROGRAMADA');
    const realizada = await Oficina()
      .post(`/api/programacion/actividades/${actividadId}/resoluciones`)
      .send({
        efecto: 'REALIZADA',
        claveOperacion: `${clave}-realizada`
      });
    expect(realizada.status).toBe(201);
    expect(realizada.body.actividad.estado).toBe('REALIZADA');
    const despues = await Oficina()
      .post(`/api/programacion/actividades/${actividadId}/resoluciones`)
      .send({
        efecto: 'CANCELADA',
        motivo: 'Intento posterior a la realizacion.',
        claveOperacion: `${clave}-cancelar-despues`
      });
    expect(despues.status).toBe(409);
    expect(despues.body.error.message).toBe(
      'La actividad ya no está pendiente de realización.'
    );
    const vigente = await gateway.sia.query(`
      SELECT estado, CONVERT(varchar(10), fecha_vigente, 23) AS fecha
      FROM dbo.prog_actividad WHERE actividad_id = @actividad
    `, { actividad: actividadId });
    expect(vigente[0].estado).toBe('REALIZADA');
    expect(vigente[0].fecha).toBe(FechaSiguiente(FechaSiguiente(fecha)));
    const cambiosDespues = await gateway.sia.query(`
      SELECT COUNT(*) AS total FROM dbo.prog_cambio WHERE actividad_id = @actividad
    `, { actividad: actividadId });
    expect(Number(cambiosDespues[0].total)).toBe(Number(cambiosAntes[0].total) + 2);
    const claveCancelar = `prog-cancelar-${estado.casoA}`;
    const paraCancelar = await Oficina().post('/api/programacion/actividades').send({
      ...cuerpoActividad,
      titulo: `Actividad a cancelar ${estado.casoA}`,
      claveOperacion: claveCancelar
    });
    expect(paraCancelar.status).toBe(201);
    const cancelada = await Oficina()
      .post(`/api/programacion/actividades/${paraCancelar.body.actividad.actividadId}/resoluciones`)
      .send({
        efecto: 'CANCELADA',
        motivo: 'La actividad sintetica ya no aplica.',
        claveOperacion: `${claveCancelar}-cancelar`
      });
    expect(cancelada.status).toBe(201);
    const historial = await gateway.sia.query(`
      SELECT actividad_id, estado FROM dbo.prog_actividad
      WHERE actividad_id IN (@reprogramada, @cancelada)
    `, {
      reprogramada: actividadId,
      cancelada: paraCancelar.body.actividad.actividadId
    });
    const porId = new Map(historial.map((fila) => [Number(fila.actividad_id), fila.estado]));
    expect(porId.get(actividadId)).toBe('REALIZADA');
    expect(porId.get(paraCancelar.body.actividad.actividadId)).toBe('CANCELADA');
    const cambios = await gateway.sia.query(`
      SELECT COUNT(*) AS total FROM dbo.prog_cambio
      WHERE actividad_id IN (@reprogramada, @cancelada)
    `, {
      reprogramada: actividadId,
      cancelada: paraCancelar.body.actividad.actividadId
    });
    expect(Number(cambios[0].total)).toBeGreaterThan(0);
  });

  test('dos cierres con la misma clave son idempotentes y dejan un historial', async () => {
    const clave = `cierre-misma-${estado.casoA}`;
    const cuerpo = {
      casoId: estado.casoA,
      motivoItemId: catalogo.satisfactorio,
      fechaCierre: FechaOperativa(),
      claveOperacion: clave
    };
    const envios = await Promise.all([
      Oficina().post('/api/ciclo/cierres').send(cuerpo),
      Oficina().post('/api/ciclo/cierres').send(cuerpo)
    ]);
    const estados = envios.map((respuesta) => respuesta.status).sort();
    expect(estados).toEqual([200, 201]);
    const otra = await Oficina().post('/api/ciclo/cierres').send(cuerpo);
    expect(otra.status).toBe(200);
    expect(otra.body.repetida).toBe(true);
    const filas = await gateway.sia.query(`
      SELECT caso.estado, COUNT(cierre.caso_id) AS cierres
      FROM dbo.caso_ai AS caso
      LEFT JOIN dbo.caso_cierre AS cierre ON cierre.caso_id = caso.caso_id
      WHERE caso.caso_id = @caso
      GROUP BY caso.estado
    `, { caso: estado.casoA });
    expect(filas[0].estado).toBe('CERRADO');
    expect(Number(filas[0].cierres)).toBe(1);
  });

  test('dos cierres con claves distintas no duplican el cierre', async () => {
    const referencia = await Enviar(estado.personaB, estado.consecutivoB);
    await Evaluar(referencia.referenceId);
    const apertura = await Oficina()
      .post('/api/proceso/casos')
      .send(Apertura(referencia.referenceId));
    expect(apertura.status).toBe(201);
    const casoId = apertura.body.casoId;
    const base = {
      casoId,
      motivoItemId: catalogo.satisfactorio,
      fechaCierre: FechaOperativa()
    };
    const envios = await Promise.all([
      Oficina().post('/api/ciclo/cierres').send({
        ...base,
        claveOperacion: `cierre-distinta-a-${casoId}`
      }),
      Oficina().post('/api/ciclo/cierres').send({
        ...base,
        claveOperacion: `cierre-distinta-b-${casoId}`
      })
    ]);
    const exitos = envios.filter((respuesta) => respuesta.status === 201);
    const rechazos = envios.filter((respuesta) => respuesta.status >= 400);
    expect(exitos).toHaveLength(1);
    expect(rechazos).toHaveLength(1);
    const filas = await gateway.sia.query(`
      SELECT caso.estado,
        (SELECT COUNT(*) FROM dbo.caso_cierre WHERE caso_id = caso.caso_id) AS cierres,
        (SELECT COUNT(*) FROM dbo.caso_ai
          WHERE per_id_persona = caso.per_id_persona AND estado = N'ACTIVO') AS activos
      FROM dbo.caso_ai AS caso
      WHERE caso.caso_id = @caso
    `, { caso: casoId });
    expect(filas[0].estado).toBe('CERRADO');
    expect(Number(filas[0].cierres)).toBe(1);
    expect(Number(filas[0].activos)).toBe(0);
    if (tipoActividad) {
      const general = await Oficina().post('/api/programacion/actividades').send({
        fecha: FechaOperativa(),
        tipoItemId: tipoActividad,
        titulo: `Actividad general ${casoId}`,
        establecimientoId: null,
        observaciones: null,
        casos: [],
        claveOperacion: `prog-general-${casoId}`
      });
      expect(general.status).toBe(201);
      const vinculada = await Oficina().post('/api/programacion/actividades').send({
        fecha: FechaOperativa(),
        tipoItemId: tipoActividad,
        titulo: `Actividad de caso cerrado ${casoId}`,
        establecimientoId: null,
        observaciones: null,
        casos: [casoId],
        claveOperacion: `prog-cerrado-${casoId}`
      });
      expect(vinculada.status).toBe(409);
    }
    if (tipoGrupal) {
      const grupalCerrada = await Oficina().post('/api/atenciones/grupales').send({
        fechaAtencion: FechaOperativa(),
        tipoId: tipoGrupal,
        tema: 'Taller que no debe incorporar el caso cerrado',
        lugar: 'Sala sintetica',
        acciones: 'No corresponde.',
        recomendaciones: 'No corresponde.',
        disciplinas: [catalogo.nutricion],
        profesionales: [],
        participantes: [{ casoId, asistio: true }]
      });
      expect(grupalCerrada.status).toBe(409);
    }
  });

  test('el pool atiende consultas repetidas y se recupera sin transacción abierta', async () => {
    const paralelas = await Promise.all(
      Array.from({ length: 12 }, () => gateway.sia.query('SELECT 1 AS listo'))
    );
    expect(paralelas.every((filas) => filas[0].listo === 1)).toBe(true);
    await expect(gateway.sia.query('SELECT * FROM dbo.tabla_inexistente_prueba'))
      .rejects.toThrow(/no está disponible|no se completó/);
    const recuperada = await gateway.sia.query('SELECT 1 AS recuperada');
    expect(recuperada[0].recuperada).toBe(1);
    const transaccion = await gateway.sia.query('SELECT @@TRANCOUNT AS abiertas');
    expect(Number(transaccion[0].abiertas)).toBe(0);
  });
});
