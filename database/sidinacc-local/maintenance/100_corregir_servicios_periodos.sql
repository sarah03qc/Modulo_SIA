/*
  SIDINACC_LOCAL - maintenance/100_corregir_servicios_periodos.sql
  Creacion: 2026-12-14.

  SOLO DESARROLLO. Script administrativo para una instancia local ya poblada con 020/040 anteriores.
  No forma parte de la cadena 001-090 ni del acceso ordinario de SIA (que sigue siendo de solo lectura).
  Ejecutar con una cuenta administrativa local, nunca con sia_sidinacc_app.

  Corrige, sin borrar filas:
  1. CAF_SERVICIO: sustituye "Servicio Demo 1..3 (SINTETICO)" por las 7 modalidades de las boletas
     del procedimiento PRO.D-AI-P-01 (Anexo 2a y DNCC-DT-UIVCD-F-02). IDs 1..7 locales de compatibilidad.
  2. CAF_SERVICIO_CLIENTE: reasigna SER_idServicio de las filas sinteticas 2026 con la misma regla de 040
     (combinaciones de demostracion, no reglas de elegibilidad). Conserva SEC_idRegistro, persona, tipo,
     periodo y mes. Solo toca filas con PER_idPersona SYN-* y SEC_idRegistro = RCS_idPersona * 10 + (1..3).
  3. RCS_PERIODO: "Periodo 202x (DEMO)" -> "Periodo 202x" (descripcion local).

  Idempotente: la regla depende de persona, posicion, tipo y cantidad de servicios; repetirla no cambia nada.
  Transaccional (XACT_ABORT). Para ejecutar en desarrollo autorizado, cambie @permitir a 1 en una copia
  de trabajo; no deje ese valor en el repositorio.
*/
USE SIDINACC_LOCAL;
GO

SET NOCOUNT ON;
SET XACT_ABORT ON;

DECLARE @permitir bit = 0;
IF @permitir <> 1
    THROW 50110, N'Script 100 bloqueado. Cambie @permitir a 1 solo en desarrollo autorizado.', 1;

IF DB_NAME() <> N'SIDINACC_LOCAL'
    THROW 50111, N'Este script solo debe ejecutarse sobre SIDINACC_LOCAL.', 1;

IF EXISTS (SELECT 1 FROM dbo.CAF_PERSONA WHERE PER_idPersona NOT LIKE N'SYN-%')
    THROW 50112, N'Hay personas no sinteticas. Este script solo corrige la replica sintetica local.', 1;

DECLARE @cat TABLE (SER_idServicio int PRIMARY KEY, SER_descripcion nvarchar(100) NOT NULL);
INSERT INTO @cat VALUES
    (1, N'Atenci' + NCHAR(243) + N'n y Protecci' + NCHAR(243) + N'n Cotidiana diurna (APC diurno)'),
    (2, N'Distribuci' + NCHAR(243) + N'n de Alimentos a Familias (DAF)'),
    (3, N'Leche extramuros'),
    (4, N'Atenci' + NCHAR(243) + N'n y Protecci' + NCHAR(243) + N'n Cotidiana nocturna (APC nocturno)'),
    (5, N'S' + NCHAR(243) + N'lo Comidas Servidas (SCS)'),
    (6, N'Desarrollo de Habilidades para la Vida (DHAVI)'),
    (7, N'V' + NCHAR(237) + N'nculo Persona Adulta-Adolescente-Ni' + NCHAR(241) + N'a-Ni' + NCHAR(241) + N'o (VAANN)');

