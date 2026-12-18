# CP-05 — Disciplinas de la atención individual en el Asistente de datos

Fecha: 18 de diciembre de 2026. Datos sintéticos del SQL Server local. No se hizo commit ni push.

## Cambio de esquema

La migración `116_atencion_individual_disciplinas` de SIA_CENCINAI:

- creó `SIA_CENCINAI.dbo.ate_individual_disciplina`, con una fila por disciplina de cada atención individual;
- retiró `ate_individual.disciplina_item_id` y `ate_individual.disciplina_catalogo`.

Una atención con varias disciplinas sigue siendo una fila de `ate_individual`. Para contar atenciones por disciplina:

```sql
SELECT i.etiqueta AS disciplina, COUNT(DISTINCT a.atencion_individual_id) AS atenciones
FROM SIA_CENCINAI.dbo.ate_individual AS a
JOIN SIA_CENCINAI.dbo.ate_individual_disciplina AS d ON d.atencion_individual_id = a.atencion_individual_id
JOIN SIA_CENCINAI.dbo.cat_item AS i ON d.disciplina_item_id = i.cat_item_id AND d.disciplina_catalogo = i.codigo_catalogo
GROUP BY i.etiqueta
```

La suma de las filas puede superar el total de atenciones únicas.

## Conocimiento actualizado

| Archivo | Cambio |
| --- | --- |
| `src/knowledge/sia_multibase_semantics.json` | Descripción nueva de `ate_individual`; entrada de `ate_individual_disciplina` con la regla de conteo |
| `knowledge/authorization/matrix.json` | `ate_individual_disciplina`: indirecta, vía `ate_individual` (`atencion_individual_id`), mismo acceso y capacidad `attention.detail.read` |
| `knowledge/catalog_values.json` | El catálogo `DISCIPLINA` lo usa `ate_individual_disciplina`, ya no `ate_individual` |
| `knowledge/semantic_overlay.json` | Las correcciones de clave compuesta de la disciplina pasan a la tabla nueva (regenerado con `scripts.build_semantic_overlay`) |
| `knowledge/granularity.json` | Fila de `ate_individual_disciplina`: la atención se repite por disciplina |
| `scripts/run_sql_controls.py` | El control `CTRL-SIA` cuenta atenciones distintas por disciplina con la tabla nueva |

## Artefactos regenerados (locales, no versionados)

1. `artifacts/multibase/catalog_raw.json`: se ajustaron solo `ate_individual` y la tabla nueva, con la misma forma que produce `src.extract_catalog`. No se volvió a extraer todo el catálogo para no incorporar otras tablas fuera de CP-05.
2. `python -m src.multibase_semantic`: propuesta `catalog_pending.json` y `semantic_relationships.json`.
3. `python -m scripts.build_multibase`: grafo, índice local de embeddings y manifiesto (56 nodos, 95 aristas, 101 relaciones: 90 FK declaradas, 7 verificadas y 4 inferidas; 420 columnas; 69 ejemplos). El manifiesto conserva `relationship_version = 7.2.1-territorial` y anota `schema_change`.
4. `python -m scripts.build_semantic_overlay`: auditoría sin hallazgos después de la capa.

## Definiciones históricas

Las baterías de evaluación de los pasos 4 y 5 (`evaluate_ideal_context.py`, `retrieval_battery.py`, `closure_battery.py`) no se modificaron: sus huellas respaldan resultados ya registrados. La pregunta SIA-4 usaba la relación retirada; `evaluate_ideal_context.ideal_context` la reconstruye con el grafo archivado `history/pre-7.2.1`, que la contiene. Sus consultas de referencia ya no se pueden ejecutar en vivo contra el esquema actual.

## Resultados

- `pytest tests`: 982 aprobadas.
- `scripts.run_sql_controls`: controles correctos y negativos rechazados. `CTRL-SIA` devuelve las mismas atenciones por disciplina que antes de la migración (655, 641, 651, 659 y 637).
