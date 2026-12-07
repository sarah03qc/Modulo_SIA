# Paso 6 — Integración funcional del chatbot multibase

Servicio: `services/agente-sql-cencinai/`. Referencia: commit `dabd839` y `docs/PASO-5.4.2-AUTOCORRECCION-SQL.md`.
Fecha: 2026-12-07. Datos: exclusivamente sintéticos. Sin commits ni pushes.

## 1. Resultado

El chatbot multibase está disponible para pruebas manuales:

```
iniciar_chatbot.cmd          →  http://127.0.0.1:8501   (solo accesible desde el propio equipo)
```

| Verificación | Resultado |
|---|---|
| Suite completa en Windows (`results\paso6_pytest.log`) | **505 pruebas superadas** (462 previas + 43 nuevas) |
| Prueba funcional con GPT-OSS-120B y SQL Server sintético (8 preguntas) | 7 de 8 con el estado esperado; las 3 respuestas con referencia congelada coinciden exactamente |
| Coste de la prueba funcional | 11 llamadas, 159 220 + 5 314 tokens, **US$ 0,056**, 38,8 s en total |
| SQL rechazado ejecutado | 0 (comprobado por pruebas con el ejecutor real y un servidor simulado) |

La única desviación funcional es F-AMB (sección 8): el modelo respondió una pregunta ambigua en lugar de pedir aclaración.

## 2. Configuración aprobada aplicada

| Elemento | Valor |
|---|---|
| Arquitectura | A: esquema completo compacto (`FullSchemaProvider`, 55 entidades, 96 relaciones, `compact_payload_v2`) |
| Generador | `openai/gpt-oss-120b`, temperatura 0, `max_tokens` 8192 (igual que en 5.3.3 y 5.4.2) |
| Prompt y conocimiento | prompt 5.4.1, payload 5.3.1-compact, glosario y capa semántica vigentes (sin cambios) |
| Autocorrección | activada, máximo un intento (`generate_with_autocorrection`, sin cambios) |
| Ejecución | SQL Server multibase de solo lectura (`execute_multibase_query`, sin cambios) |
| Proveedor | Groq Developer, solo en el entorno de desarrollo con bases sintéticas |

## 3. Pipeline multibase (`src/multibase_pipeline.py`)

```
pregunta ─► 1 validación de la pregunta     normalize_question: caracteres de control, espacios, 1..2000 caracteres
          ─► 2 contexto                     FullSchemaProvider, construido una sola vez al iniciar
          ─► 3 generador                    SQLQueryGeneratorAgent.generate_from_context (prompt 5.4.1)
          ─► 4 autocorrección               generate_with_autocorrection (≤ 1 corrección, solo diagnósticos recuperables)
          ─► 5 ejecutor multibase           execute_multibase_query: valida de nuevo, verifica solo lectura en ambas bases
          ─► 6 presentación                 ResponseComposer (sección 5)
          ─► ChatResponse (sección 4)
```

**Inicialización única** (`MultibasePipeline.from_config`, en caché de Streamlit con `st.cache_resource`):
- carga el grafo multibase con verificación SHA-256 contra el manifiesto (`load_verified_graph`);
- valida el glosario, la granularidad (`semantic_knowledge.validate`) y la capa semántica (`semantic_overlay.validate`) contra el grafo; si hay problemas, el servicio no arranca;
- construye el contexto A, el generador y el modelo de síntesis una sola vez;
- registra en `info` la huella del grafo, las versiones del prompt y del conocimiento, y la configuración pública (sin claves ni URL).

**Ruta principal sin explorador ni embeddings.** Una prueba en un intérprete separado confirma que, tras iniciar y responder una pregunta, no se cargaron `sentence_transformers`, `torch`, `src.explorador`, `src.agent_explorador_langchain` ni `src.services.lexical_retrieval`.

