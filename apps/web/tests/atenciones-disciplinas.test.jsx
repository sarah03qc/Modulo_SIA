/*
 * Autora y responsable del proyecto: Sarah Priscilla Quesada Chaves.
 * Creación: 2026-12-18.
 * CP-05. Una atención individual con varias disciplinas se registra una vez.
 */
import { render, screen as pantalla, within } from '@testing-library/react';
import eventoUsuario from '@testing-library/user-event';
import AtencionesPagina from '../src/funcionalidades/atenciones/AtencionesPagina';
import ExpedienteOperativo from '../src/funcionalidades/casos/ExpedienteOperativo';

const CATALOGOS = {
  disciplinas: {
    disponibilidad: 'DISPONIBLE',
    items: [
      { itemId: 39, codigo: 'NUTRICION', etiqueta: 'Nutrición' },
      { itemId: 40, codigo: 'PSICOLOGIA', etiqueta: 'Psicología' },
      { itemId: 43, codigo: 'TERAPIA_FISICA', etiqueta: 'Terapia Física' }
    ]
  },
  estrategias: {
    disponibilidad: 'DISPONIBLE',
    items: [{ itemId: 2, codigo: 'ACOMPANAR', etiqueta: 'Acompañar', requiereTexto: false }]
  },
  tipos: { disponibilidad: 'DISPONIBLE', items: [] }
};

function Montar() {
  const enviados = [];
  const solicitarApi = jest.fn(async (_base, ruta, opciones = {}) => {
    if (ruta === '/api/atenciones/catalogos') {
      return CATALOGOS;
    }
    if (ruta === '/api/atenciones/casos/9') {
      return { casoId: 9, identificacion: 'SYN-1100102-09', establecimientoId: null, estado: 'ACTIVO' };
    }
    if (ruta === '/api/atenciones/individuales' && opciones.metodo === 'POST') {
      enviados.push(opciones.json);
      return { atencionId: 501 };
    }
    throw new Error(`Ruta no prevista: ${ruta}`);
  });
  render(
    <AtencionesPagina
      direccionApi="http://127.0.0.1:4000"
      identidad="dev-oficina-hatillo"
      parametros={{ casoId: 9 }}
      solicitarApi={solicitarApi}
    />
  );
  return { enviados };
}

async function LlenarBase(usuario) {
  await pantalla.findByText(/Caso seleccionado/);
  await usuario.type(pantalla.getByLabelText('Fecha real de atención'), '2026-12-18');
  await usuario.selectOptions(pantalla.getByLabelText('Estrategia de intervención'), '2');
  await usuario.type(pantalla.getByLabelText('Acciones realizadas'), 'Acompañamiento conjunto sintético.');
  await usuario.type(pantalla.getByLabelText('Recomendaciones', { selector: '#recomendaciones-atencion' }), 'Volver a observar.');
}

function Grupo() {
  return pantalla.getByRole('group', { name: /Disciplinas participantes/ });
}

beforeEach(() => {
  sessionStorage.clear();
});

