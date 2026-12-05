# Paso 5.1 — Generación, validación y ejecución SQL multibase

Commit de referencia: `6652d8f`. Sin commits ni pushes. Sin llamadas a Groq en este paso.
No se modificaron el explorador 4.4, el catálogo, el grafo, los embeddings, las bases de datos, sus usuarios ni sus permisos. No se integró Streamlit ni React.

## 1. Resumen

| Entregable | Estado |
|---|---|
| Interfaz común de contexto (`src/multibase_context.py`) | Implementada; estrategias A–D declaradas, solo el adaptador C y la construcción “ideal”/esquema completo operativos |
| Generador adaptado (`generate_from_context`) | Implementado; probado con modelo simulado (no se ejecutó batería Groq) |
| Validador multibase (`src/services/multibase_validation.py`) | Implementado; 45 casos parametrizados + 15 negativos de control |
| Ejecutor multibase (`execute_multibase_query`) | Implementado; probado con conexión simulada y contra SQL Server real |
| Esquema completo compacto + medición | `artifacts/experimental/full_schema_compact*.json`, `results/full_schema_context_size.json` |
| Pruebas automatizadas | `tests/test_multibase_sql.py` (63 pruebas); suite completa en Windows: **308 passed** |
| Consultas de control SQL | 6/6 ejecutadas correctamente, cardinalidades consistentes, 15/15 negativas rechazadas (`results/sql_controls.json`) |
| Falla previa `test_semantic_policy` | Corregida (incompatibilidad de código, §7) |

## 2. Interfaz común de contexto

`MultibaseContext` (dataclass inmutable) es lo único que el generador, el validador y el ejecutor necesitan. Ninguno importa el explorador.

- `question`, `strategy` ∈ `("full_schema", "bm25_graph", "explorer_4_4", "ideal")`
- `entities`: entidades elegibles del grafo verificado, nombre `BASE.dbo.tabla`, columnas con tipo, PK, nulabilidad, intercalación y descripción.
- `relationships`: solo relaciones **habilitadas del grafo**, copiadas en forma canónica (pares de columnas completos, `collation`, cardinalidad, condición `join_condition`). Si quien construye el contexto entrega una relación, se reemplaza por la copia canónica; si no existe en el grafo, se rechaza (`ContextError`). Así una estrategia no puede introducir relaciones inventadas ni “perder” el COLLATE o una columna de una clave compuesta.
- `selected_columns`: columnas seleccionadas con roles (`requested`, `filter_group`, …, `join_key`), validadas contra el grafo.
- `rules`: reglas semánticas indispensables (BIT_eliminado, COALESCE, períodos), incluidas una sola vez.

Constructores: `build_context(graph, question, tables, strategy=…)`, `full_schema_context(graph)` (estrategia A), `context_from_explorer_result(graph, question, result)` (adaptador C, sin depender de la implementación del explorador). Un `ContextProvider` es cualquier objeto con `strategy` y `build(question)`; las estrategias B y D se implementarán en pasos posteriores sobre esta interfaz.

`compact_payload(context, column_descriptions=True|False)` serializa el contexto para el prompt: entidades con líneas de columna compactas, relaciones con la condición JOIN completa (incluido `COLLATE` y todos los pares de claves compuestas), alias sugeridos y cardinalidad.

## 3. Componentes adaptados

### Generador (`src/agent_generator_langchain.py`)
Mismo proveedor y modelo (Groq, `openai/gpt-oss-120b`). Se añadió `MULTIBASE_SYSTEM_PROMPT` y `generate_from_context(question, context) → {success, sql, error, strategy, usage}`. El prompt exige T-SQL de solo lectura, nombres `base.dbo.tabla` con alias, usar únicamente entidades/columnas/relaciones del contexto, copiar la condición JOIN completa (pares compuestos y COLLATE), no usar OR ni productos cartesianos, `COUNT(DISTINCT)`/`EXISTS` según cardinalidad, `TOP` en lugar de `LIMIT`, y devolver `error` si el contexto no basta. El flujo histórico `generate_sql_query` no cambió.

