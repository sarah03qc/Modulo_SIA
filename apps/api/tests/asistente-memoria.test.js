'use strict';

/*
  Paso 8.1 del agente SQL: memoria conversacional temporal del Asistente de datos.
  Almacén en memoria del proceso (dueño, huella de acceso, TTL, límites, versiones),
  integración con el servicio y la ruta, y aislamiento entre usuarios. Sin servicio Python real.
*/

const crypto = require('crypto');
const request = require('supertest');
const { CrearAplicacion } = require('../src/app');
const { CargarConfiguracion } = require('../src/config/load-config');
const { EntornoValido } = require('./env-fixture');
const { BuscarPrincipalDesarrollo } = require('../src/infrastructure/auth/development-access');
const { CrearContextoUsuario } = require('../src/infrastructure/auth/user-context');
const { CrearEmisorContexto, Sha256Hex } = require('../src/modules/asistente/contexto-asistente');
const { CrearServicioAsistente } = require('../src/modules/asistente/servicio-asistente');
const { CrearAlmacenConversaciones, CONTRATO_MEMORIA } = require('../src/modules/asistente/memoria-conversacional');

function Contexto(principalId) {
  return CrearContextoUsuario(BuscarPrincipalDesarrollo(principalId));
}

function Decodificar(token) {
  return JSON.parse(Buffer.from(token.split('.')[1], 'base64url').toString('utf8'));
}

function Estado(resuelta, extra = {}) {
  return {
    pregunta: resuelta, resuelta, comprobado: { fuentes: ['caso_ai'], conteo: 'COUNT(*)' },
    resultado: { filas: 1, truncado: false, vacio: false }, ...extra
  };
}

function Propuesta(conversacion, accion = 'actualizar', extra = {}) {
  return {
    contrato: CONTRATO_MEMORIA, accion, tipo: 'independiente', aclaracion_pendiente: 'descartar',
    conversacion, motivo: 'exito', estado: accion === 'actualizar' ? Estado('¿Cuántos casos activos hay en Central Sur?') : undefined,
    medicion: { tokens_estimados: 120 }, ...extra
  };
}

function Reloj(inicio = 1765152000000) {
  const reloj = () => reloj.ahora;
  reloj.ahora = inicio;
  return reloj;
}

function Ids() {
  let n = 0;
  return () => `conversacion-${String(++n).padStart(4, '0')}`;
}

