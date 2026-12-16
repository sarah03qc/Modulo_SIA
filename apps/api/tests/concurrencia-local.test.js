/*
 * Autora y responsable del proyecto: Sarah Priscilla Quesada Chaves.
 * Creación: 2026-11-26.
 * Dos envíos simultáneos del mismo consecutivo dejan una sola referencia.
 * El índice único de caso activo se comprueba en el motor, no solo en el servicio.
 * HU-013, CA-31 y el índice UX_ref_referencia_consecutivo.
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
const BASE = 'DNCC-DRCS-OL101-1100102';

function Cuerpo(persona, consecutivo) {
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

function Retirar(consecutivo) {
  const carpeta = path.resolve(__dirname, '../../../.local/concurrencia-local');
  fs.mkdirSync(carpeta, { recursive: true });
  const manifiesto = path.join(carpeta, 'manifiesto-prueba.json');
  fs.writeFileSync(manifiesto, JSON.stringify({
    marca: MARCA,
    consecutivos: [consecutivo]
  }, null, 2));
  const resultado = spawnSync(process.execPath, [
    path.resolve(__dirname, '../../../scripts/retirar-residuo-referencia-prueba.js'),
    manifiesto
  ], { encoding: 'utf8' });
  if (resultado.status !== 0) {
    const detalle = resultado.stderr || resultado.stdout || 'No se retiró el residuo.';
    throw new Error(detalle.trim());
  }
}

describeLive('concurrencia local de referencias y caso activo', () => {
  jest.setTimeout(90000);

  let app;
  let gateway;
  let persona;
  let consecutivo;

  beforeAll(async () => {
    const config = CargarConfiguracion(process.env);
    gateway = CrearPasarelaBases(config, {
      registrarFallo: () => {}
    });
    app = CrearAplicacion({
      config,
      databases: gateway,
      adapter: CrearAdaptadorSidinacc(gateway.sidinacc),
      logger: { error: jest.fn(), warn: jest.fn(), info: jest.fn() }
    });
    const activas = new Set((await gateway.sia.query(`
      SELECT per_id_persona
      FROM dbo.caso_ai
      WHERE estado = N'ACTIVO'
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
    persona = candidatas.map((fila) => fila.persona).find((id) => !activas.has(id));
    if (!persona) {
      throw new Error('No hay persona sintética de Hatillo sin caso activo.');
    }
    for (let numero = 960; numero <= 979; numero += 1) {
      const candidato = `${BASE}-REF-${String(numero).padStart(3, '0')}-2026`;
      const ocupado = await gateway.sia.query(`
        SELECT COUNT(*) AS total
        FROM dbo.ref_referencia
        WHERE consecutivo = @consecutivo
      `, { consecutivo: candidato });
      if (ocupado[0].total === 0) {
        consecutivo = candidato;
        break;
      }
    }
    if (!consecutivo) {
      throw new Error('No queda consecutivo libre en el rango 960.');
    }
  });

  afterAll(async () => {
    if (consecutivo) {
      const filas = await gateway.sia.query(`
        SELECT COUNT(*) AS total
        FROM dbo.ref_referencia
        WHERE consecutivo = @consecutivo
          AND informacion_complementaria = @marca
      `, { consecutivo, marca: MARCA });
      if (filas[0].total > 0) {
        Retirar(consecutivo);
      }
    }
    if (gateway) {
      await gateway.close();
    }
  });

  test('dos envíos simultáneos persisten una sola referencia', async () => {
    const cuerpo = Cuerpo(persona, consecutivo);
    const envios = await Promise.all([
      request(app)
        .post('/api/references')
        .set('Authorization', 'Bearer dev-establecimiento-unico')
        .send(cuerpo),
      request(app)
        .post('/api/references')
        .set('Authorization', 'Bearer dev-establecimiento-unico')
        .send(cuerpo)
    ]);
    const estados = envios.map((respuesta) => respuesta.status).sort();
    expect(estados).toEqual([201, 409]);
    const conflicto = envios.find((respuesta) => respuesta.status === 409);
    expect(JSON.stringify(conflicto.body)).not.toMatch(/password|SELECT /i);

    const filas = await gateway.sia.query(`
      SELECT referencia_id
      FROM dbo.ref_referencia
      WHERE consecutivo = @consecutivo
    `, { consecutivo });
    expect(filas).toHaveLength(1);

    const ajena = await request(app)
      .get(`/api/references/${filas[0].referencia_id}`)
      .set('Authorization', 'Bearer dev-oficina-504');
    expect(ajena.status).toBeGreaterThanOrEqual(400);
    const propia = await request(app)
      .get(`/api/references/${filas[0].referencia_id}`)
      .set('Authorization', 'Bearer dev-establecimiento-unico');
    expect(propia.status).toBe(200);
    expect(propia.body.consecutive).toBe(consecutivo);
  });

  test('el motor admite un solo caso activo por persona', async () => {
    const indice = await gateway.sia.query(`
      SELECT i.name, i.has_filter, i.filter_definition
      FROM sys.indexes AS i
      INNER JOIN sys.tables AS t
        ON t.object_id = i.object_id
      WHERE t.name = N'caso_ai'
        AND i.name = N'UX_caso_activo'
    `);
    expect(indice).toHaveLength(1);
    // La cuenta de aplicación ve que el índice es filtrado, no el texto del filtro.
    expect(Boolean(indice[0].has_filter)).toBe(true);
    const columnas = await gateway.sia.query(`
      SELECT c.name
      FROM sys.index_columns AS ic
      INNER JOIN sys.indexes AS i
        ON i.object_id = ic.object_id
       AND i.index_id = ic.index_id
      INNER JOIN sys.columns AS c
        ON c.object_id = ic.object_id
       AND c.column_id = ic.column_id
      INNER JOIN sys.tables AS t
        ON t.object_id = i.object_id
      WHERE t.name = N'caso_ai'
        AND i.name = N'UX_caso_activo'
      ORDER BY ic.key_ordinal
    `);
    expect(columnas.map((fila) => fila.name)).toEqual(['per_id_persona']);
  });
});
