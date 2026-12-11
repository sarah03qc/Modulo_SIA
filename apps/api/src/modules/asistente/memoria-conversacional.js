/*
 * Autora y responsable del proyecto: Sarah Priscilla Quesada Chaves
 * Creación: 2026-12-10. Paso 8.1 del agente SQL: memoria conversacional del Asistente de datos.
 */
'use strict';

const crypto = require('crypto');
const { ErrorConflicto } = require('../../common/errors');

/*
  Almacén temporal de conversaciones del Asistente de datos.

  Node es el único dueño de la memoria. Cada conversación queda ligada al principal
  autenticado y a una huella de su acceso (nivel, anclas territoriales, roles, capacidades,
  catálogo de capacidades y periodo). Si la huella cambia, la conversación se elimina: la
  memoria nunca sobrevive a un cambio de identidad, rol, ámbito, capacidades o política.

  Solo vive en memoria del proceso: un reinicio la borra y varias instancias no la comparten.
  No guarda respuestas, tablas ni filas; solo el estado semántico que propone el servicio
  Python después de una consulta ejecutada y una aclaración pendiente.

  El identificador de conversación es opaco y lo genera el servidor. El navegador lo devuelve
  con cada pregunta, pero solo sirve si pertenece al mismo principal y a la misma huella.
*/

const CONTRATO_MEMORIA = 'sia-agente-memoria/1';
const ID_CONVERSACION = /^[A-Za-z0-9-]{8,64}$/;
const MAX_BYTES_ESTADO = 6000;
const MAX_BYTES_MEMORIA = 12000;
const ACCIONES = new Set(['actualizar', 'conservar', 'aclaracion']);

function Sha256Hex(texto) {
  return crypto.createHash('sha256').update(texto, 'utf8').digest('hex');
}

function Ordenada(lista) {
  return Array.isArray(lista) ? lista.slice().sort() : null;
}

/*
  Propósito: huella del acceso efectivo que vuelve inválida la memoria cuando cambia
  Entrada: req.acceso y la huella de política (catálogo de capacidades y periodo)
*/
function HuellaAcceso(acceso, huellaPolitica) {
  return Sha256Hex(JSON.stringify({
    principal: acceso.principalId || null,
    fuente: acceso.identitySource || null,
    nivel: acceso.accessLevel || null,
    region: acceso.regionId ?? null,
    oficina: acceso.localOfficeId ?? null,
    establecimientos: Ordenada(acceso.establishmentIds ? Array.from(acceso.establishmentIds) : null),
    roles: Ordenada(Array.from(acceso.roles || [])),
    capacidades: Ordenada(Array.from(acceso.capabilities || [])),
    politica: huellaPolitica || null
  }));
}

function Bytes(valor) {
  return Buffer.byteLength(JSON.stringify(valor), 'utf8');
}

function EstadoValido(estado) {
  return Boolean(estado) && typeof estado === 'object' && !Array.isArray(estado)
    && typeof estado.resuelta === 'string' && estado.resuelta.length > 0
    && Bytes(estado) <= MAX_BYTES_ESTADO;
}

function AclaracionValida(aclaracion) {
  return Boolean(aclaracion) && typeof aclaracion.pregunta === 'string' && typeof aclaracion.aclaracion === 'string'
    && aclaracion.pregunta.length <= 400 && aclaracion.aclaracion.length <= 500;
}

