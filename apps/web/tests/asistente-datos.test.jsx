/*
 * Paso 8: Asistente de datos. Respuestas controladas del contrato 7.3 (sin modelo ni base de datos).
 */
import { useState } from 'react';
import { render, screen as pantalla, within, waitFor } from '@testing-library/react';
import eventoUsuario from '@testing-library/user-event';
import { axe } from 'jest-axe';
import Aplicacion from '../src/aplicacion/Aplicacion';
import AsistenteDatosPagina from '../src/funcionalidades/asistente/AsistenteDatosPagina';
import { SugerenciasPara, TablaATsv } from '../src/funcionalidades/asistente/presentacion';
import { ErrorDeApi } from '../src/servicios/cliente-api';

const OFICINA = {
  nivel: 'OFICINA_LOCAL', puedeBuscarPersonas: true, puedeConsultarReferencias: true, puedeVerCasosOficina: true,
  puedeConsultarSeguimiento: true, puedeConsultarReporteria: true, puedeUsarAsistente: true
};

function Respuesta(extra) {
  return {
    solicitud_id: 's-1', contract_version: '7.3', request_id: 'r-1', status: 'exito', message: 'Listo.',
    table: null, notes: [], sources: ['SIA_CENCINAI.dbo.caso_ai'], databases: ['SIA_CENCINAI'],
    autocorrection: { attempted: false, recovered: false }, answer_mode: 'determinista',
    authorization: { estado: 'concedida', nivel: 'OFICINA_LOCAL', ambito: 'Oficina Local 101 (Región 1)', modo: 'detalle' },
    total_seconds: 1.2, ...extra
  };
}

function Tabla(columnas, filas, extra = {}) {
  return {
    columns: columnas, rows: filas, row_count: filas.length, truncated: false, max_rows: 200, labels: {}, value_labels: {},
    display: { columns: columnas.map((c) => c.toUpperCase()), rows: filas.map((f) => Object.fromEntries(columnas.map((c) => [c.toUpperCase(), f[c]]))) },
    single_value: false, caption: `${filas.length} filas`, ...extra
  };
}

function Api(respuestas, { disponible = true } = {}) {
  const cola = [...respuestas];
  return jest.fn(async (_base, ruta) => {
    if (ruta === '/api/asistente/disponibilidad') {
      return { disponible };
    }
    if (ruta === '/api/asistente/consultas') {
      const siguiente = cola.shift();
      if (siguiente instanceof Error) {
        throw siguiente;
      }
      return typeof siguiente === 'function' ? siguiente() : siguiente;
    }
    return {};
  });
}

function Pagina({ solicitarApi, contexto = OFICINA }) {
  const [conversacion, establecer] = useState([]);
  return (
    <AsistenteDatosPagina
      direccionApi="http://127.0.0.1:4000"
      identidad="dev-oficina-hatillo"
      contexto={contexto}
      solicitarApi={solicitarApi}
      conversacion={conversacion}
      alActualizar={establecer}
    />
  );
}

async function Preguntar(usuario, texto) {
  const campo = pantalla.getByLabelText('Pregunta para el Asistente de datos');
  await usuario.clear(campo);
  await usuario.type(campo, texto);
  await usuario.click(pantalla.getByRole('button', { name: 'Enviar' }));
}

const consultas = (api) => api.mock.calls.filter((c) => c[1] === '/api/asistente/consultas');

