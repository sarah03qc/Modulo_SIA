'use strict';

/*
  Paso 8.2: la especificación de visualización solo referencia la tabla autorizada.
  Cualquier referencia inexistente, manipulada o que intente exponer datos la descarta.
*/

const { ValidarVisualizacion } = require('../src/modules/asistente/visualizacion-asistente');
const { FiltrarRespuesta } = require('../src/modules/asistente/servicio-asistente');

const TABLA = {
  columns: ['oficina', 'casos'],
  rows: [{ oficina: 101, casos: 18 }, { oficina: 102, casos: 9 }],
  row_count: 2,
  truncated: false,
  display: {
    columns: ['Oficina local', 'Casos'],
    rows: [{ 'Oficina local': 'Hatillo', Casos: 18 }, { 'Oficina local': 'Ciudad Colón', Casos: 9 }]
  }
};

function Especificacion(extra = {}) {
  return {
    version: '8.2-1',
    eligible: true,
    type: 'bar_h',
    alternatives: ['bar_h', 'bar_v'],
    title: 'Casos por oficina local',
    category: { field: 'Oficina local', label: 'Oficina local', kind: 'nominal' },
    series: [{ field: 'Casos', label: 'Casos', aggregate: 'count', unit: 'casos' }],
    layout: 'rows',
    row_indices: [0, 1],
    sort: 'desc',
    is_partial: false,
    initial_view: 'chart',
    notes: [],
    requested: null,
    requested_rejected: null,
    ...extra
  };
}

describe('validación de la especificación de visualización', () => {
  test('una especificación coherente pasa reconstruida con lista blanca', () => {
    const salida = ValidarVisualizacion({ ...Especificacion(), sql: 'SELECT 1', filas: [{ x: 1 }] }, TABLA);
    expect(salida).toEqual(Especificacion());
    expect(salida).not.toHaveProperty('sql');
    expect(salida).not.toHaveProperty('filas');
  });

  test.each([
    ['campo inexistente', { series: [{ field: 'Cédula', label: 'x' }] }],
    ['serie de texto', { series: [{ field: 'Oficina local', label: 'x' }] }],
    ['índice fuera de la tabla', { row_indices: [0, 5] }],
    ['índice repetido', { row_indices: [0, 0] }],
    ['tipo desconocido', { type: 'scatter3d', alternatives: ['scatter3d'] }],
    ['tipo fuera de las alternativas', { type: 'donut' }],
    ['categoría ajena', { category: { field: 'per_id_persona', label: 'x', kind: 'nominal' } }],
    ['etiquetas que no corresponden', { category: { field: 'Oficina local', label: 'x', kind: 'nominal', labels: ['a', 'b', 'c'] } }],
    ['texto excesivo', { title: 'x'.repeat(400) }],
    ['pivote con columna propia', { layout: 'pivot', series_field: 'Oficina local' }]
  ])('se descarta: %s', (_caso, cambio) => {
    expect(ValidarVisualizacion(Especificacion(cambio), TABLA)).toBeNull();
  });

  test('pivote: cada celda debe ser una fila mostrada', () => {
    const tabla = {
      display: {
        columns: ['Región', 'Estado', 'Casos'],
        rows: [{ Región: 'Central Sur', Estado: 'Activo', Casos: 115 }, { Región: 'Central Sur', Estado: 'Cerrado', Casos: 125 }]
      }
    };
    const pivote = Especificacion({
      type: 'grouped_h', alternatives: ['grouped_h', 'grouped_v'], layout: 'pivot', series_field: 'Estado',
      series_values: ['Activo', 'Cerrado'], category: { field: 'Región', label: 'Región', kind: 'nominal', order: ['Central Sur'] },
      series: [{ field: 'Casos', label: 'Casos', aggregate: 'count', unit: 'casos' }]
    });
    expect(ValidarVisualizacion(pivote, tabla)).not.toBeNull();
    expect(ValidarVisualizacion({ ...pivote, series_values: ['Activo'] }, tabla)).toBeNull();
    expect(ValidarVisualizacion({ ...pivote, category: { ...pivote.category, order: ['Brunca'] } }, tabla)).toBeNull();
  });

  test('una especificación no elegible solo conserva motivo y mensaje', () => {
    const salida = ValidarVisualizacion({ version: '8.2-1', eligible: false, reason: 'TRUNCATED', message: 'm', requested: null, rows: [1] }, TABLA);
    expect(salida).toEqual({ version: '8.2-1', eligible: false, reason: 'TRUNCATED', message: 'm', requested: null });
    expect(ValidarVisualizacion({ eligible: false, reason: 'OTRO' }, TABLA)).toBeNull();
  });

  test('FiltrarRespuesta solo la entrega con una respuesta exitosa y su tabla', () => {
    const ok = FiltrarRespuesta({ status: 'exito', table: TABLA, visualization: Especificacion() }, false);
    expect(ok.visualization.type).toBe('bar_h');
    expect(FiltrarRespuesta({ status: 'exito', table: TABLA, visualization: Especificacion({ row_indices: [9] }) }, false))
      .not.toHaveProperty('visualization');
    expect(FiltrarRespuesta({ status: 'no_autorizado', visualization: Especificacion() }, false)).not.toHaveProperty('visualization');
  });
});
