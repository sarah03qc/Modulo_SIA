# Paso 5.3.1 — Estabilización técnica y preparación del benchmarking

Referencia: commit `aef6109` y `docs/PASO-5.2.1-REFINAMIENTO-GENERADOR.md`.
Sin llamadas a LLM, commits ni pushes. Sin cambios en el explorador 4.4, el catálogo, el grafo, los embeddings, las bases de datos, los permisos ni las referencias congeladas. El modelo operativo sigue siendo el mismo.

## 1. Resumen

| Entregable | Resultado |
|---|---|
| Corrección del validador | `selected_sources` en lugar de `scope.sources`; 16 pruebas nuevas de regresión (7 válidas, 9 inválidas) |
| SQL histórico revalidado (sin Groq) | 5.2: sin cambios (8/12 EA). 5.2.1: EV-5 ahora se aprueba y es exacta → **12/16 EA** (conocidas 9/12, nuevas 3/4) |
| Generador estabilizado | Prompt `5.3.1`, contexto compacto `5.3.1-compact`, glosario `5.3.1-1`, granularidad `5.2.1-1` |
| Proveedores de contexto | A (esquema completo), B (BM25 + grafo, sin LLM), C (explorador 4.4), todos sobre `MultibaseContext` |
| Evaluador configurable | `scripts/evaluate_architectures.py` (`estimate`, y `run` con `--confirm-llm-calls`) |
| Pruebas | **382 passed** en Windows (`results/paso531_pytest.log`); 33 nuevas en `tests/test_benchmark_preparation.py` |
| Presupuesto | A no cabe en el plan gratuito; B y C caben por separado, pero juntas necesitan 2 días de cuota gratuita |

## 2. Corrección del validador

**Defecto.** `_Checker._sources` usaba `scope.sources`. En SQLGlot, ese conjunto incluye todas las CTE visibles en el ámbito (se usen o no) y conserva el nombre de una CTE además de su alias. La comprobación de conectividad veía entonces instancias "sueltas" y rechazaba como producto cartesiano:
- cualquier consulta con dos o más CTE;
- toda CTE referenciada mediante alias.

**Corrección.** Las instancias de cada bloque son ahora `scope.selected_sources`, es decir, las fuentes que el bloque lee realmente en FROM/JOIN. La resolución de columnas (incluidas las referencias correlacionadas) y la conectividad usan ese mismo conjunto. No se relajó ninguna restricción:
- Toda instancia referenciada debe seguir unida por relaciones aprobadas.
- Se siguen exigiendo COLLATE, claves compuestas completas, una sola sentencia SELECT y fuentes autorizadas.
- Se sigue rechazando el linaje no verificable: `SELECT *` en CTE y columnas calculadas usadas como clave de unión.

**Pruebas de regresión** (`tests/test_benchmark_preparation.py`):
- Se aceptan:
  - dos CTE unidas por relación aprobada con COLLATE;
  - una CTE con alias;
  - una CTE construida sobre otra;
  - una CTE no usada;
  - una tabla derivada unida;
  - una clave compuesta a través de una CTE;
  - un EXISTS correlacionado sobre una CTE.
- Se rechazan, por el motivo esperado:
  - dos CTE con CROSS JOIN;
  - una CTE con alias más una tabla separadas por coma;
  - una tabla derivada sin unir;
  - una relación no aprobada (`region_id`);
  - una unión sin COLLATE;
  - una clave compuesta parcial;
  - linaje de `SELECT *`;
  - una clave calculada;
  - un DELETE tras WITH.

Además, una prueba verifica que ningún SQL histórico antes aprobado pasa a rechazarse.

## 3. Revalidación del SQL histórico (sin Groq)

`scripts/revalidate_history.py` → `results/history_revalidation.json`. Se revalidaron todos los SQL de 5.2 y 5.2.1 con los mismos contextos ideales. Solo se ejecutaron, en modo de solo lectura, los aprobados, y se compararon con las referencias congeladas.

