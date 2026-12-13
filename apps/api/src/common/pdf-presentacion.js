/*
 * Autora y responsable del proyecto: Sarah Priscilla Quesada Chaves.
 * Creación: 2026-11-27.
 * PDF en carta con logo, secciones, tablas e imágenes.
 * Los gráficos llegan ya renderizados; este módulo no los recalcula.
 * Modificación: 2026-12-12. Paso 8.3: el marco institucional (encabezado, logo y pie) y la
 * serialización quedan como funciones compartidas para el documento del Asistente de datos.
 * La salida de CrearPdfPresentacion no cambia.
 */
'use strict';

const fs = require('fs');
const path = require('path');
const zlib = require('zlib');

const ANCHO = 612;
const ALTO = 792;
const MARGEN = 48;
const LOGO = path.resolve(__dirname, '../../../web/src/activos/logo-cen-cinai.png');
const MORADO = [102, 51, 102];
const TINTA = [29, 26, 23];
const LINEA = [207, 198, 190];
const FONDO = [246, 241, 234];

const WINANSI = Object.freeze({
  á: 0xE1, é: 0xE9, í: 0xED, ó: 0xF3, ú: 0xFA, ñ: 0xF1, ü: 0xFC,
  Á: 0xC1, É: 0xC9, Í: 0xCD, Ó: 0xD3, Ú: 0xDA, Ñ: 0xD1, Ü: 0xDC,
  '¿': 0xBF, '¡': 0xA1, '«': 0xAB, '»': 0xBB, '–': 0x96, '—': 0x97,
  '×': 0xD7, '÷': 0xF7,
  // Paso 8.3: signos frecuentes en respuestas; antes se mostraban como «?»
  '•': 0x95, '…': 0x85, '‘': 0x91, '’': 0x92, '“': 0x93, '”': 0x94, '°': 0xB0, '€': 0x80,
  '·': 0xB7, 'ç': 0xE7, 'Ç': 0xC7, 'à': 0xE0, 'è': 0xE8, 'ò': 0xF2, 'ì': 0xEC, 'ù': 0xF9,
  'â': 0xE2, 'ê': 0xEA, 'ô': 0xF4, 'ö': 0xF6, 'ä': 0xE4, 'ë': 0xEB, 'ï': 0xEF,
  '\u00A0': 0x20, '\u202F': 0x20, '\u2009': 0x20, '\u2011': 0x2D, '\u2212': 0x2D
});

function Escapar(texto) {
  const bytes = [];
  for (const caracter of String(texto == null ? '' : texto)) {
    const especial = WINANSI[caracter];
    const punto = caracter.codePointAt(0);
    const codigo = especial || (punto >= 32 && punto <= 126 ? punto : 0x3F);
    if (codigo === 0x5C || codigo === 0x28 || codigo === 0x29) {
      bytes.push(0x5C);
    }
    bytes.push(codigo);
  }
  return Buffer.from(bytes).toString('latin1');
}

function Paeth(izquierda, arriba, esquina) {
  const estimado = izquierda + arriba - esquina;
  const distancias = [
    Math.abs(estimado - izquierda),
    Math.abs(estimado - arriba),
    Math.abs(estimado - esquina)
  ];
  const menor = Math.min(...distancias);
  if (menor === distancias[0]) {
    return izquierda;
  }
  if (menor === distancias[1]) {
    return arriba;
  }
  return esquina;
}