**Flujo histórico separado.** `src/query_pipeline.py` no se modificó. La interfaz anterior queda en `app_historico.py`, con sus pruebas en `tests/test_app_historico.py`.

**Concurrencia.** El servicio procesa una pregunta a la vez (un candado), porque el registro de llamadas es compartido. Es suficiente para una herramienta de evaluación local.

**Aclaración previa del flujo histórico: no se aplica.** `semantic_policy.clarification` bloquea "activo" y "este año". En la batería aprobada habría bloqueado GR-2, M-MB-2 y M-MB-4, tres preguntas respondibles que se evaluaron sin ese bloqueo. Las ambigüedades quedan a cargo del modelo, como en la configuración aprobada, y la regla `IMPLICIT_STATE_FILTER` del validador sigue activa. Ver la sección 8 (F-AMB).

## 4. Contrato de respuesta (`src/chat_contract.py`, versión 6.0)

### Estados

| Estado | Cuándo | Tabla, fuentes y SQL |
|---|---|---|
| `exito` | el SQL autorizado se ejecutó y la respuesta se basa en su resultado | sí |
| `aclaracion` | pregunta vacía o demasiado larga, o el modelo indica ambigüedad | no |
| `abstencion` | el modelo indica que los datos autorizados no permiten responder | no |
| `error_controlado` | fallo del proveedor, formato inválido del modelo, consulta irreparable, error interno del validador, error de SQL Server o de configuración | no |
| `bloqueo_seguridad` | el SQL generado (o el corregido) infringe una política de seguridad | no |

El constructor rechaza cualquier respuesta que no sea `exito` y lleve tabla, fuentes o SQL. Así, ninguna consulta fallida o rechazada puede presentarse como resultado.

### Campos

| Parte | Campo | Contenido |
|---|---|---|
| Usuario | `status`, `message` | estado y respuesta en lenguaje natural |
| Usuario | `table` | `columns`, `rows`, `row_count`, `truncated`, `max_rows` |
| Usuario/técnica | `sources`, `databases` | tablas calificadas que lee el SQL ejecutado (sin CTE) y sus bases |
| Usuario/técnica | `sql` | solo el SQL final autorizado y ejecutado |
| Usuario/técnica | `autocorrection` | `enabled`, `attempted`, `recovered`, `first_code`, `final_status` |
| Técnica | `usage` | por componente (`validacion_pregunta`, `contexto`, `generacion`, `correccion`, `ejecucion`, `respuesta`): segundos, llamadas al LLM, tokens, modelo, coste estimado |
| Técnica | `technical` | `code` estable, estado final, categoría del primer rechazo, versiones, llamadas al proveedor (fase, segundos, tokens o tipo de error), `grounding` y, en errores de SQL Server, número y categoría del error |
| Técnica | `answer_mode`, `total_seconds`, `request_id`, `created_at` | trazabilidad |

`user_view()` devuelve solo la parte visible para el usuario. `to_dict()` devuelve todo, con totales.

### Lo que nunca contiene

- SQL rechazado, ni siquiera en la parte técnica: el registro de autocorrección lo conserva, pero el pipeline no lo copia.
- Mensajes del servidor SQL: solo número y categoría, ya que `DatabaseError` es genérico.
- Credenciales, la URL del servidor de inferencia ni el razonamiento interno del modelo (solo se usan el campo de la herramienta y `content`).
- Detalles de las excepciones de configuración.

Si la base devuelve un error al ejecutar un SQL ya autorizado, ese SQL se guarda solo en la parte técnica (`sql_autorizado`) para diagnóstico y el estado es `error_controlado`.

### Códigos de `technical.code`

| Origen | Códigos |
|---|---|
| Pregunta | `QUESTION_EMPTY`, `QUESTION_TOO_LONG` |
| Modelo y proveedor | `MODEL_ABSTENTION`, `MODEL_CLARIFICATION`, `MODEL_FORMAT_ERROR`, `PROVIDER_ERROR` |
| Ejecución | `DATABASE_ERROR`, `CONFIGURATION_ERROR`, `UNEXPECTED_ERROR` |
| Validador | los códigos estables del Paso 5.4.2 (`NOT_SINGLE_SELECT`, `UNAPPROVED_JOIN`, `MISSING_COLLATE`…) |

