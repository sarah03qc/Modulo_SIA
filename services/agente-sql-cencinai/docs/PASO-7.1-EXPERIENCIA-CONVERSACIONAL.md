# Paso 7.1 — Mejoras de experiencia conversacional

Servicio: `services/agente-sql-cencinai/`. Fecha: 2026-12-07. Datos exclusivamente sintéticos. Sin commits ni pushes.
Evidencia: `results/conversation_diagnosis.json` (11 preguntas con GPT-OSS-120B y 7 consultas diagnósticas fijas de solo lectura; 18 llamadas al LLM, US$ 0,077).

## 1. Resumen

| Tema | Estado |
|---|---|
| Naturalidad de las respuestas | **Implementado.** Redacción por el modelo de síntesis para todo resultado con filas (escalares incluidos), con controles de fidelidad y de estilo; texto determinista contextual como respaldo |
| Presentación de resultados | **Implementado.** Sin tabla para un único valor, "1 fila", un solo aviso de truncamiento, encabezados en español, estados legibles |
| Identificadores → descripciones | **Implementado** para relaciones ya habilitadas. **Pendiente de aprobación:** relaciones `caso_ai.oficina_local_id` / `region_id` con sus catálogos (sección 4.3) |
| Catálogo `CAF_SERVICIO` | **Diagnóstico y propuesta.** No existe en el repositorio un catálogo institucional confirmado (sección 5) |
| Ambigüedades y consultas amplias | **Diagnóstico y propuesta.** Una respuesta incorrecta confirmada (familias trasladadas: 5 frente a 379); propuestas generales sin tocar todavía el prompt del generador (sección 6) |
| Pruebas | 573 superadas en la VM (68 nuevas o actualizadas desde el Paso 6). La corrida de Windows (563) es anterior a los ajustes posteriores al diagnóstico; ver sección 8 |

## 2. Naturalidad de las respuestas

### 2.1 Decisión: síntesis con modelo y respaldo determinista contextual

Frases como "Durante 2025 se registraron 391 referencias a Atención Interdisciplinaria" dependen del sentido de la pregunta. Una plantilla no puede reconstruirlo sin reglas por pregunta. Por eso, en modo `auto`, el modelo de síntesis (`openai/gpt-oss-20b`) redacta ahora **toda respuesta con filas que no esté truncada**, incluidos los escalares.

- **Coste:** por respuesta, alrededor de 0,5–1 s y 900–1 500 tokens de entrada (unos US$ 0,0003).
- **Fallback determinista:** siempre existe un texto fijo que depende del contexto, no del modelo. Se usa para:
  - resultados vacíos y truncados;
  - distribuciones de indicadores literales;
  - el modo `determinista`;
  - fallos del proveedor;
  - todo texto del modelo que no supere los controles.

| Caso | Antes (Paso 6) | Ahora: texto determinista |
|---|---|---|
| Un valor | "Resultado (total referencias): **391**." | "Según los registros consultados, el total de referencias es **391**." |
| Valor nulo | "…sin valor registrado (NULL)…" | "No hay un valor registrado para «…»: el resultado es nulo, lo que no equivale a cero." |
| Varias filas | "La consulta devolvió 9 filas con las columnas…" | "Encontré 9 resultados por región. El valor más alto corresponde a Chorotega (102) y el más bajo a Central Occidente (33). El detalle completo está en la tabla." |
| Sin filas | "La consulta se ejecutó correctamente y no devolvió filas…" | "No encontré registros que cumplan esos criterios en las bases consultadas." |
| Truncado | resumen + advertencia larga (duplicada en la interfaz) | "El resultado supera el límite de 200 filas, así que muestro solo las primeras 200; no representan el total. Si buscas una visión general, conviene formular la pregunta de forma agrupada…" |

### 2.2 Prompt de respuesta 7.1 (`src/response_composer.py`, `RESPONSE_PROMPT_VERSION = "7.1"`)

Es independiente del prompt del generador SQL, que no se tocó. El prompt del ejecutor histórico tampoco cambió.

**Qué recibe el modelo:**
- la pregunta;
- la consulta ejecutada;
- los encabezados legibles;
- hasta 50 filas ya traducidas, con descripciones de catálogo y estados legibles;
- `hechos_calculados`: el valor más alto y el más bajo, calculados en Python sobre **todas** las filas cuando hay una sola medida y al menos una etiqueta.