function DecodificarPng(buffer) {
  if (!buffer || buffer.length < 8 || buffer.readUInt32BE(0) !== 0x89504E47) {
    return null;
  }
  let cursor = 8;
  let ancho = 0;
  let alto = 0;
  let profundidad = 0;
  let color = 0;
  const fragmentos = [];
  while (cursor + 8 <= buffer.length) {
    const largo = buffer.readUInt32BE(cursor);
    const tipo = buffer.toString('ascii', cursor + 4, cursor + 8);
    const datos = buffer.subarray(cursor + 8, cursor + 8 + largo);
    if (tipo === 'IHDR') {
      ancho = datos.readUInt32BE(0);
      alto = datos.readUInt32BE(4);
      profundidad = datos[8];
      color = datos[9];
      if (datos[10] !== 0) {
        return null;
      }
    } else if (tipo === 'IDAT') {
      fragmentos.push(datos);
    } else if (tipo === 'IEND') {
      break;
    }
    cursor += 12 + largo;
  }
  if (profundidad !== 8 || (color !== 2 && color !== 6) || ancho < 1 || alto < 1) {
    return null;
  }
  const canales = color === 6 ? 4 : 3;
  const paso = ancho * canales;
  const inflado = zlib.inflateSync(Buffer.concat(fragmentos));
  const rgb = Buffer.alloc(ancho * alto * 3);
  let origen = 0;
  let previa = Buffer.alloc(paso);
  for (let fila = 0; fila < alto; fila += 1) {
    const filtro = inflado[origen];
    origen += 1;
    const reconstruida = Buffer.alloc(paso);
    for (let indice = 0; indice < paso; indice += 1) {
      const izquierda = indice >= canales ? reconstruida[indice - canales] : 0;
      const arriba = previa[indice];
      const esquina = indice >= canales ? previa[indice - canales] : 0;
      let predictor = 0;
      if (filtro === 1) {
        predictor = izquierda;
      } else if (filtro === 2) {
        predictor = arriba;
      } else if (filtro === 3) {
        predictor = Math.floor((izquierda + arriba) / 2);
      } else if (filtro === 4) {
        predictor = Paeth(izquierda, arriba, esquina);
      }
      reconstruida[indice] = (inflado[origen + indice] + predictor) & 255;
    }
    origen += paso;
    previa = reconstruida;
    for (let columna = 0; columna < ancho; columna += 1) {
      const entrada = columna * canales;
      const salida = (fila * ancho + columna) * 3;
      const alfa = canales === 4 ? reconstruida[entrada + 3] / 255 : 1;
      rgb[salida] = Math.round(reconstruida[entrada] * alfa + 255 * (1 - alfa));
      rgb[salida + 1] = Math.round(
        reconstruida[entrada + 1] * alfa + 255 * (1 - alfa)
      );
      rgb[salida + 2] = Math.round(
        reconstruida[entrada + 2] * alfa + 255 * (1 - alfa)
      );
    }
  }
  return {
    ancho,
    alto,
    comprimido: zlib.deflateSync(rgb)
  };
}

function Partir(texto, capacidad) {
  const palabras = String(texto || '').split(/\s+/).filter(Boolean);
  if (palabras.length === 0) {
    return [''];
  }
  const lineas = [];
  let actual = '';
  for (const palabra of palabras) {
    const piezas = palabra.length > capacidad
      ? palabra.match(new RegExp(`.{1,${capacidad}}`, 'g'))
      : [palabra];
    for (const pieza of piezas) {
      const candidata = actual ? `${actual} ${pieza}` : pieza;
      if (candidata.length > capacidad && actual) {
        lineas.push(actual);
        actual = pieza;
      } else {
        actual = candidata;
      }
    }
  }
  if (actual) {
    lineas.push(actual);
  }
  return lineas;
}

function Color(comando, rgb) {
  return `${(rgb[0] / 255).toFixed(3)} ${(rgb[1] / 255).toFixed(3)} `
    + `${(rgb[2] / 255).toFixed(3)} ${comando}`;
}

/**
 * Compone un PDF de carta. El logo va en la esquina superior derecha.
 *
 * @param {object} documento Título, metadatos, secciones e imágenes PNG.
 * @returns {Buffer} Archivo PDF.
 */
