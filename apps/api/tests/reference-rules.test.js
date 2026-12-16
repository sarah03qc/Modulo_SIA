'use strict';

const { ErrorValidacion } = require('../src/common/errors');
const { ConstruirConsultaReferencias } = require('../src/modules/references/reference-repository');
const {
  CanonizarConsecutivo,
  AfirmarConsecutivoDePersona,
  NormalizarMotivos,
  NormalizarContextoRiesgo,
  CodigosMotivoDeCategoria
} = require('../src/modules/references/reference-rules');
const { GenerarDocumentoReferencia } = require('../src/modules/references/reference-document');
const { LeerConsultaReferencias } = require('../src/modules/references/reference-validation');

const motives = new Map([
  ['CONDICION_MALNUTRICION', { itemId: 7, code: 'CONDICION_MALNUTRICION', label: 'Condición de malnutrición' }],
  ['EDIN_II_RIESGO_RETRASO_ROJO', { itemId: 9, code: 'EDIN_II_RIESGO_RETRASO_ROJO', label: 'EDIN II' }]
]);

describe('reglas del consecutivo y de la consulta', () => {
  test('acepta el patrón vigente y conserva la forma canónica', () => {
    const value = CanonizarConsecutivo(' dncc-drcs-ol101-1100102-ref-015-2026 ');
    expect(value).toBe('DNCC-DRCS-OL101-1100102-REF-015-2026');
  });

  test('no exige que la oficina ni la región del patrón coincidan con la persona', () => {
    const value = CanonizarConsecutivo('DNCC-DRBR-OL999-1100102-REF-015-2026');
    expect(() => AfirmarConsecutivoDePersona(value, 1100102)).not.toThrow();
  });

  test('rechaza formato, región desconocida y establecimiento distinto', () => {
    expect(() => CanonizarConsecutivo('REF-001')).toThrow(ErrorValidacion);
    expect(() => CanonizarConsecutivo('DNCC-DRZZ-OL101-1100102-REF-015-2026')).toThrow(/regional/);
    const valid = CanonizarConsecutivo('DNCC-DRCS-OL101-999-REF-015-2026');
    expect(() => AfirmarConsecutivoDePersona(valid, 1100102)).toThrow(/persona referida/);
  });

  test('admite varios motivos y no conserva una especificación de uno no seleccionado', () => {
    const selected = NormalizarMotivos([
      { code: 'CONDICION_MALNUTRICION', conditions: [{ code: 'BAJO_PESO' }], specification: 'detalle' },
      { code: 'EDIN_II_RIESGO_RETRASO_ROJO', specification: null }
    ], motives);
    expect(selected).toHaveLength(2);
    expect(selected.map((item) => item.specification)).toEqual(['detalle', null]);
    expect(() => NormalizarMotivos([{ code: 'OTRO_FACTOR' }], motives)).toThrow(/catálogo vigente/);
  });

  test('los factores de riesgo distinguen los tres ámbitos de RF-024', () => {
    expect(CodigosMotivoDeCategoria('FACTORES_RIESGO')).toEqual([
      'FACTOR_RIESGO_INDIVIDUAL',
      'FACTOR_RIESGO_HOGAR_FAMILIAR',
      'FACTOR_RIESGO_COMUNITARIO'
    ]);
    expect(CodigosMotivoDeCategoria('CRECIMIENTO')).toEqual([
      'CONDICION_MALNUTRICION',
      'MALNUTRICION_NECESIDADES_ESPECIALES'
    ]);
    expect(CodigosMotivoDeCategoria('DESARROLLO')).toEqual([
      'EDIN_II_RIESGO_RETRASO_ROJO',
      'EVADE_RIESGO_REZAGO_0_1'
    ]);
    expect(CodigosMotivoDeCategoria('SALUD')).toEqual([
      'ALTERACION_VISUAL',
      'ALTERACION_AUDITIVA',
      'ALTERACION_DEL_LENGUAJE',
      'ALTERACION_MOTORA',
      'ALTERACION_SALUD_ORAL',
      'ALERGIA_ALIMENTARIA',
      'ENFERMEDAD_CRONICA',
      'LACTANCIA_MATERNA_ALIMENTACION_COMPLEMENTARIA',
      'TRASTORNO_ESPECIFICO_APRENDIZAJE',
      'SOSPECHA_O_DIAGNOSTICO_TRASTORNO_NEURODESARROLLO',
      'ALTERACIONES_EMOCIONALES',
      'ALTERACIONES_CONDUCTUALES',
      'OTRA_CONDICION_SALUD'
    ]);
  });

  test('la consulta de factores de riesgo filtra por los tres códigos', () => {
    const consulta = LeerConsultaReferencias({ category: 'FACTORES_RIESGO' });
    expect(consulta.categoryHasNoConfirmedCodes).toBe(false);
    expect(consulta.motiveCodes).toEqual([
      'FACTOR_RIESGO_INDIVIDUAL',
      'FACTOR_RIESGO_HOGAR_FAMILIAR',
      'FACTOR_RIESGO_COMUNITARIO'
    ]);
  });

  test('el filtro SQL no interpola el texto buscado', () => {
    const attack = "'; DROP TABLE dbo.ref_referencia; --";
    const query = ConstruirConsultaReferencias({
      scope: { accessLevel: 'ESTABLECIMIENTO', establishmentIds: [1100102] },
      consecutive: attack,
      identification: 'SYN-1100102-01',
      offset: 0,
      pageSize: 20,
      motiveCodes: ['CONDICION_MALNUTRICION']
    });
    expect(query.listSql).not.toContain('DROP TABLE');
    expect(query.countSql).toContain('ref.establecimiento_id IN');
    expect(query.parameters.consecutivePattern.value).toContain('DROP TABLE');
    expect(query.parameters.identification.value).toBe('SYN-1100102-01');
    expect(query.parameters.motiveCode0.value).toBe('CONDICION_MALNUTRICION');
    expect(query.listSql).toContain('motive_item.codigo IN (@motiveCode0)');
    expect(query.countSql).toContain('motive_item.codigo IN (@motiveCode0)');
  });

  test('la oficina local filtra por oficina y región dentro de SQL', () => {
    const query = ConstruirConsultaReferencias({
      scope: { accessLevel: 'OFICINA_LOCAL', localOfficeId: 101, regionId: 1, establishmentIds: null },
      offset: 20,
      pageSize: 20
    });
    expect(query.listSql).toContain('ref.oficina_local_id = @scopeOffice');
    expect(query.listSql).toContain('ref.region_id = @scopeRegion');
    expect(query.parameters.scopeOffice.value).toBe(101);
    expect(query.parameters.rowOffset.value).toBe(20);
    expect(query.listSql).toContain('OFFSET @rowOffset ROWS FETCH NEXT @pageSize ROWS ONLY');
    expect(query.countSql).not.toContain('OFFSET');
  });

  test('estado, vía, origen y página viajan como parámetros', () => {
    const query = ConstruirConsultaReferencias({
      scope: { accessLevel: 'ESTABLECIMIENTO', establishmentIds: [1100102] },
      status: 'PENDIENTE_REVISION',
      attentionRoute: 'URGENCIA',
      origin: 'REFERENCIA_EXTERNA',
      offset: 40,
      pageSize: 20
    });
    expect(query.listSql).toContain('ref.estado = @status');
    expect(query.listSql).toContain('via.codigo = @attentionRoute');
    expect(query.listSql).toContain('origin.codigo = @origin');
    expect(query.countSql).toContain('origin.codigo = @origin');
    expect(query.parameters.status.value).toBe('PENDIENTE_REVISION');
    expect(query.parameters.attentionRoute.value).toBe('URGENCIA');
    expect(query.parameters.origin.value).toBe('REFERENCIA_EXTERNA');
    expect(query.parameters.rowOffset.value).toBe(40);
    expect(query.parameters.pageSize.value).toBe(20);
  });

  test('con resultado agrupa admitida y no requiere sin un estado nuevo', () => {
    const consulta = LeerConsultaReferencias({ statusGroup: 'CON_RESULTADO' });
    expect(consulta.status).toBeNull();
    expect(consulta.statuses).toEqual(['ADMITIDA_AI', 'NO_REQUIERE_AI']);
    const query = ConstruirConsultaReferencias({
      scope: { accessLevel: 'ESTABLECIMIENTO', establishmentIds: [1100102] },
      statuses: consulta.statuses,
      offset: 0,
      pageSize: 20
    });
    expect(query.listSql).toContain('ref.estado IN (@statusGroup0, @statusGroup1)');
    expect(query.parameters.statusGroup0.value).toBe('ADMITIDA_AI');
    expect(query.parameters.statusGroup1.value).toBe('NO_REQUIERE_AI');
    expect(() => LeerConsultaReferencias({
      status: 'PENDIENTE_REVISION',
      statusGroup: 'CON_RESULTADO'
    })).toThrow(/No combine/);
  });

  test('el documento escapa contenido y separa la generación del envío', () => {
    const html = GenerarDocumentoReferencia({
      consecutive: 'DNCC-DRCS-OL101-1100102-REF-015-2026',
      referenceDate: '2026-11-06',
      sentAt: '2026-11-06T18:00:00Z',
      responsible: 'dev-establecimiento-unico',
      status: 'PENDIENTE_REVISION',
      person: { personId: 'SYN-1', fullName: '<script>alert(1)</script>', sex: 'Femenino' },
      historicalContext: {
        birthDate: '2020-01-15',
        ageYears: 6,
        servicesText: null,
        regionName: 'Central Sur',
        localOfficeName: 'Hatillo',
        establishmentName: 'Establecimiento',
        guardianName: null,
        RelacionEncargado: null,
        contact: null,
        address: null
      },
      attentionRoute: { label: 'Urgencia' },
      origin: { label: 'Observación' },
      previousActions: 'acción',
      previousResults: 'resultado',
      complementaryInformation: 'nota',
      motives: [{ label: 'Condición de malnutrición', specification: 'detalle' }]
    }, '2026-11-06T19:00:00Z');
    expect(html).toContain('DNCC-DRCS-OL101-1100102-REF-015-2026');
    expect(html).toContain('2026-11-06T18:00:00Z');
    expect(html).toContain('2026-11-06T19:00:00Z');
    expect(html).toContain('&lt;script&gt;');
    expect(html).not.toContain('<script>');
    expect(html).not.toContain('formato institucional definitivo');
    expect(html).toContain('Logo CEN-CINAI');
    expect(html).toContain('SYN-1');
    expect(html).toContain('2020-01-15');
    expect(html).toContain('>6<');
    expect(html).toContain('Femenino');
    expect(html).toContain('Central Sur');
    expect(html).toContain('Hatillo');
    expect(html).toContain('Urgencia');
    expect(html).toContain('Observación');
    expect(html).toContain('Condición de malnutrición');
    expect(html).toContain('detalle');
    expect(html).toContain('acción');
    expect(html).toContain('resultado');
    expect(html).toContain('nota');
    expect(html).toContain('Fecha y hora de envío');
    expect(html).toContain('Fecha y hora de generación del documento');
  });
});

