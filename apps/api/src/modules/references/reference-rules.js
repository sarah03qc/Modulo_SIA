'use strict';

const { ErrorValidacion } = require('../../common/errors');
const {
  REGION_CODES,
  MOTIVE_CATEGORY_BY_CODE,
  MAX_MOTIVES,
  MAX_SPECIFICATION_LENGTH,
  MAX_NARRATIVE_LENGTH,
  RISK_CONTEXT_STATUS,
  RISK_CONTEXT_CATEGORIES,
  MOTIVE_CONDITION_GROUPS,
  MAX_CONDITION_SPECIFICATION_LENGTH
} = require('./reference-constants');

const CONDITION_GROUP_BY_MOTIVE = new Map(MOTIVE_CONDITION_GROUPS.map((group) => [group.motiveCode, group]));

const CONSECUTIVE_PATTERN = /^DNCC-DR[A-Z]{2}-OL[0-9]{3}-[0-9]+-REF-[0-9]{3}-20[0-9]{2}$/;

/**
 * Recorta un texto opcional y lo convierte en null cuando queda vacío.
 *
 * @param {unknown} value Texto de un campo narrativo.
 * @returns {string|null} Texto recortado o null.
 */
function BlancoANulo(value) {
  if (value === null || value === undefined) {
    return null;
  }
  const text = String(value).trim();
  return text.length === 0 ? null : text;
}

/**
 * Comprueba una fecha civil real en formato AAAA-MM-DD.
 * No aplica una regla de negocio sobre fechas futuras: la fuente no la confirma.
 *
 * @param {unknown} value Fecha digitada.
 * @returns {string} Fecha canónica.
 * @throws {ErrorValidacion} Cuando el valor no es una fecha civil.
 */
function ExigirFechaReferencia(value) {
  if (typeof value !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(value)) {
    throw new ErrorValidacion('La fecha de referencia debe indicarse como AAAA-MM-DD.');
  }
  const year = Number(value.slice(0, 4));
  const month = Number(value.slice(5, 7));
  const day = Number(value.slice(8, 10));
  const utc = new Date(Date.UTC(year, month - 1, day));
  if (
    utc.getUTCFullYear() !== year
    || utc.getUTCMonth() !== month - 1
    || utc.getUTCDate() !== day
  ) {
    throw new ErrorValidacion('La fecha de referencia no es una fecha válida.');
  }
  return value;
}

/**
 * Calcula la edad en años cumplidos en la fecha de la referencia.
 *
 * @param {string|null} birthDate Fecha de nacimiento AAAA-MM-DD.
 * @param {string} referenceDate Fecha de la referencia.
 * @returns {number|null} Edad entre 0 y 120, o null si no puede calcularse.
 */
function EdadEnReferencia(birthDate, referenceDate) {
  if (typeof birthDate !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(birthDate)) {
    return null;
  }
  const year = Number(birthDate.slice(0, 4));
  const month = Number(birthDate.slice(5, 7));
  const day = Number(birthDate.slice(8, 10));
  const refYear = Number(referenceDate.slice(0, 4));
  const refMonth = Number(referenceDate.slice(5, 7));
  const refDay = Number(referenceDate.slice(8, 10));
  let age = refYear - year;
  if (refMonth < month || (refMonth === month && refDay < day)) {
    age -= 1;
  }
  if (!Number.isInteger(age) || age < 0 || age > 120) {
    return null;
  }
  return age;
}

/**
 * Normaliza el consecutivo digitado al valor que el CHECK de la base acepta.
 * Recorta extremos y pasa a mayúsculas. No genera ni completa segmentos.
 * No exige que el número sea el siguiente de una serie.
 *
 * Requisitos: HU-013 CA-25, RF-114 y RN-030.
 *
 * @param {unknown} value Consecutivo digitado o precargado.
 * @returns {string} Consecutivo canónico.
 * @throws {ErrorValidacion} Cuando el patrón, el código regional o los separadores no corresponden.
 */
