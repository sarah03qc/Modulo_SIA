# Paso 3 — Grafo global e índices vectoriales

Fecha: 2026-12-04. Estado técnico: COMPLETED.
Estado de los artefactos: provisional_development (entorno sintético, sin aprobación institucional).
No se activa el catálogo ni se modifica el agente operativo.

## Resultado

- 55 nodos elegibles: 40 SIA_CENCINAI y 15 SIDINACC_LOCAL.
- 89 aristas dirigidas; 96 relaciones (una arista puede contener varias):
  89 FK físicas, incluidas 31 compuestas; 3 lógicas multibase verificadas;
  4 enlaces históricos aprobados. Las otras 3 FK físicas tienen algún extremo
  excluido. Los 2 enlaces territoriales pendientes permanecen deshabilitados.
- 55 elementos de tablas/objetos, 419 columnas y 68 preguntas de ejemplo.
  Total: 542 vectores reales de dimensión 384, normalizados y finitos.
- Modelo local paraphrase-multilingual-MiniLM-L12-v2, sin descarga ni Groq.

El grafo conserva los identificadores calificados, descripciones, columnas,
ejemplos y reglas del catálogo pendiente. Cada FK compuesta permanece agrupada,
con pares ordenados, JOIN mediante AND, cardinalidad inferida de PK/nulabilidad
y evidencia técnica. Las relaciones lógicas conservan exactamente su registro
de origen, incluyendo COLLATE en los dos enlaces de persona. La dirección de
la relación se conserva; navegación inversa mediante una vista no dirigida,
sin inventar relaciones.

## Relaciones y caminos verificados

- SIA_CENCINAI.dbo.caso_ai -> SIDINACC_LOCAL.dbo.CAF_PERSONA
- SIA_CENCINAI.dbo.vinculo_persona -> SIDINACC_LOCAL.dbo.CAF_PERSONA
- SIA_CENCINAI.dbo.caso_ai -> SIDINACC_LOCAL.dbo.RCS_ESTABLECIMIENTO

Ejemplo de camino: caso_ai -> RCS_ESTABLECIMIENTO -> CAF_CAT_OFICINA_LOCAL
-> CAF_CAT_REGION. La vista no dirigida permite recorrer el camino inverso.
Esto no convierte los enlaces directos de oficina/región pendientes en relaciones
habilitadas. Requisito de collation: Latin1_General_100_CI_AS aplicado a
PER_idPersona de SIDINACC en el JOIN de persona.

## Búsquedas por similitud vectorial (tabla top 1)

| Consulta | Resultado | Similitud coseno |
|---|---|---:|
| casos activos y prioridad vigente | SIA_CENCINAI.dbo.caso_ai | 0.7912 |
| familias y personas por período | SIDINACC_LOCAL.dbo.CAF_FAMILIA_DETALLE | 0.4721 |
| evaluaciones nutricionales de menores | SIDINACC_LOCAL.dbo.CAF_EVALUACION_MENOR | 0.6268 |
| asistencia efectiva en atenciones grupales | SIA_CENCINAI.dbo.ate_grupal_participante | 0.7889 |

Los resultados de los tres índices están en development_manifest.json.
Son comprobaciones de recuperación vectorial local, no evaluación integral
del explorador ni autorización de acceso a datos reales.

## Archivos

- src/build_graph.py: constructor multibase y extensión optativa del índice original.
- src/project_paths.py: ruta separada para artefactos multibase.
- scripts/build_multibase.py: construcción local reproducible, sin red.
- tests/test_multibase_graph.py: integridad y regresión de artefactos reales.
- artifacts/multibase/graph.pkl, graph.json, embedding_index.pkl,
  development_manifest.json: artefactos provisionales generados.
- docs/PASO-3-GRAFO-INDICES.md: este informe.

El manifiesto contiene huellas SHA-256 del catálogo y relaciones de entrada,
grafo pickle/JSON e índice, estado provisional, cantidades y modelo/dimensión.
Se comprobó que los artefactos históricos conservan las huellas aprobadas.
Los pickle son artefactos locales de confianza; no deben cargarse desde
fuentes externas no verificadas.

## Reproducción (PowerShell)

Desde services/agente-sql-cencinai:

    .\.venv\Scripts\python.exe -m scripts.build_multibase

Pruebas:

    .\.venv\Scripts\python.exe -m pytest tests/test_multibase_graph.py tests/test_multibase_semantic.py tests/test_catalog.py -q

Resultado: 41/41 aprobadas (22 nuevas, 18 del paso 2, una regresión histórica).
La primera carga de Transformers tardó por el escaneo de metadata de paquetes,
pero el modelo local cargó y la generación real finalizó correctamente.

## Continuación

Próximo paso: adaptación del explorador a los artefactos provisionales
multibase. No se modificaron explorador, generador, validador, ejecutor, pipeline,
Streamlit, catálogo, bases de datos o permisos. Sin commits ni pushes.
