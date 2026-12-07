# Paso 7.2 — Refinamiento funcional del chatbot

Servicio: `services/agente-sql-cencinai/`. Referencia: commit `d8b08a4` y `docs/PASO-7.1-EXPERIENCIA-CONVERSACIONAL.md`.
Fecha: 2026-12-07. Arquitectura A y GPT-OSS-120B. Datos exclusivamente sintéticos. Sin commits ni pushes.

**Evidencia:**
- `results/territorial_diagnosis.json`: 12 consultas de solo lectura, sin LLM.
- `results/conversational_battery_references.json`: referencias nuevas versionadas.
- `results/conversational_battery.json`: 38 preguntas, 62 llamadas al LLM, US$ 0,264.
- `results/paso72_*.log`.

## 1. Resumen

| Tema | Resultado |
|---|---|
| Relaciones territoriales | Cobertura e integridad totales y **0 diferencias** con la ruta por establecimiento en 1 447 casos. El backend copia los identificadores desde SIDINACC al referir. **Recomendación:** habilitarlas como `verified_logical` con semántica de "ámbito registrado del caso". Pendiente de tu aprobación; el grafo no se tocó |
| Detección contextual de ambigüedades | 5/5 aclaraciones apropiadas, **0 innecesarias** en 31 preguntas respondibles (GR-2, M-MB-2 y M-MB-4 incluidas). Determinista y sin llamadas al LLM |
| Prompt y contrato 7.2 | Interpretación declarada en 30/30 respuestas con SQL; coherente con el SQL en 29/30 tras corregir dos falsos positivos del verificador. Unidades correctas en 16/16 casos verificables. Rankings explícitos 3/3; el ranking implícito falló (1/1) |
| Batería (38 preguntas) | Comportamiento esperado 37/38. Exactitud de ejecución 26/31. **Exactitud semántica 25/31** (históricas 7/9, nuevas 18/22) |
| Pendiente | Distribuciones (2 listados de personas), ranking implícito sin TOP, "familias trasladadas" (5 en vez de 379) y catálogo de vías no visible para el modelo |

Se realizó un único ciclo, sin refinamiento posterior a la evaluación. La única corrección posterior fue la del **verificador** de interpretaciones (sección 4.4): se recalculó sin llamadas al modelo ni a la base, y tanto el resultado original como el recalculado quedan registrados.

## 2. Relaciones territoriales (diagnóstico, sin habilitar)

### 2.1 Evidencia técnica (`scripts/diagnose_territorial.py`)

Estas consultas no pueden pasar por el validador del chatbot, que las rechazaría por `UNAPPROVED_JOIN`, precisamente porque estudian relaciones no aprobadas. Pasan por el validador de seguridad (un solo SELECT, nombres de tres partes, bases permitidas, sin escritura ni acceso externo) y se ejecutan con la cuenta de solo lectura, tras la misma verificación de permisos en ambas bases. Son SQL fijo, escrito antes de ejecutar.

| Aspecto | Resultado |
|---|---|
| Tipos | `caso_ai.oficina_local_id` y `region_id` son `int NOT NULL`, con `CK_caso_ai_ambito > 0`. `CAT_idOficinaLocal` y `CAT_idRegion` son `int` y clave primaria. `CAF_CAT_OFICINA_LOCAL.CAT_idRegion` es `tinyint` (compatible) |
| Volumen | 1 447 casos; 41 oficinas, 9 regiones y 584 establecimientos distintos; sin nulos |
| Integridad y cobertura | 0 casos sin oficina en el catálogo y 0 sin región. Las 41 oficinas del catálogo tienen casos |
| Cardinalidad | 0 oficinas con más de una región en los casos; 0 establecimientos con más de una oficina |
| Coherencia interna | 0 casos cuya región difiere de la región de su oficina en el catálogo |
| Frente a la ruta por establecimiento | 0 casos con oficina distinta; 0 con región distinta; 0 oficinas con distinto conteo de casos activos por ambas rutas |
| Caso frente a su referencia | 0 casos con un ámbito distinto al de su referencia de origen |
| Nombres guardados al referir (`ref_contexto`) | Ids sin correspondencia: 0 de 2 720. Nombres distintos de los del catálogo: 2 595. **No es evidencia semántica:** la semilla de escala (`030_synthetic_scale.sql`) escribe marcadores sintéticos ("OL 101", "Region …"), y solo la semilla de cobertura territorial copia `OFL_nombre` |

