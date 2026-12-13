/*
 * Autora y responsable del proyecto: Sarah Priscilla Quesada Chaves.
 * Creación: 2026-12-12. Paso 8.3: exportación del Asistente de datos.
 *
 * Composición determinista de los PDF del Asistente de datos (respuesta y conversación) sobre
 * el marco institucional de common/pdf-presentacion (logo, encabezado, pie, numeración y
 * serialización). Solo usa el contenido ya sellado por Node: pregunta, texto de la respuesta,
 * table.display, notas, especificación de gráfico y procedencia. No llama al modelo, no ejecuta
 * SQL, no lee filas crudas ni columnas fuera de display y no incluye SQL ni datos técnicos.
 * Los gráficos llegan como PNG dibujados por la aplicación con la misma especificación y el tipo
 * elegido en pantalla; aquí solo se colocan sin partirlos entre páginas.
 */
'use strict';

const fs = require('fs');
const {
  ANCHO, ALTO, MARGEN, LOGO, MORADO, TINTA, LINEA, FONDO,
  Color, DecodificarPng, Escapar, MarcoPagina, SerializarPdf
} = require('../../common/pdf-presentacion');

const GRIS = [96, 88, 99];
const CEBRA = [251, 249, 246];
const ACENTO = [255, 102, 51];
const SUBTITULO = 'Atención Interdisciplinaria · Asistente de datos';
const SUPERIOR = 100;    // distancia del borde superior a la primera línea
const INFERIOR = 60;     // límite inferior del contenido (encima del pie)
const FUENTE_TABLA = 8.5;
const ALTO_LINEA_TABLA = 11;

// Anchos AFM de Helvetica y Helvetica-Bold (1/1000 em) para los códigos 32 a 126
const HELVETICA = [
  278, 278, 355, 556, 556, 889, 667, 191, 333, 333, 389, 584, 278, 333, 278, 278,
  556, 556, 556, 556, 556, 556, 556, 556, 556, 556, 278, 278, 584, 584, 584, 556,
  1015, 667, 667, 722, 722, 667, 611, 778, 722, 278, 500, 667, 556, 833, 722, 778,
  667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 278, 278, 278, 469, 556,
  333, 556, 556, 500, 556, 556, 278, 556, 556, 222, 222, 500, 222, 833, 556, 556,
  556, 556, 333, 500, 278, 556, 500, 722, 500, 500, 500, 334, 260, 334, 584
];
const HELVETICA_NEGRITA = [
  278, 333, 474, 556, 556, 889, 722, 238, 333, 333, 389, 584, 278, 333, 278, 278,
  556, 556, 556, 556, 556, 556, 556, 556, 556, 556, 333, 333, 584, 584, 584, 611,
  975, 722, 722, 722, 722, 667, 611, 778, 722, 278, 556, 722, 611, 833, 722, 778,
  667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 333, 278, 333, 584, 556,
  333, 556, 611, 556, 611, 556, 333, 611, 611, 278, 278, 556, 278, 889, 611, 611,
  611, 611, 389, 556, 333, 611, 556, 778, 556, 556, 500, 389, 280, 389, 584
];
const ESPECIALES = { '—': 1000, '–': 556, '…': 1000, '•': 350, '«': 556, '»': 556, '¿': 611, '¡': 333, '°': 400, '·': 278, '€': 556 };

// F1 Helvetica, F2 Helvetica-Bold, F3 Helvetica-Oblique, F4 Helvetica-BoldOblique
const FUENTES_EXTRA = ['Helvetica-Oblique', 'Helvetica-BoldOblique'];
const NEGRITA = new Set(['F2', 'F4']);

const TITULOS_ESTADO = Object.freeze({
  aclaracion: 'Se necesita precisar la pregunta',
  abstencion: 'No es posible responder con los datos disponibles',
  no_autorizado: 'Consulta no autorizada',
  bloqueo_seguridad: 'La consulta no se ejecutó',
  contexto_invalido: 'No se pudo verificar la autorización',
  error_controlado: 'No se completó la consulta'
});

const MOTIVOS_REINICIO = Object.freeze({
  expirada: 'La conversación anterior expiró por inactividad',
  permisos_cambiados: 'Los permisos o el ámbito cambiaron',
  ajena: 'La conversación anterior no estaba disponible'
});

const NOMBRES_TIPO = Object.freeze({
  bar_h: 'barras', bar_v: 'columnas', line: 'líneas', donut: 'anillos',
  grouped_h: 'barras agrupadas', grouped_v: 'columnas agrupadas', stacked_v: 'columnas apiladas'
});

const BASES = Object.freeze({ SIA_CENCINAI: 'SIA-CENCINAI', SIDINACC_LOCAL: 'SIDINACC' });

const NOTA_USO = 'Documento generado por el Asistente de datos a partir de la respuesta presentada en SIA. '
  + 'No constituye una certificación oficial de los datos. Gestiónelo conforme a las políticas '
  + 'institucionales de información.';
const MENSAJE_PERSONALES = 'Esta respuesta contiene datos personales identificables. Su exportación está pendiente de una '
  + 'política institucional; los datos pueden consultarse en pantalla con los controles de SIA.';
const NOTA_CONSIDERACIONES = 'El Asistente de datos las declaró al construir la consulta. '
  + 'No son datos institucionales verificados.';

let logoCache;
function Logo() {
  if (logoCache === undefined) {
    logoCache = fs.existsSync(LOGO) ? DecodificarPng(fs.readFileSync(LOGO)) : null;
  }
  return logoCache;
}

// ---- medición y texto ------------------------------------------------------------------------
function Base(caracter) {
  return caracter.normalize('NFD').replace(/[̀-ͯ]/g, '');
}

