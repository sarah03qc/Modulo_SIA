/*
SIA-CENCINAI
Permiso minimo de sia_cencinai_app sobre las disciplinas de la atencion
individual (CP-05, migracion 116).
Autora y responsable del proyecto: Sarah Priscilla Quesada Chaves.
Creacion: 2026-12-18.

Este script NO es una migracion de esquema y la API no lo ejecuta.
Lo aplica, por separado, un principal administrativo del ambiente local,
despues de 116_atencion_individual_disciplinas.

El registro inserta las disciplinas en la misma transaccion que
ate_individual; el expediente y la reporteria las leen. No concede UPDATE
ni DELETE: una atencion registrada no se edita.

Revocacion:
  REVOKE SELECT, INSERT ON dbo.ate_individual_disciplina FROM sia_cencinai_app;
*/
USE SIA_CENCINAI;
GO

IF DB_NAME() <> N'SIA_CENCINAI'
    THROW 51110, N'Este script solo debe ejecutarse sobre SIA_CENCINAI.', 1;

IF DATABASE_PRINCIPAL_ID(N'sia_cencinai_app') IS NULL
    THROW 51111, N'Falta el usuario sia_cencinai_app.', 1;

IF OBJECT_ID(N'dbo.ate_individual_disciplina', N'U') IS NULL
    THROW 51112, N'Falta dbo.ate_individual_disciplina. Aplique la migracion 116.', 1;

IF IS_ROLEMEMBER(N'db_owner', N'sia_cencinai_app') = 1
    OR IS_ROLEMEMBER(N'db_datawriter', N'sia_cencinai_app') = 1
    OR IS_ROLEMEMBER(N'db_datareader', N'sia_cencinai_app') = 1
    THROW 51113, N'La cuenta de aplicacion no debe pertenecer a un rol amplio.', 1;

GRANT SELECT, INSERT ON dbo.ate_individual_disciplina TO sia_cencinai_app;
GO
