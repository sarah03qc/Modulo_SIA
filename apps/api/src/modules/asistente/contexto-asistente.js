/*
 * Autora y responsable del proyecto: Sarah Priscilla Quesada Chaves
 * Creación: 2026-12-10. Paso 7.3.1 del agente SQL (RF-105 a RF-111, RNF-001 y RNF-002).
 */
'use strict';

const crypto = require('crypto');
const { CAPABILITY } = require('../../infrastructure/auth/capabilities');
const { TieneCapacidad } = require('../../infrastructure/auth/authorization-policy');

/*
  Contexto de autorización firmado para el servicio del agente SQL.

  Node sigue siendo la autoridad: copia req.acceso, ya construido por
  CrearContextoUsuario, sin ampliarlo ni recalcularlo. Python solo verifica
  la firma y aplica la matriz de datos sobre ese contexto.

  Formato: JWS compacto con Ed25519 (alg EdDSA). Vida de 60 segundos,
  ligado a una sola pregunta (pregunta_sha256) y a una sola solicitud (jti).
  Paso 8.1: si la pregunta pertenece a una conversación, el bloque opcional conversacion
  liga además el identificador, la versión y el sha256 exacto de la memoria enviada.
  La clave privada vive fuera del repositorio; Python solo tiene la pública.
*/

const CONTRATO = 'sia-agente-autorizacion/1';
const EMISOR = 'sia-api';
const AUDIENCIA = 'sia-agente-sql';
const TIPO = 'sia-agente-ctx+jws';
const VIDA_SEGUNDOS = 60;

function Base64Url(valor) {
  return Buffer.from(valor).toString('base64url');
}

function Sha256Hex(texto) {
  return crypto.createHash('sha256').update(texto, 'utf8').digest('hex');
}

/*
  Propósito: huella del catálogo de capacidades que conoce Node
  Salida: sha256 del catálogo ordenado. Python la compara con el catálogo exportado
*/
function HuellaCatalogoCapacidades() {
  const capacidades = Object.values(CAPABILITY).slice().sort();
  return `sha256:${Sha256Hex(capacidades.join('\n'))}`;
}

/*
  Propósito: seudónimo estable del principal para el servicio Python
  El identificador real queda en la auditoría de Node
*/
function ReferenciaPrincipal(principalId) {
  return `sha256:${Sha256Hex(`sia-agente-principal:${principalId}`).slice(0, 32)}`;
}

/*
  Propósito: traducir NODE_ENV al entorno que exige el servicio Python
  Solo development y test existen; otro valor no emite contexto
*/
function EntornoAgente(nodeEnv) {
  if (nodeEnv === 'development' || nodeEnv === 'test') {
    return 'desarrollo';
  }
  throw new Error('El contexto del asistente solo se emite en development o test.');
}

/*
  Propósito: identificador de la clave pública, para diagnosticar rotaciones
*/
function IdentificadorClave(clavePublica) {
  const der = clavePublica.export({ type: 'spki', format: 'der' });
  return crypto.createHash('sha256').update(der).digest('hex').slice(0, 16);
}

/*
  Propósito: copiar el contexto interno al bloque firmado sin ampliarlo
  Entrada: req.acceso
  Salida: objeto plano con nivel, anclas, roles y capacidades
*/
function CopiarAcceso(acceso) {
  return {
    nivel: acceso.accessLevel,
    regionId: acceso.regionId,
    oficinaLocalId: acceso.localOfficeId,
    establecimientoIds: Array.isArray(acceso.establishmentIds) ? acceso.establishmentIds.slice() : null,
    ambitoConfirmado: acceso.scopeConfirmed === true,
    roles: acceso.roles.slice(),
    capacidades: acceso.capabilities.slice()
  };
}

/*
  Propósito: crear el emisor de contextos firmados
  Entrada: clave privada Ed25519 (KeyObject), entorno, periodo de SIDINACC y reloj opcional
  Salida: { Emitir(acceso, { pregunta, solicitudId }) } que devuelve el token
*/
function CrearEmisorContexto(opciones) {
  const { clavePrivada, nodeEnv, periodoSidinacc } = opciones;
  const reloj = opciones.reloj || (() => Date.now());
  if (!clavePrivada || clavePrivada.asymmetricKeyType !== 'ed25519') {
    throw new Error('La clave de firma del asistente debe ser Ed25519.');
  }
  if (!Number.isInteger(periodoSidinacc) || periodoSidinacc < 1) {
    throw new Error('El periodo de SIDINACC del asistente no es válido.');
  }
  const entorno = EntornoAgente(nodeEnv);
  const kid = IdentificadorClave(crypto.createPublicKey(clavePrivada));
  const encabezado = Base64Url(JSON.stringify({ alg: 'EdDSA', typ: TIPO, kid }));
  const catalogo = HuellaCatalogoCapacidades();

  function Emitir(acceso, solicitud) {
    // Defensa adicional: la ruta y el servicio ya exigieron la capacidad
    if (!acceso || acceso.scopeConfirmed !== true || !acceso.accessLevel
      || !TieneCapacidad(acceso, CAPABILITY.ASSISTANT_QUERY)) {
      throw new Error('El contexto no autoriza el asistente.');
    }
    const ahora = Math.floor(reloj() / 1000);
    const contenido = {
      contrato: CONTRATO,
      iss: EMISOR,
      aud: AUDIENCIA,
      iat: ahora,
      exp: ahora + VIDA_SEGUNDOS,
      jti: solicitud.solicitudId,
      entorno,
      pregunta_sha256: Sha256Hex(solicitud.pregunta),
      principal: {
        ref: ReferenciaPrincipal(acceso.principalId || ''),
        fuente: acceso.identitySource
      },
      acceso: CopiarAcceso(acceso),
      datos: { periodoSidinacc },
      politica: { catalogoCapacidades: catalogo }
    };
    if (solicitud.conversacion) {
      const { id, version, memoriaSha256 } = solicitud.conversacion;
      if (typeof id !== 'string' || !Number.isInteger(version) || version < 0
        || !(memoriaSha256 === null || /^[0-9a-f]{64}$/.test(memoriaSha256))) {
        throw new Error('La conversación del asistente no es válida.');
      }
      contenido.conversacion = { id, version, memoria_sha256: memoriaSha256 };
    }
    const cuerpo = Base64Url(JSON.stringify(contenido));
    const firma = crypto.sign(null, Buffer.from(`${encabezado}.${cuerpo}`, 'ascii'), clavePrivada);
    return `${encabezado}.${cuerpo}.${Base64Url(firma)}`;
  }

  return { Emitir, kid };
}

module.exports = {
  CONTRATO,
  VIDA_SEGUNDOS,
  CrearEmisorContexto,
  CopiarAcceso,
  HuellaCatalogoCapacidades,
  ReferenciaPrincipal,
  Sha256Hex
};