function CanonizarConsecutivo(value) {
  if (typeof value !== 'string') {
    throw new ErrorValidacion('El consecutivo institucional es obligatorio y debe digitarse completo.');
  }
  const consecutive = value.trim().toUpperCase();
  if (consecutive.length === 0) {
    throw new ErrorValidacion('El consecutivo institucional es obligatorio y debe digitarse completo.');
  }
  if (/\s/.test(consecutive)) {
    throw new ErrorValidacion('El consecutivo institucional no admite espacios.');
  }
  if (!CONSECUTIVE_PATTERN.test(consecutive)) {
    throw new ErrorValidacion(
      'El consecutivo no corresponde al patrón DNCC-DRXX-OLXXX-{código de establecimiento}-REF-XXX-20XX.'
    );
  }
  const regionCode = consecutive.slice(7, 9);
  if (!REGION_CODES.includes(regionCode)) {
    throw new ErrorValidacion('El segmento regional del consecutivo no corresponde a un código identificado.');
  }
  const hyphenCount = consecutive.length - consecutive.replace(/-/g, '').length;
  if (hyphenCount !== 6) {
    throw new ErrorValidacion('El consecutivo no tiene la cantidad de segmentos esperada.');
  }
  return consecutive;
}

/**
 * Extrae el código de establecimiento contenido en un consecutivo ya canónico.
 *
 * @param {string} consecutive Consecutivo canónico.
 * @returns {string} Segmento numérico del establecimiento.
 */
function CodigoEstablecimientoDe(consecutive) {
  return consecutive.split('-')[3];
}

/**
 * Exige que el establecimiento del consecutivo sea el de la persona referida.
 * No lo compara con el establecimiento de quien registra.
 *
 * Requisitos: HU-013 CA-26, RF-115 y RN-030.
 *
 * @param {string} consecutive Consecutivo canónico.
 * @param {number} establishmentId Establecimiento asociado a la persona.
 * @returns {void}
 * @throws {ErrorValidacion} Cuando el segmento no coincide.
 */
function AfirmarConsecutivoDePersona(consecutive, establishmentId) {
  const code = CodigoEstablecimientoDe(consecutive);
  if (code !== String(establishmentId)) {
    throw new ErrorValidacion(
      'El código de establecimiento del consecutivo no corresponde al establecimiento de la persona referida.'
    );
  }
}

/**
 * Limita un texto narrativo al tamaño de la columna.
 *
 * @param {unknown} value Texto recibido.
 * @param {string} label Nombre funcional del campo.
 * @returns {string|null} Texto o null.
 * @throws {ErrorValidacion} Cuando supera la longitud permitida.
 */
function NarrarTexto(value, label) {
  const text = BlancoANulo(value);
  if (text && text.length > MAX_NARRATIVE_LENGTH) {
    throw new ErrorValidacion(`El campo ${label} supera la longitud permitida.`);
  }
  return text;
}

/**
 * Clasifica un código de motivo para filtros y presentación.
 * Un código vigente que todavía no tiene categoría confirmada queda sin clasificar.
 *
 * @param {string} code Código de catálogo.
 * @returns {string} Categoría de lectura.
 */
function CategoriaDeMotivo(code) {
  return MOTIVE_CATEGORY_BY_CODE[code] || 'SIN_CLASIFICAR';
}

/**
 * Códigos de motivo que pertenecen a una categoría de filtro.
 *
 * @param {string} category Categoría solicitada.
 * @returns {string[]} Códigos conocidos. Vacío cuando la categoría no tiene ítems confirmados.
 */
function CodigosMotivoDeCategoria(category) {
  return Object.entries(MOTIVE_CATEGORY_BY_CODE)
    .filter((entry) => entry[1] === category)
    .map((entry) => entry[0]);
}

/**
 * Valida motivos y elimina la posibilidad de una especificación huérfana.
 * Solo persisten los motivos seleccionados, cada uno con su propio texto.
 *
 * Requisitos: HU-013 CA-14, CA-15 y CA-16; RF-024, RF-025 y RF-026.
 *
 * @param {unknown} motives Lista recibida.
 * @param {Map<string, object>} catalogItems Motivos vigentes por código.
 * @returns {Array<object>} Motivos listos para persistir, con el ítem de catálogo.
 * @throws {ErrorValidacion} Cuando falta el motivo, está repetido o la especificación no corresponde.
 */
