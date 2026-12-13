/*
 * Autora y responsable del proyecto: Sarah Priscilla Quesada Chaves.
 * Creación: 2026-12-12. Paso 8.3: exportación de respuestas y conversaciones del Asistente de datos.
 *
 * Variante elegida: el servidor genera los archivos (PDF con el marco institucional y XLSX con
 * ExcelJS), sin guardar resultados. Cada respuesta que Node entrega lleva un sello HMAC sobre su
 * contenido exportable, el principal, la huella del acceso efectivo y la hora de emisión. Para
 * descargar, el navegador devuelve la respuesta tal como la recibió; Node vuelve a calcular el
 * contenido con la misma lista blanca y verifica el sello. Así:
 *  - no se confía en tablas o textos enviados por el navegador: cualquier cambio invalida el sello;
 *  - no se retienen tablas, respuestas ni documentos en el servidor (nada que borrar después);
 *  - un cambio de identidad, ámbito, roles, capacidades o periodo cambia la huella y bloquea la descarga;
 *  - el sello vence (2 horas por omisión); no se vuelve a consultar SQL ni el modelo.
 * Exportar exige assistant.query y reporting.export (la política de SIA distingue consultar de exportar).
 * Criterio conservador: una tabla con datos personales identificables (la misma señal que bloquea los
 * gráficos en el Paso 8.2) no se exporta a Excel ni se incluye en los PDF hasta que exista una
 * política institucional de exportación de esos datos.
 */
'use strict';

const crypto = require('crypto');
const { CAPABILITY } = require('../../infrastructure/auth/capabilities');
const { ExigirCapacidad } = require('../../infrastructure/auth/authorization-policy');
const { ErrorValidacion, ErrorConflicto } = require('../../common/errors');
const { FechaCalendarioLocal } = require('../../common/fecha-local');
const { DecodificarPng } = require('../../common/pdf-presentacion');
const { HuellaAcceso } = require('./memoria-conversacional');
const {
  CrearPdfConversacion, CrearPdfRespuesta, DatosPersonales, MENSAJE_PERSONALES, TieneTabla, TipoVista
} = require('./documento-asistente');
const { CrearLibroResultados } = require('./libro-asistente');

const VERSION_SELLO = 1;
const VIGENCIA_MS = 2 * 60 * 60 * 1000;
const MAX_INTERCAMBIOS = 30;
const MAX_GRAFICO_BASE64 = 3 * 1024 * 1024;
const MAX_PIXELES_GRAFICO = 4000 * 4000;
const MAX_TEXTO_LOCAL = 600;
const MAX_PREGUNTA = 2000;
const MODOS = Object.freeze(['grafico_tabla', 'grafico', 'tabla']);
const ESTADOS = Object.freeze(['exito', 'aclaracion', 'abstencion', 'error_controlado', 'bloqueo_seguridad', 'no_autorizado', 'contexto_invalido']);
const SELLO = /^[A-Za-z0-9_-]{43}$/;

const MENSAJES_ERROR = Object.freeze({
  HTTP_0: 'No fue posible comunicarse con SIA.',
  HTTP_401: 'La sesión no era válida.',
  HTTP_403: 'El perfil no tenía acceso al Asistente de datos.',
  HTTP_409: 'Había otra consulta en curso.',
  HTTP_413: 'La pregunta era demasiado extensa.',
  HTTP_503: 'El Asistente de datos no estaba disponible.',
  HTTP_504: 'El Asistente de datos tardó demasiado en responder; no se mostró ningún resultado.',
  RESPUESTA_INVALIDA: 'La respuesta no pudo interpretarse.'
});

const NO_DISPONIBLE = 'Los datos de esta respuesta ya no están disponibles para descargar. Vuelve a realizar la consulta.';
const NO_VERIFICADO = 'Los datos de la respuesta no pudieron verificarse; no se generó el documento.';

function Objeto(valor) {
  return valor !== null && typeof valor === 'object' && !Array.isArray(valor);
}