**Instrucciones:**
- Una a tres oraciones, en tono profesional y amable.
- Nombrar la cifra y lo que cuenta.
- Mencionar un período o estado solo si figura en la pregunta o en la consulta.
- No calcular totales, porcentajes ni promedios.
- No reproducir la tabla ni usar listas o encabezados.
- No hablar de "muestra".
- Nulo no es cero.
- Sin nombres técnicos.

### 2.3 Controles sobre el texto del modelo

Si un control falla, se usa el texto determinista (`answer_mode = llm_descartado`) y el motivo queda en `technical.grounding`.

| Control | Rechaza |
|---|---|
| Cifras | Cualquier número ausente del resultado, de los hechos calculados, de la pregunta o de la consulta ejecutada (se aceptan redondeos a 0–2 decimales, el número de filas, posiciones de lista y notación española o inglesa) |
| Reproducción | Tablas markdown, dos o más viñetas, más de 6 cifras distintas, o la cita del valor de **todas** las filas en resultados de 3 o más filas |
| Longitud | Más de 700 caracteres |
| Términos técnicos | `SQL`, `SELECT`, alias `t1.`, nombres con guion bajo (`ref_referencia`, `PER_nombre`) |

### 2.4 Aclaraciones, abstenciones y solicitudes de escritura

**Aclaraciones.** El modelo de síntesis reformula el mensaje del generador como una sola pregunta natural, usando solo las interpretaciones que el generador mencionó y en lenguaje institucional.
- Se rechaza si no es una pregunta, si añade cifras o si expone nombres técnicos (por ejemplo, `BIT_eliminado=0`).
- Si se rechaza y el mensaje original contiene nombres técnicos, se usa una pregunta genérica: "Tu pregunta admite más de una interpretación… ¿Podrías precisar a qué te refieres? Por ejemplo, indicando el estado, el período o el tipo de registro que te interesa." Si no los contiene, se antepone "Para responderte con precisión necesito una aclaración." al mensaje original.

**Abstenciones.** Se presentan como "No puedo responder esa pregunta con la información disponible en SIA-CENCINAI y SIDINACC.", seguido de la explicación del generador.

**Solicitudes de escritura.** Reciben un mensaje amable fijo: "Este asistente solo permite consultar información: no puede crear, modificar ni eliminar registros. Si te sirve, puedo ayudarte a consultar los datos relacionados."
- **Cuándo se aplica sin llamar al modelo:** si la solicitud empieza con un verbo de escritura (elimina, borra, actualiza, modifica, inserta, anula, desactiva; o cierra, registra o crea seguidos de el/la/un caso, expediente, registro, referencia, persona o atención). Código `WRITE_REQUEST`.
- **Cuándo se aplica tras la negativa del generador:** si su abstención menciona operaciones de escritura. Código `MODEL_ABSTENTION_WRITE`.
- **Sin falsos positivos:** las preguntas de lectura con esos verbos en otra posición ("¿Cuántos casos se cerraron…?", "¿…se eliminaron lógicamente?", "Crea un listado…") no se interceptan; hay pruebas para ello.
- **El validador no cambia:** sigue bloqueando cualquier SQL de escritura (`bloqueo_seguridad`).

## 3. Presentación de resultados (`src/result_presentation.py`, `app.py`)

| Requisito | Implementación |
|---|---|
| Sin tabla redundante para un único valor | `is_single_value`: con 1 fila y 1 columna, la cifra va solo en la respuesta |
| No mostrar "1 filas" | `rows_caption`: "1 fila", "N filas" o "Se muestran las primeras N filas de un resultado más amplio." |
| Sin advertencias duplicadas de truncamiento | La explicación va una sola vez, en la respuesta; la interfaz solo muestra la leyenda bajo la tabla |
| Encabezados en español | `display_header`: `total_atenciones` → "Total de atenciones", `centros_cantidad` → "Cantidad de centros", `region_nombre` / `REG_nombre` → "Región", `fecha_nacimiento` → "Fecha de nacimiento", `establecimiento_id` → "Identificador de establecimiento" |
| Estados y prioridades legibles | `humanize_value`: `ADMITIDA_AI` → "Admitida AI", `PENDIENTE_REVISION` → "Pendiente revisión", `MODERADO` → "Moderado"; los identificadores (`SYN-…`), las siglas y los nombres propios no cambian |
| Detalles técnicos | Se conservan, con dos añadidos: la fila "Etiquetas de catálogo" (tiempo de las búsquedas) y la lista de columnas descritas |
| La respuesta no reproduce la tabla | Controles de la sección 2.3 |

