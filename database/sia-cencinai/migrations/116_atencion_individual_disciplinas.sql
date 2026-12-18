/*
SIA_CENCINAI - migracion 116_atencion_individual_disciplinas
Varias disciplinas en una atencion individual (CP-05, reunion de validacion
de diciembre de 2026).

Una atencion realizada en conjunto, por ejemplo por Nutricion y Psicologia,
sigue siendo UNA fila de dbo.ate_individual con dos filas en la tabla
asociativa nueva dbo.ate_individual_disciplina. Sigue el patron ya usado por
dbo.ate_grupal_disciplina, dbo.ses_disciplina y dbo.caso_plan_disciplina:
clave primaria (atencion, disciplina), que impide duplicados, y clave foranea
compuesta a dbo.cat_item con CHECK del catalogo DISCIPLINA.

Pasos, en una sola transaccion:
1. Crea dbo.ate_individual_disciplina.
2. Copia la disciplina de cada atencion historica (una fila por atencion).
3. Comprueba que toda atencion tiene al menos una disciplina y que el
   total de atenciones no cambio.
4. Retira de dbo.ate_individual la restriccion FK_ate_individual_disciplina,
   el CHECK CK_ate_individual_disciplina_catalogo y las columnas
   disciplina_item_id y disciplina_catalogo. Asi la disciplina tiene una
   sola fuente de verdad. ate_individual no admite UPDATE para la aplicacion,
   de modo que una columna duplicada no podria mantenerse sincronizada.
5. Concede SELECT e INSERT a rol_aplicacion y SELECT a los roles de lectura
   regional y nacional, igual que ate_grupal_disciplina en 090.

Idempotente: si ya esta aplicada termina sin cambios; cada paso comprueba
el estado actual. No modifica SIDINACC_LOCAL. Las semillas sinteticas 020,
030, 040 y 051 escriben la columna anterior: en un ambiente nuevo se
ejecutan antes de esta migracion. La cuenta sia_cencinai_app recibe su
permiso en security/110_grant_atencion_individual_disciplina_to_app.sql.
Ejecutar despues de un respaldo verificado de la base.
Autora y responsable del proyecto: Sarah Priscilla Quesada Chaves.
Creacion: 2026-12-18.
*/
USE SIA_CENCINAI;
GO

SET NOCOUNT ON;
SET XACT_ABORT ON;
SET ANSI_NULLS ON;
SET QUOTED_IDENTIFIER ON;

IF OBJECT_ID(N'dbo.schema_migracion', N'U') IS NULL
    THROW 51160, N'Falta dbo.schema_migracion. Ejecute 001 antes de 116.', 1;

IF NOT EXISTS (
    SELECT 1 FROM dbo.schema_migracion
    WHERE codigo = N'115_referencia_condiciones_motivo' AND estado = N'APLICADA'
)
    THROW 51161, N'La migracion 115 no esta aplicada.', 1;

IF EXISTS (
    SELECT 1 FROM dbo.schema_migracion
    WHERE codigo = N'116_atencion_individual_disciplinas' AND estado = N'APLICADA'
)
BEGIN
    PRINT N'116_atencion_individual_disciplinas ya aplicada.';
    RETURN;
END

