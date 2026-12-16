'use strict';

const { STATUS_LABEL } = require('./reference-constants');
const { EnvolverDocumento, Escapar: EscaparComun } = require('../../common/documento-institucional');

/**
 * Escapa texto antes de insertarlo en HTML.
 * La referencia puede contener datos digitados y no debe interpretarse como marcado.
 *
 * @param {unknown} value Texto o número a mostrar.
 * @returns {string} Texto seguro para HTML.
 */
function EscaparHtml(value) {
  return EscaparComun(value);
}

/**
 * Presenta un dato ausente sin sustituirlo por un valor institucional inventado.
 *
 * @param {unknown} value Dato histórico o actual.
 * @returns {string} Texto visible.
 */
function Mostrar(value) {
  const text = value === null || value === undefined || value === '' ? 'No disponible' : String(value);
  return EscaparHtml(text);
}

/**
 * Arma una fila de definición.
 *
 * @param {string} label Etiqueta visible.
 * @param {unknown} value Dato.
 * @returns {string} HTML de la fila.
 */
function FilaDefinicion(label, value) {
  return `<tr><th scope="row">${EscaparHtml(label)}</th><td>${Mostrar(value)}</td></tr>`;
}

/**
 * Texto de una categoría de riesgo documentada (CP-02).
 *
 * @param {object} item Categoría presentada por el servicio.
 * @returns {string|null} Estado y, si hay factores, su descripción.
 */
function TextoContextoRiesgo(item) {
  if (item.factorsIdentified) {
    return item.description ? `${item.statusLabel}: ${item.description}` : item.statusLabel;
  }
  return item.statusLabel;
}

/**
 * Genera la representación imprimible sin modificar la referencia.
 * El formato es provisional del proyecto y no es una plantilla oficial.
 *
 * Requisitos: HU-017 y RF-035.
 *
 * @param {object} detail Detalle autorizado, con contexto histórico.
 * @param {string} generatedAt Fecha y hora de generación, distinta del envío.
 * @returns {string} Documento HTML autónomo.
 */
function GenerarDocumentoReferencia(detail, generatedAt) {
  const context = detail.historicalContext;
  const riskContext = Array.isArray(detail.riskContext) ? detail.riskContext : null;
  const motives = (detail.motives || []).map((motive) => {
    // CP-03 y CP-04: condiciones específicas; una referencia anterior no las tiene.
    const conditions = Array.isArray(motive.conditions) && motive.conditions.length > 0
      ? `<br>Condiciones: ${motive.conditions.map((condition) => (
        EscaparHtml(condition.label)
        + (condition.specification ? ` (${EscaparHtml(condition.specification)})` : '')
      )).join(', ')}`
      : '';
    const observation = motive.specification
      ? (conditions ? `<br>Observaciones: ${EscaparHtml(motive.specification)}` : `: ${EscaparHtml(motive.specification)}`)
      : '';
    return `<li><strong>${EscaparHtml(motive.label)}</strong>${conditions}${observation}</li>`;
  }).join('');
  const status = STATUS_LABEL[detail.status] || detail.status;
  const cuerpo = `
  <h2>Identificación documental</h2>
  <table>
    ${FilaDefinicion('Consecutivo', detail.consecutive)}
    ${FilaDefinicion('Fecha de referencia', detail.referenceDate)}
    ${FilaDefinicion('Fecha y hora de envío', detail.sentAt)}
    ${FilaDefinicion('Responsable del envío', detail.responsible)}
    ${FilaDefinicion('Estado', status)}
    ${FilaDefinicion('Fecha y hora de generación del documento', generatedAt)}
  </table>
  <h2>Persona</h2>
  <table>
    ${FilaDefinicion('Identificación', detail.person.personId)}
    ${FilaDefinicion('Nombre', detail.person.fullName)}
    ${FilaDefinicion('Fecha de nacimiento', context.birthDate)}
    ${FilaDefinicion('Edad al momento de la referencia', context.ageYears)}
    ${FilaDefinicion('Sexo', detail.person.sex)}
    ${FilaDefinicion('Modalidades o servicios', context.servicesText)}
  </table>
  <h2>Contexto territorial</h2>
  <table>
    ${FilaDefinicion('Región', context.regionName)}
    ${FilaDefinicion('Oficina Local', context.localOfficeName)}
    ${FilaDefinicion('Establecimiento', context.establishmentName)}
    ${FilaDefinicion('Persona encargada', context.guardianName)}
    ${FilaDefinicion('Relación', context.RelacionEncargado)}
    ${FilaDefinicion('Contacto', context.contact)}
    ${FilaDefinicion('Dirección', context.address)}
  </table>
  <h2>Referencia</h2>
  <table>
    ${FilaDefinicion('Vía de Atención', detail.attentionRoute.label)}
    ${FilaDefinicion('Origen', detail.origin.label)}
    ${FilaDefinicion('Acciones realizadas previo a la referencia', detail.previousActions)}
    ${FilaDefinicion('Resultados obtenidos previo a la referencia', detail.previousResults)}
    ${FilaDefinicion(
      'Información complementaria asociada al motivo de referencia',
      detail.complementaryInformation
    )}
  </table>
  <h2>Motivos y especificaciones</h2>
  <ul>${motives || '<li>No disponible</li>'}</ul>${riskContext ? `
  <h2>Contexto de riesgo</h2>
  <table>
    ${riskContext.map((item) => FilaDefinicion(item.label, TextoContextoRiesgo(item))).join('\n    ')}
  </table>` : ''}`;
  return EnvolverDocumento({
    titulo: `Referencia ${detail.consecutive}`,
    ambito: context.establishmentName
      ? `Establecimiento: ${context.establishmentName}`
      : 'Referencia de Atención Interdisciplinaria',
    aviso: '',
    metadatos: [
      { etiqueta: 'Consecutivo', valor: detail.consecutive },
      { etiqueta: 'Generado', valor: generatedAt },
      { etiqueta: 'Responsable del envío', valor: detail.responsible }
    ],
    cuerpo
  });
}

module.exports = {
  GenerarDocumentoReferencia,
  EscaparHtml
};
