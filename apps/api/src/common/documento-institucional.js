/*
 * Autora y responsable del proyecto: Sarah Priscilla Quesada Chaves.
 * Creación: 2026-11-27.
 * Presentación documental provisional del proyecto.
 * Reutiliza el logo institucional ya incorporado. No es plantilla oficial.
 */
'use strict';

const fs = require('fs');
const path = require('path');

const RUTA_LOGO = path.resolve(
  __dirname,
  '../../../web/src/activos/logo-cen-cinai.png'
);

let logoDatos = null;

function LogoDatos() {
  if (logoDatos !== null) {
    return logoDatos;
  }
  if (!fs.existsSync(RUTA_LOGO)) {
    logoDatos = '';
    return logoDatos;
  }
  const binario = fs.readFileSync(RUTA_LOGO);
  logoDatos = `data:image/png;base64,${binario.toString('base64')}`;
  return logoDatos;
}

function Escapar(valor) {
  return String(valor == null ? '' : valor)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

function EstilosDocumento() {
  return [
    '@page { size: letter; margin: 16mm 16mm 20mm; }',
    'body { font-family: "Segoe UI", Calibri, Arial, sans-serif;',
    ' color: #1d1a17; margin: 0; font-size: 12pt; line-height: 1.4; }',
    'header.documento { display: flex; justify-content: space-between;',
    ' align-items: flex-start; gap: 16px;',
    ' border-bottom: 2px solid #663366; padding-bottom: 10px; }',
    'header.documento img { width: 88px; height: auto; }',
    'header.documento p { margin: 0; font-size: 11pt; }',
    'h1 { font-size: 18pt; line-height: 1.2; margin: 14px 0 6px; }',
    'h2 { font-size: 13pt; margin: 18px 0 6px; }',
    '.meta, .aviso { font-size: 10.5pt; }',
    'table { width: 100%; border-collapse: collapse; margin: 10px 0 16px; }',
    'th, td { border: 1px solid #cfc6be; padding: 6px 8px;',
    ' text-align: left; vertical-align: top; }',
    'th { background: #f6f1ea; }',
    'footer.documento { margin-top: 22px; padding-top: 8px;',
    ' border-top: 1px solid #cfc6be; font-size: 9.5pt; color: #444; }'
  ].join('');
}

/**
 * Envuelve un cuerpo HTML con el encabezado provisional del proyecto.
 *
 * @param {object} documento Título, ámbito, metadatos y cuerpo ya escapado.
 * @returns {string} Documento HTML autónomo, preparado para carta.
 */
function EnvolverDocumento(documento) {
  const logo = LogoDatos();
  const imagen = logo
    ? `<img src="${logo}" alt="Logo CEN-CINAI" width="88">`
    : '';
  const metadatos = (documento.metadatos || []).map((item) => (
    `<dt>${Escapar(item.etiqueta)}</dt><dd>${Escapar(item.valor)}</dd>`
  )).join('');
  const aviso = documento.aviso
    ? `<p class="aviso">${Escapar(documento.aviso)}</p>`
    : '';
  return '<!DOCTYPE html><html lang="es"><head><meta charset="utf-8">'
    + '<meta http-equiv="Content-Security-Policy" '
    + 'content="default-src &#39;none&#39;; img-src data:; style-src &#39;unsafe-inline&#39;;">'
    + `<title>${Escapar(documento.titulo)}</title>`
    + `<style>${EstilosDocumento()}${documento.estilosExtra || ''}</style></head><body>`
    + '<header class="documento">'
    + '<div><p>Dirección Nacional de CEN-CINAI</p>'
    + '<p>Atención Interdisciplinaria</p></div>'
    + imagen
    + '</header>'
    + `<h1>${Escapar(documento.titulo)}</h1>`
    + (documento.ambito ? `<p class="meta">${Escapar(documento.ambito)}</p>` : '')
    + aviso
    + (metadatos ? `<dl class="meta">${metadatos}</dl>` : '')
    + documento.cuerpo
    + '<footer class="documento">'
    + 'Formato provisional del proyecto SIA-CENCINAI. '
    + 'No es una plantilla oficial aprobada por CEN-CINAI. '
    + 'Preparación para impresión en tamaño carta.'
    + '</footer></body></html>';
}

module.exports = {
  EnvolverDocumento,
  Escapar,
  EstilosDocumento
};
