# Módulo de referencias

Lote 02. Historias HU-013 a HU-017. Casos de uso CU-04, CU-05 y la consulta de CU-06. No incluye sesiones, valoración ni apertura de caso.

## Capas

`apps/api/src/modules/references/`

| Pieza | Responsabilidad |
| --- | --- |
| `reference-routes.js` | HTTP. Exige la capacidad |
| `reference-validation.js` | DTO. Rechaza estado, comprobante y responsable sustituto |
| `reference-service.js` | Ámbito, persona, catálogo, envío, consulta, plantilla y documento |
| `reference-rules.js` | Consecutivo, motivos, contexto de riesgo y textos |
| `reference-snapshot.js` | Contexto histórico tomado de la réplica antes de la transacción |
| `reference-repository.js` | SQL parametrizado y transacción de envío |
| `reference-template.js` | Libro Excel. No ejecuta fórmulas |
| `reference-document.js` | HTML imprimible. No modifica la referencia |

La autorización sigue en `capabilities.js` y `authorization-policy.js`. No hay un rol nuevo. Establecimiento recibe `referral.create`, `referral.read`, `referral.read.detail`, `referral.print` y `referral.import`. Oficina Local las hereda. ACT-02, ACT-03 y ACT-04 no se separan.

## API

Prefijo `/api/references`. La sesión sintética sigue limitada a `development` y `test`.

| Método y ruta | Capacidad | Efecto |
| --- | --- | --- |
| `GET /catalogs` | `referral.create` | Vías, orígenes, motivos vigentes con `conditions` (CP-03 y CP-04) y `riskContext` (opciones y ejemplos de CP-01) |
| `GET /template` | `referral.import` | Descarga `SIA-REF-PLANTILLA-3` |
| `POST /template` | `referral.import` | Precarga. No envía ni reserva consecutivo |
| `POST /validation` | `referral.create` | Revisión. No escribe la referencia |
| `POST /` | `referral.create` | Envío transaccional |
| `GET /` | `referral.read` | Listado del ámbito, con total |
| `GET /:referenceId` | `referral.read.detail` | Detalle o `404` si está fuera del ámbito |
| `GET /:referenceId/document` | `referral.print` | HTML. Registra impresión |
| `GET /drafts`, `PUT /drafts`, `DELETE /drafts/:draftId` | `referral.create` | Borrador del autor |

El listado acepta `page`, `pageSize` (máximo 50), `name`, `identification`, `consecutive`, `status`, `attentionRoute`, `origin`, `category` y `establishmentId`. El ámbito no sale de esos parámetros: lo resuelve el contexto. Un recurso ajeno responde `404` con el mismo texto que uno inexistente.

Errores habituales: `400` de validación, `401` sin sesión, `403` sin capacidad, `409` por caso activo o consecutivo duplicado, `413` si el archivo supera 1 MB.

## Consecutivo

El sistema no lo genera ni exige correlatividad. Lo canónico es mayúsculas, sin espacios, con el patrón `DNCC-DRXX-OLXXX-{código}-REF-XXX-20XX`. Los códigos regionales aceptados son CS, HN, CH, HC, BR, CN, PC, CO y CE.

El segmento del establecimiento debe ser el de la persona referida. RF-115 no exige que el segmento de Oficina Local ni el regional coincidan con la ubicación de la persona. El identificador técnico es `referencia_id`.

## Envío

La lectura de SIDINACC termina antes de la transacción. Dentro de ella, con `READ COMMITTED`:

1. Bloquea o crea `vinculo_persona`.
2. Si existe un caso `ACTIVO`, revierte con el error `52110` y un mensaje fijo, sin columnas del expediente.
3. Inserta la referencia en `PENDIENTE_REVISION`, el contexto y los motivos.
4. Borra el borrador del autor para esa persona, si existe.
5. Inserta `aud_evento` con la acción `ENVIO`.
6. Confirma.

`enviada_en` y `creada_en` salen de `SYSUTCDATETIME()`. El responsable, quien envía y quien crea son el `principalId` del servidor. Un interbloqueo `1205` se reintenta hasta tres veces. El duplicado `2601` no se reintenta ni propone otro número. Una referencia pendiente no se trata como caso activo.

## Contexto de riesgo (CP-01 y CP-02)

Decisión de la reunión de validación de diciembre de 2026. Registro:
`docs/decisions/0006-reunion-validacion-diciembre-2026.md`.

El cuerpo de `POST /validation` y `POST /` lleva `riskContext` con
`INDIVIDUAL`, `HOGAR_FAMILIAR` y `COMUNITARIO`. Valores:
`FACTORES_IDENTIFICADOS`, `NINGUNO_IDENTIFICADO`, `SE_DESCONOCE` y
`NO_APLICA`. Las tres claves son obligatorias en una referencia nueva.
Con `FACTORES_IDENTIFICADOS` el motivo `FACTOR_RIESGO_*` debe venir en
`motives` con su descripción; con las demás opciones no debe venir.
El estado se guarda en `ref_contexto` (`riesgo_individual`,
`riesgo_hogar_familiar`, `riesgo_comunitario`, migración 114). El detalle,
la revisión y el documento devuelven `riskContext` como lista de tres
categorías, o `null` para una referencia anterior a la regla.

## Condiciones de malnutrición y necesidades especiales (CP-03 y CP-04)

