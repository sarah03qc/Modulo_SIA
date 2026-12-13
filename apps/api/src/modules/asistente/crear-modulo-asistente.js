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
const { CrearSellador, CrearServicioExportacion, DerivarClaveExportacion } = require('./exportacion-asistente');

/*
  Compone el módulo del asistente.
  Sin configuración (config.assistant null) el módulo existe y responde 503 después de
  autenticar y exigir la capacidad: no simula respuestas.
  La clave privada se lee del archivo indicado en ASSISTANT_SIGNING_KEY_FILE, fuera del repositorio.
  Paso 8.3: la clave de los sellos de exportación se deriva de esa clave (HKDF); no hay otra clave.
*/
function CrearModuloAsistente(dependencias) {
  const { config, logger } = dependencias;
  const asistente = config && config.assistant;
  let emisor = dependencias.emisor || null;
  let cliente = dependencias.cliente || null;
  let claveExportacion = dependencias.claveExportacion || null;
  if (asistente && !emisor) {
    const clavePrivada = crypto.createPrivateKey(fs.readFileSync(asistente.signingKeyFile));
    claveExportacion = claveExportacion || DerivarClaveExportacion(clavePrivada);
    emisor = CrearEmisorContexto({
      clavePrivada,
      nodeEnv: config.nodeEnv,
      periodoSidinacc: config.sidinaccPeriodId
    });
  }
  if (asistente && !cliente) {
    cliente = CrearClienteAgente({ url: asistente.serviceUrl, timeoutMs: asistente.timeoutMs });
  }
  const huellaPolitica = `${HuellaCatalogoCapacidades()}|periodo:${config && config.sidinaccPeriodId}`;
  // Paso 8.1: memoria conversacional temporal, propiedad de Node
  let memoria = dependencias.memoria || null;
  const configMemoria = asistente && asistente.memory;
  if (!memoria && configMemoria && configMemoria.enabled) {
    memoria = CrearAlmacenConversaciones({
      ttlMs: configMemoria.ttlMs,
      maxEstados: configMemoria.maxStates,
      maxGlobal: configMemoria.maxConversations,
      huellaPolitica
    });
  }
  // Paso 8.3: sin clave de firma (dobles de prueba) la clave del sello vive solo en este proceso
  const sellador = emisor && cliente
    ? CrearSellador({ clave: claveExportacion || crypto.randomBytes(32), huellaPolitica })
    : null;
  const servicio = CrearServicioAsistente({
    emisor,
    cliente,
    memoria,
    sellador,
    logger,
    exponerTecnico: Boolean(asistente && asistente.technicalDetails && config.nodeEnv === 'development'),
    nuevoId: dependencias.nuevoId
  });
  const exportacion = CrearServicioExportacion({ sellador, logger });
  return { servicio, exportacion, memoria, configurado: Boolean(emisor && cliente) };
}

module.exports = { CrearModuloAsistente };