describe('almacén de conversaciones', () => {
  test('crea, recupera y aísla por principal y huella de acceso', () => {
    const almacen = CrearAlmacenConversaciones({ nuevoId: Ids() });
    const hatillo = Contexto('dev-oficina-hatillo');
    const c = almacen.Crear(hatillo);
    expect(almacen.Obtener(hatillo, c.id).motivo).toBe('vigente');
    expect(almacen.Obtener(Contexto('dev-nacional'), c.id)).toEqual({ conversacion: null, motivo: 'ajena' });
    expect(almacen.Obtener(hatillo, c.id).conversacion).toBe(c);           // la ajena no la toca
    expect(almacen.Obtener(hatillo, 'no-existe-0001').motivo).toBe('expirada');
    // mismo principal con otro ámbito o capacidades: la memoria se elimina
    const otroAmbito = { ...hatillo, localOfficeId: 102 };
    expect(almacen.Obtener(otroAmbito, c.id).motivo).toBe('permisos_cambiados');
    expect(almacen.Obtener(hatillo, c.id).motivo).toBe('expirada');
    const c2 = almacen.Crear(hatillo);
    const sinCapacidad = { ...hatillo, capabilities: Object.freeze(hatillo.capabilities.filter((x) => x !== 'case.read')) };
    expect(almacen.Obtener(sinCapacidad, c2.id).motivo).toBe('permisos_cambiados');
  });

  test('expira por inactividad y respeta los límites por principal y globales', () => {
    const reloj = Reloj();
    const almacen = CrearAlmacenConversaciones({ reloj, nuevoId: Ids(), ttlMs: 1000, maxPorPrincipal: 2, maxGlobal: 3 });
    const acceso = Contexto('dev-nacional');
    const a = almacen.Crear(acceso);
    reloj.ahora += 1001;
    expect(almacen.Obtener(acceso, a.id).motivo).toBe('expirada');
    const b = almacen.Crear(acceso);
    reloj.ahora += 1;
    almacen.Crear(acceso);
    reloj.ahora += 1;
    almacen.Crear(acceso);                                                   // desplaza la más antigua del principal
    expect(almacen.Obtener(acceso, b.id).motivo).toBe('expirada');
    almacen.Crear(Contexto('dev-oficina-hatillo'));
    almacen.Crear(Contexto('dev-region-brunca'));
    expect(almacen.Tamano()).toBe(3);
  });

  test('aplica propuestas solo sobre la misma versión y conversación', () => {
    const almacen = CrearAlmacenConversaciones({ nuevoId: Ids() });
    const acceso = Contexto('dev-nacional');
    const c = almacen.Crear(acceso);
    expect(almacen.Seleccionar(c)).toBeNull();
    const v0 = almacen.Reservar(c);
    expect(() => almacen.Reservar(c)).toThrow(expect.objectContaining({ status: 409 }));
    expect(almacen.Aplicar(c, v0, Propuesta({ id: c.id, version: v0 }))).toBe('actualizada');
    almacen.Liberar(c);
    expect(almacen.Aplicar(c, v0, Propuesta({ id: c.id, version: v0 }))).toBe('descartada_version');
    expect(almacen.Aplicar(c, 1, Propuesta({ id: 'otra-conversacion', version: 1 }))).toBe('descartada_conversacion');
    expect(almacen.Aplicar(c, 1, { accion: 'actualizar' })).toBe('sin_propuesta');
    const seleccion = almacen.Seleccionar(c);
    expect(seleccion.sha256).toBe(Sha256Hex(seleccion.texto));
    expect(JSON.parse(seleccion.texto)).toEqual({ contrato: CONTRATO_MEMORIA, estados: [expect.objectContaining({ turno: 1 })], aclaracion: null });
    // respuesta tardía de una conversación eliminada: no restaura nada
    const v1 = almacen.Reservar(c);
    expect(almacen.Eliminar(Contexto('dev-oficina-hatillo'), c.id)).toBe(false);
    expect(almacen.Eliminar(acceso, c.id)).toBe(true);
    expect(almacen.Aplicar(c, v1, Propuesta({ id: c.id, version: v1 }))).toBe('descartada_conversacion_eliminada');
    almacen.Liberar(c);
    expect(almacen.Obtener(acceso, c.id).motivo).toBe('expirada');
  });

  test('las aclaraciones se guardan aparte, vencen y no reemplazan el último estado válido', () => {
    const reloj = Reloj();
    const almacen = CrearAlmacenConversaciones({ reloj, nuevoId: Ids(), vidaAclaracionMs: 1000 });
    const c = almacen.Crear(Contexto('dev-nacional'));
    almacen.Aplicar(c, 0, Propuesta({ id: c.id, version: 0 }));
    const aclaracion = { pregunta: '¿Cuántos niños hay?', aclaracion: '¿Activos o todos?' };
    expect(almacen.Aplicar(c, 1, Propuesta({ id: c.id, version: 1 }, 'aclaracion', { aclaracion }))).toBe('aclaracion_pendiente');
    let memoria = JSON.parse(almacen.Seleccionar(c).texto);
    expect(memoria.estados).toHaveLength(1);
    expect(memoria.aclaracion).toEqual({ turno: 2, ...aclaracion });
    // rechazo o error: conserva el estado; la aclaración se descarta si el agente lo indica
    expect(almacen.Aplicar(c, 2, Propuesta({ id: c.id, version: 2 }, 'conservar', { aclaracion_pendiente: 'mantener' }))).toBe('conservada');
    expect(JSON.parse(almacen.Seleccionar(c).texto).aclaracion).not.toBeNull();
    reloj.ahora += 1001;
    memoria = JSON.parse(almacen.Seleccionar(c).texto);
    expect(memoria.aclaracion).toBeNull();
    expect(memoria.estados).toHaveLength(1);
  });

  test('cincuenta turnos simulados mantienen la memoria acotada', () => {
    const almacen = CrearAlmacenConversaciones({ nuevoId: Ids() });
    const c = almacen.Crear(Contexto('dev-nacional'));
    const tamanos = [];
    for (let turno = 0; turno < 50; turno += 1) {
      const version = almacen.Reservar(c);
      const estado = Estado(`Consulta ${turno} `.padEnd(40 + (turno % 9) * 30, 'x'));
      almacen.Aplicar(c, version, Propuesta({ id: c.id, version }, 'actualizar', { estado }));
      almacen.Liberar(c);
      tamanos.push(Buffer.byteLength(almacen.Seleccionar(c).texto));
    }
    expect(c.estados).toHaveLength(3);
    expect(c.version).toBe(50);
    expect(Math.max(...tamanos)).toBeLessThan(12000);
    expect(Math.max(...tamanos.slice(10))).toBeLessThan(Math.min(...tamanos.slice(10)) * 3);
  });
});

