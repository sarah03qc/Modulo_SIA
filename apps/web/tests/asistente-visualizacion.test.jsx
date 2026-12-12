/*
 * Paso 8.2: visualizaciones del Asistente de datos. Especificaciones controladas, sin modelo ni base.
 * ECharts está simulado en Jest: se prueban las opciones que recibe y la interfaz alrededor.
 */
import { useState } from 'react';
import { render, screen as pantalla, within } from '@testing-library/react';
import eventoUsuario from '@testing-library/user-event';
import { axe } from 'jest-axe';
import AsistenteDatosPagina from '../src/funcionalidades/asistente/AsistenteDatosPagina';
import {
  ComandoVisual, DatosGrafico, OpcionesVisualizacion, SIN_VALOR, TipoCompatible
} from '../src/funcionalidades/asistente/visualizacion';

const DISPLAY = {
  columns: ['Oficina local', 'Casos activos'],
  rows: [{ 'Oficina local': 'Hatillo', 'Casos activos': 18 }, { 'Oficina local': 'Tibás', 'Casos activos': 0 },
    { 'Oficina local': null, 'Casos activos': 23 }]
};

function Especificacion(extra = {}) {
  return {
    version: '8.2-1', eligible: true, type: 'bar_h', alternatives: ['bar_h', 'bar_v', 'donut'],
    title: 'Casos activos por oficina local',
    category: { field: 'Oficina local', label: 'Oficina local', kind: 'nominal' },
    series: [{ field: 'Casos activos', label: 'Casos activos', aggregate: 'count', unit: 'casos' }],
    layout: 'rows', row_indices: [2, 0, 1], sort: 'desc', is_partial: false, initial_view: 'chart',
    notes: [], requested: null, requested_rejected: null, ...extra
  };
}

function Tabla(display = DISPLAY) {
  return { columns: ['oficina', 'casos'], rows: [], row_count: display.rows.length, truncated: false, max_rows: 200,
    labels: {}, value_labels: {}, display, single_value: false, caption: `${display.rows.length} filas` };
}

function Respuesta(extra) {
  return {
    solicitud_id: 's-1', status: 'exito', message: 'Resultado listo.', table: Tabla(), notes: [], sources: [], databases: [],
    autocorrection: null, answer_mode: 'determinista', authorization: { estado: 'concedida', nivel: 'NACIONAL', ambito: 'Nacional' },
    total_seconds: 1, conversacion: { id: 'conversacion-0001', reiniciada: false, motivo: null }, ...extra
  };
}

function Api(respuestas) {
  const cola = [...respuestas];
  return jest.fn(async (_b, ruta) => {
    if (ruta === '/api/asistente/disponibilidad') return { disponible: true };
    if (ruta === '/api/asistente/consultas') return cola.shift();
    return {};
  });
}

function Pagina({ solicitarApi }) {
  const [conversacion, establecer] = useState([]);
  return (
    <AsistenteDatosPagina direccionApi="http://127.0.0.1:4000" identidad="dev-nacional" contexto={{ nivel: 'NACIONAL', puedeUsarAsistente: true }}
      solicitarApi={solicitarApi} conversacion={conversacion} alActualizar={establecer} />
  );
}

async function Preguntar(usuario, texto) {
  const campo = pantalla.getByLabelText('Pregunta para el Asistente de datos');
  await usuario.clear(campo);
  await usuario.type(campo, texto);
  await usuario.click(pantalla.getByRole('button', { name: 'Enviar' }));
}

const consultas = (api) => api.mock.calls.filter((c) => c[1] === '/api/asistente/consultas');