| | Original | Con validador corregido |
|---|---|---|
| 5.2: generadas / validadas / ejecutadas / EA | 10 / 10 / 9 / 8 | 10 / 10 / 9 / 8 (sin cambios) |
| 5.2.1: generadas / validadas / ejecutadas / EA | 15 / 11 / 11 / 11 | 15 / **12 / 12 / 12** |

Casos foco (5.2.1):

| Pregunta | Validador corregido | Ejecución | Resultado |
|---|---|---|---|
| EV-5 | **aprobada** (antes: falso "producto cartesiano") | ✓ | **coincide con la referencia** |
| MB-2 | rechazada: "La columna REG_nombre no existe en la subconsulta t4" (`SELECT *`) | — | rechazo conservador correcto |
| EV-7 | rechazada: clave compuesta parcial | — | rechazo correcto |
| EV-8 | rechazada: "SER_descripcion no existe en la subconsulta t5" (`SELECT *`) | — | rechazo correcto; además, filtro no pedido |

El MB-2 de 5.2 sigue aprobado por el validador y vuelve a fallar en SQL Server con el **error 156**, que ahora queda registrado localmente. Las 22 ejecuciones restantes reproducen exactamente sus resultados previos. Con el validador corregido, la evaluación 5.2.1 queda en **9/12 conocidas y 3/4 nuevas**.

## 4. Generador estabilizado

**Prompt `5.3.1`** (ajustes generales, sin excepciones por pregunta):
- **Alias:** la convención `t1, t2…` se aplica a tablas en FROM/JOIN y no obliga a crear CTE.
- **WITH:** se prefieren las consultas directas; WITH solo cuando aporta una necesidad funcional, nunca para envolver una tabla.
- **Columnas:** `SELECT *` y `alias.*` están prohibidos, también dentro de WITH o subconsultas.
- **Claves:** se copian completas las claves compuestas y el COLLATE.
- **Edad:** se calcula en años cumplidos con la fórmula `DATEDIFF … - CASE WHEN DATEADD … > GETDATE() …`.
- **Filtros:** solo los que pide la pregunta o exige una regla de negocio; nunca estados, fechas, indicadores de eliminación ni restricciones demográficas no solicitados.
- **Lenguaje coloquial:** "chicos", "niños", "familias atendidas" designan a las personas del conjunto preguntado y no restringen por edad. Una restricción demográfica solo se aplica si la pregunta la expresa.
- **Granularidad y abstención:** se mantienen las reglas de 5.2.1, en forma más compacta.

**Conocimiento complementario:**
- Glosario `5.3.1-1`:
  - 21 conceptos con `identifiers`. Un concepto se activa si su entidad está en el contexto o si alguna entidad contiene una de sus columnas identificadoras (por ejemplo, `per_id_persona` activa *persona* aunque `CAF_PERSONA` no esté).
  - Los conceptos alcanzados solo por identificador se envían en forma corta (concepto y equivalencias), sin lecturas dependientes del contexto.
  - Se reescribieron tres entradas: *persona* (uso coloquial frente a restricción demográfica; no asumir que una persona con caso es menor de edad), *edad* (años cumplidos) y *referencia* ("enviado" o "referido" incluyen cualquier estado).
  - Las reglas de uso ya no se repiten en el prompt.
- Granularidad `5.2.1-1`, sin cambios.
- Validación contra el grafo: sin problemas.

**Serialización compacta (`compact_payload_v2`, `5.3.1-compact`).** Es la misma para las tres arquitecturas. Conserva todas las entidades, columnas y relaciones y todas las descripciones informativas. Lo que cambia:
- la intercalación por defecto de cada base se declara una vez;
- se omiten 180 descripciones generadas ("x registrado para tabla", "Componente de clave primaria");
- las 66 descripciones de FK se abrevian (`ref tabla.columna`);
- los JOIN usan nombres cortos de tabla (únicos en ambas bases), sin campos `from`/`to` redundantes;
- `kind` solo aparece cuando la relación no es FK física.

Esquema completo: 92 832 → 58 868 bytes (−37 %).