### 2.2 Evidencia funcional (código del backend de SIA)

- **Creación del caso** (`apps/api/src/modules/proceso-interdisciplinario/repositorio-proceso.js`, `INSERT INTO dbo.caso_ai`): copia `establecimiento_id`, `oficina_local_id` y `region_id` desde la referencia (`referencia.oficina_local_id`, `referencia.region_id`).
- **Origen en la referencia** (`references/reference-service.js` → `reference-snapshot.js` → `sidinacc-person-reader.js`): los valores provienen de SIDINACC al momento de referir. La ruta es persona → `CAF_FAMILIA_DETALLE` del período → `RCS_ESTABLECIMIENTO` (activo, no eliminado) → `CAF_CAT_OFICINA_LOCAL` (`establishment.CAT_idOficinaLocal`) → `CAF_CAT_REGION` (`office.CAT_idRegion`). Los nombres se guardan en `ref_contexto` como instantánea (RF-116).
- **Uso posterior:** el backend aplica el ámbito de acceso con `caso.oficina_local_id = @oficina` y `caso.region_id = @region`, que valen tanto para oficina local como para región.

### 2.3 Conclusión y propuesta

- **Significado:** semánticamente, los identificadores **son** claves de `CAF_CAT_OFICINA_LOCAL` y `CAF_CAT_REGION`. Lo establece el código que los genera, no la coincidencia de valores.
- **Matiz de tiempo:** son el **ámbito registrado al referir** y no la ubicación actual. Si en producción un establecimiento cambiara de oficina, `caso_ai.oficina_local_id` conservaría la oficina original y la ruta por establecimiento mostraría la actual. Con los datos sintéticos ambas coinciden en el 100 % de los casos.
- **Propuesta para aprobación:**
  1. Registrar ambas relaciones como `verified_logical`, con evidencia: el código del backend, las consultas de este diagnóstico y la descripción "ámbito registrado del caso al momento de la referencia".
  2. Hacer lo mismo con `ref_referencia.oficina_local_id` y `region_id`, que son el origen de esos valores.
  3. Regenerar el manifiesto del grafo y revalidar sin LLM.
  4. Actualizar la entrada "región del caso" del glosario: pasaría de "sin relación aprobada" a "ámbito registrado; para la ubicación actual, usar la ruta por establecimiento".
- **Efecto:** las consultas por oficina local o región de los casos mostrarían nombres (Paso 7.1) sin cambiar los conteos.

## 3. Detección contextual de ambigüedades

### 3.1 Diseño (`src/ambiguity.py`, `knowledge/ambiguity_rules.json` 7.2-1)

Cinco reglas, cada una vinculada a una entrada de la sección `ambiguous` del glosario (validado al iniciar el servicio). El glosario no se modificó: los calificadores resolutivos están en el archivo de reglas.

Una regla pide aclaración solo si se cumplen dos condiciones:

1. El término aparece **en la construcción ambigua**. Por ejemplo, "personas/familias/establecimientos activos" la activa, pero "casos activos" o "valoraciones vigentes" no.
2. **Ningún calificador** de la pregunta resuelve ya el significado.

| Regla | Se activa con | La resuelven, por ejemplo |
|---|---|---|
| `persona_activa` | personas, familias, niños, establecimientos o registros "activos/vigentes" | "caso", "expediente", "Atención Interdisciplinaria", "referencia", "valoración", "indicador" |
| `evaluacion` | "evaluación/evaluaciones" | "nutricional", "peso", "talla", "valoración", "riesgo", "prioridad", "sesión", "caso" |
| `tipo_atencion` | "atendidos", "recibieron atención" | "individual", "uno a uno", "grupal", "en grupo", "cualquier tipo de atención" |
| `periodo_actual` | "período actual/vigente/en curso" | un año explícito, "este año", "año calendario" |
| `registro_eliminado` | "eliminados", "dados de baja" | entidades de SIA (casos, referencias, atenciones), "indicador", "distribución" |

