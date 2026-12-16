/*
SIA-CENCINAI
Permiso minimo de sia_cencinai_app sobre las condiciones especificas de los
motivos de referencia (CP-03 y CP-04, migracion 115).
Autora y responsable del proyecto: Sarah Priscilla Quesada Chaves.
Creacion: 2026-12-16.

Este script NO es una migracion de esquema y la API no lo ejecuta.
Lo aplica, por separado, un principal administrativo del ambiente local,
despues de 115_referencia_condiciones_motivo.

El envio inserta las condiciones en la misma transaccion que ref_motivo y la
consulta las lee. No concede UPDATE ni DELETE: una referencia enviada no se edita.

Revocacion:
  REVOKE SELECT, INSERT ON dbo.ref_motivo_condicion FROM sia_cencinai_app;
*/
USE SIA_CENCINAI;
GO

IF DB_NAME() <> N'SIA_CENCINAI'
    THROW 51100, N'Este script solo debe ejecutarse sobre SIA_CENCINAI.', 1;

IF DATABASE_PRINCIPAL_ID(N'sia_cencinai_app') IS NULL
    THROW 51101, N'Falta el usuario sia_cencinai_app.', 1;

IF OBJECT_ID(N'dbo.ref_motivo_condicion', N'U') IS NULL
    THROW 51102, N'Falta dbo.ref_motivo_condicion. Aplique la migracion 115.', 1;

IF IS_ROLEMEMBER(N'db_owner', N'sia_cencinai_app') = 1
    OR IS_ROLEMEMBER(N'db_datawriter', N'sia_cencinai_app') = 1
    OR IS_ROLEMEMBER(N'db_datareader', N'sia_cencinai_app') = 1
    THROW 51103, N'La cuenta de aplicacion no debe pertenecer a un rol amplio.', 1;

GRANT SELECT, INSERT ON dbo.ref_motivo_condicion TO sia_cencinai_app;
GO
