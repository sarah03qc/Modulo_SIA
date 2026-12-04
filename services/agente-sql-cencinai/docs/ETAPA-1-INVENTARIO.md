# Etapa 1 — Inventario técnico de las fuentes SQL

**Estado:** inventario estático, verificable contra DDL del repositorio; no constituye una extracción del servidor vivo. La ejecución actual de SQL Server requiere la intervención solicitada por A-00 por bloqueo TCP 10013. No se han ejecutado migraciones ni cambiado filas, permisos, intercalaciones o artefactos.

## Fuentes y alcance

- SIA: database/sia-cencinai/migrations/001* a 113*, en orden de migración. Las migraciones de database/sia-cencinai/pending/ quedan expresamente excluidas (100, 101, 102); su presencia en el repo no demuestra ejecución.
- SIDINACC: database/sidinacc-local/001_create_database.sql y 010_schema_core.sql.
- Artefacto histórico: artifacts/catalog_raw.json y approved_inferred_relationships.json, consultados como referencia, no como esquema vivo.
- Documentación: docs/architecture/SIDINACC_LOCAL_REPLICA_SPEC.md, SIDINACC_CAH_DATABASE_ANALYSIS.md; database/sia-cencinai/docs/PHYSICAL_DESIGN.md y database/sia-cencinai/README.md.
- Implementación consumidora: apps/api/src/infrastructure/integrations/sidinacc-person-reader.js. Las proyecciones que realmente usa la API son más estrechas que el universo de tablas institucionales.
- Evidencia cruzada aportada por el usuario, 03/12/2026. Sus cantidades son observaciones, no pruebas reejecutadas por esta sesión ni valores constantes.

El archivo ETAPA-1-METADATOS-ESTATICOS.json acompaña este informe: una entrada por tabla, identificador base.esquema.objeto, columnas y tipos declarados (incluidas longitudes y precisión), nulabilidad, identity, PK, constraints UNIQUE, FK con columnas ordenadas y referencia de migración. Incluye la vista declarada y cambio histórico. No contiene filas, muestras, credenciales ni índices semánticos. El archivo es documentación estática de diagnóstico, no catálogo activo, no está aprobado ni se carga por el pipeline.

## 1. Resumen cuantitativo

| Fuente | Tablas declaradas | Columnas declaradas | FK internas declaradas | PK compuestas | Vistas |
|---|---:|---:|---:|---:|---:|
| SIA_CENCINAI | 47 | 377 | 74 | 7 | 1 |
| SIDINACC_LOCAL | 15 | 82 | 18 | 0 | 0 |
| SIDINACC histórico (catalog_raw.json) | 12 | 58 | 11 | 0 | No inventariadas |

La cuenta de columnas no incluye la vista; las FK compuestas se cuentan por restricción, no por par de columnas. Las cuentas son análisis del DDL, incluyendo los ADD de las migraciones 090/110/112/113 y evitando repetir los ADD idempotentes de SIDINACC. No sustituye sys.tables/sys.columns/sys.foreign_keys. Todas las tablas de ambos DDL declaran PK. No se evidencia una FK física entre bases.

En SIA se crea además el esquema ops para procedimientos operativos; no es dominio de consultas analíticas. La vista dbo.caso_lista_establecimiento (090) utiliza SCHEMABINDING y reúne caso + valoración vigente + cierre mediante INNER JOIN/LEFT JOIN. Devuelve caso_id, per_id_persona, establecimiento_id, oficina_local_id, region_id, estado, prioridad_codigo, fecha_apertura, fecha_cierre. Se excluyen procedimientos de escritura, contenido de borradores, auditoría y controles de migración del futuro catálogo consultable salvo autorización funcional expresa. Inventariar no equivale a autorizar consultas.

## 2. Inventario SIA por dominio

Todos los nombres de la tabla siguiente llevan prefijo SIA_CENCINAI.dbo.

