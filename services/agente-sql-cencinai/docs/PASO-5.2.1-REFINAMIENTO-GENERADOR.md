# Paso 5.2.1 — Refinamiento controlado del generador

Referencia: commit `d6f6d75` y `docs/PASO-5.2-EVALUACION-GENERADOR.md`.
Un único ciclo de refinamiento y evaluación. Mismo modelo y proveedor (Groq, `openai/gpt-oss-120b`), mismos contextos ideales, mismas preguntas y referencias del 5.2. Sin cambios en el explorador 4.4, el catálogo, el grafo, los embeddings, las bases de datos, los permisos ni el validador. Sin commits ni pushes.

## 1. Resumen

| | 5.2 | 5.2.1 |
|---|---|---|
| Preguntas conocidas correctas (revisión semántica) | 8/12 | **8/12** |
| Execution Accuracy (conocidas) | 8/12 | 8/12 |
| SQL generado / validado / ejecutado (conocidas) | 10 / 10 / 9 | 12 / 8 / 8 |
| Preguntas nuevas correctas | — | **3/4** |
| Tokens conocidas (entrada + salida) | 24 324 + 5 384 = 29 708 | 41 420 + 7 065 = 48 485 (+63 %) |
| Latencia de generación conocidas (total / máx.) | 19,6 s / 2,1 s | 29,9 s / 4,7 s |
| Espera por cuota (aparte) | 285 s | 623 s conocidas + 234 s nuevas |
| Errores de proveedor | 0 | 0 |

El total no mejoró: 8/12 en las preguntas conocidas, con una composición distinta.

**Lo que se corrigió:**
- SID-3 ya cuenta la unidad correcta.
- Desaparecieron las abstenciones por vocabulario: EV-7 y EV-8 ya generan SQL.
- MB-2 ya no usa un alias reservado.
- Las preguntas nuevas de granularidad (2/2) y una de las dos cotidianas pasan.

**Lo que apareció:**
- **El modelo malinterpretó la convención de alias.** En MB-2 y EV-8 creó CTE llamadas `t1…tn` que envuelven `SELECT *`.
- **Hay un defecto previo del validador, que ya está diagnosticado.** Rechaza como "producto cartesiano" cualquier consulta con varias CTE o con una CTE referenciada por alias. Eso tumbó EV-5, que en 5.2 era correcta.
- **Siguen dos errores semánticos:** un filtro no pedido en EV-8 y la abstención de EV-10.

## 2. Correcciones deterministas

### 2.1 Falso negativo del evaluador (`N'...'`)
`structural_checks` ahora considera `exp.National` (literales Unicode `N'...'`) además de `exp.Literal`. También admite alternativas de literal (`["ACTIVO","CERRADO"]`), listas de columnas equivalentes para `count_distinct` y `allow_exists`.

**Reevaluación histórica** (`results/ideal_context_rescored.json`, sin llamadas a Groq ni a SQL Server):

| Métrica 5.2 | Original | Corregida |
|---|---|---|
| Generadas / validadas / ejecutadas / EA | 10 / 10 / 9 / 8 | 10 / 10 / 9 / 8 |
| `correct_automatic` | 7/12 | **8/12** |

Solo cambió SIA-5 (`literal:TRASLADO` False → True). Ahora la métrica automática coincide con la revisión manual del 5.2.

### 2.2 Diagnóstico de SQL Server en el ejecutor
`src/db.py`: `DatabaseError` conserva `sql_error_number` y `category` (una tabla fija: syntax, invalid_column, permission, lock_timeout, collation_conflict, connection, etc.). El mensaje al usuario sigue siendo genérico. El log local (`logging`, nivel WARNING) registra solo el número y la categoría. Nunca se guardan el texto del servidor (que puede nombrar objetos o valores) ni datos de conexión. Hay pruebas para la extracción del número en sus distintas formas de pymssql y para que no se filtre el mensaje.

### 2.3 MB-2: diagnóstico **confirmado**
`results/mb2_diagnosis.json`:
- SQL original del 5.2 (alias `of`): falla con **error 156** (*syntax*).
- El mismo SQL cambiando **solo** el alias `of` → `ofl`: se ejecuta, devuelve 9 filas y **coincide exactamente con la referencia**.

Causa confirmada: `OF` es palabra reservada de T-SQL.

### 2.4 Convención de alias seguros
El prompt (`PROMPT_VERSION = "5.2.1"`) exige alias `t1, t2, t3…` en orden de aparición y prohíbe palabras o palabras reservadas como alias. El problema original desapareció: los 16 SQL usan alias `t1…`. Efecto no deseado en §5.

## 3. Granularidad y unidad de conteo

