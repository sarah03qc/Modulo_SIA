# Paso 4 — Explorador multibase

Fecha: 2026-12-04. Desarrollo provisional sintético; no aprobación institucional.
No se alteran ni regeneran los artefactos del paso 3.

## Implementación

- src/explorador.py: modo explícito Explorer(multibase=True), validación SHA-256
  antes de deserializar los pickle locales; correspondencia fuente, grafo,
  índices, dimensión 384, normalización y cantidades. Modelo local de consultas.
- src/services/explorer_tools.py: búsqueda global o refinada por base, vecinos
  con relaciones completas, find_join_path hasta tres caminos simples de cinco
  tramos y validación determinista de finalización.
- src/agent_explorador_langchain.py: modo multibase LangChain/Groq, búsqueda global
  inicial obligatoria sin llamada adicional de clasificación, reglas del dominio,
  cuatro herramientas, ocho iteraciones y contabilidad de tokens.
- scripts/evaluate_multibase_explorer.py: nueve preguntas sintéticas con expectativas
  definidas antes de ejecución; resultados en results/explorer_multibase_evaluation.json.
- tests/test_multibase_explorer.py: pruebas dirigidas de carga, búsqueda, caminos,
  finalización y compatibilidad.

## Contrato

tables, reasoning, tool_calls, usage, trace; además status (ready, clarification,
unsupported, failed), sources, schema_context, relationships, join_paths,
warnings y message. Las fuentes derivan de las entidades, no del modelo.
Se eliminan duplicados y se agregan entidades intermedias de caminos previamente
recuperados. Las alternativas relacionales se mantienen con dirección y JOIN
original. Se rechazan entidades desconocidas, caminos no recuperados, conjuntos
desconectados y contextos que superen ocho entidades o 32000 caracteres.
Los resultados no generan SQL. El modelo no selecciona prioridad profesional.

Los hash comprueban integridad y consistencia de artefactos locales de confianza,
no autentican una manifestación modificada por un tercero. El camino más corto
no demuestra corrección funcional; la selección semántica requiere revisión.
No se accede a SQL Server ni se consultan filas institucionales.

## Evaluación prevista

| ID | Dominio esperado | Entidades requeridas |
|---|---|---|
| SIA-1 | SIA | caso_ai |
| SIA-2 | SIA | ate_grupal_participante |
| SID-1 | SIDINACC | CAF_PERSONA |
| SID-2 | SIDINACC | CAF_FAMILIA_DETALLE |
| MB-1 | Ambas | caso_ai, CAF_PERSONA (COLLATE) |
| MB-2 | Ambas | caso_ai, RCS_ESTABLECIMIENTO, CAF_CAT_OFICINA_LOCAL, CAF_CAT_REGION |
| MB-3 | Ambas | caso_ai, RCS_ESTABLECIMIENTO |
| AMB | Aclaración | Ninguna |
| NO | No disponible | Ninguna |

## Reproducción

Desde services/agente-sql-cencinai:

    .\.venv\Scripts\python.exe -m scripts.evaluate_multibase_explorer
    .\.venv\Scripts\python.exe -m pytest tests/test_multibase_explorer.py tests/test_multibase_graph.py tests/test_multibase_semantic.py tests/test_catalog.py -q

Se conserva el modo histórico del explorador. No se implementa router, no se
modifican generador, validador, ejecutor, pipeline o Streamlit, no se hacen
commits/pushes ni se modifica ninguna base de datos.
Restricción de privacidad: el modo provisional remite preguntas de prueba sintéticas a Groq. No introducir nombres, identificadores u otros datos reales en preguntas; este paso no certifica redacción automática de PII ni autorización productiva.

## Resultado de verificación

46/46 pruebas específicas del explorador aprobadas en 7,19 s (grafo e índices
reales; respuestas del LLM controladas para pruebas determinísticas).
Una ejecución combinada anterior aprobó 75/75 (incluidos 34 casos de explorador
y 41 regresiones del grafo/catálogo). Los 12 casos adicionales específicos
fueron verificados en la ejecución de 46 casos. No se certifica una nueva
ejecución combinada de 87 casos.