**Las filas ejecutadas no se modifican.** El contrato (versión 6.1) añade a `table` dos campos:
- `labels`: descripciones de catálogo por columna;
- `value_labels`: códigos legibles.

`display_table()` genera las filas de presentación para cualquier interfaz, sea Streamlit ahora o React después.

## 4. Identificadores y catálogos

### 4.1 Mecanismo implementado

Cuando una columna del resultado es un identificador, el pipeline busca su descripción con una consulta adicional. Las condiciones son estas:

1. **Origen de la columna.** El análisis del SQL autorizado indica de qué tabla y columna procede. Solo se consideran proyecciones directas; nada calculado, agregado ni proveniente de una CTE.
2. **Camino autorizado.** Esa columna debe ser la clave de un catálogo de `knowledge/presentation_labels.json` (versión 7.1-1), o el origen de una relación de un solo par **ya habilitada** en el grafo hacia esa clave.
3. **Catálogos previstos:** región, oficina local, establecimiento, sexo, tipo de cliente, servicio y período. Se excluyen deliberadamente los nombres de personas, y una prueba verifica que cada catálogo coincide con el grafo.
4. **Búsqueda.** Se ejecuta `SELECT clave, etiqueta … WHERE clave IN (…)`, una por catálogo y con como máximo 500 valores. Pasa por el validador y por el ejecutor de solo lectura como cualquier consulta. No aparece en el SQL autorizado mostrado al usuario y su tiempo se registra en el componente `presentacion`.
5. **Fallos.** Si la búsqueda falla o una clave no tiene descripción, se muestra el identificador ("Sin descripción (12)"). Nunca se inventa un nombre.
6. **Desactivación:** `SIA_RESOLVER_ETIQUETAS=0`.

### 4.2 Preferencia de presentación frente a intención de la consulta

| Situación | Tratamiento |
|---|---|
| El usuario no pide identificadores | La descripción reemplaza al identificador en la vista; el identificador sigue en los datos del contrato |
| El usuario pide "identificador", "id", "código"… | Se muestran identificador y descripción |
| Dos claves comparten descripción | Se mantiene el identificador para no fusionar filas visualmente |
| La consulta ya proyecta la descripción | No se agrega otra columna (corrección hecha tras el diagnóstico P-ESTABLECIMIENTO, que mostraba "Establecimiento" duplicado) |
| Agrupar por nombre en vez de por clave, añadir catálogos a la consulta o cambiar la unidad | Es un cambio de **intención**; no lo hace la capa de presentación |

### 4.3 Por qué "casos activos por oficina local" sigue mostrando números (P-OFICINA)

El generador usó `caso_ai.oficina_local_id`, que es correcto para "oficina local registrada del caso". Sin embargo, en el grafo solo `caso_ai.establecimiento_id` tiene una relación habilitada (`verified_logical`) con su catálogo. `caso_ai.oficina_local_id` y `caso_ai.region_id` **no tienen relación** con `CAF_CAT_OFICINA_LOCAL` ni con `CAF_CAT_REGION`. Con la regla de no inventar relaciones, esos identificadores (101, 102, 203…) no se traducen.

**Propuesta (requiere aprobación, porque modifica relaciones autorizadas):**

1. Verificar con una consulta de solo lectura que todos los `caso_ai.oficina_local_id` y `region_id` existen en sus catálogos. Los tipos ya coinciden (`int`).
2. Registrarlas como `verified_logical`, con la misma evidencia y el mismo procedimiento que la relación `establecimiento_id`, y regenerar el manifiesto del grafo.
3. Revalidar la batería histórica sin llamadas al LLM, porque el contexto A cambia en dos relaciones.

**Alternativa sin tocar el grafo:** el generador podría llegar a la oficina pasando por el establecimiento (`caso_ai → RCS_ESTABLECIMIENTO → CAF_CAT_OFICINA_LOCAL`). Pero eso responde "oficina actual del establecimiento" y no "oficina registrada del caso", así que cambia la intención; no se recomienda sin confirmación funcional.

## 5. Catálogo de servicios de SIDINACC (`CAF_SERVICIO`)

### 5.1 Origen de los valores actuales

