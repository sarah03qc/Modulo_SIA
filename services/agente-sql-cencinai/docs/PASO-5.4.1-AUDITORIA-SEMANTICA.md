# Paso 5.4.1 — Auditoría del conocimiento relacional

Referencia: commit `d211a4f` y `docs/PASO-5.3.3-BENCHMARK-MODELOS.md`.
Configuración principal: arquitectura A con GPT-OSS-120B. Groq es un proveedor temporal.

No se modificaron relaciones, esquemas SQL, artefactos históricos (catálogo, grafo, embeddings), preguntas, referencias, explorador, modelo, proveedor ni validador. No hubo llamadas a LLM, commits ni pushes. La evaluación real queda para el paso 5.4.2.

## 1. Resumen

| | Resultado |
|---|---|
| Elementos auditados | 55 entidades, 419 columnas, 96 relaciones habilitadas, 11 reglas de negocio, glosario y granularidad |
| Inconsistencias encontradas | **104** en 6 categorías (§2) |
| Correcciones | **103** descripciones y 2 reglas en la capa `knowledge/semantic_overlay.json` (`5.4.1-1`), más 1 entrada del glosario (`5.4.1-1`) |
| Inconsistencias tras la capa | **0** |
| Relaciones, claves compuestas, COLLATE y cardinalidades | Idénticas (96 / 31 / 2 / 96) |
| Prompt | `5.4.1`: una regla general de dos líneas sobre identidad frente a relación |
| Contexto completo (A) | 78 204 → 82 116 bytes (≈19 551 → 20 529 tokens estimados, **+5,0 %**) |
| Pruebas | **419 passed** (13 nuevas en `tests/test_semantic_overlay.py`) |

## 2. Auditoría

**Método.** `src/semantic_overlay.audit()` contrasta cada descripción con las relaciones habilitadas del grafo verificado, cuyo SHA-256 se comprueba contra el manifiesto. El generador `scripts/build_semantic_overlay.py` deriva las correcciones del propio grafo de forma determinista y escribe `results/semantic_audit.json` con los hallazgos antes y después, el resumen de la capa y los tamaños.

En la tabla, **hecho verificado** significa que el hallazgo se comprueba directamente contra el grafo o el catálogo. **Inferencia** significa que es una interpretación nuestra sobre el efecto en el modelo.

| Categoría | Hallazgos | Ejemplo (descripción original) | Tipo |
|---|---|---|---|
| **JOIN directo sugerido sin relación** | 6 | `ate_individual.per_id_persona`: "Identificador institucional de persona, vinculado a SIDINACC_LOCAL.dbo.CAF_PERSONA.PER_idPersona". También en `ate_grupal_participante`, `caso_lista_establecimiento`, `prog_persona`, `ref_posible` y `ref_referencia`. Solo `caso_ai` y `vinculo_persona` tienen relación verificada con `CAF_PERSONA` | Hecho verificado. Que provocara los atajos de EV-7, M-MB-1 y M-MB-3 en 5.3.3 es **inferencia** |
| **Relación habilitada negada o puesta en duda** | 6 | `RCS_ESTABLECIMIENTO.CAT_idOficinaLocal`: "sin relación declarada, pero parece referenciar…", aunque el grafo tiene un enlace inferido aprobado. Igual en `CAF_CAT_OFICINA_LOCAL.CAT_idRegion`, `CAF_PERSONA.FAM_idFamilia` (que dice "no declarada como FK" siendo `declared_fk`), `CAF_PERSONA_DETALLE.EST_idEstablecimientoActual`, `RCS_PERIODO.RCS_periodoAnterior` y la descripción de la entidad `RCS_PERIODO` | Hecho verificado. Relación con la aclaración de MB-2 del explorador en 5.3.2: inferencia |
| **Clave compuesta sin especificar** | 66 | "Referencia a …cat_item.cat_item_id; respetar todos los pares de la restricción si es compuesta". No dice si lo es, y la serialización compacta la reducía a "ref cat_item.cat_item_id", como si fuera de una columna | Hecho verificado (31 relaciones son compuestas, de hasta 4 pares) |
| **Mismo concepto sin relación** | 23 | `caso_ai.region_id` / `oficina_local_id`, y `establecimiento_id` en `ref_referencia`, `ref_posible`, `ate_grupal`, `prog_actividad`, `caso_lista_establecimiento`, `inf_informe`, `ses_sesion`, además de `caso_cierre.destino_*`. Todos dicen "Identificador … del ámbito operativo registrado", sin advertir que no hay relación con los catálogos de SIDINACC (solo `caso_ai.establecimiento_id` la tiene) | Hecho verificado |
| **Regla contradictoria** | 2 | (a) "Si se pregunta por activos… solicitar aclaración", que contradice `caso_ai.estado` ACTIVO/CERRADO documentado. (b) "No usar … la fecha del sistema como período actual implícito", que contradice el glosario temporal para fechas funcionales de SIA | Hecho verificado. Relación con las aclaraciones del explorador sobre "sin cerrar" y "este año": inferencia |
| **Glosario contradictorio** | 1 | Establecimiento: "registrado del caso … o de la referencia", aunque `ref_referencia.establecimiento_id` no tiene relación autorizada | Hecho verificado |

