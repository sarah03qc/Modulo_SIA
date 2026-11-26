'use strict';

/*
 * Autora y responsable del proyecto: Sarah Priscilla Quesada Chaves.
 * Creación: 2026-11-26.
 * Modificación: 2026-11-26. Un corte de conexión se registra y el proceso sigue.
 * Una excepción ajena a la conexión pide el cierre: el estado ya no es confiable.
 * El registro solo guarda un código, nunca el texto del fallo.
 */

const CODIGOS_RECUPERABLES = new Set([
  'ECONNRESET',
  'ESOCKET',
  'ETIMEOUT',
  'ELOGIN',
  'ECONNCLOSED',
  'ENOTOPEN'
]);

/**
 * Código estable para el registro. No usa el mensaje: puede traer SQL.
 *
 * @param {unknown} error Fallo recibido por el proceso.
 * @param {string} alterno Código si el fallo no trae uno propio.
 * @returns {string} Código corto.
 */
function CodigoDeFallo(error, alterno) {
  if (error && typeof error === 'object' && error.code) {
    return String(error.code).slice(0, 80);
  }
  return alterno;
}

/**
 * Indica si el fallo es un corte de conexión y no un estado interno roto.
 *
 * @param {unknown} error Fallo recibido por el proceso.
 * @returns {boolean} Verdadero solo para códigos de conexión conocidos.
 */
function EsRecuperable(error) {
  return Boolean(
    error
    && typeof error === 'object'
    && CODIGOS_RECUPERABLES.has(error.code)
  );
}

/**
 * Registra lo que escapó de Express.
 * Un rechazo o un corte de conexión no cierra la API.
 * Una excepción de otro tipo pide el cierre.
 *
 * @param {object} registro Registro con la operación error.
 * @param {NodeJS.EventEmitter} [destino] Proceso o emisor de prueba.
 * @param {{ salir?: Function }} [opciones] Cierre inyectable en la prueba.
 * @returns {Function} Quita los oyentes instalados por esta llamada.
 */
function RegistrarProteccionDeProceso(registro, destino = process, opciones = {}) {
  const salir = opciones.salir || ((codigo) => {
    if (destino === process) {
      process.exit(codigo);
    }
  });

  function AnotarRechazo(error) {
    registro.error('Rechazo no controlado', {
      driverCode: CodigoDeFallo(error, 'UNHANDLED_REJECTION')
    });
  }

  function AnotarExcepcion(error) {
    const recuperable = EsRecuperable(error);
    registro.error(
      recuperable ? 'Fallo de conexión recuperable' : 'Excepción no controlada',
      { driverCode: CodigoDeFallo(error, 'UNCAUGHT_EXCEPTION') }
    );
    if (!recuperable) {
      salir(1);
    }
  }

  destino.on('unhandledRejection', AnotarRechazo);
  destino.on('uncaughtException', AnotarExcepcion);
  return function RetirarProteccion() {
    destino.removeListener('unhandledRejection', AnotarRechazo);
    destino.removeListener('uncaughtException', AnotarExcepcion);
  };
}

module.exports = { RegistrarProteccionDeProceso };