function CrearPdfPresentacion(documento) {
  const logo = fs.existsSync(LOGO) ? DecodificarPng(fs.readFileSync(LOGO)) : null;
  const imagenes = [logo].filter(Boolean);
  const referencias = new Map();
  for (const seccion of documento.secciones || []) {
    if (seccion.imagen) {
      const decodificada = DecodificarPng(seccion.imagen);
      if (decodificada) {
        referencias.set(seccion, imagenes.length);
        imagenes.push(decodificada);
      }
    }
  }
  const anchoUtil = ANCHO - MARGEN * 2;
  const paginas = [[]];
  let y = ALTO - 108;

  function NuevaPagina() {
    paginas.push([]);
    y = ALTO - 108;
  }

  function Asegurar(altoBloque) {
    if (y - altoBloque < 56) {
      NuevaPagina();
    }
  }

  function Texto(linea, tamano, negrita, x, color) {
    paginas[paginas.length - 1].push(
      'BT',
      `${negrita ? '/F2' : '/F1'} ${tamano} Tf`,
      Color('rg', color || TINTA),
      `1 0 0 1 ${x} ${y.toFixed(2)} Tm`,
      `(${Escapar(linea)}) Tj`,
      'ET'
    );
  }

  function Bloque(texto, tamano, negrita, sangria, color) {
    const capacidad = Math.max(20, Math.floor((anchoUtil - sangria) / (tamano * 0.5)));
    const lineas = Partir(texto, capacidad);
    for (const linea of lineas) {
      Asegurar(tamano + 4);
      Texto(linea, tamano, negrita, MARGEN + sangria, color);
      y -= tamano + 4;
    }
  }

  function AltoParrafos(parrafos) {
    let alto = 0;
    for (const parrafo of parrafos || []) {
      const tamano = parrafo === 'Análisis' ? 12 : 11;
      const capacidad = Math.max(20, Math.floor(anchoUtil / (tamano * 0.5)));
      alto += Partir(parrafo, capacidad).length * (tamano + 4) + 2;
    }
    return alto;
  }

  function Tabla(columnas, filas) {
    const pesos = columnas.map((columna) => columna.peso || 1);
    const suma = pesos.reduce((total, peso) => total + peso, 0);
    const anchos = pesos.map((peso) => (anchoUtil * peso) / suma);
    const contenido = [columnas.map((columna) => columna.titulo), ...filas];
    contenido.forEach((fila, indiceFila) => {
      const celdas = fila.map((valor, indice) => (
        Partir(valor, Math.max(8, Math.floor(anchos[indice] / 5.4) - 2))
      ));
      const altoFila = Math.max(...celdas.map((lineas) => lineas.length)) * 13 + 8;
      Asegurar(altoFila + 2);
      let x = MARGEN;
      const base = y - altoFila;
      celdas.forEach((lineas, indice) => {
        const fondo = indiceFila === 0 ? FONDO : [255, 255, 255];
        paginas[paginas.length - 1].push(
          Color('rg', fondo),
          `${x.toFixed(2)} ${base.toFixed(2)} ${anchos[indice].toFixed(2)} `
            + `${altoFila.toFixed(2)} re`,
          'f',
          Color('RG', LINEA),
          '0.6 w',
          `${x.toFixed(2)} ${base.toFixed(2)} ${anchos[indice].toFixed(2)} `
            + `${altoFila.toFixed(2)} re`,
          'S'
        );
        lineas.forEach((linea, numero) => {
          paginas[paginas.length - 1].push(
            'BT',
            `${indiceFila === 0 ? '/F2' : '/F1'} 9 Tf`,
            Color('rg', TINTA),
            `1 0 0 1 ${(x + 4).toFixed(2)} ${(y - 14 - numero * 13).toFixed(2)} Tm`,
            `(${Escapar(linea)}) Tj`,
            'ET'
          );
        });
        x += anchos[indice];
      });
      y = base - 2;
    });
  }

  Bloque(documento.titulo || 'Documento', 16, true, 0, MORADO);
  if (documento.ambito) {
    Bloque(documento.ambito, 11, false, 0);
  }
  y -= 4;
  if (documento.metadatos && documento.metadatos.length > 0) {
    Tabla(
      [{ titulo: 'Dato', peso: 1.2 }, { titulo: 'Valor', peso: 2.4 }],
      documento.metadatos.map((item) => [item.etiqueta, String(item.valor ?? '')])
    );
  }
  for (const seccion of documento.secciones || []) {
    y -= 8;
    const imagen = referencias.has(seccion) ? imagenes[referencias.get(seccion)] : null;
    const altoImagen = imagen
      ? Math.min(280, (anchoUtil * imagen.alto) / imagen.ancho)
      : 0;
    const altoTexto = AltoParrafos(seccion.parrafos);
    const altoUtil = (ALTO - 108) - 56;
    const altoSeccion = 36 + altoImagen + altoTexto;
    Asegurar(altoSeccion <= altoUtil ? altoSeccion : 36 + altoImagen);
    Bloque(seccion.titulo || '', 13, true, 0, MORADO);
    const lineaTitulo = y + 14;
    paginas[paginas.length - 1].push(
      Color('RG', MORADO),
      '1 w',
      `${MARGEN} ${lineaTitulo.toFixed(2)} m ${MARGEN + 72} ${lineaTitulo.toFixed(2)} l S`
    );
    y -= 8;
    if (imagen) {
      const inferior = y - altoImagen;
      paginas[paginas.length - 1].push(
        'q',
        `${anchoUtil.toFixed(2)} 0 0 ${altoImagen.toFixed(2)} ${MARGEN} `
          + `${inferior.toFixed(2)} cm`,
        `/Im${referencias.get(seccion)} Do`,
        'Q'
      );
      y = inferior - 8;
    }
    if (seccion.tabla) {
      Tabla(seccion.tabla.columnas, seccion.tabla.filas);
    }
    for (const parrafo of seccion.parrafos || []) {
      const analisis = parrafo === 'Análisis';
      Bloque(parrafo, analisis ? 12 : 11, analisis, 0, analisis ? MORADO : TINTA);
      y -= 2;
    }
  }

  return SerializarPdf(
    paginas.map((comandos, indice) => ({
      comandos: ((marco) => [...marco.encabezado, ...comandos, ...marco.pie])(
        MarcoPagina(indice, paginas.length, logo)
      )
    })),
    imagenes
  );
}