describe('datos del gráfico', () => {
  test('mismos valores que la tabla, en el orden del servidor; cero y faltante se distinguen', () => {
    const { categorias, series } = DatosGrafico(Especificacion(), DISPLAY);
    expect(categorias).toEqual([SIN_VALOR, 'Hatillo', 'Tibás']);
    expect(series[0].valores).toEqual([23, 18, 0]);
    const conFaltante = DatosGrafico(Especificacion(), { ...DISPLAY, rows: [{ ...DISPLAY.rows[0], 'Casos activos': null }, ...DISPLAY.rows.slice(1)] });
    expect(conFaltante.series[0].valores).toEqual([23, null, 0]);
  });

  test('pivote: una celda por fila y ninguna inventada', () => {
    const display = { columns: ['Región', 'Estado', 'Casos'], rows: [
      { Región: 'Central Sur', Estado: 'Activo', Casos: 115 }, { Región: 'Central Sur', Estado: 'Cerrado', Casos: 125 },
      { Región: 'Brunca', Estado: 'Activo', Casos: 80 }] };
    const especificacion = Especificacion({ type: 'grouped_h', alternatives: ['grouped_h', 'grouped_v', 'stacked_v'], layout: 'pivot',
      series_field: 'Estado', series_values: ['Activo', 'Cerrado'], row_indices: [0, 1, 2],
      category: { field: 'Región', label: 'Región', kind: 'nominal', order: ['Central Sur', 'Brunca'] },
      series: [{ field: 'Casos', label: 'Casos', aggregate: 'count', unit: 'casos' }] });
    const { categorias, series } = DatosGrafico(especificacion, display);
    expect(categorias).toEqual(['Central Sur', 'Brunca']);
    expect(series.map((s) => [s.nombre, s.valores])).toEqual([['Activo', [115, 80]], ['Cerrado', [125, null]]]);
    expect(OpcionesVisualizacion(especificacion, display, 'stacked_v').series.every((s) => s.stack === 'total')).toBe(true);
  });

  test('cada tipo produce su serie de ECharts y un tipo no compatible se rechaza', () => {
    expect(OpcionesVisualizacion(Especificacion(), DISPLAY, 'bar_h').yAxis.inverse).toBe(true);
    expect(OpcionesVisualizacion(Especificacion(), DISPLAY, 'bar_v').xAxis.type).toBe('category');
    const anillo = OpcionesVisualizacion(Especificacion(), DISPLAY, 'donut');
    expect(anillo.series[0].type).toBe('pie');
    expect(anillo.series[0].data).toEqual([{ name: SIN_VALOR, value: 23 }, { name: 'Hatillo', value: 18 }, { name: 'Tibás', value: 0 }]);
    const linea = OpcionesVisualizacion(Especificacion({ type: 'line', alternatives: ['line', 'bar_v'] }), DISPLAY, 'line');
    expect(linea.series[0]).toMatchObject({ type: 'line', connectNulls: false });
    expect(() => OpcionesVisualizacion(Especificacion({ alternatives: ['bar_h'] }), DISPLAY, 'donut')).toThrow();
    const tooltip = OpcionesVisualizacion(Especificacion(), DISPLAY, 'bar_h').tooltip.formatter([{ name: 'Hatillo', value: 18, seriesIndex: 0 }]);
    expect(tooltip).toBe('Hatillo\n18 casos');
  });
});

describe('órdenes visuales locales', () => {
  test.each([
    ['Mostrame la tabla', { vista: 'tabla', tipo: null }],
    ['Mostrame la tabla nuevamente', { vista: 'tabla', tipo: null }],
    ['Cambialo a un gráfico de columnas', { vista: 'grafico', tipo: 'bar_v' }],
    ['Mostrame esos datos en un gráfico', { vista: 'grafico', tipo: null }],
    ['Representalo mediante un gráfico de líneas', { vista: 'grafico', tipo: 'line' }],
    ['Ahora por oficina local', null],
    ['Mostrame los casos cerrados en un gráfico', null],
    ['Mostrame solo las cinco primeras', null]
  ])('%s', (texto, esperado) => {
    expect(ComandoVisual(texto)).toEqual(esperado);
  });

  test('barras genéricas se adaptan a varias series', () => {
    expect(TipoCompatible(Especificacion({ type: 'grouped_h', alternatives: ['grouped_h', 'grouped_v'] }), 'bar_v')).toBe('grouped_v');
    expect(TipoCompatible(Especificacion({ alternatives: ['bar_h'] }), 'donut')).toBeNull();
  });
});

