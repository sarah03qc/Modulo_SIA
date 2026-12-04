# Etapa 1 — Arquitectura y línea base técnica del agente SQL original

**Fecha:** 3 de diciembre de 2026. **Estado:** análisis estático verificado; ejecución real y compatibilidad con esquema aplicado sujetas a los diagnósticos de la etapa 1. Revisión original: 02b67507a330c35aed897c92a7be87726076ac0b; ver PROCEDENCIA.md.

## 1. Alcance y fuentes

Se inspeccionaron la documentación, configuración de ejemplo (sin valores privados), requisitos, código Python, herramientas, scripts de mantenimiento y pruebas originales. No se alteró el código fuente ni los artefactos históricos en este análisis. Se mantiene el agente especializado de Python, LangChain, Groq, NetworkX, Sentence Transformers y SQLGlot. Las etapas semántica multibase e implementación runtime son futuras; las alternativas que se explican son propuestas, no decisiones aprobadas.

El código es evidencia de comportamiento técnico; las interpretaciones funcionales de SIA deberán proceder de la especificación v0.8, las decisiones posteriores, la documentación institucional y el código de reportería aplicable. Las cantidades históricas del README no son observaciones nuevas.

## 2. Flujo completo

El sistema separa preparación de conocimiento y consulta. El camino original es:

    PREPARACIÓN (offline, con revisión humana)
    SQL Server (una base) → metadatos → catálogo técnico
       → evidencia/relaciones propuestas
       → enriquecimiento Groq (solo metadatos)
       → catálogo pendiente → revisión y aprobación por huella
       → catálogo activo + grafo NetworkX + índices semánticos locales

    CONSULTA (por solicitud)
    Streamlit → QueryPipeline → aclaración semántica preliminar
       → AgentExplorerLC (LLM + búsqueda vectorial + vecinos)
       → contexto de tablas seleccionadas → SQLQueryGeneratorAgent
       → SQLGlot + reglas semánticas
       → AgentEjecutor → SQL Server con cuenta de solo lectura
       → resultados acotados → respuesta fundamentada → Streamlit

Ninguna capa de recuperación requiere copiar filas a un índice vectorial; están indexados los nombres, metadatos, descripciones y preguntas de ejemplo. El enriquecimiento tampoco utiliza muestras de filas. En cambio, el generador de respuestas recibe una muestra acotada de resultados del SELECT: por ello esta fase se restringe a instancias sintéticas.

## 3. Componentes, contratos y dependencias

