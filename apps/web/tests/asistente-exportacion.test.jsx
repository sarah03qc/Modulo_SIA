/*
 * Paso 8.3: descargas del Asistente de datos. La API está simulada: se prueba qué envía la
 * interfaz, qué opciones ofrece y que una descarga de otra sesión no se entrega.
 */
import { useState } from 'react';
import { act, render, screen as pantalla, waitFor } from '@testing-library/react';
import eventoUsuario from '@testing-library/user-event';
import { axe } from 'jest-axe';
import AsistenteDatosPagina from '../src/funcionalidades/asistente/AsistenteDatosPagina';
import {
  DatosPersonales, DescargarConversacion, DescargarRespuesta, EntradaConversacion, IntercambiosDescargables, MAX_INTERCAMBIOS,
  MensajeDescarga, TieneTabla, TipoEnPantalla
} from '../src/funcionalidades/asistente/exportacion';
import { SolicitarApi } from '../src/servicios/cliente-api';

const DISPLAY = {
  columns: ['Región', 'Casos activos'],
  rows: [{ 'Región': 'Central Sur', 'Casos activos': 115 }, { 'Región': 'Brunca', 'Casos activos': 105 }]
};

function Especificacion() {
  return {
    version: '8.2-1', eligible: true, type: 'bar_h', alternatives: ['bar_h', 'bar_v'], title: 'Casos activos por región',
    category: { field: 'Región', label: 'Región', kind: 'nominal' },
    series: [{ field: 'Casos activos', label: 'Casos activos', aggregate: 'count_star', unit: 'casos' }],
    layout: 'rows', row_indices: [0, 1], sort: 'desc', is_partial: false, initial_view: 'chart',
    notes: [], requested: null, requested_rejected: null
  };
}

function Respuesta(extra = {}) {
  return {
    solicitud_id: 's-1', status: 'exito', message: 'Resultado listo.', notes: [], sources: [], databases: [],
    table: { row_count: 2, truncated: false, display: DISPLAY, single_value: false, caption: '2 filas' },
    authorization: { estado: 'concedida', nivel: 'NACIONAL', ambito: 'Nacional' },
    conversacion: { id: 'conversacion-0001', reiniciada: false, motivo: null },
    visualization: Especificacion(),
    exportacion: { sello: 'a'.repeat(43), emitido: 1765580000000 },
    ...extra
  };
}

function Archivo() {
  return { blob: new Blob(['%PDF']), nombre: 'Asistente de datos - Resultado de consulta - 2026-12-12.pdf' };
}

function Api(respuestas, descarga = async () => Archivo()) {
  const cola = [...respuestas];
  return jest.fn(async (_b, ruta, opciones) => {
    if (ruta === '/api/asistente/disponibilidad') return { disponible: true };
    if (ruta === '/api/asistente/consultas') return cola.shift();
    if (ruta.startsWith('/api/asistente/exportaciones/')) return descarga(ruta, opciones);
    return {};
  });
}

function Pagina({ solicitarApi, identidad = 'dev-nacional', puedeExportar = true }) {
  const [conversacion, establecer] = useState([]);
  return (
    <AsistenteDatosPagina direccionApi="http://127.0.0.1:4000" identidad={identidad}
      contexto={{ nivel: 'NACIONAL', puedeUsarAsistente: true, puedeExportarAsistente: puedeExportar }}
      solicitarApi={solicitarApi} conversacion={conversacion} alActualizar={establecer} />
  );
}

async function Preguntar(usuario, texto) {
  await usuario.type(pantalla.getByLabelText('Pregunta para el Asistente de datos'), `${texto}{Enter}`);
  await pantalla.findByText('Resultado listo.', {}, { timeout: 2000 }).catch(() => null);
}

let crearUrl;
let clics;
beforeEach(() => {
  crearUrl = jest.fn(() => 'blob:prueba');
  globalThis.URL.createObjectURL = crearUrl;
  globalThis.URL.revokeObjectURL = jest.fn();
  clics = jest.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {});
});
afterEach(() => {
  clics.mockRestore();
});

