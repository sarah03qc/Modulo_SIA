/*
 * Autora y responsable del proyecto: Sarah Priscilla Quesada Chaves.
 * Creación: 2026-12-12. Paso 8.3: descargas del Asistente de datos.
 *
 * El navegador no arma documentos ni decide permisos: devuelve a Node la respuesta tal como la
 * recibió (con su sello) y, si corresponde, el PNG del gráfico dibujado con la misma especificación
 * y el tipo elegido en pantalla. Node verifica el sello, la sesión y los permisos y genera el archivo.
 * Sin llamadas al modelo, sin SQL y sin almacenamiento en el navegador.
 */
import { init, use as registrarECharts } from 'echarts/core';
import { BarChart, LineChart, PieChart } from 'echarts/charts';
import { AriaComponent, GridComponent, LegendComponent } from 'echarts/components';
import { CanvasRenderer } from 'echarts/renderers';
import { SolicitarApi } from '../../servicios/cliente-api';
import { AlturaGrafico, OpcionesVisualizacion } from './visualizacion';
import { ValorUnico } from './presentacion';

registrarECharts([AriaComponent, BarChart, LineChart, PieChart, GridComponent, LegendComponent, CanvasRenderer]);

export const MAX_INTERCAMBIOS = 30;
const ANCHO_GRAFICO = 680;
const ALTO_MAXIMO_GRAFICO = 820;

export const MENSAJES_DESCARGA = Object.freeze({
  0: 'No fue posible comunicarse con SIA. Revisa la conexión e intenta de nuevo.',
  401: 'La sesión ya no se encuentra vigente.',
  403: 'Tu perfil no tiene permiso para descargar resultados del Asistente de datos.',
  413: 'El contenido es demasiado extenso para un solo documento.',
  503: 'No fue posible generar el documento en este momento.'
});

/** Respuesta con datos del servidor y sello de exportación. */
export function Exportable(entrada) {
  const resultado = entrada && entrada.resultado;
  return Boolean(resultado && resultado.tipo === 'respuesta' && resultado.datos && resultado.datos.exportacion);
}

/** true si la respuesta tiene una tabla autorizada con filas (no un valor único). */
export function TieneTabla(datos) {
  const tabla = datos && datos.table;
  return Boolean(datos && datos.status === 'exito' && tabla && tabla.display && tabla.display.rows.length > 0 && !ValorUnico(tabla));
}

/**
 * Datos personales identificables en la tabla (misma señal que el servidor): sin Excel mientras no
 * exista una política de exportación de esos datos. El servidor lo vuelve a comprobar.
 */
export function DatosPersonales(datos) {
  const especificacion = datos && datos.visualization;
  if (especificacion && especificacion.reason === 'PERSONAL_DATA') {
    return true;
  }
  const autorizacion = (datos && datos.authorization) || {};
  const sinEspecificacion = !especificacion || especificacion.reason === 'ERROR';
  return sinEspecificacion && (autorizacion.datos_personales === true || autorizacion.datos_sensibles === true);
}

/** Tipo de gráfico en pantalla para la respuesta (null si no hay gráfico). */
export function TipoEnPantalla(datos, vista) {
  const especificacion = datos && datos.visualization;
  if (!TieneTabla(datos) || !especificacion || !especificacion.eligible) {
    return null;
  }
  return vista && vista.tipo && especificacion.alternatives.includes(vista.tipo) ? vista.tipo : especificacion.type;
}

/**
 * Dibuja el gráfico fuera de pantalla con las mismas opciones que la vista (sin botones ni foco),
 * fondo blanco y resolución doble. Devuelve el PNG en base64 o null si no se pudo dibujar.
 */
export function CapturarGrafico(especificacion, display, tipo, dependencias = {}) {
  const iniciar = dependencias.init || init;
  let lienzo = null;
  let grafico = null;
  try {
    const opciones = OpcionesVisualizacion(especificacion, display, tipo);
    const alto = Math.min(Math.round(parseFloat(AlturaGrafico(especificacion, tipo)) * 16), ALTO_MAXIMO_GRAFICO);
    lienzo = document.createElement('div');
    lienzo.setAttribute('aria-hidden', 'true');
    lienzo.style.position = 'fixed';
    lienzo.style.left = '-12000px';
    lienzo.style.top = '0';
    lienzo.style.width = `${ANCHO_GRAFICO}px`;
    lienzo.style.height = `${alto}px`;
    document.body.appendChild(lienzo);
    grafico = iniciar(lienzo, null, { renderer: 'canvas', width: ANCHO_GRAFICO, height: alto });
    grafico.setOption({
      ...opciones,
      animation: false,
      tooltip: { show: false },
      textStyle: { fontFamily: 'Arial, Helvetica, sans-serif' }
    });
    const direccion = grafico.getDataURL({ type: 'png', pixelRatio: 2, backgroundColor: '#ffffff' });
    const coma = typeof direccion === 'string' ? direccion.indexOf(',') : -1;
    return coma > 0 && direccion.startsWith('data:image/png') ? direccion.slice(coma + 1) : null;
  } catch {
    return null;
  } finally {
    if (grafico) {
      grafico.dispose();
    }
    if (lienzo) {
      lienzo.remove();
    }
  }
}