Registro: `docs/decisions/0006-reunion-validacion-diciembre-2026.md`, parte 2.

Los motivos `CONDICION_MALNUTRICION` y `MALNUTRICION_NECESIDADES_ESPECIALES`
llevan `conditions`, una lista de `{ code, specification }` dentro del motivo.
Al menos una es obligatoria. Los códigos y etiquetas están en
`MOTIVE_CONDITION_GROUPS`; solo `OTRA_NECESIDAD_ESPECIAL` admite y exige
`specification` (hasta 200 caracteres). Los demás motivos no admiten
`conditions`. `specification` del motivo queda como observación opcional.
Se guardan en `ref_motivo_condicion` (migración 115). El detalle, la revisión
y el documento devuelven `conditions` por motivo, con `group`, `code`,
`label` y `specification`; una referencia anterior devuelve `[]`.

## Contexto histórico

`ref_contexto` guarda encargado, relación, contacto, dirección, servicios, nombres territoriales, edad y fecha de nacimiento disponibles al enviar. Esos valores se leen en el detalle y en el documento.

El nombre y el sexo no tienen columna. La respuesta los marca `CURRENT_INSTITUTIONAL` cuando la persona sigue en el ámbito, o `UNAVAILABLE` si no. No se escriben dentro de otro campo. Agregar `nombre_persona` y `sexo_informado` a `ref_contexto` queda propuesto y no ejecutado: sería una migración de esquema.

La edad usa la fecha de la referencia. La zona horaria institucional sigue `NEEDS_VALIDATION`; el instante persistido es UTC del motor.

## Plantilla

Versión técnica `SIA-REF-PLANTILLA-3`. Hoja `Referencia`, una fila de datos, encabezados fijos. La versión 2 agregó a la versión 1 las columnas `contexto_riesgo_individual`, `contexto_riesgo_hogar_familiar` y `contexto_riesgo_comunitario`. La versión 3 agrega `condiciones_malnutricion` y `condiciones_necesidades_especiales` (códigos separados por `|`) y `otra_necesidad_especial`. Un archivo de la versión 1 o 2 se sigue leyendo: el contexto de riesgo (versión 1) y las condiciones quedan pendientes y se completan en el formulario antes del envío; no se inventan. El texto libre del motivo se conserva como observación. `exceljs` 4.4.0 lee y escribe el libro. Se rechaza un paquete con macros, enlaces externos, fórmulas o texto enriquecido. El archivo máximo es 1 MB.

La precarga devuelve el mismo cuerpo que el envío manual, sin responsable. Confirmar llama a `submitReferral`. HU-014 sigue en propuesta de diseño validada: este libro no es el formulario gráfico definitivo.

El catálogo vigente tiene veinte motivos: dos de Crecimiento, dos de Desarrollo, trece de Salud y tres factores de riesgo, individual, hogar-familiar y comunitario. La clasificación está en `MOTIVE_CATEGORY_BY_CODE`. La precarga de la plantilla acepta esos códigos y no envía la referencia.

## Documento

HTML autónomo, sin logotipo ni encabezado oficial. HU-017 sigue con diseño documental pendiente. La fecha de generación viaja en `X-Document-Generated-At` y en el cuerpo. La de envío no se reescribe. La impresión inserta `ref_impresion` y un evento `IMPRESION`. No hay `UPDATE` de `ref_referencia`.

## Borrador

`bor_captura` con flujo `REFERENCIA`. El servicio filtra por el autor. Otra persona de la misma oficina recibe `404`. Si una oficina puede ver el borrador de otra persona sigue `NEEDS_VALIDATION`; no se amplió el permiso. El borrador no tiene estado ni comprobante de envío.

## Auditoría

`aud_evento` guarda usuario, rol interno, acción, entidad, identificador, ámbito y código. No guarda narrativa clínica. En `development` y `test` el usuario es la identidad sintética del servidor. No es una identidad productiva de SIDINACC. El ámbito lo marca con `ID:SINTETICA`.

## Permisos SQL

Script `database/sia-cencinai/security/020_grant_reference_writes_to_app.sql`, aplicado en el ambiente local a `sia_cencinai_app`. `security/100_grant_referencia_condiciones_to_app.sql` concede `SELECT` e `INSERT` sobre `ref_motivo_condicion`. No es migración. No concede `db_datawriter` ni membresía en `rol_aplicacion`. El detalle está en `SOFTWARE_ARCHITECTURE.md`.

La sonda de la API sigue en `readOnly: true` porque evalúa el `INSERT` de base, no el de estas tablas.

## Posibles referencias

La sección independiente está en `docs/architecture/POSIBLES_REFERENCIAS.md`. Usa `dbo.ref_posible`. El modo local distingue una señal sintética de demostración. El mapeo institucional permanece sin validar y no genera sugerencias clínicas. El envío de una referencia puede recibir `posibleId` y, en la misma transacción, dejar la sugerencia como `REFERENCIA_CREADA`.

## Fuera de este lote

Sesiones, valoración, admisión, apertura y cierre de caso, y la navegación visual de etapas. La sección de posibles referencias tiene su propio documento. El contrato de etapas viaja en la validación (`PERSON`, `REFERENCE_DATA`, `MOTIVES`, `NARRATIVE`, `CONSECUTIVE`, `REVIEW`) para una interfaz posterior.
