'use strict';

const { CrearContextoUsuario } = require('../src/infrastructure/auth/user-context');
const { BuscarPrincipalDesarrollo } = require('../src/infrastructure/auth/development-access');
const { ErrorConflicto, ErrorNoEncontrado, ErrorValidacion } = require('../src/common/errors');
const { CrearServicioReferencias } = require('../src/modules/references/reference-service');
const { CrearRepositorioReferencias } = require('../src/modules/references/reference-repository');
const { GenerarLibroPlantilla, LeerLibroPlantilla } = require('../src/modules/references/reference-template');
const { ACTIVE_CASE_MESSAGE } = require('../src/modules/references/reference-constants');

function AccesoDePrueba(principalId) {
  return CrearContextoUsuario(BuscarPrincipalDesarrollo(principalId));
}

function FilasDeCatalogo(options = {}) {
  const riesgo = options.withRiskMotives ? [
    ['MOTIVO_REFERENCIA', 18, 'FACTOR_RIESGO_INDIVIDUAL', 'Factor de riesgo individual'],
    ['MOTIVO_REFERENCIA', 19, 'FACTOR_RIESGO_HOGAR_FAMILIAR', 'Factor de riesgo hogar-familiar'],
    ['MOTIVO_REFERENCIA', 20, 'FACTOR_RIESGO_COMUNITARIO', 'Factor de riesgo comunitario']
  ] : [];
  return [
    ['VIA_ATENCION', 1, 'URGENCIA', 'Urgencia'],
    ['VIA_ATENCION', 2, 'NO_INMEDIATA', 'No inmediata'],
    ['ORIGEN_REFERENCIA', 3, 'VIGILANCIA_TAMIZAJE', 'Vigilancia / tamizaje'],
    ['ORIGEN_REFERENCIA', 4, 'OBSERVACION', 'Observación'],
    ['ORIGEN_REFERENCIA', 5, 'INFORMACION_FAMILIA_U_OTROS', 'Información aportada por la familia u otros'],
    ['ORIGEN_REFERENCIA', 6, 'REFERENCIA_EXTERNA', 'Referencia externa'],
    ['MOTIVO_REFERENCIA', 7, 'CONDICION_MALNUTRICION', 'Condición de malnutrición'],
    ['MOTIVO_REFERENCIA', 8, 'MALNUTRICION_NECESIDADES_ESPECIALES', 'Malnutrición con necesidades especiales'],
    ['MOTIVO_REFERENCIA', 9, 'EDIN_II_RIESGO_RETRASO_ROJO', 'EDIN II: riesgo de retraso (rojo)'],
    ['MOTIVO_REFERENCIA', 10, 'EVADE_RIESGO_REZAGO_0_1', 'EVADE: riesgo de rezago (0,1 sin logro de edad anterior)'],
    ['MOTIVO_REFERENCIA', 11, 'OTRA_CONDICION_SALUD', 'Otra condición de salud'],
    ...riesgo
  ].map(([catalog, itemId, code, label], index) => ({
    cat_item_id: itemId,
    codigo_catalogo: catalog,
    codigo: code,
    etiqueta: label,
    orden: index + 1
  }));
}

function FilaDePersona(overrides = {}) {
  return {
    person_id: 'SYN-1100102-09',
    given_name: 'Ana',
    first_surname: 'Solis',
    second_surname: 'Rojas',
    birth_date: '2020-01-15',
    sex_name: 'Femenino',
    establishment_id: 1100102,
    establishment_name: 'Establecimiento de prueba',
    local_office_id: 101,
    local_office_name: 'Hatillo',
    region_id: 1,
    region_name: 'Central Sur',
    address_line: 'Dirección sintética',
    phone_one: '22220000',
    phone_two: null,
    location_count: 1,
    ...overrides
  };
}

function SolicitudDePrueba(overrides = {}) {
  return {
    personId: 'SYN-1100102-09',
    referenceDate: '2026-11-06',
    attentionRouteCode: 'URGENCIA',
    originCode: 'OBSERVACION',
    consecutive: 'DNCC-DRCS-OL101-1100102-REF-015-2026',
    motives: [
      { code: 'CONDICION_MALNUTRICION', specification: 'detalle de crecimiento', conditions: [{ code: 'OBESIDAD' }] },
      { code: 'OTRA_CONDICION_SALUD', specification: 'detalle de salud' }
    ],
    previousActions: 'acciones previas',
    previousResults: 'resultados previos',
    complementaryInformation: 'información complementaria',
    riskContext: {
      INDIVIDUAL: 'NINGUNO_IDENTIFICADO',
      HOGAR_FAMILIAR: 'SE_DESCONOCE',
      COMUNITARIO: 'NO_APLICA'
    },
    captureOrigin: 'MANUAL',
    templateVersion: null,
    draftId: null,
    responsibleProvided: false,
    responsible: null,
    ...overrides
  };
}

function CrearMontaje(options = {}) {
  const state = {
    activeCase: options.activeCase || false,
    inserts: [],
    drafts: []
  };
  const repository = {
    ListarCatalogo: jest.fn(async () => FilasDeCatalogo(options)),
    PersonaTieneCasoActivo: jest.fn(async () => state.activeCase),
    InsertarEnviada: jest.fn(async (record) => {
      if (options.failTimes && state.inserts.length < options.failTimes) {
        state.inserts.push(record);
        const error = new Error('interbloqueo');
        error.code = options.failureCode || 'DEADLOCK';
        throw error;
      }
      if (options.duplicateOnInsert) {
        const error = new Error('duplicado');
        error.code = 'DUPLICATE_CONSECUTIVE';
        throw error;
      }
      state.inserts.push(record);
      return { referenceId: 77, sentAt: '2026-11-06 18:04:00' };
    }),
    ListarReferencias: jest.fn(async () => options.page || { total: 0, items: [] }),
    BuscarReferencia: jest.fn(async () => options.header || null),
    ListarMotivos: jest.fn(async () => options.motives || []),
    ListarCondiciones: jest.fn(async () => options.conditions || []),
    RegistrarImpresion: jest.fn(async () => ({ generatedAt: '2026-11-06 19:10:00' })),
    GuardarBorrador: jest.fn(async (draft) => {
      state.drafts.push(draft);
      return { draftId: draft.draftId || 4, updatedAt: '2026-11-06 18:00:00' };
    }),
    ListarBorradores: jest.fn(async () => []),
    EliminarBorrador: jest.fn(async () => true)
  };
  const people = new Map([[FilaDePersona().person_id, FilaDePersona()]]);
  const adapter = {
    BuscarEstablecimiento: jest.fn(async (id) => (
      id === 1100102 ? { establishmentId: 1100102, localOfficeId: 101, regionId: 1 } : null
    )),
    BuscarOficinaLocal: jest.fn(async (id) => (
      id === 101 ? { localOfficeId: 101, regionId: 1, name: 'Hatillo' } : null
    )),
    BuscarRegion: jest.fn(async () => ({ regionId: 1, name: 'Central Sur' })),
    BuscarPersonaEnAmbito: jest.fn(async ({ personId }) => {
      const row = people.get(personId);
      return row ? [row] : [];
    }),
    ListarServicios: jest.fn(async () => [{ service_name: 'Leche extramuros' }]),
    ListarFilasEncargado: jest.fn(async () => [{
      person_id: 'SYN-ENC-01',
      given_name: 'Luis',
      first_surname: 'Solis',
      second_surname: '',
      mother_id: 'SYN-ENC-01',
      father_id: null,
      guardian_id: 'SYN-ENC-01'
    }]),
    BuscarPersonas: jest.fn(async () => ({ total: 1, items: [FilaDePersona()] }))
  };
  const service = CrearServicioReferencias({
    periodId: 2026,
    adapter,
    repository,
    clock: () => new Date(2026, 10, 6)
  });
  return { service, repository, adapter, state, people };
}

function CrearZipConTamanoDeclarado(tamanoDescomprimido) {
  const nombre = Buffer.from('xl/workbook.xml');
  const datos = Buffer.from('<x/>');
  const local = Buffer.alloc(30);
  local.writeUInt32LE(0x04034b50, 0);
  local.writeUInt16LE(20, 4);
  local.writeUInt16LE(0, 8);
  local.writeUInt32LE(datos.length, 18);
  local.writeUInt32LE(tamanoDescomprimido, 22);
  local.writeUInt16LE(nombre.length, 26);
  const central = Buffer.alloc(46);
  central.writeUInt32LE(0x02014b50, 0);
  central.writeUInt16LE(20, 4);
  central.writeUInt16LE(20, 6);
  central.writeUInt32LE(datos.length, 20);
  central.writeUInt32LE(tamanoDescomprimido, 24);
  central.writeUInt16LE(nombre.length, 28);
  central.writeUInt32LE(0, 42);
  const inicioDirectorio = 30 + nombre.length + datos.length;
  const cierre = Buffer.alloc(22);
  cierre.writeUInt32LE(0x06054b50, 0);
  cierre.writeUInt16LE(1, 8);
  cierre.writeUInt16LE(1, 10);
  cierre.writeUInt32LE(46 + nombre.length, 12);
  cierre.writeUInt32LE(inicioDirectorio, 16);
  return Buffer.concat([local, nombre, datos, central, nombre, cierre]);
}