function Modulo(opciones = {}) {
  const { privateKey } = crypto.generateKeyPairSync('ed25519');
  const emisor = CrearEmisorContexto({ clavePrivada: privateKey, nodeEnv: 'test', periodoSidinacc: 2026 });
  const memoria = opciones.sinMemoria ? null : CrearAlmacenConversaciones({ nuevoId: Ids() });
  const llamadas = [];
  const cliente = {
    Consultar: jest.fn(async (solicitud) => {
      llamadas.push({ ...solicitud, claim: Decodificar(solicitud.token).conversacion });
      const claim = Decodificar(solicitud.token).conversacion;
      if (opciones.retener) {
        await opciones.retener;
      }
      return {
        status: 'exito', message: 'Hay 7 casos.', authorization: { estado: 'concedida' },
        consulta_interpretada: 'Casos activos de Central Sur, por oficina local',
        memoria: claim ? Propuesta({ id: claim.id, version: claim.version }) : undefined
      };
    }),
    Disponible: jest.fn(async () => true)
  };
  const logger = { error: jest.fn(), warn: jest.fn(), info: jest.fn() };
  let n = 0;
  const servicio = CrearServicioAsistente({ emisor, cliente, memoria, logger, nuevoId: () => `solicitud-${String(++n).padStart(4, '0')}` });
  return { servicio, memoria, cliente, llamadas, logger };
}

describe('servicio con memoria conversacional', () => {
  test('la primera pregunta crea la conversación; la siguiente envía la memoria ligada a la firma', async () => {
    const { servicio, llamadas, logger } = Modulo();
    const acceso = Contexto('dev-nacional');
    const primera = await servicio.Consultar(acceso, { pregunta: '¿Cuántos casos activos hay en Central Sur?' });
    expect(primera.conversacion).toEqual({ id: 'conversacion-0001', reiniciada: false, motivo: null });
    expect(primera).not.toHaveProperty('memoria');
    expect(llamadas[0].memoria).toBeUndefined();
    expect(llamadas[0].claim).toEqual({ id: 'conversacion-0001', version: 0, memoria_sha256: null });
    const segunda = await servicio.Consultar(acceso, { pregunta: 'Ahora por oficina local', conversacion_id: primera.conversacion.id });
    expect(llamadas[1].claim).toEqual({ id: 'conversacion-0001', version: 1, memoria_sha256: Sha256Hex(llamadas[1].memoria) });
    expect(JSON.parse(llamadas[1].memoria).estados[0].resuelta).toBe('¿Cuántos casos activos hay en Central Sur?');
    expect(segunda.consulta_interpretada).toBe('Casos activos de Central Sur, por oficina local');
    const evento = logger.info.mock.calls.at(-1)[1];
    expect(evento).toMatchObject({ versionMemoria: 1, estadosMemoria: 1, decisionMemoria: 'actualizada', tokensMemoria: 120 });
    expect(JSON.stringify(logger.info.mock.calls)).not.toContain('Central Sur');      // sin contenido de memoria
    expect(evento.conversacion).not.toBe('conversacion-0001');
  });

  test('el navegador no puede enviar memoria ni reutilizar la conversación de otro usuario', async () => {
    const { servicio, llamadas } = Modulo();
    const nacional = await servicio.Consultar(Contexto('dev-nacional'), { pregunta: 'Casos activos de Central Sur' });
    for (const cuerpo of [
      { pregunta: 'q', memoria: '{}' }, { pregunta: 'q', estado: {} }, { pregunta: 'q', conversacion_id: 'x' },
      { pregunta: 'q', conversacion_id: 7 }
    ]) {
      await expect(servicio.Consultar(Contexto('dev-nacional'), cuerpo)).rejects.toMatchObject({ status: 400 });
    }
    const ajena = await servicio.Consultar(Contexto('dev-establecimiento-unico'), { pregunta: '¿Y esos?', conversacion_id: nacional.conversacion.id });
    expect(ajena.conversacion).toMatchObject({ reiniciada: true, motivo: 'ajena' });
    expect(ajena.conversacion.id).not.toBe(nacional.conversacion.id);
    expect(llamadas.at(-1).memoria).toBeUndefined();
  });

  test('un cambio de ámbito o capacidades invalida la conversación anterior', async () => {
    const { servicio, llamadas } = Modulo();
    const acceso = Contexto('dev-region-central-sur');
    const r = await servicio.Consultar(acceso, { pregunta: 'Casos activos' });
    const otraRegion = await servicio.Consultar({ ...acceso, regionId: 5 }, { pregunta: '¿Y por oficina?', conversacion_id: r.conversacion.id });
    expect(otraRegion.conversacion).toMatchObject({ reiniciada: true, motivo: 'permisos_cambiados' });
    expect(llamadas.at(-1).memoria).toBeUndefined();
  });

  test('una pregunta en curso bloquea otra de la misma conversación y Nueva conversación descarta la respuesta tardía', async () => {
    let soltar;
    const retener = new Promise((resolve) => { soltar = resolve; });
    const { servicio, memoria } = Modulo({ retener });
    const acceso = Contexto('dev-nacional');
    const c = memoria.Crear(acceso);
    const enCurso = servicio.Consultar(acceso, { pregunta: 'Casos activos', conversacion_id: c.id });
    await expect(servicio.Consultar(acceso, { pregunta: 'Otra', conversacion_id: c.id })).rejects.toMatchObject({ status: 409 });
    await servicio.EliminarConversacion(acceso, c.id);
    soltar();
    await enCurso;
    expect(memoria.Obtener(acceso, c.id).motivo).toBe('expirada');
    expect(c.estados).toHaveLength(0);
  });

  test('con la memoria desactivada cada pregunta es independiente', async () => {
    const { servicio, llamadas } = Modulo({ sinMemoria: true });
    const r = await servicio.Consultar(Contexto('dev-nacional'), { pregunta: 'q', conversacion_id: 'conversacion-0001' });
    expect(r).not.toHaveProperty('conversacion');
    expect(llamadas[0].claim).toBeUndefined();
    expect(llamadas[0].memoria).toBeUndefined();
  });
});