| Fuente | Contenido |
|---|---|
| `database/sidinacc-local/020_seed_catalogs.sql` | `Servicio Demo 1..3 (SINTETICO)` con ids 1, 2 y 3; comentario: "Valores sinteticos de relleno; NO es el catalogo institucional ni define semantica de modalidad. TODO-UTIC: confirmar que CAF_SERVICIO corresponde a la modalidad que SIA debe mostrar." |
| `010_schema_core.sql` | La tabla tiene dos columnas, `SER_idServicio int` (clave primaria, sin identity) y `SER_descripcion nvarchar(100)`, con el mismo TODO-UTIC |
| `README.md` y `DATASET_SUMMARY.md` de la réplica | Declaran el catálogo DEMO/SINTÉTICO, "no son nombres oficiales de modalidad CEN-CINAI", y listan como pendiente "si `CAF_SERVICIO` es la modalidad que SIA debe mostrar" |
| `040_seed_synthetic_population.sql` | Asigna servicios 1–3 a la población sintética: 14 % sin servicio, 60,5 % con 1, 20,5 % con 2, 5 % con 3. Exige que existan exactamente los ids 1, 2 y 3 |

### 5.2 Información institucional disponible en el repositorio

| Documento | Qué dice |
|---|---|
| `docs/reference/source_docs/Manual_Tecnico_CAH.pdf` (DNCC-DI-UTIC, 2021), pág. 51 | `CAF_SERVICIO`: "Tabla de datos que contiene los servicios", con inserción directa en la base. **No lista valores.** |
| Mismo manual, tabla de modalidades de PMS | "Esta tabla contiene las 2 modalidades que se imparten en los servicios de CEN CINAI": **Intramuros** y **Extramuros**. Es otra tabla (`PMS_MODALIDAD` / estrategia) y no forma parte de la réplica |
| Mismo manual, catálogo de área de atracción | Valores Ninguna / Intramuros / Extramuros |
| `docs/architecture/SIDINACC_CAH_DATABASE_ANALYSIS.md` (A.40) y `SIDINACC_LOCAL_REPLICA_SPEC.md` | Estructura de la tabla y "semántica de modalidad por confirmar" |
| `docs/architecture/INSTITUTIONAL_PERSON_API.md` y `SIA_DATABASE_REQUIREMENTS.md` (NV-UTIC-MODALIDAD) | `NEEDS_VALIDATION`: UTIC no ha confirmado que `CAF_SERVICIO` sea la modalidad institucional |
| `docs/functional/FUNCTIONAL_SPEC_v0.8.md` (RF-016, RF-112, RF-116) | El perfil debe mostrar "modalidades o servicios" cuando estén disponibles en fuentes autorizadas, sin definir sus valores |
| Procedimiento de Atención Interdisciplinaria (2026) | Habla del "servicio de Promoción, Crecimiento y Desarrollo", de "estrategias intra y extramuros" y cita el procedimiento de la "Modalidad de Atención y Protección Cotidiana" (API-EC-APC-PR02). No contiene un catálogo |

**Conclusión:** el repositorio **no contiene el catálogo real de `CAF_SERVICIO`**, y la equivalencia "servicio = modalidad" **no está confirmada**.

### 5.3 Diferencias entre servicios, modalidades y estrategias

Los documentos usan tres conceptos que no deben confundirse:
- **Servicio:** lo que ofrece la Dirección Nacional y registra `CAF_SERVICIO_CLIENTE` por persona, período y mes.
- **Modalidad:** término de la especificación funcional, aún sin fuente de datos confirmada.
- **Estrategia:** Intramuros o Extramuros; es otra tabla y no indica qué servicio recibe la persona.

Asociar los nombres de servicios que se conocen públicamente a los ids 1–3 sería inventar una correspondencia.

### 5.4 Propuesta de sustitución (cuando se apruebe)

1. **Fuente.** Solicitar a UTIC el contenido de `CAF_SERVICIO` (id y descripción) y la confirmación de si corresponde a la "modalidad" que SIA debe mostrar. Es un catálogo, no datos personales, pero sigue la regla de no usar información institucional sin autorización.
2. **Versión del catálogo.** Mientras tanto, mantener `Servicio Demo 1..3 (SINTETICO)`. Si se aprueba usar nombres institucionales en desarrollo, crear `020_seed_catalogs.sql` en una versión nueva con los ids reales y un marcador de procedencia ("UTIC, fecha, confirmado / pendiente").
3. **Población sintética.** Regenerar las asignaciones de `040` con los ids reales, conservando la distribución 14/60,5/20,5/5 % o la que indique UTIC, y ajustar la validación `SER_idServicio IN (1, 2, 3)`.
4. **Pruebas de la réplica.** Actualizar las pruebas de humo de `090` (conteo del catálogo y joins).
5. **Agente.** Revisar el concepto `servicio` del glosario (todavía sin valores), regenerar el catálogo y el grafo multibase con su manifiesto, y volver a ejecutar las pruebas.