describe('servicio de referencias', () => {
  test('envía una referencia manual con contexto histórico y responsable de la sesión', async () => {
    const { service, repository, state } = CrearMontaje();
    const result = await service.EnviarReferencia(AccesoDePrueba('dev-establecimiento-unico'), SolicitudDePrueba());
    expect(result.status).toBe('PENDIENTE_REVISION');
    expect(result.sentAt).toBe('2026-11-06T18:04:00Z');
    expect(result.responsible).toBe('dev-establecimiento-unico');
    expect(state.inserts).toHaveLength(1);
    const saved = state.inserts[0];
    expect(saved.responsible).toBe('dev-establecimiento-unico');
    expect(saved.context.establishmentId).toBe(1100102);
    expect(saved.context.ageYears).toBe(6);
    expect(saved.context.RelacionEncargado).toBe('MADRE');
    expect(saved.context.servicesText).toBe('Leche extramuros');
    expect(saved.referenceDate).toBe('2026-11-06');
    expect(saved.previousActions).toBe('acciones previas');
    expect(saved.previousResults).toBe('resultados previos');
    expect(saved.complementaryInformation).toBe('información complementaria');
    expect(saved.origin.code).toBe('OBSERVACION');
    expect(saved.motives.map((item) => item.code)).toEqual([
      'CONDICION_MALNUTRICION',
      'OTRA_CONDICION_SALUD'
    ]);
    expect(saved.motives.map((item) => item.specification)).toEqual([
      'detalle de crecimiento',
      'detalle de salud'
    ]);
    expect(saved.captureOrigin).toBe('MANUAL');
    expect(repository.InsertarEnviada).toHaveBeenCalledTimes(1);
  });

  test('rechaza un responsable distinto y no inserta', async () => {
    const { service, repository } = CrearMontaje();
    await expect(service.EnviarReferencia(AccesoDePrueba('dev-establecimiento-unico'), SolicitudDePrueba({
      responsibleProvided: true,
      responsible: 'otra-persona'
    }))).rejects.toThrow(/no puede sustituirse/);
    expect(repository.InsertarEnviada).not.toHaveBeenCalled();
  });

  test('bloquea un caso activo sin revelar el expediente y permite casos no activos', async () => {
    const blocked = CrearMontaje({ activeCase: true });
    await expect(blocked.service.EnviarReferencia(AccesoDePrueba('dev-establecimiento-unico'), SolicitudDePrueba()))
      .rejects.toThrow(new ErrorConflicto(ACTIVE_CASE_MESSAGE));
    expect(blocked.repository.InsertarEnviada).not.toHaveBeenCalled();
    expect(ACTIVE_CASE_MESSAGE).not.toMatch(/caso_id|prioridad|establecimiento/i);

    const closed = CrearMontaje({ activeCase: false });
    await expect(closed.service.EnviarReferencia(AccesoDePrueba('dev-establecimiento-unico'), SolicitudDePrueba())).resolves.toMatchObject({
      submitted: true
    });
  });

  test('acepta los orígenes de familia y de referencia externa', async () => {
    for (const originCode of ['INFORMACION_FAMILIA_U_OTROS', 'REFERENCIA_EXTERNA']) {
      const harness = CrearMontaje();
      await harness.service.EnviarReferencia(AccesoDePrueba('dev-establecimiento-unico'), SolicitudDePrueba({ originCode }));
      expect(harness.state.inserts[0].origin.code).toBe(originCode);
    }
  });

  test('una persona fuera del ámbito no se referencia', async () => {
    const { service, repository } = CrearMontaje();
    await expect(service.EnviarReferencia(AccesoDePrueba('dev-establecimiento-unico'), SolicitudDePrueba({
      personId: 'SYN-1190108-01'
    }))).rejects.toBeInstanceOf(ErrorNoEncontrado);
    expect(repository.InsertarEnviada).not.toHaveBeenCalled();
  });

  test('un consecutivo de otro establecimiento no se envía', async () => {
    const { service, repository } = CrearMontaje();
    await expect(service.EnviarReferencia(
      AccesoDePrueba('dev-establecimiento-unico'),
      SolicitudDePrueba({ consecutive: 'DNCC-DRBR-OL504-6080404-REF-015-2026' })
    )).rejects.toThrow(/no corresponde al establecimiento/);
    expect(repository.InsertarEnviada).not.toHaveBeenCalled();
  });

  test('un consecutivo mal formado no se envía', async () => {
    const { service, repository } = CrearMontaje();
    await expect(service.EnviarReferencia(
      AccesoDePrueba('dev-establecimiento-unico'),
      SolicitudDePrueba({ consecutive: 'REF-15' })
    )).rejects.toThrow(/patrón/);
    expect(repository.InsertarEnviada).not.toHaveBeenCalled();
  });

  test('conserva la posible referencia y no reintenta si ya no está pendiente', async () => {
    const creado = CrearMontaje();
    await creado.service.EnviarReferencia(
      AccesoDePrueba('dev-establecimiento-unico'),
      SolicitudDePrueba({ posibleId: 9 })
    );
    expect(creado.state.inserts[0].posibleId).toBe(9);

    const ocupada = CrearMontaje();
    const error = new Error('posible');
    error.code = 'POSIBLE_NO_DISPONIBLE';
    ocupada.repository.InsertarEnviada.mockRejectedValue(error);
    await expect(ocupada.service.EnviarReferencia(
      AccesoDePrueba('dev-establecimiento-unico'),
      SolicitudDePrueba({ posibleId: 9 })
    )).rejects.toThrow(/ya no está pendiente/);
    expect(ocupada.repository.InsertarEnviada).toHaveBeenCalledTimes(1);
  });

  test('reintenta un interbloqueo y no reintenta un consecutivo duplicado', async () => {
    const deadlock = CrearMontaje({ failTimes: 1 });
    await expect(deadlock.service.EnviarReferencia(AccesoDePrueba('dev-establecimiento-unico'), SolicitudDePrueba())).resolves.toMatchObject({
      referenceId: 77
    });
    expect(deadlock.repository.InsertarEnviada).toHaveBeenCalledTimes(2);

    const duplicate = CrearMontaje({ duplicateOnInsert: true });
    await expect(duplicate.service.EnviarReferencia(AccesoDePrueba('dev-establecimiento-unico'), SolicitudDePrueba()))
      .rejects.toThrow(/ya está registrado/);
    expect(duplicate.repository.InsertarEnviada).toHaveBeenCalledTimes(1);
  });

  test('un borrador de otra persona no se envía ni se reintenta', async () => {
    const harness = CrearMontaje();
    const mismatch = new Error('borrador');
    mismatch.code = 'DRAFT_MISMATCH';
    harness.repository.InsertarEnviada.mockRejectedValue(mismatch);
    await expect(harness.service.EnviarReferencia(AccesoDePrueba('dev-establecimiento-unico'), SolicitudDePrueba()))
      .rejects.toThrow(/no corresponde a la persona/);
    expect(harness.repository.InsertarEnviada).toHaveBeenCalledTimes(1);
  });

  test('el envío solo elimina el borrador de la persona referida', async () => {
    let draftSql = '';
    const client = {
      query: async () => [],
      EnTransaccion: async (work) => work({
        query: async (sqlText) => {
          if (sqlText.includes('THROW 52112')) {
            draftSql = sqlText;
          }
          if (sqlText.includes('INSERT INTO dbo.ref_referencia')) {
            return [{ referencia_id: 1, enviada_en: '2026-11-06 18:00:00' }];
          }
          return [];
        }
      })
    };
    const repository = CrearRepositorioReferencias(client);
    await repository.InsertarEnviada({
      personId: 'SYN-1100102-09',
      referenceDate: '2026-11-06',
      attentionRoute: { itemId: 1 },
      origin: { itemId: 4 },
      responsible: 'dev-establecimiento-unico',
      previousActions: null,
      previousResults: null,
      complementaryInformation: null,
      captureOrigin: 'MANUAL',
      templateVersion: null,
      consecutive: 'DNCC-DRCS-OL101-1100102-REF-015-2026',
      draftId: 8,
      auditRole: 'ESTABLECIMIENTO',
      TextoDeAmbito: 'E:1100102|OL:101|R:1|ID:SINTETICA',
      context: {
        establishmentId: 1100102,
        localOfficeId: 101,
        regionId: 1,
        guardianName: null,
        RelacionEncargado: null,
        contact: null,
        address: null,
        servicesText: null,
        regionName: null,
        localOfficeName: null,
        establishmentName: null,
        ageYears: 6,
        birthDate: '2020-01-15'
      },
      motives: [{ itemId: 7, specification: null }]
    });
    expect(draftSql).toContain('clave_negocio = @personId');
    expect(draftSql).toContain('THROW 52112');
    expect(draftSql).not.toContain('OR (@personId IS NOT NULL');
  });

  test('una posible referencia no disponible no queda confirmada', async () => {
    const client = {
      query: async () => [],
      EnTransaccion: async () => {
        const error = new Error('POSIBLE');
        error.sqlNumber = 52113;
        throw error;
      }
    };
    const repository = CrearRepositorioReferencias(client);
    await expect(repository.InsertarEnviada({ consecutive: 'DNCC-DRCS-OL101-1100102-REF-015-2026' }))
      .rejects.toMatchObject({ code: 'POSIBLE_NO_DISPONIBLE' });
  });

  test('la validación no envía y un borrador no recibe estado ni comprobante', async () => {
    const { service, repository } = CrearMontaje();
    const preview = await service.ValidarReferencia(AccesoDePrueba('dev-establecimiento-unico'), SolicitudDePrueba());
    expect(preview.submitted).toBe(false);
    expect(preview.consecutiveReserved).toBe(false);
    expect(preview.review.responsible.editable).toBe(false);
    expect(preview.review.responsible.principalId).toBe('dev-establecimiento-unico');
    expect(preview.review.person).toMatchObject({
      personId: 'SYN-1100102-09',
      fullName: 'Ana Solis Rojas',
      birthDate: '2020-01-15',
      ageYears: 6,
      sex: 'Femenino'
    });
    expect(preview.review.territory).toEqual({
      region: { id: 1, name: 'Central Sur' },
      localOffice: { id: 101, name: 'Hatillo' },
      establishment: { id: 1100102, name: 'Establecimiento de prueba' }
    });
    expect(preview.review.services).toBe('Leche extramuros');
    expect(preview.review.referenceDate).toBe('2026-11-06');
    expect(preview.review.previousResults).toBe('resultados previos');
    expect(preview.review.complementaryInformation).toBe('información complementaria');
    expect(preview.stages.map((stage) => stage.code)).toEqual([
      'PERSON',
      'REFERENCE_DATA',
      'MOTIVES',
      'NARRATIVE',
      'CONSECUTIVE',
      'REVIEW'
    ]);
    expect(preview.stages.every((stage) => stage.complete)).toBe(true);
    expect(repository.InsertarEnviada).not.toHaveBeenCalled();

    const draft = await service.GuardarBorrador(AccesoDePrueba('dev-establecimiento-unico'), {
      draftId: null,
      personId: 'SYN-1100102-09',
      content: { consecutive: 'DNCC-DRCS-OL101-1100102-REF-015-2026', responsible: 'intruso', estado: 'PENDIENTE_REVISION' }
    });
    expect(draft.submitted).toBe(false);
    expect(draft.status).toBeNull();
    expect(draft.sentAt).toBeNull();
    expect(draft.content.responsible).toBeUndefined();
    expect(draft.content.estado).toBeUndefined();
  });

  test('la plantilla precarga y el envío reutiliza la misma confirmación', async () => {
    const workbook = await GenerarLibroPlantilla();
    const ExcelJS = require('exceljs');
    const book = new ExcelJS.Workbook();
    await book.xlsx.load(workbook);
    const sheet = book.getWorksheet('Referencia');
    const row = sheet.getRow(2);
    row.getCell(2).value = 'SYN-1100102-09';
    row.getCell(3).value = '2026-11-06';
    row.getCell(4).value = 'NO_INMEDIATA';
    row.getCell(5).value = 'VIGILANCIA_TAMIZAJE';
    row.getCell(6).value = 'DNCC-DRCS-OL101-1100102-REF-016-2026';
    row.getCell(7).value = 'CONDICION_MALNUTRICION|EDIN_II_RIESGO_RETRASO_ROJO';
    row.getCell(8).value = 'CONDICION_MALNUTRICION=texto||EDIN_II_RIESGO_RETRASO_ROJO=otro';
    row.getCell(9).value = 'acciones';
    row.getCell(10).value = 'resultados';
    row.getCell(11).value = 'complemento';
    row.getCell(12).value = 'NINGUNO_IDENTIFICADO';
    row.getCell(13).value = 'SE_DESCONOCE';
    row.getCell(14).value = 'NINGUNO_IDENTIFICADO';
    row.getCell(15).value = 'OBESIDAD|BAJA_TALLA';
    const filled = Buffer.from(await book.xlsx.writeBuffer());
    const { service, repository } = CrearMontaje();
    const preload = await service.PrecargarPlantilla(AccesoDePrueba('dev-establecimiento-unico'), filled);
    expect(preload.submitted).toBe(false);
    expect(preload.consecutiveReserved).toBe(false);
    expect(preload.referral.captureOrigin).toBe('PLANTILLA');
    expect(preload.referral.responsible).toBeUndefined();
    expect(repository.InsertarEnviada).not.toHaveBeenCalled();

    const corrected = {
      ...preload.referral,
      previousActions: 'acciones corregidas',
      originCode: 'REFERENCIA_EXTERNA',
      responsibleProvided: false,
      responsible: null,
      draftId: null
    };
    const submitted = await service.EnviarReferencia(AccesoDePrueba('dev-establecimiento-unico'), corrected);
    expect(submitted.status).toBe('PENDIENTE_REVISION');
    expect(repository.InsertarEnviada).toHaveBeenCalledTimes(1);
    expect(repository.InsertarEnviada.mock.calls[0][0].captureOrigin).toBe('PLANTILLA');
    expect(repository.InsertarEnviada.mock.calls[0][0].previousActions).toBe('acciones corregidas');
    expect(repository.InsertarEnviada.mock.calls[0][0].origin.code).toBe('REFERENCIA_EXTERNA');

    const file = await service.DescargarPlantilla(AccesoDePrueba('dev-establecimiento-unico'));
    expect(file.contentType).toContain('spreadsheetml.sheet');
    expect(file.fileName).toBe('referencia-plantilla.xlsx');
    const downloaded = await LeerLibroPlantilla(file.body);
    expect(downloaded.templateVersion).toBe('SIA-REF-PLANTILLA-3');
    expect(downloaded.referral.riskContext).toEqual({
      INDIVIDUAL: null,
      HOGAR_FAMILIAR: null,
      COMUNITARIO: null
    });
    expect(preload.issues).toEqual([]);
    expect(repository.InsertarEnviada.mock.calls[0][0].riskContext).toEqual({
      INDIVIDUAL: 'NINGUNO_IDENTIFICADO',
      HOGAR_FAMILIAR: 'SE_DESCONOCE',
      COMUNITARIO: 'NINGUNO_IDENTIFICADO'
    });
    expect(downloaded.referral.personId).toBe('');

    const blocked = CrearMontaje({ activeCase: true });
    const rejected = await blocked.service.PrecargarPlantilla(AccesoDePrueba('dev-establecimiento-unico'), filled);
    expect(rejected.submitted).toBe(false);
    expect(rejected.consecutiveReserved).toBe(false);
    expect(rejected.issues[0].message).toBe(ACTIVE_CASE_MESSAGE);
    expect(blocked.repository.InsertarEnviada).not.toHaveBeenCalled();
  });

  test('rechaza plantilla dañada, versión ajena, fórmula y tamaño', async () => {
    await expect(LeerLibroPlantilla(Buffer.from('no-es-xlsx'))).rejects.toThrow(ErrorValidacion);
    await expect(LeerLibroPlantilla(Buffer.concat([
      Buffer.from('PK'),
      Buffer.from('esto-no-es-un-libro-de-excel')
    ]))).rejects.toThrow(/no pudo leerse|contenido activo|no es un libro/);

    const workbook = await GenerarLibroPlantilla();
    const ExcelJS = require('exceljs');
    const book = new ExcelJS.Workbook();
    await book.xlsx.load(workbook);
    book.getWorksheet('Referencia').getRow(2).getCell(1).value = 'OTRA-VERSION';
    const other = Buffer.from(await book.xlsx.writeBuffer());
    await expect(LeerLibroPlantilla(other)).rejects.toThrow(/versión/);

    const formulaBook = new ExcelJS.Workbook();
    await formulaBook.xlsx.load(workbook);
    formulaBook.getWorksheet('Referencia').getRow(2).getCell(6).value = { formula: '1+1', result: 2 };
    const withFormula = Buffer.from(await formulaBook.xlsx.writeBuffer());
    await expect(LeerLibroPlantilla(withFormula)).rejects.toThrow(/fórmulas/);

    const huge = Buffer.alloc(1024 * 1024 + 1, 1);
    await expect(LeerLibroPlantilla(huge)).rejects.toThrow(/tamaño/);
    const active = Buffer.concat([workbook, Buffer.from('vbaProject')]);
    await expect(LeerLibroPlantilla(active)).rejects.toThrow(/contenido activo/);
    const activeX = Buffer.concat([workbook, Buffer.from('xl/activeX')]);
    await expect(LeerLibroPlantilla(activeX)).rejects.toThrow(/contenido activo/);

    const linked = new ExcelJS.Workbook();
    await linked.xlsx.load(workbook);
    const linkedCell = linked.getWorksheet('Referencia').getRow(2).getCell(6);
    linkedCell.value = {
      text: 'DNCC-DRCS-OL101-1100102-REF-016-2026',
      hyperlink: 'https://example.invalid/referencia'
    };
    const withLink = Buffer.from(await linked.xlsx.writeBuffer());
    await expect(LeerLibroPlantilla(withLink)).rejects.toThrow(/enlaces/);

    const orphan = new ExcelJS.Workbook();
    await orphan.xlsx.load(workbook);
    const orphanRow = orphan.getWorksheet('Referencia').getRow(2);
    orphanRow.getCell(2).value = 'SYN-1100102-09';
    orphanRow.getCell(7).value = 'CONDICION_MALNUTRICION';
    orphanRow.getCell(8).value = 'EDIN_II_RIESGO_RETRASO_ROJO=no seleccionada';
    const orphanFile = Buffer.from(await orphan.xlsx.writeBuffer());
    await expect(LeerLibroPlantilla(orphanFile)).rejects.toThrow(/no está seleccionado/);
  });

  test('rechaza hojas ajenas, fórmulas fuera de la fila y un ZIP inflado', async () => {
    const ExcelJS = require('exceljs');
    const libro = new ExcelJS.Workbook();
    await libro.xlsx.load(await GenerarLibroPlantilla());
    libro.addWorksheet('Oculta').getCell('A1').value = 'dato ajeno';
    const conHoja = Buffer.from(await libro.xlsx.writeBuffer());
    await expect(LeerLibroPlantilla(conHoja)).rejects.toThrow(/hojas que no pertenecen/);

    const instrucciones = new ExcelJS.Workbook();
    await instrucciones.xlsx.load(await GenerarLibroPlantilla());
    instrucciones.getWorksheet('Instrucciones').getCell('A1').value = { formula: '1+1', result: 2 };
    const conFormula = Buffer.from(await instrucciones.xlsx.writeBuffer());
    await expect(LeerLibroPlantilla(conFormula)).rejects.toThrow(/fórmulas/);

    const enlace = new ExcelJS.Workbook();
    await enlace.xlsx.load(await GenerarLibroPlantilla());
    enlace.getWorksheet('Instrucciones').getCell('B1').value = {
      text: 'ayuda',
      hyperlink: 'https://example.invalid/ayuda'
    };
    const conEnlace = Buffer.from(await enlace.xlsx.writeBuffer());
    await expect(LeerLibroPlantilla(conEnlace)).rejects.toThrow(/enlaces/);

    const inflado = CrearZipConTamanoDeclarado(8 * 1024 * 1024);
    await expect(LeerLibroPlantilla(inflado)).rejects.toThrow(/descomprimirse/);
  });

  test.each([
    ['A4', /una referencia por archivo/],
    ['R1', /columnas que no pertenecen/],
    ['R2', /columnas que no pertenecen/]
  ])('la plantilla rechaza contenido fuera de la estructura en %s', async (celda, mensaje) => {
    const ExcelJS = require('exceljs');
    const libro = new ExcelJS.Workbook();
    await libro.xlsx.load(await GenerarLibroPlantilla());
    libro.getWorksheet('Referencia').getCell(celda).value = 'Dato sintético';
    const archivo = Buffer.from(await libro.xlsx.writeBuffer());
    await expect(LeerLibroPlantilla(archivo)).rejects.toThrow(mensaje);
  });

  test('lista por ámbito y niega el detalle ajeno sin confirmar existencia', async () => {
    const header = {
      referencia_id: 15,
      consecutivo: 'DNCC-DRCS-OL101-1100102-REF-001-2026',
      per_id_persona: 'SYN-1100102-09',
      estado: 'PENDIENTE_REVISION',
      fecha_referencia: '2026-02-01',
      enviada_en: '2026-02-01 08:00:00',
      responsable_usuario: 'dev-establecimiento-unico',
      enviada_por: 'dev-establecimiento-unico',
      acciones_previas: 'acciones guardadas',
      resultados_previos: 'resultados guardados',
      informacion_complementaria: 'nota guardada',
      origen_captura: 'MANUAL',
      plantilla_version: null,
      establecimiento_id: 1100102,
      oficina_local_id: 101,
      region_id: 1,
      via_codigo: 'URGENCIA',
      via_etiqueta: 'Urgencia',
      origen_codigo: 'OBSERVACION',
      origen_etiqueta: 'Observación',
      encargado_nombre: 'Luis Solis',
      relacion_encargado: 'MADRE',
      contacto: '22220000',
      direccion: 'Dirección histórica',
      servicios_texto: 'Cuido diario',
      region_nombre: 'Región histórica',
      oficina_local_nombre: 'Oficina histórica',
      establecimiento_nombre: 'Establecimiento histórico',
      edad_anios: 6,
      fecha_nacimiento_informada: '2020-01-15'
    };
    const { service, repository, adapter } = CrearMontaje({
      header,
      motives: [{ codigo: 'CONDICION_MALNUTRICION', etiqueta: 'Condición de malnutrición', especificacion: 'detalle' }],
      page: {
        total: 1,
        items: [{
          referencia_id: 15,
          consecutivo: header.consecutivo,
          per_id_persona: header.per_id_persona,
          estado: header.estado,
          responsable_usuario: header.responsable_usuario,
          enviada_en: header.enviada_en,
          establecimiento_id: 1100102,
          establecimiento_nombre: 'Establecimiento histórico',
          via_codigo: 'URGENCIA',
          via_etiqueta: 'Urgencia'
        }]
      }
    });
    const page = await service.ListarReferencias(AccesoDePrueba('dev-establecimiento-unico'), {
      page: 1,
      pageSize: 20,
      name: null,
      identification: null,
      consecutive: null,
      status: 'PENDIENTE_REVISION',
      attentionRoute: 'URGENCIA',
      origin: null,
      category: null,
      motiveCodes: [],
      categoryHasNoConfirmedCodes: false,
      establishmentId: null
    });
    expect(page.result.total).toBe(1);
    expect(page.result.items[0].establishment.name).toBe('Establecimiento histórico');
    expect(repository.ListarReferencias.mock.calls[0][0].scope.establishmentIds).toEqual([1100102]);

    await service.ListarReferencias(AccesoDePrueba('dev-establecimiento-unico'), {
      page: 3,
      pageSize: 20,
      offset: 40,
      name: 'Ana',
      identification: 'SYN-1100102-09',
      consecutive: 'REF-001',
      status: 'PENDIENTE_REVISION',
      attentionRoute: 'URGENCIA',
      origin: 'OBSERVACION',
      category: 'CRECIMIENTO',
      motiveCodes: ['CONDICION_MALNUTRICION', 'MALNUTRICION_NECESIDADES_ESPECIALES'],
      categoryHasNoConfirmedCodes: false,
      establishmentId: null
    });
    expect(adapter.BuscarPersonas).toHaveBeenCalledWith(expect.objectContaining({ mode: 'name', text: 'Ana' }));
    expect(repository.ListarReferencias.mock.calls[1][0]).toMatchObject({
      offset: 40,
      pageSize: 20,
      identification: 'SYN-1100102-09',
      consecutive: 'REF-001',
      status: 'PENDIENTE_REVISION',
      attentionRoute: 'URGENCIA',
      origin: 'OBSERVACION',
      motiveCodes: ['CONDICION_MALNUTRICION', 'MALNUTRICION_NECESIDADES_ESPECIALES'],
      personIds: ['SYN-1100102-09']
    });

    const detail = await service.ObtenerReferencia(AccesoDePrueba('dev-establecimiento-unico'), 15);
    expect(detail.historicalContext.regionName).toBe('Región histórica');
    expect(detail.historicalContext.ageYears).toBe(6);
    expect(detail.referenceDate).toBe('2026-02-01');
    expect(detail.attentionRoute.code).toBe('URGENCIA');
    expect(detail.origin.code).toBe('OBSERVACION');
    expect(detail.previousActions).toBe('acciones guardadas');
    expect(detail.previousResults).toBe('resultados guardados');
    expect(detail.complementaryInformation).toBe('nota guardada');
    expect(detail.motives[0].specification).toBe('detalle');
    expect(detail.responsible).toBe('dev-establecimiento-unico');
    expect(detail.sentBy).toBe('dev-establecimiento-unico');
    expect(detail.riskContext).toBeNull();

    repository.BuscarReferencia.mockResolvedValueOnce(null);
    await expect(service.ObtenerReferencia(AccesoDePrueba('dev-oficina-perez-zeledon'), 15)).rejects.toThrow('El recurso solicitado no existe.');
    expect(repository.BuscarReferencia.mock.calls.at(-1)[1]).toMatchObject({
      accessLevel: 'OFICINA_LOCAL',
      localOfficeId: 501,
      regionId: 5
    });
    expect(adapter.BuscarPersonaEnAmbito).toHaveBeenCalled();
  });

  test('imprime sin cambiar el comprobante de envío', async () => {
    const header = {
      referencia_id: 15,
      consecutivo: 'DNCC-DRCS-OL101-1100102-REF-001-2026',
      per_id_persona: 'SYN-1100102-09',
      estado: 'PENDIENTE_REVISION',
      fecha_referencia: '2026-02-01',
      enviada_en: '2026-02-01 08:00:00',
      responsable_usuario: 'dev-establecimiento-unico',
      enviada_por: 'dev-establecimiento-unico',
      acciones_previas: 'acciones guardadas',
      resultados_previos: 'resultados guardados',
      informacion_complementaria: 'nota guardada',
      origen_captura: 'MANUAL',
      plantilla_version: null,
      establecimiento_id: 1100102,
      oficina_local_id: 101,
      region_id: 1,
      via_codigo: 'URGENCIA',
      via_etiqueta: 'Urgencia',
      origen_codigo: 'OBSERVACION',
      origen_etiqueta: 'Observación',
      encargado_nombre: null,
      relacion_encargado: null,
      contacto: null,
      direccion: null,
      servicios_texto: null,
      region_nombre: 'Región histórica',
      oficina_local_nombre: 'Oficina histórica',
      establecimiento_nombre: 'Establecimiento histórico',
      edad_anios: 6,
      fecha_nacimiento_informada: '2020-01-15'
    };
    const { service, repository } = CrearMontaje({
      header,
      motives: [{ codigo: 'OTRA_CONDICION_SALUD', etiqueta: 'Otra condición de salud', especificacion: 'detalle de salud' }]
    });
    const document = await service.ImprimirReferencia(AccesoDePrueba('dev-establecimiento-unico'), 15);
    expect(document.generatedAt).toBe('2026-11-06T19:10:00Z');
    expect(document.sentAt).toBe('2026-02-01T08:00:00Z');
    expect(document.body).toContain('Región histórica');
    expect(document.body).toContain('Oficina histórica');
    expect(document.body).toContain('Establecimiento histórico');
    expect(document.body).toContain('SYN-1100102-09');
    expect(document.body).toContain('Ana Solis Rojas');
    expect(document.body).toContain('Femenino');
    expect(document.body).toContain('2020-01-15');
    expect(document.body).toContain('Urgencia');
    expect(document.body).toContain('Observación');
    expect(document.body).toContain('Otra condición de salud');
    expect(document.body).toContain('detalle de salud');
    expect(document.body).toContain('acciones guardadas');
    expect(document.body).toContain('resultados guardados');
    expect(document.body).toContain('nota guardada');
    expect(document.body).toContain('2026-02-01T08:00:00Z');
    expect(document.body).toContain('2026-11-06T19:10:00Z');
    expect(repository.RegistrarImpresion).toHaveBeenCalledTimes(1);
    expect(repository.InsertarEnviada).not.toHaveBeenCalled();
  });

  test('un rol sin capacidad no consulta ni crea', async () => {
    const { service, repository } = CrearMontaje();
    await expect(service.ListarReferencias(AccesoDePrueba('dev-region-central-sur'), {
      page: 1,
      pageSize: 20,
      categoryHasNoConfirmedCodes: false
    })).rejects.toThrow(/no está permitida/);
    await expect(service.EnviarReferencia(AccesoDePrueba('dev-sin-capacidades'), SolicitudDePrueba())).rejects.toThrow(/no está permitida/);
    expect(repository.ListarReferencias).not.toHaveBeenCalled();
    expect(repository.InsertarEnviada).not.toHaveBeenCalled();
  });

  test('la categoría sin ítems confirmados no abre el ámbito', async () => {
    const { service, repository } = CrearMontaje();
    const page = await service.ListarReferencias(AccesoDePrueba('dev-oficina-hatillo'), {
      page: 1,
      pageSize: 20,
      name: null,
      identification: null,
      consecutive: null,
      status: null,
      attentionRoute: null,
      origin: null,
      category: 'FACTORES_RIESGO',
      motiveCodes: [],
      categoryHasNoConfirmedCodes: true,
      establishmentId: null
    });
    expect(page.result.total).toBe(0);
    expect(repository.ListarReferencias).not.toHaveBeenCalled();
  });

  test('publica crecimiento, desarrollo y salud, y deja factores de riesgo sin ítems', async () => {
    const { service } = CrearMontaje();
    const catalogs = await service.ListarCatalogos(AccesoDePrueba('dev-establecimiento-unico'));
    expect(catalogs.motives.filter((item) => item.category === 'DESARROLLO').map((item) => item.code)).toEqual([
      'EDIN_II_RIESGO_RETRASO_ROJO',
      'EVADE_RIESGO_REZAGO_0_1'
    ]);
    expect(catalogs.motives.filter((item) => item.category === 'SALUD').map((item) => item.code)).toEqual([
      'OTRA_CONDICION_SALUD'
    ]);
    expect(catalogs.origins.map((item) => item.code)).toEqual(expect.arrayContaining([
      'INFORMACION_FAMILIA_U_OTROS',
      'REFERENCIA_EXTERNA'
    ]));
    expect(catalogs.riskFactors).toMatchObject({ status: 'NEEDS_VALIDATION', items: [] });
  });
});

