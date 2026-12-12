/*
 * Autora y responsable del proyecto: Sarah Priscilla Quesada Chaves
 * Creación: 2026-12-12. Paso 8.2 del agente SQL: visualizaciones del Asistente de datos.
 */
'use strict';

/*
  Validación de la especificación de visualización que propone el servicio Python.

  La especificación no transporta datos: referencia columnas de table.display por su encabezado
  y filas por su índice. Node la reconstruye con una lista blanca de claves y comprueba cada
  referencia contra la misma tabla autorizada que recibe el navegador. Si algo no coincide, la
  visualización se descarta y la respuesta conserva el texto y la tabla. Nunca agrega filas,
  columnas ni valores: no es un canal alternativo de exposición.
*/

const TIPOS = new Set(['bar_h', 'bar_v', 'line', 'donut', 'grouped_h', 'grouped_v', 'stacked_v']);
const DISPOSICIONES = new Set(['rows', 'pivot', 'measures']);
const CLASES = new Set(['nominal', 'ordinal', 'temporal', 'measure_names']);
const ORDENES = new Set(['sql', 'desc', 'category', 'chronological']);
const MOTIVOS = new Set([
  'EMPTY', 'SCALAR', 'PERSONAL_DATA', 'INDIVIDUAL_ROWS', 'TRUNCATED', 'NO_NUMERIC_MEASURE', 'INCOMPATIBLE_UNITS',
  'TOO_MANY_DIMENSIONS', 'TOO_MANY_CATEGORIES', 'TOO_MANY_SERIES', 'TOO_MANY_POINTS', 'NOT_UNIQUE', 'SINGLE_CATEGORY', 'ERROR'
]);
const MAX_INDICES = 120;
const MAX_TEXTO = 300;

class EspecificacionInvalida extends Error {}

function Texto(valor, nulo = false) {
  if (nulo && (valor === null || valor === undefined)) {
    return null;
  }
  if (typeof valor !== 'string' || valor.length > MAX_TEXTO) {
    throw new EspecificacionInvalida('texto');
  }
  return valor;
}

function Escalar(valor) {
  if (valor === null || typeof valor === 'number' || (typeof valor === 'string' && valor.length <= MAX_TEXTO)) {
    return valor;
  }
  throw new EspecificacionInvalida('valor');
}

function Lista(valor, maximo, convertir) {
  if (!Array.isArray(valor) || valor.length > maximo) {
    throw new EspecificacionInvalida('lista');
  }
  return valor.map(convertir);
}

function Numero(valor) {
  return valor === null || valor === undefined || (typeof valor === 'number' && Number.isFinite(valor));
}

/*
  Propósito: especificación no elegible (solo motivo y mensaje)
*/
function NoElegible(especificacion) {
  if (!MOTIVOS.has(especificacion.reason)) {
    throw new EspecificacionInvalida('motivo');
  }
  return {
    version: Texto(especificacion.version),
    eligible: false,
    reason: especificacion.reason,
    message: Texto(especificacion.message, true),
    requested: Texto(especificacion.requested, true)
  };
}

