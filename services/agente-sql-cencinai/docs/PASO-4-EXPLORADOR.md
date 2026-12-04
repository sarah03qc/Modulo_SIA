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