**Prompt:** el criterio de cardinalidad se sustituyó por un procedimiento de cuatro pasos:
1. Identificar qué se cuenta.
2. Localizar la columna que identifica esa unidad.
3. Si es única por fila y ningún JOIN multiplica, usar `COUNT(*)`.
4. Si la unidad se repite (historia, períodos, varios registros) o un JOIN hacia el lado "muchos" multiplica, usar `COUNT(DISTINCT …)` o `EXISTS`.

Se añadió explícitamente: no usar `COUNT(DISTINCT)` por costumbre.

**Capa explícita** (`knowledge/granularity.json`, 27 entidades): para cada entidad indica qué representa una fila, las unidades contables con su columna y si son únicas por fila, y las columnas por las que se repite (`repeats_by`). `src/semantic_knowledge.validate` la valida contra el grafo: entidades y columnas existen, y toda unidad marcada única es la clave primaria de una sola columna. El catálogo, el grafo y los embeddings no cambiaron.

**Resultado:** en las cinco preguntas donde la unidad importa, el modelo eligió bien:
- SID-3, GR-1 y GR-2 usan `COUNT(DISTINCT …)`.
- MB-1, MB-3 y SID-4 usan `COUNT(*)` donde la unidad ya es única.

No apareció ningún `COUNT(DISTINCT)` innecesario que cambie resultados.

## 4. Glosario institucional

`knowledge/glossary.json` (versión `5.2.1-1`) se construyó a partir del dominio completo, no de las preguntas fallidas:
- 23 conceptos: programa A.I., red CEN-CINAI, caso, cierre, referencia, posible referencia, atención individual, atención grupal, plan, valoración, programación, coordinación, persona, edad, sexo, menor, familia, servicio, evaluación nutricional, establecimiento, oficina local, región y período.
- Cada concepto tiene equivalencias claras, lecturas dependientes del contexto (con advertencias) y su unidad de conteo.
- Además: expresiones temporales y 5 grupos de expresiones ambiguas (activo/vigente en SIDINACC, región del caso, "evaluación", "atendidos", "eliminados").

**Reglas de uso:**
- Una equivalencia identifica un concepto, nunca es un filtro.
- Una lectura dependiente del contexto solo se aplica si la pregunta expresa la condición y una columna documenta el valor.
- Una ambigüedad real se aclara, no se adivina.

`src/semantic_knowledge.select(context)` entrega al generador los conceptos globales, los conceptos de las entidades del contexto, las expresiones temporales y ambiguas, y la granularidad de esas entidades. Está pensado para que el recuperador lo reutilice; el explorador no se tocó.

**Criterio de abstención:** una diferencia de vocabulario no es falta de información. El modelo se abstiene solo si falta una entidad o columna indispensable, ante una ambigüedad real o si se pide algo que el contexto no contiene.

**Versiones registradas:** prompt `5.2.1`; conocimiento glosario `5.2.1-1`, granularidad `5.2.1-1`, SHA-256 `0d398c8f…f575`. Los hashes de definiciones se conservan: preguntas conocidas `413558c5…7062` (idéntico al del 5.2) y preguntas nuevas `d7811a72…61c4`.

**Advertencia de validez:** como el glosario cubre todo el dominio, contiene expresiones que aparecen literalmente en EV-5, EV-7 y EV-8 ("que acompaña ahora", "seguimiento uno a uno", "enviado al equipo de apoyo", "ayudas"). Las mejoras de abstención en esas preguntas miden en parte esa coincidencia. Las preguntas cotidianas nuevas usan a propósito formulaciones ausentes del glosario.

## 5. Evaluación

**Ejecución:**
- Pruebas: 349 passed en Windows (`results/paso521_pytest.log`); 22 nuevas en `tests/test_generator_refinement.py`.
- Batería única: 16 generaciones, sin autocorrección (`results/generator_refinement_evaluation.json`).
- Las referencias nuevas se ejecutaron antes de la generación (`results/generator_refinement_references.json`).

### 5.1 Preguntas conocidas (12)

| Pregunta | 5.2 | 5.2.1 | Cambio | Origen del error 5.2.1 |
|---|---|---|---|---|
| SIA-1 | ✓ | ✓ | — | — |
| SIA-4 | ✓ | ✓ | — | — |
| SIA-5 | ✓ | ✓ | — | — |
| SID-3 | ✗ COUNT(*) | ✓ COUNT(DISTINCT) | **corregida** | — |
| SID-4 | ✓ | ✓ | — | — |
| SID-5 | ✓ | ✓ | — | — |
| MB-1 | ✓ | ✓ | — | — |
| MB-2 | ✗ alias `of` (error 156) | ✗ CTE `t1..t4` con `SELECT *` | otro fallo | generación SQL (+ falso rechazo del validador) |
| MB-3 | ✓ | ✓ | — | — |
| EV-5 | ✓ | ✗ rechazada por el validador | **regresión** | falso rechazo del validador |
| EV-7 | ✗ abstención | ✗ clave compuesta parcial + edad aproximada | ya genera | generación SQL |
| EV-8 | ✗ abstención | ✗ filtro no pedido `ADMITIDA_AI` + CTE `SELECT *` | ya genera | interpretación semántica |

