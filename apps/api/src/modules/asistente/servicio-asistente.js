/*
 * Autora y responsable del proyecto: Sarah Priscilla Quesada Chaves
 * Creación: 2026-12-10. Paso 7.3.1 del agente SQL (RF-105 a RF-111, RNF-003).
 */
'use strict';

const crypto = require('crypto');
const { CAPABILITY } = require('../../infrastructure/auth/capabilities');
const { ExigirCapacidad } = require('../../infrastructure/auth/authorization-policy');
const { ErrorValidacion, ErrorInfraestructura } = require('../../common/errors');
const { ID_CONVERSACION } = require('./memoria-conversacional');
const { ValidarVisualizacion } = require('./visualizacion-asistente');

/*
  Servicio del asistente conversacional.
  - Vuelve a exigir assistant.query, como cada servicio de SIA.
  - Acepta solo { pregunta, conversacion_id? }. Rol, ámbito, capacidades, establecimiento o
    memoria en el cuerpo se rechazan: el ámbito sale de req.acceso, nunca del navegador.
  - Paso 8.1: con memoria habilitada, recupera la conversación del mismo principal y huella de
    acceso, envía la porción seleccionada ligada al contexto firmado y aplica la propuesta del
    agente solo sobre la misma versión. El estado nunca viaja al navegador.
  - Emite el contexto firmado, llama al servicio Python y filtra la respuesta.
  - Registra un evento de auditoría sin la pregunta ni las filas.
  - Paso 8.3: si hay sellador, cada respuesta lleva exportacion { sello, emitido }: un HMAC sobre su
    contenido exportable, el principal y la huella del acceso. Las descargas lo verifican.
*/

const MAX_PREGUNTA = 2000;
const NO_CONFIGURADO = 'El Asistente de datos no está disponible en este entorno.';

