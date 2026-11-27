/*
SIA_CENCINAI — migracion 112_reporte_caso_instantanea
Conserva la instantánea del reporte individual para que no cambie
cuando el expediente se actualice. Las filas anteriores quedan NULL
y no se reconstruyen con el expediente vigente.
No modifica el estado del caso. No se ejecuta desde la API.
Autora y responsable del proyecto: Sarah Priscilla Quesada Chaves.
Creacion: 2026-11-27.
*/
USE SIA_CENCINAI;
GO

SET NOCOUNT ON;
SET XACT_ABORT ON;
SET ANSI_NULLS ON;
SET QUOTED_IDENTIFIER ON;

IF OBJECT_ID(N'dbo.schema_migracion', N'U') IS NULL
    THROW 51120, N'Falta dbo.schema_migracion. Ejecute 001 antes de 112.', 1;

IF NOT EXISTS (
    SELECT 1 FROM dbo.schema_migracion
    WHERE codigo = N'070_documents_and_reporting' AND estado = N'APLICADA'
)
    THROW 51121, N'La migracion 070 no esta aplicada.', 1;

IF EXISTS (
    SELECT 1 FROM dbo.schema_migracion
    WHERE codigo = N'112_reporte_caso_instantanea' AND estado = N'APLICADA'
)
BEGIN
    PRINT N'112_reporte_caso_instantanea ya aplicada.';
    RETURN;
END

BEGIN TRY
    BEGIN TRANSACTION;

    IF COL_LENGTH(N'dbo.doc_reporte_caso', N'instantanea_json') IS NULL
        ALTER TABLE dbo.doc_reporte_caso
            ADD instantanea_json nvarchar(max) NULL;

    INSERT INTO dbo.schema_migracion (codigo, orden, estado, aplicada_en)
    VALUES (
        N'112_reporte_caso_instantanea',
        112,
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
