# Paso 2 — Catálogo semántico multibase

Fecha: 2026-12-04. Estado técnico: COMPLETED; aceptación: PENDING_USER_APPROVAL.
No es un catálogo activo. No se modifica ninguna base de datos ni el agente operativo.

## Resultado

| Base | Objetos documentados | Columnas | Elegibles para recuperación propuesta |
|---|---:|---:|---:|
| SIA_CENCINAI | 48 | 386 | 40 |
| SIDINACC_LOCAL | 15 | 82 | 15 |
| Total | 63 | 468 | 55 |

62 tablas, una vista, 92 FK físicas (31 compuestas, 129 pares) conservadas íntegramente.
Se mantienen las descripciones de 12 tablas y 58 columnas históricas, 24 preguntas
y cuatro relaciones semánticas previamente aprobadas. La huella del catálogo
histórico coincide con su manifiesto. Las 24 columnas añadidas comprenden tres
campos de contacto y 21 columnas de tres tablas nuevas; propuestas conservadoras,
pendientes de validación. No se regeneró el conocimiento compatible.

SIA: conocimiento por entidad basado en la especificación v0.8, decisiones
0004/0005, módulos API y reportería. Se distinguen referencias formales y posibles,
personas y casos, estado e historia, valoración RN-009, planes vigentes y versiones,
atenciones y asistencia efectiva, actividad programada/realizada, reprogramaciones,
seguimiento, coordinación, traslado, cierre y snapshots. La cobertura RN-040
conserva su carácter provisional (NEEDS_VALIDATION), conforme a la definición
implementada en reportería. No se toma ninguna decisión profesional.

## Archivos

- src/enrich_with_LLM_langchain.py y scripts/prepare_semantic_review.py: opción --multibase;
  conservan la ruta original.
- src/multibase_semantic.py: overlay local determinista, validación de enlaces y revisión.
- src/multibase_history.py: reutilización y enlaces lógicos con evidencia.
- src/knowledge/sia_multibase_semantics.json: documentación funcional por entidad.
- tests/test_multibase_semantic.py: integridad, regresión, casos adversos y reproducibilidad.
- artifacts/multibase/catalog_pending.json: propuesta plana por identificador calificado.
- artifacts/multibase/semantic_relationships.json: relaciones no físicas.
- artifacts/multibase/semantic_review.md: revisión, huellas y fuentes; regenerable.

## Relaciones

Tres relaciones lógicas verificadas mediante la evidencia del paso 1:
- caso_ai.per_id_persona y vinculo_persona.per_id_persona hacia
  SIDINACC_LOCAL.dbo.CAF_PERSONA.PER_idPersona. Aplicar COLLATE
  Latin1_General_100_CI_AS en el lado SIDINACC.
- caso_ai.establecimiento_id hacia
  SIDINACC_LOCAL.dbo.RCS_ESTABLECIMIENTO.EST_idEstablecimiento.

Cuatro enlaces históricos aprobados se preservan con su procedencia. Los
candidatos de oficina y región permanecen deshabilitados, pendientes de
validación institucional. La cardinalidad y condiciones están en el archivo
estructurado. Las FK físicas permanecen en cada objeto, con sus pares ordenados.

## Exclusiones de recuperación propuesta

- aud_evento: auditoría interna, no hecho asistencial.
- aud_migracion_error, aud_migracion_lote, schema_migracion: control técnico.
- bor_captura: borradores no confirmados y potencialmente sensibles.
- cat_codigo_region_referencia: auxiliar de consecutivos, no fuente territorial.
- doc_reporte_caso: persistencia documental histórica de HU-030 retirada.
- ref_impresion: impresión no equivale a nueva referencia.

Se conserva su metadata. recovery_active indica elegibilidad semántica propuesta,
no aprobación ni autorización de acceso a datos.

## Revisión humana

Validar el conocimiento nuevo (incluidos campos y tablas SIDINACC añadidos),
la elegibilidad de objetos y enlaces; ratificar RN-040, significado de indicadores
históricos BIT_eliminado, FAD_inActiva, EST_inActivo, NULL y período vigente.
No inferir automáticamente relaciones de oficina/región ni resultados profesionales.
No se consultaron filas ni se enviaron datos personales a Groq. La documentación
local basta para esta propuesta; el mecanismo Groq original se conserva sin
llamadas redundantes. No ejecutar scripts.approve_catalog sobre la propuesta:
su aprobación histórica también genera grafo/índices y no corresponde al paso 2.

## Reproducción (PowerShell)

Desde services/agente-sql-cencinai:

    .\.venv\Scripts\python.exe -m src.enrich_with_LLM_langchain --multibase
    .\.venv\Scripts\python.exe -m pytest tests/test_multibase_semantic.py -q

Alternativamente scripts.prepare_semantic_review --multibase regenera los tres
artefactos de propuesta; cualquier edición manual se sobrescribirá. Mantener los
insumos fuente como origen de las revisiones. 18/18 pruebas específicas aprobadas. Regresión dirigida combinada: 24/24 (extractor, enriquecimiento original y catálogo multibase). La ejecución indiscriminada de pytest desde la raíz del servicio incluye dos pruebas incompatibles del repositorio de referencia; la ejecución amplia del directorio tests se interrumpió sin resultado. No se certifica la suite integral en este paso.

## Continuación

Paso 3: grafo global, después de revisión humana del catálogo y sus relaciones.
No se construyeron grafo/índices ni se modificaron explorador, generador, validador,
ejecutor, pipeline o Streamlit. Sin commits ni pushes.
