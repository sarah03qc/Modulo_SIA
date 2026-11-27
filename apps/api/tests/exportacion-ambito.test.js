/*
 * Autora y responsable del proyecto: Sarah Priscilla Quesada Chaves.
 * Creación: 2026-11-27.
 * HU-024, HU-032, RF-050, RF-054 y RN-020.
 * Comprueba el HTTP exacto de una exportación fuera del ámbito.
 * No crea filas y no imprime el contenido autorizado.
 */
'use strict';

const request = require('supertest');
const { CrearAplicacion } = require('../src/app');
const { CargarConfiguracion } = require('../src/config/load-config');
const { CrearPasarelaBases } = require('../src/infrastructure/database/sql-client');
const { CrearAdaptadorSidinacc } = require('../src/infrastructure/integrations/sidinacc-adapter');

const credenciales = Boolean(process.env.SIA_DB_PASSWORD)
  && process.env.SIA_DB_PASSWORD !== 'CHANGE_ME'
  && Boolean(process.env.SIDINACC_DB_PASSWORD)
  && process.env.SIDINACC_DB_PASSWORD !== 'CHANGE_ME';
const describeLive = credenciales ? describe : describe.skip;

function Texto(respuesta) {
  if (Buffer.isBuffer(respuesta.body)) {
    return respuesta.body.toString('utf8');
  }
  if (typeof respuesta.body === 'string') {
    return respuesta.body;
  }
  return JSON.stringify(respuesta.body || {});
}

function AfirmarRechazo(respuesta, estado, codigo, persona) {
  expect(respuesta.status).toBe(estado);
  expect(respuesta.body.error.code).toBe(codigo);
  expect(Object.keys(respuesta.body)).toEqual(['error']);
  expect(Object.keys(respuesta.body.error).sort()).toEqual(['code', 'message']);
  const texto = Texto(respuesta);
  expect(texto).not.toContain(persona);
  expect(texto).not.toMatch(/%PDF|password|SELECT |INSERT |SYN-/i);
  expect(respuesta.headers['content-type'] || '').toMatch(/json/);
}

