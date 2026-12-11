/*
 * Autora y responsable del proyecto: Sarah Priscilla Quesada Chaves.
 * Creación: 2026-12-10. Paso 8: Asistente de datos.
 *
 * Funciones puras de presentación. Trabajan sobre table.display, que el agente ya entrega con
 * encabezados legibles, catálogos y etiquetas aplicados; React no reconstruye esa presentación.
 */

const BASES = { SIA_CENCINAI: 'SIA-CENCINAI', SIDINACC_LOCAL: 'SIDINACC' };

/** Nombre institucional de las bases consultadas. */
export function NombreBase(base) {
  return BASES[base] || base;
}

/** Valor para mostrar: los faltantes se indican sin inventar un cero. */
export function ValorVisible(valor) {
  if (valor === null || valor === undefined || valor === '') {
    return '—';
  }
  if (typeof valor === 'number') {
    return valor.toLocaleString('es-CR');
  }
  return String(valor);
}

/** true para columnas cuyos valores presentes son todos numéricos (alineación a la derecha). */
export function ColumnaNumerica(filas, columna) {
  const valores = filas.map((fila) => fila[columna]).filter((v) => v !== null && v !== undefined && v !== '');
  return valores.length > 0 && valores.every((v) => typeof v === 'number');
}

/** Resultado escalar: encabezado y valor de la única celda presentada. */
export function ValorUnico(tabla) {
  if (!tabla || !tabla.single_value || !tabla.display || tabla.display.rows.length !== 1) {
    return null;
  }
  const columna = tabla.display.columns[0];
  return { etiqueta: columna, valor: tabla.display.rows[0][columna] };
}

function CeldaSegura(valor) {
  if (valor === null || valor === undefined) {
    return '';
  }
  let texto = typeof valor === 'number' ? String(valor) : String(valor).replace(/[\t\r\n]+/g, ' ');
  // Un texto que empieza con = + - @ se tomaría como fórmula al pegarlo en una hoja de cálculo
  if (typeof valor !== 'number' && /^[=+\-@]/.test(texto)) {
    texto = `'${texto}`;
  }
  return texto;
}

/** Tabla presentada en TSV (pegable en Excel): solo encabezados y valores ya autorizados y devueltos. */
export function TablaATsv(display) {
  const columnas = display.columns;
  const lineas = [columnas.map(CeldaSegura).join('\t')];
  for (const fila of display.rows) {
    lineas.push(columnas.map((columna) => CeldaSegura(fila[columna])).join('\t'));
  }
  return lineas.join('\n');
}

/** Texto de la respuesta sin marcas de énfasis, para copiar. */
export function TextoPlano(mensaje) {
  return String(mensaje || '').replace(/\*\*(.+?)\*\*/g, '$1').replace(/\*(.+?)\*/g, '$1');
}

/**
 * Notas del contrato (interpretacion, supuesto, advertencia, ambito) en tres grupos:
 * visibles (advertencias y ámbito) y consideraciones (lo que declaró el modelo, no verificado).
 */
export function AgruparNotas(notas) {
  const lista = Array.isArray(notas) ? notas : [];
  return {
    advertencias: lista.filter((n) => n.kind === 'advertencia'),
    ambito: lista.filter((n) => n.kind === 'ambito'),
    consideraciones: lista.filter((n) => n.kind === 'interpretacion' || n.kind === 'supuesto')
  };
}

const CASOS = (c) => c.puedeVerListaSimplificada || c.puedeVerCasosOficina || c.puedeVerCasosRegion || c.puedeVerCasosNacional;

/**
 * Preguntas sugeridas según el nivel y las capacidades que el servidor informó.
 * Solo datos agregados que el perfil puede leer (matriz del Paso 7.3.1): sin campos sensibles ni
 * entidades restringidas, y sin listados de referencias para Región y Nacional.
 */
export function SugerenciasPara(contexto) {
  if (!contexto) {
    return [];
  }
  const nivel = contexto.nivel;
  const sugerencias = [];
  if (nivel === 'ESTABLECIMIENTO') {
    if (contexto.puedeVerListaSimplificada) {
      sugerencias.push('¿Cuántos casos activos hay en mi establecimiento?');
    }
    if (contexto.puedeConsultarReferencias) {
      sugerencias.push('¿Cuántas referencias hay por estado?');
    }
    if (contexto.puedeConsultarPosibles) {
      sugerencias.push('¿Cuántas posibles referencias hay por estado?');
    }
    if (contexto.puedeBuscarPersonas) {
      sugerencias.push('¿Cuántas personas hay registradas por sexo?');
    }
    return sugerencias;
  }
  if (nivel === 'OFICINA_LOCAL') {
    if (CASOS(contexto)) {
      sugerencias.push('¿Cuántos casos activos hay?', '¿Cuántos casos activos hay por establecimiento?');
    }
    if (contexto.puedeConsultarSeguimiento || contexto.puedeRegistrarAtencion) {
      sugerencias.push('¿Cuántas atenciones individuales se registraron en 2025?');
    }
    if (CASOS(contexto)) {
      sugerencias.push('¿Qué edades tienen los niños con caso activo?');
    }
    if (contexto.puedeConsultarReferencias) {
      sugerencias.push('¿Cuántas referencias hay por estado?');
    }
    return sugerencias.slice(0, 5);
  }
  const unidad = nivel === 'REGION' ? 'oficina local' : 'región';
  const unidades = nivel === 'REGION' ? 'oficinas locales' : 'regiones';
  if (CASOS(contexto)) {
    sugerencias.push(`¿Cuántos casos activos hay por ${unidad}?`, `¿Qué ${unidades} tienen más casos activos?`);
    sugerencias.push(`¿Cuántas atenciones individuales hubo en 2025 por ${unidad}?`);
  }
  if (contexto.puedeConsultarReporteria) {
    sugerencias.push(`¿Cuántas referencias se registraron en 2025 por ${unidad}?`);
  }
  return sugerencias;
}
