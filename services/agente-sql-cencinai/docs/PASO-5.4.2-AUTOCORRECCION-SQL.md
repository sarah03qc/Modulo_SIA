# Paso 5.4.2 — Autocorrección SQL controlada

Referencia: commit `ff0be0d` y `docs/PASO-5.4.1-AUDITORIA-SEMANTICA.md`.
Configuración:
- Arquitectura A (esquema completo compacto) con GPT-OSS-120B.
- Prompt `5.4.1` y capa semántica `5.4.1-1` (103 correcciones), glosario `5.4.1-1`.
- `max_tokens` de 8 192 y temperatura 0, como en 5.3.3. Perfil de cuota Developer.

Groq se usa solo como proveedor temporal: el diagnóstico, las rutas y la corrección funcionan con cualquier modelo integrado con LangChain.

No se modificaron relaciones, referencias, explorador, modelo ni arquitectura. No hay excepciones por pregunta. No se hicieron commits ni pushes.

Resultados: `results/autocorrection_evaluation.json` (primer intento, corrección y resultado final por pregunta, con revisión manual). Comando: `results\run_paso542.cmd`.

## 1. Resumen

| | 5.3.3 (orientativo) | **Primer intento 5.4.2** | **Final con autocorrección** |
|---|---|---|---|
| Execution Accuracy (24 respondibles) | 21 | 20 | **22** |
| Exactitud semántica (24) | 21 | 19 | **21** |
| Multibase (11), semántica | 9 | 8 | **10** |
| Lenguaje cotidiano (9), semántica | 6 | 6 | **7** |
| Históricas (16) / nuevas (8), semántica | 13 / 8 | 12 / 7 | 13 / 8 |
| Abstenciones en preguntas respondibles | 1 (EV-9) | 1 (EV-9) | 1 (EV-9) |
| Controles con abstención correcta (4) | 3 | 3 | 3 |
| Consultas rechazadas | 1 | 2 (ambas `UNAPPROVED_JOIN`) | **0** |
| Errores de proveedor | 0 | 0 | 0 |

**Autocorrección:**
- **Intentos:** 2 correcciones, una por pregunta. Las 2 se recuperaron con un resultado correcto: **EV-7 y M-MB-1**.
- **Coste adicional:** 2 llamadas extra (30 en total frente a 28), con 42 418 tokens de entrada y 1 795 de salida (+7 % de tokens) y 8,8 s de latencia.
- **Totales de la ejecución:**
  - Tokens: 590 649 de entrada y 17 385 de salida.
  - Coste: **0,207 USD**.
  - Latencia media de generación por pregunta: 3,06 s.
  - Espera por ritmo de cuota: 46,9 s (control local; no hubo errores 429).

La comparación con 5.3.3 es orientativa. Con temperatura 0, la interpretación varía entre ejecuciones:
- **SIA-5** acertó en 5.3.3 y ahora falla.
- **M-MB-1** acertó en 5.3.3 y ahora falla en el primer intento.

Por eso no se atribuye al conocimiento corregido una mejora de la generación inicial. La mejora medible de este paso es la que aporta la autocorrección sobre el mismo primer intento: **+2 en Execution Accuracy y +2 en exactitud semántica, sin efectos adversos**.

## 2. Diagnóstico estructurado

**Interfaz:**
- `SecurityError` conserva su mensaje y su interfaz (`validate_multibase_query`, `evaluate_multibase_query`) y añade `code`, `category` y `details`. Los códigos se asignan en cada punto de rechazo, no se deducen del texto.
- `diagnose_multibase_query()` devuelve `{ok, code, category, message, details}`. Cualquier excepción inesperada se convierte en `INTERNAL_ERROR`, que rechaza la consulta.

| Categoría | Códigos | ¿Autocorregible? |
|---|---|---|
| `security` | `NOT_SINGLE_SELECT`, `FORBIDDEN_CONSTRUCT`, `FORBIDDEN_SYNTAX`, `FORBIDDEN_FUNCTION`, `EXTERNAL_ACCESS`, `UNAUTHORIZED_DATABASE`, `UNAUTHORIZED_SOURCE`, `EMPTY_OR_TOO_LONG`, `LOCAL_NAME_REQUIRED` | No |
| `recoverable` | `UNAPPROVED_JOIN`, `INCOMPLETE_COMPOSITE_KEY`, `MISSING_COLLATE`, `CARTESIAN_PRODUCT`, `OR_IN_JOIN`, `COMPUTED_JOIN_KEY`, `UNKNOWN_COLUMN`, `AMBIGUOUS_COLUMN`, `UNTRACEABLE_COLUMN`, `UNQUALIFIED_TABLE`, `NON_TSQL_SYNTAX`, `PARSE_ERROR`, `IMPLICIT_STATE_FILTER`, `NULL_REPLACEMENT`, `MAX_PERIOD` | Sí (una vez) |
| `internal` | `INTERNAL_ERROR` | No |

