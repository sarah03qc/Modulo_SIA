'use strict';

const { BuscarPrincipalDesarrollo } = require('./development-access');

const BEARER = /^Bearer ([A-Za-z0-9._-]+)$/;

/*
  Proveedor de identidad sintética
  Solo lo invoca el proveedor compuesto cuando el entorno es development o test
  El identificador Bearer selecciona un registro del servidor
  Esta función no lee encabezados de rol, capacidad, ámbito ni establecimiento
*/

/*
  Propósito: resolver la credencial local contra el registro sintético
  Entrada: valor del encabezado Authorization, o vacío si no vino
  Salida: anonymous, invalid o authenticated con la identidad del servidor
*/
function ResolverIdentidadDesarrollo(authorizationHeader) {
  // Sin encabezado no es un error de formato: todavía no hay identidad
  if (typeof authorizationHeader !== 'string' || authorizationHeader.trim() === '') {
    return Object.freeze({ status: 'anonymous' });
  }
  // Bearer estricto: un solo token con letras, dígitos, punto, guion o subrayado
  const match = BEARER.exec(authorizationHeader.trim());
  if (!match) {
    return Object.freeze({
      status: 'invalid',
      message: 'La credencial de acceso no es válida.'
    });
  }
  // El token es la clave del registro, no un secreto que otorgue permisos extra
  const identidad = BuscarPrincipalDesarrollo(match[1]);
  if (!identidad) {
    return Object.freeze({
      status: 'invalid',
      message: 'La identidad de desarrollo no está autorizada.'
    });
  }
  // freeze impide que una ruta altere la identidad compartida del registro
  return Object.freeze({
    status: 'authenticated',
    identidad
  });
}

module.exports = {
  ResolverIdentidadDesarrollo
};