describe('acceso y navegación', () => {
  function App(solicitarApi) {
    render(
      <Aplicacion direccionApi="http://127.0.0.1:4000" ambiente="test"
        consultarEstado={async () => ({ dependenciasDisponibles: true })} solicitarApi={solicitarApi} />
    );
  }

  test('con assistant.query aparece en Análisis; sin la capacidad no aparece ni se consulta', async () => {
    const usuario = eventoUsuario.setup();
    const solicitarApi = jest.fn(async (_b, ruta, opciones) => {
      if (ruta === '/api/proceso/contexto') {
        return opciones.identidad === 'dev-sin-capacidades' ? { nivel: null } : OFICINA;
      }
      if (ruta === '/api/asistente/disponibilidad') {
        return { disponible: true };
      }
      return { disponibilidad: 'NO_DISPONIBLE' };
    });
    App(solicitarApi);
    await usuario.selectOptions(pantalla.getByLabelText('Identidad de desarrollo'), 'dev-oficina-hatillo');
    await usuario.click(pantalla.getByRole('button', { name: 'Continuar' }));
    const grupo = await pantalla.findByRole('group', { name: 'Análisis' });
    await usuario.click(within(grupo).getByRole('button', { name: 'Asistente de datos' }));
    expect(pantalla.getByRole('heading', { level: 1, name: 'Asistente de datos' })).toBeInTheDocument();
    expect(pantalla.getByText('¿Qué información necesitas consultar?')).toBeInTheDocument();

    await usuario.click(pantalla.getByRole('button', { name: 'Salir' }));
    await usuario.selectOptions(pantalla.getByLabelText('Identidad de desarrollo'), 'dev-sin-capacidades');
    await usuario.click(pantalla.getByRole('button', { name: 'Continuar' }));
    await pantalla.findByRole('heading', { name: 'Inicio' });
    expect(pantalla.queryByRole('button', { name: 'Asistente de datos' })).not.toBeInTheDocument();
    const despues = solicitarApi.mock.calls.filter((c) => c[2] && c[2].identidad === 'dev-sin-capacidades');
    expect(despues.some((c) => c[1].startsWith('/api/asistente'))).toBe(false);
  });

  test('el historial se borra al salir y no pasa a otra identidad', async () => {
    const usuario = eventoUsuario.setup();
    const solicitarApi = jest.fn(async (_b, ruta) => {
      if (ruta === '/api/proceso/contexto') return OFICINA;
      if (ruta === '/api/asistente/disponibilidad') return { disponible: true };
      if (ruta === '/api/asistente/consultas') return Respuesta({ message: 'Hay 7 casos activos.' });
      return { disponibilidad: 'NO_DISPONIBLE' };
    });
    App(solicitarApi);
    await usuario.click(pantalla.getByRole('button', { name: 'Continuar' }));
    await usuario.click(await pantalla.findByRole('button', { name: 'Asistente de datos' }));
    await Preguntar(usuario, '¿Cuántos casos activos hay?');
    expect(await pantalla.findByText('Hay 7 casos activos.')).toBeInTheDocument();
    await usuario.click(pantalla.getByRole('button', { name: 'Inicio' }));
    await usuario.click(pantalla.getByRole('button', { name: 'Asistente de datos' }));
    expect(pantalla.getByText('Hay 7 casos activos.')).toBeInTheDocument();

    await usuario.click(pantalla.getByRole('button', { name: 'Salir' }));
    await usuario.selectOptions(pantalla.getByLabelText('Identidad de desarrollo'), 'dev-nacional');
    await usuario.click(pantalla.getByRole('button', { name: 'Continuar' }));
    await usuario.click(await pantalla.findByRole('button', { name: 'Asistente de datos' }));
    expect(pantalla.queryByText('Hay 7 casos activos.')).not.toBeInTheDocument();
    expect(pantalla.getByText('¿Qué información necesitas consultar?')).toBeInTheDocument();
  });
});

describe('compositor', () => {
  test('estado inicial: sugerencias del perfil que solo completan el compositor', async () => {
    const usuario = eventoUsuario.setup();
    const api = Api([]);
    render(<Pagina solicitarApi={api} />);
    await usuario.click(pantalla.getByRole('button', { name: '¿Cuántos casos activos hay por establecimiento?' }));
    expect(pantalla.getByLabelText('Pregunta para el Asistente de datos')).toHaveValue('¿Cuántos casos activos hay por establecimiento?');
    expect(consultas(api)).toHaveLength(0);
  });

  test('no envía preguntas vacías y Mayús + Enter agrega una línea', async () => {
    const usuario = eventoUsuario.setup();
    const api = Api([Respuesta()]);
    render(<Pagina solicitarApi={api} />);
    const campo = pantalla.getByLabelText('Pregunta para el Asistente de datos');
    expect(pantalla.getByRole('button', { name: 'Enviar' })).toBeDisabled();
    await usuario.type(campo, '   ');
    expect(pantalla.getByRole('button', { name: 'Enviar' })).toBeDisabled();
    await usuario.type(campo, '{Enter}');
    expect(consultas(api)).toHaveLength(0);
    await usuario.clear(campo);
    await usuario.type(campo, 'Casos{Shift>}{Enter}{/Shift}activos');
    expect(campo).toHaveValue('Casos\nactivos');
    await usuario.type(campo, '{Enter}');
    await waitFor(() => expect(consultas(api)).toHaveLength(1));
    expect(consultas(api)[0][2]).toEqual({ metodo: 'POST', identidad: 'dev-oficina-hatillo', json: { pregunta: 'Casos\nactivos' } });
  });

  test('procesando: muestra la pregunta, el estado y no duplica el envío', async () => {
    const usuario = eventoUsuario.setup();
    let liberar;
    const api = Api([() => new Promise((resolver) => { liberar = resolver; })]);
    render(<Pagina solicitarApi={api} />);
    await Preguntar(usuario, '¿Cuántos casos hay?');
    expect(pantalla.getByText('¿Cuántos casos hay?')).toBeInTheDocument();
    expect(pantalla.getByRole('status', { name: '' })).toHaveTextContent('Consultando los datos…');
    const campo = pantalla.getByLabelText('Pregunta para el Asistente de datos');
    await usuario.type(campo, 'Otra pregunta{Enter}');
    expect(pantalla.getByRole('button', { name: 'Consultando…' })).toBeDisabled();
    expect(consultas(api)).toHaveLength(1);
    liberar(Respuesta({ message: 'Hay 12 casos.' }));
    expect(await pantalla.findByText('Hay 12 casos.')).toBeInTheDocument();
    expect(pantalla.queryByText('Consultando los datos…')).not.toBeInTheDocument();
  });
});

