'use strict';

/*
 * CP-05. Varias disciplinas en una atención individual.
 * Autora y responsable del proyecto: Sarah Priscilla Quesada Chaves.
 * Creación: 2026-12-18.
 */

const { CrearContextoUsuario } = require('../src/infrastructure/auth/user-context');
const { CrearServicioAtenciones } = require('../src/modules/atenciones/servicio-atenciones');
const { CrearRepositorioAtenciones } = require('../src/modules/atenciones/repositorio-atenciones');
const { LeerAtencionIndividual } = require('../src/modules/atenciones/validacion-atenciones');
const { CrearRepositorioProceso } = require('../src/modules/proceso-interdisciplinario/repositorio-proceso');

const CUERPO = Object.freeze({
  casoId: 9,
  fechaAtencion: '2026-12-18',
  disciplinas: [39, 40],
  estrategiaId: 2,
  acciones: 'Acompañamiento sintético conjunto.',
  recomendaciones: 'Volver a observar.'
});

function AccesoOficina() {
  return CrearContextoUsuario({
    source: 'SYNTHETIC_DEVELOPMENT',
    principalId: 'dev-oficina-hatillo',
    grants: [{ role: 'OFICINA_LOCAL', regionId: 1, localOfficeId: 101 }]
  });
}

function Catalogo() {
  return [
    { cat_item_id: 39, codigo_catalogo: 'DISCIPLINA', codigo: 'NUTRICION', etiqueta: 'Nutrición' },
    { cat_item_id: 40, codigo_catalogo: 'DISCIPLINA', codigo: 'PSICOLOGIA', etiqueta: 'Psicología' },
    { cat_item_id: 43, codigo_catalogo: 'DISCIPLINA', codigo: 'TERAPIA_FISICA', etiqueta: 'Terapia Física' },
    { cat_item_id: 2, codigo_catalogo: 'ESTRATEGIA', codigo: 'ACOMPANAR', etiqueta: 'Acompañar' }
  ];
}

function Servicio(registrar = jest.fn(async () => 501)) {
  return {
    registrar,
    servicio: CrearServicioAtenciones({
      adaptador: {
        BuscarOficinaLocal: jest.fn(async () => ({ region_id: 1 })),
        BuscarRegion: jest.fn(async () => ({})),
        BuscarEstablecimiento: jest.fn(async () => ({ local_office_id: 101, region_id: 1 }))
      },
      repositorio: {
        ListarCatalogo: jest.fn(async () => Catalogo()),
        BuscarCaso: jest.fn(async () => ({ caso_id: 9, per_id_persona: 'SYN-9', estado: 'ACTIVO' })),
        RegistrarIndividual: registrar
      }
    })
  };
}

describe('CP-05: contrato de la atención individual', () => {
  test('acepta una disciplina y varias disciplinas', () => {
    expect(LeerAtencionIndividual({ ...CUERPO, disciplinas: [39] }).disciplinas).toEqual([39]);
    expect(LeerAtencionIndividual({ ...CUERPO, disciplinas: [39, '40', 43] }).disciplinas)
      .toEqual([39, 40, 43]);
  });

  test.each([
    ['sin disciplinas', { disciplinas: [] }, /Seleccione al menos una disciplina/],
    ['sin la lista', { disciplinas: undefined }, /Seleccione al menos una disciplina/],
    ['lista nula', { disciplinas: null }, /Seleccione al menos una disciplina/],
    ['valor que no es lista', { disciplinas: 39 }, /deben enviarse como lista/],
    ['disciplina repetida', { disciplinas: [39, 39] }, /no puede repetirse/],
    ['identificador inválido', { disciplinas: [39, 'x'] }, /disciplina no es válido/],
    ['identificador negativo', { disciplinas: [-1] }, /disciplina no es válido/],
    ['demasiadas disciplinas', { disciplinas: Array.from({ length: 13 }, (_, i) => i + 1) }, /cantidad de disciplinas/],
    ['campo anterior disciplinaId', { disciplinaId: 39 }, /lista «disciplinas»/]
  ])('rechaza %s', (_nombre, cambio, mensaje) => {
    expect(() => LeerAtencionIndividual({ ...CUERPO, ...cambio })).toThrow(mensaje);
  });
});

describe('CP-05: servicio de atenciones', () => {
  test('registra una sola atención con dos disciplinas y devuelve sus etiquetas', async () => {
    const { servicio, registrar } = Servicio();
    const resultado = await servicio.RegistrarIndividual(
      AccesoOficina(),
      LeerAtencionIndividual(CUERPO)
    );
    expect(registrar).toHaveBeenCalledTimes(1);
    expect(registrar.mock.calls[0][0].disciplinas).toEqual([39, 40]);
    expect(resultado.atencionId).toBe(501);
    expect(resultado.disciplinas.map((item) => item.etiqueta)).toEqual(['Nutrición', 'Psicología']);
  });

  test('rechaza una disciplina fuera del catálogo vigente sin escribir', async () => {
    const { servicio, registrar } = Servicio();
    await expect(servicio.RegistrarIndividual(
      AccesoOficina(),
      LeerAtencionIndividual({ ...CUERPO, disciplinas: [39, 777] })
    )).rejects.toMatchObject({ status: 400, message: 'Una disciplina no pertenece al catálogo vigente.' });
    expect(registrar).not.toHaveBeenCalled();
  });

  test('una estrategia no se acepta como disciplina', async () => {
    const { servicio, registrar } = Servicio();
    await expect(servicio.RegistrarIndividual(
      AccesoOficina(),
      LeerAtencionIndividual({ ...CUERPO, disciplinas: [2] })
    )).rejects.toMatchObject({ status: 400 });
    expect(registrar).not.toHaveBeenCalled();
  });
});

