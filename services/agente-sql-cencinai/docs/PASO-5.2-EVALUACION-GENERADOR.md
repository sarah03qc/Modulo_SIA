# Paso 5.2 — Evaluación del generador con contexto ideal

Referencia: commit `e7107fa` y `docs/PASO-5.1-GENERACION-VALIDACION-EJECUCION.md`.
Modelo y proveedor sin cambios: Groq, `openai/gpt-oss-120b`. Una única batería, una generación por pregunta, sin correcciones ni reintentos. Sin commits ni pushes. Explorador 4.4, catálogo, grafo, embeddings, bases de datos, validador y prompts sin modificar.

## 1. Resumen

| Métrica (12 preguntas, 0 errores de proveedor) | Resultado |
|---|---|
| SQL generado | 10/12 (2 rechazos del modelo) |
| Aprobado por el validador | 10/10 generados (sin falsos rechazos) |
| Ejecutado correctamente | 9/12 |
| Execution Accuracy (resultado = referencia) | 8/12 |
| Correcto tras revisión semántica | **8/12** — SIA 3/3, SIDINACC 2/3, multibase 3/6 |
| Tokens reales | 24 324 entrada + 5 384 salida = 29 708 |
| Latencia de generación | 19,6 s en total; máx. 2,08 s por llamada |
| Espera por cuota (aparte) | 285,0 s (5 esperas de 56–61 s) |

Con contexto ideal, el generador traduce bien las estructuras difíciles: claves compuestas, COLLATE y la cadena multibase de cuatro tablas. Los errores se concentran en el lenguaje cotidiano (2 rechazos), en la unidad de conteo (1) y en un alias que es palabra reservada de T-SQL (1).

## 2. Método

**Selección** (`scripts/retrieval_battery.py`, redacción exacta de la batería):
- SIA: SIA-1 (agregación por estado), SIA-4 (clave compuesta, filtro de año, ranking), SIA-5 (filtro de motivo y fecha, valor único).
- SIDINACC: SID-3 (CAF_MENOR con cuatro FK a CAF_PERSONA, menores distintos), SID-4 (agrupación por período con descripción), SID-5 (granularidad servicio × mes, personas distintas).
- Multibase: MB-1 (persona + COLLATE), MB-2 (establecimiento → oficina → región), MB-3 (establecimiento), y las tres preguntas cotidianas que fallaron en el explorador 4.4: EV-5, EV-7 (clave compuesta + COLLATE + edad) y EV-8 (cinco entidades).

**Definido antes de cualquier llamada** (en `QUESTIONS`, congelado con SHA-256; la etapa de generación se niega a correr si cambia):
- la intención semántica y la unidad de conteo;
- el resultado esperado;
- el contexto ideal: `MultibaseContext` con estrategia `ideal`, solo las entidades y relaciones necesarias (p. ej. en SID-3 solo la relación `CAF_MENOR.PER_idPersona`, no madre, padre ni encargado), columnas seleccionadas con rol y reglas de negocio;
- la consulta de referencia y las lecturas alternativas aceptadas (INNER/LEFT JOIN, agrupación por id + descripción, TOP WITH TIES, lista frente a distribución en EV-7);
- el modo de comparación;
- las comprobaciones estructurales: tablas, columnas de filtro, literales, GROUP BY, COUNT(DISTINCT), COLLATE y orden.

El generador recibe solo la pregunta y el contexto. Las pruebas y el registro (`prompt_contains_reference = false` en las 12 preguntas) verifican que no recibe la referencia, la intención ni los resultados.

**Etapas:**
1. Pruebas determinísticas: 330 passed en Windows (`results/paso52_pytest.log`), 22 de ellas nuevas en `tests/test_ideal_context_evaluation.py`.
2. Referencias en modo solo lectura (`results/ideal_context_references.json`): las 26 consultas (primarias y alternativas) se ejecutaron sin error, ninguna vacía ni truncada. El tope de filas se elevó a 1 000, el máximo que admite `src/db.limits`.
3. Generación única con Groq → validador multibase → ejecutor de solo lectura → comparación (`results/ideal_context_evaluation.json`, `results/paso52_generate.log`).

**Comparación de resultados:** no exige SQL idéntico. Cada columna de la referencia se asigna a una columna generada con los mismos valores, sin importar nombres ni orden de columnas. El orden de filas se ignora. En modo `bag` se conservan duplicados y NULL; el modo `set` (solo EV-8, una lista) compara filas distintas. Se admiten columnas adicionales, que se registran. Los resultados truncados no se comparan.

**Ritmo del proveedor:** ventana de 60 s por debajo del 90 % de 8 000 TPM, con una reserva de 1 500 tokens de salida. El tiempo de espera por cuota se registra aparte de la latencia de generación.

## 3. Resultados por pregunta

