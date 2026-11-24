'use strict';

const { ErrorInfraestructura } = require('../../common/errors');

/*
  HU-009 CA-06 y RF-017.
  La vista dbo.caso_lista_establecimiento expone identificador, estado, prioridad y fechas.
  No se consulta ses_valoracion, factores, riesgo, proteccion, plan ni atenciones.
  El SELECT de sia_cencinai_app sobre la vista se concede fuera de la API.
  El ambito lo aplica este lector, no el permiso SQL. Si el motor deniega la lectura,
  la consulta se informa como bloqueada y no se simulan casos.
*/

/**
 * Convierte una lista de establecimientos en parámetros nombrados.
 * El ámbito entra a SQL sin pegar los identificadores en el texto.
 */
function VincularListaIdentificadores(columnSql, ids, parameters) {
  const names = ids.map((id, index) => {
    const name = `establishment${index}`;
    parameters[name] = id;
    return `@${name}`;
  });
  return `${columnSql} IN (${names.join(', ')})`;
}

/**
 * Arma la consulta del resumen de casos para una persona y un ámbito.
 *
 * Recibe el ámbito ya resuelto. Filtra por persona y, según el nivel,
 * por región, oficina o establecimientos. No trae valoración, riesgo ni plan.
 */
function ConstruirSqlResumenCasos(scope) {
  const parameters = {};
  const clauses = ['case_list.per_id_persona = @personId'];
  // Cada ancla presente estrecha. Nacional sin filtro no agrega región ni oficina
  if (scope.regionId !== null && scope.regionId !== undefined) {
    parameters.regionId = scope.regionId;
    clauses.push('case_list.region_id = @regionId');
  }
  if (scope.localOfficeId !== null && scope.localOfficeId !== undefined) {
    parameters.localOfficeId = scope.localOfficeId;
    clauses.push('case_list.oficina_local_id = @localOfficeId');
  }
  if (Array.isArray(scope.establishmentIds)) {
    clauses.push(VincularListaIdentificadores('case_list.establecimiento_id', scope.establishmentIds, parameters));
  }
  return {
    parameters,
    // El estilo 23 de CONVERT deja la fecha como YYYY-MM-DD, sin hora
    sql: `
SELECT
  case_list.caso_id,
  case_list.estado,
  case_list.prioridad_codigo,
  CONVERT(char(10), case_list.fecha_apertura, 23) AS fecha_apertura,
  CONVERT(char(10), case_list.fecha_cierre, 23) AS fecha_cierre
FROM dbo.caso_lista_establecimiento AS case_list
WHERE ${clauses.join('\n  AND ')}
ORDER BY case_list.fecha_apertura, case_list.caso_id
`
  };
}

/**
 * Pasa una fila de la vista al resumen que usa el servicio.
 * Las fechas ya vienen como texto de año, mes y día.
 */
function MapearCaso(row) {
  return {
    caseId: row.caso_id,
    status: row.estado,
    priority: row.prioridad_codigo,
    openedOn: row.fecha_apertura,
    closedOn: row.fecha_cierre
  };
}

/**
 * Lee resúmenes de caso en SIA_CENCINAI.
 * El ámbito lo aplica esta consulta. El permiso SQL es el de la cuenta técnica.
 */
function CrearLectorResumenCasos(client) {
  return {
    /**
     * Lista los casos visibles de la persona dentro del ámbito.
     *
     * Si la cuenta no tiene permiso de lectura, no inventa casos:
     * informa la consulta como bloqueada. Otro error de base se propaga.
     */
    async ListarResumenesAutorizados(personId, scope) {
      if (!client || typeof client.query !== 'function') {
        throw new ErrorInfraestructura('La base del módulo no está disponible.');
      }
      const statement = ConstruirSqlResumenCasos(scope);
      try {
        const rows = await client.query(statement.sql, {
          ...statement.parameters,
          personId
        });
        return {
          availability: 'AVAILABLE',
          items: rows.map(MapearCaso)
        };
      } catch (error) {
        if (error && error.permissionDenied) {
          return {
            availability: 'BLOCKED',
            items: null
          };
        }
        throw error;
      }
    }
  };
}

module.exports = {
  ConstruirSqlResumenCasos,
  CrearLectorResumenCasos
};
