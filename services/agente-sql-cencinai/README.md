# Consultas CEN-CINAI — experimento SQL Server

Chatbot local Streamlit conectado a SIDINACC_LOCAL con cuenta dedicada de lectura y Groq. Las 12 tablas están aprobadas; catálogo activo, grafo e índices multilingües construidos. No hay respuestas simuladas.

## Procedencia y reutilización

Base: https://github.com/danimendez12/Prototipo-Agente-de-consultas-SQL, revisión `1fb56037e5208d345dd37ed410114038ed823a17`, conservada sin cambios en `reference/`.
Se reutilizan el retrieval multilingüe de tres señales en `explorador.py`, las herramientas de exploración y el agente explorador LangChain, el generador con entrega estructurada, NetworkX y la configuración de proveedores. Se adaptan catálogo, enriquecimiento revisable, ejecutor, validador y orquestación. Los evaluadores originales miden Chinook y permanecen solamente en reference; no validan este dominio.

Pipeline: metadata SQL Server → propuesta semántica pendiente → revisión humana → catálogo activo → grafo → embeddings → agente explorador → generador T-SQL → validación → ejecución de lectura → respuesta basada en resultados.

## Entorno

Python 3.12 y entorno virtual `.venv`. `pymssql` incorpora FreeTDS y evita depender del antiguo controlador ODBC `SQL Server` instalado. SQL Server detectado: contenedor `sidinacc-local-sql`, puerto 1433 accesible. Modelos Groq originales `openai/gpt-oss-120b` y `openai/gpt-oss-20b` figuran en https://console.groq.com/docs/models; la clave y acceso de esta cuenta se verifican con el diagnóstico.

## Configuración

La configuración local de `.env` ya está validada. Para instalar en otro entorno, configura `SQLSERVER_USER`, `SQLSERVER_PASSWORD` y `GROQ_API_KEY`. No compartas claves por el chat ni pegues el archivo en logs. Se exige una cuenta dedicada miembro de db_datareader, sin privilegios administrativos ni permisos efectivos de escritura o ejecución. La aplicación no usa credenciales del contenedor ni acepta sa.

Si no existe cuenta de lectura, desde PowerShell en esta carpeta ejecuta:

```powershell
.\.venv\Scripts\python.exe -m scripts.create_readonly
```

El asistente solicita usuario administrador y contraseñas ocultas. Crea únicamente login/usuario `cencinai_reader`, agrega db_datareader, permite ver metadata y deniega INSERT/UPDATE/DELETE/EXECUTE. No cambia filas. Requiere credenciales administrativas que la aplicación no almacena. Si el login ya existe, se detiene sin alterarlo. Al terminar escribe la nueva cuenta de lectura en `.env`.

```powershell
.\.venv\Scripts\python.exe -m scripts.diagnose
```

Éxito: `SQL autenticación y permisos: OK (solo lectura)` y `Groq: clave válida y modelos disponibles.` Nunca imprime valores de secretos.

## Preparar y revisar catálogo real

```powershell
.\.venv\Scripts\python.exe -m src.extract_catalog
.\.venv\Scripts\python.exe -m src.enrich_with_LLM_langchain
```

Revisa `artifacts/semantic_review.md` y `artifacts/catalog_pending.json`: tablas, descripciones, columnas, claves compuestas, relaciones y ejemplos. Puedes corregir la propuesta. **No aprobar automáticamente.** El enriquecimiento envía únicamente metadata de una tabla por llamada; no envía muestras de filas.

Tras aprobación humana explícita de esa versión, genera la huella actual y activa:

```powershell
.\.venv\Scripts\python.exe -c "import json; from src.enrich_with_LLM_langchain import fingerprint; from src.project_paths import resolve_artifact_path; print(fingerprint(json.loads(resolve_artifact_path('catalog_pending.json').read_text(encoding='utf-8'))))"
.\.venv\Scripts\python.exe -m scripts.approve_catalog --approve-sha256 HUELLA_REVISADA
```

Este último paso genera catálogo enriquecido, grafo e índices nuevos. Descarga el modelo multilingüe de sentence-transformers en el primer uso. Los artefactos de Chinook nunca se copian. No ejecutar `src.build_graph` directamente como atajo de aprobación.