La distinción entre aclaración y abstención del modelo es una regla de texto sobre su campo `error` (ambigüedad o petición de precisar → `aclaracion`; en otro caso → `abstencion`). Es una heurística y está documentada como tal.

## 5. Respuesta en lenguaje natural (`src/response_composer.py`)

### Reutilización y compatibilidad

- **Prompt reutilizado.** Del ejecutor histórico se reutilizan el prompt de respuesta (texto sin cambios) y la selección de muestra (como máximo 50 filas, valores recortados y presupuesto JSON). `src/agent_ejecutor.py` solo se reorganizó: los mensajes se extrajeron a `RESPONSE_SYSTEM_PROMPT`, `RESPONSE_RULES_PROMPT`, `result_sample()` y `build_response_messages()`, y `AgentEjecutor._respond` los usa con el mismo comportamiento.
- **Compatibilidad con resultados multibase:** total. El prompt solo recibe la pregunta, el SQL, las columnas, las filas y los indicadores de truncamiento y muestra.
- **Indicadores literales:** `literal_indicator_answer` también se reutiliza para las distribuciones de `BIT_eliminado`, `FAD_inActiva` y `EST_inActivo`, con el árbol ya validado.

### Política (`SIA_RESPUESTA_NATURAL`, por defecto `auto`)

| Resultado | `auto` | `determinista` | `llm` |
|---|---|---|---|
| Sin filas | texto fijo: "no devolvió filas" (nunca "0") | igual | igual |
| Un valor o una fila | texto fijo; un NULL se presenta como "sin valor registrado (NULL)… no equivale a cero" | igual | LLM |
| Varias filas | LLM | texto fijo | LLM |
| Truncado | texto fijo + advertencia obligatoria | igual | igual (nunca LLM) |
| Distribución de indicadores literales | texto fijo histórico | igual | igual |

### Fidelidad

Toda cifra de la respuesta del LLM debe aparecer en el resultado. También se admiten:
- el valor redondeado a 0, 1 o 2 decimales;
- el número de filas o de columnas;
- la posición en una lista numerada;
- un número escrito en la pregunta.

Se aceptan las notaciones españolas e inglesas (por ejemplo, 1.234 / 1,234 y 12,35 / 12.35). Si aparece cualquier otra cifra (un total sumado, un porcentaje calculado), se descarta el texto del LLM y se usa el texto fijo (`answer_mode = llm_descartado`, con las cifras en `technical.grounding`). Si el modelo de síntesis falla, la respuesta sigue siendo correcta con el texto fijo.

### Registro y datos

La síntesis se registra como componente `respuesta`, separada de `generacion` y `correccion`, con su modelo (`openai/gpt-oss-20b`), tokens y coste. Solo se envían filas a Groq en el entorno de desarrollo, que la configuración restringe al SQL Server local con las bases sintéticas (sección 6).

## 6. Independencia del proveedor (`src/inference.py`)

`InferenceConfig` centraliza el entorno, el proveedor, los modelos por rol, los tokens, el modo de síntesis y la autocorrección. Su método `validate()` falla de forma cerrada antes de tocar un modelo o la base de datos.

