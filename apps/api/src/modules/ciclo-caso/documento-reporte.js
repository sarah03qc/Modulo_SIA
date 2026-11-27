/*
 * Autora y responsable del proyecto: Sarah Priscilla Quesada Chaves.
 * Creación: 2026-11-27.
 * HU-030. Documento del reporte a partir de la instantánea conservada.
 * No vuelve a leer el expediente vigente ni cierra el caso.
 */
'use strict';

const { EnvolverDocumento, Escapar } = require('../../common/documento-institucional');

function Secciones(instantanea) {
  return (instantanea.secciones || []).map((seccion) => {
    const parrafos = (seccion.parrafos || []).map((parrafo) => (
      `<p>${Escapar(parrafo)}</p>`
    )).join('');
    return `<section><h2>${Escapar(seccion.titulo)}</h2>${parrafos}</section>`;
  }).join('');
}

/**
 * Arma el HTML descargable del reporte ya conservado.
 *
 * @param {object} reporte Metadatos e instantánea, o solo metadatos.
 * @param {object} contexto Ámbito visible.
 * @returns {string} Documento HTML.
 */
function CrearDocumentoReporte(reporte, contexto) {
  let instantanea = null;
  if (reporte.instantaneaJson) {
    try {
      instantanea = JSON.parse(reporte.instantaneaJson);
    } catch (error) {
      instantanea = null;
    }
  }
  const cuerpo = instantanea
    ? Secciones(instantanea)
    : '<p>Este reporte se conservó antes de guardar la instantánea. '
      + 'No se reconstruye con el expediente vigente.</p>';
  return EnvolverDocumento({
    titulo: 'Reporte del caso de Atención Interdisciplinaria',
    ambito: contexto.ambito,
    aviso: 'Formato provisional del proyecto. Generar este reporte no cierra el caso. '
      + 'No es una plantilla oficial aprobada por CEN-CINAI.',
    metadatos: [
      { etiqueta: 'Caso', valor: reporte.casoId },
      { etiqueta: 'Propósito', valor: reporte.tipoProposito },
      { etiqueta: 'Fecha', valor: reporte.fecha },
      { etiqueta: 'Responsable', valor: reporte.responsable },
      { etiqueta: 'Motivo', valor: reporte.motivo || 'No registrado' },
      { etiqueta: 'Estado del caso al generar', valor: reporte.estadoCaso }
    ],
    cuerpo
  });
}

module.exports = { CrearDocumentoReporte };
