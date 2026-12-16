'use strict';

/**
 * Constantes técnicas del módulo de referencias.
 * Los códigos de catálogo coinciden con la semilla confirmada.
 * La versión de plantilla y el tope de archivo son decisiones técnicas,
 * no un formulario institucional aprobado.
 * HU-014 permanece en propuesta de diseño validada.
 * HU-017 permanece con diseño documental pendiente.
 */

const TEMPLATE_VERSION = 'SIA-REF-PLANTILLA-3';
/**
 * Versión 2: trae el contexto de riesgo (CP-02), pero no las condiciones
 * específicas de malnutrición ni de necesidades especiales (CP-03 y CP-04).
 * Se precarga; si incluye esos motivos, la persona funcionaria selecciona
 * las condiciones en el formulario antes del envío. El sistema no las infiere.
 */
const PREVIOUS_TEMPLATE_VERSION = 'SIA-REF-PLANTILLA-2';
/**
 * Versión 1. No trae el contexto de riesgo (CP-02) ni las condiciones.
 * Se admite para precarga y envío solo si la persona funcionaria documenta
 * en el formulario lo que falta. El sistema no completa esas respuestas.
 */
const LEGACY_TEMPLATE_VERSION = 'SIA-REF-PLANTILLA-1';
const COMPATIBLE_TEMPLATE_VERSIONS = Object.freeze([
  TEMPLATE_VERSION,
  PREVIOUS_TEMPLATE_VERSION,
  LEGACY_TEMPLATE_VERSION
]);
const MAX_TEMPLATE_BYTES = 1024 * 1024;
const MAX_MOTIVES = 20;
const MAX_SPECIFICATION_LENGTH = 1000;
const MAX_NARRATIVE_LENGTH = 2000;
const MAX_DRAFT_JSON_LENGTH = 12000;
const MAX_PAGE_SIZE = 50;
const DEFAULT_PAGE_SIZE = 20;
const MAX_OFFSET = 5000;
const NAME_MATCH_LIMIT = 100;

const ACTIVE_CASE_MESSAGE = 'No se puede registrar la referencia porque la persona tiene un caso de Atención Interdisciplinaria activo.';
const DUPLICATE_CONSECUTIVE_MESSAGE = 'El consecutivo ya está registrado.';
const PERSON_NOT_IN_SCOPE_MESSAGE = 'No hay una persona disponible con ese identificador en el ámbito autorizado.';
const REFERENCE_NOT_FOUND_MESSAGE = 'El recurso solicitado no existe.';
const RESPONSIBLE_LOCKED_MESSAGE = 'El responsable de la referencia se obtiene de la sesión y no puede sustituirse.';

const REGION_CODES = Object.freeze(['CS', 'HN', 'CH', 'HC', 'BR', 'CN', 'PC', 'CO', 'CE']);

const CAPTURE_ORIGIN = Object.freeze({
  MANUAL: 'MANUAL',
  TEMPLATE: 'PLANTILLA'
});

const REFERENCE_STATUS = Object.freeze({
  PENDING_REVIEW: 'PENDIENTE_REVISION',
  ADMITTED: 'ADMITIDA_AI',
  NOT_REQUIRED: 'NO_REQUIERE_AI'
});

const STATUS_LABEL = Object.freeze({
  PENDIENTE_REVISION: 'Pendiente de revisión',
  ADMITIDA_AI: 'Admitida a A.I.',
  NO_REQUIERE_AI: 'No requiere A.I.'
});

/**
 * Agrupación del catálogo aprobado en el prototipo, sección 3.4 de la guía.
 * El orden de las claves es el orden de presentación. Las filas se publican
 * cuando existen en la versión vigente de SQL; esta tabla no las inventa.
 */
const MOTIVE_CATEGORY_BY_CODE = Object.freeze({
  CONDICION_MALNUTRICION: 'CRECIMIENTO',
  MALNUTRICION_NECESIDADES_ESPECIALES: 'CRECIMIENTO',
  EDIN_II_RIESGO_RETRASO_ROJO: 'DESARROLLO',
  EVADE_RIESGO_REZAGO_0_1: 'DESARROLLO',
  ALTERACION_VISUAL: 'SALUD',
  ALTERACION_AUDITIVA: 'SALUD',
  ALTERACION_DEL_LENGUAJE: 'SALUD',
  ALTERACION_MOTORA: 'SALUD',
  ALTERACION_SALUD_ORAL: 'SALUD',
  ALERGIA_ALIMENTARIA: 'SALUD',
  ENFERMEDAD_CRONICA: 'SALUD',
  LACTANCIA_MATERNA_ALIMENTACION_COMPLEMENTARIA: 'SALUD',
  TRASTORNO_ESPECIFICO_APRENDIZAJE: 'SALUD',
  SOSPECHA_O_DIAGNOSTICO_TRASTORNO_NEURODESARROLLO: 'SALUD',
  ALTERACIONES_EMOCIONALES: 'SALUD',
  ALTERACIONES_CONDUCTUALES: 'SALUD',
  OTRA_CONDICION_SALUD: 'SALUD',
  FACTOR_RIESGO_INDIVIDUAL: 'FACTORES_RIESGO',
  FACTOR_RIESGO_HOGAR_FAMILIAR: 'FACTORES_RIESGO',
  FACTOR_RIESGO_COMUNITARIO: 'FACTORES_RIESGO'
});

