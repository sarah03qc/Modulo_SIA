/*
 * Autora y responsable del proyecto: Sarah Priscilla Quesada Chaves.
 * Creación: 2026-12-18.
 * Detalle de solo lectura de atenciones y actividades desde el historial
 * del expediente. Datos sintéticos. HU-025, HU-031 y CP-05.
 */
import { render, screen as pantalla, within } from '@testing-library/react';
import eventoUsuario from '@testing-library/user-event';
import ExpedienteOperativo from '../src/funcionalidades/casos/ExpedienteOperativo';

const DETALLE = {
  casoId: 10,
  nombre: 'Persona sintetica',
  identificacion: 'ID-10',
  estado: 'CERRADO',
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
  atenciones: [{
    atencionId: 1,
    fechaAtencion: '2026-12-18',
    fechaRegistro: '2026-12-18 10:00:00',
    acciones: 'Acompañamiento conjunto.',
    recomendaciones: 'Volver a observar.',
    profesional: 'dev-profesional',
    digitador: 'dev-profesional',
    estrategia: 'Acompañar',
    estrategiaOtra: null,
    proximaAccion: null,
    fechaProxima: null,
    disciplinas: [
      { itemId: 39, codigo: 'NUTRICION', etiqueta: 'Nutrición' },
      { itemId: 40, codigo: 'PSICOLOGIA', etiqueta: 'Psicología' },
      { itemId: 43, codigo: 'TERAPIA_FISICA', etiqueta: 'Terapia Física' }
    ]
  }],
  participacionesGrupales: [{
    atencionGrupalId: 3,
    fechaAtencion: '2026-03-02',
    tema: 'Taller sintético',
    asistio: false,
    tipo: 'Taller',
    lugar: 'Salón comunal',
    acciones: 'Actividad grupal.',
    recomendaciones: null,
    digitador: 'dev-digitador',
    fechaRegistro: '2026-03-02 09:00:00',
    disciplinas: [{ itemId: 39, codigo: 'NUTRICION', etiqueta: 'Nutrición' }],
    profesionales: ['dev-profesional']
  }],
  programacion: [{
    actividadId: 6,
    titulo: 'Visita sintética',
    estado: 'REPROGRAMADA',
    fechaVigente: '2026-04-10',
    fechaPrevista: '2026-04-01',
    responsable: 'dev-oficina',
    tipo: 'Visita domiciliar',
    motivo: 'Cambio de horario.',
    observaciones: null,
    creadaEn: '2026-03-20 08:00:00',
    cambios: [{
      numero: 2,
      estadoAnterior: 'PROGRAMADA',
      estadoNuevo: 'REPROGRAMADA',
      fechaAnterior: '2026-04-01',
      fechaNueva: '2026-04-10',
      motivo: 'Cambio de horario.',
      usuario: 'dev-oficina',
      ocurridoEn: '2026-03-25 08:00:00'
    }]
  }],
  consultaIndividual: { disponibilidad: 'DISPONIBLE', mensaje: null },
  consultaGrupal: { disponibilidad: 'DISPONIBLE', mensaje: null },
  consultaPlanes: { disponibilidad: 'DISPONIBLE', mensaje: null },
  documentos: { disponibilidad: 'DISPONIBLE', cantidad: 0 },
  coordinaciones: { disponibilidad: 'DISPONIBLE', registros: [] },
  reportes: { disponibilidad: 'DISPONIBLE', registros: [] },
  cierre: { disponibilidad: 'DISPONIBLE', registro: null },
  lineaTiempo: [
    { clave: 'ESTADO-0', tipo: 'ESTADO', fecha: '2026-01-01', texto: 'Estado ACTIVO', responsable: null },
    { clave: 'ATENCION_GRUPAL-1', tipo: 'ATENCION_GRUPAL', fecha: '2026-03-02', texto: 'Participación sin asistencia confirmada. Taller sintético', responsable: null, referenciaId: 3 },
    { clave: 'PROGRAMACION-2', tipo: 'PROGRAMACION', fecha: '2026-04-10', texto: 'Programación REPROGRAMADA. Visita sintética', responsable: 'dev-oficina', referenciaId: 6 },
    { clave: 'ATENCION_INDIVIDUAL-3', tipo: 'ATENCION_INDIVIDUAL', fecha: '2026-12-18', texto: 'Acompañamiento conjunto.', responsable: 'dev-profesional', referenciaId: 1 }
  ],
  historial: []
};