describe('rutas de conversación', () => {
  function App() {
    const modulo = Modulo();
    const config = CargarConfiguracion(EntornoValido());
    const app = CrearAplicacion({
      config,
      databases: { sia: { Sondear: jest.fn() } },
      adapter: { ComprobarDisponibilidad: jest.fn(async () => ({ available: true, readOnly: true })) },
      asistente: { servicio: modulo.servicio, configurado: true },
      logger: { error: jest.fn(), warn: jest.fn(), info: jest.fn() }
    });
    return { app, ...modulo };
  }

  test('DELETE exige la capacidad y responde 204 sin revelar si existía', async () => {
    const { app, memoria } = App();
    const c = memoria.Crear(Contexto('dev-nacional'));
    await request(app).delete(`/api/asistente/conversaciones/${c.id}`).set('Authorization', 'Bearer dev-sin-capacidades').expect(403);
    await request(app).delete(`/api/asistente/conversaciones/${c.id}`).set('Authorization', 'Bearer dev-oficina-hatillo').expect(204);
    expect(memoria.Tamano()).toBe(1);
    await request(app).delete(`/api/asistente/conversaciones/${c.id}`).set('Authorization', 'Bearer dev-nacional').expect(204);
    expect(memoria.Tamano()).toBe(0);
    await request(app).delete('/api/asistente/conversaciones/x').set('Authorization', 'Bearer dev-nacional').expect(400);
  });

  test('POST continúa la conversación con el identificador opaco', async () => {
    const { app, llamadas } = App();
    const primera = await request(app).post('/api/asistente/consultas').set('Authorization', 'Bearer dev-nacional')
      .send({ pregunta: 'Casos activos de Central Sur' }).expect(200);
    await request(app).post('/api/asistente/consultas').set('Authorization', 'Bearer dev-nacional')
      .send({ pregunta: 'Ahora por oficina', conversacion_id: primera.body.conversacion.id }).expect(200);
    expect(llamadas[1].claim.version).toBe(1);
    expect(primera.body).not.toHaveProperty('memoria');
  });
});
