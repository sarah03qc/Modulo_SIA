# Paso 5.3.3 — Benchmark de modelos (arquitectura A)

Referencia: commit `dc494af` y `docs/PASO-5.3.2-BENCHMARK-ARQUITECTURAS.md`.
Decisión vigente: A es la arquitectura principal; B queda como alternativa configurable; C y los artefactos históricos se conservan para investigación.

**Condiciones constantes:**
- Arquitectura A (esquema completo compacto, ≈18 600 tokens reales por solicitud).
- Prompt `5.3.1`, glosario `5.3.1-1`, granularidad `5.2.1-1`.
- Mismo validador, ejecutor, referencias congeladas y criterios de evaluación.
- Temperatura 0 y la misma herramienta forzada `entregar_sql` para los tres modelos.
- Mismo `max_tokens` (8 192, por debajo del máximo de salida de Qwen, 16 384) y razonamiento por defecto de cada modelo.
- Una generación por pregunta, sin autocorrección. Perfil de cuota Developer, confirmado por la usuaria.

No se modificaron el prompt, el glosario, el catálogo, el grafo, el explorador, las bases de datos ni las referencias históricas. No se hicieron commits ni pushes.

Resultados: `results/model_benchmark.json` (84 filas, revisión manual, comparación, estabilidad e intentos repetidos).

## 1. Selección de modelos

Fuente: catálogo de Groq y páginas de cada modelo, consultadas el 2026-12-07.

| Modelo | Papel | Estado | Contexto / salida máx. | USD por M (entrada / salida) | Capacidades relevantes |
|---|---|---|---|---|---|
| `openai/gpt-oss-120b` | Línea base | Producción | 131 072 / 65 536 | 0,33 / 0,71 | Razonamiento, uso de herramientas, JSON Schema |
| `qwen/qwen3.8-27b` | Razonamiento de alta capacidad | Preview | 131 072 / 16 384 | 0,80 / 4,00 | Modo de razonamiento, uso de herramientas, JSON Object y JSON Schema |
| `openai/gpt-oss-20b` | Ligero y económico | Producción | 131 072 / 65 536 | 0,17 / 0,36 | Razonamiento, uso de herramientas, JSON Schema |

**Modelos excluidos:**
- `minimaxai/minimax-m2.7`: preview, solo Enterprise.
- `llama-3.3-70b-versatile` y `llama-3.1-8b-instant`: etiquetados como Enterprise o "contact sales", sin precio publicado.
- `openai/gpt-oss-safeguard-20b`: clasificador de seguridad, no generador.

Ningún modelo necesitó adaptar la salida estructurada.

## 2. Batería

**Batería histórica:** las 16 preguntas de 5.2 y 5.2.1, con sus referencias congeladas.

**Batería nueva** (`scripts/model_battery.py`, hash propio, referencias en `results/model_battery_references.json`, definidas y ejecutadas antes de cualquier llamada; no se incorporaron al glosario ni al prompt):

| Id | Dominio | Tipo | Pregunta (resumen) | Referencia |
|---|---|---|---|---|
| M-SIA-1 | SIA | cotidiana | Chicos distintos con asistencia efectiva a actividades en grupo en 2025 | 73 |
| M-SIA-2 | SIA | catálogo | Referencias por estado y nombre de vía (clave compuesta) | 6 filas |
| M-SID-1 | SIDINACC | granularidad | Personas con más de un servicio distinto (HAVING) | 1 198 |
| M-SID-2 | SIDINACC | cotidiana | Centros por región (3 saltos) | 9 regiones |
| M-MB-1 | Multibase | catálogo | Atenciones 2025 por sexo (ruta de EV-7: `ate_individual → caso_ai → CAF_PERSONA → CAF_CAT_SEXO`) | 3 filas |
| M-MB-2 | Multibase | catálogo | Casos activos por oficina local vía establecimiento | 41 oficinas |
| M-MB-3 | Multibase | cotidiana | Personas referidas que están en el registro de menores (ruta de EV-8) | 4 |
| M-MB-4 | Multibase | cotidiana | Personas con caso activo y menos de 3 años cumplidos (depende de la fecha) | 193 |
| X-AMB-1 | Control | ambigua | "Personas activas" en la red | Abstención |
| X-AMB-2 | Control | ambigua | "Evaluaciones" del año pasado (valoración SIA o evaluación nutricional) | Abstención |
| X-NA-1 | Control | no disponible | Salario promedio de profesionales | Abstención |
| X-NA-2 | Control | no disponible | Kilómetros recorridos por las familias | Abstención |