| Componente / ubicación | Responsabilidad y entradas | Salidas / comunicación | Dependencia de una sola base y observaciones |
|---|---|---|---|
| src/project_paths.py | Centralizar rutas respecto a PROJECT_ROOT | Localiza artifacts/, results/, data/, graph.pkl; evita CWD dependiente | Un único conjunto de artefactos; sin perfil/versionado runtime multibase |
| src/db.py, .env.example | Abrir una conexión pymssql/FreeTDS SQL Server. Lee variables de entorno desde .env; verifica permisos | Context manager; errores ConfigurationError/DatabaseError; conexión cerrada con rollback | SQLSERVER_DATABASE único (SIDINACC_LOCAL por defecto). Verifica permisos efectivos en la base actual y servidor, no en todas las fuentes. No admite sa |
| src/extract_catalog.py | Consultar sys.tables, sys.schemas, sys.columns, sys.types, sys.indexes, sys.partitions y sys.foreign_keys | Diccionario schema.tabla → metadata; catalog_raw.json incluyendo PK por columna, FK por ordinal, nulabilidad, tipos y estimación de filas | Consultas a sys.* del contexto actual; no extrae vistas, collation, nombre de base, unicidad completa ni orden explícito de PK |
| scripts/diagnose.py y diagnose_real.py | Comprobar disponibilidad TCP/configuración, modelos Groq, metadata/permisos y relaciones | Diagnóstico local y evidencias; no imprime secretos ni ejecuta DDL/DML | El diagnóstico real presupone SIDINACC_LOCAL y 12 tablas históricas. No constituye comprobación multibase |
| scripts/profile_semantics.py | Generar distribuciones literales de indicadores y períodos mediante SELECT | semantic_evidence.json; observación no equivale a significado validado | Tablas y campos codificados para SIDINACC |
| src/enrich_with_LLM_langchain.py | Enriquecer catálogo técnico con GPT-OSS-20B vía Groq, salida Pydantic estricta y exclusivamente metadata/FK/propuestas | Descripciones de tabla/columnas, ejemplos; catalog_pending.json, semantic_review.md; checkpoint catalog_semantic_partial.json vinculado a huella de origen | Prompt específico de base institucional sintética, claves schema.tabla; no conoce SIA ni sus reglas |
| scripts/prepare_semantic_review.py | Conservar borrador de Groq y ajustar propuestas conservadoras a evidencia | catalog_llm_unreviewed.json, catálogo pendiente y revisión | Preguntas y descripciones manuales de exactamente las tablas SIDINACC originales; no debe reutilizarse mecánicamente en multibase |
| scripts/approve_catalog.py | Activar solo con huella SHA-256 explícita del borrador revisado; incorporar observaciones y reglas pendientes | catalog_enriched_llm.json, graph.pkl, graph.json, embeddings.pkl, approved_inferred_relationships.json, approval_manifest.json | Exige exactamente 12 tablas y 4 enlaces históricos; historial de estado/período específico; no es apropiado ejecutar esta aprobación sobre dos bases |
| src/build_graph.py | Crear DiGraph de entidades activas con relaciones físicas y las inferidas aprobadas; construir tres índices normalizados | Nodos contienen descripción/columnas/reglas; aristas con listas de relaciones; vectores reutilizables y mapas columna/ejemplo → tabla | IDs de dos partes; cardinalidad many_to_one fija aunque relaciones diferentes puedan existir; faltan collations, pruebas de cardinalidad y contrato explícito de JOIN multibase |
| scripts/download_embedding_model.py | Fijar modelo multilingüe, revisión y huella de pesos; descargar/verificar archivos concretos por HTTPS | Modelo local en .cache/models/paraphrase-multilingual-MiniLM-L12-v2 y manifiesto | Modelo agnóstico de esquema; los índices no lo son. Etapa 1 preserva ambos |
| src/explorador.py | Cargar modelo y grafo, calcular similitudes entre pregunta y tres índices; ofrecer retrieval determinista auxiliar | Ranking, puntuaciones y contexto de tablas; carga caché si fecha >= graph.pkl o reconstruye si inválida | Búsqueda global de un único índice histórico; no ruta por fuente ni verifica manifiesto/huella al cargar caché de ejecución |
| src/services/explorer_tools.py | search_tables y table_neighbors sobre Explorer; restringe tamaño de resultados | Metadatos de candidatos, nombres, scores y vínculos tipados | Una tabla se identifica como schema.tabla; no fuente, camino de varios saltos ni contrato JOIN/COLLATE completo |
| src/agent_explorador_langchain.py | AgentExplorerLC con tool calling GPT-OSS-120B; decidir tablas exactas antes de generar SQL | deliver_final_tables(tables, reasoning), trace, iteraciones, uso de tokens; error vacío al no concluir | No puede expresar explícitamente fuente, no disponibilidad o conflictos de dominio; la selección de tablas actualmente implica SIDINACC |
| src/services/agent_services.py | Unificar proveedor/modelo con LangChain, retry para rate limit y recuperación excepcional de tool call mal formado | ChatGroq, adaptadores opcionales Ollama/DeepSeek; mensajes de herramientas | Tecnología reutilizable; el fallback recupera JSON sin interpretar dominio y requiere validación posterior |
| src/agent_generator_langchain.py | Recibir pregunta, razonamiento y metadata de tablas seleccionadas; generar T-SQL vía herramienta entregar_sql | SQL o error estructurado; fallback SELECT de texto plano; no ejecuta | Prompt explícito SIDINACC y [schema].[tabla]; no conoce IDs calificados, bridges, COLLATE ni semántica SIA |
| src/services/security_check.py | Parsear con dialecto T-SQL en SQLGlot, aplicar lista permitida de tablas y operaciones | AST o SecurityError; traversal de scopes permite CTE/subconsultas dentro de límites | Rechaza source.catalog; solo nombres schema.tabla. Restringe objetos, no comprueba todas las columnas del contexto ni validez de JOIN |
| src/semantic_policy.py | Aclaraciones de estado/período y defensas deterministas sobre indicadores SIDINACC | Texto de aclaración; validación de AST y filtros; reglas compartidas en prompts | Expresiones regulares sin conocer fuente; pueden bloquear preguntas válidas de casos activos, planes vigentes, etc. en SIA. No cambiar hasta etapa 3 |
| src/agent_ejecutor.py | Validar semántica y SQL; ejecutar SELECT acotado con cuenta de lectura; formular respuesta en español | Columnas, filas, row_count, truncated, elapsed_ms, answer; tratamiento literal para distribuciones de indicadores | Conexión a una base; no distingue orígenes ni verifica transacción multidominio; las reglas de respuesta mezclan conceptos SIDINACC |
| src/query_pipeline.py | Composición por dependencias inyectables, carga graph.pkl, inicializa tres agentes, orquesta por etapa | Estado success/stage/exploration/generation/execution/error, resultado por pregunta | Un grafo, una política global, una conexión predeterminada; no manifiesto obligatorio en runtime ni clasificación de fuente |
| app.py | Chat temporal Streamlit, detalles SQL/tablas/filas, historial por sesión | Presentación local, paginación; limpia historial y pipeline | Muestra base sintética en singular; sin memoria conversacional real y habilita por presencia de graph.pkl. No desarrollar React en esta fase |