| Pregunta | Dominio | Gen. | Valid. | Ejec. | EA | Estructura | Revisión | Origen del error | Tokens (ent./sal.) | Espera s |
|---|---|---|---|---|---|---|---|---|---|---|
| SIA-1 | SIA | ✓ | ✓ | ✓ | ✓ | ✓ | correcto | — | 1 489 / 237 | 0 |
| SIA-4 | SIA | ✓ | ✓ | ✓ | ✓ | ✓ | correcto | — | 1 906 / 470 | 0 |
| SIA-5 | SIA | ✓ | ✓ | ✓ | ✓ | ✗* | correcto | — | 1 477 / 345 | 0 |
| SID-3 | SIDINACC | ✓ | ✓ | ✓ | ✗ | ✗ | incorrecto | interpretación semántica | 1 990 / 641 | 56,4 |
| SID-4 | SIDINACC | ✓ | ✓ | ✓ | ✓ | ✓ | correcto | — | 1 597 / 464 | 0 |
| SID-5 | SIDINACC | ✓ | ✓ | ✓ | ✓ | ✓ | correcto | — | 1 566 / 422 | 56,1 |
| MB-1 | Multibase | ✓ | ✓ | ✓ | ✓ | ✓ | correcto | — | 2 011 / 551 | 0 |
| MB-2 | Multibase | ✓ | ✓ | ✗ | ✗ | ✓ | incorrecto | generación SQL | 2 421 / 706 | 55,7 |
| MB-3 | Multibase | ✓ | ✓ | ✓ | ✓ | ✓ | correcto | — | 1 777 / 416 | 0 |
| EV-5 | Multibase | ✓ | ✓ | ✓ | ✓ | ✓ | correcto | — | 2 288 / 559 | 56,3 |
| EV-7 | Multibase | ✗ | — | — | ✗ | — | incorrecto | interpretación semántica | 2 677 / 308 | 0 |
| EV-8 | Multibase | ✗ | — | — | ✗ | — | incorrecto | interpretación semántica | 3 125 / 265 | 60,5 |

\* SIA-5: falso negativo del evaluador, no del SQL (§5).

**Conservación de propiedades en los 10 SQL generados:** todos usan nombres de tres partes y solo relaciones del contexto; no hay JOIN parciales, OR, productos cartesianos ni relaciones inventadas. Se copió el COLLATE en las 2 consultas multibase ejecutadas que lo requerían (MB-1, EV-5). Se conservó la clave compuesta en SIA-4. Se usó la relación correcta de CAF_MENOR (PER_idPersona) en SID-3. Los filtros se respetaron: año 2025 en SIA-4 y SIA-5, `TRASLADO` en SIA-5 y `ACTIVO` en EV-5. La cardinalidad falló solo en SID-3.

**Coincidencias que no son accidentales:** MB-1 usa `COUNT(*)` en lugar de `COUNT(DISTINCT caso_id)`. Es equivalente porque `caso_ai → CAF_PERSONA` es many_to_one y no multiplica filas. MB-1 y EV-5 usan INNER JOIN, una lectura aceptada de antemano.

## 4. Discrepancias: SQL generado frente a referencia

**SID-3: unidad de conteo.** El modelo cuenta registros en lugar de menores distintos.
```sql
-- generado                                   -- referencia
COUNT(*) AS total_menores                      COUNT(DISTINCT m.PER_idPersona) AS menores
... JOIN CAF_CAT_SEXO ...                      ... LEFT JOIN CAF_CAT_SEXO ...
```
`CAF_MENOR` se repite por período, así que el resultado da Hombre 3 frente a 2 en la referencia. El contexto describe la tabla como "registro de menores por período" y el prompt pide COUNT(DISTINCT) cuando un JOIN puede multiplicar filas. Pero aquí la repetición está en la tabla base, no la produce un JOIN, y el modelo no la tuvo en cuenta. Con datos tan pequeños (4 menores), el error podría haber pasado inadvertido; lo detectan a la vez la comprobación `count_distinct` y la Execution Accuracy.

**MB-2: alias reservado.** El SQL es lógicamente idéntico a la referencia (las mismas tres uniones y `COUNT(DISTINCT ca.caso_id)`) y el validador lo aprobó, pero SQL Server lo rechazó:
```sql
JOIN SIDINACC_LOCAL.dbo.CAF_CAT_OFICINA_LOCAL AS of ON of.CAT_idOficinaLocal = es.CAT_idOficinaLocal
```
`OF` es palabra reservada de T-SQL; usarla como alias sin corchetes produce un error de sintaxis. Es una causa inferida: el ejecutor devuelve un `DatabaseError` genérico que oculta el mensaje del servidor. SQLGlot analiza la consulta sin error, así que el validador no la detecta. Esto no es un problema de seguridad (la consulta no se ejecuta), pero sí de exactitud. Lo clasifico como generación SQL porque el defecto está en el texto producido; se manifestó en la ejecución.

**EV-7 y EV-8: rechazos con lenguaje cotidiano.** Con el contexto ideal completo, el modelo usó el campo `error`:
- EV-7: no encontró qué representa "seguimiento uno a uno", aunque el contexto solo contenía `ate_individual` ("registro de atención individual…") como entidad de atención.
- EV-8: no identificó a "los chicos enviados al equipo de apoyo" con `ref_referencia` ("referencia formal a Atención Interdisciplinaria").