Versiones registradas por `prompt_metadata()`: prompt `5.3.1`, payload `5.3.1-compact`, glosario `5.3.1-1`, granularidad `5.2.1-1`, SHA-256 del conocimiento `7fe98ca7…1d10`.

## 5. Proveedores de contexto (`src/context_providers.py`)

| | Fuente | LLM en recuperación | Detalle |
|---|---|---|---|
| **A** `FullSchemaProvider` | Las 55 entidades y 96 relaciones elegibles | No | Sin recortes. Solicitud al generador ≈ 19 500 tokens (máx. 20 488 estimados) |
| **B** `DeterministicRetrievalProvider` | `search_tables` operativo (BM25), 6 candidatas, y `prepare_multibase_context` (relaciones directas verificadas y caminos más cortos con sus intermedias) | No | Determinista (misma pregunta, mismo contexto). No inventa roles de columna. 6–11 entidades por pregunta |
| **C** `ExplorerProvider` | `AgentExplorerLC.retrieve` sin cambios, y `context_from_explorer_result` | Sí (1–2 llamadas) | Las aclaraciones y los rechazos del explorador se registran como abstenciones de recuperación; los errores del proveedor, aparte |

Las tres devuelven `ProviderResult(status, context, retrieval)` con llamadas, tokens, latencia, espera por cuota y errores, y comparten el mismo generador, validador, ejecutor, modelo y versión de conocimiento.

**Cobertura de B frente al contexto ideal** (comprobación local):
- Las entidades necesarias están completas en 12 de 16 preguntas.
- Faltan:
  - en MB-2, oficina local y región;
  - en EV-5, `CAF_CAT_SEXO`;
  - en EV-8, la ruta de servicios;
  - en EV-10, `caso_ai`.

Es información previa, no una medición de exactitud.

## 6. Evaluador (`scripts/evaluate_architectures.py`)

**Argumentos:** `estimate | run`, `--architectures A B C`, `--questions … | all`, `--model`, `--explorer-model`, `--output`. `run` exige `--confirm-llm-calls`, lo que evita llamadas accidentales.

**Funcionamiento:**
- Reutiliza las referencias congeladas de 5.2 (12) y 5.2.1 (4) y verifica sus hashes.
- Las referencias que dependen de la fecha (`GETDATE`, solo EV-7) se reejecutan en modo de solo lectura en el momento de la evaluación; se informan ambas comparaciones.
- Hace una generación por pregunta, sin autocorrección.
- No envía solicitudes estimadas por encima de 7 600 tokens (95 % del TPM); las clasifica como `limite_de_cuota`.

**Registra por arquitectura:**
- Execution Accuracy.
- Exactitud automática (EA más comprobaciones estructurales), con un campo para la revisión semántica manual.
- Cobertura de recuperación frente al contexto ideal.
- Errores por origen: proveedor, límite de cuota, recuperación, abstención de recuperación o de generación, generación, validación, ejecución, interpretación semántica.
- Llamadas al LLM, tokens y latencia por componente.
- Espera por cuota y tamaño del contexto.

Los errores del proveedor se registran aparte. El ritmo de solicitudes es común a explorador y generador.

**Verificación con modelos simulados** (en las pruebas):
- generación correcta con EA y cobertura completa;
- bloqueo de A por cuota sin envío;
- error de proveedor 503;
- abstención del generador;
- rechazo del validador;
- aclaración del explorador;
- resumen con todos los componentes;
- confirmación obligatoria para `run`.

## 7. Presupuesto estimado del benchmark (16 preguntas, sin LLM)

`results/architecture_budget_estimate.json`. Estimación: ⌈bytes/4⌉ × 1,05 (razón real/estimada máxima observada en 5.2/5.2.1), más 550 tokens de salida por generación (media observada de unos 530).

| | Tokens por solicitud al generador (media / máx.) | Tokens totales | Llamadas al LLM | Bloqueadas en plan gratuito | Minutos mínimos a 8K TPM |
|---|---|---|---|---|---|
| A | 19 499 / 20 488 | 336 380 | 16 | **16/16** | 46,7 |
| B | 5 941 / 7 988 | 108 612 | 16 | 1 (GR-1) | 15,1 |
| C | 3 402 / 5 054 (*) | 161 152 | ≈35 | 0 | 22,4 |

