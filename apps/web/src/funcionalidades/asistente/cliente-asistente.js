/*
 * Autora y responsable del proyecto: Sarah Priscilla Quesada Chaves.
 * Creación: 2026-12-10. Paso 8: Asistente de datos.
 *
 * Adaptador del contrato de POST /api/asistente/consultas (contrato 7.3 del agente, filtrado por Node).
 * Solo envía la pregunta: la identidad viaja en la sesión y el ámbito lo decide el servidor.
 * No interpreta SQL, catálogos ni autorización.
 */
import { SolicitarApi } from '../../servicios/cliente-api';

export const MAX_PREGUNTA = 2000;

// Estados del contrato del agente (src/chat_contract.py, STATUSES)
export const ESTADOS = Object.freeze([
  'exito', 'aclaracion', 'abstencion', 'error_controlado', 'bloqueo_seguridad', 'no_autorizado', 'contexto_invalido'
]);

const MENSAJES_HTTP = {
  0: 'No fue posible comunicarse con SIA. Revisa la conexión e intenta de nuevo.',
  401: 'Tu sesión ya no es válida. Sal y vuelve a ingresar para usar el Asistente de datos.',
  403: 'Tu perfil no tiene acceso al Asistente de datos.',
  413: 'La pregunta es demasiado extensa. Resúmela e intenta de nuevo.',
  503: 'El Asistente de datos no está disponible en este momento. El resto de SIA sigue funcionando.',
  504: 'El Asistente de datos tardó demasiado en responder. No se mostró ningún resultado.'
};

/**
 * Normaliza la pregunta como lo hace el servidor (sin cambiar su contenido).
 */
export function NormalizarPregunta(texto) {
  return typeof texto === 'string' ? texto.normalize('NFC').trim() : '';
}

/**
 * Envía una pregunta. Siempre resuelve:
 *  { tipo: 'respuesta', datos }  respuesta del contrato del agente (cualquier estado)
 *  { tipo: 'error', codigo, mensaje, reintentable }  la solicitud no llegó a producir una respuesta
 */
export async function ConsultarAsistente({ direccionApi, identidad, pregunta, solicitarApi = SolicitarApi }) {
  try {
    const datos = await solicitarApi(direccionApi, '/api/asistente/consultas', {
      metodo: 'POST',
      identidad,
      json: { pregunta }
    });
    if (!datos || typeof datos !== 'object' || !ESTADOS.includes(datos.status) || typeof datos.message !== 'string') {
      return { tipo: 'error', codigo: 'RESPUESTA_INVALIDA', mensaje: 'La respuesta del Asistente de datos no pudo interpretarse.', reintentable: true };
    }
    return { tipo: 'respuesta', datos };
  } catch (fallo) {
    const estado = fallo && Number.isInteger(fallo.estado) ? fallo.estado : 0;
    const mensaje = MENSAJES_HTTP[estado]
      || (estado === 400 && fallo.message ? fallo.message : 'No se completó la consulta. Intenta de nuevo.');
    return {
      tipo: 'error',
      codigo: `HTTP_${estado}`,
      mensaje,
      reintentable: estado === 0 || estado === 503 || estado === 504 || estado >= 500
    };
  }
}

/**
 * Disponibilidad del servicio, sin llamar al modelo. null = no se pudo comprobar.
 */
export async function ConsultarDisponibilidad({ direccionApi, identidad, solicitarApi = SolicitarApi }) {
  try {
    const datos = await solicitarApi(direccionApi, '/api/asistente/disponibilidad', { identidad });
    return datos && typeof datos.disponible === 'boolean' ? datos.disponible : null;
  } catch {
    return null;
  }
}