| Dominio / migración base | Tablas | Función /
observación |
|---|---|---|
| Control / 001 | schema_migracion | Historial de aplicación de migraciones; técnico, no consultable por defecto. |
| Identidad / 010 | vinculo_persona | Ancla operativa; un PER_idPersona por vínculo, no es expediente ni padrón institucional. |
| Catálogos / 020 | cat_version, cat_item, cat_matriz_prioridad, cat_instrumento_version, cat_instrumento_categoria, cat_instrumento_factor, cat_codigo_region_referencia | Versiones y opciones institucionales; matrices de prioridad e instrumento. |
| Referencias / 030 | ref_referencia, ref_contexto, ref_motivo, ref_impresion, ref_posible | Referencia formal, contexto, motivos, impresión y posible referencia, que no equivale a caso. |
| Sesiones y valoración / 040 | ses_sesion, ses_disciplina, ses_situacion, ses_valoracion, ses_valoracion_categoria, ses_valoracion_factor, ses_resolucion | Instrumento, categorías/factores, versiones de valoración, prioridad y resolución. |
| Casos y planes / 050 | caso_ai, caso_estado_historial, caso_cierre, caso_plan, caso_plan_proposito, caso_plan_estrategia, caso_plan_disciplina | Caso activo/histórico, estado, cierre, versiones de plan y sus componentes. |
| Atenciones y programación / 060 | ate_individual, ate_grupal, ate_grupal_disciplina, ate_grupal_profesional, ate_grupal_participante, prog_actividad, prog_cambio, prog_persona | Atención efectiva, participantes/asistencia, actividad programada y cambios. |
| Documentos e informes / 070 | doc_documento, doc_coordinacion, doc_coordinacion_evento, doc_reporte_caso, inf_informe, inf_visualizacion, inf_agregado | Evidencias/documentos, coordinación, reporte individual y agregado; instantáneas. |
| Borradores y auditoría / 080 | bor_captura, aud_evento, aud_migracion_lote, aud_migracion_error | Datos técnicos y potencialmente confidenciales; no incorporar a consultas por defecto. |

Dominio temporal: fechas de referencia, valoración, apertura/cierre, cambios de estado, atención efectiva, programación original/vigente y corte de informes representan distintos eventos. No usar una fecha como sustituto de otra. Los casos históricos y las versiones de plan multiplican filas por persona. La restricción UX_caso_activo es índice único filtrado por estado ACTIVO, no unicidad global de la persona en caso_ai. UX_caso_plan_vigente es índice único filtrado por es_vigente = 1. El JSON documenta constraints UNIQUE y PK, pero la lista de índices filtrados debe cruzarse explícitamente con sys.indexes en servidor.

Migraciones posteriores: 071/111 alteran unicidad/alcance del informe; 090 cierra dependencias circulares, publica la vista y permisos; 110 agrega estrategia otra en atención/plan, modalidad y observaciones en coordinación, hash y tipo de contenido en documento; 112 agrega doc_reporte_caso.instantanea_json nullable (los reportes anteriores permanecen NULL); 113 agrega inf_visualizacion.imagen_png nullable, preservando la representación persistida. La existencia de los scripts no prueba la aplicación actual.

La referencia contiene contexto operativo de captura y el caso registra territorio operativo. La instantánea de reporte individual no se reconstruye retroactivamente con la información actual del expediente. Los datos institucionales vigentes solo se consultan en SIDINACC según el contexto solicitado.

## 3. Inventario SIDINACC por dominio

Todos los nombres llevan prefijo SIDINACC_LOCAL.dbo.

| Dominio | Tabla | PK declarada | Granularidad y precaución |
|---|---|---|---|
| Territorial | CAF_CAT_REGION | CAT_idRegion | Región. |
| Territorial | CAF_CAT_OFICINA_LOCAL | CAT_idOficinaLocal | Oficina; relación región tinyint/int, sin FK. |
| Territorial | RCS_ESTABLECIMIENTO | EST_idEstablecimiento | Establecimiento; oficina lógica. |
| Temporal | RCS_PERIODO | RCS_idPeriodo | Período, posible predecesor lógico. |
| Persona | CAF_CAT_SEXO | CAT_idSexo | Catálogo, no inferir sexo por nombre. |
| Persona | CAF_PERSONA | PER_idPersona | Una identidad; RCS_idPersona clave alternativa UNIQUE en la réplica. |
| Familia | CAF_FAMILIA | FAM_idFamilia | Familia. |
| Familia | CAF_FAMILIA_DETALLE | FAD_idFamiliaDetalle | Contexto familiar por período, establecimiento y contacto; puede haber múltiples filas. |
| Persona | CAF_PERSONA_DETALLE | RCS_RCS_idRegistro | Detalle por período; no es fuente de ubicación que usa SIA. |
| Servicio | CAF_SERVICIO | SER_idServicio | Catálogo de modalidad; equivalencia institucional pendiente UTIC. |
| Servicio | CAF_CAT_TIPO_CLIENTE | CAT_idTipoCliente | Catálogo de cliente. |
| Servicio | CAF_SERVICIO_CLIENTE | SEC_idRegistro | Persona, servicio, tipo, mes y período; no equivale a atención AI. |
| Menor | CAF_MENOR | MEN_idRegistroMenor | Registro por período con referencias a madre/padre/encargado; múltiples filas posibles. |
| Nutrición | CAF_EVALUACION_MENOR | EVM_idEvaluacionMenor | Evaluaciones por fecha y período; PK local provisional. Estados PE/PT/TE/IMC ya registrados, no medidas. |
| Nutrición | CAF_INDICADOR_ANTROPOMETRICO | ANT_id | Catálogo mock; la ficha no demuestra FK hacia evaluación. |