function NormalizarMotivos(motives, catalogItems) {
  if (!Array.isArray(motives) || motives.length === 0) {
    throw new ErrorValidacion('La referencia requiere al menos un motivo del catálogo vigente.');
  }
  if (motives.length > MAX_MOTIVES) {
    throw new ErrorValidacion('La cantidad de motivos supera el máximo admitido.');
  }
  const selected = [];
  const seen = new Set();
  for (const motive of motives) {
    if (!motive || typeof motive !== 'object' || Array.isArray(motive)) {
      throw new ErrorValidacion('Cada motivo debe indicar su código de catálogo.');
    }
    const code = typeof motive.code === 'string' ? motive.code.trim() : '';
    if (!code || seen.has(code)) {
      throw new ErrorValidacion('Los motivos deben existir en el catálogo y no pueden repetirse.');
    }
    const item = catalogItems.get(code);
    if (!item) {
      throw new ErrorValidacion('Hay un motivo que no pertenece al catálogo vigente.');
    }
    const specification = BlancoANulo(motive.specification);
    if (specification && specification.length > MAX_SPECIFICATION_LENGTH) {
      throw new ErrorValidacion('La especificación de un motivo supera la longitud permitida.');
    }
    seen.add(code);
    selected.push({
      code,
      label: item.label,
      category: CategoriaDeMotivo(code),
      itemId: item.itemId,
      specification,
      conditions: NormalizarCondiciones(code, item.label, motive.conditions)
    });
  }
  return selected;
}

/**
 * Valida las condiciones específicas de un motivo (CP-03 y CP-04).
 * Solo CONDICION_MALNUTRICION y MALNUTRICION_NECESIDADES_ESPECIALES las admiten,
 * y en ellos son obligatorias: al menos una, del catálogo del motivo y sin repetir.
 * La opción «Otro» exige su especificación; las demás no la admiten.
 * No aplica reglas de exclusión clínica entre condiciones.
 *
 * @param {string} motiveCode Código del motivo ya validado.
 * @param {string} motiveLabel Etiqueta del motivo, para los mensajes.
 * @param {unknown} conditions Lista recibida.
 * @returns {Array<{group: string, code: string, label: string, specification: string|null}>}
 *   Condiciones en el orden del catálogo. Vacía si el motivo no las admite.
 * @throws {ErrorValidacion} Cuando faltan, sobran o no corresponden al catálogo.
 */
function NormalizarCondiciones(motiveCode, motiveLabel, conditions) {
  const group = CONDITION_GROUP_BY_MOTIVE.get(motiveCode);
  const empty = conditions === undefined || conditions === null
    || (Array.isArray(conditions) && conditions.length === 0);
  if (!group) {
    if (!empty) {
      throw new ErrorValidacion(`El motivo «${motiveLabel}» no admite condiciones específicas.`);
    }
    return [];
  }
  if (empty) {
    throw new ErrorValidacion(`Seleccione al menos una condición específica de «${motiveLabel}».`);
  }
  if (!Array.isArray(conditions) || conditions.length > group.options.length) {
    throw new ErrorValidacion(`Las condiciones de «${motiveLabel}» no tienen una forma utilizable.`);
  }
  const seen = new Set();
  const selected = [];
  for (const condition of conditions) {
    const code = condition && typeof condition === 'object' && typeof condition.code === 'string'
      ? condition.code.trim()
      : '';
    const option = group.options.find((item) => item.code === code);
    if (!option) {
      throw new ErrorValidacion(`Hay una condición que no pertenece al catálogo de «${motiveLabel}».`);
    }
    if (seen.has(code)) {
      throw new ErrorValidacion(`Las condiciones de «${motiveLabel}» no pueden repetirse.`);
    }
    seen.add(code);
    const specification = BlancoANulo(condition.specification);
    if (option.requiresSpecification) {
      if (!specification) {
        throw new ErrorValidacion(`Especifique la condición «${option.label}» de «${motiveLabel}».`);
      }
      if (specification.length > MAX_CONDITION_SPECIFICATION_LENGTH) {
        throw new ErrorValidacion(`La especificación de «${option.label}» supera la longitud permitida.`);
      }
    } else if (specification) {
      throw new ErrorValidacion(`La condición «${option.label}» de «${motiveLabel}» no admite especificación.`);
    }
    selected.push({
      group: group.group,
      code,
      label: option.label,
      specification: option.requiresSpecification ? specification : null
    });
  }
  const order = group.options.map((item) => item.code);
  return selected.sort((a, b) => order.indexOf(a.code) - order.indexOf(b.code));
}

