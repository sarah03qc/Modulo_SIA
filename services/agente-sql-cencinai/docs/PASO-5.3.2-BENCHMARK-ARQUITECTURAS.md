# Paso 5.3.2 — Benchmark de arquitecturas

Referencia: commit `b505678` y `docs/PASO-5.3.1-PREPARACION-BENCHMARK.md`.
Una evaluación por arquitectura (16 preguntas × 3), realizada el 2026-12-07 con el perfil de cuota **Developer**, confirmado por la usuaria. Configuración:
- Modelo `openai/gpt-oss-120b` (Groq), con el mismo generador, conocimiento complementario, validador y ejecutor para las tres arquitecturas.
- Prompt `5.3.1`, payload `5.3.1-compact`, glosario `5.3.1-1` y granularidad `5.2.1-1` (SHA-256 `7fe98ca7…1d10`).
- Una generación por pregunta, sin autocorrección.
- Referencias congeladas sin cambios.

No se modificaron el prompt, el explorador, el catálogo, el grafo, los embeddings ni el glosario. No se recortó A, no se debilitó el validador y no se hicieron commits ni pushes.

Resultados completos: `results/architecture_benchmark_developer.json`. Incluye filas por pregunta y arquitectura, revisión manual, resumen y comparación.

## 1. Resultado principal

| | **A — esquema completo** | **B — BM25 + grafo** | **C — explorador 4.4** |
|---|---|---|---|
| Preguntas evaluadas | 16/16 | 16/16 | 16/16 |
| **Execution Accuracy** | **13/16** | 9/16 | 8/16 |
| **Exactitud semántica (revisión del SQL)** | **14/16** | 9/16 | 8/16 |
| Contexto con todas las entidades y relaciones necesarias | 16/16 | 12/16 | 9/10 contextos entregados |
| Abstenciones: recuperación / generación | 0 / 0 | 0 / 3 | 6 / 0 |
| Errores de recuperación | 0 | 4 | 1 (+6 aclaraciones) |
| Rechazos del validador (todos correctos) | 2 | 1 | 0 |
| Errores de ejecución | 0 | 0 | 0 |
| Llamadas al LLM (recuperación + generación) | 0 + 16 | 0 + 16 | 16 + 10 |
| Tokens de entrada / salida | 298 006 / 9 478 | 91 468 / 8 568 | 105 868 / 12 773 |
| Tokens reales por solicitud al generador | ≈18 625 | 4 370–7 274 | 2 173–3 878 |
| Coste real (0,33 / 0,71 USD por M) | 0,105 USD (0,0066 por pregunta) | 0,036 USD (0,0023) | 0,044 USD (0,0028) |
| Latencia media por pregunta (recuperación + generación + validación + ejecución) | 4,3 s | 3,2 s | 4,4 s |
| Espera por cuota | 0 s | 0 s | 0 s |
| Errores o bloqueos del proveedor | 0 | 0 | 0 |

No hubo bloqueos de cuota ni errores del proveedor, así que el **subconjunto común evaluado son las 16 preguntas** y las cifras de arriba ya son la comparación sobre él. Coste total real: **0,185 USD** (estimado: ≈0,21). La duración efectiva fue de unos 3 minutos de llamadas y consultas.

**Exactitud semántica frente a EA:**
- En A, EV-5 da los mismos números que la referencia para hombres y mujeres, pero omite Intersex: es una lectura literal válida que la referencia no contemplaba.
- En B, MB-1 es correcta aunque la comprobación estructural automática la marcó (agrupa por el mismo identificador de sexo tomado del catálogo).

## 2. Por dominio y tipo de pregunta (EA / semántica)

| Grupo | A | B | C |
|---|---|---|---|
| SIA (5) | 5 / 5 | 3 / 3 | 2 / 2 |
| SIDINACC (4) | 4 / 4 | 4 / 4 | 4 / 4 |
| Multibase (7) | 4 / **5** | 2 / 2 | 2 / 2 |
| Redacción de catálogo (9) | 9 / 9 | 6 / 6 | 6 / 6 |
| Lenguaje cotidiano (5) | 2 / **3** | 1 / 1 | 0 / 0 |
| Granularidad (2) | 2 / 2 | 2 / 2 | 2 / 2 |
| Conocidas 5.2 (12) | 9 / **10** | 6 / 6 | 6 / 6 |
| Nuevas 5.2.1 (4) | 4 / 4 | 3 / 3 | 2 / 2 |