Evaluación real (histórica, superada por la sección Paso 4.1): BLOCKED. El modelo local cargó sus 199 tensores y la primera
consulta SIA-1 falló con APIConnectionError (sin código HTTP), 0,959 s desde
inicio de la consulta. Se detuvo la batería sin reintentos adicionales tras
ese error; no se obtuvieron respuestas, entidades finales ni métricas de tokens
de Groq. Las ocho consultas restantes no se ejecutaron. El registro está en
results/explorer_multibase_evaluation.json. La conexión externa no está
certificada desde esta sesión; ejecutar el comando de evaluación en PowerShell
normal para completar la batería. No se ejecutó SQL.

## Paso 4.1 — Continuación de la optimización (2026-12-04)

Base: commit ca8699f (correcciones de Codex para SIA-2 *unsupported* y MB-1 HTTP 413,
no reimplementadas). Ejecución en PowerShell con el .venv existente; sin reconstruir
catálogo, grafo ni embeddings; mismo modelo (openai/gpt-oss-120b) y proveedor (Groq,
tier on_demand, 8000 TPM). Solo preguntas sintéticas. Sin commits.

### Defectos encontrados y corregidos (solo src/agent_explorador_langchain.py)

1. HTTP 429 por tokens por minuto (MB-1, corrida 15:59 UTC). El 413 ya no ocurrió,
   pero el explorador encadenaba llamadas de ~2,4-4k tokens dentro del mismo minuto
   (Limit 8000, Used 5075, Requested 4065). Corrección: pacing local por ventana de
   60 s (`_pace`, `GROQ_EXPLORER_TPM_LIMIT`, por defecto 8000; 0 lo desactiva). Espera
   antes de enviar en lugar de reintentar tras el 429; registra `wait_seconds` por
   llamada y total. La ventana usa el consumo real informado por Groq.
2. Presupuesto local bloqueando solicitudes reales pequeñas (MB-1, MB-2, MB-3, NO:
   `budget_blocked` con 6021-7300 tokens estimados). En 14 llamadas reales, tokens
   reales / estimación ceil(bytes/3) = 0,61-0,67. Corrección: estimador
   ceil(bytes/4) (relación esperada 0,81-0,90; sigue sobrestimando). Presupuesto de
   6000 sin cambios.
3. Contexto redundante: `find_join_path` tras un `table_neighbors` que ya devolvió la
   relación directa (≈4,5 KB extra) y refinamientos de `search_tables` que reenviaban
   2-4 de 6 tablas ya enviadas. Corrección: al proveedor solo se envían
   `direct_relation_ids` + esqueleto `path_id/nodes`, y `{table, database, score,
   already_sent}` para tablas repetidas. La traza local y la finalización
   determinista conservan los resultados completos.

Pruebas: 3 nuevas en tests/test_explorer_optimization.py (pacing, MB-1 redundante,
deduplicación de refinamientos). Los helpers con LLM simulado fijan `tpm_limit = 0`.

### Resultados

pytest tests/test_multibase_explorer.py tests/test_explorer_optimization.py:
65/65 (7,96 s) → 66/66 (6,33 s) → 67/67 (6,41 s) → 68/68 (8,74 s) tras cada corrección.

| Corrida (UTC) | Cambios vigentes | ID | Resultado | s | Tokens in/out | Espera TPM s |
|---|---|---|---|---|---|---|
| 15:59 | ca8699f | SIA-2 | ✅ ready | 2,3 | 2482/267 | 0 |
| 15:59 | ca8699f | MB-1 | ⛔ HTTP 429 TPM (sin reintento) | 1,4 | 2393/272 | 0 |
| 16:04 | + pacing | SIA-2 | ✅ ready | 1,9 | 2482/257 | 0 |
| 16:04 | + pacing | MB-1 | ❌ budget_blocked (6113 est.) | 63,7 | 5096/683 | 60,5 |
| 16:10 | + compactación de rutas | SIA-2 | ✅ ready | 1,6 | 2482/267 | 0 |
| 16:10 | + compactación de rutas | MB-1 | ✅ ready (caso_ai, CAF_PERSONA, COLLATE) | 127,3 | 6203/786 | 121,0 |
| 16:13 | + compactación de rutas | MB-2 | ❌ budget_blocked (7300 est.) | 2,8 | 5414/479 | 0 |
| 16:13 | + compactación de rutas | MB-3 | ❌ budget_blocked (6021 est.) | 61,0 | 2296/251 | 59,5 |
| 16:13 | + compactación de rutas | AMB | ✅ clarification | 61,9 | 5259/807 | 58,7 |
| 16:13 | + compactación de rutas | NO | ❌ budget_blocked (7121 est.) | 61,5 | 5787/206 | 59,2 |
| 16:20 | + estimador /4 y dedupe | SIA-2 | ✅ ready | 1,7 | 2482/267 | 0 |
| 16:20 | + estimador /4 y dedupe | MB-1 | ❌ failed: "Path not recovered or endpoints not selected" | 63,7 | 8070/1212 | 59,4 |