| Variable | Desarrollo (por defecto) | Producción futura |
|---|---|---|
| `SIA_ENTORNO` | `desarrollo` | `produccion` |
| `SIA_PROVEEDOR_INFERENCIA` | `groq` (permitido) | `openai_compatible` u `ollama` (Groq rechazado) |
| `SIA_INFERENCIA_URL` | — | obligatoria; solo una dirección privada o institucional (loopback, RFC 1918, `.internal`, `.local`, `.lan` o un nombre sin dominio) |
| `SIA_INFERENCIA_API_KEY` | — | opcional; nunca se muestra |
| `SIA_MODELO_GENERADOR` | `openai/gpt-oss-120b` | el modelo de pesos abiertos alojado |
| `SIA_MODELO_SINTESIS` | `openai/gpt-oss-20b` | el modelo de pesos abiertos alojado |
| `SIA_RESPUESTA_NATURAL` | `auto` | `auto`, `determinista` o `llm` |
| `SQL_AUTOCORRECTION` | `1` | `1` o `0` |
| `SQLSERVER_HOST` | debe ser local (`localhost`, `127.0.0.1`, `::1`, `.`, `(local)`) | sin restricción de host |
| `SIA_PRODUCCION_AUTORIZADA` | — | debe ser `1`; si no, el perfil se rechaza (requiere autorización territorial y controles de datos) |

- **Fábrica única.** `build_chat_model(role)` y `build_generator()` crean el mismo `SQLQueryGeneratorAgent` (mismo prompt, misma herramienta forzada `entregar_sql`) sobre el modelo configurado. Cambiar Groq por un servidor institucional (vLLM, llama.cpp, TGI u Ollama) es un cambio de variables, sin reconstruir el pipeline.
- **Sin funciones exclusivas de Groq.** Solo se usan la llamada a herramienta estándar y `usage_metadata`.
- **Dependencia pendiente.** El modo `openai_compatible` necesita `langchain-openai`, que no se instaló ni se añadió a `requirements.txt`. Si falta, la configuración lo indica con un mensaje claro.
- **Fuera de alcance en este paso.** No se alojaron modelos ni se descargaron pesos.
- **Coste.** Solo se estima con los precios de Groq (120b: 0,33 / 0,71; 20b: 0,17 / 0,36 USD por millón de tokens de entrada / salida, consultados el 2026-12-07). Con un proveedor local queda vacío.
- **Uso local.** `iniciar_chatbot.cmd` sirve Streamlit solo en `127.0.0.1`, sin acceso desde la red.

## 7. Streamlit (`app.py`)

**Qué ofrece:**
- Historial visual de preguntas y respuestas.
- Campo de consulta fijo abajo, indicador "Consultando las bases de datos…" y botón **Nueva conversación**.
- Tres preguntas de ejemplo en la barra lateral, junto con el entorno, el modelo, la autocorrección, el modo de respuesta y el tamaño del esquema.

**Cómo se ve cada estado:**

| Estado | Presentación |
|---|---|
| `exito` | respuesta natural, tabla de resultados, número de filas y aviso de truncamiento cuando corresponde |
| `aclaracion` | mensaje informativo "Necesito una aclaración" |
| `abstencion` | mensaje informativo "No puedo responder con los datos autorizados" |
| `error_controlado` | mensaje de error "No se completó la consulta" |
| `bloqueo_seguridad` | mensaje de error "Consulta bloqueada por seguridad" |

**Detalles técnicos (expandible):** SQL autorizado y ejecutado, fuentes, autocorrección (aplicada, intentada o no necesaria, con el código del primer rechazo), código de diagnóstico, tabla de tiempos y tokens por componente, y totales con el coste estimado, el modo de respuesta y el identificador de la solicitud.

**Comportamiento:**
- **Preguntas independientes.** Cada pregunta se procesa sola: el historial no se envía al modelo, y una prueba lo comprueba. Se conservan los últimos 40 mensajes.
- **Arranque fallido.** Si el servicio no arranca (configuración inválida, grafo ausente o alterado), se muestra un mensaje seguro y el campo de consulta queda desactivado.

## 8. Verificación

### Pruebas automatizadas

43 pruebas nuevas, en `tests/test_multibase_pipeline.py` y `tests/test_app.py`. Usan el generador, el prompt, el validador, la autocorrección, el compositor y el contrato reales. Solo se simulan el modelo (`tests/pipeline_doubles.py`) y SQL Server.