const CATEGORY_LABEL = Object.freeze({
  CRECIMIENTO: 'Crecimiento',
  DESARROLLO: 'Desarrollo',
  SALUD: 'Salud',
  FACTORES_RIESGO: 'Factores de riesgo',
  SIN_CLASIFICAR: 'Sin clasificación confirmada'
});

/**
 * Documentación obligatoria del contexto de riesgo en una referencia nueva.
 * Decisión funcional de la reunión de validación de diciembre de 2026 (CP-02).
 *
 * FACTORES_IDENTIFICADOS es el único estado que corresponde a un motivo
 * positivo: exige el motivo FACTOR_RIESGO_* con su descripción.
 * Los demás estados documentan la revisión sin registrar un riesgo.
 * NULL en la base corresponde a una referencia anterior a esta regla.
 */
const RISK_CONTEXT_STATUS = Object.freeze({
  IDENTIFIED: 'FACTORES_IDENTIFICADOS',
  NONE: 'NINGUNO_IDENTIFICADO',
  UNKNOWN: 'SE_DESCONOCE',
  NOT_APPLICABLE: 'NO_APLICA'
});

const RISK_CONTEXT_STATUS_LABEL = Object.freeze({
  FACTORES_IDENTIFICADOS: 'Se identificaron factores',
  NINGUNO_IDENTIFICADO: 'Ninguno identificado',
  SE_DESCONOCE: 'Se desconoce',
  NO_APLICA: 'No aplica'
});

/**
 * Ejemplos orientativos de la ayuda contextual (CP-01).
 * Fuente: Procedimiento para la Atención Interdisciplinaria PRO.D-AI-P-01,
 * mayo 2026, tabla de factores por ámbito (págs. 50 y 51, columna
 * «Factores de riesgo»), y boleta de referencia DNCC-DT-UNAT-F-27 (Anexo 2a),
 * sección «Datos contextuales». Es una selección, no un catálogo:
 * el procedimiento cierra cada lista con «Entre otros».
 * No se selecciona ni se guarda.
 */
const RISK_CONTEXT_CATEGORIES = Object.freeze([
  Object.freeze({
    code: 'INDIVIDUAL',
    motiveCode: 'FACTOR_RIESGO_INDIVIDUAL',
    label: 'Factores de riesgo individuales',
    examples: Object.freeze([
      'Condición de malnutrición',
      'Rezago o riesgo de retraso en el desarrollo',
      'Ausencia de controles de salud y vacunación',
      'Falta de conocimiento sobre lactancia y cuidado infantil',
      'Trastornos emocionales, de conducta o dificultades de aprendizaje',
      'Exposición a violencia física, psicológica o sexual',
      'Ausentismo recurrente a los servicios de cuidado o educativos'
    ])
  }),
  Object.freeze({
    code: 'HOGAR_FAMILIAR',
    motiveCode: 'FACTOR_RIESGO_HOGAR_FAMILIAR',
    label: 'Factores de riesgo del hogar o familiares',
    examples: Object.freeze([
      'Antecedentes o presencia de violencia intrafamiliar o conflictos de pareja',
      'Antecedentes o presencia de alcoholismo y drogadicción',
      'Antecedentes o presencia de maltrato infantil, negligencia o abandono',
      'Vivienda con hacinamiento o con acceso limitado a servicios básicos, '
        + 'manejo de desechos y excretas',
      'Hogar en pobreza, inestabilidad económica o desempleo',
      'Ausencia de redes de apoyo familiar',
      'Sin seguro social'
    ])
  }),
  Object.freeze({
    code: 'COMUNITARIO',
    motiveCode: 'FACTOR_RIESGO_COMUNITARIO',
    label: 'Factores de riesgo comunitarios',
    examples: Object.freeze([
      'Entorno comunitario con alta inseguridad ciudadana, violencia y discriminación',
      'Limitado o nulo acceso a servicios básicos: agua potable, electricidad, '
        + 'eliminación adecuada de excretas',
      'Dificultad de acceso a transporte público',
      'Pocos o nulos servicios de educación, salud y cuidado cercanos',
      'Presencia de factores de riesgo social',
      'Comunidad propensa a afectaciones por fenómenos climáticos o naturales'
    ])
  })
]);

/**
 * Condiciones específicas de dos motivos de Crecimiento (CP-03 y CP-04).
 * Catálogos confirmados por Alina Gamboa en la reunión de validación de
 * diciembre de 2026. Son un nivel de detalle del motivo, no motivos nuevos:
 * el motivo conserva su código, su ítem de catálogo y su especificación
 * opcional. Los códigos se guardan en dbo.ref_motivo_condicion (migración 115)
 * y el CHECK de esa tabla repite esta lista; cambiarla exige una migración.
 * No hay reglas de exclusión clínica entre condiciones.
 */
