'use strict';

/*
  Paso 8.3: exportación de respuestas y conversaciones del Asistente de datos.
  Sellos HMAC sobre el contenido exportable, verificación de sesión, ámbito y capacidades, PDF con
  el marco institucional y XLSX con ExcelJS. Respuestas sintéticas; sin servicio Python, modelo ni SQL.
*/

const crypto = require('crypto');
const zlib = require('zlib');
const ExcelJS = require('exceljs');
const request = require('supertest');
const { CrearAplicacion } = require('../src/app');
const { CargarConfiguracion } = require('../src/config/load-config');
const { EntornoValido } = require('./env-fixture');
const { BuscarPrincipalDesarrollo } = require('../src/infrastructure/auth/development-access');
const { CrearContextoUsuario } = require('../src/infrastructure/auth/user-context');
const { CrearEmisorContexto } = require('../src/modules/asistente/contexto-asistente');
const { CrearModuloAsistente } = require('../src/modules/asistente/crear-modulo-asistente');
const {
  ContenidoExportable, CrearSellador, DerivarClaveExportacion, MAX_INTERCAMBIOS, NombreArchivo
} = require('../src/modules/asistente/exportacion-asistente');
const { PartirTramos, Medir } = require('../src/modules/asistente/documento-asistente');
const { TipoColumna, TextoSeguro } = require('../src/modules/asistente/libro-asistente');
const { CrearAlmacenConversaciones } = require('../src/modules/asistente/memoria-conversacional');

const INSTANTE = Date.UTC(2026, 11, 12, 23, 30, 0);

function Contexto(principalId) {
  return CrearContextoUsuario(BuscarPrincipalDesarrollo(principalId));
}

function Tabla(columnas, filas, extra = {}) {
  return {
    columns: columnas.map((_, i) => `c${i}`),
    rows: filas.map((f) => Object.fromEntries(columnas.map((c, i) => [`c${i}`, f[c]]))),
    row_count: filas.length, truncated: false, max_rows: 200, labels: {}, value_labels: {},
    display: { columns: columnas, rows: filas }, single_value: filas.length === 1 && columnas.length === 1,
    caption: `${filas.length} filas`, ...extra
  };
}

const FILAS = [
  { 'Región': 'Central Sur', 'Casos activos': 115 },
  { 'Región': 'Brunca', 'Casos activos': 105 },
  { 'Región': 'Pacífico Central', 'Casos activos': 0 }
];

function Respuesta(extra = {}) {
  return {
    contract_version: '7.3', request_id: 'r', created_at: '2026-12-12T23:20:00+00:00', status: 'exito',
    message: 'La región **Central Sur** tiene más casos activos.', consulta_interpretada: 'Casos activos por región.',
    table: Tabla(['Región', 'Casos activos'], FILAS),
    notes: [{ kind: 'advertencia', text: 'Advertencia sintética de alcance.' }, { kind: 'supuesto', text: 'Supuesto sintético.' }],
    sources: [], databases: ['SIA_CENCINAI'], autocorrection: null, answer_mode: 'datos',
    authorization: { estado: 'concedida', nivel: 'NACIONAL', ambito: 'Nacional', modo: 'detalle' },
    total_seconds: 1, sql: 'SELECT secreto FROM tabla_interna', technical: { traza: 'no-debe-salir' },
    visualization: {
      version: '8.2-1', eligible: true, type: 'bar_h', alternatives: ['bar_h', 'bar_v'], title: 'Casos activos por región',
      category: { field: 'Región', label: 'Región', kind: 'nominal' },
      series: [{ field: 'Casos activos', label: 'Casos activos', aggregate: 'count_star', unit: 'casos' }],
      layout: 'rows', row_indices: [0, 1, 2], sort: 'desc', is_partial: false, notes: [],
      requested: null, requested_rejected: null, initial_view: 'chart'
    },
    ...extra
  };
}

/** PNG RGB mínimo (sin dependencias) para simular el gráfico dibujado por la aplicación. */
function Png(ancho = 120, alto = 80) {
  const crc = (buffer) => {
    let c = ~0;
    for (const byte of buffer) {
      c ^= byte;
      for (let k = 0; k < 8; k += 1) {
        c = (c >>> 1) ^ (0xEDB88320 & -(c & 1));
      }
    }
    return (~c) >>> 0;
  };
  const trozo = (tipo, datos) => {
    const largo = Buffer.alloc(4);
    largo.writeUInt32BE(datos.length);
    const cuerpo = Buffer.concat([Buffer.from(tipo, 'ascii'), datos]);
    const suma = Buffer.alloc(4);
    suma.writeUInt32BE(crc(cuerpo));
    return Buffer.concat([largo, cuerpo, suma]);
  };
  const ihdr = Buffer.alloc(13);
  ihdr.writeUInt32BE(ancho, 0);
  ihdr.writeUInt32BE(alto, 4);
  ihdr[8] = 8;
  ihdr[9] = 2;
  const filas = Buffer.alloc((ancho * 3 + 1) * alto, 0xCC);
  for (let y = 0; y < alto; y += 1) {
    filas[y * (ancho * 3 + 1)] = 0;
  }
  return Buffer.concat([
    Buffer.from([0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A]),
    trozo('IHDR', ihdr), trozo('IDAT', zlib.deflateSync(filas)), trozo('IEND', Buffer.alloc(0))
  ]).toString('base64');
}