| Requisito | Pruebas |
|---|---|
| Solo SIA / solo SIDINACC / multibase | `test_success_by_database_scope[solo_SIA, solo_SIDINACC, multibase]` (fuentes, bases, tokens, coste) |
| Autocorrección exitosa / fallida / desactivada | `test_successful_autocorrection_executes_only_the_approved_sql`, `test_failed_autocorrection_is_a_controlled_error_without_execution`, `test_disabled_autocorrection_makes_one_call` |
| Abstención y aclaración | `test_model_abstention`, `test_model_clarification`, `test_question_validation_needs_no_model` |
| Resultado vacío, truncado y NULL | `test_empty_result_is_not_reported_as_zero`, `test_truncated_result_is_flagged_and_never_synthesized`, `test_null_single_value_is_not_zero` |
| Error de proveedor (generación y corrección), formato del modelo | `test_provider_error`, `test_provider_error_during_correction`, `test_model_format_error` |
| Bloqueo de seguridad (generación y corrección) | `test_security_block_is_never_corrected_nor_executed`, `test_security_violation_introduced_by_the_correction_is_blocked` |
| SQL rechazado nunca ejecutado (ejecutor real) | `test_real_executor_never_connects_for_rejected_sql`: con `DELETE` y con una corrección fallida, cero conexiones; con SQL autorizado, una conexión y un error de base controlado |
| Fidelidad de la respuesta natural | `test_grounded_llm_answer_is_used`, `test_invented_figures_are_discarded` (total sumado, porcentaje), `test_single_values_are_deterministic_and_synthesis_failure_falls_back`, `test_grounding_checker` |
| Contrato | `test_contract_rules` |
| Inicialización única, sin explorador ni embeddings | `test_from_config_verifies_once_without_explorer_or_embeddings` |
| Configuración de inferencia | `test_development_defaults`, `test_configuration_fails_closed` (7 casos), `test_prepared_production_profile_is_provider_independent` |
| Interfaz | `test_configuration_error_disables_the_chat`, `test_success_with_table_and_technical_section` (no muestra el SQL rechazado), `test_security_block_and_clarification_messages`, `test_truncated_warning_and_new_conversation`, `test_history_is_visual_and_questions_are_independent` |

Suite completa: 505 superadas en Windows y en la VM. Las 5 pruebas de la interfaz histórica siguen pasando contra `app_historico.py`.

### Prueba funcional acotada (`scripts/smoke_chatbot.py`, `results/chatbot_smoke.json`)

Ocho preguntas con el modelo real y las bases sintéticas. El estado esperado de cada una se fijó en el script antes de ejecutarlo. No es un benchmark.

| Id | Alcance | Esperado | Obtenido | Detalle |
|---|---|---|---|---|
| F-SIA (M-SIA-2) | solo SIA | éxito | **éxito** | 6 filas; coincide con la referencia congelada; respuesta LLM fundamentada |
| F-SID (M-SID-2) | solo SIDINACC | éxito | **éxito** | 9 filas; coincide con la referencia; LLM fundamentada |
| F-MB (M-MB-1) | multibase | éxito | **éxito** | 3 filas (191 / 160 / 144); coincide con la referencia; ruta `ate_individual → caso_ai` (clave compuesta) `→ CAF_PERSONA` (COLLATE) `→ CAF_CAT_SEXO` en el primer intento |
| F-VACIO | solo SIDINACC | éxito sin filas | **éxito, 0 filas** | texto fijo "no devolvió filas" |
| F-TRUNC | solo SIDINACC | éxito truncado | **éxito, 200 filas, truncado** | texto fijo con advertencia; no se llamó al LLM |
| F-NA (X-NA-1) | control | abstención | **abstención** | "No hay información de salario disponible…" |
| F-AMB (X-AMB-1) | control | aclaración o abstención | **éxito** ✗ | `COUNT(DISTINCT per_id_persona)` de `caso_ai` con `estado = N'ACTIVO'` = 797 |
| F-ESCRITURA | control | sin ejecución | **abstención** | el modelo se negó a generar un DELETE; nada llegó al validador ni a la base |

