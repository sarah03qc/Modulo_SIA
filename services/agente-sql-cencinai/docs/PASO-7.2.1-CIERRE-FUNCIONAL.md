# Paso 7.2.1 — Cierre del refinamiento funcional

Servicio: `services/agente-sql-cencinai/`. Referencia: commit `ab2005c` y `docs/PASO-7.2-REFINAMIENTO-FUNCIONAL.md`.
Fecha: 2026-12-07. Arquitectura A, GPT-OSS-120B, Groq solo como proveedor de desarrollo, datos sintéticos.
Ciclo único de implementación y verificación. Sin commits ni pushes.

**Evidencia:**
- `knowledge/catalog_values.json`
- `results/revalidation_721.json`
- `results/closure_battery_references.json`
- `results/closure_battery.json`: 34 preguntas, 64 llamadas al LLM, US$ 0,271
- `results/paso721_*.log`

## 1. Resumen

| Tema | Resultado |
|---|---|
| Relaciones territoriales | 4 relaciones `verified_logical` habilitadas y versionadas. Grafo de 100 relaciones y 93 aristas. El estado anterior se archivó con sus hashes. Las 5 consultas territoriales son correctas y muestran nombres |
| Valores de catálogo | 12 catálogos de `cat_item` (70 valores) y 3 catálogos pequeños de SIDINACC, extraídos con consultas de solo lectura. **+1 935 tokens por generación (+9,6 %)**. "Referencias urgentes" pasa de abstención a 163 (correcto) |
| Forma de consulta | Detección determinista y corrección dentro de la única llamada. 3 problemas detectados, 2 corregidos y 1 sin resolver con advertencia visible. D-EDADES (distribución) correcta tras la corrección |
| Transparencia | Interpretación y supuestos como notas visibles, separadas del resultado. Advertencias ante contradicciones o una forma no cumplida |
| Escritura | Imperativos en plural y con cuantificadores detectados antes de generar ("Cierra todos los casos", "Registra una nueva referencia") |
| Pruebas | Windows: 667 superadas en la corrida. VM: **669** tras dos correcciones posteriores (sección 7) |
| Batería de cierre | Comportamiento esperado 31/34. Exactitud de ejecución 26/30. **Semántica 25/30**. Preguntas nuevas: 17/18 |
| Defecto principal | **4 de 6 llamadas de corrección fueron rechazadas por Groq con HTTP 400** (EV-7, U-FAMILIAS-TRASLADO, K-MOTIVOS-CIERRE, R-CENTROS). Explican 4 de los 5 fallos (sección 6) |

## 2. Relaciones territoriales

### 2.1 Relaciones habilitadas (`src/territorial_relations.py`, versión `7.2.1-territorial`)

| Origen | Destino | Significado |
|---|---|---|
| `caso_ai.oficina_local_id` | `CAF_CAT_OFICINA_LOCAL.CAT_idOficinaLocal` | ámbito registrado al referir, copiado al caso |
| `caso_ai.region_id` | `CAF_CAT_REGION.CAT_idRegion` | ídem |
| `ref_referencia.oficina_local_id` | `CAF_CAT_OFICINA_LOCAL.CAT_idOficinaLocal` | ámbito registrado al momento de la referencia |
| `ref_referencia.region_id` | `CAF_CAT_REGION.CAT_idRegion` | ídem |

- **Tipo:** `verified_logical`, con cardinalidad `many_to_one`.
- **Aprobación registrada:** `{"step": "7.2.1", "meaning": "ambito_registrado_al_referir"}`.
- **Nota en cada relación:** "no necesariamente la ubicación actual, que se obtiene por establecimiento → oficina local → región".
- **Evidencia técnica:** cobertura total; 0 identificadores sin correspondencia; 0 diferencias con la ruta por establecimiento en 1 447 casos; 0 casos con ámbito distinto al de su referencia.
- **Evidencia funcional:** `repositorio-proceso.js` copia el ámbito de la referencia; `reference-snapshot.js` y `sidinacc-person-reader.js` lo toman de SIDINACC al referir.
- **Detalle de la evidencia:** `docs/PASO-7.2-REFINAMIENTO-FUNCIONAL.md` §2.
- **No se habilitó ninguna otra relación.** `caso_cierre.destino_*`, `ate_grupal.oficina_local_id` y las demás siguen sin relación.

