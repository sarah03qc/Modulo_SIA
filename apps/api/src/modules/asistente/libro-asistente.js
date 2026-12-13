/*
 * Autora y responsable del proyecto: Sarah Priscilla Quesada Chaves.
 * Creación: 2026-12-12. Paso 8.3: exportación del Asistente de datos.
 *
 * Libro XLSX con los datos de una respuesta, desde table.display ya sellado por Node.
 * Hoja «Resultados»: una sola fila de encabezados, solo las filas entregadas, sin celdas combinadas,
 * fórmulas, macros ni enlaces. Hoja «Información de la consulta»: pregunta, respuesta, fecha,
 * ámbito, filas, truncamiento, notas y procedencia; sin SQL ni datos técnicos.
 * Tipos: los números del contrato quedan como números; una columna cuyos valores presentes son
 * todos decimales en texto (Decimal serializado) o todas fechas ISO se convierte; todo lo demás
 * queda como texto. Los faltantes quedan vacíos (no cero).
 */
'use strict';

const ExcelJS = require('exceljs');
const { FechaHoraCR, TextoPlano } = require('./documento-asistente');

const DECIMAL = /^-?(?:0|[1-9]\d*)\.\d+$/;
const FECHA = /^(\d{4})-(\d{2})-(\d{2})$/;
const FECHA_HORA = /^(\d{4})-(\d{2})-(\d{2})[ T](\d{2}):(\d{2})(?::(\d{2})(?:\.\d+)?)?$/;
const PELIGROSO = /^[=+\-@\t\r]/;
const MORADO = 'FF663366';
const FONDO = 'FFF6F1EA';

function Presente(valor) {
  return valor !== null && valor !== undefined && valor !== '';
}

/** Tipo de una columna según sus valores presentes. */
function TipoColumna(valores) {
  const presentes = valores.filter(Presente);
  if (presentes.length === 0) {
    return 'texto';
  }
  if (presentes.every((v) => typeof v === 'number' && Number.isFinite(v))) {
    return presentes.every((v) => Number.isInteger(v)) ? 'entero' : 'decimal';
  }
  if (presentes.every((v) => typeof v === 'string' && DECIMAL.test(v))) {
    return 'decimal_texto';
  }
  if (presentes.every((v) => typeof v === 'string' && FECHA.test(v) && FechaValida(v))) {
    return 'fecha';
  }
  if (presentes.every((v) => typeof v === 'string' && FECHA_HORA.test(v) && FechaValida(v))) {
    return 'fecha_hora';
  }
  return 'texto';
}

function FechaValida(texto) {
  const m = FECHA_HORA.exec(texto) || FECHA.exec(texto);
  const fecha = new Date(Date.UTC(+m[1], +m[2] - 1, +m[3], +(m[4] || 0), +(m[5] || 0), +(m[6] || 0)));
  return fecha.getUTCFullYear() === +m[1] && fecha.getUTCMonth() === +m[2] - 1 && fecha.getUTCDate() === +m[3];
}

/** Texto seguro: lo que Excel tomaría como fórmula conserva su contenido precedido de un apóstrofo visible. */
function TextoSeguro(valor) {
  const texto = String(valor);
  return PELIGROSO.test(texto) ? `'${texto}` : texto;
}

function ValorCelda(valor, tipo) {
  if (!Presente(valor)) {
    return null;
  }
  if (tipo === 'entero' || tipo === 'decimal') {
    return valor;
  }
  if (tipo === 'decimal_texto') {
    return Number(valor);
  }
  if (tipo === 'fecha' || tipo === 'fecha_hora') {
    const m = FECHA_HORA.exec(valor) || FECHA.exec(valor);
    return new Date(Date.UTC(+m[1], +m[2] - 1, +m[3], +(m[4] || 0), +(m[5] || 0), +(m[6] || 0)));
  }
  if (typeof valor === 'boolean') {
    return valor ? 'Sí' : 'No';
  }
  return TextoSeguro(valor);
}

const FORMATOS = {
  entero: '#,##0',
  decimal: '#,##0.00',
  decimal_texto: '#,##0.00',
  fecha: 'dd/mm/yyyy',
  fecha_hora: 'dd/mm/yyyy hh:mm'
};

function AnchoTexto(valor, tipo) {
  if (!Presente(valor)) {
    return 4;
  }
  if (tipo === 'fecha') {
    return 11;
  }
  if (tipo === 'fecha_hora') {
    return 17;
  }
  return String(typeof valor === 'number' ? valor.toLocaleString('es-CR') : valor).length;
}

/**
 * Libro de resultados de una respuesta sellada.
 *
 * @param {object} contenido Contenido verificado de la respuesta.
 * @param {Date} generado Momento de generación.
 * @returns {Promise<Buffer>} Archivo XLSX.
 */