function CabeceraDeDetalle(overrides = {}) {
  return {
    referencia_id: 31,
    consecutivo: 'DNCC-DRCS-OL101-1100102-REF-031-2026',
    per_id_persona: 'SYN-1100102-09',
    estado: 'PENDIENTE_REVISION',
    fecha_referencia: '2026-12-16',
    enviada_en: '2026-12-16 15:00:00',
    responsable_usuario: 'dev-establecimiento-unico',
    enviada_por: 'dev-establecimiento-unico',
    acciones_previas: null,
    resultados_previos: null,
    informacion_complementaria: null,
    origen_captura: 'MANUAL',
    plantilla_version: null,
    establecimiento_id: 1100102,
    oficina_local_id: 101,
    region_id: 1,
    via_codigo: 'NO_INMEDIATA',
    via_etiqueta: 'No inmediata',
    origen_codigo: 'OBSERVACION',
    origen_etiqueta: 'Observación',
    encargado_nombre: null,
    relacion_encargado: null,
    contacto: null,
    direccion: null,
    servicios_texto: null,
    region_nombre: 'Región histórica',
    oficina_local_nombre: 'Oficina histórica',
    establecimiento_nombre: 'Establecimiento histórico',
    edad_anios: 6,
    fecha_nacimiento_informada: '2020-01-15',
    ...overrides
  };
}