### Validador
Capas, en orden (ninguna restricción previa se relajó):
1. `security_check.validate_query` (SQLGlot): una sola sentencia SELECT, sin escrituras, `SELECT INTO`, `EXEC`, hints, `OPTION`, variables, funciones no permitidas, `OPENROWSET/OPENQUERY/OPENJSON`, servidores vinculados. El modo multibase es opcional (parámetro `catalogs`): exige nombre de tres partes con base en la lista `SIA_CENCINAI`/`SIDINACC_LOCAL`, esquema `dbo` y tabla del contexto. Sin `catalogs`, el modo histórico sigue rechazando nombres de tres partes.
2. `multibase_validation._Checker`: cada columna debe existir en su tabla (resuelve alias, CTE, derivadas y referencias correlacionadas); columnas ambiguas rechazadas; cada JOIN/`EXISTS`/`IN (subconsulta)` debe corresponder **exactamente** a una relación del contexto (en cualquier orientación); COLLATE obligatorio y con el nombre correcto cuando la relación lo declara; clave compuesta parcial rechazada con mensaje específico; OR en ON, JOIN sobre valores calculados, coma/CROSS JOIN/`ON 1=1` y fuentes no conectadas rechazados.
3. `semantic_policy.check_semantics`: reglas de negocio existentes (p. ej. filtro implícito de `BIT_eliminado` no pedido).

Estas validaciones complementan, no sustituyen, los permisos reales: el ejecutor sigue verificando que el usuario de SQL Server sea de solo lectura.

### Ejecutor (`src/agent_ejecutor.py`)
`execute_multibase_query(sql, context, question)` valida **antes** de conectar; reutiliza la conexión verificada (pymssql, base por defecto SIDINACC_LOCAL), ejecuta `USE [base]` + `verify_readonly` para cada una de las dos bases (lista fija) y vuelve a SIDINACC_LOCAL; T-SQL multibase dentro de la misma instancia. Conserva `LOCK_TIMEOUT`, `ROWCOUNT`, `TEXTSIZE`, tope de filas y de 50 columnas, alias únicos y errores controlados (`_bounded_fetch` compartido con la ruta histórica). `AgentEjecutor.run_multibase` comparte la redacción de respuesta con `run`.

## 4. Esquema completo compacto (estrategia A) y tamaño

Inventario elegible: 55 entidades (40 SIA, 15 SIDINACC), 419 columnas, 96 relaciones (31 compuestas, hasta 4 pares; 2 con COLLATE; 3 entre bases). Todas las relaciones se conservan completas.

| Variante | Payload bytes | Solicitud al generador bytes | Tokens estimados (bytes/4) | Rango calibrado (mín–máx) |
|---|---|---|---|---|
| Con descripciones de columnas | 92 832 | 95 303 | 23 826 | 20 895 – 24 160 |
| Mínima (sin descripciones de columnas) | 58 831 | 61 302 | 15 326 | 13 441 – 15 541 |

Desglose de la variante mínima: reglas 1 342 B; entidades 30 939 B (descripciones de tabla 11 564, columnas 15 694); relaciones 26 465 B.

**Estimación vs. conteo exacto.** Las cifras son estimaciones: `ceil(bytes/4)` y un rango calibrado con la razón real/estimado de las 16 llamadas Groq del Paso 4.4 (0,877 / 0,947 / 1,014). El conteo exacto no está disponible: el tokenizador o200k (tiktoken) no pudo descargarse (bloqueado por la lista de dominios permitidos). El script lo usa automáticamente si está disponible sin red. Nada se envió a Groq.

**Compatibilidad con límites del proveedor** (gpt-oss-120b, plan gratuito: 8K TPM, 200K TPD, 30 RPM; ventana 131 072; plan Developer 250K TPM):
- Ambas variantes **superan el límite por solicitud de 8 000 TPM incluso en la estimación mínima** → Groq respondería HTTP 413 en el plan gratuito. También superan el presupuesto local de 6 000.
- Caben en la ventana de contexto y en el TPM del plan Developer.
- Con el TPD gratuito alcanzarían solo ~8 (con descripciones) o ~12 (mínima) solicitudes al día.

Conclusión: la estrategia A es viable como referencia experimental, pero no operativa en el plan gratuito actual. Una representación más reducida (p. ej., sin descripciones de tabla o relaciones abreviadas) no se implementó en este paso.

## 5. Pruebas automatizadas

`tests/test_multibase_sql.py` (63 pruebas, grafo real; LLM y conexión controlados):
- Contexto: conteos del esquema completo (55/419/96, 2 COLLATE, compuesta de 4 pares); rechazo de tablas inexistentes/no elegibles, relación inventada `caso_ai.region_id → CAF_CAT_REGION`, estrategia desconocida y columna seleccionada inexistente; sustitución canónica de una relación alterada; adaptador del resultado del explorador; protocolo `ContextProvider`; payload compacto completo; `size_report` separa estimación y conteo exacto.
- Validador: 12 consultas válidas (solo SIA, solo SIDINACC, persona + COLLATE en ambos lados, cadena establecimiento→oficina→región, clave compuesta, EXISTS correlacionado, IN subconsulta, CTE trazada, autorrelación, corchetes + alias en ORDER BY, filtro literal) y 33 rechazos con motivo esperado; alcance limitado al contexto; regla de negocio multibase; modo histórico intacto.
- Generador: el prompt lleva reglas, entidades, condiciones JOIN completas y columnas seleccionadas; respuestas de error y vacías; el módulo no importa el explorador.
- Ejecutor: verificación de solo lectura en ambas bases, límites aplicados antes de la consulta, consultas inválidas nunca conectan, `run_multibase`.
- Controles: las consultas de control validan con sus contextos ideales; los negativos se rechazan por el motivo esperado.