describe('respuestas', () => {
  test('texto seguro: listas y énfasis, sin HTML ejecutable', async () => {
    const usuario = eventoUsuario.setup();
    const api = Api([Respuesta({ message: 'Resumen **importante**:\n- Uno\n- Dos\n<img src=x onerror="alert(1)">' })]);
    const { container } = render(<Pagina solicitarApi={api} />);
    await Preguntar(usuario, 'q');
    expect(await pantalla.findByText('importante')).toContainHTML('importante');
    expect(pantalla.getByText('importante').tagName).toBe('STRONG');
    expect(pantalla.getAllByRole('listitem').map((li) => li.textContent)).toEqual(expect.arrayContaining(['Uno', 'Dos']));
    expect(container.querySelector('img')).toBeNull();
    expect(pantalla.getByText(/<img src=x/)).toBeInTheDocument();
  });

  test('escalar: valor destacado con el encabezado presentado', async () => {
    const usuario = eventoUsuario.setup();
    const tabla = Tabla(['total'], [{ total: 1447 }], { single_value: true, caption: '1 fila' });
    tabla.display = { columns: ['Total'], rows: [{ Total: 1447 }] };
    const api = Api([Respuesta({ message: 'El total es **1447**.', table: tabla })]);
    render(<Pagina solicitarApi={api} />);
    await Preguntar(usuario, '¿Cuántos casos hay?');
    expect(await pantalla.findByText('Total')).toBeInTheDocument();
    expect(pantalla.getAllByText(/^1\D?447$/).some((e) => e.classList.contains('asistente-datos-valor-cifra'))).toBe(true);
    expect(pantalla.queryByRole('table')).not.toBeInTheDocument();
  });

  test('tabla: usa table.display, no las filas crudas, e informa el truncamiento', async () => {
    const usuario = eventoUsuario.setup();
    const tabla = Tabla(['estado', 'total'], [{ estado: 'ACTIVO', total: 18 }, { estado: 'CERRADO', total: null }],
      { truncated: true, caption: 'Se muestran las primeras 2 filas de un resultado más amplio.' });
    tabla.display = { columns: ['Estado', 'Total'], rows: [{ Estado: 'Activo', Total: 18 }, { Estado: 'Cerrado', Total: null }] };
    const api = Api([Respuesta({ message: 'Casos por estado.', table: tabla })]);
    render(<Pagina solicitarApi={api} />);
    await Preguntar(usuario, 'Casos por estado');
    const tablaDom = await pantalla.findByRole('table');
    expect(within(tablaDom).getAllByRole('columnheader').map((th) => th.textContent)).toEqual(['Estado', 'Total']);
    expect(within(tablaDom).getByText('Activo')).toBeInTheDocument();
    expect(within(tablaDom).queryByText('ACTIVO')).not.toBeInTheDocument();
    expect(within(tablaDom).getByText('—')).toBeInTheDocument();
    expect(pantalla.getByText(/no representa todos los registros/)).toBeInTheDocument();
  });

  test('vacío: mensaje del agente y nota de ámbito, sin tabla', async () => {
    const usuario = eventoUsuario.setup();
    const tabla = Tabla(['n'], []);
    const api = Api([Respuesta({
      message: 'No se encontraron resultados.', table: tabla,
      notes: [{ kind: 'ambito', text: 'No hay registros que cumplan la consulta dentro de su ámbito autorizado (Oficina Local 504). Este resultado no indica si existen registros fuera de ese ámbito.' }]
    })]);
    render(<Pagina solicitarApi={api} />);
    await Preguntar(usuario, 'q');
    expect(await pantalla.findByText(/no indica si existen registros fuera/)).toBeInTheDocument();
    expect(pantalla.queryByRole('table')).not.toBeInTheDocument();
  });

  test('notas: advertencias visibles; interpretación y supuestos en Consideraciones', async () => {
    const usuario = eventoUsuario.setup();
    const api = Api([Respuesta({
      notes: [
        { kind: 'advertencia', text: 'La consulta no aplicó el ranking pedido.' },
        { kind: 'interpretacion', text: 'casos; período: 2025' },
        { kind: 'supuesto', text: 'Se consideran casos con estado ACTIVO.' }
      ]
    })]);
    render(<Pagina solicitarApi={api} />);
    await Preguntar(usuario, 'q');
    expect(await pantalla.findByText('La consulta no aplicó el ranking pedido.')).toBeVisible();
    const detalles = pantalla.getByText('Consideraciones de la consulta').closest('details');
    expect(detalles).not.toHaveAttribute('open');
    expect(within(detalles).getByText(/No son datos institucionales verificados/)).toBeInTheDocument();
    expect(within(detalles).getByText('Se consideran casos con estado ACTIVO.')).toBeInTheDocument();
  });

  test('aclaración: invita a responder solo la precisión y no reenvía sola', async () => {
    const usuario = eventoUsuario.setup();
    const api = Api([Respuesta({ status: 'aclaracion', message: '¿Te refieres a casos activos o a todos los casos?', table: null, sources: [], databases: [] })]);
    render(<Pagina solicitarApi={api} />);
    await Preguntar(usuario, '¿Cuántos casos hubo?');
    expect(await pantalla.findByText('Se necesita precisar la pregunta')).toBeInTheDocument();
    expect(pantalla.getByText(/responder solo con lo que falta precisar/)).toBeInTheDocument();      // Paso 8.1: respuesta breve
    await usuario.click(pantalla.getByRole('button', { name: 'Editar la pregunta' }));
    expect(pantalla.getByLabelText('Pregunta para el Asistente de datos')).toHaveValue('¿Cuántos casos hubo?');
    expect(consultas(api)).toHaveLength(1);
  });

  test('no autorizado: mensaje del servidor sin detalles técnicos', async () => {
    const usuario = eventoUsuario.setup();
    const api = Api([Respuesta({
      status: 'no_autorizado', message: 'Esa información no está disponible para su perfil.', table: null, sources: [], databases: [],
      authorization: { estado: 'denegada', nivel: 'ESTABLECIMIENTO', codigo: 'UNAUTHORIZED_ENTITY' }
    })]);
    render(<Pagina solicitarApi={api} />);
    await Preguntar(usuario, 'Casos de otra región');
    expect(await pantalla.findByText('Consulta no autorizada')).toBeInTheDocument();
    expect(pantalla.queryByText(/UNAUTHORIZED/)).not.toBeInTheDocument();
  });

  test('servicio no disponible: aviso, envío bloqueado y comprobación explícita', async () => {
    const usuario = eventoUsuario.setup();
    const api = Api([], { disponible: false });
    render(<Pagina solicitarApi={api} />);
    expect(await pantalla.findByText(/no está disponible en este momento/)).toBeInTheDocument();
    await usuario.type(pantalla.getByLabelText('Pregunta para el Asistente de datos'), 'q');
    expect(pantalla.getByRole('button', { name: 'Enviar' })).toBeDisabled();
    expect(pantalla.getByRole('button', { name: 'Comprobar de nuevo' })).toBeInTheDocument();
  });

  test('error 503 o tiempo agotado: mensaje propio y reintento explícito', async () => {
    const usuario = eventoUsuario.setup();
    const api = Api([new ErrorDeApi('detalle interno', 504), Respuesta({ message: 'Ahora sí.' })]);
    render(<Pagina solicitarApi={api} />);
    await Preguntar(usuario, 'q');
    expect(await pantalla.findByText(/tardó demasiado en responder/)).toBeInTheDocument();
    expect(pantalla.queryByText('detalle interno')).not.toBeInTheDocument();
    expect(consultas(api)).toHaveLength(1);
    await usuario.click(pantalla.getByRole('button', { name: 'Reintentar' }));
    expect(await pantalla.findByText('Ahora sí.')).toBeInTheDocument();
    expect(consultas(api)).toHaveLength(2);
  });

  test('nueva conversación vacía el historial', async () => {
    const usuario = eventoUsuario.setup();
    const api = Api([Respuesta({ message: 'Primera.' })]);
    render(<Pagina solicitarApi={api} />);
    await Preguntar(usuario, 'q');
    await pantalla.findByText('Primera.');
    await usuario.click(pantalla.getByRole('button', { name: 'Nueva conversación' }));
    expect(pantalla.queryByText('Primera.')).not.toBeInTheDocument();
    expect(pantalla.getByText('¿Qué información necesitas consultar?')).toBeInTheDocument();
  });

  test('copia: respuesta en texto y tabla presentada en TSV segura', async () => {
    const usuario = eventoUsuario.setup();
    const escritura = jest.spyOn(navigator.clipboard, 'writeText');
    const tabla = Tabla(['nombre', 'total'], [{ nombre: '=SUMA(A1)', total: 3 }]);
    tabla.display = { columns: ['Nombre', 'Total'], rows: [{ Nombre: '=SUMA(A1)', Total: 3 }] };
    const api = Api([Respuesta({ message: 'Hay **3**.', table: tabla })]);
    render(<Pagina solicitarApi={api} />);
    await Preguntar(usuario, 'q');
    await usuario.click(await pantalla.findByRole('button', { name: 'Copiar respuesta' }));
    expect(escritura).toHaveBeenLastCalledWith('Hay 3.');
    await usuario.click(pantalla.getByRole('button', { name: 'Copiar tabla' }));
    expect(escritura).toHaveBeenLastCalledWith("Nombre\tTotal\n'=SUMA(A1)\t3");
    expect(pantalla.getByText(/Tabla copiada/)).toBeInTheDocument();
  });
});