**Revisados sin corrección:**
- **Identificadores compartidos sin relación pero con descripción neutral:** por ejemplo `caso_id` en tablas que no se relacionan con `caso_cierre`, o `referencia_id` respecto de `ref_contexto`. Ninguna descripción sugiere la unión; los cubre la regla general nueva del prompt.
- **Descripciones de estados:** `ref_referencia.estado`, `prog_actividad.estado`, `ref_posible.estado` y `caso_ai.estado` enumeran valores, pero no inducen filtros. La regla vigente "No añadir filtros de estado … por defecto" ya los cubre. El filtro `ADMITIDA_AI` de EV-8 no se explica por una contradicción del catálogo; atribuirlo a un sesgo del modelo es inferencia. No se corrige para no introducir instrucciones por pregunta.
- **Granularidad:** sus unidades y repeticiones coinciden con las claves del grafo; sin contradicciones.

## 3. Correcciones (capa semántica versionada)

**Cómo funciona `knowledge/semantic_overlay.json`:**
- **Contenido:** 103 correcciones y 2 reglas. Cada una registra `old`, `new`, `category`, `justification` y `evidence` (verificado o inferencia).
- **Aplicación:** solo se aplica si el texto `old` coincide exactamente con la descripción del artefacto histórico, de modo que la capa está ligada a esa versión.
- **Ubicación:** se aplica en el generador (`build_multibase_messages`), igual para todas las arquitecturas.
- **Qué no toca:** el catálogo, el grafo y su manifiesto. Una prueba comprueba los SHA-256 de todos los archivos del manifiesto.
- **Reproducibilidad:** una prueba regenera la capa desde el grafo y verifica que es idéntica a la versión guardada.