Por dominio: SIA 3/3 → 3/3; SIDINACC 2/3 → **3/3**; multibase 3/6 → **2/6**.

### 5.2 Preguntas nuevas (4, expectativas fijadas antes de llamar al modelo)

| Pregunta | Tipo | Resultado | Detalle |
|---|---|---|---|
| GR-1 "¿Cuántas familias tienen detalle familiar registrado en el sistema?" | granularidad (historización) | ✓ | `COUNT(DISTINCT FAM_idFamilia)` = 3 474 |
| GR-2 "¿Cuántas personas con un caso activo recibieron alguna atención individual durante 2025?" | granularidad (JOIN multiplicador) | ✓ | `COUNT(DISTINCT per_id_persona)`, clave compuesta completa = 310 |
| EV-9 "¿Cuántos expedientes se cerraron porque la familia cambió de CEN?" | cotidiana | ✓ | Interpretó "cambió de CEN" como `TRASLADO` = 394 |
| EV-10 "¿En cuántos CEN-CINAI hay niños con un expediente todavía sin cerrar?" | cotidiana | ✗ | Abstención: "no hay entidad que identifique a los niños" |

### 5.3 SQL generado frente a referencia en los fallos

**MB-2.** El modelo aplicó la convención de alias a los nombres de CTE:
```sql
WITH t1 AS (SELECT * FROM SIA_CENCINAI.dbo.caso_ai), t2 AS (SELECT * FROM SIDINACC_LOCAL.dbo.RCS_ESTABLECIMIENTO), ...
SELECT t4.REG_nombre AS region_nombre, COUNT(*) AS total_casos
FROM t1 JOIN t2 ON t2.EST_idEstablecimiento = t1.establecimiento_id JOIN t3 ON ... JOIN t4 ON ... GROUP BY t4.REG_nombre
```
Lógicamente equivale a la referencia (`COUNT(*)` vale porque la cadena es many_to_one). El validador la rechazó con un motivo falso: "producto cartesiano" (§6). Aun corrigiendo ese defecto, seguiría rechazada porque `SELECT *` impide verificar el linaje de `REG_nombre`, un rechazo conservador correcto.

**EV-5.** El SQL es correcto: CTE de casos `ACTIVO`, COLLATE copiado, y `COUNT(*)` equivale a personas porque hay como máximo un caso activo por persona. Fue rechazado únicamente porque la CTE se referencia con alias (`FROM casos_activos ca`). No se ejecutó: el diseño nunca ejecuta consultas rechazadas.

**EV-7.**
```sql
JOIN SIA_CENCINAI.dbo.caso_ai AS t2 ON a.per_id_persona = t2.per_id_persona   -- falta caso_id
... DATEDIFF(year, t3.PER_fechaNacimiento, GETDATE()) AS edad                  -- no da años cumplidos
```
El validador rechazó correctamente la clave compuesta parcial. La edad aproximada es un segundo error semántico.

**EV-8.** Añadió `WHERE t1.estado = 'ADMITIDA_AI'`: aplicó la lectura dependiente del contexto "admitido" sin que la pregunta la expresara ("enviados" = cualquier referencia). Incumple la regla "no convertir una expresión en filtro". También usa CTE `t1..t5` con `SELECT *`.

**EV-10.** Se abstuvo por "niños". La lectura del glosario ("chicos/niños" no implica filtro de edad) pertenece al concepto *persona*, que solo se selecciona si `CAF_PERSONA` está en el contexto. El contexto ideal (`caso_ai`, `RCS_ESTABLECIMIENTO`) era suficiente: el defecto está en la selección del conocimiento.

### 5.4 Clasificación de errores (5.2.1, 16 preguntas)

| Origen | Preguntas |
|---|---|
| Interpretación semántica | EV-8, EV-10 |
| Generación SQL | MB-2, EV-7 |
| Falso rechazo del validador | EV-5 (también contribuye en MB-2 y EV-8) |
| Contexto ideal insuficiente | — |
| Deficiencia de validación (aprobar algo incorrecto) | — |
| Ejecución | — |
| Proveedor | — (0 errores; 0 respuestas 413/429) |

## 6. Defecto del validador (diagnosticado, no corregido)

