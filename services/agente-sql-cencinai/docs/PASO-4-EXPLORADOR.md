# Paso 4 — Explorador multibase

Fecha: 2026-12-04. Desarrollo provisional sintético; no aprobación institucional.
No se alteran ni regeneran los artefactos del paso 3.

## Implementación

- src/explorador.py: modo explícito Explorer(multibase=True), validación SHA-256
  antes de deserializar los pickle locales; correspondencia fuente, grafo,
  índices, dimensión 384, normalización y cantidades. Modelo local de consultas.
- src/services/explorer_tools.py: búsqueda global o refinada por base, vecinos
  con relaciones completas, find_join_path hasta tres caminos simples de cinco
  tramos y validación determinista de finalización.
- src/agent_explorador_langchain.py: modo multibase LangChain/Groq, búsqueda global
  inicial obligatoria sin llamada adicional de clasificación, reglas del dominio,
  cuatro herramientas, ocho iteraciones y contabilidad de tokens.
- scripts/evaluate_multibase_explorer.py: nueve preguntas sintéticas con expectativas
  definidas antes de ejecución; resultados en results/explorer_multibase_evaluation.json.
- tests/test_multibase_explorer.py: pruebas dirigidas de carga, búsqueda, caminos,
  finalización y compatibilidad.

## Contrato

tables, reasoning, tool_calls, usage, trace; además status (ready, clarification,
unsupported, failed), sources, schema_context, relationships, join_paths,
warnings y message. Las fuentes derivan de las entidades, no del modelo.
Se eliminan duplicados y se agregan entidades intermedias de caminos previamente
recuperados. Las alternativas relacionales se mantienen con dirección y JOIN
original. Se rechazan entidades desconocidas, caminos no recuperados, conjuntos
desconectados y contextos que superen ocho entidades o 32000 caracteres.
Los resultados no generan SQL. El modelo no selecciona prioridad profesional.

Los hash comprueban integridad y consistencia de artefactos locales de confianza,
no autentican una manifestación modificada por un tercero. El camino más corto
no demuestra corrección funcional; la selección semántica requiere revisión.
No se accede a SQL Server ni se consultan filas institucionales.

## Evaluación prevista

| ID | Dominio esperado | Entidades requeridas |
|---|---|---|
| SIA-1 | SIA | caso_ai |
| SIA-2 | SIA | ate_grupal_participante |
| SID-1 | SIDINACC | CAF_PERSONA |
| SID-2 | SIDINACC | CAF_FAMILIA_DETALLE |
| MB-1 | Ambas | caso_ai, CAF_PERSONA (COLLATE) |
| MB-2 | Ambas | caso_ai, RCS_ESTABLECIMIENTO, CAF_CAT_OFICINA_LOCAL, CAF_CAT_REGION |
| MB-3 | Ambas | caso_ai, RCS_ESTABLECIMIENTO |
| AMB | Aclaración | Ninguna |
| NO | No disponible | Ninguna |

## Reproducción

Desde services/agente-sql-cencinai:

    .\.venv\Scripts\python.exe -m scripts.evaluate_multibase_explorer
    .\.venv\Scripts\python.exe -m pytest tests/test_multibase_explorer.py tests/test_multibase_graph.py tests/test_multibase_semantic.py tests/test_catalog.py -q

Se conserva el modo histórico del explorador. No se implementa router, no se
modifican generador, validador, ejecutor, pipeline o Streamlit, no se hacen
commits/pushes ni se modifica ninguna base de datos.
Restricción de privacidad: el modo provisional remite preguntas de prueba sintéticas a Groq. No introducir nombres, identificadores u otros datos reales en preguntas; este paso no certifica redacción automática de PII ni autorización productiva.

## Resultado de verificación

46/46 pruebas específicas del explorador aprobadas en 7,19 s (grafo e índices
reales; respuestas del LLM controladas para pruebas determinísticas).
Una ejecución combinada anterior aprobó 75/75 (incluidos 34 casos de explorador
y 41 regresiones del grafo/catálogo). Los 12 casos adicionales específicos
fueron verificados en la ejecución de 46 casos. No se certifica una nueva
ejecución combinada de 87 casos.

Evaluación real: BLOCKED. El modelo local cargó sus 199 tensores y la primera
consulta SIA-1 falló con APIConnectionError (sin código HTTP), 0,959 s desde
inicio de la consulta. Se detuvo la batería sin reintentos adicionales tras
ese error; no se obtuvieron respuestas, entidades finales ni métricas de tokens
de Groq. Las ocho consultas restantes no se ejecutaron. El registro está en
results/explorer_multibase_evaluation.json. La conexión externa no está
certificada desde esta sesión; ejecutar el comando de evaluación en PowerShell
normal para completar la batería. No se ejecutó SQL.