describeLive('exportación fuera del ámbito autorizado', () => {
  let app;
  let gateway;
  let casoId;
  let persona;

  function ConIdentidad(identidad) {
    return {
      get(ruta) {
        const pedido = request(app).get(ruta);
        if (identidad) {
          pedido.set('Authorization', `Bearer ${identidad}`);
        }
        return pedido;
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
    const filas = await gateway.sia.query(`
      SELECT TOP (1) caso_id, per_id_persona
      FROM dbo.caso_ai
      WHERE per_id_persona LIKE N'SYN-1100102-%'
        AND establecimiento_id = 1100102
      ORDER BY caso_id
    `);
    if (filas.length !== 1) {
      throw new Error('No hay un caso sintético de Hatillo para la exportación.');
    }
    casoId = Number(filas[0].caso_id);
    persona = filas[0].per_id_persona;
  });

  afterAll(async () => {
    if (gateway) {
      await gateway.close();
    }
  });

  test('el expediente solo se exporta dentro de la Oficina Local dueña', async () => {
    const propia = await ConIdentidad('dev-oficina-hatillo')
      .get(`/api/ciclo/casos/${casoId}/exportacion`)
      .buffer(true)
      .parse((respuesta, devolver) => {
        const partes = [];
        respuesta.on('data', (parte) => partes.push(parte));
        respuesta.on('end', () => devolver(null, Buffer.concat(partes)));
      });
    expect(propia.status).toBe(200);
    expect(propia.headers['content-type']).toMatch(/pdf/);
    expect(propia.body.slice(0, 5).toString()).toBe('%PDF-');

    const ajenas = [
      ['dev-oficina-504', 404, 'NOT_FOUND'],
      ['dev-oficina-perez-zeledon', 404, 'NOT_FOUND'],
      ['dev-establecimiento-unico', 403, 'FORBIDDEN'],
      ['dev-establecimiento-6080404', 403, 'FORBIDDEN'],
      ['dev-region-central-sur', 403, 'FORBIDDEN'],
      ['dev-region-brunca', 403, 'FORBIDDEN'],
      ['dev-nacional', 403, 'FORBIDDEN'],
      ['dev-sin-capacidades', 403, 'FORBIDDEN']
    ];
    for (const [identidad, estado, codigo] of ajenas) {
      const respuesta = await ConIdentidad(identidad)
        .get(`/api/ciclo/casos/${casoId}/exportacion`);
      AfirmarRechazo(respuesta, estado, codigo, persona);
    }
    const anonima = await request(app).get(`/api/ciclo/casos/${casoId}/exportacion`);
    AfirmarRechazo(anonima, 401, 'AUTHENTICATION_NOT_CONFIGURED', persona);
    const desconocida = await ConIdentidad('dev-no-registrada')
      .get(`/api/ciclo/casos/${casoId}/exportacion`);
    AfirmarRechazo(desconocida, 401, 'UNAUTHORIZED', persona);
  });

  test('el listado respeta el rol y no entrega filas de otro ámbito', async () => {
    function LeerTexto(pedido) {
      return pedido.buffer(true).parse((respuesta, devolver) => {
        const partes = [];
        respuesta.on('data', (parte) => partes.push(parte));
        respuesta.on('end', () => devolver(null, Buffer.concat(partes)));
      });
    }
    const propia = await LeerTexto(
      ConIdentidad('dev-oficina-hatillo').get('/api/proceso/casos/exportacion')
    );
    expect(propia.status).toBe(200);
    expect(propia.headers['content-type']).toMatch(/csv/);
    expect(propia.body.toString('utf8')).toContain(persona);

    const brunca = await LeerTexto(
      ConIdentidad('dev-oficina-504').get('/api/proceso/casos/exportacion')
    );
    expect(brunca.status).toBe(200);
    expect(brunca.body.toString('utf8')).not.toContain('SYN-1100102');

    const regionAjena = await LeerTexto(
      ConIdentidad('dev-region-brunca').get('/api/proceso/casos/exportacion')
    );
    expect(regionAjena.status).toBe(200);
    expect(regionAjena.body.toString('utf8')).not.toContain('SYN-1100102');

    const filtros = [
      ['dev-oficina-504', { establecimientoId: 1100102 }],
      ['dev-region-brunca', { establecimientoId: 1100102 }],
      ['dev-oficina-hatillo', { regionId: 5 }],
      ['dev-establecimiento-unico', {}],
      ['dev-sin-capacidades', {}]
    ];
    for (const [identidad, consulta] of filtros) {
      const respuesta = await ConIdentidad(identidad)
        .get('/api/proceso/casos/exportacion')
        .query(consulta);
      AfirmarRechazo(respuesta, 403, 'FORBIDDEN', persona);
    }
    const anonima = await request(app).get('/api/proceso/casos/exportacion');
    AfirmarRechazo(anonima, 401, 'AUTHENTICATION_NOT_CONFIGURED', persona);
    const desconocida = await ConIdentidad('dev-no-registrada')
      .get('/api/proceso/casos/exportacion');
    AfirmarRechazo(desconocida, 401, 'UNAUTHORIZED', persona);
  });

  test('la consolidación de otra oficina no entrega el libro', async () => {
    const ajena = await ConIdentidad('dev-oficina-504')
      .get('/api/reporteria/oficina/consolidacion')
      .query({ establecimientoId: 1100102 });
    AfirmarRechazo(ajena, 403, 'FORBIDDEN', persona);
    const establecimiento = await ConIdentidad('dev-establecimiento-unico')
      .get('/api/reporteria/oficina/consolidacion');
    AfirmarRechazo(establecimiento, 403, 'FORBIDDEN', persona);
    const regional = await ConIdentidad('dev-region-brunca')
      .get('/api/reporteria/oficina/consolidacion');
    AfirmarRechazo(regional, 403, 'FORBIDDEN', persona);
  });
});