`_Checker._check_joins` enumera como instancias de tabla todas las fuentes visibles del ámbito (`scope.sources`). En SQLGlot, ese conjunto incluye todas las CTE definidas antes, aunque el ámbito no las use, y el nombre de una CTE además de su alias. Por eso:
- con dos o más CTE, cada definición de CTE "ve" las anteriores como instancias sin unir;
- `FROM cte AS x` cuenta `cte` y `x` como dos instancias.

En ambos casos aparece un falso "producto cartesiano". Las pruebas del 5.1 solo cubrían una CTE sin alias.

**Evidencia** (prueba en memoria, sin modificar archivos), sustituyendo por `scope.selected_sources`:
- EV-5 se aprueba.
- MB-2 y EV-8 pasan a rechazarse por "la columna … no existe en la subconsulta" (`SELECT *`, linaje no verificable).
- EV-7 sigue rechazada por la clave compuesta parcial.

La corrección propuesta no debilita el validador: toda instancia referenciada debe seguir unida por relaciones aprobadas.

## 7. Comparación con el paso 5.2

- **Execution Accuracy (conocidas):** 8/12 → 8/12. **Exactitud semántica:** 8/12 → 8/12.
- **Errores de generación:**
  - Las abstenciones bajan de 2 a 0.
  - Los errores de unidad de conteo bajan de 1 a 0.
  - Los alias reservados bajan de 1 a 0.
  - Aparecen 2 CTE con `SELECT *`, 1 clave compuesta parcial y 1 filtro no pedido.
- **Tokens:** +63 % en las conocidas (el conocimiento complementario añade unos 800–1 400 tokens por solicitud). Máximo por solicitud: 5 893 tokens reales (EV-8), aún dentro de los 8 000 TPM.
- **Latencia:** +53 % en total (máximo 4,7 s). La espera por cuota pasa a unos 55 s entre llamadas casi siempre, porque cada solicitud ronda los 4 000 tokens.

## 8. Recomendaciones (no aplicadas)

1. **Validador:** enumerar instancias con `scope.selected_sources` y añadir pruebas con varias CTE y con CTE con alias. Mantener el rechazo de `SELECT *` o implementar el linaje de estrellas sobre tablas base.
2. **Prompt:** precisar que la convención `t1…` se aplica a alias de tablas en FROM/JOIN, no a nombres de CTE. Prohibir `SELECT *` y las CTE que solo envuelven una tabla; preferir uniones directas.
3. **Selección del conocimiento:** activar los conceptos de *persona* (chicos, niños, beneficiarios, edad) también cuando el contexto contenga identificadores de persona (`per_id_persona`, `PER_idPersona`), no solo `CAF_PERSONA`.
4. **Glosario:** reforzar que "enviado/referido" incluye cualquier estado de referencia y que las lecturas dependientes del contexto requieren que la pregunta exprese la condición. Documentar en *edad* el cálculo en años cumplidos (no `DATEDIFF(year)`).
5. **Coste:** si el conocimiento complementario se usa en producción, limitar su selección para reducir el +63 % de tokens.
6. Antes del benchmarking de arquitecturas, aplicar 1–3 y repetir esta misma batería: el techo del generador con recuperación perfecta sigue en 8/12 conocidas + 3/4 nuevas.

## 9. Limitaciones

- Una sola generación por pregunta (temperatura 0) y pocas preguntas: las diferencias de ±1 pregunta no son estadísticamente concluyentes.
- No se verificó si GR-1 distingue `COUNT(*)` de `COUNT(DISTINCT)` en los datos. La comprobación estructural `count_distinct` cubre ese riesgo.
- EV-5 y MB-2 (5.2.1) no se ejecutaron por haber sido rechazadas. Que serían correctas se deduce del análisis del SQL, no de su ejecución.
- La revisión semántica es manual (sección `manual_review` del JSON) y no altera las métricas automáticas.

## 10. Archivos

**Nuevos:**
- `knowledge/glossary.json`, `knowledge/granularity.json`, `src/semantic_knowledge.py`
- `scripts/evaluate_generator_refinement.py`, `tests/test_generator_refinement.py`, `results/run_paso521.cmd`
- `results/ideal_context_rescored.json`, `results/mb2_diagnosis.json`, `results/generator_refinement_references.json`, `results/generator_refinement_evaluation.json`, `results/paso521_*.log`, este informe

**Modificados:**
- `src/agent_generator_langchain.py`: prompt multibase 5.2.1, conocimiento complementario y `prompt_metadata`; el prompt histórico no cambia.
- `src/db.py`: número y categoría de error de SQL Server.
- `scripts/evaluate_ideal_context.py`: literales `N'...'`, alternativas de literal, `count_distinct` con listas y `EXISTS`, y registro del número de error.

**Sin cambios:** explorador 4.4, catálogo, grafo, embeddings, validador, bases de datos y referencias originales.