async function CrearLibroResultados({ contenido, generado }) {
  const tabla = contenido.table;
  const { columns: columnas, rows: filas } = tabla.display;
  const libro = new ExcelJS.Workbook();
  libro.creator = 'SIA-CENCINAI · Asistente de datos';
  libro.created = generado;
  libro.modified = generado;

  const hoja = libro.addWorksheet('Resultados', { views: [{ state: 'frozen', ySplit: 1 }] });
  const tipos = columnas.map((columna) => TipoColumna(filas.map((fila) => fila[columna])));
  hoja.columns = columnas.map((columna, indice) => {
    const maximo = Math.max(String(columna).length, ...filas.map((fila) => AnchoTexto(fila[columna], tipos[indice])));
    return {
      header: TextoSeguro(columna),
      key: `c${indice}`,
      width: Math.min(Math.max(maximo + 2, 10), 60),
      style: FORMATOS[tipos[indice]] ? { numFmt: FORMATOS[tipos[indice]] } : {}
    };
  });
  for (const fila of filas) {
    hoja.addRow(columnas.map((columna, indice) => ValorCelda(fila[columna], tipos[indice])));
  }
  const encabezado = hoja.getRow(1);
  encabezado.font = { bold: true, color: { argb: MORADO } };
  encabezado.eachCell((celda) => {
    celda.fill = { type: 'pattern', pattern: 'solid', fgColor: { argb: FONDO } };
    celda.border = { bottom: { style: 'thin', color: { argb: MORADO } } };
    celda.alignment = { vertical: 'middle', wrapText: true };
  });
  if (columnas.length > 0) {
    hoja.autoFilter = { from: { row: 1, column: 1 }, to: { row: Math.max(1, filas.length + 1), column: columnas.length } };
  }

  const info = libro.addWorksheet('Información de la consulta');
  info.columns = [{ header: 'Dato', key: 'dato', width: 30 }, { header: 'Valor', key: 'valor', width: 100 }];
  const autorizacion = contenido.authorization || {};
  const notas = Array.isArray(contenido.notes) ? contenido.notes.filter((n) => n && typeof n.text === 'string') : [];
  const advertencias = notas.filter((n) => n.kind === 'advertencia' || n.kind === 'ambito').map((n) => n.text);
  const consideraciones = notas.filter((n) => n.kind === 'interpretacion' || n.kind === 'supuesto')
    .map((n) => `${n.kind === 'supuesto' ? 'Supuesto' : 'Interpretación'}: ${n.text}`);
  const n = filas.length;
  const bases = (contenido.databases || []).filter((b) => typeof b === 'string')
    .map((b) => ({ SIA_CENCINAI: 'SIA-CENCINAI', SIDINACC_LOCAL: 'SIDINACC' }[b] || b));
  const pares = [
    ['Documento', 'Resultados de consulta — Asistente de datos'],
    ['Pregunta', contenido.pregunta],
    ['Consulta interpretada', contenido.consulta_interpretada || null],
    ['Respuesta', TextoPlano(contenido.message)],
    ['Generado', FechaHoraCR(generado)],
    ['Consulta realizada', contenido.created_at ? FechaHoraCR(contenido.created_at) : null],
    ['Ámbito aplicado', typeof autorizacion.ambito === 'string' ? autorizacion.ambito : null],
    ['Detalle autorizado', autorizacion.modo === 'agregado' ? 'Solo cifras agregadas para el perfil que realizó la consulta' : null],
    ['Fuentes', bases.join(' y ') || null],
    ['Filas exportadas', n],
    ['Resultado parcial', tabla.truncated
      ? `Sí. ${tabla.caption || ''} Este archivo contiene solo las filas presentadas; no representa todos los registros.`.replace(/\s+/g, ' ').trim()
      : 'No'],
    ['Advertencias y alcance', advertencias.length ? advertencias.join('\n') : null],
    ['Consideraciones', consideraciones.length
      ? `${consideraciones.join('\n')}\n(Declaradas por el Asistente de datos al construir la consulta; no son datos verificados.)`
      : null],
    ['Uso', 'Archivo generado a partir de la respuesta presentada en SIA. No constituye una certificación oficial '
      + 'de los datos. Gestiónelo conforme a las políticas institucionales de información.']
  ];
  for (const [dato, valor] of pares) {
    if (valor === null || valor === undefined || valor === '') {
      continue;
    }
    const fila = info.addRow({ dato, valor: typeof valor === 'number' ? valor : TextoSeguro(valor) });
    fila.getCell('valor').alignment = { wrapText: true, vertical: 'top' };
    fila.getCell('dato').alignment = { vertical: 'top' };
    fila.getCell('dato').font = { bold: true };
  }
  const cabecera = info.getRow(1);
  cabecera.font = { bold: true, color: { argb: MORADO } };
  cabecera.eachCell((celda) => {
    celda.fill = { type: 'pattern', pattern: 'solid', fgColor: { argb: FONDO } };
  });
  return Buffer.from(await libro.xlsx.writeBuffer());
}

module.exports = { CrearLibroResultados, TextoSeguro, TipoColumna };