const MAX_CONDITION_SPECIFICATION_LENGTH = 200;

const MOTIVE_CONDITION_GROUPS = Object.freeze([
  Object.freeze({
    group: 'MALNUTRICION',
    motiveCode: 'CONDICION_MALNUTRICION',
    label: 'Condiciones de malnutrición',
    options: Object.freeze([
      Object.freeze({ code: 'OBESIDAD', label: 'Obesidad' }),
      Object.freeze({ code: 'SOBREPESO', label: 'Sobrepeso' }),
      Object.freeze({ code: 'DESNUTRICION', label: 'Desnutrición' }),
      Object.freeze({ code: 'DESNUTRICION_SEVERA', label: 'Desnutrición severa' }),
      Object.freeze({ code: 'BAJO_PESO', label: 'Bajo peso' }),
      Object.freeze({ code: 'BAJO_PESO_SEVERO', label: 'Bajo peso severo' }),
      Object.freeze({ code: 'PESO_ALTO', label: 'Peso alto' }),
      Object.freeze({ code: 'BAJA_TALLA', label: 'Baja talla' }),
      Object.freeze({ code: 'BAJA_TALLA_SEVERA', label: 'Baja talla severa' })
    ])
  }),
  Object.freeze({
    group: 'NECESIDAD_ESPECIAL',
    motiveCode: 'MALNUTRICION_NECESIDADES_ESPECIALES',
    label: 'Necesidades especiales',
    options: Object.freeze([
      Object.freeze({ code: 'SINDROME_DOWN', label: 'Síndrome de Down' }),
      Object.freeze({ code: 'ACONDROPLASIA', label: 'Acondroplasia' }),
      Object.freeze({ code: 'PARALISIS_CEREBRAL_INFANTIL', label: 'Parálisis cerebral infantil' }),
      Object.freeze({ code: 'OTRA_NECESIDAD_ESPECIAL', label: 'Otro', requiresSpecification: true })
    ])
  })
]);

const TEMPLATE_HEADERS = Object.freeze([
  'version_plantilla',
  'identificacion_persona',
  'fecha_referencia',
  'via_atencion',
  'origen',
  'consecutivo',
  'motivos',
  'especificaciones',
  'acciones_previas',
  'resultados_previos',
  'informacion_complementaria',
  'contexto_riesgo_individual',
  'contexto_riesgo_hogar_familiar',
  'contexto_riesgo_comunitario',
  'condiciones_malnutricion',
  'condiciones_necesidades_especiales',
  'otra_necesidad_especial'
]);

/** Encabezados de SIA-REF-PLANTILLA-2, sin condiciones específicas. */
const PREVIOUS_TEMPLATE_HEADERS = Object.freeze(TEMPLATE_HEADERS.slice(0, 14));

/** Encabezados de SIA-REF-PLANTILLA-1, sin contexto de riesgo. */
const LEGACY_TEMPLATE_HEADERS = Object.freeze(TEMPLATE_HEADERS.slice(0, 11));

const TEMPLATE_SHEET = 'Referencia';

module.exports = {
  TEMPLATE_VERSION,
  PREVIOUS_TEMPLATE_VERSION,
  LEGACY_TEMPLATE_VERSION,
  COMPATIBLE_TEMPLATE_VERSIONS,
  MAX_TEMPLATE_BYTES,
  MAX_MOTIVES,
  MAX_SPECIFICATION_LENGTH,
  MAX_NARRATIVE_LENGTH,
  MAX_DRAFT_JSON_LENGTH,
  MAX_PAGE_SIZE,
  DEFAULT_PAGE_SIZE,
  MAX_OFFSET,
  NAME_MATCH_LIMIT,
  ACTIVE_CASE_MESSAGE,
  DUPLICATE_CONSECUTIVE_MESSAGE,
  PERSON_NOT_IN_SCOPE_MESSAGE,
  REFERENCE_NOT_FOUND_MESSAGE,
  RESPONSIBLE_LOCKED_MESSAGE,
  REGION_CODES,
  CAPTURE_ORIGIN,
  REFERENCE_STATUS,
  STATUS_LABEL,
  MOTIVE_CATEGORY_BY_CODE,
  CATEGORY_LABEL,
  RISK_CONTEXT_STATUS,
  RISK_CONTEXT_STATUS_LABEL,
  RISK_CONTEXT_CATEGORIES,
  MAX_CONDITION_SPECIFICATION_LENGTH,
  MOTIVE_CONDITION_GROUPS,
  TEMPLATE_HEADERS,
  PREVIOUS_TEMPLATE_HEADERS,
  LEGACY_TEMPLATE_HEADERS,
  TEMPLATE_SHEET
};