describe('funciones de exportación', () => {
  test('tabla, tipo en pantalla e intercambios descargables', () => {
    const datos = Respuesta();
    expect(TieneTabla(datos)).toBe(true);
    expect(TieneTabla(Respuesta({ table: { display: { columns: ['n'], rows: [{ n: 1 }] }, single_value: true } }))).toBe(false);
    expect(TipoEnPantalla(datos, null)).toBe('bar_h');
    expect(TipoEnPantalla(datos, { modo: 'grafico', tipo: 'bar_v' })).toBe('bar_v');
    expect(TipoEnPantalla(datos, { modo: 'grafico', tipo: 'donut' })).toBe('bar_h');
    const conversacion = [
      { id: '1', pregunta: 'a', resultado: { tipo: 'respuesta', datos } },
      { id: '2', pregunta: 'b', pendiente: true },
      { id: '3', pregunta: 'c', local: true, mensaje: 'Muestro la tabla.' },
      { id: '4', pregunta: 'd', resultado: { tipo: 'error', codigo: 'HTTP_504', mensaje: 'x' } },
      { id: '5', pregunta: 'e', resultado: { tipo: 'respuesta', datos: Respuesta({ exportacion: undefined }) } }
    ];
    expect(IntercambiosDescargables(conversacion).map((e) => e.id)).toEqual(['1', '3', '4']);
  });

  test('datos personales identificables: el menú no ofrece Excel', async () => {
    expect(DatosPersonales(Respuesta({ visualization: { eligible: false, reason: 'PERSONAL_DATA' } }))).toBe(true);
    expect(DatosPersonales(Respuesta({ visualization: undefined, authorization: { datos_personales: true } }))).toBe(true);
    expect(DatosPersonales(Respuesta({ authorization: { datos_personales: true } }))).toBe(false);
    const usuario = eventoUsuario.setup();
    render(<Pagina solicitarApi={Api([Respuesta({ visualization: { version: '8.2-1', eligible: false, reason: 'PERSONAL_DATA', message: null } })])} />);
    await Preguntar(usuario, 'Nombres y cédulas');
    await usuario.click(await pantalla.findByRole('button', { name: 'Descargar' }));
    expect(pantalla.getByRole('button', { name: 'Descargar respuesta en PDF' })).toBeInTheDocument();
    expect(pantalla.queryByRole('button', { name: 'Descargar datos en Excel' })).not.toBeInTheDocument();
  });

  test('la descarga devuelve la respuesta tal como llegó, con el tipo elegido y el gráfico dibujado', async () => {
    const datos = Respuesta();
    const solicitar = jest.fn(async () => Archivo());
    const capturar = jest.fn(() => 'iVBORw0KGgo=');
    const entrada = { pregunta: '¿Casos por región?', resultado: { tipo: 'respuesta', datos }, vista: { modo: 'grafico', tipo: 'bar_v' } };
    await DescargarRespuesta({ direccionApi: 'x', identidad: 'dev-nacional', entrada, formato: 'pdf', modo: 'grafico_tabla', solicitarApi: solicitar, capturar });
    expect(capturar).toHaveBeenCalledWith(datos.visualization, DISPLAY, 'bar_v');
    const [, ruta, opciones] = solicitar.mock.calls[0];
    expect(ruta).toBe('/api/asistente/exportaciones/respuesta');
    expect(opciones).toMatchObject({ metodo: 'POST', archivo: true, identidad: 'dev-nacional' });
    expect(opciones.json).toEqual({
      formato: 'pdf', pregunta: '¿Casos por región?', datos, vista: { modo: 'grafico', tipo: 'bar_v' }, modo: 'grafico_tabla', grafico: 'iVBORw0KGgo='
    });
    expect(JSON.stringify(opciones.json)).not.toMatch(/rol|capacidad|ambito_id/);
    capturar.mockClear();
    await DescargarRespuesta({ direccionApi: 'x', identidad: 'dev-nacional', entrada, formato: 'xlsx', solicitarApi: solicitar, capturar });
    expect(capturar).not.toHaveBeenCalled();
    await DescargarRespuesta({ direccionApi: 'x', identidad: 'dev-nacional', entrada, formato: 'pdf', modo: 'tabla', solicitarApi: solicitar, capturar });
    expect(capturar).not.toHaveBeenCalled();
    await expect(DescargarRespuesta({ direccionApi: 'x', identidad: 'dev-nacional', entrada, formato: 'pdf', modo: 'grafico', solicitarApi: solicitar, capturar: () => null }))
      .rejects.toThrow('No fue posible dibujar el gráfico');
  });

  test('la conversación respeta la vista tabla, los ajustes locales y los errores', async () => {
    const capturar = jest.fn(() => 'png');
    const datos = Respuesta();
    expect(EntradaConversacion({ pregunta: 'p', resultado: { tipo: 'respuesta', datos }, vista: { modo: 'tabla', tipo: 'bar_h' } }, { graficos: true }, capturar))
      .toEqual({ tipo: 'respuesta', pregunta: 'p', datos, vista: { modo: 'tabla', tipo: 'bar_h' } });
    expect(capturar).not.toHaveBeenCalled();
    expect(EntradaConversacion({ pregunta: 'p', resultado: { tipo: 'respuesta', datos } }, { graficos: false }, capturar)).not.toHaveProperty('grafico');
    expect(EntradaConversacion({ pregunta: 'p', resultado: { tipo: 'respuesta', datos } }, { graficos: true }, capturar).grafico).toBe('png');
    expect(EntradaConversacion({ pregunta: 'x', local: true, mensaje: 'Muestro la tabla.' }, { graficos: true }))
      .toEqual({ tipo: 'local', pregunta: 'x', mensaje: 'Muestro la tabla.' });
    expect(EntradaConversacion({ pregunta: 'y', resultado: { tipo: 'error', codigo: 'HTTP_504', mensaje: 'detalle' } }, { graficos: true }))
      .toEqual({ tipo: 'error', pregunta: 'y', codigo: 'HTTP_504' });
    const solicitar = jest.fn(async () => Archivo());
    await DescargarConversacion({
      direccionApi: 'x', identidad: 'dev-nacional', opciones: { tablas: true, graficos: false, consideraciones: true }, solicitarApi: solicitar,
      conversacion: [{ id: '1', pregunta: 'p', resultado: { tipo: 'respuesta', datos } }, { id: '2', pregunta: 'q', pendiente: true }]
    });
    expect(solicitar.mock.calls[0][1]).toBe('/api/asistente/exportaciones/conversacion');
    expect(solicitar.mock.calls[0][2].json.entradas).toHaveLength(1);
  });

  test('mensajes de error comprensibles y sin detalle técnico', () => {
    expect(MensajeDescarga({ estado: 401 })).toBe('La sesión ya no se encuentra vigente.');
    expect(MensajeDescarga({ estado: 409, message: 'Los datos de esta respuesta ya no están disponibles para descargar.' }))
      .toMatch(/ya no están disponibles/);
    expect(MensajeDescarga({ estado: 500, message: 'TypeError: x is undefined' })).toBe('No fue posible generar el documento.');
  });

  test('el nombre con tildes llega desde filename*', async () => {
    const original = globalThis.fetch;
    globalThis.fetch = jest.fn(async () => ({
      ok: true, status: 200, blob: async () => new Blob(['x']),
      headers: { get: (n) => (n === 'Content-Disposition'
        ? `attachment; filename="Asistente de datos - Conversacion - 2026-12-12.pdf"; filename*=UTF-8''${encodeURIComponent('Asistente de datos - Conversación - 2026-12-12.pdf')}`
        : null) }
    }));
    try {
      const archivo = await SolicitarApi('x', '/r', { archivo: true });
      expect(archivo.nombre).toBe('Asistente de datos - Conversación - 2026-12-12.pdf');
    } finally {
      globalThis.fetch = original;
    }
  });
});