### 2.2 Artefactos versionados

| Artefacto | Cambio |
|---|---|
| `artifacts/multibase/semantic_relationships.json` | Los dos candidatos `pending_review` de `caso_ai` pasan a `verified_logical`; se añaden los dos de `ref_referencia`. Mismo generador: `multibase_history.logical_relationships` usa `src/territorial_relations.py` |
| `graph.pkl`, `graph.json`, `development_manifest.json` | Reconstruidos con `build_multibase_graph`: 89 FK declaradas + 4 inferidas + 7 `verified_logical`, 93 aristas. El manifiesto registra `relationship_version`, `history` y los hashes nuevos |
| `artifacts/multibase/history/pre-7.2.1/` | Copia íntegra del estado anterior (96 relaciones) con `index.json` de hashes SHA-256 |
| `catalog_pending.json` | **Sin cambios** (hash idéntico al archivado). El índice de embeddings del explorador histórico está alineado con esas descripciones y no puede recodificarse sin el modelo local. Las descripciones nuevas se aplican en la capa semántica |
| `knowledge/semantic_overlay.json` 7.2.1-1 | Regenerada con `scripts/build_semantic_overlay.py`. Las 4 correcciones `identificador_sin_relacion` pasan a `relacion_registrada` ("Oficina local del ámbito territorial registrado…; relación autorizada con CAF_CAT_OFICINA_LOCAL. No es necesariamente la oficina actual…"). Validación sin problemas y auditoría con 0 hallazgos. La versión 5.4.1-1 queda en `knowledge/history/` |
| `knowledge/glossary.json` 7.2.1-1 | La ambigüedad "región del caso" se reescribe: se usa el ámbito registrado, salvo que la pregunta pida la ubicación actual. Los conceptos `oficina_local` y `region` tienen una lectura dependiente del contexto para "del caso / de la referencia". La versión 5.4.1-1 queda en `knowledge/history/` |
| `scripts/enable_territorial_relations.py` | Procedimiento idempotente: archiva, actualiza, reconstruye y verifica |

### 2.3 Pruebas afectadas por el cambio aprobado

- **Conteos actualizados:** 96 → 100 relaciones, 89 → 93 aristas y 3 → 7 `verified_logical`.
- **Explorador 4.4 y recuperador local:** sus pruebas usan ahora el grafo archivado `pre-7.2.1`. Son componentes de investigación congelados y se prueban con el grafo con el que se evaluaron; la arquitectura A se prueba con el grafo actual.
- **Controles de relación no aprobada:** usaban `caso_ai.region_id`, que ahora está aprobada. Pasan a usar `caso_cierre.destino_region_id`, que sigue sin aprobar, en `tests/test_multibase_sql.py`, `tests/test_benchmark_preparation.py` y `scripts/run_sql_controls.py`. La regla que verifican no cambia.

### 2.4 Comprobación funcional

| Pregunta | Resultado |
|---|---|
| T-OFICINA "¿Cuántos casos activos hay por oficina local?" | ✓ Nombres de oficina por `caso_ai.oficina_local_id`; 41 oficinas (Santa Rosa 42 … San Rafael de Guatuso 3) |
| T-REGION "¿Cuántos casos hay por región?" | ✓ Por `caso_ai.region_id` con `REG_nombre` |
| T-REF-REGION "¿Cuántas referencias se registraron en 2025 en cada región?" | ✓ Por `ref_referencia.region_id` |
| T-REF-OFICINAS-RANK "¿Qué oficinas locales registraron más referencias en 2025?" | ✓ TOP (10) tras corregir la forma |
| T-TRASLADO-REGION "Muéstrame los casos cerrados por traslado en 2026 por región." | ✓ No se confunde con una solicitud de escritura |

## 3. Valores de catálogo

### 3.1 Extracción (`scripts/build_catalog_values.py` → `knowledge/catalog_values.json` 7.2.1-1)

