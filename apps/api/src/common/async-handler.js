'use strict';

/**
 * Envuelve una ruta asíncrona para que un rechazo llegue al manejador
 * de errores y no quede como una promesa sin atender
 *
 * Express 4 no captura por sí solo el rechazo de una función async
 * Promise.resolve también atrapa un throw síncrono dentro de la ruta
 */
function EnvolverAsincrono(fn) {
  return function EnvolverSolicitud(req, res, next) {
    Promise.resolve(fn(req, res, next)).catch(next);
  };
}

module.exports = { EnvolverAsincrono };
