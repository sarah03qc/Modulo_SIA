# Paso 4.4 — Refinamiento final del explorador multibase

Fecha: 2026-12-05. Base: commit `df63ce3`. Sin commits. Mismo modelo (openai/gpt-oss-120b) y
proveedor (Groq). Sin cambios en el catálogo, el grafo, los embeddings ni las bases. El generador,
el validador, el ejecutor, el pipeline y Streamlit no se tocaron.

Reproducción (PowerShell, `services/agente-sql-cencinai`): `.\results\run_paso44.cmd`. Ejecuta las
pruebas, la evaluación local con `PYTHONHASHSEED=0` y la batería real con Groq. Los registros quedan
en `results/paso44_*.log`, `results/local_retrieval_evaluation.json`,
`results/explorer_multibase_evaluation.json` (historial) y `results/explorer_multibase_summary.json`.

## 1. Estrategia seleccionada: BM25 (B)

Comparación con K = 6 y RRF k = 60, sin ajuste de hiperparámetros. E = RRF(BM25, señal vectorial de
tablas), sin ejemplos ni columnas. Ejecución oficial en Windows.

| Conjunto | Estrategia | P@6 | R@6 | Completa@6 | Completa con grafo | Relaciones | Entidades extra | Tokens contexto |
|---|---|---|---|---|---|---|---|---|
| Batería 4.3 (20) | **B** | **0,35** | **0,90** | **75 %** | **90 %** | **0,89** | 5,85 | 3 016 |
| | E | 0,33 | 0,82 | 60 % | 85 % | 0,78 | 4,90 | 2 591 |
| ↳ multibase (8) | **B** | **0,42** | **0,83** | **62,5 %** | **87,5 %** | **0,89** | 5,38 | 3 152 |
| | E | 0,40 | 0,71 | 37,5 % | 75 % | 0,72 | 4,75 | 2 956 |
| Cotidianas 4.4 (8) | B | 0,21 | 0,62 | 50 % | 75 % | 0,33 | 8,13 | 3 823 |
| | E | 0,21 | 0,62 | 50 % | 75 % | 0,44 | 6,88 | 3 258 |
| ↳ multibase (4) | B / E / A | — | 0,25 / 0,25 / 0,33 | 0 % en las tres | 50 / 50 / 25 % | — | — | — |

E reduce ruido y contexto, pero no mejora la cobertura de forma consistente: la empeora en la batería
4.3 y empata en las cotidianas. Por la regla acordada se adopta **B**. El recall de columnas de BM25
es 0,51 en las primeras 5 y 0,84 en las primeras 20, frente a 0,23 y 0,45 de los embeddings de columna.

**Preguntas cotidianas** (EV-1 a EV-8: 2 SIA, 2 SIDINACC, 4 multibase; expectativas fijadas antes de
ejecutar). Se redactaron evitando el vocabulario del catálogo: "expedientes abiertos", "centros",
"peso y talla", "ayudas o beneficios", "equipo de apoyo". En las preguntas de un solo dominio, BM25
completa el 100 %. En las multibase ninguna estrategia completa sin el grafo. Es la limitación
principal: hay una brecha de vocabulario que ninguna de las señales disponibles cubre.

## 2. Cambios implementados