/**
 * Encabezado institucional (logo arriba a la derecha) y pie con numeración.
 * Devuelve { encabezado, pie } como listas de operadores de contenido.
 *
 * @param {number} indice Página, desde 0.
 * @param {number} total Total de páginas.
 * @param {object|null} logo Imagen decodificada del logo (recurso /Im0).
 * @param {object} opciones ancho, alto y subtitulo opcionales.
 */
function MarcoPagina(indice, total, logo, opciones = {}) {
  const ancho = opciones.ancho || ANCHO;
  const alto = opciones.alto || ALTO;
  const subtitulo = opciones.subtitulo || 'Atenci\xF3n Interdisciplinaria';
  const pie = [
    Color('RG', LINEA),
    '0.6 w',
    `${MARGEN} 40 m ${ancho - MARGEN} 40 l S`,
    'BT',
    '/F1 9 Tf',
    Color('rg', MORADO),
    `1 0 0 1 ${MARGEN} 26 Tm`,
    '(Direcci\xF3n Nacional de CEN-CINAI) Tj',
    'ET',
    'BT',
    '/F1 9 Tf',
    Color('rg', TINTA),
    `1 0 0 1 ${ancho - MARGEN - 90} 26 Tm`,
    `(${Escapar(`Página ${indice + 1} de ${total}`)}) Tj`,
    'ET'
  ];
  const encabezado = [
    Color('rg', MORADO),
    'BT',
    '/F2 11 Tf',
    `1 0 0 1 ${MARGEN} ${alto - 44} Tm`,
    '(Direcci\xF3n Nacional de CEN-CINAI) Tj',
    'ET',
    'BT',
    '/F1 10 Tf',
    `1 0 0 1 ${MARGEN} ${alto - 60} Tm`,
    `(${opciones.subtitulo ? Escapar(subtitulo) : subtitulo}) Tj`,
    'ET'
  ];
  if (logo) {
    const altoLogo = 36;
    const anchoLogo = (logo.ancho / logo.alto) * altoLogo;
    encabezado.push(
      'q',
      `${anchoLogo.toFixed(2)} 0 0 ${altoLogo} ${(ancho - MARGEN - anchoLogo).toFixed(2)} `
        + `${alto - 56} cm`,
      '/Im0 Do',
      'Q'
    );
  }
  encabezado.push(
    Color('RG', MORADO),
    '1.5 w',
    `${MARGEN} ${alto - 70} m ${ancho - MARGEN} ${alto - 70} l S`
  );
  return { encabezado, pie };
}

/**
 * Serializa páginas ya compuestas en un PDF 1.4.
 *
 * @param {Array<{comandos: string[], ancho?: number, alto?: number}>} paginas Contenido por página.
 * @param {object[]} imagenes Imágenes decodificadas; la 0 es el logo.
 * @param {object} opciones fuentes adicionales (nombres base Type1) después de F1 y F2.
 * @returns {Buffer} Archivo PDF.
 */