async function AbrirHistorial() {
  const usuario = eventoUsuario.setup();
  render(
    <ExpedienteOperativo
      detalle={DETALLE}
      direccionApi="http://127.0.0.1:3001"
      identidad="dev-oficina"
      contexto={{}}
      solicitarApi={async () => ({})}
      alCerrar={() => {}}
      alActualizar={async () => {}}
    />
  );
  await usuario.click(pantalla.getByRole('tab', { name: 'Historial' }));
  return usuario;
}

describe('Expediente: detalle desde el historial', () => {
  test('solo los eventos con registro de origen son consultables', async () => {
    await AbrirHistorial();
    const botones = pantalla.getAllByRole('button', { name: /Ver detalle de/ });
    expect(botones).toHaveLength(3);
    expect(pantalla.getByText('2026-01-01 — Estado ACTIVO').closest('button')).toBeNull();
  });

  test('una atención individual muestra todas sus disciplinas (CP-05) y se cierra con Escape', async () => {
    const usuario = await AbrirHistorial();
    const disparador = pantalla.getByRole('button', { name: /Ver detalle de atención individual/ });
    await usuario.click(disparador);
    const dialogo = pantalla.getByRole('dialog', { name: 'Atención del 2026-12-18' });
    const disciplinas = within(dialogo).getByRole('list', { name: '3 disciplinas' });
    expect(within(disciplinas).getAllByRole('listitem').map((li) => li.textContent))
      .toEqual(['Nutrición', 'Psicología', 'Terapia Física']);
    expect(dialogo).toHaveTextContent('Acompañar');
    expect(dialogo).toHaveTextContent('dev-profesional');
    expect(dialogo).toHaveTextContent('Volver a observar.');
    expect(within(dialogo).queryByRole('textbox')).toBeNull();
    expect(dialogo).not.toHaveTextContent('Lugar');
    await usuario.keyboard('{Escape}');
    expect(pantalla.queryByRole('dialog')).toBeNull();
    expect(disparador).toHaveFocus();
  });

  test('una grupal muestra su asistencia y no a los demás participantes', async () => {
    const usuario = await AbrirHistorial();
    await usuario.click(pantalla.getByRole('button', { name: /Ver detalle de atención grupal/ }));
    const dialogo = pantalla.getByRole('dialog', { name: 'Taller sintético' });
    expect(dialogo).toHaveTextContent('No asistió');
    expect(dialogo).toHaveTextContent('Salón comunal');
    expect(dialogo).toHaveTextContent('Taller');
    expect(dialogo).toHaveTextContent('no se muestran los demás participantes');
    await usuario.click(within(dialogo).getByRole('button', { name: 'Cerrar' }));
    expect(pantalla.queryByRole('dialog')).toBeNull();
  });

  test('una actividad programada muestra estado y reprogramaciones', async () => {
    const usuario = await AbrirHistorial();
    await usuario.click(pantalla.getByRole('button', { name: /Ver detalle de actividad programada/ }));
    const dialogo = pantalla.getByRole('dialog', { name: 'Visita sintética' });
    expect(dialogo).toHaveTextContent('Reprogramada');
    expect(dialogo).toHaveTextContent('2026-04-01 → 2026-04-10');
    expect(dialogo).toHaveTextContent('Visita domiciliar');
    expect(dialogo).not.toHaveTextContent('Disciplinas');
    await usuario.click(within(dialogo).getByRole('button', { name: 'Cerrar detalle' }));
    expect(pantalla.queryByRole('dialog')).toBeNull();
  });
});