function AnchoCaracter(caracter, negrita) {
  if (ESPECIALES[caracter]) {
    return ESPECIALES[caracter];
  }
  let codigo = caracter.codePointAt(0);
  if (codigo < 32 || codigo > 126) {
    const base = Base(caracter);
    codigo = base.length === 1 ? base.codePointAt(0) : 63;
  }
  if (codigo < 32 || codigo > 126) {
    codigo = 63;
  }
  return (negrita ? HELVETICA_NEGRITA : HELVETICA)[codigo - 32];
}

/** Ancho en puntos de un texto con la fuente y el tamaño indicados. */
function Medir(texto, fuente, tamano) {
  const negrita = NEGRITA.has(fuente);
  let total = 0;
  for (const caracter of String(texto)) {
    total += AnchoCaracter(caracter, negrita);
  }
  return (total / 1000) * tamano;
}

/** Valor de celda como se ve en pantalla: faltante con raya, números con formato de Costa Rica. */
function ValorVisible(valor) {
  if (valor === null || valor === undefined || valor === '') {
    return '—';
  }
  if (typeof valor === 'number') {
    return valor.toLocaleString('es-CR');
  }
  if (typeof valor === 'boolean') {
    return valor ? 'Sí' : 'No';
  }
  return String(valor);
}

/** Énfasis de Markdown (**negrita**, *cursiva*) en tramos; el resto se conserva como texto. */
function Tramos(texto, fuente = 'F1') {
  const cursiva = fuente === 'F2' ? 'F4' : 'F3';
  const negrita = fuente === 'F3' ? 'F4' : 'F2';
  const tramos = [];
  const patron = /\*\*(.+?)\*\*|\*(.+?)\*/g;
  let ultimo = 0;
  let coincidencia;
  while ((coincidencia = patron.exec(texto)) !== null) {
    if (coincidencia.index > ultimo) {
      tramos.push({ texto: texto.slice(ultimo, coincidencia.index), fuente });
    }
    tramos.push(coincidencia[1] !== undefined
      ? { texto: coincidencia[1], fuente: negrita }
      : { texto: coincidencia[2], fuente: cursiva });
    ultimo = patron.lastIndex;
  }
  if (ultimo < texto.length) {
    tramos.push({ texto: texto.slice(ultimo), fuente });
  }
  return tramos;
}