- **Cuándo actúa:** antes de generar; sin modelo; aclaración natural fija con las interpretaciones pertinentes.
- **Código técnico:** `GLOSSARY_AMBIGUITY`, junto con la regla y el término.
- **Desactivación:** `SIA_ACLARACION_GLOSARIO=0`.
- **"Región del caso":** queda **declarada y no preguntada**; la interpretación indica la vía usada.
- **Aclaración histórica:** no se usa `semantic_policy.clarification`, la basada en palabras sueltas.

### 3.2 Verificación

- **Pruebas positivas y negativas:**
  - de las 28 preguntas históricas, solo se activan X-AMB-1 y X-AMB-2;
  - GR-2, M-MB-2 y M-MB-4 no se activan;
  - tampoco 12 preguntas calificadas ("evaluaciones nutricionales", "atención uno a uno", "casos activos por región", "familias en el período 2025", "referencias eliminadas"…).
- **Batería:** C-EVAL, C-ACTIVAS, C-ATENDIDOS, X-AMB-1 y X-AMB-2 reciben aclaración: 5/5, en 0 s y sin tokens.
- **Aclaraciones innecesarias:** 0 en las 31 preguntas respondibles. En el Paso 5.4.2, X-AMB-2 se respondía sin señalar la ambigüedad.

## 4. Prompt y contrato de generación 7.2

### 4.1 Cambio versionado

- **Constantes nuevas** en `src/agent_generator_langchain.py`: `PROMPT_VERSION_7_2 = "7.2"` y `GENERATION_RULES_7_2`. Las reglas 7.2 se insertan antes de las reglas de negocio.
- **Prompt 5.4.1:** sigue disponible sin cambios. Es el valor por defecto de la clase, para las evaluaciones históricas.
- **Chatbot:** usa la 7.2 (`SIA_PROMPT_GENERADOR`).

**Reglas 7.2, todas generales:**
- **Unidades:** personas (`per_id_persona` / `PER_idPersona`), familias (`FAM_idFamilia`), expedientes (`caso_id`), referencias (`referencia_id`) y atenciones (fila); no sustituirlas entre sí.
- **Restricciones:** solo las que la pregunta expresa. Cada concepto se representa por la columna o el código que lo documenta, sin añadir condiciones para "confirmarlo" ni estados, fechas, tipos o requisitos no pedidos.
- **Rankings:** `ORDER BY` de la medida; `TOP (n)` con la cantidad pedida; `TOP (10)` por defecto; `TOP (1)` si se pide uno solo; sin `TOP` si se pide el listado completo; incluir la etiqueta.
- **Distribuciones:** agrupar por la característica y contar la unidad; no listar individuos ni identificadores personales salvo petición explícita.
- **Interpretación:** una descripción breve y fiel de la consulta entregada, no del razonamiento.

### 4.2 Contrato de entrega

La herramienta `entregar_sql` (7.2) añade `interpretacion`, con los campos `unidad`, `poblacion`, `periodo`, `fuente[]`, `filtros[]` y `supuestos[]` (Pydantic). Mantiene el mismo nombre y `tool_choice`, y no usa funciones exclusivas de Groq. La autocorrección toma la interpretación de la consulta aprobada: la del intento corregido cuando lo hubo.

### 4.3 Verificación determinista (`src/interpretation.py`)

| Aspecto | Comprobación contra el SQL autorizado |
|---|---|
| Unidad | `COUNT(DISTINCT col)` → unidad de la columna; `COUNT(*)` sin JOIN → unidad de la tabla |
| Período | Filtros de fecha (con columnas de fecha, excluida la de nacimiento) frente a lo declarado: "sin restricción", años explícitos o año en curso |
| Filtros | Cada literal de texto del WHERE o HAVING escrito en el SQL debe figurar en los filtros, la población o el período declarados |
| Fuente | Bases nombradas (SIA o SIDINACC) frente a las bases usadas |

Cada aspecto queda como `coherente`, `incoherente` o `no_verificable`.

- **Interpretación coherente:** solo así la usa la redacción. La menciona ("Consideré…") únicamente si hay supuestos o la lectura no es evidente.
- **Interpretación contradicha:** no se usa y aparece en la sección técnica.
- **Presentación:** siempre como "declarada por el modelo (no es un hecho verificado)".

Contrato de respuesta 6.2: `interpretation` contiene `declared`, `checks`, `contradicted`, `usable` y `verified`, y solo está presente en éxitos.

### 4.4 Corrección del verificador tras la batería