/*
  Propósito: contenido exportable de una respuesta (lista blanca). Lo mismo al sellar y al verificar.
  Excluye sql, technical, filas crudas (table.rows/columns/labels) y cualquier campo no listado.
*/
function ContenidoExportable(pregunta, datos) {
  const tabla = Objeto(datos.table) && Objeto(datos.table.display) ? {
    display: datos.table.display,
    row_count: datos.table.row_count,
    truncated: datos.table.truncated === true,
    caption: typeof datos.table.caption === 'string' ? datos.table.caption : '',
    single_value: datos.table.single_value === true
  } : null;
  const autorizacion = Objeto(datos.authorization) ? {
    ambito: typeof datos.authorization.ambito === 'string' ? datos.authorization.ambito : null,
    modo: typeof datos.authorization.modo === 'string' ? datos.authorization.modo : null,
    codigo: typeof datos.authorization.codigo === 'string' ? datos.authorization.codigo : null,
    datos_personales: datos.authorization.datos_personales === true,
    datos_sensibles: datos.authorization.datos_sensibles === true
  } : null;
  const conversacion = Objeto(datos.conversacion) ? {
    id: typeof datos.conversacion.id === 'string' ? datos.conversacion.id : null,
    reiniciada: datos.conversacion.reiniciada === true,
    motivo: typeof datos.conversacion.motivo === 'string' ? datos.conversacion.motivo : null
  } : null;
  return {
    pregunta,
    status: datos.status,
    message: typeof datos.message === 'string' ? datos.message : '',
    consulta_interpretada: typeof datos.consulta_interpretada === 'string' ? datos.consulta_interpretada : null,
    created_at: typeof datos.created_at === 'string' ? datos.created_at : null,
    notes: Array.isArray(datos.notes)
      ? datos.notes.filter(Objeto).map((n) => ({ kind: n.kind, text: n.text }))
      : [],
    table: tabla,
    visualization: Objeto(datos.visualization) ? datos.visualization : null,
    authorization: autorizacion,
    databases: Array.isArray(datos.databases) ? datos.databases.filter((b) => typeof b === 'string') : [],
    conversacion
  };
}

/*
  Propósito: sellar y verificar respuestas del asistente
  Entrada: clave HMAC (32 bytes), huella de política, vigencia y reloj
*/
function CrearSellador({ clave, huellaPolitica = '', vigenciaMs = VIGENCIA_MS, reloj = () => Date.now() }) {
  if (!Buffer.isBuffer(clave) || clave.length < 32) {
    throw new Error('La clave de exportación debe tener al menos 32 bytes.');
  }

  function Firma(emitido, huella, contenido) {
    return crypto.createHmac('sha256', clave)
      .update(JSON.stringify({ v: VERSION_SELLO, e: emitido, h: huella, c: contenido }), 'utf8')
      .digest('base64url');
  }

  function Sellar(acceso, pregunta, datos) {
    const emitido = reloj();
    return {
      sello: Firma(emitido, HuellaAcceso(acceso, huellaPolitica), ContenidoExportable(pregunta, datos)),
      emitido
    };
  }

  /*
    Salida: { contenido, vencida }. Lanza ErrorValidacion si el sello no corresponde (contenido
    alterado o de otro principal o ámbito) y ErrorConflicto si la respuesta venció.
  */
  function Verificar(acceso, pregunta, datos) {
    const exportacion = Objeto(datos) ? datos.exportacion : null;
    if (!Objeto(exportacion) || typeof exportacion.sello !== 'string' || !SELLO.test(exportacion.sello)
      || !Number.isSafeInteger(exportacion.emitido)) {
      throw new ErrorValidacion(NO_VERIFICADO);
    }
    const contenido = ContenidoExportable(pregunta, datos);
    const esperado = Buffer.from(Firma(exportacion.emitido, HuellaAcceso(acceso, huellaPolitica), contenido), 'utf8');
    const recibido = Buffer.from(exportacion.sello, 'utf8');
    if (esperado.length !== recibido.length || !crypto.timingSafeEqual(esperado, recibido)) {
      // Contenido alterado o huella distinta: no se distingue para no ofrecer un oráculo
      throw new ErrorValidacion(NO_VERIFICADO);
    }
    const ahora = reloj();
    const vencida = exportacion.emitido > ahora + 60000 || ahora - exportacion.emitido > vigenciaMs;
    return { contenido, vencida };
  }

  return { Sellar, Verificar };
}

// ---- lectura de solicitudes ------------------------------------------------------------------
function Pregunta(valor) {
  if (typeof valor !== 'string') {
    throw new ErrorValidacion('Falta la pregunta de la respuesta.');
  }
  const pregunta = valor.normalize('NFC').trim();
  if (!pregunta || pregunta.length > MAX_PREGUNTA) {
    throw new ErrorValidacion('La pregunta de la respuesta no es válida.');
  }
  return pregunta;
}

function Vista(valor) {
  if (valor === undefined || valor === null) {
    return null;
  }
  if (!Objeto(valor) || (valor.modo !== 'grafico' && valor.modo !== 'tabla')
    || (valor.tipo !== null && valor.tipo !== undefined && typeof valor.tipo !== 'string')) {
    throw new ErrorValidacion('La presentación indicada no es válida.');
  }
  return { modo: valor.modo, tipo: typeof valor.tipo === 'string' ? valor.tipo : null };
}