function Montar(opciones = {}) {
  const { privateKey } = crypto.generateKeyPairSync('ed25519');
  const emisor = CrearEmisorContexto({ clavePrivada: privateKey, nodeEnv: 'test', periodoSidinacc: 2026 });
  let siguiente = Respuesta();
  const cliente = {
    Consultar: jest.fn(async () => JSON.parse(JSON.stringify(siguiente))),
    Disponible: jest.fn(async () => true)
  };
  const logger = { error: jest.fn(), warn: jest.fn(), info: jest.fn() };
  const modulo = CrearModuloAsistente({
    config: { sidinaccPeriodId: 2026 }, emisor, cliente, logger, claveExportacion: crypto.randomBytes(32), ...opciones
  });
  return {
    modulo, cliente, logger,
    Responder(datos) {
      siguiente = datos;
    },
    async Preguntar(acceso, pregunta, datos) {
      if (datos) {
        siguiente = datos;
      }
      return JSON.parse(JSON.stringify(await modulo.servicio.Consultar(acceso, { pregunta })));
    }
  };
}

function TextoPdf(buffer) {
  return buffer.toString('latin1');
}

async function Libro(buffer) {
  const libro = new ExcelJS.Workbook();
  await libro.xlsx.load(buffer);
  return libro;
}

describe('sello de exportación', () => {
  test('cada respuesta lleva sello y el contenido exportable excluye SQL, técnica y filas crudas', async () => {
    const { Preguntar } = Montar();
    const datos = await Preguntar(Contexto('dev-nacional'), '¿Casos por región?');
    expect(datos.exportacion).toEqual({ sello: expect.stringMatching(/^[A-Za-z0-9_-]{43}$/), emitido: expect.any(Number) });
    const contenido = ContenidoExportable('¿Casos por región?', datos);
    const serializado = JSON.stringify(contenido);
    expect(serializado).not.toContain('SELECT');
    expect(serializado).not.toContain('no-debe-salir');
    expect(contenido.table).not.toHaveProperty('rows');
    expect(contenido.table).not.toHaveProperty('columns');
    expect(contenido.table.display.rows).toHaveLength(3);
  });

  test('la clave se deriva de la clave de firma de forma estable y sin crear otra', () => {
    const { privateKey } = crypto.generateKeyPairSync('ed25519');
    expect(DerivarClaveExportacion(privateKey).equals(DerivarClaveExportacion(privateKey))).toBe(true);
    expect(DerivarClaveExportacion(privateKey)).toHaveLength(32);
    expect(() => CrearSellador({ clave: Buffer.alloc(8) })).toThrow();
  });

  test('cualquier cambio en filas, celdas, columnas, pregunta o gráfico invalida el sello', async () => {
    const { Preguntar, modulo } = Montar();
    const acceso = Contexto('dev-nacional');
    const datos = await Preguntar(acceso, '¿Casos por región?');
    const intentos = [
      (d) => { d.table.display.rows[0]['Casos activos'] = 999; },
      (d) => { d.table.display.rows.push({ 'Región': 'Inventada', 'Casos activos': 1 }); },
      (d) => { d.table.display.columns.push('Cédula'); d.table.display.rows[0]['Cédula'] = '1-0000-0000'; },
      (d) => { d.table.truncated = true; },
      (d) => { d.visualization.alternatives.push('donut'); },
      (d) => { d.authorization.ambito = 'Otra región'; },
      (d) => { d.notes = []; },
      (d) => { d.exportacion.emitido += 1; }
    ];
    for (const alterar of intentos) {
      const copia = JSON.parse(JSON.stringify(datos));
      alterar(copia);
      await expect(modulo.exportacion.ExportarRespuesta(acceso, { formato: 'xlsx', pregunta: '¿Casos por región?', datos: copia }))
        .rejects.toMatchObject({ status: 400 });
    }
    await expect(modulo.exportacion.ExportarRespuesta(acceso, { formato: 'xlsx', pregunta: '¿Otra pregunta?', datos }))
      .rejects.toMatchObject({ status: 400 });
    // las filas crudas no forman parte del documento: cambiarlas no cambia nada exportado
    const crudas = JSON.parse(JSON.stringify(datos));
    crudas.table.rows = [{ c0: 'dato crudo', c1: 1 }];
    const libro = await Libro((await modulo.exportacion.ExportarRespuesta(acceso, { formato: 'xlsx', pregunta: '¿Casos por región?', datos: crudas })).archivo);
    expect(libro.getWorksheet('Resultados').getCell('A2').value).toBe('Central Sur');
  });

  test('otra identidad, otro ámbito o capacidades distintas no pueden usar el sello', async () => {
    const { Preguntar, modulo } = Montar();
    const nacional = Contexto('dev-nacional');
    const datos = await Preguntar(nacional, '¿Casos por región?');
    const cuerpo = { formato: 'pdf', pregunta: '¿Casos por región?', datos };
    await expect(modulo.exportacion.ExportarRespuesta(Contexto('dev-region-brunca'), cuerpo)).rejects.toMatchObject({ status: 400 });
    await expect(modulo.exportacion.ExportarRespuesta({ ...nacional, regionId: 3 }, cuerpo)).rejects.toMatchObject({ status: 400 });
    const sinCaso = { ...nacional, capabilities: Object.freeze(nacional.capabilities.filter((c) => c !== 'case.read')) };
    await expect(modulo.exportacion.ExportarRespuesta(sinCaso, cuerpo)).rejects.toMatchObject({ status: 400 });
    await expect(modulo.exportacion.ExportarRespuesta(nacional, cuerpo)).resolves.toHaveProperty('archivo');
  });

  test('sin reporting.export no hay descarga aunque se pueda consultar', async () => {
    const { Preguntar, modulo } = Montar();
    const nacional = Contexto('dev-nacional');
    const datos = await Preguntar(nacional, '¿Casos por región?');
    const sinExportar = { ...nacional, capabilities: Object.freeze(nacional.capabilities.filter((c) => c !== 'reporting.export')) };
    await expect(modulo.exportacion.ExportarRespuesta(sinExportar, { formato: 'pdf', pregunta: '¿Casos por región?', datos }))
      .rejects.toMatchObject({ status: 403 });
  });

  test('una respuesta vencida no se exporta y en la conversación queda indicada sin reconstruirse', async () => {
    let ahora = INSTANTE;
    const reloj = () => ahora;
    const sellador = CrearSellador({ clave: crypto.randomBytes(32), huellaPolitica: 'p', reloj });
    const acceso = Contexto('dev-nacional');
    const datos = JSON.parse(JSON.stringify(Respuesta()));
    datos.exportacion = sellador.Sellar(acceso, 'P', datos);
    expect(sellador.Verificar(acceso, 'P', datos).vencida).toBe(false);
    ahora += 2 * 60 * 60 * 1000 + 1;
    expect(sellador.Verificar(acceso, 'P', datos).vencida).toBe(true);
  });
});