SIDINACC y granularidad están resueltas por las tres. Las diferencias se concentran en las preguntas multibase y cotidianas, que son las que dependen de recuperar bien.

## 3. Análisis por pregunta

| Pregunta | A | B | C | Comentario |
|---|---|---|---|---|
| SIA-1 | ✓ | ✗ semántica | ✗ recuperación | B y C cuentan estados en `caso_estado_historial` (1 447 "alguna vez ACTIVO") en lugar del estado vigente de `caso_ai`. B tenía `caso_ai` en el contexto; a C le faltaba |
| SIA-4 | ✓ | ✓ | ✓ | Clave compuesta completa en las tres |
| SIA-5 | ✓ | ✗ semántica | ✗ semántica | B y C leen "en lo que va de 2025" como desde 2025 hasta hoy (48 frente a 36). La redacción envejeció (señalado en 5.3.1), pero A la interpretó bien |
| SID-3 | ✓ | ✓ | ✓ | `COUNT(DISTINCT)` de menores en las tres |
| SID-4 | ✓ | ✓ | ✓ | |
| SID-5 | ✓ | ✓ | ✓ | |
| MB-1 | ✓ | ✓ (semántica) | ✓ | COLLATE copiado en las tres |
| MB-2 | ✓ | ✗ recuperación | ✗ aclaración | BM25 no trae oficina ni región. El explorador busca `region_id` y pide aclaración. A recorre la cadena completa sin alias reservados |
| MB-3 | ✓ | ✓ | ✓ | |
| EV-5 | ✓ semántica (EA ✗) | ✗ recuperación | ✗ aclaración | A responde literalmente hombres 269 / mujeres 266. B no tiene `CAF_CAT_SEXO` y se abstiene. C pide aclaración |
| EV-7 | ✗ generación | ✗ generación | ✗ aclaración | A une `ate_individual`–`vinculo_persona` y B une `ate_individual`–`CAF_PERSONA`, ambas relaciones no aprobadas; el validador las rechaza correctamente. Ninguna usa la ruta por `caso_ai` (clave compuesta). La edad en años cumplidos sí es correcta en A y B |
| EV-8 | ✗ generación | ✗ recuperación | ✗ aclaración | A une `ref_referencia`–`CAF_SERVICIO_CLIENTE` sin relación ni COLLATE y añade `ADMITIDA_AI` (filtro no pedido); rechazada. B, sin la ruta de servicios, consulta otra cosa (`cat_item` de origen) |
| GR-1 | ✓ | ✓ | ✓ | |
| GR-2 | ✓ | ✓ | ✓ | |
| EV-9 | ✓ | ✓ | ✗ aclaración | El explorador pide el código exacto de "cambio de CEN"; A y B lo leen como `TRASLADO` |
| EV-10 | ✓ | ✗ recuperación | ✗ aclaración | BM25 no trae `caso_ai`. El explorador pregunta por "sin cerrar" y por la definición de "niño" |

**Casos en que una arquitectura acierta y otra falla:** SIA-1, SIA-5, MB-2, EV-5 y EV-10 (solo A acierta), y EV-9 (A y B aciertan, C se abstiene). No hay ninguna pregunta en que B o C acierten y A falle. Las tres fallan EV-7 y EV-8.

**Tipos de error:**
- **A:** sus 2 errores son de generación sobre preguntas cotidianas multibase con rutas largas (relaciones inventadas). El validador los bloqueó antes de ejecutar.
- **B:** sus errores se deben sobre todo a la cobertura del BM25 con 6 candidatas (4 contextos incompletos). Cuando el contexto está completo, el generador acierta o se abstiene correctamente, salvo SIA-1, SIA-5 y EV-7.
- **C:** el explorador 4.4 pide aclaración en 6 de 16 preguntas, todas multibase o cotidianas, y reproduce el comportamiento observado en 4.4. Con recuperación perfecta, las mismas preguntas sí se responden (A).

El validador no aprobó ninguna consulta incorrecta: no hubo deficiencias de validación ni falsos rechazos.

## 4. Coste, latencia y cuota

- **Coste:**
  - A cuesta unas 2,9 veces lo que B y 2,4 veces lo que C por pregunta. Aun así son 0,0066 USD por pregunta (≈6,6 USD por cada 1 000 preguntas).
  - El coste de C se reparte en un 72 % para el explorador (76 338 tokens de entrada) y el resto para el generador.