**Detalles relacionales:**
- Entidades implicadas y pares de columnas usados (con su COLLATE).
- La relación esperada y la intercalación requerida (`MISSING_COLLATE`).
- Las relaciones candidatas completas (`INCOMPLETE_COMPOSITE_KEY`).
- Las entidades enlazadas y las no enlazadas (`CARTESIAN_PRODUCT`).

Un código desconocido se clasifica como `security`. No se relajó ninguna validación: toda la suite previa sigue pasando con los mismos rechazos y mensajes.

## 3. Rutas autorizadas (`src/sql_routes.py`)

**Construcción:**
- **Grafo:** NetworkX sobre `context.relationships`, es decir, solo relaciones habilitadas y canónicas.
- **Búsqueda:** `shortest_simple_paths` con hasta 3 saltos, devolviendo como máximo 3 rutas.
- **Contenido de cada salto:** todas las relaciones entre sus dos entidades (por ejemplo, las cuatro de `CAF_MENOR → CAF_PERSONA`), con pares completos, COLLATE, cardinalidad y tipo.

**Orden:** primero las rutas que transportan el concepto de las columnas usadas en la unión rechazada (`preserves_join_columns`), luego la longitud. No se elige la ruta: el modelo recibe las opciones y la instrucción de que la más corta no es necesariamente la correcta.

**Rutas según el error:**
- **Unión no aprobada:** rutas entre las dos entidades.
- **Clave compuesta o COLLATE:** solo las relaciones directas.
- **Producto cartesiano:** rutas entre las entidades enlazadas y las no enlazadas.
- **Columnas desconocidas:** sin rutas.

En EV-7 y M-MB-1 el bloque de rutas ocupó unos 590 tokens.

## 4. Autocorrección (`src/sql_autocorrection.py`)

**Flujo:**
1. Generación inicial con el generador existente.
2. Diagnóstico estructurado.
3. Solo si el error es `recoverable` y la autocorrección está activa: **una** llamada adicional (`correct_from_diagnostic`). Recibe el mismo prompt y contexto autorizado, la pregunta original, el SQL rechazado, el diagnóstico y las rutas pertinentes, con instrucciones de conservar la intención y no añadir filtros.
4. Validación completa de la consulta corregida.
5. Si vuelve a fallar, error controlado sin SQL.

**Cuándo no se intenta:** ante violaciones de seguridad, errores internos, abstenciones del modelo (ambigüedad o falta de información) ni errores de proveedor.

**Garantías:**
- El módulo no ejecuta SQL. Solo se ejecuta `final["sql"]` cuando es válido, y el ejecutor vuelve a validarlo.
- Configurable: `SQL_AUTOCORRECTION=0` o `--no-autocorrection`.
- Sin ciclos: `MAX_CORRECTIONS = 1`.

## 5. Análisis por pregunta

| Pregunta | 5.3.3 | Primer intento | Final | Observación |
|---|---|---|---|---|
| **EV-7** | ✗ | ✗ `UNAPPROVED_JOIN` | **✓ recuperada** | El primer intento ya usaba la ruta correcta `ate_individual → caso_ai` (clave compuesta), pero añadía la unión no autorizada `ate_individual → vinculo_persona`. La corrección eliminó esa unión: `… → caso_ai → CAF_PERSONA (COLLATE)`, edad en años cumplidos, 257 personas, igual a la lectura persona-edad de la referencia |
| **M-MB-1** | ✓ | ✗ `UNAPPROVED_JOIN` | **✓ recuperada** | Atajo `ate_individual → vinculo_persona`. Corrección: `ate_individual → caso_ai (clave compuesta) → vinculo_persona → CAF_PERSONA (COLLATE) → CAF_CAT_SEXO`, una ruta autorizada que conserva la persona y no multiplica filas |
| EV-8 | ✗ | ✗ | ✗ | Ruta correcta, pero vuelve a añadir el filtro no pedido `estado = 'ADMITIDA_AI'`. La consulta es válida, así que no se corrige, y coincide por azar (3 servicios). No es un error relacional |
| SIA-5 | ✓ | ✗ | ✗ | Lee "en lo que va de 2025" como 2025 hasta hoy (48 frente a 36). Es variabilidad de interpretación (la redacción envejeció); la consulta es válida |
| EV-9 | ✗ | ✗ abstención | ✗ | Pide el código de "familia cambió de CEN". Las abstenciones no se corrigen por diseño |
| X-AMB-2 | ✗ | ✗ | ✗ | Responde con la evaluación nutricional sin señalar la ambigüedad |
| MB-2, EV-5, EV-10, M-MB-2, M-MB-3, M-MB-4 y demás | ✓ | ✓ | ✓ | Multisalto correcto en el primer intento. M-MB-3 usa `ref_referencia → vinculo_persona → CAF_PERSONA (COLLATE) → CAF_MENOR` |