describe('CP-02: contexto de riesgo de una referencia nueva', () => {
  const catalogo = new Map([
    ['FACTOR_RIESGO_INDIVIDUAL', { itemId: 18 }],
    ['FACTOR_RIESGO_HOGAR_FAMILIAR', { itemId: 19 }],
    ['FACTOR_RIESGO_COMUNITARIO', { itemId: 20 }]
  ]);

  test('distingue revisión sin factores de una categoría pendiente', () => {
    expect(NormalizarContextoRiesgo({
      INDIVIDUAL: 'NINGUNO_IDENTIFICADO',
      HOGAR_FAMILIAR: 'SE_DESCONOCE',
      COMUNITARIO: 'NO_APLICA'
    }, [], catalogo)).toEqual({
      INDIVIDUAL: 'NINGUNO_IDENTIFICADO',
      HOGAR_FAMILIAR: 'SE_DESCONOCE',
      COMUNITARIO: 'NO_APLICA'
    });
    expect(() => NormalizarContextoRiesgo({
      INDIVIDUAL: 'NINGUNO_IDENTIFICADO',
      COMUNITARIO: 'NO_APLICA'
    }, [], catalogo)).toThrow('Falta documentar factores de riesgo del hogar o familiares.');
  });

  test('solo los factores identificados corresponden al motivo y exigen descripción', () => {
    const contexto = { INDIVIDUAL: 'FACTORES_IDENTIFICADOS', HOGAR_FAMILIAR: 'NO_APLICA', COMUNITARIO: 'NO_APLICA' };
    expect(NormalizarContextoRiesgo(contexto, [
      { code: 'FACTOR_RIESGO_INDIVIDUAL', specification: 'Ausencia de controles de salud' }
    ], catalogo).INDIVIDUAL).toBe('FACTORES_IDENTIFICADOS');
    expect(() => NormalizarContextoRiesgo(contexto, [], catalogo)).toThrow(ErrorValidacion);
    expect(() => NormalizarContextoRiesgo(
      { ...contexto, INDIVIDUAL: 'SE_DESCONOCE' },
      [{ code: 'FACTOR_RIESGO_INDIVIDUAL', specification: 'texto' }],
      catalogo
    )).toThrow(/no pueden registrarse como motivo/);
  });
});