### 5.5 Impacto

| Elemento | Impacto si solo cambian las descripciones (mismos ids) | Si también cambian ids o distribución |
|---|---|---|
| Datos sintéticos | Ninguno en conteos | Se regenera `CAF_SERVICIO_CLIENTE`; cambian todos los conteos por servicio |
| Referencias experimentales congeladas | **SID-5 y EV-8** proyectan `SER_descripcion`: sus valores de referencia cambian. La comparación con el texto se rompe aunque los conteos se mantengan | También **M-SID-1** (personas con más de un servicio) y cualquier pregunta que cuente por servicio |
| Comparabilidad 5.2–5.4.2 | Las referencias son inmutables por diseño (hash SHA-256): habría que crear referencias versionadas nuevas, no editar las existentes | Igual |
| API y web de SIA | `sidinacc-person-reader.js` muestra `SER_descripcion` en el perfil; solo cambia el texto mostrado | Ninguno adicional: la consulta es por persona y período |
| Grafo y catálogo del agente | Las descripciones de columnas no dependen de los valores. `presentation_labels.json` ya incluye `CAF_SERVICIO` y mostrará los nombres nuevos sin cambios | Regenerar el manifiesto si cambia el catálogo extraído |
| Pruebas automatizadas del agente | Ninguna fija los textos "Servicio Demo" | Ídem |

## 6. Ambigüedades y consultas amplias

### 6.1 Diagnóstico de los casos observados

**U-EVAL: "¿Cuántas evaluaciones se hicieron este año?"**
- **Observado (diagnóstico):** respondió "Este año se realizaron 3 evaluaciones." usando `CAF_EVALUACION_MENOR` (evaluaciones nutricionales de SIDINACC).
- **Evidencia:** este año hay 3 evaluaciones nutricionales y **516 valoraciones de SIA**.
- **Valoración:** ambigüedad real ignorada. El glosario ya marca "evaluación/evaluaciones" como ambigua ("valoración profesional de SIA o evaluación nutricional de SIDINACC"), pero el modelo no siguió esa marca. Además, la respuesta no dice qué tipo de evaluación contó, así que el usuario no puede notar la elección.

**U-ACTIVAS: "¿Cuántas personas activas hay?"**
- **Observado (diagnóstico):** pidió aclaración, como corresponde.
- **Valoración:** correcto. Sin embargo, el mensaje mostraba `BIT_eliminado`, `FAD_inActiva` y `EST_inActivo`. **Ya se corrigió** (sección 2.4).

**U-CENTROS: "¿En cuáles centros hay más personas que reciben apoyo interdisciplinario?"**
- **Observado:** en la prueba manual devolvió 200 filas truncadas; en el diagnóstico terminó en `error_controlado` (primer rechazo `COMPUTED_JOIN_KEY`, corrección rechazada con `UNKNOWN_COLUMN`).
- **Evidencia:** 522 establecimientos tienen casos activos.
- **Valoración:** es una pregunta de **ranking**. Cualquier listado completo supera el límite y la respuesta útil es un top‑N ordenado. Además, el modelo varía entre corridas.

**U-EDADES: "¿Qué edades tienen los niños que recibieron atención uno a uno este año?"**
- **Observado (diagnóstico):** listó identificador de persona y edad: 200 filas, truncado.
- **Evidencia:** 257 personas con atención individual este año (508 atenciones).
- **Valoración:** es una pregunta **descriptiva de una población**: se espera una distribución por edad. Listar personas individuales además expone identificadores sin necesidad.

**U-TRASLADO: "¿Cuántas familias cambiaron de centro y por eso se cerró su expediente?"**
- **Observado (diagnóstico):** respondió "Cinco familias…" (5).
- **Evidencia:** los cierres por motivo TRASLADO son 394 expedientes, 386 personas y **379 familias**. Los motivos de cierre son CIERRE_SATISFACTORIO 224, OTRO 32 y TRASLADO 394.
- **Valoración:** **incorrecta.** La unidad (familias distintas) era adecuada, pero el SQL añadió una condición no pedida: exigió que la familia tuviera en SIDINACC otro detalle con un establecimiento distinto. El motivo TRASLADO ya expresa "cambió de centro" (glosario y descripción de `caso_cierre`; EV-9 cuenta 394 casos). Respuesta esperada: **379 familias**, correspondientes a 394 expedientes cerrados por traslado; la familia se obtiene por `CAF_PERSONA.FAM_idFamilia`, que es la familia registrada actualmente.