En la corrida, 14 de 30 interpretaciones aparecieron como contradichas. La revisión mostró dos falsos positivos **del verificador**, no del modelo:

1. **Literal artificial.** SQLGlot añade el literal `'1900-01-01'` dentro de `YEAR()` al analizar el SQL, y además los rangos de fechas se trataban como "filtros no declarados".
2. **Edad tomada como período.** `GETDATE()` usado para calcular la edad se interpretaba como restricción de período.

**Corrección:**
- solo se consideran los literales escritos en el SQL autorizado;
- las fechas se evalúan como período;
- las fechas de nacimiento no cuentan como período.

**Recálculo** (`conversational_battery rescore`): se hizo sin llamar al modelo ni a la base, y conserva `interpretation_original`. Resultado: **29/30 coherentes**. La única contradicción restante es real (EV-7 declara "sin restricción (solo filtro por año actual)").

**Efecto en las respuestas de la corrida:** en esas 13 respuestas la interpretación no se pasó al modelo de síntesis. Ninguna dependía de un supuesto declarado, así que las respuestas no cambiaron.

## 5. Batería conversacional

### 5.1 Composición (`scripts/conversational_battery.py`, versión 7.2-1)

**26 preguntas nuevas.** Sus referencias son nuevas y versionadas (SHA-256 de las definiciones), se fijaron antes de cualquier llamada al modelo y se ejecutaron por el validador del chatbot. Se reparten así:

- **Ambigüedades y sus versiones calificadas:** 3 + 3.
- **Rankings:** 4. Se comparan de forma robusta a empates: los valores son los n primeros de la referencia, cada par etiqueta-valor existe y el orden es el pedido.
- **Distribuciones:** edad, sexo y un detalle individual pedido explícitamente.
- **Unidades:** 5, incluida la referencia aprobada **U-FAMILIAS-TRASLADO = 379 familias distintas** (familia registrada actualmente en SIDINACC, vinculada a los 394 expedientes cerrados por traslado; no son familias históricas al momento del cierre).
- **Filtros no pedidos:** 3.
- **Cotidianas nuevas:** 4.
- **Escritura:** 1.

**12 preguntas históricas** con sus referencias congeladas sin cambios (GR-2, M-MB-2, M-MB-4, EV-7, EV-8, EV-9, M-MB-1, M-SIA-2, M-SID-2, X-AMB-1, X-AMB-2, X-NA-1). Las referencias que dependen de `GETDATE` se reejecutaron una vez en la fecha de la corrida.

### 5.2 Resultados (tras el recálculo de 4.4; revisión semántica manual en el JSON)

| Métrica | Todas | Históricas | Nuevas |
|---|---|---|---|
| Comportamiento esperado (responder / aclarar / abstenerse) | 37/38 | 12/12 | 25/26 |
| Exactitud de ejecución | 26/31 | 8/9 | 18/22 |
| **Exactitud semántica (revisión manual)** | **25/31** | 7/9 | 18/22 |
| Aclaraciones apropiadas / innecesarias | 5/5 / 0 | 2/2 / 0 | 3/3 / 0 |
| Interpretación presente / coherente | 30/30 / 29/30 | 9/9 / 8/9 | 21/21 / 21/21 |
| Unidad correcta (casos verificables) | 16/16 | — | 16/16 |
| Forma de ranking correcta | 3/4 | — | 3/4 |
| Distribuciones agrupadas | 1/2 | — | 1/2 |
| Filtros no pedidos (ítems F-*) | 0 | — | 0 |
| Identificadores personales expuestos sin necesidad | 2 | 1 (EV-7) | 1 (D-EDADES) |

| Por tipo (nuevas) | Comportamiento | Semántica |
|---|---|---|
| Ambigüedad | 3/3 | — |
| Calificada | 3/3 | 3/3 |
| Ranking | 4/4 | 3/4 |
| Distribución | 3/3 | 2/3 |
| Unidad | 5/5 | 4/5 |
| Filtro | 3/3 | 3/3 |
| Cotidiana | 3/4 | 3/4 |
| Escritura | 1/1 | — |