/*
  Propósito: validar y reconstruir la especificación contra table.display
  Entrada: visualization y table de la respuesta del agente
  Salida: especificación saneada o null si no es válida
*/
function ValidarVisualizacion(especificacion, tabla) {
  if (!especificacion || typeof especificacion !== 'object' || Array.isArray(especificacion)) {
    return null;
  }
  try {
    if (especificacion.eligible !== true) {
      return NoElegible(especificacion);
    }
    const display = tabla && tabla.display;
    if (!display || !Array.isArray(display.columns) || !Array.isArray(display.rows)) {
      return null;
    }
    const columnas = new Set(display.columns);
    const filas = display.rows;
    const tipo = especificacion.type;
    const alternativas = Lista(especificacion.alternatives, TIPOS.size, (t) => {
      if (!TIPOS.has(t)) {
        throw new EspecificacionInvalida('tipo');
      }
      return t;
    });
    if (!TIPOS.has(tipo) || !alternativas.includes(tipo) || !DISPOSICIONES.has(especificacion.layout)
      || !ORDENES.has(especificacion.sort)) {
      throw new EspecificacionInvalida('tipo');
    }
    const indices = Lista(especificacion.row_indices, MAX_INDICES, (i) => {
      if (!Number.isInteger(i) || i < 0 || i >= filas.length) {
        throw new EspecificacionInvalida('indice');
      }
      return i;
    });
    if (new Set(indices).size !== indices.length || indices.length === 0) {
      throw new EspecificacionInvalida('indices');
    }
    const series = Lista(especificacion.series, 6, (serie) => {
      if (!columnas.has(serie.field) || !indices.every((i) => Numero(filas[i][serie.field]))) {
        // Toda serie es una columna numérica de la misma tabla autorizada
        throw new EspecificacionInvalida('serie');
      }
      return {
        field: serie.field,
        label: Texto(serie.label),
        aggregate: Texto(serie.aggregate, true),
        unit: Texto(serie.unit, true)
      };
    });
    if (series.length === 0) {
      throw new EspecificacionInvalida('series');
    }
    const categoria = especificacion.category || {};
    if (!CLASES.has(categoria.kind) || (categoria.field !== null && !columnas.has(categoria.field))) {
      throw new EspecificacionInvalida('categoria');
    }
    if ((categoria.field === null) !== (especificacion.layout === 'measures')) {
      throw new EspecificacionInvalida('categoria');
    }
    const salidaCategoria = { field: categoria.field, label: Texto(categoria.label), kind: categoria.kind };
    if (categoria.labels !== undefined) {
      salidaCategoria.labels = Lista(categoria.labels, MAX_INDICES, Escalar);
      const esperadas = especificacion.layout === 'measures' ? series.length : indices.length;
      if (salidaCategoria.labels.length !== esperadas) {
        throw new EspecificacionInvalida('etiquetas');
      }
    }
    const salida = {
      version: Texto(especificacion.version),
      eligible: true,
      type: tipo,
      alternatives: alternativas,
      title: Texto(especificacion.title),
      category: salidaCategoria,
      series,
      layout: especificacion.layout,
      row_indices: indices,
      sort: especificacion.sort,
      is_partial: especificacion.is_partial === true,
      initial_view: especificacion.initial_view === 'table' ? 'table' : 'chart',
      notes: Lista(especificacion.notes || [], 6, (n) => Texto(n)),
      requested: Texto(especificacion.requested, true),
      requested_rejected: null
    };
    if (especificacion.requested_rejected) {
      salida.requested_rejected = {
        type: Texto(especificacion.requested_rejected.type),
        message: Texto(especificacion.requested_rejected.message)
      };
    }
    if (especificacion.layout === 'pivot') {
      if (!columnas.has(especificacion.series_field) || especificacion.series_field === categoria.field) {
        throw new EspecificacionInvalida('pivote');
      }
      salida.series_field = especificacion.series_field;
      salida.series_values = Lista(especificacion.series_values, 6, Escalar);
      salidaCategoria.order = Lista(categoria.order, MAX_INDICES, Escalar);
      // Cada celda del pivote debe corresponder a una fila mostrada, con valores de esas columnas
      const celdas = new Set();
      for (const i of indices) {
        const clave = JSON.stringify([filas[i][categoria.field], filas[i][especificacion.series_field]]);
        if (celdas.has(clave) || !salida.series_values.includes(filas[i][especificacion.series_field])
          || !salidaCategoria.order.includes(filas[i][categoria.field])) {
          throw new EspecificacionInvalida('celda');
        }
        celdas.add(clave);
      }
    }
    return salida;
  } catch (error) {
    if (error instanceof EspecificacionInvalida) {
      return null;
    }
    throw error;
  }
}

module.exports = { ValidarVisualizacion };