describe('interfaz', () => {
  test('gráfico con alternancia y selector de tipo sin nuevas solicitudes', async () => {
    const usuario = eventoUsuario.setup();
    const api = Api([Respuesta({ visualization: Especificacion() })]);
    render(<Pagina solicitarApi={api} />);
    await Preguntar(usuario, '¿Cuántos casos activos hay por oficina local?');
    const figura = (await pantalla.findByText('Casos activos por oficina local')).closest('figure');
    expect(within(figura).getByRole('img').getAttribute('aria-label')).toMatch(/barras con 3 categorías/);
    expect(pantalla.queryByRole('table')).not.toBeInTheDocument();
    await usuario.selectOptions(pantalla.getByLabelText('Tipo'), 'donut');
    expect(within(pantalla.getByText('Casos activos por oficina local').closest('figure')).getByRole('img').getAttribute('aria-label')).toMatch(/anillos/);
    await usuario.click(pantalla.getByRole('button', { name: 'Tabla' }));
    expect(pantalla.getByRole('table')).toBeInTheDocument();
    expect(pantalla.getByRole('button', { name: 'Tabla' })).toHaveAttribute('aria-pressed', 'true');
    await usuario.click(pantalla.getByRole('button', { name: 'Gráfico' }));
    expect(pantalla.queryByRole('table')).not.toBeInTheDocument();
    expect(consultas(api)).toHaveLength(1);
  });

  test('las órdenes visuales escritas se resuelven sin consultar al servidor', async () => {
    const usuario = eventoUsuario.setup();
    const api = Api([Respuesta({ visualization: Especificacion({ alternatives: ['bar_h', 'bar_v'] }) })]);
    render(<Pagina solicitarApi={api} />);
    await Preguntar(usuario, '¿Cuántos casos activos hay por oficina local?');
    await pantalla.findByText('Casos activos por oficina local');
    await Preguntar(usuario, 'Mostrame la tabla');
    expect(await pantalla.findByText(/Muestro la tabla de la respuesta anterior/)).toBeInTheDocument();
    expect(pantalla.getByRole('table')).toBeInTheDocument();
    await Preguntar(usuario, 'Cambialo a un gráfico de anillos');
    expect(await pantalla.findByText(/no es adecuado para la respuesta anterior. Tipos disponibles: barras, columnas/)).toBeInTheDocument();
    await Preguntar(usuario, 'Cambialo a un gráfico de columnas');
    expect(await pantalla.findByText(/como gráfico de columnas, sin una nueva consulta/)).toBeInTheDocument();
    expect(consultas(api)).toHaveLength(1);
  });

  test('una orden visual sin respuesta previa va al servidor', async () => {
    const usuario = eventoUsuario.setup();
    const api = Api([Respuesta({ visualization: Especificacion() })]);
    render(<Pagina solicitarApi={api} />);
    await Preguntar(usuario, 'Mostrame la tabla');
    await pantalla.findByText('Resultado listo.');
    expect(consultas(api)).toHaveLength(1);
  });

  test('resultado no graficable: tabla y motivo; pedido incompatible: aviso; parcial identificado', async () => {
    const usuario = eventoUsuario.setup();
    const api = Api([
      Respuesta({ visualization: { version: '8.2-1', eligible: false, reason: 'TRUNCATED', message: 'El resultado está truncado; un gráfico no representaría el total. Se muestra la tabla.', requested: null } }),
      Respuesta({ visualization: Especificacion({ requested: 'donut', requested_rejected: { type: 'donut', message: 'Un gráfico de anillos no es adecuado para este resultado: el resultado es un ranking parcial, no la totalidad.' } }) })
    ]);
    render(<Pagina solicitarApi={api} />);
    await Preguntar(usuario, 'Listado de casos por oficina en un gráfico');
    expect(await pantalla.findByText(/está truncado/)).toBeInTheDocument();
    expect(pantalla.getByRole('table')).toBeInTheDocument();
    await Preguntar(usuario, 'Top oficinas en anillos');
    expect(await pantalla.findByText(/ranking parcial, no la totalidad/)).toBeInTheDocument();
  });

  test('si el gráfico no puede construirse se muestra la tabla', async () => {
    const usuario = eventoUsuario.setup();
    const api = Api([Respuesta({ visualization: Especificacion({ row_indices: [0, 9] }) })]);
    render(<Pagina solicitarApi={api} />);
    await Preguntar(usuario, 'q');
    expect(await pantalla.findByText(/No fue posible dibujar el gráfico/)).toBeInTheDocument();
    expect(pantalla.getByRole('table')).toBeInTheDocument();
  });

  test('accesibilidad de una respuesta con gráfico', async () => {
    const usuario = eventoUsuario.setup();
    const api = Api([Respuesta({ visualization: Especificacion({ notes: ['Las filas sin categoría se muestran como «Sin valor registrado».'] }) })]);
    const { container } = render(<Pagina solicitarApi={api} />);
    await Preguntar(usuario, 'q');
    await pantalla.findByText('Casos activos por oficina local');
    expect(await axe(container)).toHaveNoViolations();
  });
});