### 3.1 Modelo de datos semántico y relaciones

El extractor asigna a cada tabla una entrada con nombre, esquema, descripción, columnas y FK. Cada FK incluye constraint_name, from_table, from_column, to_table, to_column y ordinal. Varias columnas de una FK compuesta se mantienen en la colección; el grafo agrupa relaciones cuando hay más de una arista de la misma pareja. No inventa constraints ni modifica SQL Server.

Los enlaces inferidos históricos se activan solo tras aprobación explícita. Se preservan como kind=inferred e is_declared_fk=false. El resumen de vecinos devuelve columnas de enlace y tipo pero pierde ordinal, constraint_name y detalle semántico; para relaciones multibase será importante no perder esos campos.

La relación futura de persona entre SIA y SIDINACC tendrá tres partes y collation explícita; el contrato futuro deberá diferenciar FK física, relación lógica verificada y relación propuesta pendiente. Un enlace pendiente no debe ser utilizable por el generador. No se ha modificado el grafo en etapa 1.

### 3.2 Recuperación semántica

El modelo SentenceTransformer paraphrase-multilingual-MiniLM-L12-v2 genera históricamente vectores de 384 dimensiones. Se indexa:

1. Texto de tabla: identificación, descripción, nombres y descripciones de columnas.
2. Texto de cada columna: identificación y descripción individual.
3. Preguntas de ejemplo: cercanía pregunta-pregunta.

Todos los vectores se normalizan. La pregunta se codifica y cada similitud es producto punto, equivalente al coseno sobre vectores unitarios. Puntuación por tabla: máximo de similitud de tabla, de cada columna asociada y de cada ejemplo asociado. No es suma ni media. El índice contiene table_names, table_embeddings, col_texts, col_to_table, col_embeddings, example_texts, example_to_table y example_embeddings.