describe('CP-05: atención individual con varias disciplinas', () => {
  test('envía una sola atención con Nutrición y Psicología', async () => {
    const usuario = eventoUsuario.setup();
    const { enviados } = Montar();
    await LlenarBase(usuario);
    expect(within(Grupo()).getByText('(Ninguna seleccionada)')).toBeTruthy();
    await usuario.click(within(Grupo()).getByRole('checkbox', { name: 'Nutrición' }));
    await usuario.click(within(Grupo()).getByRole('checkbox', { name: 'Psicología' }));
    expect(within(Grupo()).getByText('(2 seleccionadas)')).toBeTruthy();
    await usuario.click(pantalla.getAllByRole('button', { name: 'Registrar atención individual' }).at(-1));
    expect(await pantalla.findByText('La atención individual quedó registrada.')).toBeTruthy();
    expect(enviados).toHaveLength(1);
    expect(enviados[0].disciplinas).toEqual([39, 40]);
    expect(enviados[0]).not.toHaveProperty('disciplinaId');
  });

  test('envía una sola disciplina', async () => {
    const usuario = eventoUsuario.setup();
    const { enviados } = Montar();
    await LlenarBase(usuario);
    await usuario.click(within(Grupo()).getByRole('checkbox', { name: 'Terapia Física' }));
    expect(within(Grupo()).getByText('(1 seleccionada)')).toBeTruthy();
    await usuario.click(pantalla.getAllByRole('button', { name: 'Registrar atención individual' }).at(-1));
    expect(await pantalla.findByText('La atención individual quedó registrada.')).toBeTruthy();
    expect(enviados[0].disciplinas).toEqual([43]);
  });

  test('sin disciplina no envía y lo anuncia; desmarcar retira la disciplina', async () => {
    const usuario = eventoUsuario.setup();
    const { enviados } = Montar();
    await LlenarBase(usuario);
    const nutricion = within(Grupo()).getByRole('checkbox', { name: 'Nutrición' });
    await usuario.click(nutricion);
    await usuario.click(nutricion);
    expect(nutricion).not.toBeChecked();
    await usuario.click(pantalla.getAllByRole('button', { name: 'Registrar atención individual' }).at(-1));
    expect(within(Grupo()).getByRole('alert')).toHaveTextContent('Seleccione al menos una disciplina.');
    expect(Grupo()).toHaveAttribute('aria-invalid', 'true');
    expect(enviados).toHaveLength(0);
    await usuario.click(within(Grupo()).getByRole('checkbox', { name: 'Psicología' }));
    expect(within(Grupo()).queryByRole('alert')).toBeNull();
    expect(pantalla.queryByText('Seleccione al menos una disciplina.')).toBeNull();
    await usuario.click(pantalla.getAllByRole('button', { name: 'Registrar atención individual' }).at(-1));
    expect(await pantalla.findByText('La atención individual quedó registrada.')).toBeTruthy();
    expect(enviados[0].disciplinas).toEqual([40]);
  });

  test('una captura anterior con una sola disciplina se restaura como lista', async () => {
    sessionStorage.setItem('sia-captura:atencion:dev-oficina-hatillo', JSON.stringify({
      guardadoEn: '2026-12-10T10:00:00.000Z',
      valor: {
        individual: {
          fechaAtencion: '2026-12-10',
          disciplinaId: '40',
          estrategiaId: '',
          estrategiaOtraTexto: '',
          acciones: 'Texto recuperado',
          recomendaciones: '',
          proximaAccion: '',
          fechaProxima: ''
        },
        grupal: null,
        casoSeleccionado: null
      }
    }));
    const usuario = eventoUsuario.setup();
    Montar();
    await usuario.click(await pantalla.findByRole('button', { name: 'Restaurar captura' }));
    expect(within(Grupo()).getByRole('checkbox', { name: 'Psicología' })).toBeChecked();
    expect(within(Grupo()).getByRole('checkbox', { name: 'Nutrición' })).not.toBeChecked();
    expect(pantalla.getByLabelText('Acciones realizadas')).toHaveValue('Texto recuperado');
  });
});

describe('CP-05: expediente', () => {
  test('muestra las disciplinas de cada atención y conserva las históricas', async () => {
    const usuario = eventoUsuario.setup();
    render(
      <ExpedienteOperativo
        detalle={{
          casoId: 10,
          nombre: 'Persona sintetica',
          identificacion: 'ID-10',
          estado: 'ACTIVO',
          establecimientoNombre: 'Establecimiento sintetico',
          fechaApertura: '2026-01-01',
          prioridadCodigo: 'MODERADO',
          prioridadEtiqueta: 'Moderado',
          consecutivo: 'REF-10',
          contextoIngreso: {},
          ultimaAtencion: { mensaje: 'Sin atención registrada.' },
          pendientes: [],
          valoraciones: [],
          plan: null,
          planes: [],
          atenciones: [
            {
              atencionId: 1,
              fechaAtencion: '2026-12-18',
              acciones: 'Acompañamiento conjunto.',
              disciplinas: [
                { itemId: 39, codigo: 'NUTRICION', etiqueta: 'Nutrición' },
                { itemId: 40, codigo: 'PSICOLOGIA', etiqueta: 'Psicología' }
              ]
            },
            { atencionId: 2, fechaAtencion: '2026-11-02', acciones: 'Atención anterior.', disciplinas: [] }
          ],
          participacionesGrupales: [],
          consultaIndividual: { disponibilidad: 'DISPONIBLE', mensaje: null },
          consultaGrupal: { disponibilidad: 'DISPONIBLE', mensaje: null },
          consultaPlanes: { disponibilidad: 'DISPONIBLE', mensaje: null },
          documentos: { disponibilidad: 'DISPONIBLE', cantidad: 0 },
          coordinaciones: { disponibilidad: 'DISPONIBLE', registros: [] },
          reportes: { disponibilidad: 'DISPONIBLE', registros: [] },
          cierre: { disponibilidad: 'DISPONIBLE', registro: null },
          lineaTiempo: [],
          historial: []
        }}
        direccionApi="http://127.0.0.1:3001"
        identidad="dev-oficina"
        contexto={{}}
        solicitarApi={async () => ({})}
        alCerrar={() => {}}
        alActualizar={async () => {}}
      />
    );
    await usuario.click(pantalla.getByRole('tab', { name: 'Atenciones y seguimiento' }));
    const conjunta = pantalla.getByText('Acompañamiento conjunto.', { exact: false }).closest('li');
    expect(conjunta).toHaveTextContent('2026-12-18. Nutrición, Psicología. Acompañamiento conjunto.');
    const historica = pantalla.getByText('Atención anterior.', { exact: false }).closest('li');
    expect(historica).toHaveTextContent('2026-11-02. Atención anterior.');
  });
});