El DDL local es proyección sintética, no réplica completa/productiva. La ficha institucional histórica no se convierte automáticamente en contrato. No hay EDIN II/EVADE, MEN_rezagoDesarrollo, peso/talla/edad nutricional, ni las demás variables de la ficha de menores no replicadas. No inferir códigos clínicos/estados a partir de coincidencia de nombre. El código existente de la API puede aplicar reglas explícitas de compatibilidad de la réplica, pero la semántica institucional del indicador de eliminación y actividad requiere validación (no trasladar COALESCE a reglas generales). Serializar NULL como desconocido/no registrado según contexto. El período actual se configura explícitamente; nunca inferirlo con MAX(id).

## 4. Diferencias contra el catálogo histórico

Comparación estática por identificador y conjunto de columnas:

- Se mantienen 12 nombres de tabla y las 58 columnas originales.
- Se agregan tres columnas al detalle familiar: FAD_direccion varchar(100) NULL, FAD_telefonoUno y FAD_telefonoDos numeric(18,0) NULL.
- Se agregan CAF_MENOR (7 columnas), CAF_EVALUACION_MENOR (9), CAF_INDICADOR_ANTROPOMETRICO (5).
- Se agregan siete FK internas declaradas (cinco de CAF_MENOR hacia persona/período; dos de evaluación hacia persona/período).
- En columnas comunes no aparecen cambios de tipo base ni nulabilidad al comparar el catálogo histórico con creación de tablas (este chequeo no ratifica tipos/longitudes aplicados, índices, datos ni collation actual).
- El catálogo histórico no conoce las 47 tablas SIA ni su vista; no debe usarse como conocimiento multibase definitivo. Mantener los artefactos históricos intactos, verificar primero su compatibilidad con el servidor actual.
- NEEDS_VALIDATION: los guards de creación SIDINACC no garantizan la forma de tablas preexistentes. La ampliación nutricional y de contacto no está reflejada en la spec v0.1; contrastar UTIC. La PK local de evaluación y el tipo de nombre territorial son provisionales.

## 5. Mapa de relaciones

### 5.1 Relaciones físicas dentro de las fuentes

ETAPA-1-METADATOS-ESTATICOS.json enumera cada FK por nombre y orden de columnas. Las FK compuestas no se deben reducir a una de las columnas. En SIA, la referencia a cat_item suele usar tanto item_id como codigo_catalogo; plan vigente se vincula por (caso_id, plan_vigente_id) a (caso_id, plan_id), asegurando pertenencia al mismo caso. Las relaciones circulares de la migración 090 se construyen al final. Una FK de clave única o PK de origen implica cardinalidad 0/1:1 del lado padre; otras son N:1 y pueden ser opcionales según nulabilidad.

### 5.2 Relaciones históricas internas SIDINACC sin FK

Cuatro enlaces aprobados para el catálogo original, con evidencia histórica de coincidencia y sin prueba reejecutada:

| Origen | Destino | Tipos | Cardinalidad esperada |
|---|---|---|---|
| CAF_CAT_OFICINA_LOCAL.CAT_idRegion | CAF_CAT_REGION.CAT_idRegion | tinyint / int | N:1 |
| RCS_ESTABLECIMIENTO.CAT_idOficinaLocal | CAF_CAT_OFICINA_LOCAL.CAT_idOficinaLocal | int / int | N:1 |
| CAF_PERSONA_DETALLE.EST_idEstablecimientoActual | RCS_ESTABLECIMIENTO.EST_idEstablecimiento | numeric(18,0) / int | N:1 opcional |
| RCS_PERIODO.RCS_periodoAnterior | RCS_PERIODO.RCS_idPeriodo | numeric(18,0) / numeric(18,0) | N:1 opcional/autorreferencia |