## Abrir el chatbot

```powershell
.\.venv\Scripts\python.exe -m streamlit run app.py --server.address 127.0.0.1
```

Abre http://127.0.0.1:8501. Historial por sesión, limpieza, spinner, detalles opcionales y páginas de 20 filas. Las preguntas se procesan independientemente: el historial se muestra pero no se utiliza para resolver referencias como «¿y en esa región?»; escribe preguntas completas.

## Límites y seguridad

Una sentencia SELECT/CTE SELECT en dialecto tsql, tablas locales calificadas y restringidas al contexto elegido, sin SELECT INTO, DDL, DML, procedimientos, fuentes externas ni funciones de usuario. Validación repetida en el ejecutor. Permisos efectivos de servidor, base, schemas y objetos comprobados antes de acceso. La defensa principal es la cuenta dedicada; no se intenta cambiar permisos desde el chatbot.

Máximo predeterminado: 200 filas (tope configurable 1000); timeout predeterminado: 10 segundos (tope 60). SET ROWCOUNT y fetchmany limitan resultados; TEXTSIZE limita valores grandes de texto. Los límites no garantizan un plan barato: una agregación grande puede agotar el timeout. El timeout FreeTDS puede ser global al proceso, por eso todas las conexiones usan el mismo valor de entorno. Conexiones cerradas con rollback. No hay reuso de resultados entre preguntas.

El modelo de respuesta recibe hasta 10 filas, valores de 500 caracteres, un máximo de 14 000 caracteres de datos y avisos de muestra/truncamiento. Se rechazan resultados con más de 50 columnas y contextos de esquema de más de 32 000 caracteres. Una respuesta generada por LLM aún puede equivocarse: revisa resultados y SQL en detalles. La UI y los errores no muestran excepciones del proveedor ni cadenas de conexión. Artefactos, cachés, .env y resultados quedan ignorados. No se realizan commits ni push. El acceso a funciones no reconocidas se bloquea de forma conservadora.

## Verificación

```powershell
.\.venv\Scripts\python.exe -m pytest tests -q
```

Las pruebas locales usan dobles del motor y del LLM; no ejecutan escrituras en SQL Server. La prueba real de extremo a extremo requiere credenciales, catálogo revisado e índices. Compara después las preguntas de ejemplo con SELECT de control sobre la base usando la misma cuenta de lectura.

## Estado verificado en esta entrega

68 pruebas automatizadas aprobadas. Catálogo real de 12 tablas y 58 columnas; grafo con 11 FK físicas y 4 enlaces inferidos aprobados, identificados explícitamente como no físicos. Índices de 384 dimensiones: 12 tablas, 58 columnas y 24 ejemplos. Servicio local iniciado en http://127.0.0.1:8501. La interfaz habilitada, la aclaración semántica y la limpieza de conversación se verificaron. El reporte detallado de pruebas reales, con SQL, respuestas y controles, está en `artifacts/acceptance_report.md`.

Siguen pendientes las reglas de estado, eliminación, NULL y período vigente. Las consultas generales no añaden filtros de indicadores; los detalles de personas y familias se consideran historizados por período. No se usa MAX(RCS_idPeriodo) para inferir vigencia. Las solicitudes ambiguas de activos/vigentes/período actual piden aclaración. NULL se conserva como desconocido y no se reemplaza por cero automáticamente.

La evidencia de distribuciones está en `artifacts/semantic_evidence.json`. El modelo multilingüe se descargó por HTTPS en una revisión fija y se verificó su SHA-256; el manifiesto de aprobación registra las huellas de los artefactos. No se modificaron datos ni constraints de SQL Server. No hubo commit ni push.

Para reproducir exactamente las versiones instaladas: `python -m pip install -r requirements.lock.txt` en un entorno virtual Python 3.12 de Windows.

## Autorización (Paso 7.3.1)

Cada pregunta se responde dentro del ámbito del usuario autenticado en SIA. Detalle en `docs/PASO-7.3.1-IMPLEMENTACION-AUTORIZACION.md`.

