/*
 * Autora y responsable del proyecto: Sarah Priscilla Quesada Chaves
 * Creación: 2026-12-10. Paso 7.3.1 del agente SQL.
 */
'use strict';

const crypto = require('crypto');
const fs = require('fs');
const { CrearEmisorContexto } = require('./contexto-asistente');
const { CrearClienteAgente } = require('./cliente-agente');
const { CrearServicioAsistente } = require('./servicio-asistente');
const { CrearAlmacenConversaciones } = require('./memoria-conversacional');
const { HuellaCatalogoCapacidades } = require('./contexto-asistente');

/*
  Compone el módulo del asistente.
  Sin configuración (config.assistant null) el módulo existe y responde 503 después de
  autenticar y exigir la capacidad: no simula respuestas.
  La clave privada se lee del archivo indicado en ASSISTANT_SIGNING_KEY_FILE, fuera del repositorio.
*/
function CrearModuloAsistente(dependencias) {
  const { config, logger } = dependencias;
  const asistente = config && config.assistant;
  let emisor = dependencias.emisor || null;
  let cliente = dependencias.cliente || null;
  if (asistente && !emisor) {
    const clavePrivada = crypto.createPrivateKey(fs.readFileSync(asistente.signingKeyFile));
    emisor = CrearEmisorContexto({
      clavePrivada,
      nodeEnv: config.nodeEnv,
      periodoSidinacc: config.sidinaccPeriodId
    });
  }
  if (asistente && !cliente) {
    cliente = CrearClienteAgente({ url: asistente.serviceUrl, timeoutMs: asistente.timeoutMs });
  }
  // Paso 8.1: memoria conversacional temporal, propiedad de Node
  let memoria = dependencias.memoria || null;
  const configMemoria = asistente && asistente.memory;
  if (!memoria && configMemoria && configMemoria.enabled) {
    memoria = CrearAlmacenConversaciones({
      ttlMs: configMemoria.ttlMs,
      maxEstados: configMemoria.maxStates,
      maxGlobal: configMemoria.maxConversations,
      huellaPolitica: `${HuellaCatalogoCapacidades()}|periodo:${config.sidinaccPeriodId}`
    });
  }
  const servicio = CrearServicioAsistente({
    emisor,
    cliente,
    memoria,
    logger,
    exponerTecnico: Boolean(asistente && asistente.technicalDetails && config.nodeEnv === 'development'),
    nuevoId: dependencias.nuevoId
  });
  return { servicio, memoria, configurado: Boolean(emisor && cliente) };
}

module.exports = { CrearModuloAsistente };