| Archivo | Cambio |
|---|---|
| `src/services/lexical_retrieval.py` (nuevo) | BM25 de tablas y columnas, normalización y RRF, extraídos del script experimental (sin duplicación) |
| `src/explorador.py` | `retrieval_strategy` (`lexical` por defecto; `vector` configurable por parámetro o `EXPLORER_RETRIEVAL_STRATEGY`); índice léxico construido una vez al inicializar; `retrieval_scores()`; el modo histórico SIDINACC no cambia |
| `src/services/explorer_tools.py` | Búsqueda con la estrategia configurada y desempate por nombre; `evidence_columns` por candidata; enumeración de caminos sobre un grafo no dirigido construido en orden fijo (independiente de `PYTHONHASHSEED`); orden total de caminos; `other_columns` en el contexto compacto; `validate_column_uses` y `assemble_selected_columns` |
| `src/agent_explorador_langchain.py` | `columns_used` en `select_context` (roles `requested`, `filter_group`, `count_unit`); validación en Python; una entidad declarada sin columnas que no conecta otras se descarta; claves JOIN deterministas; salida complementaria `columns_used` y `column_selection`. Se mantienen 1 llamada principal y como máximo 1 de refinamiento |
| `scripts/retrieval_battery.py` (nuevo) | Batería compartida (32 preguntas) y la selección de 14 para Groq |
| `scripts/evaluate_local_retrieval.py` | Estrategia E, fases 4.3 y cotidiana, entidades opcionales aparte, comparación de preparación 4.2 frente a 4.4 |
| `scripts/evaluate_multibase_explorer.py` | `CASES` intacto; métricas de cobertura de entidades y columnas, relaciones, P/R/F1, exacta, redundantes, estado, fuentes e integridad JOIN/COLLATE; resumen por dominio |
| `tests/test_explorer_refinement.py` (nuevo); ajustes en `test_multibase_explorer.py` y `test_local_retrieval_evaluation.py` | 15 pruebas nuevas; la prueba vectorial fija `retrieval_strategy="vector"`; batería de 32 |

**Caminos.** El desempate quedó corregido: con semillas 0, 1, 2, 3 y 17 el resultado es idéntico
(prueba con subprocesos), y la evaluación local completa también lo es con las semillas 0 y 7.

La priorización por evidencia de columnas se midió y **no se adoptó**:

| Preparación (B, batería 4.3) | Completa | Relaciones | Intermedias | Caminos | Tokens |
|---|---|---|---|---|---|
| 4.2 determinista (adoptada) | 90 % | 0,89 | 0,90 | 3,4 | 3 016 |
| Filtro estricto por foco | 90 % | 0,78 | 0,70 | 2,25 | 2 711 |
| Priorización por foco | 90 % | 0,81 | 0,80 | 3,4 | 3 081 |

Ambas variantes pierden intermedias necesarias (`vinculo_persona` en MB-5) porque la evidencia está
dominada por columnas genéricas como `per_id_persona`. El foco queda registrado en el contexto como
información y no filtra caminos. No se inventaron relaciones territoriales.

## 3. Pruebas

- Windows (`.venv`): `test_multibase_explorer`, `test_explorer_optimization`,
  `test_local_retrieval_evaluation` y `test_explorer_refinement` → **121/121**.
- Otras suites relacionadas: 49/50. Falla `test_semantic_policy::test_inferred_links_are_not_physical_foreign_keys`,
  que ya fallaba en `HEAD` y queda fuera de alcance.

## 4. Batería real con Groq (14 preguntas, una sola ejecución)

| ID | Resultado | Llamadas | Tokens entrada/salida | Notas |
|---|---|---|---|---|
| SIA-1 | ✗ clarification | 1 | 3 621/421 | BM25 sitúa `caso_estado_historial` primero; el modelo pide elegir entre historial y estado vigente |
| SIA-2 | ✅ exacta | 1 | 5 630/403 | |
| SID-1 | ✅ exacta | 1 | 4 795/349 | |
| SID-2 | ✅ exacta | 1 | 3 652/487 | |
| MB-1 | ✅ exacta | 1 | 3 572/713 | `columns_used`: `caso_id` (count_unit), `CAT_idSexo` (filter_group); sin catálogo |
| MB-2 | ✗ ready erróneo | 2 | 11 308/1 471 | Refinamiento restringido a SIA pese a la instrucción; eligió `ref_contexto.region_nombre` (instantánea) |
| MB-3 | ✅ exacta | 1 | 4 770/496 | |
| AMB | ✅ clarification | 1 | 4 596/250 | |
| NO | ✅ unsupported | 2 | 10 319/630 | |
| EV-5 | ✗ clarification | 1 | 5 793/580 | Candidatas sin `caso_ai` ni `CAF_CAT_SEXO`; pidió aclaración en vez de refinar |
| EV-6 | ✅ exacta | 1 | 5 017/649 | "centros" → `RCS_ESTABLECIMIENTO` |
| EV-7 | ✗ clarification | 1 | 5 210/295 | "uno a uno" sin correspondencia en el catálogo |
| EV-8 | ✗ clarification | 1 | 5 799/715 | "equipo de apoyo" y "ayudas" sin correspondencia |
| MB-8 | ✅ exacta* | 1 | 3 617/941 | 4 entidades; catálogo incluido porque se pide la descripción |