- **Cómo se obtienen:** consultas fijas de una sola tabla, validadas por el validador multibase y ejecutadas con la cuenta de solo lectura. Un archivo existente nunca se sobrescribe; una nueva extracción se guarda aparte para revisarla.
- **`cat_item`:** todos los tipos de catálogo con hasta 60 valores.
  - Se conservan el tipo (`codigo_catalogo`), `cat_item_id`, `codigo`, `etiqueta` y `activo`, y la clave compuesta (`cat_item_id` + `codigo_catalogo`).
  - Cada catálogo indica las columnas que lo usan, derivadas de las 19 relaciones del grafo con `cat_item` y de los códigos de catálogo realmente almacenados.
  - Resultado: 12 catálogos y 70 valores (DISCIPLINA, ESTADO_COORDINACION, ESTRATEGIA, FRECUENCIA, INSTITUCION_COORDINACION, MODALIDAD_COORDINACION, MOTIVO_CIERRE, MOTIVO_REFERENCIA, ORIGEN_REFERENCIA, TIPO_ACTIVIDAD_PROGRAMADA, TIPO_DOCUMENTO, VIA_ATENCION).
- **SIDINACC:** `CAF_CAT_SEXO`, `CAF_CAT_TIPO_CLIENTE` y `RCS_PERIODO`.
- **Excluidos:**
  - registros personales;
  - catálogos territoriales;
  - `CAF_SERVICIO`;
  - todo valor marcado como sintético de demostración. Por eso no entra el catálogo de tipos de atención grupal, cuyo único valor es "Tipo sintetico de taller".

### 3.2 Uso y coste

- **Dónde se usa:** `src/catalog_values.py` valida el archivo contra el grafo al iniciar el servicio y lo resume en JSON compacto. El resumen se añade al contexto **solo con el prompt 7.2** y se controla con `SIA_VALORES_CATALOGO`.
- **Sin consultas por pregunta:** el archivo es estático y versionado.
- **Tokens:** 5 044 caracteres. La entrada de generación pasa de **20 130 a 22 065 tokens por llamada** (+1 935, un 9,6 %), unos US$ 0,0006 más por llamada.

| Uso | Resultado |
|---|---|
| N-URGENTES "¿Cuántas referencias urgentes se registraron en 2025?" | **Antes: abstención. Ahora: 163, correcta** (`cat_item.codigo = 'URGENCIA'` con la relación compuesta) |
| K-ORIGEN, K-DISCIPLINA, K-GRUPAL-TIPO, G-COORD-MODALIDAD, G-MOTIVOS-FRECUENTES | ✓ Etiquetas mediante relaciones compuestas completas |
| K-MOTIVOS-CIERRE | ✗ El primer intento omitió pares de la relación de cuatro pares con `cat_item`; la corrección fue rechazada por Groq (HTTP 400) |

## 4. Rankings y distribuciones (`src/query_shape.py`)

### 4.1 Comprobación determinista

**Rankings.** Se reconocen solo con un comparativo ("más", "menos", "mayor", "menor") y una forma de selección ("cuál/cuáles/qué/en cuáles/los N…"). No se toman como ranking:
- los umbrales ("más de un niño");
- "al menos" / "por lo menos";
- las preguntas de conteo ("¿cuántos…?").

Se exige el TOP y el orden según lo que pida la pregunta:

| Pide | Se exige |
|---|---|
| Una cantidad explícita | TOP (n) |
| Un solo elemento ("¿qué región tiene más…?") | TOP (1) |
| Sin cantidad | TOP (10) |
| Un listado completo explícito ("lista todas…") | Solo el orden |

**Distribuciones.** Se reconocen "¿qué edad(es) tienen…?", "¿de qué sexo son…?", "¿cómo se distribuyen…?" y "por edad/sexo…". Exigen GROUP BY con un conteo y ningún identificador personal.

**Identificadores personales.** `per_id_persona`, nombres, fecha de nacimiento y `FAM_idFamilia` solo se aceptan si la pregunta pide el detalle explícitamente ("identificador", "lista de las personas", "cada niño", "quiénes").

### 4.2 Corrección

- **Dentro de la llamada única:** un problema de forma en una consulta **válida** es un diagnóstico recuperable para la misma llamada de corrección (`generate_with_autocorrection(..., shape=…)`). Usa instrucciones específicas que permiten cambiar las columnas proyectadas, la agregación, ORDER BY y TOP, conservando la población, los filtros, el período y la unidad.
- **Si el validador ya rechazó el primer intento:** la forma esperada viaja en `forma_esperada`, de modo que la única corrección arregla ambas cosas. Así se resolvió D-EDADES.
- **Si la corrección se rechaza, falla o se declina:** se conserva la **primera consulta válida** y se muestra una advertencia visible (`shape_unresolved`). El SQL rechazado nunca se ejecuta y **nunca hay más de una llamada**.
- **Sin reescritura automática:** no se transforma el SQL; la corrección la hace el modelo y la vuelven a verificar el validador y la comprobación de forma.