La evidencia de igualdad técnica histórica no acredita toda interpretación funcional. En particular, ubicación institucional SIA proviene de CAF_FAMILIA_DETALLE del período solicitado (según API, no de PERSONA_DETALLE). Si hay varias filas por familia/período, previo filtro/selección determinista según API; contar personas distintas cuando corresponda.

### 5.3 Relaciones lógicas multibase (evidencia aportada; revalidación pendiente)

| Origen SIA_CENCINAI.dbo | Destino SIDINACC_LOCAL.dbo | Tipo | Cardinalidad | Estado |
|---|---|---|---|---|
| vinculo_persona.per_id_persona | CAF_PERSONA.PER_idPersona | nvarchar(20) ambos | 1:0..1 a ambos lados por PK; puede faltar réplica | Históricamente verificada 03/12 |
| caso_ai.per_id_persona | CAF_PERSONA.PER_idPersona | nvarchar(20) ambos | N:0..1 para casos históricos; a lo sumo 1 caso activo por persona | Históricamente verificada 03/12 |
| caso_ai.establecimiento_id | RCS_ESTABLECIMIENTO.EST_idEstablecimiento | int ambos según DDL | N:0..1; territorio operativo del caso | Verificación previa reportada; comprobar conteos contemporáneos |
| caso_ai.oficina_local_id / region_id | CAF_CAT_OFICINA_LOCAL.CAT_idOficinaLocal / CAF_CAT_REGION.CAT_idRegion | int según DDL | N:0..1 como hipótesis de identificador | Pendiente de verificación; no activar como vínculo aprobado |

No crear FK físicas, no inferir relaciones de otras tablas territoriales solo por nombres coincidentes. La collation SIA viene de 001 (Latin1_General_100_CI_AS); SIDINACC 001 no fija collation. El usuario constató SQL_Latin1_General_CP1_CI_AS en PER_idPersona. En los JOIN de persona debe aplicarse explícitamente:

~~~sql
ON p.PER_idPersona COLLATE Latin1_General_100_CI_AS = c.per_id_persona
~~~

Para un listado de personas atendidas, no mezclar el historial de servicio y las evaluaciones con el caso sin fecha/período o granularidad. Preferir EXISTS cuando solo interesa existencia. Un JOIN a múltiples detalles historizados multiplica por cada detalle; usar preagregación o selección del registro bajo regla respaldada. Un cierre histórico no desaparece si la persona cambió de establecimiento; el territorio operativo no es el establecimiento actual de SIDINACC.

La observación de 03/12 (4434 vínculos, 4433 coincidencias, 1 sin correspondencia; 796 casos activos, 650 cerrados, todos con correspondencia; 4708 personas, 275 sin vínculo) se registra como evidencia anterior del usuario, no se declara verificada por la presente ejecución. No eliminar vínculo huérfano ni modificar claves para forzar coincidencia. No hardcodear cifras.

## 6. Verificaciones pendientes y puerta de etapa 2

Ejecutar con cuenta dedicada exclusivamente lectura, desde PowerShell normal, diagnóstico reproducible coordinado por A-00. Extraer sys.tables, sys.views, sys.columns + sys.types, sys.key_constraints/sys.index_columns, sys.foreign_keys/sys.foreign_key_columns, sys.indexes, collations y nulabilidad de ambas bases, estado de las migraciones, y verificar derechos efectivos por base/esquema/objeto/columna. Contrastar por identificador, firma y campos con el JSON estático. Ejecutar COUNT_BIG/EXISTS de vínculos y casos, establecimiento y candidatos territoriales sin filas individuales. Comparar conteos con evidencia reportada, nunca modificar datos. No reutilizar catálogos históricos ciegamente ni generar nuevos artefactos en etapa 1.

La etapa 2 podrá preparar un catálogo provisional revisable con base.esquema.objeto, usando únicamente relaciones acreditadas; la aprobación humana, reconstrucción de grafo/índices y router no forman parte de este inventario.