function SerializarPdf(paginas, imagenes, opciones = {}) {
  const extra = opciones.fuentes || [];
  const objetos = [
    '<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>',
    '<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>',
    ...extra.map((base) => `<< /Type /Font /Subtype /Type1 /BaseFont /${base} /Encoding /WinAnsiEncoding >>`)
  ];
  const flujos = [];
  imagenes.forEach((imagen) => {
    objetos.push({
      diccionario: `<< /Type /XObject /Subtype /Image /Width ${imagen.ancho}`
        + ` /Height ${imagen.alto} /ColorSpace /DeviceRGB /BitsPerComponent 8`
        + ` /Filter /FlateDecode /Length ${imagen.comprimido.length} >>`,
      flujo: imagen.comprimido
    });
  });
  const idFuente = 3;
  const idImagen = idFuente + 2 + extra.length;
  const idPaginaInicial = idImagen + imagenes.length;
  paginas.forEach((pagina) => {
    flujos.push(Buffer.from(pagina.comandos.join('\n'), 'latin1'));
  });
  const idsPagina = paginas.map((_, indice) => idPaginaInicial + indice * 2);
  const hijos = idsPagina.map((id) => `${id} 0 R`).join(' ');
  const recursosImagen = imagenes.map((_, indice) => `/Im${indice} ${idImagen + indice} 0 R`)
    .join(' ');
  const cuerpos = [
    Buffer.from('<< /Type /Catalog /Pages 2 0 R >>', 'latin1'),
    Buffer.from(
      `<< /Type /Pages /Count ${paginas.length} /Kids [${hijos}] >>`,
      'latin1'
    )
  ];
  objetos.forEach((objeto) => {
    if (typeof objeto === 'string') {
      cuerpos.push(Buffer.from(objeto, 'latin1'));
      return;
    }
    cuerpos.push({ diccionario: objeto.diccionario, flujo: objeto.flujo });
  });
  flujos.forEach((flujo, indice) => {
    const pagina = idsPagina[indice];
    const contenido = pagina + 1;
    const fuentesExtra = extra.map((_, n) => ` /F${n + 3} ${idFuente + 2 + n} 0 R`).join('');
    cuerpos.push(Buffer.from(
      `<< /Type /Page /Parent 2 0 R /MediaBox [0 0 ${paginas[indice].ancho || ANCHO} ${paginas[indice].alto || ALTO}]`
      + ` /Contents ${contenido} 0 R /Resources << /Font << /F1 ${idFuente} 0 R`
      + ` /F2 ${idFuente + 1} 0 R${fuentesExtra} >> /XObject << ${recursosImagen} >> >> >>`,
      'latin1'
    ));
    cuerpos.push({
      diccionario: `<< /Length ${flujo.length} >>`,
      flujo
    });
  });

  const partes = [Buffer.from('%PDF-1.4\n', 'latin1')];
  const offsets = [0];
  let cursor = partes[0].length;
  cuerpos.forEach((cuerpo, indice) => {
    offsets.push(cursor);
    const numero = indice + 1;
    let binario;
    if (Buffer.isBuffer(cuerpo)) {
      binario = Buffer.concat([
        Buffer.from(`${numero} 0 obj\n`, 'latin1'),
        cuerpo,
        Buffer.from('\nendobj\n', 'latin1')
      ]);
    } else {
      binario = Buffer.concat([
        Buffer.from(`${numero} 0 obj\n${cuerpo.diccionario}\nstream\n`, 'latin1'),
        cuerpo.flujo,
        Buffer.from('\nendstream\nendobj\n', 'latin1')
      ]);
    }
    partes.push(binario);
    cursor += binario.length;
  });
  let xref = `xref\n0 ${cuerpos.length + 1}\n0000000000 65535 f \n`;
  for (let indice = 1; indice < offsets.length; indice += 1) {
    xref += `${String(offsets[indice]).padStart(10, '0')} 00000 n \n`;
  }
  xref += `trailer\n<< /Size ${cuerpos.length + 1} /Root 1 0 R >>\nstartxref\n${cursor}\n%%EOF`;
  partes.push(Buffer.from(xref, 'latin1'));
  return Buffer.concat(partes);
}

module.exports = {
  ANCHO,
  ALTO,
  MARGEN,
  LOGO,
  MORADO,
  TINTA,
  LINEA,
  FONDO,
  Color,
  CrearPdfPresentacion,
  DecodificarPng,
  Escapar,
  MarcoPagina,
  SerializarPdf
};
