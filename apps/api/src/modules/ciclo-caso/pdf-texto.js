/*
 * Autora y responsable del proyecto: Sarah Priscilla Quesada Chaves.
 * Creación: 2026-11-18.
 * Modificación: 2026-11-27. Presentación en carta con logo y secciones.
 * No incrusta los archivos adjuntos: el inventario queda como tabla.
 */
'use strict';

const { CrearPdfPresentacion } = require('../../common/pdf-presentacion');

/**
 * Arma un PDF de varias páginas con las secciones autorizadas.
 *
 * @param {object} documento Título, fecha y secciones de texto.
 * @returns {Buffer} Archivo PDF.
 */
function CrearPdfTexto(documento) {
  const metadatos = [
    documento.ambito ? { etiqueta: 'Ámbito', valor: documento.ambito } : null,
    documento.responsable
      ? { etiqueta: 'Responsable', valor: documento.responsable }
      : null,
    { etiqueta: 'Generado', valor: documento.generadoEn }
  ].filter(Boolean);
  return CrearPdfPresentacion({
    titulo: documento.titulo,
    ambito: documento.ambito,
    metadatos,
    secciones: documento.secciones || []
  });
}

module.exports = { CrearPdfTexto };