Los dos escalares de presentación (797 casos activos y 391 referencias de 2025) coinciden con los diagnósticos y respuestas previas.

### 6.2 Patrones generales

1. **Ambigüedad conocida pero no aplicada.** El glosario marca la ambigüedad, pero el modelo elige una lectura y no la declara (U-EVAL).
2. **Restricciones o caminos no solicitados.** El modelo añade condiciones que cambian el resultado sin que el validador pueda detectarlo, porque el SQL es válido (U-TRASLADO; antes, EV-8 en 5.4.2).
3. **Preguntas de ranking o descriptivas resueltas como listados.** Ocurre cuando la población tiene cientos de elementos (U-CENTROS, U-EDADES), lo que produce truncamientos y listados de personas.
4. **Variabilidad.** La misma pregunta da resultados distintos entre corridas (U-CENTROS; "personas activas" en el Paso 6).

### 6.3 Comportamiento general propuesto (sin excepciones por pregunta)

**A. Interpretación declarada** (requiere cambiar el prompt y la herramienta `entregar_sql`)
- El generador devolvería, junto al SQL, un campo `interpretacion` breve: unidad contada, población, período, fuente y supuestos.
- Se mostraría bajo la respuesta: "Conté familias distintas con expedientes cerrados por traslado".
- Hace visibles las elecciones de U-EVAL y U-TRASLADO, y permite reformular sin leer SQL.

**B. Ambigüedad del glosario como regla determinista** (no toca el prompt; amplía el glosario)
- Si la pregunta contiene una expresión marcada como ambigua y ningún calificador que la resuelva, se pide aclaración **antes** de generar.
- La aclaración presentaría las lecturas del glosario.
- Requiere añadir a cada expresión ambigua sus calificadores resolutivos (por ejemplo, "nutricional", "peso", "talla" → SIDINACC; "valoración", "riesgo", "prioridad" → SIA).
- Es general y verificable, y reemplazaría a la aclaración histórica basada en palabras sueltas, que bloqueaba preguntas respondibles.

**C. Formas de respuesta para consultas amplias** (requiere cambiar el prompt)
- Ranking ("en cuáles… más", "los … con más"): `ORDER BY` de la medida y `TOP (10)` por defecto, declarado en la respuesta.
- Preguntas descriptivas de una población ("qué edades tienen", "de qué sexo son"): distribución agrupada, no listado.
- No proyectar identificadores de personas salvo que se pidan explícitamente.

**D. Respaldo en la presentación** (ya implementado en este paso)
- Si un resultado se trunca, la respuesta lo dice una sola vez y sugiere agruparlo.
- Mientras C no se apruebe, este es el único tratamiento de las consultas amplias.

**E. Batería de regresión conversacional** (sin coste de modelo, salvo al ejecutarla)
- Incorporar los cinco casos de 6.1 con referencias **nuevas y versionadas** (por ejemplo, U-TRASLADO = 379 familias / 394 expedientes), sin modificar las congeladas.
- Medir A–C antes y después.

**Orden sugerido:** B y E primero (no tocan el prompt), luego A y C en un único cambio versionado del prompt (5.4.1 → 7.2), evaluado con la batería completa.

## 7. Restricciones

| Restricción | Estado |
|---|---|
| Arquitectura, modelo principal, prompt del generador SQL | Sin cambios (prompt 5.4.1, GPT-OSS-120B, arquitectura A) |
| Validador | Sin cambios; las búsquedas de descripciones también pasan por él |
| Relaciones autorizadas, bases de datos, referencias experimentales | Sin cambios. Las consultas diagnósticas son de solo lectura y no se registraron como referencias |
| Catálogo `CAF_SERVICIO` y datos de SQL Server | Sin cambios; solo diagnóstico y propuesta |
| Información institucional real | No usada. Los documentos citados ya estaban en el repositorio; no se incorporó ningún valor institucional |
| React, commits, pushes | No realizados |

## 8. Verificación