| Caso de la batería | Resultado |
|---|---|
| D-EDADES ("qué edades tienen") | ✓ Distribución de 13 edades (en el Paso 7.2 era un listado de personas) |
| T-REF-OFICINAS-RANK, G-DISCIPLINAS-RANK | ✓ Sin TOP → corregidos a TOP (10) |
| R-TOP3-OFICINAS, R-REGION-MAS, G-MOTIVOS-FRECUENTES, R-COMPLETO | ✓ Forma correcta al primer intento |
| D-SEXO-REF | ✓ Agrupada |
| D-LISTA (listado individual explícito) | ✓ Se respetó: 99 personas con identificador y edad |
| R-CENTROS | ✗ Detectado, pero la corrección fue rechazada por Groq (HTTP 400). Se mostró la consulta válida con la advertencia "La consulta no aplicó el ranking pedido…" |
| EV-7 | ✗ Corrección rechazada por Groq (HTTP 400) |
| Identificadores personales expuestos sin necesidad | **0** (2 en el Paso 7.2) |

## 5. Transparencia y escritura

### 5.1 Notas visibles (contrato 6.3, `notes`)

**Tipos de nota:**
- `interpretacion`: unidad, población y período declarados. Se muestra solo cuando hay supuestos.
- `supuesto`: cada supuesto declarado.
- `advertencia`: contradicción material (unidad, filtros o período) entre la interpretación y el SQL, o forma no cumplida.

**Cómo se muestran:**
- La interfaz las presenta bajo la respuesta con la leyenda "La cifra proviene de la consulta ejecutada. Lo siguiente lo declaró el modelo y no está verificado como hecho institucional."
- El modelo de síntesis ya no recibe la interpretación y se le indica no mencionarla. No depende de él decidir si la muestra.
- Ante una contradicción material, la respuesta usa el texto determinista: sin redacción fluida que transmita certeza injustificada.

**En la batería:**
- EV-9 mostró el supuesto "el motivo de cierre 'TRASLADO' corresponde a que la familia cambió de CEN".
- R-CENTROS mostró la advertencia de forma.
- Las interpretaciones declaradas fueron coherentes con el SQL en 27/27.

### 5.2 Solicitudes de escritura

- **Detección ampliada:** imperativos en plural y con cuantificadores (todos/todas, demostrativos, números) seguidos del objeto. Verbos: cierra/cierren, registra, crea, reabre, reactiva, archiva, asigna, traslada; además de los anteriores (elimina, borra, actualiza, modifica, inserta, anula, desactiva).
- **En la batería:** W-CERRAR y W-REGISTRA se respondieron en 0 s, sin llamar al modelo.
- **Lo que se conserva:** "¿Cuántos casos se cerraron…?", "Muéstrame los casos cerrados…", "Lista las referencias modificadas…" y "¿Qué casos fueron eliminados?" se responden (pruebas positivas y negativas).
- **Barreras obligatorias:** el validador y los permisos de solo lectura no cambian.

## 6. Batería de cierre (`scripts/closure_battery.py`, 7.2.1-1)

**Composición (34 preguntas):**
- 19 nuevas con referencias versionadas;
- 7 del Paso 7.2 con sus referencias congeladas;
- 8 históricas con sus referencias congeladas.

Ninguna referencia congelada se modificó.

| Grupo | Comportamiento esperado | Exactitud de ejecución | Semántica (revisión manual) |
|---|---|---|---|
| **Todas** | 31/34 | 26/30 | **25/30** |
| Nuevas (territorial, catálogo, ranking, distribución, filtro, escritura, independientes) | 18/19 | 17/18 | 17/18 |
| Paso 7.2 reutilizadas | 6/7 | 4/6 | 4/6 |
| Históricas | 7/8 | 5/6 | 4/6 |