| Categoría | N | Texto anterior → texto nuevo (ejemplo) | Justificación |
|---|---|---|---|
| `identidad_sin_relacion` | 6 | "…vinculado a SIDINACC_LOCAL.dbo.CAF_PERSONA.PER_idPersona; no equivale al identificador de caso." → "Identificador institucional de persona (mismo concepto que CAF_PERSONA.PER_idPersona); sin relación autorizada directa con CAF_PERSONA. Ruta autorizada: ate_individual → caso_ai (clave compuesta caso_id + per_id_persona) → CAF_PERSONA (COLLATE)." | Se distingue el concepto de la relación. La ruta se calcula desde el grafo usando solo relaciones que transportan el identificador de persona: `ref_referencia → vinculo_persona → CAF_PERSONA`, y no por `referencia_id`, que tendría otra semántica. `caso_lista_establecimiento` no tiene relaciones: "no unir por esta columna" |
| `compuesta_explicita` | 66 | "Referencia a …cat_item.cat_item_id; respetar todos los pares … si es compuesta." → "ref compuesta cat_item.cat_item_id, junto con disciplina_catalogo" (o "ref cat_item.cat_item_id" si es de una sola columna) | Estructura real de la relación del grafo |
| `identificador_sin_relacion` | 23 | "Identificador de región del ámbito operativo registrado." → "Identificador de región del ámbito operativo; sin relación autorizada con CAF_CAT_REGION." | Mismo concepto, sin relación habilitada |
| `relacion_explicita` | 1 | `caso_ai.establecimiento_id` → "…; relación autorizada con RCS_ESTABLECIMIENTO." | Coherencia con las anteriores: es la única relación de ámbito habilitada |
| `relacion_negada` | 6 | "sin relación declarada, pero parece referenciar a la tabla CAF_CAT_OFICINA_LOCAL" → "enlace aprobado (inferido, no FK física) con CAF_CAT_OFICINA_LOCAL.CAT_idOficinaLocal." | La descripción contradecía una relación habilitada (`inferred` o `declared_fk`) |
| `estado_historico` | 1 | `caso_estado_historial.estado`: "Estado registrado en el contexto de esta entidad." → "Estado del caso registrado en este cambio histórico; no es el estado vigente (usar caso_ai.estado)." | Inferencia: la entidad ya lo advertía; el error de SIA-1 en las arquitecturas B y C contaba estados históricos |
| Reglas (2) | 2 | "Si se pregunta por activos… solicitar aclaración" → limitada a indicadores de SIDINACC sin semántica confirmada; los estados documentados (`caso_ai.estado`) se usan cuando se piden. "…ni la fecha del sistema como período actual implícito" → "…como RCS_idPeriodo actual implícito; las expresiones de calendario explícitas se aplican sobre la fecha funcional" | Contradicciones con el catálogo y el glosario. `semantic_policy.RULES` no se modificó; la corrección vive en la capa |
| Glosario `5.4.1-1` | 1 | "…del caso (caso_ai.establecimiento_id) o de la referencia…" → "…del caso (caso_ai.establecimiento_id, única columna de SIA con relación autorizada a RCS_ESTABLECIMIENTO); los identificadores de establecimiento de otras entidades SIA no tienen relación autorizada" | La versión anterior se conserva en `knowledge/history/glossary-5.3.1-1.json` (SHA-256 `b369a844…4a98`) |

El detalle completo de cada corrección (texto anterior, texto nuevo y justificación) está en `knowledge/semantic_overlay.json`. No se crearon ni se habilitaron relaciones, y ninguna corrección menciona preguntas concretas (lo verifica una prueba).

## 4. Representación de relaciones en el contexto compacto

| Necesidad | Cómo se representa |
|---|---|
| Relaciones directas autorizadas | Lista `relationships` con la condición `join` completa. Es la única fuente de JOIN |
| Relaciones que requieren intermediarias | Nuevo: las columnas de identidad sin relación directa indican la ruta autorizada. Además, el prompt `5.4.1` añade: "Que dos columnas compartan nombre o identificador no autoriza un JOIN: si no hay relación directa listada, recorre las entidades intermedias de las relaciones listadas." |
| Claves compuestas | `join` con todos los pares (31 relaciones con `AND`). Nuevo: cada columna dice "ref compuesta …, junto con …" |
| COLLATE | En el `join` (2 relaciones) y en las rutas sugeridas ("(COLLATE)") |
| Cardinalidades | `card` en las 96 relaciones. `kind` en las relaciones no físicas (`inferred`, `verified_logical`) |

## 5. Tamaño del contexto

Solicitud completa al generador con el esquema A (mensajes y herramienta):