describe('interfaz de descargas', () => {
  test('menú discreto con PDF, contenido del gráfico y Excel; la descarga se inicia sin decir que se guardó', async () => {
    const usuario = eventoUsuario.setup();
    const api = Api([Respuesta()]);
    const { container } = render(<Pagina solicitarApi={api} />);
    await Preguntar(usuario, '¿Casos por región?');
    const boton = await pantalla.findByRole('button', { name: 'Descargar' });
    expect(boton).toHaveAttribute('aria-expanded', 'false');
    await usuario.click(boton);
    expect(pantalla.getByRole('radio', { name: 'Gráfico y tabla' })).toBeChecked();
    expect(pantalla.getByRole('radio', { name: 'Solo gráfico' })).toBeInTheDocument();
    expect(pantalla.getByRole('button', { name: 'Descargar datos en Excel' })).toBeInTheDocument();
    expect(await axe(container)).toHaveNoViolations();
    await usuario.click(pantalla.getByRole('radio', { name: 'Solo tabla' }));
    await usuario.click(pantalla.getByRole('button', { name: 'Descargar respuesta en PDF' }));
    await waitFor(() => expect(crearUrl).toHaveBeenCalled());
    const llamada = api.mock.calls.find(([, ruta]) => ruta === '/api/asistente/exportaciones/respuesta');
    expect(llamada[2].json).toMatchObject({ formato: 'pdf', modo: 'tabla' });
    expect(await pantalla.findByText('Descarga iniciada.')).toBeInTheDocument();
    expect(pantalla.queryByText(/guardad/)).not.toBeInTheDocument();
    expect(api.mock.calls.filter(([, ruta]) => ruta === '/api/asistente/consultas')).toHaveLength(1);
  });

  test('respuesta escalar o textual: solo PDF; sin permiso de exportar: sin menú', async () => {
    const usuario = eventoUsuario.setup();
    const escalar = Respuesta({
      table: { row_count: 1, truncated: false, display: { columns: ['Casos activos'], rows: [{ 'Casos activos': 797 }] }, single_value: true, caption: '1 fila' },
      visualization: undefined
    });
    const { unmount } = render(<Pagina solicitarApi={Api([escalar])} />);
    await Preguntar(usuario, '¿Cuántos casos?');
    await usuario.click(await pantalla.findByRole('button', { name: 'Descargar' }));
    expect(pantalla.getByRole('button', { name: 'Descargar respuesta en PDF' })).toBeInTheDocument();
    expect(pantalla.queryByRole('button', { name: 'Descargar datos en Excel' })).not.toBeInTheDocument();
    expect(pantalla.queryByRole('radio')).not.toBeInTheDocument();
    unmount();
    render(<Pagina solicitarApi={Api([Respuesta()])} puedeExportar={false} />);
    await Preguntar(usuario, '¿Casos por región?');
    await pantalla.findByText('Resultado listo.');
    expect(pantalla.queryByRole('button', { name: 'Descargar' })).not.toBeInTheDocument();
    expect(pantalla.queryByRole('button', { name: 'Descargar conversación' })).not.toBeInTheDocument();
  });

  test('consulta rechazada: sin menú de descarga individual; error de sesión comprensible', async () => {
    const usuario = eventoUsuario.setup();
    const rechazo = Respuesta({ status: 'no_autorizado', table: null, visualization: undefined, message: 'No autorizado.' });
    const fallo = Object.assign(new Error('Tu sesión expiró'), { estado: 401 });
    const api = Api([rechazo, Respuesta()], async () => { throw fallo; });
    render(<Pagina solicitarApi={api} />);
    await Preguntar(usuario, 'Nombres de personas');
    await pantalla.findByText('No autorizado.');
    expect(pantalla.queryByRole('button', { name: 'Descargar' })).not.toBeInTheDocument();
    await Preguntar(usuario, '¿Casos por región?');
    await usuario.click(await pantalla.findByRole('button', { name: 'Descargar' }));
    await usuario.click(pantalla.getByRole('button', { name: 'Descargar datos en Excel' }));
    expect(await pantalla.findByText('La sesión ya no se encuentra vigente.')).toBeInTheDocument();
    expect(crearUrl).not.toHaveBeenCalled();
  });

  test('descargar conversación: opciones, límite y deshabilitado sin intercambios', async () => {
    const usuario = eventoUsuario.setup();
    const api = Api([Respuesta()]);
    render(<Pagina solicitarApi={api} />);
    expect(pantalla.queryByRole('button', { name: 'Descargar conversación' })).not.toBeInTheDocument();
    await Preguntar(usuario, '¿Casos por región?');
    await usuario.click(await pantalla.findByRole('button', { name: 'Descargar conversación' }));
    expect(pantalla.getByText('PDF con 1 intercambio de esta sesión.')).toBeInTheDocument();
    const tablas = pantalla.getByRole('checkbox', { name: 'Tablas' });
    expect(tablas).toBeChecked();
    expect(pantalla.getByRole('checkbox', { name: 'Gráficos' })).toBeChecked();
    await usuario.click(tablas);
    await usuario.click(pantalla.getByRole('button', { name: 'Descargar PDF' }));
    await waitFor(() => expect(crearUrl).toHaveBeenCalled());
    const llamada = api.mock.calls.find(([, ruta]) => ruta === '/api/asistente/exportaciones/conversacion');
    expect(llamada[2].json.opciones).toEqual({ tablas: false, graficos: true, consideraciones: true });
    expect(MAX_INTERCAMBIOS).toBe(30);
  });

  test('una descarga pendiente se descarta al iniciar una nueva conversación o cambiar de identidad', async () => {
    const usuario = eventoUsuario.setup();
    let liberar;
    const pendiente = new Promise((resolver) => { liberar = resolver; });
    const api = Api([Respuesta()], () => pendiente);
    const { rerender } = render(<Pagina solicitarApi={api} />);
    await Preguntar(usuario, '¿Casos por región?');
    await usuario.click(await pantalla.findByRole('button', { name: 'Descargar' }));
    await usuario.click(pantalla.getByRole('button', { name: 'Descargar datos en Excel' }));
    expect(await pantalla.findAllByText('Preparando archivo Excel…')).not.toHaveLength(0);
    rerender(<Pagina solicitarApi={api} identidad="dev-oficina-hatillo" />);
    await act(async () => { liberar(Archivo()); });
    expect(crearUrl).not.toHaveBeenCalled();
    expect(await pantalla.findByText(/la descarga se canceló/)).toBeInTheDocument();
  });
});