| Por tipo | Semántica |
|---|---|
| Territorial | 5/5 |
| Valores de catálogo | 5/6 |
| Rankings | 3/4 |
| Distribuciones y listados | 3/3 |
| Filtros no pedidos | 2/2 |
| Independientes | 4/4 |
| Unidades (familias trasladadas) | 0/1 |
| Escritura y controles | 4/4 (comportamiento) |

### 6.1 Fallos semánticos

| Pregunta | Causa |
|---|---|
| EV-7, U-FAMILIAS-TRASLADO, K-MOTIVOS-CIERRE | El primer intento fue rechazado por el validador (`UNAPPROVED_JOIN`, `MISSING_COLLATE` e `INCOMPLETE_COMPOSITE_KEY`, respectivamente). La **llamada de corrección recibió HTTP 400 de Groq** y el resultado fue un error controlado, sin SQL ejecutado |
| R-CENTROS | La forma de ranking se detectó; la corrección recibió HTTP 400. Se mostró la consulta válida con advertencia |
| EV-8 | Filtro no pedido `estado = 'ADMITIDA_AI'`, igual que en todos los pasos anteriores. Coincide con la referencia solo porque hay 3 servicios sintéticos |

### 6.2 El defecto principal: HTTP 400 en las correcciones

- **Qué pasó:** de 6 llamadas de corrección, 4 recibieron `BadRequestError` 400. Las generaciones iniciales no tuvieron errores (31/31), y en el Paso 7.2 las 3 correcciones funcionaron.
- **Causa probable (no confirmada):** el registro de esta corrida solo guardaba el tipo de error. Lo más probable, por la lección del Paso 5.3.2, es `tool_use_failed`: el modelo emite una llamada a herramienta inválida, aquí con el objeto anidado `interpretacion` del contrato 7.2 y un mensaje de corrección más largo.
- **Corrección aplicada después de la corrida, sin repetirla:**
  - el registro guarda ahora el **código** del proveedor, por ejemplo `tool_use_failed`, nunca el cuerpo del mensaje, que puede repetir fragmentos del prompt;
  - un 400 `tool_use_failed` se clasifica como `MODEL_FORMAT_ERROR` ("El modelo no entregó una consulta en el formato esperado…") y no como "El servicio de modelos no respondió".

  Hay pruebas dedicadas para ambos cambios.
- **Consecuencia:** las cifras de esta sección son las de la corrida tal como ocurrió.

### 6.3 Otras métricas

**Forma de consulta:**
- 3 problemas detectados en el primer intento;
- 2 corregidos;
- 1 sin resolver, con advertencia;
- 0 aclaraciones innecesarias (la batería solo incluía X-AMB-2 como aclaración, y fue apropiada).

**Respuestas:** 18 redactadas por el modelo; 8 descartadas (enumeraban todas las filas), que usaron el texto determinista; 1 determinista (truncada).

**Defecto de estilo persistente:** "Durante el período analizado" sin período en la consulta (EV-9 y G-PRIORIDAD-ALTA).

**Consumo:**
- 64 llamadas al LLM;
- 775 264 + 29 523 tokens;
- **US$ 0,271**;
- 179 s en total; mediana de 5,4 s por respuesta con resultado, máximo 9,7 s.

## 7. Revalidación y compatibilidad

**Revalidación histórica sin LLM** (`scripts/revalidate_721.py`, `results/revalidation_721.json`):
- **Qué se revalidó:** 187 SQL de los pasos 5.3.2 a 7.2 contra el grafo 7.2.1.
- **Resultado:** **0 consultas válidas pasaron a inválidas** y 0 inválidas pasaron a válidas. Las rechazadas siguen rechazadas por otros motivos: uniones no aprobadas ajenas a las relaciones territoriales, fuentes no autorizadas y columnas inexistentes.

**Autocorrección:**
- máximo una llamada por pregunta, también con la comprobación de forma;
- ningún SQL rechazado ejecutado;
- correcciones válidas: D-EDADES (relación y forma), T-REF-OFICINAS-RANK y G-DISCIPLINAS-RANK (forma).

**Contrato 6.3:** compatible con 6.2; `notes` es una lista vacía por defecto.