describe('PDF de una respuesta', () => {
  test('respuesta escalar con logo, título, cifra, notas y sin datos técnicos', async () => {
    const { Preguntar, modulo, cliente } = Montar();
    const acceso = Contexto('dev-nacional');
    const datos = await Preguntar(acceso, '¿Cuántos casos activos hay?', Respuesta({
      table: Tabla(['Casos activos'], [{ 'Casos activos': 797 }]), visualization: undefined, message: 'Hay **797** casos activos.'
    }));
    const llamadas = cliente.Consultar.mock.calls.length;
    const resultado = await modulo.exportacion.ExportarRespuesta(acceso, { formato: 'pdf', pregunta: '¿Cuántos casos activos hay?', datos });
    const texto = TextoPdf(resultado.archivo);
    expect(texto.startsWith('%PDF-1.4')).toBe(true);
    expect(texto).toContain('/Im0 Do');                                   // logo institucional
    expect(texto).toContain('(Resultado de consulta \x97 Asistente de datos) Tj');
    expect(texto).toContain('(797) Tj');
    expect(texto).toContain('(Advertencia sint\xE9tica de alcance.) Tj');
    expect(texto).toContain('(Supuesto: ) Tj');
    expect(texto).not.toMatch(/SELECT|tabla_interna|no-debe-salir|sello|exportacion/);
    expect(texto).toContain('(P\xE1gina 1 de 1) Tj');
    expect(resultado.nombre).toBe(NombreArchivo('Resultado de consulta', 'pdf', new Date()));
    expect(cliente.Consultar.mock.calls.length).toBe(llamadas);           // sin modelo ni SQL nuevos
  });

  test('gráfico con el tipo elegido, tabla de respaldo y modos solo gráfico o solo tabla', async () => {
    const { Preguntar, modulo } = Montar();
    const acceso = Contexto('dev-nacional');
    const datos = await Preguntar(acceso, '¿Casos por región?');
    const base = { formato: 'pdf', pregunta: '¿Casos por región?', datos, vista: { modo: 'grafico', tipo: 'bar_v' }, grafico: Png() };
    const ambos = TextoPdf((await modulo.exportacion.ExportarRespuesta(acceso, { ...base, modo: 'grafico_tabla' })).archivo);
    expect(ambos).toContain('/Im1 Do');
    expect(ambos).toContain('(Gr\xE1fico de columnas. 3 filas) Tj');
    expect(ambos).toContain('(Pac\xEDfico Central) Tj');
    const solo = TextoPdf((await modulo.exportacion.ExportarRespuesta(acceso, { ...base, modo: 'grafico' })).archivo);
    expect(solo).toContain('/Im1 Do');
    expect(solo).not.toContain('(Pac\xEDfico Central) Tj');
    expect(solo).toContain('no se incluy\xF3 por la configuraci\xF3n');
    const tabla = TextoPdf((await modulo.exportacion.ExportarRespuesta(acceso, { ...base, modo: 'tabla' })).archivo);
    expect(tabla).not.toContain('/Im1 Do');
    expect(tabla).toContain('(Pac\xEDfico Central) Tj');
    await expect(modulo.exportacion.ExportarRespuesta(acceso, { ...base, modo: 'grafico', grafico: undefined }))
      .rejects.toMatchObject({ status: 400 });
    await expect(modulo.exportacion.ExportarRespuesta(acceso, { ...base, grafico: Buffer.from('no es png').toString('base64') }))
      .rejects.toMatchObject({ status: 400 });
    // un tipo que el servidor no declaró compatible no se acepta: se usa el tipo de la especificación
    const raro = TextoPdf((await modulo.exportacion.ExportarRespuesta(acceso, { ...base, vista: { modo: 'grafico', tipo: 'donut' } })).archivo);
    expect(raro).toContain('(Gr\xE1fico de barras. 3 filas) Tj');
  });

  test('tabla extensa truncada: varias páginas, encabezado repetido y aviso de resultado parcial', async () => {
    const { Preguntar, modulo } = Montar();
    const acceso = Contexto('dev-nacional');
    const filas = Array.from({ length: 200 }, (_, i) => ({ 'Establecimiento': `CEN-CINAI Sintético ${i + 1} — Área «Ñandú»`, 'Casos activos': i }));
    const datos = await Preguntar(acceso, 'Casos por establecimiento', Respuesta({
      table: Tabla(['Establecimiento', 'Casos activos'], filas, { truncated: true, caption: 'Se muestran las primeras 200 filas de un resultado más amplio.' }),
      visualization: { version: '8.2-1', eligible: false, reason: 'TRUNCATED', message: 'El resultado está truncado.', requested: null }
    }));
    const texto = TextoPdf((await modulo.exportacion.ExportarRespuesta(acceso, { formato: 'pdf', pregunta: 'Casos por establecimiento', datos })).archivo);
    const paginas = Number(/\/Count (\d+)/.exec(texto)[1]);
    expect(paginas).toBeGreaterThan(3);
    expect(texto.split('(Establecimiento) Tj').length - 1).toBeGreaterThanOrEqual(paginas - 1);
    expect(texto).toContain('continuaci\xF3n');
    expect(texto).toContain('Resultado parcial');
    expect(texto).toContain('(CEN-CINAI Sint\xE9tico 200 \x97 \xC1rea \xAB\xD1and\xFA\xBB) Tj');
    expect(texto).not.toContain('(CEN-CINAI Sint\xE9tico 201');
  });

  test('aclaración y consulta rechazada se exportan como tales, sin resultados', async () => {
    const { Preguntar, modulo } = Montar();
    const acceso = Contexto('dev-nacional');
    const datos = await Preguntar(acceso, 'Nombres y cédulas', Respuesta({
      status: 'no_autorizado', table: null, visualization: undefined, message: 'Su perfil no puede consultar datos personales.'
    }));
    const texto = TextoPdf((await modulo.exportacion.ExportarRespuesta(acceso, { formato: 'pdf', pregunta: 'Nombres y cédulas', datos })).archivo);
    expect(texto).toContain('(Consulta no autorizada) Tj');
    expect(texto).toContain('no se ejecut\xF3');
    await expect(modulo.exportacion.ExportarRespuesta(acceso, { formato: 'xlsx', pregunta: 'Nombres y cédulas', datos }))
      .rejects.toMatchObject({ status: 400, message: 'No existen resultados tabulares para descargar.' });
  });

  test('el texto se parte por ancho real y nunca se pierde', () => {
    const largo = 'Supercalifragilísticoexpialidoso'.repeat(6);
    const lineas = PartirTramos([{ texto: `Inicio ${largo} fin`, fuente: 'F1' }], 10, 120);
    const reunido = lineas.map((l) => l.map((t) => t.texto).join('')).join('');
    expect(reunido.replace(/ /g, '')).toBe(`Inicio${largo}fin`);
    for (const linea of lineas) {
      expect(linea.reduce((t, tramo) => t + Medir(tramo.texto, tramo.fuente, 10), 0)).toBeLessThanOrEqual(120.01);
    }
  });
});