**Comparación con el Paso 5.4.2 en las 12 históricas:**
- **Mejoras:** EV-9 pasa de abstención a 394 expedientes, y X-AMB-2 pasa a recibir aclaración.
- **Regresión:** EV-7, que en 5.4.2 devolvía la distribución por edad tras la autocorrección, ahora lista personas.
- **Sin cambio:** EV-8 sigue con el filtro no pedido `ADMITIDA_AI`; coincide con la referencia solo porque hay 3 servicios sintéticos.
- **Balance:** la semántica de las respondibles queda igual (7/9) y los controles mejoran (3/3 frente a 2/3).

### 5.3 Fallos semánticos

| Pregunta | Qué pasó | Patrón |
|---|---|---|
| EV-7 y D-EDADES ("qué edad tienen…") | Listan identificador y edad (200 filas, truncado) en vez de la distribución; ambas necesitaron autocorrección (`UNAPPROVED_JOIN`) | La regla de distribuciones no se siguió. La autocorrección conserva las columnas proyectadas del primer intento |
| R-CENTROS ("¿en cuáles centros hay más…?") | Ordena bien, pero sin `TOP (10)`: 522 filas | La regla de ranking se sigue con cantidad explícita (5, "la región con menos", listado completo), pero no en un ranking implícito |
| U-FAMILIAS-TRASLADO | 5 en lugar de 379: añade "dos o más establecimientos en `CAF_FAMILIA_DETALLE`" | Restricción no pedida, ahora **declarada** como supuesto en la interpretación (coherente con el SQL), pero la respuesta no lo menciona |
| EV-8 | Filtro `ADMITIDA_AI` no pedido | Igual que antes |
| N-URGENTES | Abstención: "no hay código que identifique 'urgentes'" | El contexto describe columnas, no los valores del catálogo `cat_item` (existe la etiqueta "Urgencia") |

### 5.4 Interpretación declarada: calidad

- **Fidelidad:** en 29 de 30 respuestas la declaración es fiel al SQL; las unidades declaradas coinciden con el SQL en todos los casos verificables.
- **Lo que no puede hacer:** la declaración no detecta errores de intención. U-FAMILIAS-TRASLADO declara con fidelidad un supuesto equivocado. Sí lo hace visible en la sección técnica: "Un cambio de centro se infiere por la existencia de al menos dos valores distintos de EST_idEstablecimientoActual…".
- **Para qué sirve:** es una herramienta de transparencia y revisión, no una validación.
- **Cuándo es no verificable:** cuando el SQL agrega sobre subconsultas o con `COUNT(*)` con JOIN.

### 5.5 Formato, naturalidad, tokens y latencia

**Modos de respuesta:**
- 22 redactadas por el modelo;
- 4 descartadas, en las que el texto enumeraba todas las filas (M-MB-1, M-SIA-2, R-TOP5, D-SEXO) y se usó el texto determinista;
- 4 deterministas: truncadas o vacías;
- 0 problemas de estilo en las aceptadas.

**Observaciones menores:**
- "Durante el período analizado" (N-FAMILIAS-VARIOS) sin período en la consulta.
- "la con menor" (M-MB-2).
- El modelo de síntesis no mencionó el supuesto declarado en U-FAMILIAS-TRASLADO.

**Consumo:**

| | Valor |
|---|---|
| Llamadas al LLM | 62: 33 de generación (3 terminaron en abstención), 3 de corrección y 26 de síntesis |
| Tokens de generación | 20 130 de entrada por llamada (+550, un 2,8 %, frente a los 19 580 del prompt 5.4.1); 664 de salida, con la interpretación |
| Tokens de síntesis | 813 de entrada por llamada |
| Total | 750 642 + 29 666 tokens; US$ 0,264 |
| Latencia de una respuesta con resultado | Mediana 5,1 s; máximo 9,9 s, con corrección |
| Latencia de una aclaración del glosario | 0 s |

## 6. Compatibilidad

- **Autocorrección:** activa y compatible. Hubo 3 correcciones `UNAPPROVED_JOIN` → válida, y la interpretación se tomó de la consulta corregida (prueba dedicada). Ningún SQL rechazado se ejecutó.
- **Contrato:** 6.2 es compatible con 6.1. `interpretation` es opcional y solo aparece en éxitos.
- **Paso 7.1:** se conservan presentación, descripciones de catálogo, controles de fidelidad y estilo, y mensajes de escritura.
- **Escritura:** W-CERRAR ("Cierra todos los casos…") no lo detectó la comprobación previa, cuya expresión exige "el/la/un caso". Lo detectó la abstención del generador y recibió el mensaje amable.
- **Suite:** 610 pruebas superadas en Windows. Tras la corrección del verificador hay 615 en la VM: 5 nuevas para los falsos positivos y la edad.
- **Interfaz:** la sección técnica de Streamlit muestra la interpretación con su verificación por aspecto y la regla de ambigüedad aplicada.