describe('CP-05: persistencia transaccional', () => {
  function Cliente() {
    const consultas = [];
    const transaccion = {
      query: jest.fn(async (texto, parametros) => {
        consultas.push({ texto, parametros });
        if (/FROM dbo\.caso_ai WITH/.test(texto)) {
          return [{ caso_id: 9, per_id_persona: 'SYN-9' }];
        }
        if (/INSERT INTO dbo\.ate_individual \(/.test(texto)) {
          return [{ atencion_individual_id: 501 }];
        }
        return [];
      })
    };
    return {
      consultas,
      cliente: { EnTransaccion: jest.fn(async (trabajo) => trabajo(transaccion)) }
    };
  }

  test('inserta una fila de atención y una fila por disciplina en la misma transacción', async () => {
    const { cliente, consultas } = Cliente();
    const repositorio = CrearRepositorioAtenciones(cliente);
    const id = await repositorio.RegistrarIndividual({
      ...CUERPO,
      disciplinas: [39, 40, 43],
      personaId: 'SYN-9',
      oficinaLocalId: 101,
      regionId: 1,
      estrategiaOtraTexto: null,
      proximaAccion: null,
      fechaProxima: null,
      profesional: 'dev-oficina-hatillo',
      digitador: 'dev-oficina-hatillo',
      rol: 'OFICINA_LOCAL',
      ambitoTexto: 'OL-101'
    });
    expect(id).toBe(501);
    expect(cliente.EnTransaccion).toHaveBeenCalledTimes(1);
    const atencion = consultas.filter((c) => /INSERT INTO dbo\.ate_individual \(/.test(c.texto));
    expect(atencion).toHaveLength(1);
    expect(atencion[0].texto).not.toMatch(/disciplina/);
    const disciplinas = consultas.filter((c) => /INSERT INTO dbo\.ate_individual_disciplina/.test(c.texto));
    expect(disciplinas.map((c) => c.parametros.disciplinaId.value)).toEqual([39, 40, 43]);
    expect(disciplinas.every((c) => c.parametros.atencionId.value === 501)).toBe(true);
    expect(consultas.some((c) => /aud_evento/.test(c.texto))).toBe(true);
  });

  test('si falla una disciplina, la transacción propaga el error', async () => {
    const transaccion = {
      query: jest.fn(async (texto) => {
        if (/FROM dbo\.caso_ai WITH/.test(texto)) {
          return [{ caso_id: 9, per_id_persona: 'SYN-9' }];
        }
        if (/INSERT INTO dbo\.ate_individual \(/.test(texto)) {
          return [{ atencion_individual_id: 501 }];
        }
        if (/ate_individual_disciplina/.test(texto)) {
          const error = new Error('duplicado');
          error.sqlNumber = 2627;
          throw error;
        }
        return [];
      })
    };
    const repositorio = CrearRepositorioAtenciones({
      EnTransaccion: async (trabajo) => trabajo(transaccion)
    });
    await expect(repositorio.RegistrarIndividual({
      ...CUERPO,
      personaId: 'SYN-9',
      oficinaLocalId: 101,
      regionId: 1,
      profesional: 'p',
      digitador: 'p',
      rol: 'OFICINA_LOCAL',
      ambitoTexto: 'OL-101'
    })).rejects.toMatchObject({ code: 'DUPLICADO' });
    expect(transaccion.query.mock.calls.some(([texto]) => /aud_evento/.test(texto))).toBe(false);
  });
});

describe('CP-05: lectura del expediente', () => {
  test('agrupa las disciplinas sin repetir la atención', async () => {
    const query = jest.fn(async (texto) => {
      if (/FROM dbo\.ate_individual_disciplina/.test(texto)) {
        return [
          { atencion_individual_id: 501, disciplina_item_id: 39, codigo: 'NUTRICION', etiqueta: 'Nutrición' },
          { atencion_individual_id: 501, disciplina_item_id: 40, codigo: 'PSICOLOGIA', etiqueta: 'Psicología' },
          { atencion_individual_id: 502, disciplina_item_id: 43, codigo: 'TERAPIA_FISICA', etiqueta: 'Terapia Física' }
        ];
      }
      return [
        { atencion_individual_id: 501, fecha_atencion: '2026-12-18', acciones: 'A' },
        { atencion_individual_id: 502, fecha_atencion: '2026-12-18', acciones: 'B' },
        { atencion_individual_id: 503, fecha_atencion: '2026-12-18', acciones: 'Histórica sin fila' }
      ];
    });
    const repositorio = CrearRepositorioProceso({ query });
    const filas = await repositorio.ListarAtencionesIndividuales(9);
    expect(filas).toHaveLength(3);
    expect(filas[0].disciplinas.map((d) => d.etiqueta)).toEqual(['Nutrición', 'Psicología']);
    expect(filas[1].disciplinas.map((d) => d.codigo)).toEqual(['TERAPIA_FISICA']);
    expect(filas[2].disciplinas).toEqual([]);
    expect(query.mock.calls[0][0]).not.toMatch(/disciplina_item_id/);
  });
});