describe('memoria conversacional (Paso 8.1)', () => {
  const CONVERSACION = { id: 'conversacion-0001', reiniciada: false, motivo: null };

  test('continúa la conversación con el identificador opaco del servidor y muestra la consulta interpretada', async () => {
    const usuario = eventoUsuario.setup();
    const api = Api([
      Respuesta({ message: 'Hay 240 casos activos.', conversacion: CONVERSACION }),
      Respuesta({ message: 'Por oficina local.', conversacion: CONVERSACION,
        consulta_interpretada: 'Casos activos de Central Sur, agrupados por oficina local' })
    ]);
    render(<Pagina solicitarApi={api} />);
    await Preguntar(usuario, '¿Cuántos casos activos hay en Central Sur?');
    await pantalla.findByText('Hay 240 casos activos.');
    expect(pantalla.queryByText('Consulta interpretada')).not.toBeInTheDocument();
    await Preguntar(usuario, 'Ahora desglósalos por oficina local');
    await pantalla.findByText('Por oficina local.');
    expect(consultas(api)[0][2].json).toEqual({ pregunta: '¿Cuántos casos activos hay en Central Sur?' });
    expect(consultas(api)[1][2].json).toEqual({ pregunta: 'Ahora desglósalos por oficina local', conversacion_id: 'conversacion-0001' });
    const detalle = pantalla.getByText('Consulta interpretada').closest('details');
    expect(detalle).not.toHaveAttribute('open');
    expect(within(detalle).getByText('Casos activos de Central Sur, agrupados por oficina local')).toBeInTheDocument();
    expect(pantalla.getByText(/preguntas de seguimiento/)).toBeInTheDocument();
  });

  test('Nueva conversación borra la memoria del servidor y la siguiente pregunta empieza sin contexto', async () => {
    const usuario = eventoUsuario.setup();
    const api = Api([Respuesta({ message: 'Primera.', conversacion: CONVERSACION }),
      Respuesta({ message: 'Segunda.', conversacion: { ...CONVERSACION, id: 'conversacion-0002' } })]);
    render(<Pagina solicitarApi={api} />);
    await Preguntar(usuario, 'q');
    await pantalla.findByText('Primera.');
    await usuario.click(pantalla.getByRole('button', { name: 'Nueva conversación' }));
    const borrado = api.mock.calls.find((c) => c[1] === '/api/asistente/conversaciones/conversacion-0001');
    expect(borrado[2]).toEqual({ metodo: 'DELETE', identidad: 'dev-oficina-hatillo' });
    await Preguntar(usuario, 'otra');
    await pantalla.findByText('Segunda.');
    expect(consultas(api)[1][2].json).toEqual({ pregunta: 'otra' });
  });

  test('avisa cuando el servidor reinició la conversación', async () => {
    const usuario = eventoUsuario.setup();
    const api = Api([Respuesta({ message: 'Hay 7.', conversacion: { id: 'conversacion-0003', reiniciada: true, motivo: 'expirada' } })]);
    render(<Pagina solicitarApi={api} />);
    await Preguntar(usuario, '¿Y esos?');
    expect(await pantalla.findByText(/expiró por inactividad; esta pregunta se respondió sin el contexto anterior/)).toBeInTheDocument();
  });

  test('salir borra la memoria del servidor con la identidad saliente; nada se guarda en el navegador', async () => {
    const usuario = eventoUsuario.setup();
    const guardar = jest.spyOn(Storage.prototype, 'setItem');
    const solicitarApi = jest.fn(async (_b, ruta) => {
      if (ruta === '/api/proceso/contexto') return OFICINA;
      if (ruta === '/api/asistente/disponibilidad') return { disponible: true };
      if (ruta === '/api/asistente/consultas') return Respuesta({ message: 'Hay 7 casos.', conversacion: CONVERSACION });
      return {};
    });
    render(<Aplicacion direccionApi="http://127.0.0.1:4000" ambiente="test"
      consultarEstado={async () => ({ dependenciasDisponibles: true })} solicitarApi={solicitarApi} />);
    await usuario.click(pantalla.getByRole('button', { name: 'Continuar' }));
    await usuario.click(await pantalla.findByRole('button', { name: 'Asistente de datos' }));
    await Preguntar(usuario, '¿Cuántos casos?');
    await pantalla.findByText('Hay 7 casos.');
    await usuario.click(pantalla.getByRole('button', { name: 'Salir' }));
    const borrado = solicitarApi.mock.calls.find((c) => c[1] === '/api/asistente/conversaciones/conversacion-0001');
    expect(borrado[2].identidad).toBe('dev-establecimiento-unico');
    expect(guardar.mock.calls.filter(([clave]) => /asistente/i.test(String(clave)))).toHaveLength(0);
    guardar.mockRestore();
  });
});