Resultado en Windows (`results/paso51_pytest.log`): **308 passed** (suite completa, incluida `test_app.py`).

## 6. Consultas de control sobre las bases sintéticas

Escritas a mano (`scripts/run_sql_controls.py`), con contexto “ideal”, ejecutadas por el validador y el ejecutor reales (`results/sql_controls.json`). Los tiempos incluyen conexión y verificación de solo lectura.

| Control | Tipo | Filas | Resultado | ms |
|---|---|---|---|---|
| CTRL-SIA | Solo SIA, clave compuesta `ate_individual → cat_item` | 5 | 637–659 atenciones por disciplina | 4 833 |
| CTRL-SID | Solo SIDINACC, `CAF_MENOR → CAF_PERSONA → CAF_CAT_SEXO` | 3 | Hombre 2, Intersex 1, Mujer 1 | 1 758 |
| CTRL-MB-PERSONA | Multibase, persona institucional + COLLATE | 3 | 505 / 480 / 462 casos por id de sexo | 1 624 |
| CTRL-MB-PERSONA-TOTAL | Total con EXISTS | 1 | 1 447 | 1 472 |
| CTRL-MB-REGION | Multibase, `caso_ai → RCS_ESTABLECIMIENTO → CAF_CAT_OFICINA_LOCAL → CAF_CAT_REGION` | 9 | 9 regiones (80–240 casos) | 1 648 |
| CTRL-MB-REGION-TOTAL | Total de la cadena | 1 | 1 447 | 1 508 |

Consistencia de cardinalidad: la suma por grupos coincide con el total directo en ambos casos multibase (1 447 = 1 447), es decir, los JOIN no duplican ni pierden casos.

Negativas (15/15 rechazadas antes de conectar, por el motivo esperado): COLLATE faltante, clave compuesta parcial, relación territorial no aprobada (`caso_ai.region_id`), producto cartesiano, columna inexistente, tabla fuera del contexto, nombre de dos partes, base no autorizada (`master`), esquema de sistema, servidor vinculado, `DELETE`, `SELECT INTO`, `OPENROWSET`, sentencias apiladas, filtro de estado implícito.

## 7. Falla previa de `test_semantic_policy`

`test_inferred_links_are_not_physical_foreign_keys` fallaba con `AttributeError: 'Explorer' object has no attribute 'multibase'`. Causa: la prueba crea el explorador con `Explorer.__new__` (sin `__init__`), y desde el Paso 4 `_load_best_retrieval_params` lee `self.multibase`, que solo se asignaba en `__init__`. Era una incompatibilidad de código, no de expectativas. Corrección mínima: atributo de clase `multibase = False` en `src/explorador.py` (valor por defecto; `__init__` lo sigue sobrescribiendo, sin cambio de comportamiento del explorador 4.4).

## 8. Limitaciones

- No se ejecutó ninguna generación con Groq: la calidad del SQL generado por el modelo con este contexto queda sin medir (siguiente paso).
- El esquema completo (estrategia A) no es compatible con el plan gratuito por solicitud; el conteo de tokens es estimado.
- Las estrategias B (BM25 + grafo) y D (ideal manual por pregunta) solo están definidas como interfaz; C se conecta mediante el adaptador.
- `caso_ai.region_id` sigue sin relación aprobada con `CAF_CAT_REGION`; las consultas por región deben usar la cadena del establecimiento.
- La validación de código complementa, pero no reemplaza, los permisos de solo lectura de SQL Server.

## 9. Archivos

Modificados: `src/services/security_check.py`, `src/semantic_policy.py`, `src/agent_generator_langchain.py`, `src/agent_ejecutor.py`, `src/explorador.py`.
Nuevos: `src/multibase_context.py`, `src/services/multibase_validation.py`, `scripts/build_full_schema_context.py`, `scripts/run_sql_controls.py`, `tests/test_multibase_sql.py`, `results/run_paso51.cmd`.
Artefactos y resultados: `artifacts/experimental/full_schema_compact.json`, `artifacts/experimental/full_schema_compact_minimal.json`, `results/full_schema_context_size.json`, `results/sql_controls.json`, `results/paso51_*.log`.