const RISK_STATUS_CODES = new Set(Object.values(RISK_CONTEXT_STATUS));

/**
 * Nombre en minúscula de una categoría para los mensajes de validación.
 *
 * @param {object} category Categoría de RISK_CONTEXT_CATEGORIES.
 * @returns {string} Texto visible.
 */
function NombreCategoriaRiesgo(category) {
  return category.label.charAt(0).toLowerCase() + category.label.slice(1);
}

/**
 * Exige que una referencia nueva documente las tres categorías de riesgo.
 * Documentar no equivale a declarar un riesgo: «Ninguno identificado»,
 * «Se desconoce» y «No aplica» se aceptan y no generan motivo.
 * Solo FACTORES_IDENTIFICADOS corresponde al motivo FACTOR_RIESGO_*,
 * que debe venir seleccionado con su descripción.
 *
 * Decisión CP-02, reunión de validación de diciembre de 2026.
 * Requisitos relacionados: RF-024, HU-013 CA-13 y CU-04.
 *
 * @param {unknown} riskContext Estado por categoría: INDIVIDUAL, HOGAR_FAMILIAR y COMUNITARIO.
 * @param {Array<object>} motives Motivos ya normalizados.
 * @param {Map<string, object>} catalogItems Motivos vigentes por código.
 * @returns {{INDIVIDUAL: string, HOGAR_FAMILIAR: string, COMUNITARIO: string}} Estados validados.
 * @throws {ErrorValidacion} Cuando falta una categoría, el estado no es válido
 *   o el estado no coincide con los motivos seleccionados.
 */
function NormalizarContextoRiesgo(riskContext, motives, catalogItems) {
  const source = riskContext && typeof riskContext === 'object' && !Array.isArray(riskContext)
    ? riskContext
    : {};
  const known = new Set(RISK_CONTEXT_CATEGORIES.map((category) => category.code));
  if (Object.keys(source).some((key) => !known.has(key))) {
    throw new ErrorValidacion('El contexto de riesgo contiene una categoría que no corresponde.');
  }
  const missing = RISK_CONTEXT_CATEGORIES.filter((category) => {
    const value = source[category.code];
    return value === undefined || value === null || (typeof value === 'string' && value.trim() === '');
  });
  if (missing.length > 0) {
    throw new ErrorValidacion(
      `Falta documentar ${missing.map(NombreCategoriaRiesgo).join(', ')}. `
      + 'Describa los factores identificados o indique «Ninguno identificado», '
      + '«Se desconoce» o «No aplica».'
    );
  }
  const result = {};
  for (const category of RISK_CONTEXT_CATEGORIES) {
    const status = typeof source[category.code] === 'string' ? source[category.code].trim() : '';
    if (!RISK_STATUS_CODES.has(status)) {
      throw new ErrorValidacion(
        `La documentación de ${NombreCategoriaRiesgo(category)} no es una opción válida.`
      );
    }
    const motive = (motives || []).find((item) => item.code === category.motiveCode);
    if (status === RISK_CONTEXT_STATUS.IDENTIFIED) {
      if (!catalogItems || !catalogItems.has(category.motiveCode)) {
        throw new ErrorValidacion(
          `El catálogo vigente no permite registrar ${NombreCategoriaRiesgo(category)}.`
        );
      }
      if (!motive || !motive.specification) {
        throw new ErrorValidacion(
          `Describa los ${NombreCategoriaRiesgo(category)} identificados.`
        );
      }
    } else if (motive) {
      throw new ErrorValidacion(
        `Los ${NombreCategoriaRiesgo(category)} se indicaron como no identificados, `
        + 'desconocidos o no aplicables y no pueden registrarse como motivo.'
      );
    }
    result[category.code] = status;
  }
  return result;
}

module.exports = {
  CONSECUTIVE_PATTERN,
  BlancoANulo,
  ExigirFechaReferencia,
  EdadEnReferencia,
  CanonizarConsecutivo,
  CodigoEstablecimientoDe,
  AfirmarConsecutivoDePersona,
  NarrarTexto,
  CategoriaDeMotivo,
  CodigosMotivoDeCategoria,
  NormalizarMotivos,
  NormalizarCondiciones,
  NormalizarContextoRiesgo
};