function Vista(entrada) {
  return entrada.vista && (entrada.vista.modo === 'grafico' || entrada.vista.modo === 'tabla')
    ? { modo: entrada.vista.modo, tipo: entrada.vista.tipo || null }
    : null;
}

/** Entrada de la conversación como la recibe la API de exportación. */
export function EntradaConversacion(entrada, opciones, capturar = CapturarGrafico) {
  if (entrada.local) {
    return { tipo: 'local', pregunta: entrada.pregunta, mensaje: entrada.mensaje };
  }
  if (entrada.resultado && entrada.resultado.tipo === 'error') {
    return { tipo: 'error', pregunta: entrada.pregunta, codigo: entrada.resultado.codigo };
  }
  const datos = entrada.resultado.datos;
  const vista = Vista(entrada);
  const tipo = TipoEnPantalla(datos, vista);
  const grafico = opciones.graficos && tipo && !(vista && vista.modo === 'tabla')
    ? capturar(datos.visualization, datos.table.display, tipo)
    : null;
  return { tipo: 'respuesta', pregunta: entrada.pregunta, datos, vista, ...(grafico ? { grafico } : {}) };
}

/** Intercambios que el documento puede incluir (los pendientes no se incluyen). */
export function IntercambiosDescargables(conversacion) {
  return conversacion.filter((e) => !e.pendiente && (e.local || (e.resultado && (e.resultado.tipo === 'error' || Exportable(e)))));
}

/** Mensaje comprensible para un fallo de descarga (sin detalles técnicos). */
export function MensajeDescarga(fallo) {
  const estado = fallo && Number.isInteger(fallo.estado) ? fallo.estado : 0;
  if ((estado === 400 || estado === 409) && fallo.message) {
    return fallo.message;
  }
  return MENSAJES_DESCARGA[estado] || 'No fue posible generar el documento.';
}

/**
 * Descarga de una respuesta. formato: 'pdf' | 'xlsx'; modo (PDF con gráfico): grafico_tabla | grafico | tabla.
 * Resuelve { blob, nombre }.
 */
export async function DescargarRespuesta({
  direccionApi, identidad, entrada, formato, modo = 'grafico_tabla', solicitarApi = SolicitarApi, capturar = CapturarGrafico
}) {
  const datos = entrada.resultado.datos;
  const vista = Vista(entrada);
  const tipo = formato === 'pdf' && modo !== 'tabla' ? TipoEnPantalla(datos, vista) : null;
  const grafico = tipo ? capturar(datos.visualization, datos.table.display, tipo) : null;
  if (tipo && modo === 'grafico' && !grafico) {
    throw Object.assign(new Error('No fue posible dibujar el gráfico para el documento.'), { estado: 400 });
  }
  return solicitarApi(direccionApi, '/api/asistente/exportaciones/respuesta', {
    metodo: 'POST',
    identidad,
    archivo: true,
    json: {
      formato,
      pregunta: entrada.pregunta,
      datos,
      vista: tipo ? { modo: 'grafico', tipo } : vista,
      modo: tipo ? (grafico ? modo : 'tabla') : 'tabla',
      ...(grafico ? { grafico } : {})
    }
  });
}

/**
 * Descarga de la conversación visible. opciones: { tablas, graficos, consideraciones }.
 */
export async function DescargarConversacion({
  direccionApi, identidad, conversacion, opciones, solicitarApi = SolicitarApi, capturar = CapturarGrafico
}) {
  const entradas = IntercambiosDescargables(conversacion).map((e) => EntradaConversacion(e, opciones, capturar));
  return solicitarApi(direccionApi, '/api/asistente/exportaciones/conversacion', {
    metodo: 'POST',
    identidad,
    archivo: true,
    json: { opciones, entradas }
  });
}