- **Latencia:**
  - La generación de A tarda unos 2,8 s de media, frente a 2,1 s en B; el contexto grande apenas la aumenta.
  - C añade unos 2,4 s de explorador por pregunta.
  - La ejecución en SQL Server (≈1–1,4 s por consulta, con la verificación de solo lectura) pesa tanto como la generación.
- **Cuota:**
  - Con Developer no hubo esperas.
  - Con el perfil Free, A sería inviable: cada solicitud ronda los 18 600 tokens reales, por encima de 8 000 TPM.
  - B y C juntas superarían el TPD diario.
- **Tokens reales frente a estimados:**
  - En A, la estimación local (bytes/4 = 19 499) quedó un ≈4,5 % por encima de lo real (≈18 625): el JSON compacto tokeniza mejor que la prosa.
  - En B, lo real fue ≈4 % menor que lo estimado.

## 5. Recomendación (la selección definitiva se decidirá después)

**A (esquema completo compacto) es la arquitectura recomendada** para continuar, con el plan Developer de Groq:
1. **Mejor exactitud con un margen claro:** 13/16 EA y 14/16 semántica, frente a 9 y 8. Sin errores de recuperación por construcción, y acierta en todas las preguntas donde alguna otra arquitectura acierta.
2. **Más simple:** una sola llamada al LLM por pregunta, sin índices ni explorador en la ruta crítica, y comportamiento reproducible.
3. **Coste y latencia aceptables:** unos 0,007 USD y 4,3 s por pregunta.
4. **Limitaciones a gestionar:**
   - Depende del plan Developer: con Free cada solicitud se bloquea.
   - Su tamaño crece con el esquema: hoy unos 19 000 tokens de 131 072.
   - Sus errores restantes son relaciones inventadas en rutas largas multibase (EV-7, EV-8), que el validador detecta.

**B** es la alternativa si hay que operar en el plan Free o reducir el coste unas 3 veces. Su punto débil es la cobertura del BM25 con 6 candidatas, no el generador.

**C** (explorador 4.4) no se recomienda en su forma actual: es la menos exacta, se abstiene en el 38 % de las preguntas y cuesta más que B. Su política de aclaración frena las preguntas cotidianas y multibase.

**Siguientes pasos posibles (no realizados):**
- Ampliar la batería antes de decidir.
- Para A, estudiar instrucciones o una verificación de rutas para relaciones de varios saltos (EV-7, EV-8).
- Para B, medir la cobertura con más candidatas o expansión por grafo.
- Fijar el perfil de cuota operativo.

## 6. Limitaciones del benchmark

- Son 16 preguntas con una generación por pregunta (temperatura 0): las diferencias de 1–2 preguntas no son concluyentes. La diferencia de A frente a B o C (+4–6 preguntas) es más sólida, pero se basa en datos sintéticos pequeños.
- Algunas referencias tienen lecturas alternativas documentadas (EV-5, SIA-5). La revisión semántica manual las trata explícitamente y no altera la EA ni las referencias.
- EV-7 usó una referencia temporal común (2026-12-07) para las tres arquitecturas; ninguna llegó a ejecutarla.
- Los precios y límites de Groq se consultaron el 2026-12-07. El TPD del plan Developer no está publicado; no se impuso tope local.

## 7. Archivos

**Nuevos:**
- `src/provider_limits.py`: perfiles Free/Developer, `QuotaPacer` (TPM, RPM, TPD, RPD) y costes.
- `tests/test_benchmark_run.py` (13 pruebas) y `results/run_paso532.cmd` (comando único: `results\run_paso532.cmd developer` o `free`).
- `results/architecture_benchmark_developer.json` y `results/paso532_*.log`.
- Este informe.

**Modificado:** `scripts/evaluate_architectures.py`:
- límite por solicitud según el perfil;
- comando `run` reanudable, con guardado tras cada pregunta y orden pregunta por pregunta;
- referencia temporal común;
- comando `report`, comparación (16 preguntas, subconjunto común, dominio y tipo, coste, discrepancias) y exactitud semántica.

**Pruebas:** 395 passed en Windows antes del benchmark (`results/paso532_pytest.log`).

**Sin cambios:** prompt 5.3.1, explorador 4.4, catálogo, grafo, embeddings, glosario, validador, bases de datos y referencias congeladas.
