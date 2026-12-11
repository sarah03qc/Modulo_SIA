'use strict';

/*
  Paso 7.3.1 del agente SQL: capacidad assistant.query, contexto firmado Node → Python
  y ruta interna POST /api/asistente/consultas. Sin servicio Python real: el cliente es un doble.
*/

const crypto = require('crypto');
const request = require('supertest');
const { CrearAplicacion } = require('../src/app');
const { CargarConfiguracion } = require('../src/config/load-config');
const { EntornoValido } = require('./env-fixture');
const { CAPABILITY, ROLE_CAPABILITIES } = require('../src/infrastructure/auth/capabilities');
const { BuscarPrincipalDesarrollo } = require('../src/infrastructure/auth/development-access');
const { CrearContextoUsuario } = require('../src/infrastructure/auth/user-context');
const {
  CrearEmisorContexto, HuellaCatalogoCapacidades, Sha256Hex, VIDA_SEGUNDOS
} = require('../src/modules/asistente/contexto-asistente');
const { CrearServicioAsistente, FiltrarRespuesta } = require('../src/modules/asistente/servicio-asistente');
const { CrearClienteAgente } = require('../src/modules/asistente/cliente-agente');
const { CrearServicioProceso } = require('../src/modules/proceso-interdisciplinario/servicio-proceso');

const RESPUESTA_AGENTE = {
  contract_version: '7.3',
  request_id: 'r1',
  status: 'exito',
  message: 'Hay 7 casos.',
  table: { columns: ['n'], rows: [{ n: 7 }], row_count: 1, truncated: false, max_rows: 200 },
  notes: [],
  authorization: { estado: 'concedida', nivel: 'OFICINA_LOCAL' },
  sql: 'SELECT COUNT(*) AS n FROM SIA_CENCINAI.dbo.caso_ai AS t1',
  technical: { code: null, sql_ejecutado: 'SELECT ...' }
};

function Contexto(principalId) {
  return CrearContextoUsuario(BuscarPrincipalDesarrollo(principalId));
}

function Claves() {
  return crypto.generateKeyPairSync('ed25519');
}

function Decodificar(token) {
  const [encabezado, cuerpo, firma] = token.split('.');
  return {
    encabezado: JSON.parse(Buffer.from(encabezado, 'base64url').toString('utf8')),
    cuerpo: JSON.parse(Buffer.from(cuerpo, 'base64url').toString('utf8')),
    entrada: Buffer.from(`${encabezado}.${cuerpo}`, 'ascii'),
    firma: Buffer.from(firma, 'base64url')
  };
}

function CrearAplicacionAsistente(modulo, configOverrides = {}) {
  const config = { ...CargarConfiguracion(EntornoValido()), ...configOverrides };
  const logger = { error: jest.fn(), warn: jest.fn(), info: jest.fn() };
  const app = CrearAplicacion({
    config,
    databases: { sia: { Sondear: jest.fn() } },
    adapter: { ComprobarDisponibilidad: jest.fn(async () => ({ available: true, readOnly: true })) },
    asistente: modulo,
    logger
  });
  return { app, logger };
}

function ModuloConDobles(opciones = {}) {
  const { privateKey } = Claves();
  const emisor = CrearEmisorContexto({ clavePrivada: privateKey, nodeEnv: 'test', periodoSidinacc: 2026 });
  const cliente = {
    Consultar: jest.fn(async () => opciones.respuesta || RESPUESTA_AGENTE),
    Disponible: jest.fn(async () => opciones.disponible !== false)
  };
  const logger = { error: jest.fn(), warn: jest.fn(), info: jest.fn() };
  const servicio = CrearServicioAsistente({
    emisor, cliente, logger, exponerTecnico: opciones.exponerTecnico === true, nuevoId: () => 'solicitud-0001'
  });
  return { modulo: { servicio, configurado: true }, cliente, logger };
}

describe('capacidad assistant.query', () => {
  test('se concede a los cuatro niveles y solo abre la operación de preguntar', () => {
    expect(CAPABILITY.ASSISTANT_QUERY).toBe('assistant.query');
    for (const nivel of Object.keys(ROLE_CAPABILITIES)) {
      expect(ROLE_CAPABILITIES[nivel]).toContain('assistant.query');
    }
    expect(Contexto('dev-sin-capacidades').capabilities).not.toContain('assistant.query');
  });
});