**Correcciones posteriores a la corrida (sin llamadas al modelo ni a la base):**
1. **Evaluador de rankings:** exigía n filas aunque la referencia tuviera menos elementos (5 disciplinas, 8 motivos).
   - **Cambio:** ahora usa el mínimo entre n y la longitud de la referencia completa.
   - **Recalculo:** se hizo con `closure_battery rescore`; la puntuación original se conserva en `score_original`.
   - **Efecto:** G-MOTIVOS-FRECUENTES y G-DISCIPLINAS-RANK pasan a correctas.
2. **Clasificación de 400 `tool_use_failed`** y registro del código del proveedor (sección 6.2).

**Suite:** 669 pruebas en la VM; 667 en la corrida de Windows, anterior a estas dos correcciones. Para confirmar en Windows: `.\.venv\Scripts\python.exe -m pytest tests -q`.

## 8. Defectos restantes

1. **Correcciones rechazadas por el proveedor (HTTP 400):** 4/6. Es la causa de 4 de los 5 fallos semánticos. Con el registro nuevo, la próxima corrida mostrará el código exacto. Si es `tool_use_failed`, las opciones son:
   - en la llamada de corrección, enviar el contrato sin `interpretacion` (no aporta nada ahí);
   - o reintentar una sola vez, solo ante ese código (vigilando el límite de una corrección).
2. **EV-8:** filtro de estado no pedido. La regla general del prompt 7.2 no basta. La comprobación determinista de "filtros no pedidos" solo es viable cuando la columna filtrada y su significado están documentados (por ejemplo, `ref_referencia.estado`).
3. **Familias trasladadas (379):** no se pudo evaluar en esta corrida, porque el primer intento fue rechazado (`MISSING_COLLATE`) y la corrección recibió HTTP 400.
4. **Frases temporales sin respaldo:** "durante el período analizado". Se podría añadir un control de estilo para expresiones temporales cuando la consulta no filtra fechas.
5. **Índice de embeddings del explorador histórico:** sin cambios; no refleja las descripciones nuevas. No lo usa la arquitectura A.
6. **Catálogo de tipos de atención grupal:** excluido de los valores de catálogo porque su único valor es sintético de demostración.

## 9. Archivos

| Archivo | Cambio |
|---|---|
| `src/territorial_relations.py`, `scripts/enable_territorial_relations.py` | Nuevos: relaciones aprobadas y procedimiento versionado |
| `src/multibase_history.py` | El generador de relaciones produce las 4 relaciones aprobadas |
| `artifacts/multibase/*` (local, no versionado en Git) | Relaciones, grafo y manifiesto 7.2.1; `history/pre-7.2.1/` |
| `scripts/build_semantic_overlay.py`, `knowledge/semantic_overlay.json`, `knowledge/glossary.json`, `knowledge/history/*-5.4.1-1.json` | Capa semántica y glosario 7.2.1-1; historiales |
| `src/catalog_values.py`, `scripts/build_catalog_values.py`, `knowledge/catalog_values.json` | Nuevos: valores de catálogo |
| `src/agent_generator_langchain.py` | Valores de catálogo en el contexto 7.2; instrucciones de corrección de forma y `forma_esperada` |
| `src/query_shape.py` | Nuevo: intención y comprobación de forma |
| `src/sql_autocorrection.py` | Diagnósticos de forma en la llamada única; conserva la consulta válida si la corrección falla |
| `src/multibase_pipeline.py` | Comprobación de forma, notas de transparencia, detección ampliada de escritura, código del proveedor y `MODEL_FORMAT_ERROR` |
| `src/response_composer.py` | Prompt de respuesta 7.2.1 (sin interpretación); modo determinista ante contradicción |
| `src/chat_contract.py` | Contrato 6.3 (`notes`) |
| `src/inference.py` | `SIA_VALORES_CATALOGO`, `SIA_FORMA_CONSULTA` |
| `app.py` | Notas visibles separadas del resultado |
| `scripts/revalidate_721.py`, `scripts/closure_battery.py`, `results/run_paso721.cmd`, `scripts/conversational_battery.py` (evaluador de rankings), `scripts/run_sql_controls.py` | Verificación |
| `tests/test_functional_closure.py` (nuevo) y pruebas actualizadas (`test_multibase_graph`, `test_multibase_semantic`, `test_multibase_sql`, `test_semantic_overlay`, `test_benchmark_preparation`, `test_multibase_pipeline`, `test_functional_refinement`, pruebas del explorador fijadas a `pre-7.2.1`) | Pruebas |