(*) En C, el tamaño del generador usa el contexto ideal como cota inferior. La recuperación usa la media real del explorador en 4.4 (5 950 tokens y 1,2 llamadas por pregunta; máximo 12 779 y 2 llamadas).

**Compatibilidad con Groq** (`openai/gpt-oss-120b`, plan gratuito: 8 000 TPM, 200 000 TPD, 30 RPM, 1 000 RPD):
- **A:** cada solicitud supera los 8 000 tokens, así que el proveedor respondería HTTP 413. Además, el total supera el TPD. Cabe en la ventana de 131 072 tokens y en el TPM del plan Developer (250 000), por lo que queda como estrategia experimental. No se recortaron entidades.
- **B:** cabe, salvo GR-1. Su contexto de 11 entidades queda en el límite (≈7 988 estimados), y el evaluador lo registrará como límite de cuota.
- **C:** cabe.
- **B y C juntas:** unos 270 000 tokens, por encima de los 200 000 diarios. En el plan gratuito, el benchmark B + C requiere **2 días** (una arquitectura por día) o el plan Developer. RPM y RPD no son restrictivos.

## 8. Referencias experimentales semánticamente discutibles (documentadas, sin modificar)

- **EV-7:** depende de la fecha de ejecución ("este año", edad actual). Los resultados congelados del 5.2 cambian con el tiempo, por eso el evaluador reejecuta la referencia congelada. En enero de 2027, "este año" puede no tener atenciones y la pregunta quedaría vacía.
- **EV-5** ("cuántos son hombres y cuántas mujeres"): la referencia incluye todas las categorías registradas (también Intersex). Es una lectura defendible, pero no la única.
- **EV-7, EV-10, EV-8** ("chicos", "niños"): las referencias no restringen por edad, coherente con el uso coloquial. Si se quisiera "menores de edad" en sentido estricto, la referencia sería otra.
- **SIA-5** ("en lo que va de 2025"): la referencia usa el año 2025 completo, porque el año ya transcurrió.
- **GR-1:** no se verificó que `COUNT(*)` y `COUNT(DISTINCT)` difieran en los datos sintéticos; la comprobación estructural cubre el riesgo.

## 9. Limitaciones

- No se ejecutó ninguna generación con el prompt 5.3.1: su efecto (prohibición de `SELECT *`, edad, filtros) se medirá en el benchmark.
- La serialización compacta cambia la entrada del generador respecto de 5.2/5.2.1. Es idéntica para las tres arquitecturas, pero los resultados no son directamente comparables con los históricos.
- B es sensible al número de candidatas: con 6, algunos contextos rozan el límite por solicitud.
- Las estimaciones de C son aproximadas (historial de 4.4 y contexto ideal como cota inferior).

## 10. Archivos

**Nuevos:**
- `src/context_providers.py`
- `scripts/evaluate_architectures.py`, `scripts/revalidate_history.py`
- `tests/test_benchmark_preparation.py`, `results/run_paso531.cmd`
- `results/history_revalidation.json`, `results/architecture_budget_estimate.json`, `results/paso531_*.log`
- este informe

**Modificados:**
- `src/services/multibase_validation.py`: `selected_sources`.
- `src/multibase_context.py`: `compact_payload_v2`, `PAYLOAD_VERSION`. `compact_payload` histórico intacto.
- `src/agent_generator_langchain.py`: prompt `5.3.1` y metadatos.
- `src/semantic_knowledge.py`: selección por identificadores y reglas de uso fuera del render.
- `knowledge/glossary.json`: `5.3.1-1`.
- `scripts/revalidate_history.py`.
- `tests/test_generator_refinement.py` y `tests/test_multibase_sql.py`: dos aserciones adaptadas a la versión vigente del prompt y a los JOIN con nombres cortos.

**Sin cambios:** explorador 4.4, catálogo, grafo, embeddings, bases de datos, permisos y referencias congeladas.
