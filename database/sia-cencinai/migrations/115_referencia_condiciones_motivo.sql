/*
SIA_CENCINAI - migracion 115_referencia_condiciones_motivo
Condiciones especificas de dos motivos de referencia (CP-03 y CP-04,
reunion de validacion de diciembre de 2026, catalogos confirmados por
Alina Gamboa):

- grupo MALNUTRICION, motivo CONDICION_MALNUTRICION:
  OBESIDAD, SOBREPESO, DESNUTRICION, DESNUTRICION_SEVERA, BAJO_PESO,
  BAJO_PESO_SEVERO, PESO_ALTO, BAJA_TALLA, BAJA_TALLA_SEVERA.
- grupo NECESIDAD_ESPECIAL, motivo MALNUTRICION_NECESIDADES_ESPECIALES:
  SINDROME_DOWN, ACONDROPLASIA, PARALISIS_CEREBRAL_INFANTIL,
  OTRA_NECESIDAD_ESPECIAL (exige especificacion).

Una fila por condicion seleccionada. Permite contar referencias por
condicion sin leer texto libre. La restriccion UQ (motivo_id, condicion_codigo) impide
duplicados. La API (reference-rules.js) exige que el grupo corresponda al
motivo; esa correspondencia no se expresa con un CHECK porque el codigo
del motivo vive en cat_item.

Solo crea una tabla nueva. No modifica ref_motivo ni filas existentes:
las referencias anteriores conservan su especificacion textual y no tienen
condiciones. No se ejecuta desde la API. El permiso de la cuenta de
aplicacion se concede en security/100_grant_referencia_condiciones_to_app.sql.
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
    THROW 51150, N'Falta dbo.schema_migracion. Ejecute 001 antes de 115.', 1;

IF NOT EXISTS (
    SELECT 1 FROM dbo.schema_migracion
    WHERE codigo = N'114_referencia_contexto_riesgo' AND estado = N'APLICADA'
)
    THROW 51151, N'La migracion 114 no esta aplicada.', 1;

IF EXISTS (
    SELECT 1 FROM dbo.schema_migracion
    WHERE codigo = N'115_referencia_condiciones_motivo' AND estado = N'APLICADA'
)
BEGIN
    PRINT N'115_referencia_condiciones_motivo ya aplicada.';
    RETURN;
END

BEGIN TRY
    BEGIN TRANSACTION;

    IF OBJECT_ID(N'dbo.ref_motivo_condicion', N'U') IS NULL
    BEGIN
        CREATE TABLE dbo.ref_motivo_condicion
        (
            motivo_condicion_id bigint IDENTITY(1, 1) NOT NULL,
            motivo_id bigint NOT NULL,
            grupo nvarchar(30) NOT NULL,
            condicion_codigo nvarchar(40) NOT NULL,
            especificacion nvarchar(200) NULL,
            CONSTRAINT PK_ref_motivo_condicion PRIMARY KEY CLUSTERED (motivo_condicion_id),
            CONSTRAINT UQ_ref_motivo_condicion UNIQUE (motivo_id, condicion_codigo),
            CONSTRAINT FK_ref_motivo_condicion_motivo
                FOREIGN KEY (motivo_id) REFERENCES dbo.ref_motivo (motivo_id)
                ON DELETE NO ACTION ON UPDATE NO ACTION,
            CONSTRAINT CK_ref_motivo_condicion_codigo CHECK (
                (grupo = N'MALNUTRICION' AND condicion_codigo IN (
                    N'OBESIDAD', N'SOBREPESO', N'DESNUTRICION', N'DESNUTRICION_SEVERA',
                    N'BAJO_PESO', N'BAJO_PESO_SEVERO', N'PESO_ALTO', N'BAJA_TALLA',
                    N'BAJA_TALLA_SEVERA'))
                OR (grupo = N'NECESIDAD_ESPECIAL' AND condicion_codigo IN (
                    N'SINDROME_DOWN', N'ACONDROPLASIA', N'PARALISIS_CEREBRAL_INFANTIL',
                    N'OTRA_NECESIDAD_ESPECIAL'))
            ),
            CONSTRAINT CK_ref_motivo_condicion_especificacion CHECK (
                (condicion_codigo = N'OTRA_NECESIDAD_ESPECIAL'
                 AND especificacion IS NOT NULL AND LEN(LTRIM(RTRIM(especificacion))) > 0)
                OR (condicion_codigo <> N'OTRA_NECESIDAD_ESPECIAL' AND especificacion IS NULL)
            )
        );

        CREATE INDEX IX_ref_motivo_condicion_codigo
            ON dbo.ref_motivo_condicion (grupo, condicion_codigo, motivo_id);
    END

    INSERT INTO dbo.schema_migracion (codigo, orden, estado, aplicada_en)
    VALUES (
        N'115_referencia_condiciones_motivo',
        115,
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