describe('presentación', () => {
  test('sugerencias según el nivel: sin listados de referencias para Región y Nacional', () => {
    const region = SugerenciasPara({ nivel: 'REGION', puedeVerCasosRegion: true, puedeConsultarReporteria: true });
    expect(region.join(' ')).toMatch(/oficina local/);
    expect(region.every((s) => /^¿Cuánt|^¿Qué/.test(s))).toBe(true);
    const establecimiento = SugerenciasPara({ nivel: 'ESTABLECIMIENTO', puedeVerListaSimplificada: true, puedeConsultarReferencias: true });
    expect(establecimiento.join(' ')).not.toMatch(/atenciones/);
    expect(SugerenciasPara({ nivel: null })).toEqual([]);
  });

  test('TSV: tabulaciones y saltos de línea dentro de un valor no rompen las columnas', () => {
    expect(TablaATsv({ columns: ['A'], rows: [{ A: 'x\ty\nz' }, { A: '-1' }, { A: -1 }] })).toBe("A\nx y z\n'-1\n-1");
  });
});

describe('accesibilidad', () => {
  test('estado inicial y respuesta con tabla sin infracciones automáticas', async () => {
    const usuario = eventoUsuario.setup();
    const tabla = Tabla(['estado', 'total'], [{ estado: 'ACTIVO', total: 18 }]);
    const api = Api([Respuesta({ message: 'Casos por estado.', table: tabla, notes: [{ kind: 'supuesto', text: 'x' }] })]);
    const { container } = render(<Pagina solicitarApi={api} />);
    expect(await axe(container)).toHaveNoViolations();
    await Preguntar(usuario, 'Casos por estado');
    await pantalla.findByRole('table');
    expect(await axe(container)).toHaveNoViolations();
  });
});
