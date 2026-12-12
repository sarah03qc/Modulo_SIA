/*
 * Autora y responsable del proyecto: Sarah Priscilla Quesada Chaves.
 * Creación: 2026-12-12. Paso 8.2: visualizaciones del Asistente de datos.
 *
 * Traduce la especificación determinista del servidor (validada por Node) a opciones de ECharts.
 * No decide tipos, permisos, unidades ni agregaciones: solo lee las columnas y filas de
 * table.display que la especificación referencia. No calcula totales ni porcentajes propios;
 * el porcentaje de los anillos lo calcula ECharts sobre las mismas partes, solo cuando el
 * servidor declaró una composición completa.
 */
import { FORMATO_NUMERICO } from '../../componentes/visualizacion/perfil-visual';

export const PALETA = ['#663366', '#009999', '#FF6633', '#4d3f55', '#8f5a86', '#0f6e6e'];
export const SIN_VALOR = 'Sin valor registrado';
export const NOMBRES_TIPO = Object.freeze({
  bar_h: 'Barras',
  bar_v: 'Columnas',
  line: 'Líneas',
  donut: 'Anillos',
  grouped_h: 'Barras agrupadas',
  grouped_v: 'Columnas agrupadas',
  stacked_v: 'Columnas apiladas'
});

function Etiqueta(valor) {
  if (valor === null || valor === undefined || valor === '') {
    return SIN_VALOR;
  }
  return typeof valor === 'number' ? FORMATO_NUMERICO.format(valor) : String(valor);
}

function Valor(valor) {
  return typeof valor === 'number' && Number.isFinite(valor) ? valor : null;
}

/**
 * Categorías y series exactamente como están en la tabla (null = sin dato, nunca cero).
 */
export function DatosGrafico(especificacion, display) {
  const filas = display.rows;
  const indices = especificacion.row_indices;
  const categoria = especificacion.category;
  if (especificacion.layout === 'measures') {
    const fila = filas[indices[0]];
    return {
      categorias: categoria.labels.map(Etiqueta),
      series: [{ nombre: 'Valor', unidad: null, valores: especificacion.series.map((s) => Valor(fila[s.field])) }]
    };
  }
  if (especificacion.layout === 'pivot') {
    const orden = categoria.order;
    const serie = especificacion.series[0];
    const celdas = new Map(indices.map((i) => [
      JSON.stringify([filas[i][categoria.field], filas[i][especificacion.series_field]]), Valor(filas[i][serie.field])
    ]));
    return {
      categorias: orden.map(Etiqueta),
      series: especificacion.series_values.map((valorSerie) => ({
        nombre: Etiqueta(valorSerie),
        unidad: serie.unit,
        valores: orden.map((c) => {
          const clave = JSON.stringify([c, valorSerie]);
          return celdas.has(clave) ? celdas.get(clave) : null;
        })
      }))
    };
  }
  const categorias = categoria.labels
    ? categoria.labels.map(Etiqueta)
    : indices.map((i) => Etiqueta(filas[i][categoria.field]));
  return {
    categorias,
    series: especificacion.series.map((s) => ({
      nombre: s.label,
      unidad: s.unit,
      valores: indices.map((i) => Valor(filas[i][s.field]))
    }))
  };
}

function Formato(valor, unidad) {
  if (valor === null || valor === undefined) {
    return 'sin dato';
  }
  const texto = FORMATO_NUMERICO.format(valor);
  return unidad ? `${texto} ${unidad}` : texto;
}

function Tooltip(series) {
  return (parametros) => {
    const lista = Array.isArray(parametros) ? parametros : [parametros];
    const encabezado = lista[0] ? lista[0].name : '';
    const lineas = lista.map((p) => {
      const serie = series[p.seriesIndex] || series[0];
      const valor = p.value && typeof p.value === 'object' ? p.value.value : p.value;
      const porcentaje = p.percent !== undefined ? ` (${FORMATO_NUMERICO.format(p.percent)} %)` : '';
      return `${series.length > 1 ? `${serie.nombre}: ` : ''}${Formato(valor, serie.unidad)}${porcentaje}`;
    });
    return [encabezado, ...lineas].join('\n');
  };
}

function Eje(valorHorizontal, categorias, horizontal) {
  const ejeValor = {
    type: 'value',
    minInterval: 1,
    axisLabel: { formatter: (v) => FORMATO_NUMERICO.format(v) }
  };
  const ejeCategoria = horizontal
    ? { type: 'category', data: categorias, inverse: true, axisLabel: { width: 180, overflow: 'truncate' } }
    : { type: 'category', data: categorias, axisLabel: { interval: 0, hideOverlap: true, width: 84, overflow: 'truncate', rotate: categorias.length > 8 ? 30 : 0 } };
  return valorHorizontal ? { xAxis: ejeValor, yAxis: ejeCategoria } : { xAxis: ejeCategoria, yAxis: ejeValor };
}

/**
 * Opciones de ECharts para un tipo compatible (de especificacion.alternatives).
 */