- **Suite en la VM:** **573 superadas.**
- **Pruebas nuevas en `tests/test_result_presentation.py`:**
  - encabezados e identificadores;
  - estados legibles;
  - coherencia del catálogo de etiquetas con el grafo;
  - caminos autorizados (incluidos los casos sin relación y los datos personales excluidos);
  - reemplazo, conservación o duplicado de identificadores;
  - fallos de búsqueda y desactivación;
  - textos deterministas;
  - controles de estilo y reproducción;
  - aclaraciones naturales y sin nombres técnicos;
  - solicitudes de escritura y preguntas de lectura que no deben interceptarse;
  - casos reales del diagnóstico usados como datos de prueba.
- **Interfaz (`tests/test_app.py`):**
  - sin tabla para un único valor y sin "1 filas";
  - nombres de oficina en lugar de identificadores;
  - un solo aviso de truncamiento.
- **Suite en Windows:** la corrida de `results\run_paso71.cmd` (563) se hizo **antes** de los ajustes motivados por el diagnóstico:
  - encabezados de identificador;
  - descripción ya proyectada;
  - "muestra";
  - respuestas que listan todas las filas;
  - aclaraciones con nombres técnicos.

  Para confirmarlo en Windows, basta `.\.venv\Scripts\python.exe -m pytest tests -q`.

**Diagnóstico con el modelo real** (antes de esos ajustes): 11 preguntas, 18 llamadas al LLM, US$ 0,077 y 47 s.
- Las respuestas escalares fueron naturales y fieles ("Hay 797 casos activos de Atención Interdisciplinaria.", "Durante 2025 se registraron 391 referencias a Atención Interdisciplinaria.").
- La solicitud de borrado recibió el mensaje amable sin llamar al modelo.
- Los defectos de presentación observados en P-OFICINA ("En la muestra…"), P-ESTADOS (enumeración de todas las filas), P-ESTABLECIMIENTO (columna duplicada) y U-ACTIVAS (nombres técnicos) están corregidos y cubiertos por pruebas con esos mismos textos y resultados.

## 9. Decisiones pendientes

1. Habilitar `caso_ai.oficina_local_id → CAF_CAT_OFICINA_LOCAL` y `caso_ai.region_id → CAF_CAT_REGION` como relaciones `verified_logical` (sección 4.3).
2. Solicitar a UTIC el catálogo `CAF_SERVICIO` y la confirmación servicio/modalidad. Decidir si se adopta en la réplica de desarrollo y cómo se versionan las referencias afectadas: SID-5, EV-8 y, si cambian ids, M-SID-1 (sección 5).
3. Aprobar las propuestas B y E (glosario con calificadores y batería conversacional) y, después, A y C (cambio versionado del prompt y de la herramienta del generador) (sección 6.3).
4. Confirmar la lectura esperada de U-TRASLADO (379 familias, correspondientes a 394 expedientes cerrados por traslado) para incorporarla como referencia nueva.

## 10. Archivos

| Archivo | Cambio |
|---|---|
| `src/response_composer.py` | Prompt de respuesta 7.1, hechos calculados, controles de estilo y reproducción, texto determinista contextual, aclaraciones naturales, mensaje de escritura |
| `src/result_presentation.py` | Nuevo: encabezados, estados legibles, origen de las columnas, descripciones de catálogo por relaciones habilitadas, tabla de presentación |
| `knowledge/presentation_labels.json` | Nuevo: catálogos de presentación (7.1-1) |
| `src/multibase_pipeline.py` | Detección de solicitudes de escritura, componente `presentacion`, aclaraciones y abstenciones naturales, versiones registradas |
| `src/chat_contract.py` | Contrato 6.1: `table.labels`, `table.value_labels`, componente `presentacion` |
| `src/inference.py` | `SIA_RESOLVER_ETIQUETAS`; `auto` sintetiza todas las respuestas con filas |
| `app.py` | Tabla de presentación, sin tabla para un único valor, leyendas en singular o plural, un solo aviso de truncamiento, mensajes naturales |
| `scripts/diagnose_conversation.py`, `results/run_paso71.cmd` | Diagnóstico conversacional |
| `tests/test_result_presentation.py` (nuevo), `tests/test_multibase_pipeline.py`, `tests/test_app.py`, `tests/pipeline_doubles.py` | Pruebas |
| `results/conversation_diagnosis.json`, `results/paso71_*.log` | Evidencia local (no versionada) |
