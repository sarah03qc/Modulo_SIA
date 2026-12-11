/*
 * Autora y responsable del proyecto: Sarah Priscilla Quesada Chaves
 * Creación: 2026-12-10. Paso 7.3.1 del agente SQL (RF-105 a RF-111, RNF-003).
 */
'use strict';

const crypto = require('crypto');
const { CAPABILITY } = require('../../infrastructure/auth/capabilities');
const { ExigirCapacidad } = require('../../infrastructure/auth/authorization-policy');
const { ErrorValidacion, ErrorInfraestructura } = require('../../common/errors');

/*
  Servicio del asistente conversacional.
  - Vuelve a exigir assistant.query, como cada servicio de SIA.
  - Acepta solo { pregunta }. Rol, ámbito, capacidades o establecimiento en el cuerpo
    se rechazan: el ámbito sale de req.acceso, nunca del navegador.
  - Emite el contexto firmado, llama al servicio Python y filtra la respuesta.
  - Registra un evento de auditoría sin la pregunta ni las filas.
*/

const MAX_PREGUNTA = 2000;
const NO_CONFIGURADO = 'El Asistente de datos no está disponible en este entorno.';

// Campos que el navegador recibe. technical y sql solo con detalle técnico habilitado
const CAMPOS_PUBLICOS = Object.freeze([
  'contract_version', 'request_id', 'created_at', 'status', 'message', 'table', 'notes',
  'sources', 'databases', 'autocorrection', 'answer_mode', 'authorization', 'total_seconds'
]);
const CAMPOS_TECNICOS = Object.freeze(['technical', 'sql']);

/*
  Propósito: validar el cuerpo de la solicitud
  Salida: pregunta normalizada. Cualquier otra clave produce 400
*/
function LeerPregunta(cuerpo) {
  if (!cuerpo || typeof cuerpo !== 'object' || Array.isArray(cuerpo)) {
    throw new ErrorValidacion('La solicitud debe incluir una pregunta.');
  }
  const extras = Object.keys(cuerpo).filter((clave) => clave !== 'pregunta');
  if (extras.length > 0) {
    // El ámbito no se negocia desde el cliente
    throw new ErrorValidacion('La solicitud solo admite el campo pregunta.');
  }
  if (typeof cuerpo.pregunta !== 'string') {
    throw new ErrorValidacion('La pregunta debe ser texto.');
  }
  const pregunta = cuerpo.pregunta.normalize('NFC').trim();
  if (pregunta.length === 0) {
    throw new ErrorValidacion('Escribe una pregunta.');
  }
  if (pregunta.length > MAX_PREGUNTA) {
    throw new ErrorValidacion(`La pregunta admite un máximo de ${MAX_PREGUNTA} caracteres.`);
  }
  return pregunta;
}

/*
  Propósito: dejar solo los campos públicos de la respuesta del agente
*/
function FiltrarRespuesta(respuesta, exponerTecnico) {
  const salida = {};
  const permitidos = exponerTecnico ? [...CAMPOS_PUBLICOS, ...CAMPOS_TECNICOS] : CAMPOS_PUBLICOS;
  for (const campo of permitidos) {
    if (Object.prototype.hasOwnProperty.call(respuesta, campo)) {
      salida[campo] = respuesta[campo];
    }
  }
  return salida;
}

/*
  Propósito: crear el servicio
  Entrada: emisor y cliente (null si el asistente no está configurado), registrador,
  exponerTecnico y generador de identificadores opcional
*/
function CrearServicioAsistente(dependencias) {
  const { emisor, cliente, logger } = dependencias;
  const exponerTecnico = dependencias.exponerTecnico === true;
  const nuevoId = dependencias.nuevoId || (() => crypto.randomUUID());
  const reloj = dependencias.reloj || (() => Date.now());

  async function Consultar(acceso, cuerpo) {
    ExigirCapacidad(acceso, CAPABILITY.ASSISTANT_QUERY);
    const pregunta = LeerPregunta(cuerpo);
    if (!emisor || !cliente) {
      throw new ErrorInfraestructura(NO_CONFIGURADO);
    }
    const solicitudId = nuevoId();
    const inicio = reloj();
    const evento = {
      solicitudId,
      principalId: acceso.principalId,
      capacidad: CAPABILITY.ASSISTANT_QUERY,
      nivel: acceso.accessLevel
    };
    let respuesta;
    try {
      const token = emisor.Emitir(acceso, { pregunta, solicitudId });
      respuesta = await cliente.Consultar({ token, solicitudId, pregunta });
    } catch (error) {
      if (logger) {
        logger.warn('asistente.consulta', {
          ...evento, estado: 'no_disponible', codigo: error.code || 'ERROR', duracionMs: reloj() - inicio
        });
      }
      throw error;
    }
    if (logger) {
      const tabla = respuesta.table;
      logger.info('asistente.consulta', {
        ...evento,
        estado: respuesta.status,
        autorizacion: respuesta.authorization ? respuesta.authorization.estado : null,
        filas: tabla && Number.isInteger(tabla.row_count) ? tabla.row_count : 0,
        duracionMs: reloj() - inicio
      });
    }
    return { solicitud_id: solicitudId, ...FiltrarRespuesta(respuesta, exponerTecnico) };
  }

  /*
    Propósito: informar si el Asistente de datos puede atender, para la interfaz
    Salida: { disponible }. No revela configuración, direcciones ni motivos técnicos
  */
  async function Disponibilidad(acceso) {
    ExigirCapacidad(acceso, CAPABILITY.ASSISTANT_QUERY);
    if (!emisor || !cliente || typeof cliente.Disponible !== 'function') {
      return { disponible: false };
    }
    return { disponible: await cliente.Disponible() };
  }

  return { Consultar, Disponibilidad };
}

module.exports = {
  MAX_PREGUNTA,
  CrearServicioAsistente,
  FiltrarRespuesta,
  LeerPregunta
};
