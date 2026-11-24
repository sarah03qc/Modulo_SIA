'use strict';

const { ResolverIdentidadDesarrollo } = require('./development-identity-provider');
const { ResolverSesionSidinacc } = require('./sidinacc-session-contract');

/*
  Proveedor de identidad
  Elige la fuente según el entorno y no construye roles ni capacidades
  development y test usan el registro sintético
  Cualquier otro entorno cae en el contrato SIDINACC, que sigue sin mecanismo
*/

/*
  Propósito: resolver quién presentó la credencial, sin autorizar operaciones
  Entrada: nodeEnv y el encabezado Authorization
  Salida: resultado del proveedor sintético o del contrato institucional
*/
function ResolverIdentidadPresentada(input) {
  const nodeEnv = input && input.nodeEnv;
  // La carga de configuración ya impide production; este corte es la frontera
  if (nodeEnv !== 'development' && nodeEnv !== 'test') {
    // No reenvía el encabezado: la sesión institucional aún no lo interpreta
    return ResolverSesionSidinacc();
  }
  return ResolverIdentidadDesarrollo(input && input.authorizationHeader);
}

module.exports = {
  ResolverIdentidadPresentada
};