describe('CP-02: documento de referencia', () => {
  test('agrega el contexto de riesgo solo cuando está registrado y escapa la descripción', () => {
    const base = {
      consecutive: 'DNCC-DRCS-OL101-1100102-REF-031-2026',
      referenceDate: '2026-12-16',
      sentAt: '2026-12-16T15:00:00Z',
      responsible: 'dev',
      status: 'PENDIENTE_REVISION',
      person: { personId: 'SYN-1', fullName: null, sex: null },
      historicalContext: {},
      attentionRoute: { label: 'No inmediata' },
      origin: { label: 'Observación' },
      motives: []
    };
    const actual = GenerarDocumentoReferencia({
      ...base,
      riskContext: [
        { label: 'Factores de riesgo individuales', statusLabel: 'Se identificaron factores', factorsIdentified: true, description: '<b>x</b>' },
        { label: 'Factores de riesgo del hogar o familiares', statusLabel: 'No aplica', factorsIdentified: false, description: null },
        { label: 'Factores de riesgo comunitarios', statusLabel: 'Se desconoce', factorsIdentified: false, description: null }
      ]
    }, '2026-12-16T16:00:00Z');
    expect(actual).toContain('<h2>Contexto de riesgo</h2>');
    expect(actual).toContain('Se identificaron factores: &lt;b&gt;x&lt;/b&gt;');
    expect(GenerarDocumentoReferencia({ ...base, riskContext: null }, '2026-12-16T16:00:00Z'))
      .not.toContain('Contexto de riesgo');
  });
});