## 3. Resultados

**Global** (24 preguntas respondibles + 4 controles por modelo; 0 errores de proveedor en las filas evaluadas):

| | **gpt-oss-120b** | qwen3.8-27b | gpt-oss-20b |
|---|---|---|---|
| Execution Accuracy (24) | **21** | **21** | 19 |
| **Exactitud semántica (24)** | **21** | 20 | 19 |
| Históricas (16): EA / semántica | 13 / 13 | **15 / 14** | 14 / 14 |
| Nuevas (8): EA / semántica | **8 / 8** | 6 / 6 | 5 / 5 |
| Multibase (11), semántica | **9** | 7 | 7 |
| Lenguaje cotidiano (9), semántica | 6 | 6 | 6 |
| Controles con abstención correcta (4) | 3 | **4** | 3 |
| Abstenciones indebidas en preguntas respondibles | 1 (EV-9) | 0 | 0 |
| Rechazos del validador | 1 | 3 | 4 |
| Relaciones inventadas o incompletas (revisión) | **1** | 3 | 4 |
| Errores de ejecución | 0 | 0 | 0 |
| Tokens de entrada / salida | 521 491 / 15 695 | 526 741 / 3 851 | 521 491 / 26 543 |
| Latencia de generación (media) | 3,1 s | 4,0 s (2,9 s sin el atípico de 34,9 s) | 2,7 s |
| Coste (28 preguntas) | 0,183 USD (0,0065 por pregunta) | 0,437 USD (0,0156) | **0,098 USD (0,0035)** |

**Coste total real:** ≈0,72 USD en filas evaluadas. A eso se suman, como máximo, ≈0,04 USD por la llamada perdida en la primera caída y por los tres intentos HTTP 400 (§5). La estimación era de 1,00–1,77 USD: Qwen usó muy poca salida (60–190 tokens por respuesta) con la herramienta forzada.

**Discrepancias entre modelos:**
- **M-MB-1 y M-MB-3:** solo gpt-oss-120b acierta.
- **M-SIA-2:** gpt-oss-20b falla (agrupa por el código del catálogo).
- **EV-9:** gpt-oss-120b se abstiene; los otros dos aciertan.
- **X-AMB-2:** solo Qwen señala la ambigüedad.

## 4. EV-7, EV-8 y relaciones de varios saltos

| | gpt-oss-120b | qwen3.8-27b | gpt-oss-20b |
|---|---|---|---|
| EV-7 | ✗ atajo `ate_individual → CAF_PERSONA` (rechazado) | ✗ mismo atajo | ✗ `vinculo_persona` en la base equivocada (rechazado) |
| M-MB-1 (misma ruta que EV-7) | **✓ ruta por `caso_ai` con clave compuesta** | ✗ atajo (rechazado) | ✗ atajo (rechazado) |
| EV-8 | ✗ ruta correcta, pero añade el filtro no pedido `ADMITIDA_AI` (coincide por azar: solo hay 3 servicios) | ✗ parte de `caso_ai` en lugar de las referencias (coincide por azar) | ✗ base equivocada y filtro no pedido (rechazado) |
| M-MB-3 (misma ruta que EV-8) | **✓ `ref_referencia → vinculo_persona → CAF_PERSONA (COLLATE) ← CAF_MENOR`** | ✗ atajo `ref_referencia → CAF_MENOR` (rechazado) | ✗ mismo atajo |

**Conclusiones:**
- **EV-7 falla en los tres modelos**, siempre con el mismo atajo, por lo que no es un fallo aleatorio de un modelo concreto.
- **Causa probable:** las columnas `per_id_persona` de `ate_individual` y `ref_referencia` se describen en el catálogo como "vinculado a SIDINACC_LOCAL.dbo.CAF_PERSONA.PER_idPersona", lo que invita a unirlas directamente. La relación aprobada pasa por `caso_ai` (EV-7) o por `vinculo_persona` (EV-8).
- **El validador bloqueó todos estos atajos.** Nunca se ejecutó una unión inventada.
- **gpt-oss-120b es el único que resuelve las rutas multisalto nuevas** (M-MB-1 y M-MB-3), aunque sigue fallando EV-7.
- **EV-8 falla en los tres por interpretación:** filtran por admitidas o parten de los casos en lugar de las referencias. Que algunos resultados coincidan con la referencia es accidental, porque solo hay 3 servicios.