describe('contexto firmado', () => {
  test('copia req.acceso sin ampliarlo, liga la pregunta y vive 60 segundos', () => {
    const { privateKey, publicKey } = Claves();
    const emisor = CrearEmisorContexto({
      clavePrivada: privateKey, nodeEnv: 'development', periodoSidinacc: 2026, reloj: () => 1765152000000
    });
    const acceso = Contexto('dev-oficina-hatillo');
    const token = emisor.Emitir(acceso, { pregunta: '¿Cuántos casos?', solicitudId: 'solicitud-0001' });
    const { encabezado, cuerpo, entrada, firma } = Decodificar(token);
    expect(encabezado).toEqual({ alg: 'EdDSA', typ: 'sia-agente-ctx+jws', kid: emisor.kid });
    expect(crypto.verify(null, entrada, publicKey, firma)).toBe(true);
    expect(cuerpo.exp - cuerpo.iat).toBe(VIDA_SEGUNDOS);
    expect(cuerpo).toMatchObject({
      contrato: 'sia-agente-autorizacion/1', aud: 'sia-agente-sql', iss: 'sia-api', jti: 'solicitud-0001',
      entorno: 'desarrollo', pregunta_sha256: Sha256Hex('¿Cuántos casos?'),
      datos: { periodoSidinacc: 2026 }, politica: { catalogoCapacidades: HuellaCatalogoCapacidades() }
    });
    expect(cuerpo.acceso).toEqual({
      nivel: 'OFICINA_LOCAL', regionId: 1, oficinaLocalId: 101, establecimientoIds: null,
      ambitoConfirmado: true, roles: ['OFICINA_LOCAL'], capacidades: [...acceso.capabilities]
    });
    // Seudónimo, no el identificador interno
    expect(JSON.stringify(cuerpo)).not.toContain('dev-oficina-hatillo');
  });

  test('una alteración del contenido invalida la firma', () => {
    const { privateKey, publicKey } = Claves();
    const emisor = CrearEmisorContexto({ clavePrivada: privateKey, nodeEnv: 'test', periodoSidinacc: 2026 });
    const token = emisor.Emitir(Contexto('dev-establecimiento-unico'), { pregunta: 'q', solicitudId: 'solicitud-0002' });
    const [encabezado, cuerpo, firma] = token.split('.');
    const alterado = JSON.parse(Buffer.from(cuerpo, 'base64url').toString('utf8'));
    alterado.acceso.nivel = 'NACIONAL';
    const nuevo = Buffer.from(JSON.stringify(alterado)).toString('base64url');
    expect(crypto.verify(null, Buffer.from(`${encabezado}.${nuevo}`), publicKey, Buffer.from(firma, 'base64url'))).toBe(false);
  });

  test('no emite para ámbito sin confirmar, sin capacidad ni con una clave que no sea Ed25519', () => {
    const { privateKey } = Claves();
    const emisor = CrearEmisorContexto({ clavePrivada: privateKey, nodeEnv: 'test', periodoSidinacc: 2026 });
    expect(() => emisor.Emitir(Contexto('dev-roles-heterogeneos'), { pregunta: 'q', solicitudId: 'solicitud-0003' })).toThrow();
    expect(() => emisor.Emitir(Contexto('dev-sin-capacidades'), { pregunta: 'q', solicitudId: 'solicitud-0004' })).toThrow();
    const rsa = crypto.generateKeyPairSync('rsa', { modulusLength: 2048 }).privateKey;
    expect(() => CrearEmisorContexto({ clavePrivada: rsa, nodeEnv: 'test', periodoSidinacc: 2026 })).toThrow();
    expect(() => CrearEmisorContexto({ clavePrivada: privateKey, nodeEnv: 'production', periodoSidinacc: 2026 })).toThrow();
  });
});