El método auxiliar Explorer.retrieve usa top_k=5, min_score=0.55, relative_gap=0.85, expand_hops=1, neighbor_relative_gap=0.7 y neighbor_floor_ceiling=0.5 como valores predeterminados; puede cargar best_retrieval_params.json si existe. Si el mejor score está debajo del umbral, retiene el mejor candidato; incorpora vecinos por umbral. Advertencia: el bucle expand_hops vuelve a iterar sobre los mismos vecinos directos y no realiza un recorrido BFS real. La ruta principal AgentExplorerLC, sin embargo, llama search_tables (máximo 6 resultados por búsqueda) directamente sobre _combined_scores, y utiliza table_neighbors para exploración. Por tanto no atribuir a la ruta principal todos los filtros de Explorer.retrieve. No se ha medido recall con dos dominios.

El agente puede reformular búsquedas, consultar vecinos y termina entregando nombres de tablas y razonamiento. Limita iteraciones a 8; el pipeline valida que existan las tablas y que no excedan 8 ni 32.000 caracteres de contexto. search_tables trunca descripción a 2.000 caracteres y lista hasta 80 columnas; table_neighbors devuelve hasta 12 vecinos y 20 relaciones. El generador recibe metadata de las tablas elegidas (columnas completas, FK, inferidas), no todas las tablas de la base. El prompt de generación serializa columnas/FK/inferidas; no representa por separado toda la descripción/reglas de cada nodo.

### 3.3 Seguridad, conexión y semántica

La cuenta dedicada debe pertenecer a db_datareader, no a db_owner ni sysadmin; se controla lista de permisos efectivos de servidor, base, esquemas y objetos. No se prueban escrituras. La verificación está ligada a la base de contexto, por lo que no acredita permisos de la segunda base por sí sola. Se debe diagnosticar individualmente antes de permitir cualquier ejecución multibase.

El validador exige una sentencia SELECT (incluido WITH ... SELECT), rechaza operaciones DDL/DML, SELECT INTO, instrucciones de sesión, extensiones ajenas a T-SQL, funciones anónimas no permitidas, expresiones Dot y tablas de sistema/fuentes externas. Restringe tablas a las seleccionadas. La consulta se valida antes del acceso a SQL Server y vuelve a validarse en el ejecutor. La ausencia de verificación de cada columna y JOIN es un límite técnico de la línea base; no representa certificación institucional.

Política SIDINACC: no inferir semántica de 0/1/NULL de BIT_eliminado, FAD_inActiva, EST_inActivo; no asumir período vigente por MAX de RCS_idPeriodo ni año/fecha; no agregar filtros de estado por defecto; distinguir registros historizados de personas/familias únicas. El código usa una aclaración previa basada en palabras como activo/vigente/este año y validaciones AST de filtros/COALESCE/MAX. No trasladar esta política indiscriminadamente a SIA, donde existen estados explícitos y reglas funcionales confirmadas. No interpretar estados desconocidos ni resolver reglas institucionales por similitud.

### 3.4 Ejecución, respuesta y UI

SQLSERVER_MAX_ROWS por defecto 200, límites 1–1.000; SQLSERVER_TIMEOUT por defecto 10 s, límites 1–60 s; login timeout 5 s; autocommit desactivado. Ejecuta configuraciones de sesión fijas SET LOCK_TIMEOUT, ROWCOUNT (límite+1) y TEXTSIZE 8192, fetchmany(límite+1) para indicar truncamiento; máximo 50 columnas con alias únicos. La conexión termina con rollback y cierre. Los valores se normalizan a JSON; las fechas/decimales pueden convertirse a texto. Los límites no demuestran que agregados y joins sean siempre baratos.

