/*
 * Autora y responsable del proyecto: Sarah Priscilla Quesada Chaves.
 * Creación: 2026-12-18.
 * Detalle consultable de atenciones y programación desde el historial del
 * expediente. Datos sintéticos. HU-025, HU-031 y CP-05.
 */
'use strict';

const {
  CrearRepositorioProceso
} = require('../src/modules/proceso-interdisciplinario/repositorio-proceso');

function ErrorPermiso() {
  const error = new Error('denegado');
  error.sqlNumber = 229;
  return error;
}

describe('Expediente: lectura del detalle de registros', () => {
  test('la grupal lee solo la fila de esta persona y agrupa disciplinas y profesionales', async () => {
    const query = jest.fn(async (texto) => {
      if (/FROM dbo\.ate_grupal_disciplina/.test(texto)) {
        return [
          { atencion_grupal_id: 3, disciplina_item_id: 39, codigo: 'NUTRICION', etiqueta: 'Nutrición' },
          { atencion_grupal_id: 3, disciplina_item_id: 40, codigo: 'PSICOLOGIA', etiqueta: 'Psicología' }
        ];
      }
      if (/FROM dbo\.ate_grupal_profesional/.test(texto)) {
        return [{ atencion_grupal_id: 3, profesional_usuario: 'dev-profesional' }];
      }
      return [{
        atencion_grupal_id: 3,
        fecha_atencion: '2026-03-02',
        tema: 'Taller sintético',
        lugar: 'Salón',
        tipo_etiqueta: 'Taller',
        asistio: 1,
        per_id_persona: 'SYN-1'
      }];
    });
    const filas = await CrearRepositorioProceso({ query }).ListarParticipacionesGrupales(9);
    expect(filas[0].disciplinas.map((d) => d.etiqueta)).toEqual(['Nutrición', 'Psicología']);
    expect(filas[0].profesionales.map((p) => p.profesional_usuario)).toEqual(['dev-profesional']);
    for (const [texto] of query.mock.calls) {
      expect(texto).toMatch(/caso_id = @casoId/);
    }
  });

  test('sin permiso en las lecturas complementarias quedan en null, no vacías', async () => {
    const query = jest.fn(async (texto) => {
      if (/ate_grupal_disciplina|ate_grupal_profesional|prog_cambio/.test(texto)) {
        throw ErrorPermiso();
      }
      if (/prog_actividad/.test(texto)) {
        return [{ actividad_id: 6, titulo: 'Visita', estado: 'REPROGRAMADA' }];
      }
      return [{ atencion_grupal_id: 3, tema: 'Taller', asistio: null }];
    });
    const repositorio = CrearRepositorioProceso({ query });
    const grupales = await repositorio.ListarParticipacionesGrupales(9);
    const actividades = await repositorio.ListarProgramacionCaso(9);
    expect(grupales[0].disciplinas).toBeNull();
    expect(grupales[0].profesionales).toBeNull();
    expect(actividades[0].cambios).toBeNull();
  });

  test('la programación agrupa sus cambios y no lee a las demás personas', async () => {
    const query = jest.fn(async (texto) => {
      if (/FROM dbo\.prog_cambio/.test(texto)) {
        return [
          { actividad_id: 6, numero: 1, estado_anterior: null, estado_nuevo: 'PROGRAMADA' },
          { actividad_id: 6, numero: 2, estado_anterior: 'PROGRAMADA', estado_nuevo: 'REPROGRAMADA' },
          { actividad_id: 7, numero: 1, estado_anterior: null, estado_nuevo: 'PROGRAMADA' }
        ];
      }
      return [
        { actividad_id: 6, titulo: 'Visita', estado: 'REPROGRAMADA' },
        { actividad_id: 7, titulo: 'Llamada', estado: 'PROGRAMADA' }
      ];
    });
    const filas = await CrearRepositorioProceso({ query }).ListarProgramacionCaso(9);
    expect(filas[0].cambios.map((c) => c.numero)).toEqual([1, 2]);
    expect(filas[1].cambios).toHaveLength(1);
    expect(query.mock.calls.some(([texto]) => /SELECT[\s\S]*per_id_persona[\s\S]*FROM dbo\.prog_persona/.test(texto)))
      .toBe(false);
  });
});