export function OpcionesVisualizacion(especificacion, display, tipo) {
  if (!especificacion.alternatives.includes(tipo)) {
    throw new Error('Tipo de gráfico no disponible para este resultado.');
  }
  const { categorias, series } = DatosGrafico(especificacion, display);
  const base = {
    color: PALETA,
    aria: { enabled: true, decal: { show: series.length > 1 || tipo === 'donut' } },
    tooltip: { trigger: tipo === 'donut' ? 'item' : 'axis', formatter: Tooltip(series) }
  };
  const leyenda = series.length > 1 ? { legend: { type: 'scroll', top: 0, textStyle: { color: '#211b25', fontSize: 12 } } } : {};
  if (tipo === 'donut') {
    return {
      ...base,
      legend: { type: 'scroll', bottom: 0, textStyle: { color: '#211b25', fontSize: 12 } },
      series: [{
        type: 'pie',
        name: series[0].nombre,
        radius: ['45%', '70%'],
        center: ['50%', '45%'],
        avoidLabelOverlap: true,
        label: { formatter: '{b}\n{d} %', fontSize: 12 },
        data: categorias.map((nombre, i) => ({ name: nombre, value: series[0].valores[i] }))
      }]
    };
  }
  const horizontal = tipo === 'bar_h' || tipo === 'grouped_h';
  const grid = { left: 8, right: 24, top: series.length > 1 ? 32 : 12, bottom: 8, containLabel: true };
  if (tipo === 'line') {
    return {
      ...base,
      ...leyenda,
      grid,
      ...Eje(false, categorias, false),
      xAxis: { ...Eje(false, categorias, false).xAxis, boundaryGap: false },
      series: series.map((s) => ({
        type: 'line', name: s.nombre, data: s.valores, connectNulls: false, symbol: 'circle', symbolSize: 6
      }))
    };
  }
  return {
    ...base,
    ...leyenda,
    grid,
    ...Eje(horizontal, categorias, horizontal),
    series: series.map((s, i) => ({
      type: 'bar',
      name: s.nombre,
      data: s.valores,
      stack: tipo === 'stacked_v' ? 'total' : undefined,
      barMaxWidth: series.length > 1 ? 11 : 22,
      itemStyle: { borderRadius: tipo === 'stacked_v' ? 0 : 3, color: PALETA[i % PALETA.length] }
    }))
  };
}

/**
 * Altura del gráfico según categorías: las barras horizontales crecen y el marco se desplaza.
 */
export function AlturaGrafico(especificacion, tipo) {
  const n = especificacion.layout === 'pivot' ? especificacion.category.order.length : especificacion.row_indices.length;
  if (tipo === 'bar_h') {
    return `${Math.max(12, Math.min(n * 1.6 + 4, 96))}rem`;
  }
  if (tipo === 'grouped_h') {
    const series = especificacion.layout === 'pivot' ? especificacion.series_values.length : especificacion.series.length;
    return `${Math.max(12, Math.min(n * (series * 0.9 + 0.6) + 4, 96))}rem`;
  }
  return tipo === 'donut' ? '18rem' : '17rem';
}

function Normalizar(texto) {
  return (texto || '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase()
    .replace(/[¿?¡!.,;:]/g, ' ').replace(/\s+/g, ' ').trim();
}

const VERBO = '(?:muestr|mostr|cambi|pas|pon|represent|dibuj|ver|ensen)[a-z]*';
const OBJETO = '(?:eso|esos datos|esto|estos datos|lo|la|los datos|el resultado|la respuesta|el grafico|la tabla|ese resultado)';
const DESTINO = '(?:grafico|tabla|barras|columnas|lineas?|anillos?)';
const DETALLE = '(?: de (?:barras(?: horizontales| verticales)?|columnas|lineas?|anillos?|dona))?';
const COMANDO = new RegExp(`^(?:y )?(?:ahora )?(?:por favor )?(?:${VERBO})(?: ?me| ?lo| ?la| ?los)?(?: ${OBJETO})?`
  + `(?: (?:como|en|a|mediante|con))?(?: (?:un|una|el|la))? ${DESTINO}${DETALLE}(?: (?:nuevamente|de nuevo|otra vez))?$`);
const SOLO_TABLA = /^(?:y )?(?:ahora )?(?:la )?tabla(?: (?:nuevamente|de nuevo|otra vez))?$/;

/**
 * Orden exclusivamente visual sobre la respuesta anterior ("Mostrame la tabla", "Cambialo a un
 * gráfico de columnas"). Solo si toda la frase es una orden de presentación; cualquier otra
 * palabra (población, período, filtro) va al servidor por el flujo completo.
 * Salida: { vista: 'tabla' | 'grafico', tipo: código o null } o null.
 */
export function ComandoVisual(texto) {
  const t = Normalizar(texto);
  if (!COMANDO.test(t) && !SOLO_TABLA.test(t)) {
    return null;
  }
  if (/\btabla\b/.test(t) && !/\bgrafico\b/.test(t)) {
    return { vista: 'tabla', tipo: null };
  }
  let tipo = null;
  if (/\banillos?\b|\bdona\b/.test(t)) {
    tipo = 'donut';
  } else if (/\blineas?\b/.test(t)) {
    tipo = 'line';
  } else if (/\bcolumnas\b|\bbarras verticales\b/.test(t)) {
    tipo = 'bar_v';
  } else if (/\bbarras\b/.test(t)) {
    tipo = 'bar_h';
  }
  return { vista: 'grafico', tipo };
}

/**
 * Tipo concreto de la especificación para un pedido genérico (barras → barras agrupadas si hay varias series).
 */
export function TipoCompatible(especificacion, tipo) {
  if (!tipo) {
    return especificacion.type;
  }
  const equivalentes = { bar_h: ['bar_h', 'grouped_h'], bar_v: ['bar_v', 'grouped_v'], line: ['line'], donut: ['donut'] };
  return (equivalentes[tipo] || []).find((t) => especificacion.alternatives.includes(t)) || null;
}