/** Bloques de párrafo y listas desde el texto de la respuesta (mismo criterio que la pantalla). */
function BloquesMarkdown(texto) {
  const lineas = String(texto || '').replace(/\r\n/g, '\n').split('\n');
  const bloques = [];
  let actual = null;
  const cerrar = () => {
    if (actual) {
      bloques.push(actual);
      actual = null;
    }
  };
  for (const cruda of lineas) {
    const linea = cruda.trimEnd();
    const vineta = /^\s*[-*•]\s+(.*)$/.exec(linea);
    const numerada = /^\s*\d+[.)]\s+(.*)$/.exec(linea);
    if (!linea.trim()) {
      cerrar();
    } else if (vineta || numerada) {
      const tipo = vineta ? 'ul' : 'ol';
      if (!actual || actual.tipo !== tipo) {
        cerrar();
        actual = { tipo, lineas: [] };
      }
      actual.lineas.push((vineta || numerada)[1]);
    } else {
      if (!actual || actual.tipo !== 'p') {
        cerrar();
        actual = { tipo: 'p', lineas: [] };
      }
      actual.lineas.push(linea.replace(/^#{1,6}\s+/, ''));
    }
  }
  cerrar();
  return bloques;
}

/** Texto sin marcas de énfasis. */
function TextoPlano(texto) {
  return String(texto || '').replace(/\*\*(.+?)\*\*/g, '$1').replace(/\*(.+?)\*/g, '$1');
}

/** Corta una palabra que no cabe en el ancho, carácter por carácter (nunca se pierde texto). */
function CortarPalabra(palabra, fuente, tamano, ancho) {
  const piezas = [];
  let actual = '';
  for (const caracter of palabra) {
    if (actual && Medir(actual + caracter, fuente, tamano) > ancho) {
      piezas.push(actual);
      actual = caracter;
    } else {
      actual += caracter;
    }
  }
  if (actual) {
    piezas.push(actual);
  }
  return piezas;
}

/**
 * Reparte tramos en líneas de un ancho máximo. Cada línea es una lista de tramos.
 */
function PartirTramos(tramos, tamano, ancho) {
  const palabras = [];
  for (const tramo of tramos) {
    const partes = String(tramo.texto).replace(/[\u00A0\u202F\u2009]/g, ' ').split(/(\s+)/);
    for (const parte of partes) {
      if (!parte) {
        continue;
      }
      if (/^\s+$/.test(parte)) {
        palabras.push({ espacio: true, fuente: tramo.fuente });
      } else {
        palabras.push({ texto: parte, fuente: tramo.fuente });
      }
    }
  }
  const lineas = [];
  let linea = [];
  let usado = 0;
  let espacioPendiente = null;
  const cerrar = () => {
    lineas.push(linea);
    linea = [];
    usado = 0;
    espacioPendiente = null;
  };
  for (const palabra of palabras) {
    if (palabra.espacio) {
      if (linea.length) {
        espacioPendiente = palabra.fuente;
      }
      continue;
    }
    const anchoEspacio = espacioPendiente ? Medir(' ', espacioPendiente, tamano) : 0;
    const anchoPalabra = Medir(palabra.texto, palabra.fuente, tamano);
    if (linea.length && usado + anchoEspacio + anchoPalabra > ancho) {
      cerrar();
    }
    if (anchoPalabra > ancho) {
      const piezas = CortarPalabra(palabra.texto, palabra.fuente, tamano, ancho);
      piezas.forEach((pieza, indice) => {
        if (indice > 0) {
          cerrar();
        }
        linea.push({ texto: pieza, fuente: palabra.fuente });
        usado = Medir(pieza, palabra.fuente, tamano);
      });
      espacioPendiente = null;
      continue;
    }
    if (linea.length && espacioPendiente) {
      linea.push({ texto: ' ', fuente: espacioPendiente });
      usado += anchoEspacio;
    }
    linea.push({ texto: palabra.texto, fuente: palabra.fuente });
    usado += anchoPalabra;
    espacioPendiente = null;
  }
  if (linea.length || lineas.length === 0) {
    lineas.push(linea);
  }
  // Tramos contiguos con la misma fuente se unen: un operador de texto por tramo de estilo
  return lineas.map((tramos) => tramos.reduce((unidos, tramo) => {
    const ultimo = unidos[unidos.length - 1];
    if (ultimo && ultimo.fuente === tramo.fuente) {
      ultimo.texto += tramo.texto;
    } else {
      unidos.push({ ...tramo });
    }
    return unidos;
  }, []));
}

// ---- lienzo con páginas ----------------------------------------------------------------------
function CrearLienzo() {
  const logo = Logo();
  const imagenes = [logo].filter(Boolean);
  const paginas = [];
  let pagina = null;
  let y = 0;
  let orientacion = 'vertical';
  let volverVertical = false;

  function Nueva(nueva = orientacion) {
    orientacion = nueva;
    const horizontal = nueva === 'horizontal';
    pagina = { ancho: horizontal ? ALTO : ANCHO, alto: horizontal ? ANCHO : ALTO, comandos: [] };
    paginas.push(pagina);
    y = pagina.alto - SUPERIOR;
  }

  function AnchoUtil() {
    return pagina.ancho - MARGEN * 2;
  }

  function Asegurar(alto) {
    if (volverVertical) {
      volverVertical = false;
      Nueva('vertical');
      return;
    }
    if (y - alto < INFERIOR) {
      Nueva(orientacion);
    }
  }

  function Restante() {
    return y - INFERIOR;
  }

  function Alto() {
    return pagina.alto - SUPERIOR - INFERIOR;
  }

  function Op(...comandos) {
    pagina.comandos.push(...comandos);
  }

  function LineaTramos(linea, x, base, tamano, color) {
    let cursor = x;
    const ops = ['BT', Color('rg', color || TINTA)];
    for (const tramo of linea) {
      ops.push(`/${tramo.fuente} ${tamano} Tf`, `1 0 0 1 ${cursor.toFixed(2)} ${base.toFixed(2)} Tm`,
        `(${Escapar(tramo.texto)}) Tj`);
      cursor += Medir(tramo.texto, tramo.fuente, tamano);
    }
    ops.push('ET');
    Op(...ops);
  }

  /** Párrafo con tramos; devuelve el alto ocupado. */
  function Parrafo(tramos, opciones = {}) {
    const tamano = opciones.tamano || 10;
    const interlineado = opciones.interlineado || tamano * 1.4;
    const sangria = opciones.sangria || 0;
    const ancho = (opciones.ancho || AnchoUtil()) - sangria;
    const lineas = PartirTramos(tramos, tamano, ancho);
    lineas.forEach((linea, indice) => {
      Asegurar(interlineado);
      if (indice === 0 && opciones.vineta) {
        LineaTramos([{ texto: opciones.vineta, fuente: 'F1' }], MARGEN + sangria - 12, y - tamano, tamano, opciones.color);
      }
      LineaTramos(linea, MARGEN + sangria, y - tamano, tamano, opciones.color);
      y -= interlineado;
    });
    y -= opciones.despues === undefined ? 4 : opciones.despues;
  }

  function AltoParrafo(tramos, tamano, sangria = 0) {
    return PartirTramos(tramos, tamano, AnchoUtil() - sangria).length * tamano * 1.4 + 4;
  }

  function Texto(texto, opciones = {}) {
    Parrafo([{ texto: String(texto), fuente: opciones.fuente || 'F1' }], opciones);
  }

  function Markdown(texto, opciones = {}) {
    const tamano = opciones.tamano || 10;
    for (const bloque of BloquesMarkdown(texto)) {
      if (bloque.tipo === 'p') {
        bloque.lineas.forEach((linea, indice) => {
          Parrafo(Tramos(linea), { tamano, despues: indice === bloque.lineas.length - 1 ? 5 : 0 });
        });
      } else {
        bloque.lineas.forEach((linea, indice) => {
          Parrafo(Tramos(linea), {
            tamano, sangria: 16, vineta: bloque.tipo === 'ul' ? '•' : `${indice + 1}.`, despues: 2
          });
        });
        y -= 3;
      }
    }
  }

  function Espacio(alto) {
    y -= alto;
  }

  function Titulo(texto, antetitulo) {
    Asegurar(60);
    if (antetitulo) {
      Texto(antetitulo, { tamano: 9.5, fuente: 'F2', color: GRIS, despues: 0 });
    }
    Texto(texto, { tamano: 17, fuente: 'F2', color: MORADO, despues: 6 });
  }

  /** Encabezado de sección; se mantiene con el primer bloque que le sigue. */
  function Seccion(texto, siguiente = 40) {
    Asegurar(30 + siguiente);
    y -= 6;
    Texto(texto, { tamano: 12, fuente: 'F2', color: MORADO, despues: 0 });
    Op(Color('RG', MORADO), '0.8 w', `${MARGEN} ${(y - 1).toFixed(2)} m ${MARGEN + 56} ${(y - 1).toFixed(2)} l S`);
    y -= 10;
  }

  function Etiqueta(texto, siguiente = 16) {
    Asegurar(14 + siguiente);
    Texto(texto, { tamano: 9, fuente: 'F2', color: MORADO, despues: 1 });
  }

  /** Pares dato/valor alineados, sin bordes. */
  function Metadatos(pares) {
    const anchoEtiqueta = 132;
    for (const [etiqueta, valor] of pares) {
      if (valor === null || valor === undefined || valor === '') {
        continue;
      }
      const lineas = PartirTramos([{ texto: String(valor), fuente: 'F1' }], 9.5, AnchoUtil() - anchoEtiqueta);
      Asegurar(lineas.length * 13 + 2);
      LineaTramos([{ texto: etiqueta, fuente: 'F2' }], MARGEN, y - 9.5, 9.5, GRIS);
      lineas.forEach((linea) => {
        LineaTramos(linea, MARGEN + anchoEtiqueta, y - 9.5, 9.5);
        y -= 13;
      });
      y -= 2;
    }
    y -= 4;
    Op(Color('RG', LINEA), '0.6 w', `${MARGEN} ${y.toFixed(2)} m ${(MARGEN + AnchoUtil()).toFixed(2)} ${y.toFixed(2)} l S`);
    y -= 6;
  }

  /** Cifra principal en un recuadro discreto. */
  function ValorDestacado(etiqueta, valor) {
    const lineasEtiqueta = PartirTramos([{ texto: etiqueta, fuente: 'F1' }], 9.5, AnchoUtil() - 28);
    const alto = 26 + lineasEtiqueta.length * 13 + 26;
    Asegurar(alto + 8);
    const base = y - alto;
    Op(Color('rg', FONDO), `${MARGEN} ${base.toFixed(2)} ${AnchoUtil().toFixed(2)} ${alto.toFixed(2)} re`, 'f',
      Color('rg', MORADO), `${MARGEN} ${base.toFixed(2)} 3 ${alto.toFixed(2)} re`, 'f');
    let cursor = y - 12;
    for (const linea of lineasEtiqueta) {
      LineaTramos(linea, MARGEN + 14, cursor - 9.5, 9.5, GRIS);
      cursor -= 13;
    }
    LineaTramos([{ texto: valor, fuente: 'F2' }], MARGEN + 14, cursor - 24, 24, MORADO);
    y = base - 10;
  }

  /** Aviso con barra lateral (advertencias, alcance, truncamiento). */
  function Aviso(texto, opciones = {}) {
    const tamano = opciones.tamano || 9.5;
    const tramos = opciones.etiqueta
      ? [{ texto: `${opciones.etiqueta} `, fuente: 'F2' }, ...Tramos(texto)]
      : Tramos(texto);
    const lineas = PartirTramos(tramos, tamano, AnchoUtil() - 16);
    const interlineado = tamano * 1.4;
    const alto = lineas.length * interlineado + 8;
    if (alto <= Alto()) {
      Asegurar(alto + 4);
    }
    const color = opciones.color || ACENTO;
    let inicio = y;
    lineas.forEach((linea) => {
      if (y - interlineado < INFERIOR) {
        Op(Color('rg', color), `${MARGEN} ${(y).toFixed(2)} 2.5 ${(inicio - y).toFixed(2)} re`, 'f');
        Nueva(orientacion);
        inicio = y;
      }
      LineaTramos(linea, MARGEN + 12, y - tamano - 3, tamano, opciones.colorTexto);
      y -= interlineado;
    });
    y -= 8;
    Op(Color('rg', color), `${MARGEN} ${(y + 2).toFixed(2)} 2.5 ${(inicio - y - 2).toFixed(2)} re`, 'f');
    y -= 4;
  }

  function Nota(texto, opciones = {}) {
    Texto(texto, { tamano: opciones.tamano || 8.5, color: GRIS, fuente: opciones.fuente || 'F1', despues: opciones.despues === undefined ? 3 : opciones.despues });
  }

  function Separador() {
    Asegurar(20);
    y -= 6;
    Op(Color('RG', LINEA), '0.8 w', `${MARGEN} ${y.toFixed(2)} m ${(MARGEN + AnchoUtil()).toFixed(2)} ${y.toFixed(2)} l S`);
    y -= 14;
  }

  /**
   * Imagen completa en una sola página (nunca se divide). titulo y notas acompañan a la imagen.
   */
  function Imagen(imagen, opciones = {}) {
    const indice = imagenes.length;
    imagenes.push(imagen);
    const altoTitulo = opciones.titulo ? AltoParrafo([{ texto: opciones.titulo, fuente: 'F2' }], 10) : 0;
    const maximoPagina = Alto() - altoTitulo - 30;
    let ancho = Math.min(AnchoUtil(), opciones.anchoMaximo || AnchoUtil());
    let alto = (ancho * imagen.alto) / imagen.ancho;
    if (alto > maximoPagina) {
      alto = maximoPagina;
      ancho = (alto * imagen.ancho) / imagen.alto;
    }
    Asegurar(altoTitulo + alto + 12);
    if (opciones.titulo) {
      Texto(opciones.titulo, { tamano: 10, fuente: 'F2', despues: 2 });
    }
    const x = MARGEN + (AnchoUtil() - ancho) / 2;
    const inferior = y - alto;
    Op('q', `${ancho.toFixed(2)} 0 0 ${alto.toFixed(2)} ${x.toFixed(2)} ${inferior.toFixed(2)} cm`, `/Im${indice} Do`, 'Q',
      Color('RG', LINEA), '0.5 w', `${x.toFixed(2)} ${inferior.toFixed(2)} ${ancho.toFixed(2)} ${alto.toFixed(2)} re`, 'S');
    y = inferior - 8;
  }

  /**
   * Anchos de columna: natural si cabe; si no, mínimo legible más reparto. Decide la orientación.
   * Devuelve null si ni en horizontal se puede presentar con legibilidad.
   */
  function PlanTabla(columnas, filas) {
    const naturales = [];
    const minimos = [];
    columnas.forEach((columna, indice) => {
      // El encabezado puede partirse en líneas antes que los valores: aporta solo su palabra más larga
      let palabra = Math.max(...String(columna).split(/\s+/).map((p) => Medir(p, 'F2', FUENTE_TABLA)));
      let maximo = palabra;
      for (const fila of filas) {
        const texto = fila[indice];
        maximo = Math.max(maximo, Medir(texto, 'F1', FUENTE_TABLA));
        for (const parte of texto.split(/\s+/)) {
          palabra = Math.max(palabra, Medir(parte, 'F1', FUENTE_TABLA));
        }
      }
      naturales.push(Math.min(maximo, 230) + 10);
      minimos.push(Math.max(Math.min(palabra, 110), 30) + 10);
    });
    const suma = (lista) => lista.reduce((t, v) => t + v, 0);
    const vertical = ANCHO - MARGEN * 2;
    const horizontal = ALTO - MARGEN * 2;
    const repartir = (util) => {
      const natural = suma(naturales);
      if (natural <= util) {
        return naturales.map((v) => (v * util) / natural);
      }
      const holgura = util - suma(minimos);
      const extra = suma(naturales) - suma(minimos);
      return minimos.map((m, i) => m + (extra > 0 ? ((naturales[i] - minimos[i]) * holgura) / extra : 0));
    };
    if (suma(naturales) <= vertical * 1.12 && suma(minimos) <= vertical) {
      return { orientacion: 'vertical', anchos: repartir(vertical) };
    }
    if (suma(minimos) <= vertical && columnas.length <= 4) {
      return { orientacion: 'vertical', anchos: repartir(vertical) };
    }
    if (suma(minimos) <= horizontal) {
      return { orientacion: 'horizontal', anchos: repartir(horizontal) };
    }
    return null;
  }

  /**
   * Tabla con encabezado repetido en cada página; las filas no se cortan entre páginas.
   * columnas: encabezados; filas: textos ya formateados; numericas: índices alineados a la derecha.
   * Devuelve false si no cabe con legibilidad (el llamador lo informa).
   */
  function Tabla(columnas, filas, opciones = {}) {
    const plan = PlanTabla(columnas, filas);
    if (!plan) {
      return false;
    }
    const anteriorOrientacion = orientacion;
    const anchosPlan = plan.anchos;
    const altoFila = (fila, fuente) => Math.max(...fila.map((valor, i) => (
      PartirTramos([{ texto: valor, fuente }], FUENTE_TABLA, anchosPlan[i] - 10).length))) * ALTO_LINEA_TABLA + 8;
    const altoTotal = altoFila(columnas, 'F2') + filas.reduce((t, fila) => t + altoFila(fila, 'F1'), 0) + 60;
    // Una tabla que cabe en una página no se parte: si no cabe en lo que queda, empieza en la siguiente
    if (plan.orientacion === orientacion && altoTotal <= Alto() && altoTotal > Restante()) {
      Nueva(orientacion);
    }
    if (plan.orientacion === 'horizontal' && orientacion !== 'horizontal') {
      Nueva('horizontal');
      if (opciones.encabezado) {
        opciones.encabezado();
      }
      Nota('Tabla en página horizontal por su número de columnas.', { despues: 4 });
    } else if (opciones.encabezado) {
      opciones.encabezado();
    }
    const numericas = opciones.numericas || new Set();
    const anchos = plan.anchos;
    const celdas = (fila, fuente) => fila.map((valor, i) => PartirTramos([{ texto: valor, fuente }], FUENTE_TABLA, anchos[i] - 10));
    const encabezado = celdas(columnas, 'F2');
    const altoEncabezado = Math.max(...encabezado.map((l) => l.length)) * ALTO_LINEA_TABLA + 8;

    function DibujarFila(lineasCeldas, alto, tipo, indiceFila) {
      let x = MARGEN;
      const base = y - alto;
      if (tipo === 'encabezado') {
        Op(Color('rg', FONDO), `${MARGEN} ${base.toFixed(2)} ${(anchos.reduce((t, v) => t + v, 0)).toFixed(2)} ${alto.toFixed(2)} re`, 'f');
      } else if (indiceFila % 2 === 1) {
        Op(Color('rg', CEBRA), `${MARGEN} ${base.toFixed(2)} ${(anchos.reduce((t, v) => t + v, 0)).toFixed(2)} ${alto.toFixed(2)} re`, 'f');
      }
      lineasCeldas.forEach((lineas, i) => {
        lineas.forEach((linea, n) => {
          const anchoLinea = linea.reduce((t, tramo) => t + Medir(tramo.texto, tramo.fuente, FUENTE_TABLA), 0);
          const xTexto = numericas.has(i) ? x + anchos[i] - 5 - anchoLinea : x + 5;
          LineaTramos(linea, xTexto, y - 4 - FUENTE_TABLA - n * ALTO_LINEA_TABLA + 1.5, FUENTE_TABLA,
            tipo === 'encabezado' ? MORADO : TINTA);
        });
        x += anchos[i];
      });
      const total = anchos.reduce((t, v) => t + v, 0);
      Op(Color('RG', tipo === 'encabezado' ? MORADO : LINEA), tipo === 'encabezado' ? '0.9 w' : '0.4 w',
        `${MARGEN} ${base.toFixed(2)} m ${(MARGEN + total).toFixed(2)} ${base.toFixed(2)} l S`);
      y = base;
    }

    Asegurar(altoEncabezado + ALTO_LINEA_TABLA + 10);
    DibujarFila(encabezado, altoEncabezado, 'encabezado', 0);
    filas.forEach((fila, indice) => {
      const lineas = celdas(fila, 'F1');
      const alto = Math.max(...lineas.map((l) => l.length)) * ALTO_LINEA_TABLA + 8;
      if (y - alto < INFERIOR) {
        Nueva(orientacion);
        Nota(`${opciones.titulo || 'Tabla'} (continuación)`, { despues: 3 });
        DibujarFila(encabezado, altoEncabezado, 'encabezado', 0);
      }
      DibujarFila(lineas, alto, 'fila', indice);
    });
    y -= 6;
    if (opciones.pie) {
      Nota(opciones.pie);
    }
    if (plan.orientacion === 'horizontal' && anteriorOrientacion !== 'horizontal') {
      volverVertical = true;
    }
    return true;
  }

  function Terminar() {
    const total = paginas.length;
    return SerializarPdf(
      paginas.map((p, indice) => {
        const marco = MarcoPagina(indice, total, logo, { ancho: p.ancho, alto: p.alto, subtitulo: SUBTITULO });
        return { ancho: p.ancho, alto: p.alto, comandos: [...marco.encabezado, ...p.comandos, ...marco.pie] };
      }),
      imagenes,
      { fuentes: FUENTES_EXTRA }
    );
  }

  Nueva('vertical');
  return {
    Aviso, Espacio, Etiqueta, Imagen, Markdown, Metadatos, Nota, Parrafo, Seccion, Separador, Tabla,
    Terminar, Texto, Titulo, ValorDestacado, Restante, get paginas() { return paginas.length; }
  };
}

// ---- modelo de la respuesta ------------------------------------------------------------------
function Notas(contenido) {
  const lista = Array.isArray(contenido.notes) ? contenido.notes : [];
  return {
    advertencias: lista.filter((n) => n && n.kind === 'advertencia' && typeof n.text === 'string'),
    ambito: lista.filter((n) => n && n.kind === 'ambito' && typeof n.text === 'string'),
    consideraciones: lista.filter((n) => n && (n.kind === 'interpretacion' || n.kind === 'supuesto') && typeof n.text === 'string')
  };
}

function ValorUnico(tabla) {
  if (!tabla || !tabla.single_value || !tabla.display || tabla.display.rows.length !== 1) {
    return null;
  }
  const columna = tabla.display.columns[0];
  return { etiqueta: columna, valor: tabla.display.rows[0][columna] };
}

function ColumnasNumericas(display) {
  const numericas = new Set();
  display.columns.forEach((columna, indice) => {
    const valores = display.rows.map((fila) => fila[columna]).filter((v) => v !== null && v !== undefined && v !== '');
    if (valores.length > 0 && valores.every((v) => typeof v === 'number')) {
      numericas.add(indice);
    }
  });
  return numericas;
}

function FilasTexto(display) {
  return display.rows.map((fila) => display.columns.map((columna) => ValorVisible(fila[columna])));
}

/** Fecha y hora de Costa Rica para presentación: 12/12/2026 18:30. */
function FechaHoraCR(instante) {
  const fecha = instante instanceof Date ? instante : new Date(instante);
  if (Number.isNaN(fecha.getTime())) {
    return null;
  }
  const partes = Object.fromEntries(new Intl.DateTimeFormat('en-GB', {
    timeZone: 'America/Costa_Rica', year: 'numeric', month: '2-digit', day: '2-digit',
    hour: '2-digit', minute: '2-digit', hourCycle: 'h23'
  }).formatToParts(fecha).map((p) => [p.type, p.value]));
  return `${partes.day}/${partes.month}/${partes.year} ${partes.hour}:${partes.minute}`;
}

function Fuentes(contenido) {
  const bases = Array.isArray(contenido.databases) ? contenido.databases.filter((b) => typeof b === 'string') : [];
  return bases.map((b) => BASES[b] || b).join(' y ');
}

function FilasTextoResumen(tabla) {
  if (!tabla) {
    return null;
  }
  const n = Number.isInteger(tabla.row_count) ? tabla.row_count : tabla.display.rows.length;
  return `${n.toLocaleString('es-CR')}${tabla.truncated ? ' (resultado parcial: limitado a las filas mostradas)' : ''}`;
}

function TipoVista(contenido, vista) {
  const especificacion = contenido.visualization;
  if (!especificacion || !especificacion.eligible) {
    return null;
  }
  return vista && vista.tipo && especificacion.alternatives.includes(vista.tipo) ? vista.tipo : especificacion.type;
}

/**
 * true si la tabla presenta datos personales identificables: la especificación del Paso 8.2 lo
 * declaró (PERSONAL_DATA) o, sin especificación utilizable, la autorización marcó datos personales
 * o sensibles. Criterio conservador mientras no exista una política de exportación de esos datos.
 */
function DatosPersonales(contenido) {
  const especificacion = contenido.visualization;
  if (especificacion && especificacion.reason === 'PERSONAL_DATA') {
    return true;
  }
  const autorizacion = contenido.authorization || {};
  const sinEspecificacion = !especificacion || especificacion.reason === 'ERROR';
  return sinEspecificacion && (autorizacion.datos_personales === true || autorizacion.datos_sensibles === true);
}

function TieneTabla(contenido) {
  const tabla = contenido.table;
  return Boolean(tabla && tabla.display && Array.isArray(tabla.display.rows) && tabla.display.rows.length > 0 && !ValorUnico(tabla));
}

/**
 * Cuerpo de una respuesta (común a la descarga individual y a cada intercambio de la conversación).
 * opciones: grafico (imagen decodificada o null), incluirGrafico, incluirTabla, incluirConsideraciones,
 * individual (secciones con título) y vista ({ modo, tipo }).
 */
function DibujarRespuesta(lienzo, contenido, opciones) {
  const individual = opciones.individual === true;
  const encabezado = (texto, siguiente) => (individual ? lienzo.Seccion(texto, siguiente) : lienzo.Etiqueta(texto, siguiente));
  const { advertencias, ambito, consideraciones } = Notas(contenido);
  const tabla = contenido.table;
  const conversacion = contenido.conversacion;
  if (conversacion && conversacion.reiniciada) {
    const motivo = MOTIVOS_REINICIO[conversacion.motivo] || 'La conversación anterior no estaba disponible';
    lienzo.Aviso(`${motivo}; esta pregunta se respondió sin el contexto anterior.`, { color: MORADO });
  }
  if (contenido.status !== 'exito') {
    encabezado('Respuesta', 30);
    lienzo.Texto(TITULOS_ESTADO[contenido.status] || 'Respuesta del Asistente de datos',
      { tamano: 10.5, fuente: 'F2', despues: 3 });
    lienzo.Markdown(contenido.message);
    if (contenido.status === 'no_autorizado' || contenido.status === 'bloqueo_seguridad') {
      lienzo.Nota('La consulta no se ejecutó; no hay resultados asociados.');
    }
    for (const nota of [...advertencias, ...ambito]) {
      lienzo.Aviso(nota.text, { etiqueta: nota.kind === 'advertencia' ? 'Advertencia:' : null, color: nota.kind === 'advertencia' ? ACENTO : MORADO });
    }
    return;
  }
  if (contenido.consulta_interpretada && !individual) {
    lienzo.Etiqueta('Consulta interpretada');
    lienzo.Texto(contenido.consulta_interpretada, { tamano: 9.5, color: GRIS });
  }
  const unico = ValorUnico(tabla);
  const especificacion = contenido.visualization;
  encabezado('Respuesta', unico ? 80 : 30);
  if (unico) {
    lienzo.ValorDestacado(unico.etiqueta, ValorVisible(unico.valor));
  }
  lienzo.Markdown(contenido.message);
  const tipo = TipoVista(contenido, opciones.vista);
  const hayTabla = TieneTabla(contenido);
  const personales = hayTabla && DatosPersonales(contenido);
  const graficoIncluido = Boolean(hayTabla && !personales && tipo && opciones.incluirGrafico && opciones.grafico);
  const tablaIncluida = Boolean(hayTabla && !personales && opciones.incluirTabla);
  if (especificacion && especificacion.requested_rejected && especificacion.requested_rejected.message && graficoIncluido) {
    lienzo.Aviso(especificacion.requested_rejected.message, { color: MORADO });
  }
  if (especificacion && !especificacion.eligible && especificacion.message && (hayTabla || unico)) {
    lienzo.Aviso(especificacion.message, { color: MORADO });
  }
  if (graficoIncluido) {
    encabezado('Gráfico', 120);
    lienzo.Imagen(opciones.grafico, { titulo: especificacion.title });
    for (const nota of especificacion.notes || []) {
      lienzo.Nota(nota);
    }
    lienzo.Nota(`Gráfico de ${NOMBRES_TIPO[tipo] || 'barras'}${especificacion.is_partial ? '. Resultado parcial' : ''}. ${tabla.caption || ''}`.trim(), { despues: 6 });
  }
  if (tablaIncluida) {
    const tituloTabla = graficoIncluido ? 'Tabla de valores' : 'Tabla de resultados';
    const columnas = tabla.display.columns;
    const ok = lienzo.Tabla(columnas, FilasTexto(tabla.display), {
      numericas: ColumnasNumericas(tabla.display),
      titulo: tituloTabla,
      encabezado: () => encabezado(tituloTabla, 50),
      pie: tabla.caption || ''
    });
    if (!ok) {
      encabezado(tituloTabla, 30);
      lienzo.Aviso(`La tabla tiene ${columnas.length} columnas y no puede presentarse completa con legibilidad en el PDF. `
        + 'Descargue los datos en Excel desde esta respuesta para consultarla completa.', { color: ACENTO });
    }
  } else if (personales) {
    lienzo.Aviso(`${MENSAJE_PERSONALES} La tabla (${tabla.display.rows.length} filas) no se incluye en este documento.`,
      { etiqueta: 'Tabla no incluida:', color: ACENTO });
  } else if (hayTabla) {
    const n = tabla.display.rows.length;
    lienzo.Nota(graficoIncluido
      ? `La tabla de valores (${n} ${n === 1 ? 'fila' : 'filas'}) no se incluyó por la configuración de la descarga.`
      : `La tabla de resultados (${n} ${n === 1 ? 'fila' : 'filas'}) no se incluyó por la configuración de la descarga; los datos pueden descargarse en Excel desde la respuesta.`);
  }
  if (hayTabla && tabla.truncated) {
    lienzo.Aviso('Resultado parcial: la consulta devolvió más filas de las que se presentan. '
      + 'Este documento no representa todos los registros.', { etiqueta: 'Advertencia:', color: ACENTO });
  }
  if (advertencias.length || ambito.length) {
    if (individual) {
      lienzo.Seccion('Advertencias y alcance', 30);
    }
    for (const nota of advertencias) {
      lienzo.Aviso(nota.text, { etiqueta: 'Advertencia:', color: ACENTO });
    }
    for (const nota of ambito) {
      lienzo.Aviso(nota.text, { color: MORADO });
    }
  }
  if (opciones.incluirConsideraciones && consideraciones.length) {
    encabezado('Consideraciones de la consulta', 40);
    lienzo.Nota(NOTA_CONSIDERACIONES, { fuente: 'F3', despues: 4 });
    for (const nota of consideraciones) {
      lienzo.Parrafo([{ texto: nota.kind === 'supuesto' ? 'Supuesto: ' : 'Interpretación: ', fuente: 'F2' }, ...Tramos(nota.text)],
        { tamano: 9.5, sangria: 16, vineta: '•', despues: 2 });
    }
    lienzo.Espacio(3);
  }
}

/**
 * PDF de una respuesta. modo: grafico_tabla | grafico | tabla.
 */
function CrearPdfRespuesta({ contenido, vista, grafico, modo, generado }) {
  const lienzo = CrearLienzo();
  lienzo.Titulo('Resultado de consulta — Asistente de datos');
  const autorizacion = contenido.authorization || {};
  const tabla = contenido.table;
  lienzo.Metadatos([
    ['Generado', FechaHoraCR(generado)],
    ['Consulta realizada', contenido.created_at ? FechaHoraCR(contenido.created_at) : null],
    ['Ámbito aplicado', typeof autorizacion.ambito === 'string' ? autorizacion.ambito : null],
    ['Fuentes', Fuentes(contenido)],
    ['Filas devueltas', contenido.status === 'exito' ? FilasTextoResumen(tabla) : null]
  ]);
  lienzo.Seccion('Pregunta', 20);
  lienzo.Texto(contenido.pregunta, { tamano: 10.5, fuente: 'F2' });
  if (contenido.status === 'exito' && contenido.consulta_interpretada) {
    lienzo.Seccion('Consulta interpretada', 20);
    lienzo.Texto(contenido.consulta_interpretada, { tamano: 10 });
  }
  DibujarRespuesta(lienzo, contenido, {
    individual: true,
    vista,
    grafico,
    incluirGrafico: modo !== 'tabla',
    incluirTabla: modo !== 'grafico',
    incluirConsideraciones: true
  });
  lienzo.Seccion('Procedencia y uso', 30);
  if (autorizacion.modo === 'agregado') {
    lienzo.Nota('Detalle: solo cifras agregadas para el perfil que realizó la consulta.');
  }
  lienzo.Nota(NOTA_USO, { tamano: 8.5 });
  return lienzo.Terminar();
}

/**
 * PDF de la conversación disponible en la sesión, en orden cronológico.
 * entradas: { tipo: 'respuesta', contenido, vista, grafico, vencida } | { tipo: 'local', pregunta, mensaje }
 *           | { tipo: 'error', pregunta, mensaje }
 */
function CrearPdfConversacion({ entradas, opciones, generado, ambito }) {
  const lienzo = CrearLienzo();
  lienzo.Titulo('Conversación de análisis de datos', 'ASISTENTE DE DATOS');
  const consultas = entradas.filter((e) => e.tipo !== 'local').length;
  lienzo.Metadatos([
    ['Generado', FechaHoraCR(generado)],
    ['Ámbito aplicado', ambito || null],
    ['Intercambios incluidos', `${entradas.length}${entradas.length !== consultas
      ? ` (${consultas} ${consultas === 1 ? 'consulta' : 'consultas'} y ${entradas.length - consultas} `
        + `${entradas.length - consultas === 1 ? 'ajuste' : 'ajustes'} de presentación)`
      : ''}`],
    ['Contenido', [
      opciones.tablas ? 'tablas' : 'sin tablas',
      opciones.graficos ? 'gráficos' : 'sin gráficos',
      opciones.consideraciones ? 'consideraciones' : 'sin consideraciones complementarias'
    ].join(', ')]
  ]);
  lienzo.Nota('Registro de los intercambios visibles en la sesión, tal como se presentaron. '
    + 'Las advertencias de alcance, seguridad y truncamiento se conservan siempre.', { despues: 6 });
  entradas.forEach((entrada, indice) => {
    if (indice > 0) {
      lienzo.Separador();
    }
    const numero = String(indice + 1).padStart(2, '0');
    lienzo.Seccion(entrada.tipo === 'local' ? `Intercambio ${numero} · Ajuste de presentación` : `Consulta ${numero}`, 40);
    if (entrada.tipo === 'respuesta' && entrada.contenido.created_at) {
      lienzo.Nota(FechaHoraCR(entrada.contenido.created_at), { despues: 4 });
    }
    lienzo.Etiqueta('Pregunta');
    lienzo.Texto(entrada.tipo === 'respuesta' ? entrada.contenido.pregunta : entrada.pregunta, { tamano: 10, fuente: 'F2' });
    if (entrada.tipo === 'local') {
      lienzo.Etiqueta('Respuesta');
      lienzo.Texto(entrada.mensaje, { tamano: 10 });
      lienzo.Nota('Cambio de presentación realizado en la interfaz, sin nueva consulta ni llamada al modelo.');
      return;
    }
    if (entrada.tipo === 'error') {
      lienzo.Etiqueta('Respuesta');
      lienzo.Texto('No se completó la consulta', { tamano: 10, fuente: 'F2', despues: 2 });
      lienzo.Texto(entrada.mensaje, { tamano: 10 });
      return;
    }
    if (entrada.vencida) {
      lienzo.Aviso('El contenido de esta respuesta ya no está disponible para exportación (venció su vigencia en la sesión). '
        + 'No se reconstruye.', { color: MORADO });
      return;
    }
    DibujarRespuesta(lienzo, entrada.contenido, {
      individual: false,
      vista: entrada.vista,
      grafico: entrada.grafico,
      incluirGrafico: opciones.graficos,
      incluirTabla: opciones.tablas,
      incluirConsideraciones: opciones.consideraciones
    });
  });
  lienzo.Separador();
  lienzo.Nota(NOTA_USO, { tamano: 8.5 });
  return lienzo.Terminar();
}

module.exports = {
  MENSAJE_PERSONALES,
  CrearPdfConversacion,
  CrearPdfRespuesta,
  DatosPersonales,
  FechaHoraCR,
  Medir,
  PartirTramos,
  TextoPlano,
  TieneTabla,
  TipoVista,
  ValorUnico,
  ValorVisible
};