Tiempos por consulta sin la carga del modelo local (~45 s por proceso). Consumo total
Groq de las cinco corridas: ≈ 50,4k tokens de entrada y ≈ 5,8k de salida (llamadas aceptadas).
En la corrida 16:10, MB-1 recuperó un HTTP 400 de gpt-oss (llamada a la herramienta
inexistente `commentary`) mediante la ruta existente de reintento sin reenvío de datos.

En la corrida 16:20 todas las llamadas quedaron dentro del presupuesto (2938-3586 est.),
pero el modelo agregó CAF_CAT_SEXO y entregó un `join_paths` construido a partir de
`table_neighbors` sin `find_join_path`; la compuerta determinista lo rechazó conforme
al contrato. Es variabilidad del modelo, no un defecto de código: aunque el camino se
aceptara, la tabla extra no cumple el conjunto esperado. Por indicación de no reintentar
innecesariamente, la batería se detuvo aquí.

### Estado y limitaciones pendientes

- Aprobadas en evaluación real: SIA-1, SID-1, SID-2 (corrida previa), SIA-2, AMB;
  MB-1 aprobada 1 de 3 corridas (inestable).
- MB-2, MB-3 y NO no se reevaluaron con el estimador /4 y la deduplicación; su efecto
  está cubierto solo por pruebas deterministas.
- NO terminó en `failed` (presupuesto) en lugar de `unsupported`: el modelo siguió
  refinando la búsqueda en vez de cerrar.
- MB-1: el modelo a veces prefiere el catálogo CAF_CAT_SEXO o rutas no recuperadas;
  requiere decisión sobre ajuste de prompt/expectativa (fuera del alcance de este paso).
- Latencia: con 8000 TPM, casi toda consulta multibase de 2-3 llamadas espera ~60 s;
  una batería de 6 consultas tarda ~4-5 min.
- El estimador sigue siendo heurístico (no tokenizer del proveedor).
- Advertencia de sentence-transformers: `get_sentence_embedding_dimension` renombrado
  (FutureWarning en src/explorador.py:167; no corregido, fuera de alcance).
- Scripts auxiliares de ejecución en results/ (ignorado por git): run_paso4.cmd y
  run_tests.cmd, con registros paso4_*.log.

## Paso 4.2 — Simplificación del explorador multibase (2026-12-04)

Base: commit 660136e. Sin commits. Mismo modelo (openai/gpt-oss-120b), proveedor (Groq
on_demand, 8000 TPM), catálogo, grafo y embeddings. Explorador histórico, generador,
validador, ejecutor, pipeline y Streamlit sin cambios (solo el script de evaluación usa
el modo multibase). Solo preguntas sintéticas.

### Flujo implementado

1. Preparación local determinística (`explorer_tools.prepare_multibase_context`):
   búsqueda vectorial global existente (6 candidatas) → relaciones directas verificadas
   entre candidatas (`_edge_relations`: excluye deshabilitadas y pending_review) → solo
   para grupos de candidatas aún no conectados, hasta 2 caminos por par de grupos con
   `find_join_path` (máx. 6 en total, más cortos primero). Las intermedias entran por
   esos caminos aunque su similitud sea baja (p. ej. RCS_ESTABLECIMIENTO en MB-3).
2. Proyección compacta (`compact_selection_context`): cada entidad, relación y camino una
   sola vez; IDs estables `rel_`/`path_`; relaciones sin evidencia ni pares duplicados;
   intermedias y candidatas previas con descripción breve.