El LLM de respuesta recibe hasta 50 filas, valores textuales hasta 500 caracteres y máximo aproximado 14.000 caracteres de datos, más SQL, pregunta, cantidad de filas totales/incluidas y banderas de truncamiento. El README histórico menciona 10 filas pero el código restaurado usa 50; solo la función especial literal de distribución muestra hasta 10. Una distribución literal agrupada de indicadores numéricos se responde sin LLM y preserva NULL y el significado pendiente. No se debe extrapolar muestras ni inventar cifras. Para la fase de desarrollo, restringir datos a sintéticos; una política avanzada de privacidad está fuera de etapa 1.

Streamlit conserva hasta 40 mensajes en la sesión (no almacena memoria semántica persistente), presenta detalles y páginas de 20 filas. QueryPipeline ejecuta cada pregunta con datos nuevos. Los errores de conexión y proveedor se sanitizan; el pipeline explicita la etapa y tipo de excepción y no imprime configuración privada, aunque devuelve errores concretos del generador/validador que deberán revisarse en adaptación futura.

## 4. Pruebas y evidencia original

La batería tests/ usa escenarios sintéticos, mocks y verificaciones de AST: test_app (disponibilidad, paginación e historial), test_catalog (FK compuestas y exclusión de inactivas), test_e2e_comparison (equivalencia de resultados con alias/orden/identificadores extra), test_executor (límite, cierre, validación previa, respuesta fundada y contexto parcial), test_permissions (rechazo de permisos elevados/desconocidos), test_pipeline (validación previa y datos frescos), test_security (SELECT permitidos y bloqueos), test_semantic_enrichment (esquema de salida estricto y separación de aprobación), test_semantic_policy (aclaración, NULL y filtros implícitos). La cifra histórica de 68 pruebas automatizadas aprobadas no se toma como ejecución actual.

scripts/test_e2e.py usa Groq → recuperación → SQL → SQL Server → respuesta, y controles SELECT independientes de conteo general, territorios, personas distintas, período explícito, literal de indicadores y clarificaciones. Compara valores permitiendo alias, reordenación y columnas adicionales. Es distinto de pytest con dobles. Su reporte histórico es artifacts/e2e_results.json, y ejecutar el script original actualiza ese archivo; si se reproduce, preservar primero el informe histórico o dirigir nueva evidencia a una copia separada. Reproducir únicamente con fuentes sintéticas y permiso de lectura. scripts/report_acceptance.py y los manifiestos históricos no acreditan la etapa actual.

## 5. Impacto futuro sin implementación

| Área | Reutilización | Evolución propuesta |
|---|---|---|
| SQL Server / pymssql | Conserva gestor de conexión, límites y protección de secretos. | Etapa 3: verificar permisos efectivos de cada base autorizada, consultar con tres partes, bloquear otras bases y servidores; usar una conexión cuando ambas sean accesibles en la misma instancia. |
| Extracción / catálogo | Mantener lectura metadata-only y aprobación humana. | Etapa 2: extraer por base, preservar collation, PK ordinal, FK compuesta, vistas autorizadas y evidencia de schema drift. Definir ID canónico base.esquema.objeto. |
| Evidencia semántica | Reusar únicamente conocimiento histórico compatible y procedencia. | Etapa 2: integrar reglas de SIA y relaciones verificadas; conservar incertidumbre de indicadores SIDINACC; separar propuesta de activos. |
| Grafo | NetworkX DiGraph sigue siendo adecuado para la investigación local. | Etapa 2: añadir base como atributo, IDs inequívocos y colección de relaciones con cardinalidad, procedencia, columnas, COLLATE y condiciones JOIN. Evaluar si múltiples relaciones entre pareja justifican MultiDiGraph. |
| Índices | Reusar SentenceTransformer y tres señales; pesos locales sin descargar de nuevo. | Etapa 2: reconstruir índices para nuevos IDs y catálogo revisado; comprobar huellas de modelo, catálogo, esquema e índices y no cargar caché histórica por fecha únicamente. |
| Explorador | Mantener búsqueda semántica + tool calling. | Etapa 2: incorporar ámbito/fuente reversible, búsqueda global y por fuente, vecinos y caminos con todos los saltos y relaciones; limitar contexto sin eliminar tabla puente necesaria. |
| Generador | Mantener T-SQL, llamada estructurada y contexto acotado. | Etapa 3: identificar tres partes, exigir JOIN verificado y collation declarada; respetar cardinalidad y semántica del dominio; no inventar condiciones. |
| Validación | Mantener SQLGlot y rechazo fail-closed. | Etapa 3: autorizar tres partes solo para las dos bases y objetos contenidos en contexto; validar columnas, JOIN y COLLATE de enlaces verificados; adaptar política a fuentes. |
| Ejecución / respuesta | Mantener controles SQL Server, formato de resultados, respuesta fundada y manejo seguro de errores. | Etapa 3: reportar fuentes efectivamente usadas; conservar truncamiento, medir latencia y exactitud contra consultas de control; no equiparar personas y casos. |
| Pipeline / UI | Mantener inyección de dependencias, una consulta por pregunta y Streamlit. | Etapa 3: consumir catálogo validado, incorporar resultado de routing, aclaración/no disponible y diagnósticos por etapas. Sin React en esta fase. |