describe('datos personales identificables (criterio conservador)', () => {
  test('sin Excel y sin tabla en el PDF; el aviso lo explica', async () => {
    const { Preguntar, modulo } = Montar();
    const acceso = Contexto('dev-nacional');
    const filas = [{ 'Cédula': 'SYN-1010101-01', 'Nombre': 'Persona Sintética Uno' }, { 'Cédula': 'SYN-2020202-02', 'Nombre': 'Persona Sintética Dos' }];
    const datos = await Preguntar(acceso, 'Nombres y cédulas', Respuesta({
      table: Tabla(['Cédula', 'Nombre'], filas),
      authorization: { estado: 'concedida', nivel: 'NACIONAL', ambito: 'Nacional', modo: 'detalle', datos_personales: true },
      visualization: { version: '8.2-1', eligible: false, reason: 'PERSONAL_DATA', message: null, requested: null }
    }));
    await expect(modulo.exportacion.ExportarRespuesta(acceso, { formato: 'xlsx', pregunta: 'Nombres y cédulas', datos }))
      .rejects.toMatchObject({ status: 400, message: expect.stringContaining('datos personales identificables') });
    const texto = TextoPdf((await modulo.exportacion.ExportarRespuesta(acceso, { formato: 'pdf', pregunta: 'Nombres y cédulas', datos })).archivo);
    expect(texto).not.toContain('SYN-1010101-01');
    expect(texto).not.toContain('Persona Sint\xE9tica');
    expect(texto).toContain('(Tabla no incluida: ) Tj');
    const conversacion = TextoPdf((await modulo.exportacion.ExportarConversacion(acceso, {
      opciones: { tablas: true, graficos: true, consideraciones: true }, entradas: [{ tipo: 'respuesta', pregunta: 'Nombres y cédulas', datos }]
    })).archivo);
    expect(conversacion).not.toContain('SYN-1010101-01');
  });

  test('agregados calculados a partir de datos personales siguen exportándose', async () => {
    const { Preguntar, modulo } = Montar();
    const acceso = Contexto('dev-nacional');
    const datos = await Preguntar(acceso, 'Edades', Respuesta({
      table: Tabla(['Edad', 'Niños'], [{ 'Edad': 3, 'Niños': 40 }, { 'Edad': 4, 'Niños': 52 }]),
      authorization: { estado: 'concedida', nivel: 'NACIONAL', ambito: 'Nacional', modo: 'detalle', datos_personales: true },
      visualization: { version: '8.2-1', eligible: false, reason: 'SINGLE_CATEGORY', message: null, requested: null }
    }));
    const libro = await Libro((await modulo.exportacion.ExportarRespuesta(acceso, { formato: 'xlsx', pregunta: 'Edades', datos })).archivo);
    expect(libro.getWorksheet('Resultados').getCell('B3').value).toBe(52);
  });
});