3. Una llamada principal a Groq con salida estructurada forzada (`select_context`,
   `tool_choice="required"`): status ready/clarification/unsupported/refine, tables,
   relation_ids, path_ids, reasoning, message. Sin SQL ni condiciones JOIN del modelo.
4. Como máximo una llamada adicional (`max_llm_calls = 2`): refinamiento con 1-3
   consultas en lenguaje natural (top 4 cada una, máx. 10 candidatas) o recuperación de
   un error de formato. Un segundo refine termina en `failed`, nunca en `unsupported`.
5. Finalización determinística (`finalize_multibase`, validaciones conservadas). La
   salida estructurada se traduce así (`AgentExplorerLC._final_args`):
   - `tables` es la autoridad sobre qué entidades se necesitan.
   - relation_ids/path_ids solo conectan: una entidad no declarada se conserva únicamente
     si queda entre entidades declaradas (poda de hojas sobre el subgrafo recuperado).
   - un par sin relación elegida conserva todas sus alternativas recuperadas.
   - IDs desconocidos o no ofrecidos pasan a la compuerta, que los rechaza.
6. Presupuesto: si la solicitud estimada supera `GROQ_EXPLORER_CONTEXT_BUDGET_TOKENS`
   (6000), se descartan primero los caminos de menor prioridad; solo cuentan como
   recuperados los caminos efectivamente ofrecidos. Pacing TPM conservado.

Cambios en `finalize_multibase`: una relación recuperada por `table_neighbors`,
`find_join_path` o la preparación local es igualmente válida; una secuencia de nodos se
reconstruye desde relaciones recuperadas, habilitadas y existentes (`_path_from_recovered`).

Diagnóstico por consulta: `llm_calls`, `usage`, `llm_seconds`, `local_seconds`,
`wait_seconds` (cuota), `elapsed_seconds`, `refinement_used`, `contexts` (candidatas,
relaciones, caminos encontrados/enviados, bytes) y la selección cruda del modelo por
llamada (`calls[].selection`), para auditoría.

### Ajustes tras evaluación real (genéricos, sin excepciones por pregunta)

| Hallazgo | Causa | Corrección |
|---|---|---|
| HTTP 400 en la 2.ª llamada (MB-2, NO) | `reasoning` obligatorio en el esquema; el modelo lo omitió | `reasoning` opcional; solo `status` obligatorio |
| Refinamiento con SQL y base equivocada (MB-2) | Instrucción ambigua | Consultas en lenguaje natural; `refinement_database` solo si la pregunta nombra la base |
| Ruta perdida tras refinar (MB-2) | `keep_tables` reemplazaba candidatas y el modelo omitió caso_ai | El refinamiento agrega; `keep_tables` solo ordena y abrevia |
| Camino terminado en intermedia rechazado | Extremos del path_id no declarados | Un path_id seleccionado aporta sus extremos |
| Catálogo agregado al citar su relación (MB-1) | La regla "relación ⇒ extremos" daba autoridad a las relaciones | `tables` es la autoridad; poda de hojas no declaradas |

Cambio en la evaluación: MB-1 decía "código de sexo institucional", pero en el esquema el
código es `CAF_CAT_SEXO.SNB_codigo` ("código numérico corto asociado al sexo"), mientras
CAF_PERSONA solo tiene el identificador `CAT_idSexo`. El modelo incluía el catálogo con
razón. Se precisó la redacción ("identificador de sexo registrado en la persona
institucional") para que coincida con lo que la expectativa mide (JOIN entre bases con
COLLATE). Las tablas y relaciones esperadas no cambiaron.

### Verificación

Pruebas (`tests/test_multibase_explorer.py tests/test_explorer_optimization.py`, .venv
de Windows): 79 → 81 → 82 → 83/83 aprobadas. Las pruebas del ciclo iterativo eliminado se
reescribieron para el nuevo flujo; nuevas pruebas cubren relaciones directas, caminos con
intermedias, compactación sin duplicados, selección de fuentes, finalización estructurada,
equivalencia table_neighbors/find_join_path, relaciones deshabilitadas, refinamiento único,
no conversión a unsupported, normalización no-ready, recorte por presupuesto, diagnósticos
separados, esquema y prompt (código frente a descripción).
`tests/test_semantic_policy.py::test_inferred_links_are_not_physical_foreign_keys` falla
también en HEAD (`Explorer` sin atributo `multibase`); preexistente y fuera de alcance.