describe('POST /api/asistente/consultas', () => {
  test('sin sesión responde 401 y no llama al agente', async () => {
    const { modulo, cliente } = ModuloConDobles();
    const { app } = CrearAplicacionAsistente(modulo);
    const respuesta = await request(app).post('/api/asistente/consultas').send({ pregunta: 'q' });
    expect(respuesta.status).toBe(401);
    expect(cliente.Consultar).not.toHaveBeenCalled();
  });

  test.each(['dev-sin-capacidades', 'dev-roles-heterogeneos'])('%s recibe 403 sin llamar al agente', async (principal) => {
    const { modulo, cliente } = ModuloConDobles();
    const { app } = CrearAplicacionAsistente(modulo);
    const respuesta = await request(app).post('/api/asistente/consultas')
      .set('Authorization', `Bearer ${principal}`).send({ pregunta: 'q' });
    expect(respuesta.status).toBe(403);
    // El 403 no nombra la capacidad pedida (sin capacidades u ámbito sin confirmar)
    expect(respuesta.body.error.code).toBe('FORBIDDEN');
    expect(respuesta.body.error.message).not.toMatch(/assistant/);
    expect(cliente.Consultar).not.toHaveBeenCalled();
  });

  test('el ámbito enviado por el navegador se rechaza; nunca se reenvía', async () => {
    const { modulo, cliente } = ModuloConDobles();
    const { app } = CrearAplicacionAsistente(modulo);
    for (const cuerpo of [
      { pregunta: 'q', nivel: 'NACIONAL' },
      { pregunta: 'q', regionId: 5 },
      { pregunta: 'q', capacidades: ['case.read'] },
      { pregunta: '' },
      { pregunta: 'x'.repeat(2001) },
      { pregunta: 3 }
    ]) {
      const respuesta = await request(app).post('/api/asistente/consultas')
        .set('Authorization', 'Bearer dev-establecimiento-unico').send(cuerpo);
      expect(respuesta.status).toBe(400);
    }
    expect(cliente.Consultar).not.toHaveBeenCalled();
  });

  test('con capacidad firma el contexto de req.acceso, filtra lo técnico y audita sin la pregunta', async () => {
    const { modulo, cliente, logger } = ModuloConDobles();
    const { app } = CrearAplicacionAsistente(modulo);
    const respuesta = await request(app).post('/api/asistente/consultas')
      .set('Authorization', 'Bearer dev-oficina-hatillo')
      .set('X-Rol', 'NACIONAL')
      .send({ pregunta: '¿Cuántos casos activos hay?' });
    expect(respuesta.status).toBe(200);
    expect(respuesta.body).toMatchObject({ solicitud_id: 'solicitud-0001', status: 'exito', message: 'Hay 7 casos.' });
    expect(respuesta.body.technical).toBeUndefined();
    expect(respuesta.body.sql).toBeUndefined();
    const llamada = cliente.Consultar.mock.calls[0][0];
    expect(llamada.pregunta).toBe('¿Cuántos casos activos hay?');
    const { cuerpo } = Decodificar(llamada.token);
    expect(cuerpo.acceso.nivel).toBe('OFICINA_LOCAL');
    expect(cuerpo.acceso.oficinaLocalId).toBe(101);
    const evento = logger.info.mock.calls.find((c) => c[0] === 'asistente.consulta');
    expect(evento[1]).toMatchObject({ solicitudId: 'solicitud-0001', principalId: 'dev-oficina-hatillo', estado: 'exito', filas: 1 });
    expect(JSON.stringify(evento)).not.toContain('Cuántos');
  });

  test('sin configurar responde 503 después de autenticar y exigir la capacidad', async () => {
    const { app } = CrearAplicacionAsistente(undefined);
    const anonimo = await request(app).post('/api/asistente/consultas').send({ pregunta: 'q' });
    expect(anonimo.status).toBe(401);
    const respuesta = await request(app).post('/api/asistente/consultas')
      .set('Authorization', 'Bearer dev-nacional').send({ pregunta: 'q' });
    expect(respuesta.status).toBe(503);
    expect(JSON.stringify(respuesta.body)).not.toMatch(/127\.0\.0\.1|pem|clave/i);
  });

  test('el detalle técnico solo pasa con la opción explícita', () => {
    expect(FiltrarRespuesta(RESPUESTA_AGENTE, false)).not.toHaveProperty('technical');
    expect(FiltrarRespuesta(RESPUESTA_AGENTE, true)).toHaveProperty('sql');
    expect(FiltrarRespuesta({ ...RESPUESTA_AGENTE, usage: {}, interno: 1 }, true)).not.toHaveProperty('interno');
  });
});