describe('Excel de resultados', () => {
  test('encabezados, filas autorizadas, tipos, ceros, faltantes y protección contra fórmulas', async () => {
    const { Preguntar, modulo } = Montar();
    const acceso = Contexto('dev-nacional');
    const filas = [
      { 'Código': '00123', 'Fecha': '2025-03-14', 'Monto': '1250.50', 'Variación': -3, 'Observación': '=1+1', 'Cantidad': 0 },
      { 'Código': '00456', 'Fecha': null, 'Monto': '980.00', 'Variación': 4.5, 'Observación': '@usuario', 'Cantidad': null }
    ];
    const datos = await Preguntar(acceso, 'Montos sintéticos', Respuesta({
      table: Tabla(Object.keys(filas[0]), filas, { truncated: true, caption: 'Se muestran las primeras 2 filas de un resultado más amplio.' }),
      visualization: undefined
    }));
    const resultado = await modulo.exportacion.ExportarRespuesta(acceso, { formato: 'xlsx', pregunta: 'Montos sintéticos', datos });
    expect(resultado.nombre).toMatch(/^Asistente de datos - Resultados - \d{4}-\d{2}-\d{2}\.xlsx$/);
    const libro = await Libro(resultado.archivo);
    expect(libro.worksheets.map((h) => h.name)).toEqual(['Resultados', 'Información de la consulta']);
    const hoja = libro.getWorksheet('Resultados');
    expect(hoja.getRow(1).values.slice(1)).toEqual(['Código', 'Fecha', 'Monto', 'Variación', 'Observación', 'Cantidad']);
    expect(hoja.rowCount).toBe(3);
    expect(hoja.views[0]).toMatchObject({ state: 'frozen', ySplit: 1 });
    expect(hoja.autoFilter).toBeTruthy();
    expect(hoja.getCell('A2').value).toBe('00123');                    // identificador como texto
    expect(hoja.getCell('B2').value).toEqual(new Date(Date.UTC(2025, 2, 14)));
    expect(hoja.getCell('B3').value).toBeNull();                        // faltante vacío
    expect(hoja.getCell('C2').value).toBe(1250.5);                      // decimal en texto como número
    expect(hoja.getCell('D2').value).toBe(-3);                          // negativo legítimo como número
    expect(hoja.getCell('E2').value).toBe("'=1+1");                     // nunca una fórmula
    expect(hoja.getCell('E3').value).toBe("'@usuario");
    expect(hoja.getCell('F2').value).toBe(0);                           // cero real
    expect(hoja.getCell('F3').value).toBeNull();
    libro.eachSheet((h) => h.eachRow((fila) => fila.eachCell((celda) => expect(celda.formula).toBeUndefined())));
    const info = libro.getWorksheet('Información de la consulta');
    const pares = {};
    info.eachRow((fila) => { pares[fila.getCell(1).value] = fila.getCell(2).value; });
    expect(pares.Pregunta).toBe('Montos sintéticos');
    expect(pares['Filas exportadas']).toBe(2);
    expect(pares['Resultado parcial']).toMatch(/^Sí\. .*no representa todos los registros/);
    expect(JSON.stringify(pares)).not.toMatch(/SELECT|no-debe-salir/);
  });

  test('clasificación de columnas y texto seguro', () => {
    expect(TipoColumna([1, 2, null])).toBe('entero');
    expect(TipoColumna(['01.5', '2.5'])).toBe('texto');
    expect(TipoColumna(['2025-02-30'])).toBe('texto');
    expect(TipoColumna(['2025-02-03 10:15:00'])).toBe('fecha_hora');
    expect(TextoSeguro('-texto')).toBe("'-texto");
    expect(TextoSeguro('texto')).toBe('texto');
  });
});