En EV-5 sí interpretó "acompaña ahora el equipo de apoyo" como caso `ACTIVO`. El problema no es de recuperación, porque el contexto era el ideal. Es de interpretación: el catálogo no contiene sinónimos cotidianos ("equipo de apoyo" = Atención Interdisciplinaria, "uno a uno" = individual), y la regla del prompt de usar `error` cuando hay duda se aplica de forma desigual. No lo clasifico como contexto insuficiente: la información para resolverlo estaba en las descripciones; faltaba el puente léxico.

## 5. Diagnóstico de defectos (sin nuevo ciclo de cambios)

| Defecto | Componente | Efecto | Diagnóstico |
|---|---|---|---|
| Literales `N'...'` no reconocidos | `structural_checks` (evaluador) | Falso negativo en SIA-5 (`literal:TRASLADO`); `correct_automatic` 7/12 en lugar de 8/12 | SQLGlot representa `N'...'` como `exp.National`, no `exp.Literal`. Corregido en la revisión manual; el código del evaluador no se cambió en esta batería. |
| Alias que son palabras reservadas | Generador; el validador no lo detecta | Fallo de ejecución en MB-2 | Faltan una regla en el prompt (no usar palabras reservadas como alias) y, opcionalmente, una comprobación previa de alias contra la lista de palabras reservadas de T-SQL. |
| Mensaje de SQL Server oculto | `src/db` / ejecutor | No se puede confirmar la causa de MB-2 desde el registro | El error controlado no conserva el número ni el texto del error del servidor; convendría registrar el número de error (sin datos de conexión) para el diagnóstico. |
| Unidad de conteo en tablas historizadas | Generador | SID-3 | El prompt solo menciona la multiplicación por JOIN; no la repetición por período en la tabla base. |
| Rechazo ante vocabulario cotidiano | Generador / catálogo | EV-7, EV-8 | Falta un glosario de equivalencias de negocio en las reglas o descripciones. |

Validador: 0 falsos rechazos y 0 deficiencias de seguridad observadas (ninguna consulta insegura ni con relación inventada llegó a aprobarse; las 10 generadas eran legítimas). Proveedor: 0 errores, 0 respuestas 413/429. Las cinco esperas por cuota (unos 57 s cada una) vinieron de la reserva conservadora de salida.

**Tokens: estimación frente a valor real.** El cociente entre los tokens reales de entrada y la estimación `bytes/4` fue de 0,999 a 1,050, con mediana ≈ 1,025. Es más alto que la calibración del Paso 4.4 (máx. 1,014), probablemente porque estos prompts tienen más prosa en español. La salida (265–706 tokens) incluye el razonamiento del modelo.

## 6. Recomendaciones (para un ciclo posterior, no aplicadas)

1. Añadir al prompt del generador: (a) no usar palabras reservadas de T-SQL como alias y preferir alias de una o dos letras sin significado; (b) contar la unidad pedida con `COUNT(DISTINCT)` también cuando la tabla base esté historizada o repetida por período.
2. Incorporar un glosario de equivalencias de negocio ("equipo de apoyo" → Atención Interdisciplinaria; "uno a uno" → atención individual; "enviados" → referencia; "acompaña ahora" → caso ACTIVO) como reglas del contexto o descripciones del catálogo. Beneficiaría también al explorador, que falló las mismas preguntas en 4.4.
3. Hacer explícito en el prompt cuándo usar `error`: solo si falta una entidad o un dato, no por diferencias de vocabulario cuando una entidad del contexto corresponde razonablemente.
4. Registrar el número de error de SQL Server en el error controlado del ejecutor, sin datos de conexión.
5. Corregir `structural_checks` para tratar `exp.National` como literal antes de reutilizar el evaluador.
6. Antes de comparar arquitecturas (A, B, C), repetir esta batería con el mismo contexto ideal después de aplicar 1–3, para separar la mejora del generador de la de la recuperación. Este resultado (8/12) es el techo actual del generador con recuperación perfecta.

## 7. Limitaciones

- Doce preguntas y una sola generación por pregunta (temperatura 0): los porcentajes son indicativos, sin intervalos de confianza.
- Los datos sintéticos son pequeños en algunas tablas (4 menores, 4 evaluaciones, 3 servicios), lo que facilita coincidencias accidentales. Se mitigó con las comprobaciones estructurales y la revisión manual; en EV-8, por ejemplo, listar todos los servicios coincidiría con la referencia.
- La revisión semántica es manual (sección `manual_review` del JSON) y no modifica las métricas automáticas ni las definiciones.
- La causa de MB-2 es una inferencia con alta confianza, no confirmada con el mensaje del servidor.

## 8. Archivos

Nuevos: `scripts/evaluate_ideal_context.py`, `tests/test_ideal_context_evaluation.py`, `results/run_paso52.cmd`, `results/ideal_context_references.json`, `results/ideal_context_evaluation.json`, `results/paso52_pytest.log`, `results/paso52_references.log`, `results/paso52_generate.log`, este informe.
Sin cambios en `src/`.
