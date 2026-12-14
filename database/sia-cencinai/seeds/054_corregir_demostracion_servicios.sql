/*
SIA_CENCINAI - semilla 054_corregir_demostracion_servicios
Creacion: 2026-12-14.

SOLO DESARROLLO. Corrige, dentro del entorno de demostracion, textos de relleno que quedaron
guardados antes de corregir el catalogo de servicios de SIDINACC_LOCAL
(database/sidinacc-local/maintenance/100_corregir_servicios_periodos.sql, que debe aplicarse antes).

1. ref_contexto.servicios_texto de referencias sinteticas (per_id_persona SYN-*) que contienen
   "Servicio Demo ... (SINTETICO)" o "Servicio sintetico de prueba": se recalcula con los servicios
   2026 de la persona en SIDINACC_LOCAL, con el mismo orden y separador que usa la API
   (reference-snapshot.js). Si la persona no tiene servicios, queda NULL.
   No cambia el comportamiento de preservacion historica de la aplicacion: es una correccion
   puntual de datos sinteticos, no una actualizacion de snapshots productivos.
2. cat_item TIPO_ATENCION SYN_TALLER: la etiqueta "Tipo sintetico de taller" pasa a "Taller".
   Conserva cat_item_id, codigo y version (las atenciones grupales siguen apuntando al mismo item).
   NEEDS_VALIDATION: la tipologia de atencion grupal sigue pendiente (FUNCTIONAL_SPEC_v0.8 17.8);
   "Taller" se toma de PRO.D-AI-P-01 (talleres educativos grupales de los profesionales del E.I.).

No borra filas. Idempotente: una segunda ejecucion no encuentra filas que corregir.
Requiere una cuenta administrativa local con lectura en SIDINACC_LOCAL.
Para ejecutar en desarrollo, cambie @permitir a 1 en una copia de trabajo.
*/
USE SIA_CENCINAI;
GO

SET NOCOUNT ON;
SET XACT_ABORT ON;

DECLARE @permitir bit = 0;
IF @permitir <> 1
    THROW 51170, N'Semilla 054 bloqueada. Cambie @permitir a 1 solo en desarrollo autorizado.', 1;

IF DB_ID(N'SIDINACC_LOCAL') IS NULL
    THROW 51171, N'No existe SIDINACC_LOCAL en esta instancia.', 1;

IF EXISTS (SELECT 1 FROM SIDINACC_LOCAL.dbo.CAF_SERVICIO
           WHERE SER_descripcion LIKE N'%SINTETIC%' OR SER_descripcion LIKE N'%Demo%')
    THROW 51172, N'Aplique primero SIDINACC_LOCAL maintenance/100_corregir_servicios_periodos.sql.', 1;

BEGIN TRY
    BEGIN TRANSACTION;

    ;WITH servicios AS (
        SELECT x.PER_idPersona,
               STRING_AGG(CAST(x.SER_descripcion AS nvarchar(max)), N'; ')
                   WITHIN GROUP (ORDER BY x.SER_descripcion, x.SER_idServicio) AS texto
        FROM (
            SELECT DISTINCT sc.PER_idPersona, s.SER_idServicio, s.SER_descripcion
            FROM SIDINACC_LOCAL.dbo.CAF_SERVICIO_CLIENTE AS sc
            INNER JOIN SIDINACC_LOCAL.dbo.CAF_SERVICIO AS s ON s.SER_idServicio = sc.SER_idServicio
            WHERE sc.RCS_idPeriodo = 2026 AND COALESCE(sc.BIT_eliminado, 0) = 0
        ) AS x
        GROUP BY x.PER_idPersona
    )
    UPDATE c
    SET servicios_texto = LEFT(s.texto, 500)
    FROM dbo.ref_contexto AS c
    INNER JOIN dbo.ref_referencia AS r ON r.referencia_id = c.referencia_id
    LEFT JOIN servicios AS s ON s.PER_idPersona = r.per_id_persona COLLATE DATABASE_DEFAULT
    WHERE r.per_id_persona LIKE N'SYN-%'
      AND (c.servicios_texto LIKE N'%Servicio Demo%' OR c.servicios_texto LIKE N'%sintetic%');
    PRINT CONCAT(N'ref_contexto.servicios_texto corregidos: ', @@ROWCOUNT);

    UPDATE dbo.cat_item
    SET etiqueta = N'Taller'
    WHERE codigo_catalogo = N'TIPO_ATENCION' AND codigo = N'SYN_TALLER'
      AND etiqueta <> N'Taller';
    PRINT CONCAT(N'TIPO_ATENCION reetiquetados: ', @@ROWCOUNT);

    IF EXISTS (SELECT 1 FROM dbo.ref_contexto
               WHERE servicios_texto LIKE N'%Servicio Demo%' OR servicios_texto LIKE N'%sintetic%')
        THROW 51173, N'Quedan instantaneas con servicios de relleno.', 1;

    COMMIT TRANSACTION;
    PRINT N'SIA_CENCINAI: instantaneas de servicios y etiqueta de tipo de atencion corregidas.';
END TRY
BEGIN CATCH
    IF @@TRANCOUNT > 0
        ROLLBACK TRANSACTION;
    THROW;
END CATCH
GO