| | Bytes | Tokens estimados (bytes/4) |
|---|---|---|
| Antes (prompt 5.3.1, sin capa) | 78 204 | 19 551 |
| Después (prompt 5.4.1, con capa) | 82 116 | 20 529 |
| Diferencia | +3 912 (+5,0 %) | ≈ +980 |

Una primera versión de la capa, con textos más largos, añadía +14 %. Se compactaron sin perder información: estructura compuesta, ruta y ausencia de relación. Con el perfil Developer, el contexto sigue lejos de la ventana de 131 072 tokens.

## 6. Pruebas

`tests/test_semantic_overlay.py` (13 pruebas) comprueba:
- **Artefactos históricos intactos:** SHA-256 de los archivos de entrada y de los artefactos del manifiesto. La capa coincide con las descripciones actuales y es reproducible desde el grafo.
- **Glosario anterior conservado:** el archivo histórico existe con su versión.
- **Auditoría:** los 6 tipos de inconsistencia aparecen en el original (con las 6 entidades de `per_id_persona` exactas) y hay **0 hallazgos** después.
- **Identidad:** ninguna descripción de `per_id_persona` sin relación directa dice "vinculado a"; todas declaran la ausencia de relación.
- **Rutas sugeridas:** cada salto es una relación habilitada que transporta el identificador de persona, y la de `ref_referencia` pasa por `vinculo_persona`.
- **Redacción de relaciones:** coincide con el grafo (relación existente o inexistente, compuesta o simple).
- **Sin contenido por pregunta:** la capa no menciona identificadores ni frases de las baterías.
- **Esquema completo conservado:** 55 entidades y 419 columnas, con nombre, tipo, nulabilidad, PK e intercalación idénticos. Relaciones y columnas seleccionadas idénticas.
- **Cambios acotados:** solo cambian los textos objetivo y dos reglas.
- **Contexto compacto:** 96 relaciones con cardinalidad, 31 compuestas, 2 con COLLATE y `kind` de las no físicas. Ejemplo de columna compuesta y de ruta en `ate_individual`.
- **Generador:** aplica la capa y la regla de identidad, el crecimiento es menor del 7 %, y los metadatos registran las versiones del prompt, la capa y el glosario.

Se ajustaron dos aserciones de versión en `tests/test_benchmark_preparation.py`, para que acepten versiones de prompt y glosario posteriores a la 5.3.1.

Suite completa: **419 passed** en el entorno de trabajo. En Windows: `results\run_paso541.cmd`.

## 7. Limitaciones y siguiente paso

- No se midió el efecto en el modelo: no hubo llamadas a Groq. La relación entre las descripciones corregidas y los fallos de EV-7, M-MB-1, M-MB-3, MB-2 y SIA-1 es una hipótesis que se evaluará en el paso 5.4.2.
- EV-8 (filtro `ADMITIDA_AI` no pedido) no tiene una contradicción de catálogo asociada. Si persiste, el origen está en el modelo o en la regla de filtros, no en el conocimiento relacional.
- La capa se aplica en el generador; el explorador 4.4 sigue viendo las descripciones originales.

## 8. Archivos

**Nuevos:**
- `src/semantic_overlay.py`, `scripts/build_semantic_overlay.py`
- `knowledge/semantic_overlay.json`, `knowledge/history/glossary-5.3.1-1.json`
- `tests/test_semantic_overlay.py`, `results/semantic_audit.json`, `results/run_paso541.cmd`
- Este informe

**Modificados:**
- `knowledge/glossary.json` (`5.4.1-1`, una entrada).
- `src/agent_generator_langchain.py`: prompt `5.4.1` con la regla de identidad, la capa aplicada en `build_multibase_messages` (`overlay=True` por defecto) y los metadatos.
- `tests/test_benchmark_preparation.py`: aserciones de versión.

**Sin cambios:** artefactos de catálogo, grafo y embeddings (hashes verificados), `semantic_policy.RULES`, validador, explorador, preguntas y referencias congeladas.
