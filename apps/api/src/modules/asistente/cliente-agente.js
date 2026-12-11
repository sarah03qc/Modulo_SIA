/*
 * Autora y responsable del proyecto: Sarah Priscilla Quesada Chaves
 * Creación: 2026-12-10. Paso 7.3.1 del agente SQL.
 */
'use strict';

const { ErrorHttp, ErrorInfraestructura } = require('../../common/errors');

/*
  Cliente HTTP del servicio Python del agente SQL.
  Solo red local: la configuración rechaza otro host. El navegador nunca llega a Python.
  Errores del servicio se traducen a mensajes genéricos; el cuerpo de Python
  no se copia a la bitácora.
*/

class ErrorTiempoAgente extends ErrorHttp {
  constructor() {
    super(504, 'ASSISTANT_TIMEOUT', 'El Asistente de datos no respondió a tiempo. No se mostró ningún resultado.');
  }
}

const NO_DISPONIBLE = 'El Asistente de datos no está disponible en este momento.';

/*
  Propósito: crear el cliente
  Entrada: url base (http://127.0.0.1:puerto), tiempo máximo y fetch opcional (pruebas)
  Salida: { Consultar({ token, solicitudId, pregunta, memoria? }) } que resuelve con la respuesta del agente
*/
function CrearClienteAgente(opciones) {
  const base = opciones.url.replace(/\/+$/, '');
  const tiempoMaximo = opciones.timeoutMs;
  const fetchImpl = opciones.fetchImpl || globalThis.fetch;

  async function Consultar(solicitud) {
    const control = new AbortController();
    const temporizador = setTimeout(() => control.abort(), tiempoMaximo);
    let respuesta;
    try {
      respuesta = await fetchImpl(`${base}/v1/consultas`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Authorization: `SIA-Contexto ${solicitud.token}`,
          'X-Solicitud-Id': solicitud.solicitudId
        },
        body: JSON.stringify(solicitud.memoria === undefined
          ? { pregunta: solicitud.pregunta, solicitud_id: solicitud.solicitudId }
          : { pregunta: solicitud.pregunta, solicitud_id: solicitud.solicitudId, memoria: solicitud.memoria }),
        signal: control.signal
      });
    } catch (error) {
      if (error && error.name === 'AbortError') {
        throw new ErrorTiempoAgente();
      }
      throw new ErrorInfraestructura(NO_DISPONIBLE);
    } finally {
      clearTimeout(temporizador);
    }
    let datos = null;
    try {
      datos = await respuesta.json();
    } catch {
      datos = null;
    }
    // 200 con respuesta, o 401 con estado contexto_invalido; lo demás es indisponibilidad
    const valida = datos && typeof datos === 'object' && datos.respuesta && typeof datos.respuesta === 'object'
      && typeof datos.respuesta.status === 'string';
    if (!valida || (respuesta.status !== 200 && respuesta.status !== 401)) {
      throw new ErrorInfraestructura(NO_DISPONIBLE);
    }
    return datos.respuesta;
  }

  /*
    Propósito: saber si el servicio Python responde, sin llamar al modelo ni a SQL Server
    Salida: true solo con 200 de /v1/salud en 3 segundos como máximo
  */
  async function Disponible() {
    const control = new AbortController();
    const temporizador = setTimeout(() => control.abort(), 3000);
    try {
      const respuesta = await fetchImpl(`${base}/v1/salud`, { signal: control.signal });
      return respuesta.status === 200;
    } catch {
      return false;
    } finally {
      clearTimeout(temporizador);
    }
  }

  return { Consultar, Disponible };
}

module.exports = {
  CrearClienteAgente,
  ErrorTiempoAgente
};