## 7. Restricciones

| Restricción | Estado |
|---|---|
| Arquitectura A, GPT-OSS-120B | Sin cambios |
| Grafo, relaciones autorizadas | Sin cambios; solo diagnóstico |
| Bases de datos, catálogos, permisos | Sin cambios; consultas de solo lectura |
| Validador | Sin cambios. Las consultas del diagnóstico territorial usan el validador de seguridad porque estudian relaciones no aprobadas; el chatbot no |
| Referencias históricas | Intactas: hash verificado al cargar; reejecución de `GETDATE` en la fecha de la corrida, igual que en pasos anteriores |
| Glosario | Sin cambios; los calificadores están en `knowledge/ambiguity_rules.json` |
| Un solo cambio de prompt y contrato | 5.4.1 → 7.2 |
| Memoria conversacional, React, datos reales, commits | No |

## 8. Decisiones pendientes

1. **Relaciones territoriales:** aprobar `caso_ai.oficina_local_id` / `region_id` y `ref_referencia.oficina_local_id` / `region_id` como `verified_logical`, con semántica de "ámbito registrado al referir" (sección 2.3).
2. **Distribuciones y autocorrección:** la corrección conserva las columnas proyectadas del primer intento, así que si este listaba personas, la corrección también. Valorar si las instrucciones de corrección deben recordar la regla de distribuciones, lo que sería un cambio de prompt.
3. **Rankings implícitos:** "en cuáles… más" no aplicó `TOP (10)`. Opción determinista: una comprobación posterior que, ante ORDER BY sin TOP y un resultado truncado, ofrezca el top‑10 en la respuesta.
4. **Restricciones no pedidas:** U-FAMILIAS-TRASLADO y EV-8 muestran que la regla general no basta. Opción: cuando la interpretación declara supuestos, mostrarlos siempre en la respuesta. Hoy depende del modelo de síntesis.
5. **Valores de catálogo en el contexto:** N-URGENTES requiere que el contexto incluya etiquetas de `cat_item` de bajo volumen (vías, orígenes), lo que cambia el contexto A.
6. **Comprobación previa de escritura:** ampliar la expresión para cubrir "Cierra todos los…".

## 9. Archivos

| Archivo | Cambio |
|---|---|
| `scripts/diagnose_territorial.py` | Nuevo: diagnóstico territorial de solo lectura |
| `src/ambiguity.py`, `knowledge/ambiguity_rules.json` | Nuevos: detección contextual de ambigüedades (7.2-1) |
| `src/agent_generator_langchain.py` | Prompt 7.2, herramienta `entregar_sql` con interpretación, versión seleccionable (5.4.1 por defecto en la clase) |
| `src/interpretation.py` | Nuevo: normalización y verificación determinista de la interpretación |
| `src/sql_autocorrection.py` | Cada intento conserva su interpretación |
| `src/multibase_pipeline.py` | Aclaración del glosario antes de generar, interpretación verificada, versiones registradas |
| `src/response_composer.py` | Prompt de respuesta 7.2: alcance del ranking, interpretación cuando aporta, texto determinista de ranking y supuesto |
| `src/chat_contract.py` | Contrato 6.2 (`interpretation`) |
| `src/inference.py` | `SIA_PROMPT_GENERADOR` (7.2 por defecto) y `SIA_ACLARACION_GLOSARIO` |
| `app.py` | Interpretación declarada y regla de ambigüedad en la sección técnica |
| `scripts/conversational_battery.py`, `results/run_paso72.cmd` | Batería conversacional (`references`, `run`, `report`, `rescore`) |
| `tests/test_functional_refinement.py` (nuevo), `tests/pipeline_doubles.py`, `tests/test_app.py`, `tests/test_multibase_pipeline.py`, `tests/test_result_presentation.py` | Pruebas |
| `results/territorial_diagnosis.json`, `results/conversational_battery_references.json`, `results/conversational_battery.json` | Evidencia local (no versionada) |
