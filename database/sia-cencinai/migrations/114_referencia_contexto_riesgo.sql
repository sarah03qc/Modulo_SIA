/*
SIA_CENCINAI — migracion 114_referencia_contexto_riesgo
Registra la documentacion obligatoria del contexto de riesgo de una
referencia nueva: individual, hogar-familiar y comunitario (CP-02,
reunion de validacion de diciembre de 2026).

Valores:
- FACTORES_IDENTIFICADOS: hay descripcion en el motivo FACTOR_RIESGO_* de ref_motivo.
- NINGUNO_IDENTIFICADO, SE_DESCONOCE y NO_APLICA: categoria revisada sin
  registrar un factor de riesgo. No generan fila en ref_motivo.
- NULL: referencia anterior a esta regla. No se completa retroactivamente.

Solo agrega columnas NULL. No modifica filas existentes ni otros objetos.
El permiso INSERT/SELECT de sia_cencinai_app sobre dbo.ref_contexto es de
tabla y cubre las columnas nuevas. No se ejecuta desde la API.
Autora y responsable del proyecto: Sarah Priscilla Quesada Chaves.
Creacion: 2026-12-16.
*/
USE SIA_CENCINAI;
GO

SET NOCOUNT ON;
SET XACT_ABORT ON;
SET ANSI_NULLS ON;
SET QUOTED_IDENTIFIER ON;

IF OBJECT_ID(N'dbo.schema_migracion', N'U') IS NULL
    THROW 51140, N'Falta dbo.schema_migracion. Ejecute 001 antes de 114.', 1;

IF NOT EXISTS (
    SELECT 1 FROM dbo.schema_migracion
    WHERE codigo = N'030_references' AND estado = N'APLICADA'
)
    THROW 51141, N'La migracion 030 no esta aplicada.', 1;

IF EXISTS (
    SELECT 1 FROM dbo.schema_migracion
    WHERE codigo = N'114_referencia_contexto_riesgo' AND estado = N'APLICADA'
)
BEGIN
    PRINT N'114_referencia_contexto_riesgo ya aplicada.';
    RETURN;
END

BEGIN TRY
    BEGIN TRANSACTION;

    IF COL_LENGTH(N'dbo.ref_contexto', N'riesgo_individual') IS NULL
        ALTER TABLE dbo.ref_contexto ADD
            riesgo_individual nvarchar(30) NULL,
            riesgo_hogar_familiar nvarchar(30) NULL,
            riesgo_comunitario nvarchar(30) NULL;

    COMMIT TRANSACTION;
END TRY
BEGIN CATCH
    IF @@TRANCOUNT > 0
        ROLLBACK TRANSACTION;
    THROW;
END CATCH
GO

IF EXISTS (
    SELECT 1 FROM dbo.schema_migracion
    WHERE codigo = N'114_referencia_contexto_riesgo' AND estado = N'APLICADA'
)
    RETURN;

BEGIN TRY
    BEGIN TRANSACTION;

    IF OBJECT_ID(N'dbo.CK_ref_contexto_riesgo', N'C') IS NULL
        ALTER TABLE dbo.ref_contexto WITH CHECK ADD CONSTRAINT CK_ref_contexto_riesgo CHECK (
            (riesgo_individual IS NULL
             OR riesgo_individual IN (N'FACTORES_IDENTIFICADOS', N'NINGUNO_IDENTIFICADO', N'SE_DESCONOCE', N'NO_APLICA'))
            AND (riesgo_hogar_familiar IS NULL
             OR riesgo_hogar_familiar IN (N'FACTORES_IDENTIFICADOS', N'NINGUNO_IDENTIFICADO', N'SE_DESCONOCE', N'NO_APLICA'))
            AND (riesgo_comunitario IS NULL
             OR riesgo_comunitario IN (N'FACTORES_IDENTIFICADOS', N'NINGUNO_IDENTIFICADO', N'SE_DESCONOCE', N'NO_APLICA'))
        );

    INSERT INTO dbo.schema_migracion (codigo, orden, estado, aplicada_en)
    VALUES (
        N'114_referencia_contexto_riesgo',
        114,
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
