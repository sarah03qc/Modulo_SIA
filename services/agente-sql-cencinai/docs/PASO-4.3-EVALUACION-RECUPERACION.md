# Paso 4.3 — Evaluación de la recuperación semántica local

Fecha: 2026-12-05. Base: commit `3966168`. Experimento sin llamadas a LLM (0 llamadas a Groq),
sin cambios en el explorador operativo, el catálogo, el grafo ni los embeddings.

- Script: `scripts/evaluate_local_retrieval.py` · Pruebas: `tests/test_local_retrieval_evaluation.py` (21)
- Resultados: `results/local_retrieval_evaluation.json` (detalle por pregunta, estrategia, K y camino)
- Reproducción (PowerShell, desde `services/agente-sql-cencinai`):
  `$env:PYTHONHASHSEED=0; .\.venv\Scripts\python.exe -m pytest tests/test_local_retrieval_evaluation.py -q; .\.venv\Scripts\python.exe -m scripts.evaluate_local_retrieval`

## 1. Preguntas y criterios

24 preguntas: 6 SIA, 6 SIDINACC, 8 multibase, 2 ambiguas, 2 no disponibles. 9 son de desarrollo
(las del paso 4; MB-1 con su redacción vigente) y 15 son nuevas. Las expectativas se definieron
desde el catálogo y el grafo antes de ejecutar el recuperador, y el script verifica que cada
entidad, columna y relación exista.

| Tipo | Preguntas | Complejidad |
|---|---|---|
| SIA | SIA-1*, SIA-2*, SIA-3 vía de ingreso, SIA-4 disciplinas por nombre (clave compuesta), SIA-5 cierres por traslado, SIA-6 estrategias de planes vigentes (4 entidades) | 4 simples, 1 media, 1 compleja |
| SIDINACC | SID-1*, SID-2*, SID-3 menores por sexo (1 de 4 FK correcta), SID-4 evaluaciones por período, SID-5 servicios por mes, SID-6 establecimientos por oficina | 2 simples, 3 medias, 1 compleja |
| Multibase | MB-1*, MB-2*, MB-3*, MB-4 año de nacimiento (COLLATE), MB-5 servicios de personas referidas (2 intermedias), MB-6 casos con evaluación nutricional, MB-7 atenciones por oficina del establecimiento, MB-8 cierres por traslado por sexo | 3 medias, 5 complejas |
| Ambiguas / no disponibles | AMB*, AMB-2 "casos en la región este año"; NO*, NO-2 funcionarios y salarios | solo se registran |

\* desarrollo.

Cada pregunta respondible define:

- **Entidades indispensables:** las que aportan columnas de la respuesta.
- **Columnas indispensables.**
- **Relaciones:** con discriminador de columna cuando varias unen el mismo par.
- **Intermedias:** solo conectan.
- **Alternativas válidas:** p. ej. `caso_lista_establecimiento` en SIA-1.
- **Opcionales aceptables:** p. ej. `cat_item` para etiquetas, `vinculo_persona` como ruta alternativa.
- **Bases requeridas.**

Métricas:

- **P@K:** sobre entidades relevantes (indispensables, intermedias, alternativas y aceptables).
- **R@K:** sobre las indispensables, tomando la mejor alternativa.
- **F1@K.**
- **Cobertura completa:** R@K = 1.
- **Coincidencia exacta:** top-|E| igual a un conjunto válido. Se informa como métrica independiente.
- **Recall de columnas.**
- **Métricas de grafo:** se pasa el top-K por `prepare_multibase_context`, la preparación operativa, sin modificarla.

## 2. Comparación de las cuatro estrategias (20 preguntas respondibles)

| Estrategia | P@6 | R@6 | F1@6 | Completa@6 | Completa@10 | Exacta | Completa con grafo @6 | Relaciones @6 | Intermedias @6 | Tokens contexto @6 | ms locales |
|---|---|---|---|---|---|---|---|---|---|---|---|
| A vectorial actual (máx.) | 0,28 | 0,75 | 0,39 | 50 % | 65 % | 35 % | 70 % | 0,59 | 0,60 | 2 541 | 1,7 |
| **B léxica (BM25)** | **0,35** | **0,90** | **0,48** | **75 %** | **90 %** | 40 % | **90 %** | **0,89** | **0,90** | 2 845 | 1,7 |
| C híbrida RRF(A,B) | 0,34 | 0,85 | 0,46 | 65 % | 75 % | **45 %** | 75 % | 0,78 | 0,90 | **2 347** | 3,5 |
| D C + columnas | 0,33 | 0,83 | 0,45 | 65 % | 80 % | 35 % | 75 % | 0,70 | 0,80 | 2 421 | 4,4 |

Recall de columnas (fracción de columnas indispensables en el ranking):

| Ranking de columnas | @5 | @10 | @20 |
|---|---|---|---|
| Vectorial (embeddings de columna existentes) | 0,23 | 0,32 | 0,45 |
| Léxico BM25 | **0,51** | **0,68** | **0,84** |
| D: fusión RRF vectorial + léxica | 0,35 | 0,49 | 0,70 |