function Grafico(valor) {
  if (valor === undefined || valor === null) {
    return null;
  }
  if (typeof valor !== 'string' || valor.length > MAX_GRAFICO_BASE64 || !/^[A-Za-z0-9+/]+={0,2}$/.test(valor)) {
    throw new ErrorValidacion('La imagen del gráfico no es válida.');
  }
  const imagen = DecodificarPng(Buffer.from(valor, 'base64'));
  if (!imagen || imagen.ancho * imagen.alto > MAX_PIXELES_GRAFICO || imagen.ancho < 50 || imagen.alto < 50) {
    throw new ErrorValidacion('La imagen del gráfico no es válida.');
  }
  return imagen;
}

function Datos(valor) {
  if (!Objeto(valor) || !ESTADOS.includes(valor.status)) {
    throw new ErrorValidacion(NO_VERIFICADO);
  }
  return valor;
}

/** Nombre de archivo seguro para Windows con la fecha local real de generación. */
function NombreArchivo(base, extension, generado) {
  return `Asistente de datos - ${base} - ${FechaCalendarioLocal(generado)}.${extension}`;
}

/*
  Propósito: servicio de exportación
  Entrada: sellador, registrador y reloj opcional
*/
function CrearServicioExportacion({ sellador, logger, reloj = () => Date.now() }) {
  const enCurso = new Set();

  function Exigir(acceso) {
    ExigirCapacidad(acceso, CAPABILITY.ASSISTANT_QUERY);
    ExigirCapacidad(acceso, CAPABILITY.REPORTING_EXPORT);
    if (!sellador) {
      throw new ErrorConflicto(NO_DISPONIBLE);
    }
  }

  async function Exclusivo(acceso, trabajo) {
    const clave = acceso.principalId;
    if (enCurso.has(clave)) {
      throw new ErrorConflicto('Ya se está preparando una descarga. Espera a que termine.');
    }
    enCurso.add(clave);
    try {
      return await trabajo();
    } finally {
      enCurso.delete(clave);
    }
  }

  function Registrar(acceso, evento, inicio) {
    if (logger) {
      logger.info('asistente.exportacion', { principalId: acceso.principalId, ...evento, duracionMs: reloj() - inicio });
    }
  }

  /*
    Cuerpo: { formato: 'pdf'|'xlsx', pregunta, datos, vista?, modo?, grafico? }
  */
  async function ExportarRespuesta(acceso, cuerpo) {
    Exigir(acceso);
    if (!Objeto(cuerpo)) {
      throw new ErrorValidacion('La solicitud de descarga no es válida.');
    }
    const formato = cuerpo.formato;
    if (formato !== 'pdf' && formato !== 'xlsx') {
      throw new ErrorValidacion('El formato solicitado no es válido.');
    }
    const pregunta = Pregunta(cuerpo.pregunta);
    const datos = Datos(cuerpo.datos);
    const vista = Vista(cuerpo.vista);
    const modo = cuerpo.modo === undefined ? 'grafico_tabla' : cuerpo.modo;
    if (!MODOS.includes(modo)) {
      throw new ErrorValidacion('El contenido solicitado no es válido.');
    }
    return Exclusivo(acceso, async () => {
      const inicio = reloj();
      const { contenido, vencida } = sellador.Verificar(acceso, pregunta, datos);
      if (vencida) {
        throw new ErrorConflicto(NO_DISPONIBLE);
      }
      const generado = new Date(reloj());
      if (formato === 'xlsx') {
        if (contenido.status !== 'exito' || !TieneTabla(contenido)) {
          throw new ErrorValidacion('No existen resultados tabulares para descargar.');
        }
        if (DatosPersonales(contenido)) {
          throw new ErrorValidacion(MENSAJE_PERSONALES);
        }
        const archivo = await CrearLibroResultados({ contenido, generado });
        Registrar(acceso, { formato, alcance: 'respuesta', filas: contenido.table.display.rows.length, bytes: archivo.length }, inicio);
        return {
          archivo,
          nombre: NombreArchivo('Resultados', 'xlsx', generado),
          tipo: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
        };
      }
      const tipo = TipoVista(contenido, vista);
      const grafico = tipo && modo !== 'tabla' && TieneTabla(contenido) ? Grafico(cuerpo.grafico) : null;
      if (tipo && modo === 'grafico' && !grafico) {
        throw new ErrorValidacion('Falta la imagen del gráfico para la descarga.');
      }
      const archivo = CrearPdfRespuesta({ contenido, vista, grafico, modo: tipo ? modo : 'tabla', generado });
      Registrar(acceso, {
        formato, alcance: 'respuesta', estado: contenido.status, grafico: Boolean(grafico),
        filas: contenido.table ? contenido.table.display.rows.length : 0, bytes: archivo.length
      }, inicio);
      return { archivo, nombre: NombreArchivo('Resultado de consulta', 'pdf', generado), tipo: 'application/pdf' };
    });
  }

  /*
    Cuerpo: { opciones: { tablas, graficos, consideraciones }, entradas: [
      { tipo: 'respuesta', pregunta, datos, vista?, grafico? } | { tipo: 'local', pregunta, mensaje }
      | { tipo: 'error', pregunta, codigo } ] }
  */
  async function ExportarConversacion(acceso, cuerpo) {
    Exigir(acceso);
    if (!Objeto(cuerpo) || !Array.isArray(cuerpo.entradas) || !Objeto(cuerpo.opciones)) {
      throw new ErrorValidacion('La solicitud de descarga no es válida.');
    }
    const { entradas } = cuerpo;
    if (entradas.length === 0) {
      throw new ErrorValidacion('La conversación no tiene intercambios para descargar.');
    }
    if (entradas.length > MAX_INTERCAMBIOS) {
      throw new ErrorValidacion(`La conversación tiene ${entradas.length} intercambios; el documento admite hasta ${MAX_INTERCAMBIOS}. `
        + 'Descarga las respuestas individualmente o inicia una nueva conversación.');
    }
    const opciones = {
      tablas: cuerpo.opciones.tablas !== false,
      graficos: cuerpo.opciones.graficos !== false,
      consideraciones: cuerpo.opciones.consideraciones !== false
    };
    return Exclusivo(acceso, async () => {
      const inicio = reloj();
      const modelo = entradas.map((entrada) => {
        if (!Objeto(entrada)) {
          throw new ErrorValidacion('La solicitud de descarga no es válida.');
        }
        if (entrada.tipo === 'local') {
          if (typeof entrada.mensaje !== 'string' || !entrada.mensaje.trim() || entrada.mensaje.length > MAX_TEXTO_LOCAL) {
            throw new ErrorValidacion('La solicitud de descarga no es válida.');
          }
          return { tipo: 'local', pregunta: Pregunta(entrada.pregunta), mensaje: entrada.mensaje.trim() };
        }
        if (entrada.tipo === 'error') {
          const conocido = typeof entrada.codigo === 'string' && /^(?:HTTP_\d{1,3}|RESPUESTA_INVALIDA)$/.test(entrada.codigo);
          const mensaje = conocido ? (MENSAJES_ERROR[entrada.codigo] || 'No se completó la consulta.') : null;
          if (!mensaje) {
            throw new ErrorValidacion('La solicitud de descarga no es válida.');
          }
          return { tipo: 'error', pregunta: Pregunta(entrada.pregunta), mensaje };
        }
        if (entrada.tipo !== 'respuesta') {
          throw new ErrorValidacion('La solicitud de descarga no es válida.');
        }
        const pregunta = Pregunta(entrada.pregunta);
        const datos = Datos(entrada.datos);
        const vista = Vista(entrada.vista);
        const { contenido, vencida } = sellador.Verificar(acceso, pregunta, datos);
        const tipo = TipoVista(contenido, vista);
        const mostrarGrafico = opciones.graficos && tipo && TieneTabla(contenido) && !(vista && vista.modo === 'tabla');
        const grafico = mostrarGrafico && !vencida ? Grafico(entrada.grafico) : null;
        return { tipo: 'respuesta', contenido, vista, grafico, vencida };
      });
      const ambitos = [...new Set(modelo.filter((e) => e.tipo === 'respuesta' && e.contenido.authorization && e.contenido.authorization.ambito)
        .map((e) => e.contenido.authorization.ambito))];
      const generado = new Date(reloj());
      const archivo = CrearPdfConversacion({ entradas: modelo, opciones, generado, ambito: ambitos.join('; ') || null });
      Registrar(acceso, {
        formato: 'pdf', alcance: 'conversacion', entradas: modelo.length,
        graficos: modelo.filter((e) => e.grafico).length, vencidas: modelo.filter((e) => e.vencida).length, bytes: archivo.length
      }, inicio);
      return { archivo, nombre: NombreArchivo('Conversación', 'pdf', generado), tipo: 'application/pdf' };
    });
  }

  return { ExportarConversacion, ExportarRespuesta };
}

/** Clave del sello derivada de la clave de firma de contextos (no se crea ni se guarda otra clave). */
function DerivarClaveExportacion(clavePrivada) {
  const material = clavePrivada.export({ format: 'der', type: 'pkcs8' });
  return Buffer.from(crypto.hkdfSync('sha256', material, Buffer.from('sia-cencinai', 'utf8'),
    Buffer.from('asistente-exportacion/1', 'utf8'), 32));
}

module.exports = {
  MAX_INTERCAMBIOS,
  VIGENCIA_MS,
  ContenidoExportable,
  CrearSellador,
  CrearServicioExportacion,
  DerivarClaveExportacion,
  NombreArchivo
};