\* MB-8 no supera el criterio histórico `passed` solo porque este compara la dirección de la arista
(`caso_ai → caso_cierre`, también válida).

| Dominio | Preguntas | Estado correcto | Cubiertas | P / R / F1 | Exacta | Relaciones | Columnas | Fuentes | Integridad JOIN/COLLATE |
|---|---|---|---|---|---|---|---|---|---|
| Total | 14 | 71,4 % | 64,3 % | 0,61 / 0,60 / 0,61 | 58,3 % | 0,50 | 0,58 | 58,3 % | 100 % |
| SIA | 2 | 50 % | 50 % | 0,50 / 0,50 / 0,50 | 50 % | — | 0,50 | 50 % | 100 % |
| SIDINACC | 2 | 100 % | 100 % | 1 / 1 / 1 | 100 % | — | 1,00 | 100 % | 100 % |
| Multibase | 8 | 62,5 % | 50 % | 0,54 / 0,53 / 0,54 | 50 % | 0,50 | 0,50 | 50 % | 100 % |
| No respondibles | 2 | 100 % | 100 % | — | — | — | — | — | — |

En las 7 preguntas respondibles cubiertas, la cobertura de columnas fue del 100 % y la de relaciones
también; entidades redundantes, ninguna. Los fallos son de la pregunta completa, no de columnas sueltas.

Rendimiento: 16 llamadas, 77 699 tokens de entrada y 8 400 de salida. Procesamiento real: 32,9 s de
LLM y 0,41 s locales (unos 2,4 s por pregunta). Espera por cuota: 904,9 s, el 92 % de los 16,4 min
totales. Codificación local de la pregunta: unos 47 ms en Windows.

## 5. Comparación con los pasos 4.2 y 4.3

| Indicador | 4.2 (última corrida) | 4.4 |
|---|---|---|
| MB-1 / MB-2 / MB-3 / NO | ✗ / ✅ / ✅ / ✅ | ✅ / ✗ / ✅ / ✅ |
| Llamadas en esas 4 preguntas | 5 | 6 |
| Tokens de entrada en esas 4 | 24 115 | 29 969 |
| 9 preguntas originales (criterio histórico) | — | 7/9 |
| Recuperación local multibase completa con grafo (paso 4.3 → 4.4) | 50 % (A, vectorial) | 87,5 % (B) |
| Reproducibilidad de caminos | dependía de `PYTHONHASHSEED` | determinista |
| Salida de columnas para el generador | no existía | `columns_used` con roles y claves JOIN |

## 6. Defectos y limitaciones pendientes

1. **Regresión de SIA-1:** con BM25, la tabla histórica supera a `caso_ai` y el modelo pide aclaración.
2. **MB-2:** el modelo sigue usando `refinement_database` de forma incorrecta y aceptó una instantánea
   pese a la exclusión explícita. Además, `caso_ai.region_id` no tiene relación modelada con `CAF_CAT_REGION`.
3. **Preguntas cotidianas multibase:** hay una brecha de vocabulario en la recuperación, y ante ella el
   modelo prefiere aclarar en lugar de refinar (3 de 4 fallaron).
4. La priorización de caminos por evidencia de columnas no se adoptó porque perdía intermedias necesarias.
   Siguen ofreciéndose unos 3,3 caminos redundantes por pregunta.
5. **Entidades redundantes:** se registran (media de 0,17) pero no se evaluó su efecto sobre el SQL,
   porque no hay generador todavía. No se declaran inocuas.
6. La batería es pequeña (8 preguntas multibase reales) y se ejecutó una sola vez; la variabilidad del
   modelo no está estimada.
7. El modo léxico sigue cargando el modelo de embeddings al iniciar, porque lo requiere la alternativa vectorial.
8. Con 8 000 TPM, la latencia la domina la espera de cuota.