// Campos que el navegador recibe. technical y sql solo con detalle técnico habilitado
const CAMPOS_PUBLICOS = Object.freeze([
  'contract_version', 'request_id', 'created_at', 'status', 'message', 'table', 'notes',
  'sources', 'databases', 'autocorrection', 'answer_mode', 'authorization', 'total_seconds',
  'consulta_interpretada'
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
  const extras = Object.keys(cuerpo).filter((clave) => clave !== 'pregunta' && clave !== 'conversacion_id');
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
  Propósito: identificador opaco de conversación enviado por el navegador (opcional)
  Solo indica qué conversación continuar; el servidor comprueba dueño y huella
*/
function LeerConversacion(cuerpo) {
  const valor = cuerpo.conversacion_id;
  if (valor === undefined || valor === null) {
    return null;
  }
  if (typeof valor !== 'string' || !ID_CONVERSACION.test(valor)) {
    throw new ErrorValidacion('El identificador de conversación no es válido.');
  }
  return valor;
}

function Referencia(id) {
  return crypto.createHash('sha256').update(`sia-asistente-conversacion:${id}`, 'utf8').digest('hex').slice(0, 12);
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
  // Paso 8.2: la visualización solo pasa si cada referencia existe en la tabla autorizada que se envía
  if (respuesta.visualization !== undefined && respuesta.status === 'exito' && respuesta.table) {
    const visualizacion = ValidarVisualizacion(respuesta.visualization, respuesta.table);
    if (visualizacion) {
      salida.visualization = visualizacion;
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
  const memoria = dependencias.memoria || null;
  const sellador = dependencias.sellador || null;
  const exponerTecnico = dependencias.exponerTecnico === true;
  const nuevoId = dependencias.nuevoId || (() => crypto.randomUUID());
  const reloj = dependencias.reloj || (() => Date.now());

  async function Consultar(acceso, cuerpo) {
    ExigirCapacidad(acceso, CAPABILITY.ASSISTANT_QUERY);
    const pregunta = LeerPregunta(cuerpo);
    const conversacionId = LeerConversacion(cuerpo);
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
    // Paso 8.1: conversación del mismo principal y la misma huella de acceso
    let conversacion = null;
    let motivo = null;
    let versionBase = null;
    let seleccion = null;
    if (memoria) {
      ({ conversacion, motivo } = memoria.Obtener(acceso, conversacionId));
      if (!conversacion) {
        conversacion = memoria.Crear(acceso);
      }
      versionBase = memoria.Reservar(conversacion);
      seleccion = memoria.Seleccionar(conversacion);
      evento.conversacion = Referencia(conversacion.id);
      evento.versionMemoria = versionBase;
      evento.estadosMemoria = seleccion ? seleccion.estados : 0;
      evento.aclaracionPendiente = Boolean(seleccion && seleccion.aclaracion);
    }
    let respuesta;
    let decision = null;
    try {
      const token = emisor.Emitir(acceso, {
        pregunta,
        solicitudId,
        conversacion: conversacion
          ? { id: conversacion.id, version: versionBase, memoriaSha256: seleccion ? seleccion.sha256 : null }
          : undefined
      });
      respuesta = await cliente.Consultar({ token, solicitudId, pregunta, memoria: seleccion ? seleccion.texto : undefined });
      if (conversacion) {
        decision = memoria.Aplicar(conversacion, versionBase, respuesta.memoria);
      }
    } catch (error) {
      if (logger) {
        logger.warn('asistente.consulta', {
          ...evento, estado: 'no_disponible', codigo: error.code || 'ERROR', duracionMs: reloj() - inicio
        });
      }
      throw error;
    } finally {
      if (conversacion) {
        memoria.Liberar(conversacion);
      }
    }
    if (logger) {
      const tabla = respuesta.table;
      const propuesta = respuesta.memoria && typeof respuesta.memoria === 'object' ? respuesta.memoria : null;
      const medicion = propuesta && propuesta.medicion ? propuesta.medicion : null;
      logger.info('asistente.consulta', {
        ...evento,
        estado: respuesta.status,
        autorizacion: respuesta.authorization ? respuesta.authorization.estado : null,
        filas: tabla && Number.isInteger(tabla.row_count) ? tabla.row_count : 0,
        ...(conversacion ? {
          tipoInteraccion: propuesta ? propuesta.tipo : null,
          tokensMemoria: medicion && Number.isInteger(medicion.tokens_estimados) ? medicion.tokens_estimados : 0,
          decisionMemoria: decision,
          motivoMemoria: propuesta ? propuesta.motivo : null
        } : {}),
        duracionMs: reloj() - inicio
      });
    }
    const salida = { solicitud_id: solicitudId, ...FiltrarRespuesta(respuesta, exponerTecnico) };
    if (conversacion) {
      // El estado se queda en el servidor; el navegador solo recibe el identificador opaco
      salida.conversacion = {
        id: conversacion.id,
        reiniciada: conversacionId !== null && motivo !== 'vigente',
        motivo: conversacionId !== null && motivo !== 'vigente' ? motivo : null
      };
    }
    if (sellador) {
      // Paso 8.3: nada se guarda en el servidor; el sello permite verificar la respuesta al descargarla
      salida.exportacion = sellador.Sellar(acceso, pregunta, salida);
    }
    return salida;
  }

  /*
    Propósito: Nueva conversación o salida (Paso 8.1). No revela si la conversación existía
  */
  async function EliminarConversacion(acceso, id) {
    ExigirCapacidad(acceso, CAPABILITY.ASSISTANT_QUERY);
    if (typeof id !== 'string' || !ID_CONVERSACION.test(id)) {
      throw new ErrorValidacion('El identificador de conversación no es válido.');
    }
    if (memoria) {
      const eliminada = memoria.Eliminar(acceso, id);
      if (logger) {
        logger.info('asistente.conversacion', { principalId: acceso.principalId, conversacion: Referencia(id), eliminada });
      }
    }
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

  return { Consultar, Disponibilidad, EliminarConversacion };
}

module.exports = {
  MAX_PREGUNTA,
  CrearServicioAsistente,
  FiltrarRespuesta,
  LeerPregunta
};