describe('CP-02: documentación obligatoria del contexto de riesgo', () => {
  const acceso = () => AccesoDePrueba('dev-establecimiento-unico');

  test('acepta las tres categorías revisadas sin factores y no crea motivos de riesgo', async () => {
    const { service, state } = CrearMontaje({ withRiskMotives: true });
    await service.EnviarReferencia(acceso(), SolicitudDePrueba());
    const saved = state.inserts[0];
    expect(saved.riskContext).toEqual({
      INDIVIDUAL: 'NINGUNO_IDENTIFICADO',
      HOGAR_FAMILIAR: 'SE_DESCONOCE',
      COMUNITARIO: 'NO_APLICA'
    });
    expect(saved.motives.map((item) => item.code)).toEqual([
      'CONDICION_MALNUTRICION',
      'OTRA_CONDICION_SALUD'
    ]);
    expect(saved.motives.some((item) => item.category === 'FACTORES_RIESGO')).toBe(false);
  });

  test('conserva la descripción de una categoría con factores identificados', async () => {
    const { service, state } = CrearMontaje({ withRiskMotives: true });
    const preview = await service.ValidarReferencia(acceso(), SolicitudDePrueba({
      motives: [
        { code: 'CONDICION_MALNUTRICION', specification: 'detalle de crecimiento', conditions: [{ code: 'SOBREPESO' }] },
        { code: 'FACTOR_RIESGO_HOGAR_FAMILIAR', specification: '  Hacinamiento en la vivienda  ' }
      ],
      riskContext: {
        INDIVIDUAL: 'NINGUNO_IDENTIFICADO',
        HOGAR_FAMILIAR: 'FACTORES_IDENTIFICADOS',
        COMUNITARIO: 'SE_DESCONOCE'
      }
    }));
    expect(preview.review.riskContext).toEqual([
      expect.objectContaining({ code: 'INDIVIDUAL', status: 'NINGUNO_IDENTIFICADO', factorsIdentified: false, description: null }),
      expect.objectContaining({
        code: 'HOGAR_FAMILIAR',
        status: 'FACTORES_IDENTIFICADOS',
        statusLabel: 'Se identificaron factores',
        factorsIdentified: true,
        description: 'Hacinamiento en la vivienda'
      }),
      expect.objectContaining({ code: 'COMUNITARIO', status: 'SE_DESCONOCE', statusLabel: 'Se desconoce', factorsIdentified: false })
    ]);
    await service.EnviarReferencia(acceso(), SolicitudDePrueba({
      motives: [{ code: 'FACTOR_RIESGO_HOGAR_FAMILIAR', specification: 'Hacinamiento en la vivienda' }],
      riskContext: {
        INDIVIDUAL: 'NINGUNO_IDENTIFICADO',
        HOGAR_FAMILIAR: 'FACTORES_IDENTIFICADOS',
        COMUNITARIO: 'SE_DESCONOCE'
      }
    }));
    expect(state.inserts[0].motives).toEqual([expect.objectContaining({
      code: 'FACTOR_RIESGO_HOGAR_FAMILIAR',
      category: 'FACTORES_RIESGO',
      itemId: 19,
      specification: 'Hacinamiento en la vivienda'
    })]);
    expect(state.inserts[0].riskContext.HOGAR_FAMILIAR).toBe('FACTORES_IDENTIFICADOS');
  });

  test.each([
    ['sin contexto', undefined, /Falta documentar factores de riesgo individuales, factores de riesgo del hogar o familiares, factores de riesgo comunitarios/],
    ['una categoría sin documentar', { INDIVIDUAL: 'NINGUNO_IDENTIFICADO', HOGAR_FAMILIAR: 'SE_DESCONOCE' }, /Falta documentar factores de riesgo comunitarios\./],
    ['una categoría en blanco', { INDIVIDUAL: ' ', HOGAR_FAMILIAR: 'SE_DESCONOCE', COMUNITARIO: 'NO_APLICA' }, /Falta documentar factores de riesgo individuales\./],
    ['una opción ajena', { INDIVIDUAL: 'RIESGO_ALTO', HOGAR_FAMILIAR: 'SE_DESCONOCE', COMUNITARIO: 'NO_APLICA' }, /no es una opción válida/],
    ['una categoría ajena', { INDIVIDUAL: 'NO_APLICA', HOGAR_FAMILIAR: 'SE_DESCONOCE', COMUNITARIO: 'NO_APLICA', ESCOLAR: 'NO_APLICA' }, /categoría que no corresponde/]
  ])('rechaza %s en la validación y en el envío, sin insertar', async (_caso, riskContext, mensaje) => {
    const { service, repository } = CrearMontaje({ withRiskMotives: true });
    await expect(service.ValidarReferencia(acceso(), SolicitudDePrueba({ riskContext }))).rejects.toThrow(mensaje);
    await expect(service.EnviarReferencia(acceso(), SolicitudDePrueba({ riskContext }))).rejects.toThrow(ErrorValidacion);
    expect(repository.InsertarEnviada).not.toHaveBeenCalled();
  });

  test('exige la descripción cuando se identificaron factores', async () => {
    const { service, repository } = CrearMontaje({ withRiskMotives: true });
    const riskContext = { INDIVIDUAL: 'FACTORES_IDENTIFICADOS', HOGAR_FAMILIAR: 'SE_DESCONOCE', COMUNITARIO: 'NO_APLICA' };
    await expect(service.EnviarReferencia(acceso(), SolicitudDePrueba({ riskContext })))
      .rejects.toThrow('Describa los factores de riesgo individuales identificados.');
    await expect(service.EnviarReferencia(acceso(), SolicitudDePrueba({
      riskContext,
      motives: [{ code: 'FACTOR_RIESGO_INDIVIDUAL', specification: '   ' }]
    }))).rejects.toThrow('Describa los factores de riesgo individuales identificados.');
    expect(repository.InsertarEnviada).not.toHaveBeenCalled();
  });

  test('no registra como motivo una categoría sin factores identificados', async () => {
    const { service, repository } = CrearMontaje({ withRiskMotives: true });
    await expect(service.EnviarReferencia(acceso(), SolicitudDePrueba({
      motives: [{ code: 'FACTOR_RIESGO_COMUNITARIO', specification: 'texto' }]
    }))).rejects.toThrow(/comunitarios se indicaron como no identificados/);
    expect(repository.InsertarEnviada).not.toHaveBeenCalled();
  });

  test('sin el motivo en el catálogo vigente no acepta factores identificados', async () => {
    const { service, repository } = CrearMontaje();
    await expect(service.EnviarReferencia(acceso(), SolicitudDePrueba({
      riskContext: { INDIVIDUAL: 'FACTORES_IDENTIFICADOS', HOGAR_FAMILIAR: 'SE_DESCONOCE', COMUNITARIO: 'NO_APLICA' }
    }))).rejects.toThrow(/catálogo vigente no permite registrar factores de riesgo individuales/);
    expect(repository.InsertarEnviada).not.toHaveBeenCalled();
  });

  test('aplica las mismas reglas a una referencia desde Oficina Local', async () => {
    const harness = CrearMontaje({ withRiskMotives: true });
    const oficina = AccesoDePrueba('dev-oficina-hatillo');
    await expect(harness.service.EnviarReferencia(oficina, SolicitudDePrueba({ riskContext: { INDIVIDUAL: 'SE_DESCONOCE' } })))
      .rejects.toThrow(/Falta documentar factores de riesgo del hogar o familiares, factores de riesgo comunitarios/);
    await harness.service.EnviarReferencia(oficina, SolicitudDePrueba());
    expect(harness.state.inserts[0].riskContext.COMUNITARIO).toBe('NO_APLICA');
    expect(harness.state.inserts[0].responsible).toBe('dev-oficina-hatillo');
  });

  test('desde una posible referencia conserva el vínculo y aplica la validación', async () => {
    const { service, state, repository } = CrearMontaje({ withRiskMotives: true });
    await expect(service.EnviarReferencia(acceso(), SolicitudDePrueba({ posibleId: 9, riskContext: null })))
      .rejects.toThrow(/Falta documentar/);
    expect(repository.InsertarEnviada).not.toHaveBeenCalled();
    await service.EnviarReferencia(acceso(), SolicitudDePrueba({ posibleId: 9 }));
    expect(state.inserts[0].posibleId).toBe(9);
  });

  test('publica la ayuda contextual y las opciones sin convertirlas en motivos', async () => {
    const { service } = CrearMontaje({ withRiskMotives: true });
    const catalogs = await service.ListarCatalogos(acceso());
    expect(catalogs.riskContext.required).toBe(true);
    expect(catalogs.riskContext.options.map((item) => item.code)).toEqual([
      'FACTORES_IDENTIFICADOS',
      'NINGUNO_IDENTIFICADO',
      'SE_DESCONOCE',
      'NO_APLICA'
    ]);
    expect(catalogs.riskContext.categories.map((item) => [item.code, item.motiveCode, item.motiveAvailable])).toEqual([
      ['INDIVIDUAL', 'FACTOR_RIESGO_INDIVIDUAL', true],
      ['HOGAR_FAMILIAR', 'FACTOR_RIESGO_HOGAR_FAMILIAR', true],
      ['COMUNITARIO', 'FACTOR_RIESGO_COMUNITARIO', true]
    ]);
    for (const category of catalogs.riskContext.categories) {
      expect(category.examples.length).toBeGreaterThan(0);
    }
    expect(catalogs.riskContext.categories[1].examples.join(' ')).toMatch(/violencia intrafamiliar/);
    expect(catalogs.riskContext.categories[2].examples.join(' ')).toMatch(/inseguridad ciudadana/);
    expect(catalogs.motives.filter((item) => item.category === 'FACTORES_RIESGO')).toHaveLength(3);
  });

  test('el detalle y el documento reflejan el contexto documentado', async () => {
    const { service } = CrearMontaje({
      header: CabeceraDeDetalle({
        riesgo_individual: 'FACTORES_IDENTIFICADOS',
        riesgo_hogar_familiar: 'NINGUNO_IDENTIFICADO',
        riesgo_comunitario: 'SE_DESCONOCE'
      }),
      motives: [{ codigo: 'FACTOR_RIESGO_INDIVIDUAL', etiqueta: 'Factor de riesgo individual', especificacion: 'Controles de salud atrasados' }]
    });
    const detail = await service.ObtenerReferencia(acceso(), 31);
    expect(detail.riskContext.map((item) => [item.code, item.statusLabel, item.description])).toEqual([
      ['INDIVIDUAL', 'Se identificaron factores', 'Controles de salud atrasados'],
      ['HOGAR_FAMILIAR', 'Ninguno identificado', null],
      ['COMUNITARIO', 'Se desconoce', null]
    ]);
    const document = await service.ImprimirReferencia(acceso(), 31);
    expect(document.body).toContain('Contexto de riesgo');
    expect(document.body).toContain('Se identificaron factores: Controles de salud atrasados');
    expect(document.body).toContain('Ninguno identificado');
    expect(document.body).toContain('Se desconoce');
  });

  test('una referencia histórica sigue consultable e imprimible sin completar el contexto', async () => {
    const { service, repository } = CrearMontaje({
      header: CabeceraDeDetalle({ riesgo_individual: null, riesgo_hogar_familiar: null, riesgo_comunitario: null }),
      motives: [{ codigo: 'FACTOR_RIESGO_COMUNITARIO', etiqueta: 'Factor de riesgo comunitario', especificacion: null }]
    });
    const detail = await service.ObtenerReferencia(acceso(), 31);
    expect(detail.riskContext).toBeNull();
    expect(detail.motives).toEqual([expect.objectContaining({ code: 'FACTOR_RIESGO_COMUNITARIO', specification: null })]);
    const document = await service.ImprimirReferencia(acceso(), 31);
    expect(document.body).not.toContain('Contexto de riesgo');
    expect(document.body).toContain('Factor de riesgo comunitario');
    expect(repository.InsertarEnviada).not.toHaveBeenCalled();
  });

  test('la plantilla vigente exige las tres columnas de contexto', async () => {
    const ExcelJS = require('exceljs');
    const book = new ExcelJS.Workbook();
    await book.xlsx.load(await GenerarLibroPlantilla());
    const sheet = book.getWorksheet('Referencia');
    expect(sheet.getRow(1).values.slice(12, 15)).toEqual([
      'contexto_riesgo_individual',
      'contexto_riesgo_hogar_familiar',
      'contexto_riesgo_comunitario'
    ]);
    const row = sheet.getRow(2);
    row.getCell(2).value = 'SYN-1100102-09';
    row.getCell(3).value = '2026-12-16';
    row.getCell(4).value = 'NO_INMEDIATA';
    row.getCell(5).value = 'OBSERVACION';
    row.getCell(6).value = 'DNCC-DRCS-OL101-1100102-REF-032-2026';
    row.getCell(7).value = 'FACTOR_RIESGO_COMUNITARIO';
    row.getCell(8).value = 'FACTOR_RIESGO_COMUNITARIO=Inseguridad en la comunidad';
    row.getCell(12).value = 'NINGUNO_IDENTIFICADO';
    row.getCell(14).value = 'FACTORES_IDENTIFICADOS';
    const file = Buffer.from(await book.xlsx.writeBuffer());
    const { service, repository } = CrearMontaje({ withRiskMotives: true });
    const preload = await service.PrecargarPlantilla(acceso(), file);
    expect(preload.referral.riskContext).toEqual({
      INDIVIDUAL: 'NINGUNO_IDENTIFICADO',
      HOGAR_FAMILIAR: null,
      COMUNITARIO: 'FACTORES_IDENTIFICADOS'
    });
    expect(preload.issues).toEqual([expect.objectContaining({
      message: expect.stringMatching(/Falta documentar factores de riesgo del hogar o familiares\./)
    })]);
    await service.EnviarReferencia(acceso(), {
      ...preload.referral,
      riskContext: { ...preload.referral.riskContext, HOGAR_FAMILIAR: 'SE_DESCONOCE' },
      responsibleProvided: false,
      responsible: null,
      draftId: null
    });
    const saved = repository.InsertarEnviada.mock.calls[0][0];
    expect(saved.templateVersion).toBe('SIA-REF-PLANTILLA-3');
    expect(saved.riskContext).toEqual({
      INDIVIDUAL: 'NINGUNO_IDENTIFICADO',
      HOGAR_FAMILIAR: 'SE_DESCONOCE',
      COMUNITARIO: 'FACTORES_IDENTIFICADOS'
    });
    expect(saved.motives[0].specification).toBe('Inseguridad en la comunidad');
  });

  test('una plantilla de la versión 1 se precarga sin inventar el contexto y exige completarlo', async () => {
    const ExcelJS = require('exceljs');
    const book = new ExcelJS.Workbook();
    const sheet = book.addWorksheet('Referencia');
    sheet.addRow([
      'version_plantilla', 'identificacion_persona', 'fecha_referencia', 'via_atencion', 'origen',
      'consecutivo', 'motivos', 'especificaciones', 'acciones_previas', 'resultados_previos',
      'informacion_complementaria'
    ]);
    sheet.addRow([
      'SIA-REF-PLANTILLA-1', 'SYN-1100102-09', '2026-12-16', 'NO_INMEDIATA', 'OBSERVACION',
      'DNCC-DRCS-OL101-1100102-REF-033-2026', 'CONDICION_MALNUTRICION', 'CONDICION_MALNUTRICION=texto',
      '', '', ''
    ]);
    const file = Buffer.from(await book.xlsx.writeBuffer());
    const { service, repository } = CrearMontaje({ withRiskMotives: true });
    const preload = await service.PrecargarPlantilla(acceso(), file);
    expect(preload.templateVersion).toBe('SIA-REF-PLANTILLA-1');
    expect(preload.referral.riskContext).toBeNull();
    expect(preload.issues.map((issue) => issue.code)).toEqual([
      'RISK_CONTEXT_PENDING',
      'MOTIVE_CONDITIONS_PENDING',
      'VALIDATION_ERROR'
    ]);
    expect(preload.referral.motives[0]).toEqual({ code: 'CONDICION_MALNUTRICION', specification: 'texto' });
    expect(preload.issues[0].message).toMatch(/no incluye el contexto de riesgo/);
    const base = { ...preload.referral, responsibleProvided: false, responsible: null, draftId: null };
    await expect(service.EnviarReferencia(acceso(), base)).rejects.toThrow(/Seleccione al menos una condición específica/);
    expect(repository.InsertarEnviada).not.toHaveBeenCalled();
    await expect(service.EnviarReferencia(acceso(), {
      ...base,
      motives: [{ ...base.motives[0], conditions: [{ code: 'DESNUTRICION' }] }]
    })).rejects.toThrow(/Falta documentar/);
    expect(repository.InsertarEnviada).not.toHaveBeenCalled();
    await service.EnviarReferencia(acceso(), {
      ...base,
      motives: [{ ...base.motives[0], conditions: [{ code: 'DESNUTRICION' }] }],
      riskContext: { INDIVIDUAL: 'SE_DESCONOCE', HOGAR_FAMILIAR: 'SE_DESCONOCE', COMUNITARIO: 'NINGUNO_IDENTIFICADO' }
    });
    expect(repository.InsertarEnviada.mock.calls[0][0].motives[0].specification).toBe('texto');
    expect(repository.InsertarEnviada.mock.calls[0][0].templateVersion).toBe('SIA-REF-PLANTILLA-1');
    expect(repository.InsertarEnviada.mock.calls[0][0].captureOrigin).toBe('PLANTILLA');
  });

  test('el repositorio guarda los tres estados en el contexto de la referencia', async () => {
    const contextCalls = [];
    const client = {
      query: async () => [],
      EnTransaccion: async (work) => work({
        query: async (sqlText, parameters) => {
          if (sqlText.includes('INSERT INTO dbo.ref_referencia')) {
            return [{ referencia_id: 1, enviada_en: '2026-12-16 18:00:00' }];
          }
          if (sqlText.includes('INSERT INTO dbo.ref_contexto')) {
            contextCalls.push({ sqlText, parameters });
          }
          return [];
        }
      })
    };
    const repository = CrearRepositorioReferencias(client);
    await repository.InsertarEnviada({
      personId: 'SYN-1100102-09',
      referenceDate: '2026-12-16',
      attentionRoute: { itemId: 1 },
      origin: { itemId: 4 },
      responsible: 'dev-establecimiento-unico',
      captureOrigin: 'MANUAL',
      templateVersion: null,
      consecutive: 'DNCC-DRCS-OL101-1100102-REF-034-2026',
      draftId: null,
      auditRole: 'ESTABLECIMIENTO',
      TextoDeAmbito: 'E:1100102|OL:101|R:1|ID:SINTETICA',
      context: { establishmentId: 1100102, localOfficeId: 101, regionId: 1, ageYears: 6, birthDate: '2020-01-15' },
      riskContext: { INDIVIDUAL: 'FACTORES_IDENTIFICADOS', HOGAR_FAMILIAR: 'NO_APLICA', COMUNITARIO: 'SE_DESCONOCE' },
      motives: [{ itemId: 18, specification: 'texto' }]
    });
    expect(contextCalls).toHaveLength(1);
    expect(contextCalls[0].sqlText).toContain('riesgo_individual');
    const values = Object.fromEntries(Object.entries(contextCalls[0].parameters).map(([key, value]) => [
      key,
      value && typeof value === 'object' && 'value' in value ? value.value : value
    ]));
    expect(values).toMatchObject({
      riskIndividual: 'FACTORES_IDENTIFICADOS',
      riskHousehold: 'NO_APLICA',
      riskCommunity: 'SE_DESCONOCE'
    });
  });
});