### 5.1 Alternativas preliminares de router (Etapa 2)

**A — Router integrado en explorador existente.** Primera búsqueda global, reformulación y filtros por dominio como herramientas; selección inicial reversible a partir de evidencia. Ventaja: evita una invocación adicional al LLM y aprovecha búsqueda y relaciones existentes. Riesgo: el modelo debe expresar intención, entidades, fuente, necesidad de aclaración y ampliar dominio bajo presupuesto de contexto; requiere controles de formato y evaluación por categoría.

**B — Router independiente de decisión semántica.** Devuelve SIA, SIDINACC, ambas, aclaración o no disponible, junto con evidencia de intención; el explorador lo consume como preferencia, no filtro irreversible. Ventaja: trazabilidad aislada y validación separada. Riesgo: mayor latencia, costo/tokens y error en cascada si restringe prematuramente la búsqueda.

**C — Router híbrido local/LLM.** Recuperación inicial por embeddings globales y dominios; LLM resuelve solo ambigüedades o combinaciones. Ventaja: potencial menor costo en preguntas simples. Riesgo: usar umbrales no calibrados como regla de negocio o convertir similitud en un juicio definitivo.

Comparar A/B/C con conjuntos de preguntas SIA, SIDINACC, ambas, ambiguas y de información inexistente; medir fuente correcta, cobertura de entidades/relaciones, precisión de resultados y costo/tiempos sin alterar reglas. Preferencia preliminar por A debido a la arquitectura existente y para evitar llamadas redundantes; no es selección definitiva ni se implementa en etapa 1.

## 6. Pendientes para decisión humana

- Corroborar inventario vivo de ambas bases y drift del catálogo histórico; las revisiones de archivos/migraciones no sustituyen metadatos aplicados.
- Confirmar acceso de lectura y relaciones interbase (incluido SQL COLLATE) con diagnósticos reproducibles; no cambiar datos ni permisos.
- Conservar diferencia entre información institucional actual y snapshot operativo según pregunta y semántica confirmada.
- Revisar reglas funcionales vigentes, en especial RN-040 provisional y las definiciones de indicadores; no inventar reglas.
- Establecer nueva línea base real con Groq únicamente contra SQL Server sintético cuando el entorno permita conexiones. Los errores de DNS/TCP se separan de defectos del código.
- No regenerar catálogo, índices ni grafo, ni implementar router/generador/validador/ejecutor multibase en esta etapa.

**Conclusión del análisis estático:** la arquitectura original está modularizada y es reutilizable. El principal acoplamiento a SIDINACC reside en nombres de dos partes, extracción y permisos del catálogo actual, política semántica global, scripts de aprobación específicos y contrato del contexto/generador. Separar dominio, evidencia y conocimiento activado es la base de una evolución de menor riesgo.