describe('PDF de conversación', () => {
  test('orden cronológico, ajustes locales, errores, rechazos y respuestas vencidas', async () => {
    const { privateKey } = crypto.generateKeyPairSync('ed25519');
    const emisor = CrearEmisorContexto({ clavePrivada: privateKey, nodeEnv: 'test', periodoSidinacc: 2026 });
    let siguiente = Respuesta();
    const cliente = { Consultar: jest.fn(async () => JSON.parse(JSON.stringify(siguiente))), Disponible: jest.fn() };
    const modulo = CrearModuloAsistente({ config: { sidinaccPeriodId: 2026 }, emisor, cliente, logger: null, claveExportacion: crypto.randomBytes(32) });
    const acceso = Contexto('dev-nacional');
    // «vieja» se altera (hora de emisión) para comprobar que una respuesta manipulada invalida toda la descarga
    const vieja = JSON.parse(JSON.stringify(await modulo.servicio.Consultar(acceso, { pregunta: 'Primera pregunta' })));
    vieja.exportacion.emitido -= 3 * 60 * 60 * 1000;
    siguiente = Respuesta({ status: 'aclaracion', table: null, visualization: undefined, message: '¿Para qué año?' });
    const aclaracion = JSON.parse(JSON.stringify(await modulo.servicio.Consultar(acceso, { pregunta: '¿Cuántas atenciones?' })));
    siguiente = Respuesta();
    const regional = JSON.parse(JSON.stringify(await modulo.servicio.Consultar(acceso, { pregunta: 'Ahora por región' })));
    const entradas = [
      { tipo: 'respuesta', pregunta: '¿Cuántas atenciones?', datos: aclaracion },
      { tipo: 'respuesta', pregunta: 'Ahora por región', datos: regional, vista: { modo: 'grafico', tipo: 'bar_v' }, grafico: Png() },
      { tipo: 'local', pregunta: 'Mostrame la tabla', mensaje: 'Muestro la tabla de la respuesta anterior, sin una nueva consulta.' },
      { tipo: 'error', pregunta: '¿Y en 2024?', codigo: 'HTTP_504' },
      { tipo: 'error', pregunta: '¿Y en 2023?', codigo: 'HTTP_502' }
    ];
    const resultado = await modulo.exportacion.ExportarConversacion(acceso, { opciones: { tablas: true, graficos: true, consideraciones: false }, entradas });
    const texto = TextoPdf(resultado.archivo);
    const posiciones = ['(Consulta 01) Tj', '(Consulta 02) Tj', '(Intercambio 03 \xB7 Ajuste de presentaci\xF3n) Tj', '(Consulta 04) Tj', '(Consulta 05) Tj']
      .map((marca) => texto.indexOf(marca));
    expect(posiciones.every((p) => p > 0)).toBe(true);
    expect([...posiciones].sort((a, b) => a - b)).toEqual(posiciones);
    expect(texto).toContain('(Se necesita precisar la pregunta) Tj');
    expect(texto).toContain('(No se complet\xF3 la consulta) Tj');
    expect(texto).toContain('/Im1 Do');
    expect(texto).toContain('(Advertencia sint\xE9tica de alcance.) Tj');     // las advertencias se conservan siempre
    expect(texto).not.toContain('(Supuesto: ) Tj');                          // consideraciones desactivadas
    expect(resultado.nombre).toMatch(/^Asistente de datos - Conversación - \d{4}-\d{2}-\d{2}\.pdf$/);
    // una respuesta alterada (aunque sea solo la hora de emisión) invalida toda la descarga
    await expect(modulo.exportacion.ExportarConversacion(acceso, {
      opciones: { tablas: true, graficos: true, consideraciones: true },
      entradas: [{ tipo: 'respuesta', pregunta: 'Primera pregunta', datos: vieja }]
    })).rejects.toMatchObject({ status: 400 });
  });

  test('una respuesta vencida se indica sin reconstruirla', async () => {
    let ahora = INSTANTE;
    const sellador = CrearSellador({ clave: crypto.randomBytes(32), reloj: () => ahora });
    const { CrearServicioExportacion } = require('../src/modules/asistente/exportacion-asistente');
    const servicio = CrearServicioExportacion({ sellador, reloj: () => ahora });
    const acceso = Contexto('dev-nacional');
    const datos = JSON.parse(JSON.stringify(Respuesta()));
    datos.exportacion = sellador.Sellar(acceso, 'Pregunta antigua', datos);
    ahora += 3 * 60 * 60 * 1000;
    const texto = TextoPdf((await servicio.ExportarConversacion(acceso, {
      opciones: { tablas: true, graficos: true, consideraciones: true },
      entradas: [{ tipo: 'respuesta', pregunta: 'Pregunta antigua', datos }]
    })).archivo);
    expect(texto).toContain('ya no est\xE1 disponible para exportaci\xF3n');
    expect(texto).not.toContain('(Central Sur) Tj');
    await expect(servicio.ExportarRespuesta(acceso, { formato: 'pdf', pregunta: 'Pregunta antigua', datos }))
      .rejects.toMatchObject({ status: 409 });
  });

  test('vacía, extensa, entradas desconocidas o de otra identidad se rechazan', async () => {
    const { Preguntar, modulo } = Montar();
    const acceso = Contexto('dev-nacional');
    const ajena = await Preguntar(Contexto('dev-region-brunca'), 'Casos de Brunca');
    const opciones = { tablas: true, graficos: true, consideraciones: true };
    await expect(modulo.exportacion.ExportarConversacion(acceso, { opciones, entradas: [] })).rejects.toMatchObject({ status: 400 });
    const muchas = Array.from({ length: MAX_INTERCAMBIOS + 1 }, () => ({ tipo: 'local', pregunta: 'Mostrame la tabla', mensaje: 'Listo.' }));
    await expect(modulo.exportacion.ExportarConversacion(acceso, { opciones, entradas: muchas }))
      .rejects.toThrow(`admite hasta ${MAX_INTERCAMBIOS}`);
    await expect(modulo.exportacion.ExportarConversacion(acceso, { opciones, entradas: [{ tipo: 'otro', pregunta: 'x' }] }))
      .rejects.toMatchObject({ status: 400 });
    await expect(modulo.exportacion.ExportarConversacion(acceso, { opciones, entradas: [{ tipo: 'error', pregunta: 'x', codigo: 'cualquier texto' }] }))
      .rejects.toMatchObject({ status: 400 });
    await expect(modulo.exportacion.ExportarConversacion(acceso, { opciones, entradas: [{ tipo: 'respuesta', pregunta: 'Casos de Brunca', datos: ajena }] }))
      .rejects.toMatchObject({ status: 400 });
  });

  test('conversación extensa con varios gráficos: tiempo y tamaño acotados', async () => {
    const { Preguntar, modulo } = Montar();
    const acceso = Contexto('dev-nacional');
    const entradas = [];
    const grafico = Png(240, 120);   // el rendimiento con gráficos reales se mide fuera de Jest (informe 8.3)
    for (let i = 0; i < MAX_INTERCAMBIOS; i += 1) {
      const pregunta = `Pregunta ${i + 1}`;
      entradas.push({ tipo: 'respuesta', pregunta, datos: await Preguntar(acceso, pregunta), vista: { modo: 'grafico', tipo: 'bar_h' }, grafico });
    }
    const inicio = Date.now();
    const resultado = await modulo.exportacion.ExportarConversacion(acceso, { opciones: { tablas: true, graficos: true, consideraciones: true }, entradas });
    // límite holgado para equipos de prueba cargados; la medición sin Jest se informa en el reporte
    expect(Date.now() - inicio).toBeLessThan(40000);
    expect(TextoPdf(resultado.archivo)).toContain(`(Consulta ${MAX_INTERCAMBIOS}) Tj`);
    expect(resultado.archivo.length).toBeLessThan(8 * 1024 * 1024);
  });

  test('dos descargas simultáneas del mismo principal: la segunda espera su turno', async () => {
    const { Preguntar, modulo } = Montar();
    const acceso = Contexto('dev-nacional');
    const datos = await Preguntar(acceso, '¿Casos por región?');
    const cuerpo = { formato: 'xlsx', pregunta: '¿Casos por región?', datos };
    const [a, b] = await Promise.allSettled([
      modulo.exportacion.ExportarRespuesta(acceso, cuerpo), modulo.exportacion.ExportarRespuesta(acceso, cuerpo)
    ]);
    expect(a.status).toBe('fulfilled');
    expect(b).toMatchObject({ status: 'rejected', reason: { status: 409 } });
  });
});