/*
  Propósito: crear el almacén
  Entrada: ttlMs (inactividad), maxEstados, maxPorPrincipal, maxGlobal, vidaAclaracionMs,
  huellaPolitica, reloj y nuevoId opcionales
*/
function CrearAlmacenConversaciones(opciones = {}) {
  const ttlMs = opciones.ttlMs ?? 30 * 60 * 1000;
  const maxEstados = opciones.maxEstados ?? 3;
  const maxPorPrincipal = opciones.maxPorPrincipal ?? 5;
  const maxGlobal = opciones.maxGlobal ?? 500;
  const vidaAclaracionMs = opciones.vidaAclaracionMs ?? 10 * 60 * 1000;
  const huellaPolitica = opciones.huellaPolitica || '';
  const reloj = opciones.reloj || (() => Date.now());
  const nuevoId = opciones.nuevoId || (() => crypto.randomUUID());
  const conversaciones = new Map();

  function Expirada(conversacion, ahora) {
    return ahora - conversacion.actualizada > ttlMs;
  }

  function Barrer() {
    const ahora = reloj();
    for (const [id, conversacion] of conversaciones) {
      if (Expirada(conversacion, ahora) && !conversacion.ocupada) {
        conversaciones.delete(id);
      }
    }
  }

  function MasAntigua(filtro) {
    let candidata = null;
    for (const conversacion of conversaciones.values()) {
      if (filtro(conversacion) && !conversacion.ocupada && (!candidata || conversacion.actualizada < candidata.actualizada)) {
        candidata = conversacion;
      }
    }
    return candidata;
  }

  /*
    Propósito: recuperar la conversación del usuario
    Salida: { conversacion, motivo }. motivo: nueva | expirada | ajena | permisos_cambiados | vigente
    Una conversación de otro principal no se toca ni se revela: se trata como inexistente
  */
  function Obtener(acceso, id) {
    Barrer();
    if (id === undefined || id === null) {
      return { conversacion: null, motivo: 'nueva' };
    }
    const conversacion = typeof id === 'string' && ID_CONVERSACION.test(id) ? conversaciones.get(id) : undefined;
    if (!conversacion) {
      return { conversacion: null, motivo: 'expirada' };
    }
    if (conversacion.principalId !== (acceso.principalId || null)) {
      return { conversacion: null, motivo: 'ajena' };
    }
    if (conversacion.huella !== HuellaAcceso(acceso, huellaPolitica)) {
      if (!conversacion.ocupada) {
        conversaciones.delete(id);
      } else {
        conversacion.invalidada = true;
      }
      return { conversacion: null, motivo: 'permisos_cambiados' };
    }
    return { conversacion, motivo: 'vigente' };
  }

  function Crear(acceso) {
    Barrer();
    const principalId = acceso.principalId || null;
    const propias = [...conversaciones.values()].filter((c) => c.principalId === principalId);
    if (propias.length >= maxPorPrincipal) {
      const antigua = MasAntigua((c) => c.principalId === principalId);
      if (antigua) {
        conversaciones.delete(antigua.id);
      }
    }
    if (conversaciones.size >= maxGlobal) {
      const antigua = MasAntigua(() => true);
      if (antigua) {
        conversaciones.delete(antigua.id);
      } else {
        throw new ErrorConflicto('El Asistente de datos está atendiendo demasiadas conversaciones. Intenta de nuevo en unos minutos.');
      }
    }
    const ahora = reloj();
    const conversacion = {
      id: nuevoId(),
      principalId,
      huella: HuellaAcceso(acceso, huellaPolitica),
      version: 0,
      turno: 0,
      estados: [],
      aclaracion: null,
      ocupada: false,
      invalidada: false,
      creada: ahora,
      actualizada: ahora
    };
    conversaciones.set(conversacion.id, conversacion);
    return conversacion;
  }

  /*
    Propósito: una sola pregunta en curso por conversación, para evitar actualizaciones fuera de orden
    Salida: versión base sobre la que se aplicará la respuesta
  */
  function Reservar(conversacion) {
    if (conversacion.ocupada) {
      throw new ErrorConflicto('Espera a que termine la consulta anterior de esta conversación.');
    }
    conversacion.ocupada = true;
    return conversacion.version;
  }

  function Liberar(conversacion) {
    conversacion.ocupada = false;
    if (conversacion.invalidada) {
      conversaciones.delete(conversacion.id);
    }
  }

  /*
    Propósito: porción de memoria que acompaña a la pregunta actual
    Salida: { texto, sha256, estados, aclaracion } o null si no hay nada que enviar
    El servicio Python vuelve a validarla y la recorta a su presupuesto de tokens
  */
  function Seleccionar(conversacion) {
    const ahora = reloj();
    if (conversacion.aclaracion && ahora - conversacion.aclaracion.creada > vidaAclaracionMs) {
      conversacion.aclaracion = null;
    }
    let estados = conversacion.estados.slice(0, maxEstados);
    const aclaracion = conversacion.aclaracion
      ? { turno: conversacion.aclaracion.turno, pregunta: conversacion.aclaracion.pregunta, aclaracion: conversacion.aclaracion.aclaracion }
      : null;
    if (estados.length === 0 && !aclaracion) {
      return null;
    }
    let memoria = { contrato: CONTRATO_MEMORIA, estados, aclaracion };
    while (Bytes(memoria) > MAX_BYTES_MEMORIA && estados.length > 0) {
      estados = estados.slice(0, -1);
      memoria = { contrato: CONTRATO_MEMORIA, estados, aclaracion };
    }
    const texto = JSON.stringify(memoria);
    return { texto, sha256: Sha256Hex(texto), estados: estados.length, aclaracion: Boolean(aclaracion) };
  }

  /*
    Propósito: aplicar la propuesta del servicio Python después de la consulta
    Solo si la conversación sigue existiendo, no cambió de versión y la propuesta es de esa versión
    Salida: decisión registrada en la bitácora
  */
  function Aplicar(conversacion, versionBase, propuesta) {
    if (conversaciones.get(conversacion.id) !== conversacion || conversacion.invalidada) {
      return 'descartada_conversacion_eliminada';
    }
    if (conversacion.version !== versionBase) {
      return 'descartada_version';
    }
    if (!propuesta || typeof propuesta !== 'object' || propuesta.contrato !== CONTRATO_MEMORIA || !ACCIONES.has(propuesta.accion)) {
      return 'sin_propuesta';
    }
    const eco = propuesta.conversacion;
    if (!eco || eco.id !== conversacion.id || eco.version !== versionBase) {
      return 'descartada_conversacion';
    }
    const ahora = reloj();
    conversacion.turno += 1;
    let decision = 'conservada';
    if (propuesta.accion === 'actualizar' && EstadoValido(propuesta.estado)) {
      conversacion.estados = [{ ...propuesta.estado, turno: conversacion.turno }, ...conversacion.estados].slice(0, maxEstados);
      conversacion.aclaracion = null;
      decision = 'actualizada';
    } else if (propuesta.accion === 'aclaracion' && AclaracionValida(propuesta.aclaracion)) {
      conversacion.aclaracion = {
        turno: conversacion.turno,
        pregunta: propuesta.aclaracion.pregunta,
        aclaracion: propuesta.aclaracion.aclaracion,
        creada: ahora
      };
      decision = 'aclaracion_pendiente';
    } else if (propuesta.aclaracion_pendiente === 'descartar') {
      conversacion.aclaracion = null;
    }
    conversacion.version += 1;
    conversacion.actualizada = ahora;
    return decision;
  }

  /*
    Propósito: Nueva conversación o salida. Solo el principal dueño puede eliminarla
  */
  function Eliminar(acceso, id) {
    const conversacion = typeof id === 'string' ? conversaciones.get(id) : undefined;
    if (!conversacion || conversacion.principalId !== (acceso.principalId || null)) {
      return false;
    }
    conversaciones.delete(id);
    conversacion.invalidada = true;
    return true;
  }

  /*
    Propósito: cierre de sesión institucional (cuando exista): borra todo lo del principal
  */
  function EliminarDePrincipal(principalId) {
    for (const [id, conversacion] of conversaciones) {
      if (conversacion.principalId === principalId) {
        conversaciones.delete(id);
        conversacion.invalidada = true;
      }
    }
  }

  return {
    Obtener,
    Crear,
    Reservar,
    Liberar,
    Seleccionar,
    Aplicar,
    Eliminar,
    EliminarDePrincipal,
    Tamano: () => conversaciones.size
  };
}

module.exports = {
  CONTRATO_MEMORIA,
  ID_CONVERSACION,
  CrearAlmacenConversaciones,
  HuellaAcceso
};