- **Autoridad:** la API Node (`apps/api`) arma `req.acceso`, exige `assistant.query` y firma con Ed25519 un contexto de 60 s ligado a la pregunta (`POST /api/asistente/consultas`). Este servicio solo verifica la firma (`src/authorization/contract.py`).
- **Datos:** `knowledge/authorization/matrix.json` clasifica las 56 entidades (incluida `ate_individual_disciplina`, CP-05); P y `-` se deniegan. El generador solo ve las entidades y columnas del perfil.
- **SQL:** cada tabla del SQL validado se sustituye por una fuente protegida con el predicado del ámbito (`src/authorization/guard.py`); el ejecutor solo acepta esa consulta sellada. Los errores de autorización no se autocorrigen.
- **Servicio interno:** `python -m src.service_http` (solo 127.0.0.1, `SIA_AGENTE_CLAVE_PUBLICA_ARCHIVO`).
- **Interfaz local:** `app.py` exige `SIA_ENTORNO=desarrollo`, `SIA_AUTORIZACION_DESARROLLO=1` y `SIA_PERIODO_SIDINACC`; usa las identidades sintéticas exportadas por Node (`node scripts/asistente-exportar-contrato.js`).
- **Claves de desarrollo:** `node scripts/asistente-generar-claves.js` (escribe en `.local/asistente/`, ignorado por Git).
- **Validación en SQL Server:** `results\run_paso731.cmd` (sin LLM, cuenta de solo lectura).

## Asistente de datos en SIA (Paso 8)

La interfaz de uso ordinario es **Análisis → Asistente de datos** en la aplicación web (requiere `assistant.query`). React llama solo a `POST /api/asistente/consultas` (y `GET /api/asistente/disponibilidad`); nunca a este servicio. `npm run dev` en la raíz inicia este servicio si existe `.venv`; `npm run dev:asistente` lo inicia solo. La interfaz Streamlit queda como herramienta de desarrollo. Detalle en `docs/PASO-8-INTEGRACION-INTERFAZ.md`.

## Memoria conversacional (Paso 8.1)

Preguntas de seguimiento («ahora por oficina local», «¿y los cerrados?») con memoria semántica compacta: Node guarda en memoria del proceso hasta 3 estados por conversación (ligados al principal y a la huella de su acceso, 30 min de inactividad) y envía la porción seleccionada firmada en el contexto Ed25519; este servicio la valida, la limita a `SIA_MEMORIA_TOKENS` (512) y la usa en la misma llamada de generación. Cada pregunta se vuelve a generar, validar, autorizar y ejecutar. Desactivar: `SIA_MEMORIA=0` aquí o `ASSISTANT_MEMORY=false` en `apps/api`. Detalle y evaluación en `docs/PASO-8.1-MEMORIA-CONVERSACIONAL.md`.

## Visualizaciones (Paso 8.2)

Los resultados agregados del Asistente de datos se muestran también como gráfico (barras horizontales, columnas, líneas, anillo, agrupadas y apiladas). Este servicio decide la especificación de forma determinista en `src/visualization.py`, sin llamadas adicionales al modelo, a partir de la estructura del resultado. Node la valida contra la tabla autorizada antes de reenviarla, y React la dibuja con ECharts. Las órdenes puramente visuales («mostralo en columnas», «mostrame la tabla») se resuelven en el navegador sin nueva consulta. Los límites se configuran con `SIA_GRAFICO_MAX_CATEGORIAS` (20), `SIA_GRAFICO_MAX_ANILLOS` (6), `SIA_GRAFICO_MAX_SERIES` (4) y `SIA_GRAFICO_MAX_PUNTOS` (120). Reglas, controles y validación en `docs/PASO-8.2-VISUALIZACIONES-DINAMICAS.md`.

## Exportación (Paso 8.3)

Cada respuesta del Asistente de datos puede descargarse en PDF y, si tiene una tabla autorizada, en Excel; la conversación visible se descarga en PDF. Los documentos los genera Node en memoria con el marco institucional (`apps/api/src/common/pdf-presentacion.js`) y ExcelJS, a partir de la respuesta ya filtrada y sellada (HMAC derivado de la clave de firma); no se llama al modelo, no se ejecuta SQL y no se guarda nada. Requiere `assistant.query` y `reporting.export`. Este servicio no cambia. Detalle en `docs/PASO-8.3-EXPORTACION-RESULTADOS.md`.