Señales actuales por separado (R@6 / completa@6): tabla 0,70 / 50 %, columna 0,51 / 30 %,
ejemplo 0,73 / 50 %, máximo (A) 0,75 / 50 %. La codificación de la pregunta cuesta unos 300 ms;
el ranking de cualquier estrategia cuesta menos de 5 ms.

## 3. Resultados por dominio y nivel

| Dominio | Estrategia | R@3 | R@6 | R@10 | Completa@6 | Completa con grafo @6 | Completa con grafo @10 |
|---|---|---|---|---|---|---|---|
| SIA (6) | A / B / C / D | 0,75 / 0,88 / 0,88 / 0,88 | 0,88 en todas | 0,88 / 0,92 / 0,96 / 0,88 | 67 % en todas | 83 % en todas | 83 / 100 / 83 / 100 % |
| SIDINACC (6) | A / B / C / D | 0,83 / 0,92 / 1,00 / 1,00 | 0,92 / 1,00 / 1,00 / 1,00 | 1,00 en todas | 83 / 100 / 100 / 100 % | 83 / 100 / 100 / 100 % | 100 % en todas |
| Multibase (8) | A / B / C / D | 0,48 / 0,46 / 0,58 / 0,60 | 0,54 / **0,83** / 0,71 / 0,67 | 0,71 / **0,96** / 0,77 / 0,85 | 12 / **62** / 38 / 38 % | 50 / **88** / 50 / 50 % | 75 / 88 / 62 / 75 % |

Variables de control:

- **Solapamiento con ejemplos del catálogo.** SID-1, SID-2, SID-5 y SID-6 tienen un Jaccard de 0,50–0,67 con un ejemplo del catálogo. Las cuatro estrategias las resuelven al 100 %. En las otras 16 preguntas, A llega a R@6 = 0,69 y 62,5 % de cobertura con grafo, y B a 0,87 y 87,5 %.
- **Desarrollo frente a nuevas (cobertura con grafo @6).** En las 7 de desarrollo, A y B obtienen 85,7 %. En las 13 nuevas, A obtiene 61,5 % y B 92,3 %. La ventaja de B no proviene de las preguntas usadas durante el desarrollo.

## 4. Análisis de errores

- **La señal de ejemplos domina la combinación actual.** Origina el 70,8 % de las entidades del top-6 de A, pero solo el 24,7 % de ellas es relevante, frente al 57,9 % de las que aporta la señal de tabla y el 15 % de la de columna. Las preguntas de ejemplo comparten la forma "¿Cuántas personas…?", lo que premia la similitud sintáctica. Por eso `CAF_MENOR` o `CAF_EVALUACION_MENOR` aparecen como ruido en el top-3 de A en 12 de las 20 preguntas.
- **Los embeddings de columna recuperan mal los atributos.** Su recall de columnas@5 es 0,23 (0,07 en multibase), y como señal de entidad completa solo el 30 % de las preguntas. Por eso D no mejora a C: la fusión diluye el ranking léxico de columnas, que sí es bueno (0,51@5).
- **Las preguntas multibase son las más difíciles.** A completa solo el 12,5 % a K=6. El concepto de la otra base suele quedar fuera: `CAF_PERSONA` en MB-1, `CAF_CAT_REGION` en MB-2, `RCS_ESTABLECIMIENTO` en MB-3, `ate_individual` en MB-7 y `caso_cierre` en MB-8.
- **MB-1:** A sitúa `vinculo_persona` (tabla), `caso_ai`, `CAF_MENOR` y `CAF_CAT_SEXO` (ejemplos) por delante de `CAF_PERSONA`, que queda fuera del top-10. Solo entra al contexto como intermedia de un camino irrelevante (`caso_ai → CAF_PERSONA → CAF_MENOR`). B la recupera directamente en la posición 6 y encuentra las dos columnas indispensables en su top-5.
- **MB-2:** ninguna estrategia la completa a K=6. "Región" atrae columnas SIA (`caso_ai.region_id`, `caso_lista_establecimiento.region_id` y la instantánea `ref_contexto.region_nombre`) que no tienen relación con `CAF_CAT_REGION` en el grafo. B encuentra `REG_nombre` (columnas@10 = 1,0) pero deja la entidad en la posición 8. Es en parte un límite del grafo: `caso_ai.region_id` no tiene relación modelada.
- **Fallo común en SIA-6:** el catálogo de etiquetas `cat_item` (clave compuesta) solo aparece entre las primeras 10 posiciones con B (posición 7).

## 5. Ruido de los caminos del grafo

Valores por pregunta en el conjunto de las 20 respondibles. Un camino es *pertinente* si todos sus nodos son relevantes y cada tramo es una relación esperada; nunca se juzga solo por su longitud.

| Estrategia | Caminos pertinentes @6 | Caminos redundantes @6 | Relaciones ruido @6 / @10 | Entidades extra @6 / @10 | Tokens @6 / @10 |
|---|---|---|---|---|---|
| A | 0,05 | 2,15 | 4,3 / 9,0 | 5,4 / 9,6 | 2 541 / 4 136 |
| B | 0,10 | 3,30 | 3,0 / 6,9 | 6,0 / 9,5 | 2 845 / 4 002 |
| C | 0,00 | 1,50 | 4,3 / 9,1 | 5,0 / 9,7 | 2 347 / 4 058 |
| D | 0,05 | 1,85 | 4,6 / 8,8 | 5,1 / 9,8 | 2 421 / 4 045 |