describe('CP-03 y CP-04: condiciones específicas de malnutrición y necesidades especiales', () => {
  const acceso = () => AccesoDePrueba('dev-establecimiento-unico');
  const malnutricion = (conditions, specification = null) => ({
    code: 'CONDICION_MALNUTRICION', specification, conditions
  });
  const necesidades = (conditions, specification = null) => ({
    code: 'MALNUTRICION_NECESIDADES_ESPECIALES', specification, conditions
  });

  test('el catálogo publica las opciones confirmadas solo en los dos motivos', async () => {
    const { service } = CrearMontaje();
    const catalogs = await service.ListarCatalogos(acceso());
    const byCode = Object.fromEntries(catalogs.motives.map((item) => [item.code, item]));
    expect(byCode.CONDICION_MALNUTRICION.conditions.options.map((item) => item.label)).toEqual([
      'Obesidad', 'Sobrepeso', 'Desnutrición', 'Desnutrición severa', 'Bajo peso',
      'Bajo peso severo', 'Peso alto', 'Baja talla', 'Baja talla severa'
    ]);
    expect(byCode.MALNUTRICION_NECESIDADES_ESPECIALES.conditions.options).toEqual([
      { code: 'SINDROME_DOWN', label: 'Síndrome de Down', requiresSpecification: false },
      { code: 'ACONDROPLASIA', label: 'Acondroplasia', requiresSpecification: false },
      { code: 'PARALISIS_CEREBRAL_INFANTIL', label: 'Parálisis cerebral infantil', requiresSpecification: false },
      { code: 'OTRA_NECESIDAD_ESPECIAL', label: 'Otro', requiresSpecification: true }
    ]);
    expect(byCode.EDIN_II_RIESGO_RETRASO_ROJO.conditions).toBeNull();
  });

  test('admite Obesidad y Baja talla a la vez y las guarda con código y grupo', async () => {
    const { service, state } = CrearMontaje();
    const preview = await service.ValidarReferencia(acceso(), SolicitudDePrueba({
      motives: [malnutricion([{ code: 'BAJA_TALLA' }, { code: 'OBESIDAD' }], 'observación libre')]
    }));
    expect(preview.review.motives[0].conditions).toEqual([
      { code: 'OBESIDAD', label: 'Obesidad', specification: null },
      { code: 'BAJA_TALLA', label: 'Baja talla', specification: null }
    ]);
    await service.EnviarReferencia(acceso(), SolicitudDePrueba({
      motives: [malnutricion([{ code: 'BAJA_TALLA' }, { code: 'OBESIDAD' }], 'observación libre')]
    }));
    const saved = state.inserts[0].motives[0];
    expect(saved.specification).toBe('observación libre');
    expect(saved.conditions).toEqual([
      { group: 'MALNUTRICION', code: 'OBESIDAD', label: 'Obesidad', specification: null },
      { group: 'MALNUTRICION', code: 'BAJA_TALLA', label: 'Baja talla', specification: null }
    ]);
  });

  test('admite varias necesidades especiales y «Otro» con su especificación', async () => {
    const { service, state } = CrearMontaje();
    await service.EnviarReferencia(acceso(), SolicitudDePrueba({
      motives: [necesidades([
        { code: 'OTRA_NECESIDAD_ESPECIAL', specification: '  Espina bífida  ' },
        { code: 'SINDROME_DOWN' }
      ])]
    }));
    expect(state.inserts[0].motives[0].conditions).toEqual([
      { group: 'NECESIDAD_ESPECIAL', code: 'SINDROME_DOWN', label: 'Síndrome de Down', specification: null },
      { group: 'NECESIDAD_ESPECIAL', code: 'OTRA_NECESIDAD_ESPECIAL', label: 'Otro', specification: 'Espina bífida' }
    ]);
  });

  test.each([
    ['sin condiciones', [malnutricion([])], /Seleccione al menos una condición específica de «Condición de malnutrición»/],
    ['sin la lista', [{ code: 'MALNUTRICION_NECESIDADES_ESPECIALES' }], /Seleccione al menos una condición específica/],
    ['una condición inexistente', [malnutricion([{ code: 'ANEMIA' }])], /no pertenece al catálogo de «Condición de malnutrición»/],
    ['una condición de otro motivo', [malnutricion([{ code: 'SINDROME_DOWN' }])], /no pertenece al catálogo/],
    ['una condición repetida', [malnutricion([{ code: 'OBESIDAD' }, { code: 'OBESIDAD' }])], /no pueden repetirse/],
    ['«Otro» sin especificación', [necesidades([{ code: 'OTRA_NECESIDAD_ESPECIAL', specification: '   ' }])], /Especifique la condición «Otro»/],
    ['especificación en una opción cerrada', [necesidades([{ code: 'ACONDROPLASIA', specification: 'x' }])], /no admite especificación/],
    ['condiciones en un motivo que no las admite', [
      { code: 'EDIN_II_RIESGO_RETRASO_ROJO', specification: null, conditions: [{ code: 'OBESIDAD' }] }
    ], /no admite condiciones específicas/],
    ['«Otro» demasiado largo', [necesidades([{ code: 'OTRA_NECESIDAD_ESPECIAL', specification: 'x'.repeat(201) }])], /supera la longitud/]
  ])('rechaza %s y no inserta', async (_caso, motives, mensaje) => {
    const { service, repository } = CrearMontaje();
    await expect(service.EnviarReferencia(acceso(), SolicitudDePrueba({ motives })))
      .rejects.toThrow(mensaje);
    expect(repository.InsertarEnviada).not.toHaveBeenCalled();
  });

  test('el detalle muestra las condiciones guardadas y una referencia anterior queda sin ellas', async () => {
    const header = {
      referencia_id: 21,
      consecutivo: 'DNCC-DRCS-OL101-1100102-REF-040-2026',
      per_id_persona: 'SYN-1100102-09',
      estado: 'PENDIENTE_REVISION',
      fecha_referencia: '2026-12-16',
      enviada_en: '2026-12-16 08:00:00',
      establecimiento_id: 1100102,
      oficina_local_id: 101,
      region_id: 1
    };
    const motives = [
      { codigo: 'CONDICION_MALNUTRICION', etiqueta: 'Condición de malnutrición', especificacion: 'observación' },
      { codigo: 'MALNUTRICION_NECESIDADES_ESPECIALES', etiqueta: 'Malnutrición con necesidades especiales', especificacion: null }
    ];
    const conditions = [
      { motivo_codigo: 'CONDICION_MALNUTRICION', grupo: 'MALNUTRICION', condicion_codigo: 'OBESIDAD', especificacion: null },
      { motivo_codigo: 'CONDICION_MALNUTRICION', grupo: 'MALNUTRICION', condicion_codigo: 'BAJA_TALLA', especificacion: null },
      {
        motivo_codigo: 'MALNUTRICION_NECESIDADES_ESPECIALES',
        grupo: 'NECESIDAD_ESPECIAL',
        condicion_codigo: 'OTRA_NECESIDAD_ESPECIAL',
        especificacion: 'Espina bífida'
      }
    ];
    const nueva = CrearMontaje({ header, motives, conditions });
    const detail = await nueva.service.ObtenerReferencia(acceso(), 21);
    expect(detail.motives[0].conditions.map((item) => item.label)).toEqual(['Obesidad', 'Baja talla']);
    expect(detail.motives[1].conditions).toEqual([{ code: 'OTRA_NECESIDAD_ESPECIAL', label: 'Otro', specification: 'Espina bífida' }]);
    const document = await nueva.service.ImprimirReferencia(acceso(), 21);
    expect(document.body).toContain('Condiciones: Obesidad, Baja talla<br>Observaciones: observación');
    expect(document.body).toContain('Condiciones: Otro (Espina bífida)');

    const anterior = CrearMontaje({ header, motives: [motives[0]] });
    const historical = await anterior.service.ObtenerReferencia(acceso(), 21);
    expect(historical.motives[0]).toMatchObject({ specification: 'observación', conditions: [] });
    const historicalDocument = await anterior.service.ImprimirReferencia(acceso(), 21);
    expect(historicalDocument.body).toContain('<strong>Condición de malnutrición</strong>: observación');
    expect(historicalDocument.body).not.toContain('Condiciones:');
  });

  test('el repositorio inserta una fila por condición con el motivo recién creado', async () => {
    const calls = [];
    const client = {
      query: async () => [],
      EnTransaccion: async (work) => work({
        query: async (sqlText, parameters) => {
          const plain = Object.fromEntries(Object.entries(parameters || {}).map(([key, value]) => [
            key,
            value && typeof value === 'object' && 'value' in value ? value.value : value
          ]));
          calls.push({ sqlText, plain });
          if (sqlText.includes('INSERT INTO dbo.ref_referencia')) {
            return [{ referencia_id: 1, enviada_en: '2026-12-16 18:00:00' }];
          }
          if (sqlText.includes('INSERT INTO dbo.ref_motivo (')) {
            return [{ motivo_id: 501 }];
          }
          return [];
        }
      })
    };
    await CrearRepositorioReferencias(client).InsertarEnviada({
      personId: 'SYN-1100102-09',
      referenceDate: '2026-12-16',
      attentionRoute: { itemId: 1 },
      origin: { itemId: 4 },
      responsible: 'dev-establecimiento-unico',
      captureOrigin: 'MANUAL',
      templateVersion: null,
      consecutive: 'DNCC-DRCS-OL101-1100102-REF-041-2026',
      draftId: null,
      auditRole: 'ESTABLECIMIENTO',
      TextoDeAmbito: 'E:1100102|OL:101|R:1|ID:SINTETICA',
      context: { establishmentId: 1100102, localOfficeId: 101, regionId: 1, ageYears: 6, birthDate: '2020-01-15' },
      riskContext: { INDIVIDUAL: 'NO_APLICA', HOGAR_FAMILIAR: 'NO_APLICA', COMUNITARIO: 'NO_APLICA' },
      motives: [{
        itemId: 7,
        specification: null,
        conditions: [
          { group: 'MALNUTRICION', code: 'OBESIDAD', specification: null },
          { group: 'MALNUTRICION', code: 'BAJA_TALLA', specification: null }
        ]
      }]
    });
    const inserted = calls.filter((call) => call.sqlText.includes('INSERT INTO dbo.ref_motivo_condicion'));
    expect(inserted.map((call) => call.plain)).toEqual([
      { motiveId: 501, group: 'MALNUTRICION', conditionCode: 'OBESIDAD', specification: null },
      { motiveId: 501, group: 'MALNUTRICION', conditionCode: 'BAJA_TALLA', specification: null }
    ]);
  });

  async function LibroVersion3(celdas) {
    const ExcelJS = require('exceljs');
    const book = new ExcelJS.Workbook();
    await book.xlsx.load(await GenerarLibroPlantilla());
    const row = book.getWorksheet('Referencia').getRow(2);
    const base = {
      2: 'SYN-1100102-09', 3: '2026-12-16', 4: 'NO_INMEDIATA', 5: 'OBSERVACION',
      6: 'DNCC-DRCS-OL101-1100102-REF-042-2026', 12: 'NO_APLICA', 13: 'NO_APLICA', 14: 'NO_APLICA'
    };
    for (const [columna, valor] of Object.entries({ ...base, ...celdas })) {
      row.getCell(Number(columna)).value = valor;
    }
    return Buffer.from(await book.xlsx.writeBuffer());
  }

  test('la plantilla versión 3 trae las columnas de condiciones y las precarga', async () => {
    const ExcelJS = require('exceljs');
    const book = new ExcelJS.Workbook();
    await book.xlsx.load(await GenerarLibroPlantilla());
    expect(book.getWorksheet('Referencia').getRow(1).values.slice(15, 18)).toEqual([
      'condiciones_malnutricion',
      'condiciones_necesidades_especiales',
      'otra_necesidad_especial'
    ]);
    const file = await LibroVersion3({
      7: 'CONDICION_MALNUTRICION|MALNUTRICION_NECESIDADES_ESPECIALES',
      15: 'OBESIDAD|BAJA_TALLA',
      16: 'ACONDROPLASIA|OTRA_NECESIDAD_ESPECIAL',
      17: 'Espina bífida'
    });
    const { service, repository } = CrearMontaje();
    const preload = await service.PrecargarPlantilla(acceso(), file);
    expect(preload.templateVersion).toBe('SIA-REF-PLANTILLA-3');
    expect(preload.issues).toEqual([]);
    expect(preload.referral.motives).toEqual([
      { code: 'CONDICION_MALNUTRICION', specification: null, conditions: [
        { code: 'OBESIDAD', specification: null }, { code: 'BAJA_TALLA', specification: null }
      ] },
      { code: 'MALNUTRICION_NECESIDADES_ESPECIALES', specification: null, conditions: [
        { code: 'ACONDROPLASIA', specification: null },
        { code: 'OTRA_NECESIDAD_ESPECIAL', specification: 'Espina bífida' }
      ] }
    ]);
    await service.EnviarReferencia(acceso(), {
      ...preload.referral, responsibleProvided: false, responsible: null, draftId: null
    });
    expect(repository.InsertarEnviada.mock.calls[0][0].motives[1].conditions[1].specification).toBe('Espina bífida');
  });

  test.each([
    ['condiciones sin su motivo', { 7: 'EDIN_II_RIESGO_RETRASO_ROJO', 15: 'OBESIDAD' }, /ese motivo no está en motivos/],
    ['otra necesidad sin la opción «Otro»', {
      7: 'MALNUTRICION_NECESIDADES_ESPECIALES', 16: 'SINDROME_DOWN', 17: 'texto'
    }, /otra_necesidad_especial solo se completa/]
  ])('la plantilla versión 3 rechaza %s', async (_caso, celdas, mensaje) => {
    await expect(LeerLibroPlantilla(await LibroVersion3(celdas))).rejects.toThrow(mensaje);
  });

  test('la plantilla versión 3 con un código ajeno se precarga con la observación', async () => {
    const { service } = CrearMontaje();
    const preload = await service.PrecargarPlantilla(acceso(), await LibroVersion3({
      7: 'CONDICION_MALNUTRICION', 15: 'ANEMIA'
    }));
    expect(preload.issues).toEqual([expect.objectContaining({
      code: 'VALIDATION_ERROR',
      message: expect.stringMatching(/no pertenece al catálogo/)
    })]);
  });

  test('una plantilla versión 2 se precarga sin inventar condiciones y exige seleccionarlas', async () => {
    const ExcelJS = require('exceljs');
    const book = new ExcelJS.Workbook();
    const sheet = book.addWorksheet('Referencia');
    sheet.addRow([
      'version_plantilla', 'identificacion_persona', 'fecha_referencia', 'via_atencion', 'origen',
      'consecutivo', 'motivos', 'especificaciones', 'acciones_previas', 'resultados_previos',
      'informacion_complementaria', 'contexto_riesgo_individual', 'contexto_riesgo_hogar_familiar',
      'contexto_riesgo_comunitario'
    ]);
    sheet.addRow([
      'SIA-REF-PLANTILLA-2', 'SYN-1100102-09', '2026-12-16', 'NO_INMEDIATA', 'OBSERVACION',
      'DNCC-DRCS-OL101-1100102-REF-043-2026', 'MALNUTRICION_NECESIDADES_ESPECIALES',
      'MALNUTRICION_NECESIDADES_ESPECIALES=Síndrome de Down', '', '', '',
      'NO_APLICA', 'NO_APLICA', 'NO_APLICA'
    ]);
    const { service, repository } = CrearMontaje();
    const preload = await service.PrecargarPlantilla(acceso(), Buffer.from(await book.xlsx.writeBuffer()));
    expect(preload.templateVersion).toBe('SIA-REF-PLANTILLA-2');
    expect(preload.referral.motives).toEqual([{
      code: 'MALNUTRICION_NECESIDADES_ESPECIALES', specification: 'Síndrome de Down'
    }]);
    expect(preload.issues.map((issue) => issue.code)).toEqual(['MOTIVE_CONDITIONS_PENDING', 'VALIDATION_ERROR']);
    const base = { ...preload.referral, responsibleProvided: false, responsible: null, draftId: null };
    await service.EnviarReferencia(acceso(), {
      ...base,
      motives: [{ ...base.motives[0], conditions: [{ code: 'SINDROME_DOWN' }] }]
    });
    const saved = repository.InsertarEnviada.mock.calls[0][0];
    expect(saved.templateVersion).toBe('SIA-REF-PLANTILLA-2');
    expect(saved.motives[0].specification).toBe('Síndrome de Down');
    expect(saved.motives[0].conditions.map((item) => item.code)).toEqual(['SINDROME_DOWN']);
  });
});