describe('cliente del agente', () => {
  test('tiempo agotado responde 504 y caída del servicio 503', async () => {
    const lento = CrearClienteAgente({
      url: 'http://127.0.0.1:9', timeoutMs: 20,
      fetchImpl: (url, opciones) => new Promise((resolve, reject) => {
        opciones.signal.addEventListener('abort', () => reject(Object.assign(new Error('abort'), { name: 'AbortError' })));
      })
    });
    await expect(lento.Consultar({ token: 't', solicitudId: 's', pregunta: 'q' })).rejects.toMatchObject({ status: 504 });
    const caido = CrearClienteAgente({ url: 'http://127.0.0.1:9', timeoutMs: 1000, fetchImpl: async () => { throw new Error('ECONNREFUSED'); } });
    await expect(caido.Consultar({ token: 't', solicitudId: 's', pregunta: 'q' })).rejects.toMatchObject({ status: 503 });
    const raro = CrearClienteAgente({
      url: 'http://127.0.0.1:9', timeoutMs: 1000,
      fetchImpl: async () => ({ status: 500, json: async () => ({ error: 'ERROR_INTERNO' }) })
    });
    await expect(raro.Consultar({ token: 't', solicitudId: 's', pregunta: 'q' })).rejects.toMatchObject({ status: 503 });
  });

  test('envía el contexto en Authorization y acepta la respuesta 401 de contexto inválido', async () => {
    const fetchImpl = jest.fn(async () => ({ status: 401, json: async () => ({ respuesta: { status: 'contexto_invalido' } }) }));
    const cliente = CrearClienteAgente({ url: 'http://127.0.0.1:8765/', timeoutMs: 1000, fetchImpl });
    const respuesta = await cliente.Consultar({ token: 'tok', solicitudId: 'sol-00001', pregunta: 'q' });
    expect(respuesta.status).toBe('contexto_invalido');
    const [url, opciones] = fetchImpl.mock.calls[0];
    expect(url).toBe('http://127.0.0.1:8765/v1/consultas');
    expect(opciones.headers.Authorization).toBe('SIA-Contexto tok');
    expect(JSON.parse(opciones.body)).toEqual({ pregunta: 'q', solicitud_id: 'sol-00001' });
  });
});

describe('configuración', () => {
  test('el servicio Python solo se admite en la máquina local y exige la clave', () => {
    const base = EntornoValido();
    expect(CargarConfiguracion(base).assistant).toBeNull();
    const ok = CargarConfiguracion({ ...base, ASSISTANT_SERVICE_URL: 'http://127.0.0.1:8765', ASSISTANT_SIGNING_KEY_FILE: 'k.pem' });
    expect(ok.assistant).toEqual({
      serviceUrl: 'http://127.0.0.1:8765', signingKeyFile: 'k.pem', timeoutMs: 45000, technicalDetails: false,
      memory: { enabled: true, ttlMs: 1800000, maxStates: 3, maxConversations: 500 }
    });
    expect(() => CargarConfiguracion({ ...base, ASSISTANT_SERVICE_URL: 'http://10.0.0.5:8765', ASSISTANT_SIGNING_KEY_FILE: 'k.pem' })).toThrow();
    expect(() => CargarConfiguracion({ ...base, ASSISTANT_SERVICE_URL: 'http://127.0.0.1:8765' })).toThrow();
    expect(() => CargarConfiguracion({ ...base, ASSISTANT_SERVICE_URL: 'http://127.0.0.1:8765/v1', ASSISTANT_SIGNING_KEY_FILE: 'k.pem' })).toThrow();
  });
});

describe('Asistente de datos en la interfaz (Paso 8)', () => {
  test('el contexto de la aplicación informa assistant.query sin ampliarlo', () => {
    const proceso = CrearServicioProceso({});
    expect(proceso.ObtenerContexto(Contexto('dev-oficina-hatillo')).puedeUsarAsistente).toBe(true);
    expect(proceso.ObtenerContexto(Contexto('dev-establecimiento-unico')).puedeUsarAsistente).toBe(true);
    expect(proceso.ObtenerContexto(Contexto('dev-sin-capacidades')).puedeUsarAsistente).toBe(false);
    expect(proceso.ObtenerContexto(Contexto('dev-roles-heterogeneos')).puedeUsarAsistente).toBe(false);
  });

  test('disponibilidad: exige sesión y capacidad, y no revela configuración', async () => {
    const { modulo, cliente } = ModuloConDobles();
    const { app } = CrearAplicacionAsistente(modulo);
    expect((await request(app).get('/api/asistente/disponibilidad')).status).toBe(401);
    expect((await request(app).get('/api/asistente/disponibilidad')
      .set('Authorization', 'Bearer dev-sin-capacidades')).status).toBe(403);
    const ok = await request(app).get('/api/asistente/disponibilidad').set('Authorization', 'Bearer dev-nacional');
    expect(ok.status).toBe(200);
    expect(ok.body).toEqual({ disponible: true });
    expect(cliente.Consultar).not.toHaveBeenCalled();
    const caido = ModuloConDobles({ disponible: false });
    const otra = CrearAplicacionAsistente(caido.modulo).app;
    expect((await request(otra).get('/api/asistente/disponibilidad').set('Authorization', 'Bearer dev-nacional')).body)
      .toEqual({ disponible: false });
    const sinConfigurar = CrearAplicacionAsistente(undefined).app;
    expect((await request(sinConfigurar).get('/api/asistente/disponibilidad').set('Authorization', 'Bearer dev-nacional')).body)
      .toEqual({ disponible: false });
  });
});
