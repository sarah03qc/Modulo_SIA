/*
SIA_CENCINAI — migracion 111_informe_unicidad_ambito
La clave de operacion evita un duplicado al reintentar el mismo informe.
El indice anterior solo usaba oficina_local_id. En Regional, Nacional y
Establecimiento esa columna puede ser NULL, y SQL Server trata ese NULL
como un mismo valor. Dos ambitos distintos con la misma clave chocaban.

La unicidad pasa a ser ambito, region, oficina, establecimiento y clave.
No modifica filas existentes. No se ejecuta desde la API.
Autora y responsable del proyecto: Sarah Priscilla Quesada Chaves.
Creacion: 2026-11-20.
*/
USE SIA_CENCINAI;
GO

SET NOCOUNT ON;
SET XACT_ABORT ON;
SET ANSI_NULLS ON;
SET QUOTED_IDENTIFIER ON;

IF OBJECT_ID(N'dbo.schema_migracion', N'U') IS NULL
    THROW 51111, N'Falta dbo.schema_migracion. Ejecute 001 antes de 111.', 1;

IF NOT EXISTS (
    SELECT 1 FROM dbo.schema_migracion
    WHERE codigo = N'071_informe_clave_unica' AND estado = N'APLICADA'
)
    THROW 51112, N'La migracion 071 no esta aplicada.', 1;

IF EXISTS (
    SELECT 1 FROM dbo.schema_migracion
    WHERE codigo = N'111_informe_unicidad_ambito' AND estado = N'APLICADA'
)
BEGIN
    PRINT N'111_informe_unicidad_ambito ya aplicada.';
    RETURN;
END

IF EXISTS (
    SELECT 1
    FROM dbo.inf_informe
    WHERE clave_archivo IS NOT NULL
    GROUP BY ambito_nivel, region_id, oficina_local_id,
             establecimiento_id, clave_archivo
    HAVING COUNT(*) > 1
)
    THROW 51113, N'Hay claves repetidas en el mismo ambito. No se cambia el indice.', 1;

BEGIN TRY
    BEGIN TRANSACTION;

    IF EXISTS (
        SELECT 1
        FROM sys.indexes
        WHERE name = N'UQ_inf_informe_clave'
          AND object_id = OBJECT_ID(N'dbo.inf_informe')
    )
        DROP INDEX UQ_inf_informe_clave ON dbo.inf_informe;

    IF NOT EXISTS (
        SELECT 1
        FROM sys.indexes
        WHERE name = N'UQ_inf_informe_operacion'
          AND object_id = OBJECT_ID(N'dbo.inf_informe')
    )
        CREATE UNIQUE INDEX UQ_inf_informe_operacion
            ON dbo.inf_informe (
                ambito_nivel,
                region_id,
                oficina_local_id,
                establecimiento_id,
                clave_archivo
            )
            WHERE clave_archivo IS NOT NULL;

    IF EXISTS (
        SELECT 1
        FROM sys.check_constraints
        WHERE name = N'CK_inf_informe_ambito_nivel'
          AND parent_object_id = OBJECT_ID(N'dbo.inf_informe')
    )
        ALTER TABLE dbo.inf_informe DROP CONSTRAINT CK_inf_informe_ambito_nivel;

    ALTER TABLE dbo.inf_informe ADD CONSTRAINT CK_inf_informe_ambito_nivel
        CHECK (ambito_nivel IN (
            N'OFICINA_LOCAL', N'REGION', N'NACIONAL', N'ESTABLECIMIENTO'
        ));

    IF EXISTS (
        SELECT 1
        FROM sys.check_constraints
        WHERE name = N'CK_inf_informe_ambito'
          AND parent_object_id = OBJECT_ID(N'dbo.inf_informe')
    )
        ALTER TABLE dbo.inf_informe DROP CONSTRAINT CK_inf_informe_ambito;

    ALTER TABLE dbo.inf_informe ADD CONSTRAINT CK_inf_informe_ambito CHECK (
        (ambito_nivel = N'REGION' AND region_id IS NOT NULL)
        OR (ambito_nivel = N'OFICINA_LOCAL' AND oficina_local_id IS NOT NULL)
        OR (ambito_nivel = N'NACIONAL')
        OR (ambito_nivel = N'ESTABLECIMIENTO')
    );

    INSERT INTO dbo.schema_migracion (codigo, orden, estado, aplicada_en)
    VALUES (
        N'111_informe_unicidad_ambito',
        111,
        N'APLICADA',
        CAST(SYSUTCDATETIME() AS datetime2(0))
    );

    COMMIT TRANSACTION;
END TRY
BEGIN CATCH
    IF @@TRANCOUNT > 0
        ROLLBACK TRANSACTION;
    THROW;
END CATCH
GO
