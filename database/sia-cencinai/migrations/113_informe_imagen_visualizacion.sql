/*
SIA_CENCINAI — migracion 113_informe_imagen_visualizacion
Conserva el grafico ya renderizado de cada visualizacion del informe.
Las filas anteriores quedan NULL y su descarga posterior usa la serie.
No altera indicadores ni el corte. No se ejecuta desde la API.
Autora y responsable del proyecto: Sarah Priscilla Quesada Chaves.
Creacion: 2026-11-30.
*/
USE SIA_CENCINAI;
GO

SET NOCOUNT ON;
SET XACT_ABORT ON;
SET ANSI_NULLS ON;
SET QUOTED_IDENTIFIER ON;

IF OBJECT_ID(N'dbo.schema_migracion', N'U') IS NULL
    THROW 51130, N'Falta dbo.schema_migracion. Ejecute 001 antes de 113.', 1;

IF NOT EXISTS (
    SELECT 1 FROM dbo.schema_migracion
    WHERE codigo = N'070_documents_and_reporting' AND estado = N'APLICADA'
)
    THROW 51131, N'La migracion 070 no esta aplicada.', 1;

IF EXISTS (
    SELECT 1 FROM dbo.schema_migracion
    WHERE codigo = N'113_informe_imagen_visualizacion' AND estado = N'APLICADA'
)
BEGIN
    PRINT N'113_informe_imagen_visualizacion ya aplicada.';
    RETURN;
END

BEGIN TRY
    BEGIN TRANSACTION;

    IF COL_LENGTH(N'dbo.inf_visualizacion', N'imagen_png') IS NULL
        ALTER TABLE dbo.inf_visualizacion
            ADD imagen_png varbinary(max) NULL;

    INSERT INTO dbo.schema_migracion (codigo, orden, estado, aplicada_en)
    VALUES (
        N'113_informe_imagen_visualizacion',
        113,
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