describe('rutas HTTP de exportación', () => {
  function Aplicacion(modulo) {
    const config = CargarConfiguracion(EntornoValido());
    return CrearAplicacion({
      config,
      databases: { sia: { Sondear: jest.fn() } },
      adapter: { ComprobarDisponibilidad: jest.fn(async () => ({ available: true, readOnly: true })) },
      asistente: modulo,
      logger: { error: jest.fn(), warn: jest.fn(), info: jest.fn() }
    });
  }

  test('consulta, descarga PDF y XLSX con encabezados seguros; sin capacidad: 403', async () => {
    const { modulo, cliente } = Montar();
    const app = Aplicacion(modulo);
    const consulta = await request(app).post('/api/asistente/consultas').set('Authorization', 'Bearer dev-nacional')
      .send({ pregunta: '¿Casos por región?' });
    expect(consulta.status).toBe(200);
    expect(consulta.body.exportacion).toBeTruthy();
    const llamadas = cliente.Consultar.mock.calls.length;
    const pdf = await request(app).post('/api/asistente/exportaciones/respuesta').set('Authorization', 'Bearer dev-nacional')
      .send({ formato: 'pdf', pregunta: '¿Casos por región?', datos: consulta.body }).buffer(true)
      .parse((res, fin) => { const partes = []; res.on('data', (c) => partes.push(c)); res.on('end', () => fin(null, Buffer.concat(partes))); });
    expect(pdf.status).toBe(200);
    expect(pdf.headers['content-type']).toBe('application/pdf');
    expect(pdf.headers['cache-control']).toBe('no-store');
    expect(pdf.headers['content-disposition']).toMatch(/^attachment; filename="Asistente de datos - Resultado de consulta - \d{4}-\d{2}-\d{2}\.pdf"; filename\*=UTF-8''/);
    expect(pdf.body.subarray(0, 8).toString('latin1')).toBe('%PDF-1.4');
    const conversacion = await request(app).post('/api/asistente/exportaciones/conversacion').set('Authorization', 'Bearer dev-nacional')
      .send({ opciones: { tablas: true, graficos: false, consideraciones: true }, entradas: [{ tipo: 'respuesta', pregunta: '¿Casos por región?', datos: consulta.body }] });
    expect(conversacion.status).toBe(200);
    expect(conversacion.headers['content-disposition']).toContain("filename*=UTF-8''Asistente%20de%20datos%20-%20Conversaci%C3%B3n");
    expect(conversacion.headers['content-disposition']).toContain('filename="Asistente de datos - Conversacion -');
    expect(cliente.Consultar.mock.calls.length).toBe(llamadas);
    const sinCapacidad = await request(app).post('/api/asistente/exportaciones/respuesta').set('Authorization', 'Bearer dev-sin-capacidades')
      .send({ formato: 'pdf', pregunta: '¿Casos por región?', datos: consulta.body });
    expect(sinCapacidad.status).toBe(403);
    const otro = await request(app).post('/api/asistente/exportaciones/respuesta').set('Authorization', 'Bearer dev-oficina-hatillo')
      .send({ formato: 'pdf', pregunta: '¿Casos por región?', datos: consulta.body });
    expect(otro.status).toBe(400);
    const anonimo = await request(app).post('/api/asistente/exportaciones/respuesta').send({ formato: 'pdf' });
    expect(anonimo.status).toBe(401);
  });

  test('el contexto informa si el perfil puede descargar (assistant.query y reporting.export)', async () => {
    const { modulo } = Montar();
    const app = Aplicacion(modulo);
    const nacional = await request(app).get('/api/proceso/contexto').set('Authorization', 'Bearer dev-nacional');
    expect(nacional.body.puedeExportarAsistente).toBe(true);
    const ninguna = await request(app).get('/api/proceso/contexto').set('Authorization', 'Bearer dev-sin-capacidades');
    expect(ninguna.body.puedeExportarAsistente).toBe(false);
  });

  test('la exportación no toca la memoria conversacional', async () => {
    const memoria = CrearAlmacenConversaciones({});
    const { modulo, Preguntar } = Montar({ memoria });
    const acceso = Contexto('dev-nacional');
    const datos = await Preguntar(acceso, '¿Casos por región?');
    const espias = ['Aplicar', 'Crear', 'Obtener', 'Reservar', 'Seleccionar', 'Eliminar'].map((f) => jest.spyOn(memoria, f));
    await modulo.exportacion.ExportarRespuesta(acceso, { formato: 'pdf', pregunta: '¿Casos por región?', datos });
    await modulo.exportacion.ExportarConversacion(acceso, {
      opciones: { tablas: true, graficos: true, consideraciones: true }, entradas: [{ tipo: 'respuesta', pregunta: '¿Casos por región?', datos }]
    });
    for (const espia of espias) {
      expect(espia).not.toHaveBeenCalled();
    }
  });
});
