/*
 * Autora y responsable del proyecto: Sarah Priscilla Quesada Chaves.
 * Creación: 2026-11-27.
 * Conserva capturas extensas en la sesión del navegador.
 * No guarda el contenido en el servidor ni en registros de auditoría.
 */

const PREFIJO = 'sia-captura:';

function Clave(flujo, identidad) {
  return `${PREFIJO}${flujo}:${identidad || 'sesion'}`;
}

export function GuardarCaptura(flujo, identidad, valor) {
  try {
    sessionStorage.setItem(Clave(flujo, identidad), JSON.stringify({
      guardadoEn: new Date().toISOString(),
      valor
    }));
  } catch (error) {
    void error;
  }
}

export function LeerCaptura(flujo, identidad) {
  try {
    const texto = sessionStorage.getItem(Clave(flujo, identidad));
    if (!texto) {
      return null;
    }
    const datos = JSON.parse(texto);
    if (!datos || typeof datos !== 'object' || !datos.valor) {
      return null;
    }
    return datos;
  } catch (error) {
    void error;
    return null;
  }
}

export function DescartarCaptura(flujo, identidad) {
  try {
    sessionStorage.removeItem(Clave(flujo, identidad));
  } catch (error) {
    void error;
  }
}