- El grafo sí completa entidades: con B, `RCS_ESTABLECIMIENTO` entra como intermedia en MB-3 y `ref_referencia` en MB-5. Con A, la cobertura sube de 50 % a 70 %.
- La mayoría de los caminos generados son redundantes. K=10 aumenta el contexto entre un 41 % (B) y un 73 % (C), y aproximadamente duplica las relaciones de ruido. A y D ganan 15 puntos de cobertura con grafo; B y C, solo 5.
- **La preparación no es monótona:** con B, MB-5 queda completa a K=6 pero no a K=10. Con más candidatas, los grupos ya quedan conectados y deja de generarse el camino que traía `ref_referencia`.
- **Integridad:** el 100 % de las relaciones ofrecidas conservan todos los pares de las claves compuestas, el COLLATE y la condición JOIN.
- **Hallazgo operativo, no corregido por restricción:** `prepare_multibase_context` y `find_join_path` desempatan los caminos de igual longitud según el orden de hash de Python. Con distintos `PYTHONHASHSEED` cambian el tercer camino y las intermedias ofrecidas a Groq. En cinco semillas, la cobertura, la conectividad y la recuperación de relaciones fueron idénticas; las entidades extra variaron ±0,4 y el contexto ±100 tokens. Los resultados oficiales usan la semilla 0.

## 6. Selecciones históricas de Groq (sin nuevas llamadas)

Calculadas contra la expectativa guardada en cada registro. Se excluyen los registros sin traza.

| Flujo / dominio | Registros | Recuperación inicial R / completa | Selección final P / R / F1 | Final exacta |
|---|---|---|---|---|
| 4.0–4.1 SIA + SID | 8 | 1,00 / 100 % | 0,88 / 0,88 / 0,88 | 87,5 % |
| 4.0–4.1 multibase | 5 | 0,75 / 60 % | 0,20 / 0,20 / 0,20 | 20 % |
| 4.2 multibase | 12 | 0,50 / 16,7 % | 0,72 / 0,83 / 0,77 | 50 % |
| No respondibles (AMB, NO) | 2 (4.0–4.1) + 4 (4.2) | — | estado correcto 50 % / 75 % | — |

En el flujo 4.2, Groq y el refinamiento compensan parcialmente una recuperación inicial que solo
completa el 16,7 % de los casos multibase. Ese refinamiento cuesta una segunda llamada y unos 60 s de cuota.

Ambiguas y no disponibles: se registran los rankings y la puntuación máxima de A (AMB 0,59,
AMB-2 0,52, NO 0,47, NO-2 0,47). No se atribuye al recuperador local la capacidad de clasificarlas.

## 7. Recomendación para el paso 4.4

Adoptar **B (BM25 léxico) como generador principal de candidatas, con K = 6 y la preparación por grafo actual**,
y usar su **ranking léxico de columnas** como evidencia de atributos para el selector. Los motivos:

- Es la mejor estrategia en recall, cobertura completa y cobertura con grafo, en todos los dominios y especialmente en multibase (88 % frente a 50 %).
- Es la que menos relaciones de ruido introduce.
- Cuesta lo mismo que A (menos de 2 ms) y no requiere modelos nuevos.

No adoptar todavía C ni D: la fusión con A importa el ruido de la señal de ejemplos (C pierde
cobertura multibase frente a B), y los embeddings de columna no aportan.

En el paso 4.4 conviene validar antes de integrar:

1. Una variante B + señal vectorial de tabla sin ejemplos, que no fue evaluada aquí.
2. Preguntas redactadas sin vocabulario del catálogo (véase limitación 1).
3. El desempate determinista de caminos.

Mantener K = 6: K = 10 no compensa el aumento de contexto.

## 8. Limitaciones

1. **Sesgo léxico posible:** las preguntas nuevas se redactaron consultando el catálogo y comparten su vocabulario ("oficina local", "evaluaciones nutricionales"), lo que favorece a B. Deben validarse con formulaciones de funcionarios.
2. Muestra pequeña (20 respondibles, 8 multibase): una pregunta equivale a 12,5 puntos en multibase. No se calcularon intervalos de confianza.
3. Las expectativas las definió una sola persona. Las alternativas y opcionales son juicios explícitos y están en el script.
4. La ejecución de desarrollo usó una reimplementación NumPy del mismo modelo local, validada con similitud coseno de 1,00000 frente a los vectores persistidos. La ejecución oficial en el `.venv` de Windows usa `sentence-transformers` (campo `meta.encoder` del JSON).
5. BM25 usa parámetros estándar (k1 = 1,2, b = 0,75) y RRF k = 60, sin ajuste de hiperparámetros.
6. La evaluación de caminos depende de la preparación operativa actual, incluido su desempate no determinista.