**Patrón:**
- Los dos rechazos del primer intento son el mismo atajo: unir `ate_individual.per_id_persona` directamente con `vinculo_persona`, que es el mismo concepto pero sin relación habilitada.
- La capa semántica ya describía la ruta por `caso_ai`; aun así el modelo tomó el atajo en 2 de 3 preguntas que la requerían.
- La autocorrección, con el diagnóstico `UNAPPROVED_JOIN` y las rutas (`ate_individual → caso_ai → …`), lo resolvió en ambos casos sin cambiar la intención: mismas columnas, filtros y unidad.
- Los errores que quedan (EV-8, SIA-5, EV-9, X-AMB-2) son de interpretación o de abstención y producen SQL válido o ninguno. Quedan fuera del alcance de la autocorrección, que solo actúa ante rechazos del validador.

## 6. Pruebas

`tests/test_sql_autocorrection.py` (38 pruebas):
- **Códigos estables:**
  - 11 violaciones de seguridad, entre ellas `DELETE`, sentencias apiladas, `SELECT INTO`, `master`, `sys`, la base equivocada, una función desconocida o calificada, `OPENROWSET`, un servidor vinculado y `PRAGMA`.
  - 8 errores recuperables.
- **Detalles e interfaz:** detalles relacionales completos, interfaz y mensajes sin cambios, y errores internos que fallan cerrados.
- **Rutas:**
  - conservan la clave compuesta, el COLLATE y la cardinalidad;
  - se ofrecen varias rutas con la de identidad primero (`ref_referencia → vinculo_persona`);
  - listan las 4 relaciones de `CAF_MENOR`;
  - ninguna relación inventada, y limitadas al error.
- **Autocorrección:**
  - corrección exitosa;
  - corrección fallida con error controlado;
  - límite de una corrección;
  - sin corrección ante 5 tipos de violación de seguridad, errores internos, abstenciones o configuración desactivada;
  - configuración por entorno;
  - sin llamada extra si el primer intento es válido.
- **Evaluador:** solo ejecuta SQL validado; el SQL rechazado nunca llega al ejecutor.

Suite completa: **462 passed** en Windows (`results/paso542_pytest.log`).

## 7. Limitaciones

- Es una sola ejecución de 28 preguntas. Las diferencias de 1–2 preguntas con 5.3.3 se deben en parte a la variabilidad del modelo; la comparación válida es la del primer intento frente al final dentro de esta ejecución.
- La corrección reenvía el contexto completo (≈21 000 tokens por llamada). En producción con modelos institucionales conviene medir ese coste de latencia.
- La autocorrección no cubre errores de ejecución de SQL Server ni errores semánticos sobre SQL válido (filtros no pedidos, interpretaciones temporales). Abordarlos requeriría otro mecanismo, no reintentos.

## 8. Archivos

**Nuevos:**
- `src/sql_routes.py`, `src/sql_autocorrection.py`
- `scripts/evaluate_autocorrection.py`, `tests/test_sql_autocorrection.py`
- `results/run_paso542.cmd`, `results/autocorrection_evaluation.json`, `results/paso542_*.log`
- Este informe

**Modificados:**
- `src/services/security_check.py`: códigos y categorías; `LIMIT` separado de `PRAGMA`/`ATTACH`; nombres de dos partes separados de bases no autorizadas.
- `src/services/multibase_validation.py`: códigos, detalles y `diagnose_multibase_query`.
- `src/semantic_policy.py`: códigos.
- `src/agent_generator_langchain.py`: `correct_from_diagnostic`, `build_correction_messages`, `CORRECTION_INSTRUCTIONS` y la invocación compartida `_invoke_sql_tool`; el mensaje de error de la ruta multibase ya no nombra al proveedor (el generador histórico, fuera de este flujo, conserva el suyo).

**Sin cambios:** relaciones del grafo, capa semántica, glosario, prompt 5.4.1, explorador y referencias congeladas.