BEGIN TRY
    BEGIN TRANSACTION;

    DECLARE @atenciones_antes int = (SELECT COUNT(*) FROM dbo.ate_individual);

    IF OBJECT_ID(N'dbo.ate_individual_disciplina', N'U') IS NULL
    BEGIN
        CREATE TABLE dbo.ate_individual_disciplina
        (
            atencion_individual_id bigint NOT NULL,
            disciplina_item_id bigint NOT NULL,
            disciplina_catalogo nvarchar(40) NOT NULL,
            CONSTRAINT PK_ate_individual_disciplina
                PRIMARY KEY CLUSTERED (atencion_individual_id, disciplina_item_id),
            CONSTRAINT FK_ate_individual_disciplina_atencion
                FOREIGN KEY (atencion_individual_id)
                REFERENCES dbo.ate_individual (atencion_individual_id)
                ON DELETE NO ACTION ON UPDATE NO ACTION,
            CONSTRAINT FK_ate_individual_disciplina_item
                FOREIGN KEY (disciplina_item_id, disciplina_catalogo)
                REFERENCES dbo.cat_item (cat_item_id, codigo_catalogo)
                ON DELETE NO ACTION ON UPDATE NO ACTION,
            CONSTRAINT CK_ate_individual_disciplina_catalogo_item
                CHECK (disciplina_catalogo = N'DISCIPLINA')
        );

        CREATE INDEX IX_ate_individual_disciplina_item
            ON dbo.ate_individual_disciplina (disciplina_item_id, atencion_individual_id);
    END

    IF COL_LENGTH(N'dbo.ate_individual', N'disciplina_item_id') IS NOT NULL
    BEGIN
        EXEC (N'
INSERT INTO dbo.ate_individual_disciplina (
    atencion_individual_id, disciplina_item_id, disciplina_catalogo
)
SELECT a.atencion_individual_id, a.disciplina_item_id, a.disciplina_catalogo
FROM dbo.ate_individual AS a
WHERE NOT EXISTS (
    SELECT 1 FROM dbo.ate_individual_disciplina AS d
    WHERE d.atencion_individual_id = a.atencion_individual_id
      AND d.disciplina_item_id = a.disciplina_item_id
);');

        EXEC (N'
IF EXISTS (
    SELECT 1 FROM dbo.ate_individual AS a
    WHERE NOT EXISTS (
        SELECT 1 FROM dbo.ate_individual_disciplina AS d
        WHERE d.atencion_individual_id = a.atencion_individual_id
          AND d.disciplina_item_id = a.disciplina_item_id
          AND d.disciplina_catalogo = a.disciplina_catalogo
    )
)
    THROW 51162, N''Una atencion historica no conservo su disciplina.'', 1;');
    END

    IF EXISTS (
        SELECT 1 FROM dbo.ate_individual AS a
        WHERE NOT EXISTS (
            SELECT 1 FROM dbo.ate_individual_disciplina AS d
            WHERE d.atencion_individual_id = a.atencion_individual_id
        )
    )
        THROW 51163, N'Hay atenciones individuales sin disciplina.', 1;

    IF OBJECT_ID(N'dbo.FK_ate_individual_disciplina', N'F') IS NOT NULL
        ALTER TABLE dbo.ate_individual DROP CONSTRAINT FK_ate_individual_disciplina;

    IF OBJECT_ID(N'dbo.CK_ate_individual_disciplina_catalogo', N'C') IS NOT NULL
        ALTER TABLE dbo.ate_individual DROP CONSTRAINT CK_ate_individual_disciplina_catalogo;

    IF COL_LENGTH(N'dbo.ate_individual', N'disciplina_item_id') IS NOT NULL
    BEGIN
        IF DATABASE_PRINCIPAL_ID(N'rol_lectura_regional') IS NOT NULL
            EXEC (N'REVOKE SELECT ON dbo.ate_individual (disciplina_item_id, disciplina_catalogo) FROM rol_lectura_regional;');
        IF DATABASE_PRINCIPAL_ID(N'rol_lectura_nacional') IS NOT NULL
            EXEC (N'REVOKE SELECT ON dbo.ate_individual (disciplina_item_id, disciplina_catalogo) FROM rol_lectura_nacional;');
        DECLARE @estadisticas nvarchar(max) = N'';
        SELECT @estadisticas = @estadisticas
            + N'DROP STATISTICS dbo.ate_individual.' + QUOTENAME(s.name) + N';'
        FROM sys.stats AS s
        INNER JOIN sys.stats_columns AS c
            ON c.object_id = s.object_id AND c.stats_id = s.stats_id
        WHERE s.object_id = OBJECT_ID(N'dbo.ate_individual')
          AND s.auto_created = 1
          AND COL_NAME(c.object_id, c.column_id) IN (N'disciplina_item_id', N'disciplina_catalogo');
        IF LEN(@estadisticas) > 0
            EXEC (@estadisticas);
        EXEC (N'ALTER TABLE dbo.ate_individual DROP COLUMN disciplina_item_id, disciplina_catalogo;');
    END

    IF (SELECT COUNT(*) FROM dbo.ate_individual) <> @atenciones_antes
        THROW 51164, N'El total de atenciones individuales cambio.', 1;

    IF DATABASE_PRINCIPAL_ID(N'rol_aplicacion') IS NOT NULL
        GRANT SELECT, INSERT ON dbo.ate_individual_disciplina TO rol_aplicacion;
    IF DATABASE_PRINCIPAL_ID(N'rol_lectura_regional') IS NOT NULL
        GRANT SELECT ON dbo.ate_individual_disciplina TO rol_lectura_regional;
    IF DATABASE_PRINCIPAL_ID(N'rol_lectura_nacional') IS NOT NULL
        GRANT SELECT ON dbo.ate_individual_disciplina TO rol_lectura_nacional;

    INSERT INTO dbo.schema_migracion (codigo, orden, estado, aplicada_en)
    VALUES (
        N'116_atencion_individual_disciplinas',
        116,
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