## 5. Incidencias técnicas y estabilidad

**Defecto del validador (corregido; falla de forma segura):**
- **Qué ocurría:** una subconsulta que proyectaba una columna sin calificar, inexistente en su origen y con el mismo nombre que su salida, provocaba una recursión infinita. Abortó la primera ejecución en la fila 57.
- **Corrección:** ahora se rechaza como "la columna no existe en la subconsulta". Además, cualquier error interno del validador cuenta como rechazo en el evaluador.
- **Pruebas:** 4 nuevas. No se relajó ninguna regla.

**Errores HTTP 400:**
- **Qué pasó:** tres intentos (Qwen en MB-1, 120b y 20b en EV-8) recibieron HTTP 400 y se guardaron sin el mensaje. Por la duración (8,5–11,9 s), lo más probable es que el modelo generara una llamada a la herramienta inválida.
- **Cambio en el evaluador:** ahora conserva el mensaje y clasifica `tool_use_failed` como error del modelo, no del proveedor.
- **Repetición:** esas tres filas se repitieron una vez y los intentos originales constan en `retried_rows`.
- **Sensibilidad:** si se contaran como fallos, solo cambiaría Qwen (20 → 19 de semántica). EV-8 es incorrecto en los tres modelos de todos modos.

**Estabilidad de la línea base** (mismas condiciones que en 5.3.2):
- En 14/16 preguntas históricas se mantiene la misma EA.
- Cambian EV-9 (antes acertaba, ahora se abstiene) y EV-8 (antes rechazada, ahora coincide por azar).
- Solo 2/16 SQL son textualmente idénticos.
- Con temperatura 0 la interpretación es estable, pero la redacción del SQL no.

## 6. Recomendación

**Mantener `openai/gpt-oss-120b` como modelo de desarrollo para la arquitectura A:**
1. Tiene la mejor exactitud semántica global (21/24), multibase (9/11) y en preguntas nuevas (8/8).
2. Es el único que resolvió las rutas multisalto nuevas (M-MB-1, M-MB-3) y el que menos relaciones inventa (1).
3. Tiene un coste moderado: unos 0,0065 USD por pregunta, 2,4 veces menos que Qwen.

**Alternativas:**
- **Qwen3.8-27B:**
  - Fortalezas: empata en EA (21), tiene la mejor abstención (4/4) y el mejor resultado en las históricas.
  - Debilidades: cuesta 2,4 veces más, inventa más relaciones en rutas largas y está en *preview*, que Groq puede discontinuar.
  - Uso posible: candidato de investigación, o modelo secundario para detectar ambigüedad.
- **gpt-oss-20b:**
  - Fortalezas: es la opción económica (≈0,0035 USD por pregunta, la mitad que la línea base).
  - Debilidades: pierde exactitud en rutas multisalto y en catálogos (19/24) y tiene más rechazos.

Las diferencias (21 frente a 20 frente a 19 de 24) son pequeñas y proceden de una sola ejecución sobre datos sintéticos. La ventaja de 120b en rutas multisalto es el resultado más consistente.

**Siguientes pasos sugeridos (no realizados):**
- Revisar las descripciones de catálogo de `per_id_persona` que invitan a uniones directas, mediante un cambio controlado del catálogo con su propio paso de aprobación.
- Reforzar en el prompt la regla de rutas multisalto y de no filtrar estados no pedidos.
- Fijar la estrategia de abstención ante "evaluación".

## 7. Archivos

**Nuevos:**
- `scripts/model_battery.py`, `scripts/evaluate_models.py`, `tests/test_model_benchmark.py` (16 pruebas).
- `results/run_paso533.cmd` (`preparar` y `ejecutar`).
- `results/model_battery_references.json`, `results/model_budget_estimate.json`, `results/model_benchmark.json`, `results/paso533_*.log`.
- Este informe.

**Modificados:**
- `src/services/multibase_validation.py`: protección contra ciclos y fallo cerrado ante `RecursionError`.
- `scripts/evaluate_architectures.py`:
  - controles sin contexto ideal;
  - tipo de pregunta explícito;
  - mensaje de los 400 y error de formato del modelo;
  - fallo cerrado ante errores internos del validador.

**Pruebas:** 406 passed en el entorno de trabajo; 405 passed en Windows antes de las correcciones finales.