BEGIN TRY
    BEGIN TRANSACTION;

    UPDATE s SET SER_descripcion = c.SER_descripcion
    FROM dbo.CAF_SERVICIO AS s
    INNER JOIN @cat AS c ON c.SER_idServicio = s.SER_idServicio
    WHERE s.SER_descripcion <> c.SER_descripcion COLLATE Latin1_General_BIN2;
    PRINT CONCAT(N'CAF_SERVICIO actualizados: ', @@ROWCOUNT);

    INSERT INTO dbo.CAF_SERVICIO (SER_idServicio, SER_descripcion)
    SELECT c.SER_idServicio, c.SER_descripcion FROM @cat AS c
    WHERE NOT EXISTS (SELECT 1 FROM dbo.CAF_SERVICIO AS s WHERE s.SER_idServicio = c.SER_idServicio);
    PRINT CONCAT(N'CAF_SERVICIO insertados: ', @@ROWCOUNT);

    ;WITH filas AS (
        SELECT sc.SEC_idRegistro, sc.SER_idServicio,
               sc.SEC_idRegistro % 10 AS k,
               CASE WHEN sc.CAT_idTipoCliente = 1 THEN 1 ELSE 0 END AS es_nino,
               p.RCS_idPersona % 10 AS h,
               COUNT(*) OVER (PARTITION BY sc.PER_idPersona, sc.RCS_idPeriodo) AS c
        FROM dbo.CAF_SERVICIO_CLIENTE AS sc
        INNER JOIN dbo.CAF_PERSONA AS p ON p.PER_idPersona = sc.PER_idPersona
        WHERE sc.PER_idPersona LIKE N'SYN-%'
          AND sc.RCS_idPeriodo = 2026
          AND sc.SEC_idRegistro / 10 = p.RCS_idPersona
          AND sc.SEC_idRegistro % 10 BETWEEN 1 AND 3
    ), destino AS (
        SELECT SEC_idRegistro, SER_idServicio,
            CASE
                WHEN c = 1 AND es_nino = 1 THEN
                    CASE WHEN h <= 4 THEN 1 WHEN h = 5 THEN 4 WHEN h <= 7 THEN 3 WHEN h = 8 THEN 5 ELSE 6 END
                WHEN c = 1 THEN CASE WHEN h <= 6 THEN 3 ELSE 5 END
                WHEN c = 2 AND k = 1 THEN CASE WHEN es_nino = 1 AND h <= 7 THEN 1 ELSE 3 END
                WHEN c = 2 THEN 2
                WHEN k = 1 THEN 3
                WHEN k = 2 THEN 2
                ELSE 7
            END AS nuevo
        FROM filas
    )
    UPDATE sc SET SER_idServicio = d.nuevo
    FROM dbo.CAF_SERVICIO_CLIENTE AS sc
    INNER JOIN destino AS d ON d.SEC_idRegistro = sc.SEC_idRegistro
    WHERE sc.SER_idServicio <> d.nuevo;
    PRINT CONCAT(N'CAF_SERVICIO_CLIENTE reasignados: ', @@ROWCOUNT);

    UPDATE dbo.RCS_PERIODO
    SET RCS_descripcion = 'Per' + CHAR(237) + 'odo ' + CAST(CAST(RCS_idPeriodo AS int) AS varchar(10))
    WHERE RCS_descripcion LIKE '%(DEMO)%';
    PRINT CONCAT(N'RCS_PERIODO actualizados: ', @@ROWCOUNT);

    /* Comprobaciones dentro de la transaccion */
    IF EXISTS (SELECT 1 FROM dbo.CAF_SERVICIO WHERE SER_descripcion LIKE N'%SINTETIC%' OR SER_descripcion LIKE N'%Demo%')
        THROW 50113, N'Quedan servicios de relleno.', 1;
    IF EXISTS (SELECT 1 FROM dbo.CAF_SERVICIO_CLIENTE AS sc
               LEFT JOIN dbo.CAF_SERVICIO AS s ON s.SER_idServicio = sc.SER_idServicio
               LEFT JOIN dbo.CAF_PERSONA AS p ON p.PER_idPersona = sc.PER_idPersona
               WHERE s.SER_idServicio IS NULL OR p.PER_idPersona IS NULL)
        THROW 50114, N'Hay CAF_SERVICIO_CLIENTE huerfanos.', 1;
    IF EXISTS (SELECT 1 FROM dbo.CAF_SERVICIO_CLIENTE WHERE COALESCE(BIT_eliminado, 0) = 0
               GROUP BY PER_idPersona, RCS_idPeriodo, SER_idServicio HAVING COUNT(*) > 1)
        THROW 50115, N'Una persona quedo con el mismo servicio repetido en el periodo.', 1;

    COMMIT TRANSACTION;
    PRINT N'SIDINACC_LOCAL: servicios y periodos corregidos.';
END TRY
BEGIN CATCH
    IF @@TRANCOUNT > 0
        ROLLBACK TRANSACTION;
    THROW;
END CATCH;
GO