Evaluación real (`--ids MB-1 MB-2 MB-3 NO`), corridas del Paso 4.2:

| Corrida (UTC) | MB-1 | MB-2 | MB-3 | NO | Llamadas | Tokens in/out |
|---|---|---|---|---|---|---|
| 16:57 | ✗ catálogo | ✗ 400 esquema | ✅ | ✗ 400 esquema | 6 | 16 534 / 2 029 |
| 17:06 | ✗ catálogo | ✗ ruta perdida | ✅ | ✅ unsupported | 6 | 26 308 / 2 725 |
| 17:26 | ✗ catálogo | ✅ | ✅ | ✅ unsupported | 6 | 28 468 / 3 235 |
| 17:49 | ✗ catálogo | ✅ | ✅ | ✅ unsupported | 5 | 24 115 / 2 792 |

Última corrida, por consulta (tiempo = procesamiento local + LLM + espera de cuota):

| ID | Resultado | Llamadas | Tokens in/out | Local s | LLM s | Espera cuota s |
|---|---|---|---|---|---|---|
| MB-1 | ✗ ready con CAF_CAT_SEXO extra | 1 | 5175/507 | 0,23 | 2,43 | 0 |
| MB-2 | ✅ caso_ai → RCS_ESTABLECIMIENTO → OFICINA_LOCAL → REGION (con refinamiento) | 2 | 9838/1616 | 0,36 | 5,52 | 120,5 |
| MB-3 | ✅ caso_ai + RCS_ESTABLECIMIENTO (intermedia sin refinamiento) | 1 | 3842/372 | 0,24 | 1,52 | 60,0 |
| NO | ✅ unsupported | 1 | 5260/297 | 0,23 | 1,52 | 60,1 |

Comparación con el Paso 4.1 (ciclo de hasta 8 llamadas), mismas cuatro consultas:
4.1 aprobó 1/4 con 8 llamadas efectivas + 3 bloqueos de presupuesto (≈19,7k tokens de
entrada, truncados por los bloqueos); 4.2 aprueba 3/4 con 5 llamadas (24,1k entrada,
2,8k salida), sin bloqueos de presupuesto ni HTTP 429. Procesamiento real por consulta:
0,2-0,4 s local y 1,5-5,5 s de LLM; el resto del tiempo es espera de cuota TPM.

La batería completa de nueve preguntas no se ejecutó: requiere que las cuatro aprueben.

### Estado actual y decisiones pendientes

MB-1 sigue fallando por la elección del modelo, no por la preparación ni la finalización.
La selección cruda de la última corrida declara explícitamente
`tables = [caso_ai, CAF_PERSONA, CAF_CAT_SEXO]`, aunque su propio razonamiento agrupa por
`CAF_PERSONA.CAT_idSexo` y dice no requerir tablas adicionales. Como `tables` es la
autoridad, Python la conserva. Influye que CAF_CAT_SEXO es candidata de la búsqueda
vectorial y que tres de los seis caminos ofrecidos terminan en ella.

Opciones genéricas para decidir (no implementadas):
1. Justificación estructurada por entidad (`columns_used` por tabla) para que Python
   descarte entidades que solo aportan claves de JOIN. Más tokens de salida y otra
   superficie de validación.
2. Mantener la selección del modelo y documentar MB-1 como variación semántica aceptable.
3. Ajustar las instrucciones del prompt, con riesgo de sobreajuste a esta pregunta.

Otras limitaciones:
- Con 8000 TPM, casi toda consulta tras la primera espera ~60 s; MB-2 necesita
  refinamiento porque la búsqueda vectorial inicial no recupera establecimiento ni región.
- El estimador sigue siendo heurístico (bytes/4).
- Entorno de desarrollo auxiliar: Python 3.12 en la VM Linux con las mismas versiones de
  networkx/numpy/langchain que el .venv; la verificación oficial se hizo con el .venv de
  Windows. Scripts y registros auxiliares en results/ (ignorado por git):
  run_paso42.cmd y paso42_*.log.