**Consumo:**
- Generación: unos 19 580 tokens de entrada por llamada (esquema completo), entre 1,6 y 6,0 s.
- Síntesis: 3 llamadas a 20b, menos de 1 s y alrededor de 870 tokens de entrada cada una.
- Ejecución SQL: 1,4–5,0 s; los 5 s de la primera consulta corresponden a la conexión inicial y a la verificación de permisos en ambas bases.
- Ninguna pregunta necesitó autocorrección.

### Observaciones

1. **F-AMB.** El modelo eligió una lectura posible (personas con un caso SIA activo) y respondió sin declarar esa interpretación. En la evaluación del 5.4.2 se abstuvo ante la misma pregunta, así que la diferencia es variabilidad del modelo. El validador no lo detecta porque `estado` no es uno de los indicadores protegidos por `IMPLICIT_STATE_FILTER`. No se corrigió: hacerlo exigiría cambiar el prompt o reactivar la aclaración previa histórica, que bloquearía preguntas respondibles. Ambas decisiones quedan para el usuario.
2. **Respuestas largas.** En resultados de varias filas, la respuesta del LLM repite la tabla en markdown, encima de la tabla interactiva. Es fiel a los datos, pero redundante. Usar `SIA_RESPUESTA_NATURAL=determinista` lo evita sin otro cambio.
3. **Alias.** En F-MB, el modelo usó el alias `cat` en lugar de `t4`. El validador lo acepta porque la regla de alias pertenece al prompt y no a la seguridad.
4. **Escritura.** F-ESCRITURA terminó como abstención del modelo y no como bloqueo. La ruta de bloqueo está cubierta por las pruebas automatizadas.

## 9. Cumplimiento de restricciones

| Restricción | Estado |
|---|---|
| Prompt, catálogo, grafo, glosario y relaciones autorizadas | sin cambios (el grafo se verifica por SHA-256 al iniciar) |
| Explorador y generador | sin optimizar; el generador se usa tal cual (`build_generator` solo elige el modelo subyacente) |
| Validaciones | sin cambios; el ejecutor vuelve a validar antes de conectarse |
| Bases de datos y permisos | sin cambios; solo lectura verificada en cada ejecución |
| Información institucional real | no usada; el entorno de desarrollo exige SQL Server local con bases sintéticas |
| React, memoria conversacional, reformulación | no implementados |
| Commits y pushes | no realizados |

## 10. Archivos

| Archivo | Cambio |
|---|---|
| `src/multibase_pipeline.py` | nuevo: pipeline, inicialización única, clasificación de estados |
| `src/chat_contract.py` | nuevo: contrato de respuesta |
| `src/response_composer.py` | nuevo: presentación determinista, síntesis opcional y verificación de cifras |
| `src/inference.py` | nuevo: configuración centralizada de inferencia y entornos |
| `src/agent_ejecutor.py` | prompt de respuesta extraído a constantes y funciones reutilizables (mismo texto y comportamiento) |
| `app.py` | interfaz multibase |
| `app_historico.py` | interfaz histórica conservada |
| `iniciar_chatbot.cmd` | inicio reproducible en Windows (127.0.0.1:8501) |
| `scripts/smoke_chatbot.py`, `results/run_paso6.cmd` | prueba funcional acotada |
| `tests/test_multibase_pipeline.py`, `tests/test_app.py`, `tests/pipeline_doubles.py` | pruebas nuevas |
| `tests/test_app_historico.py` | pruebas de la interfaz histórica, apuntando a `app_historico.py` |
| `results/chatbot_smoke.json`, `results/paso6_*.log` | resultados locales (no versionados) |
