# SIA-CENCINAI — agente SQL multibase, etapa 1 de 3

Fecha: 3 de diciembre de 2026. Alcance: diagnóstico y preparación.
Estado: COMPLETED técnico de etapa 1; PENDING_USER_APPROVAL para iniciar etapa 2. Historial: inicialmente BLOCKED para las pruebas reales mientras no se ejecutara el diagnóstico
en PowerShell normal; no se inicia la etapa 2.

## A. Organización y recursos
- Clon original: 02b67507a330c35aed897c92a7be87726076ac0b; origen
  sarah03qc/agente-consultas-sql. La carpeta encontrada era
  services/agente-consultas-sql; se normalizó a services/agente-sql-cencinai.
- Se guardaron 30 archivos modificados/agregados por el intento previo de
  adaptación en .local/sql-agent-phase2-wip-20261203, fuera del agente y Git.
  Se restituyó el árbol original y se comprobó su estado limpio antes de
  quitar Git interno. No se incorporó ese trabajo a la línea base.
- Revisión Chinook: 1fb56037e5208d345dd37ed410114038ed823a17. Se quitaron
  únicamente .git del agente y reference/.git; .git principal permanece.
- Se retiró el entorno virtual incompleto creado previamente; el nuevo
  entorno independiente se prepara desde PowerShell normal. No se copiaron
  paquetes instalados, ni se modificó la carpeta original de respaldo.
- Existían .env, .env.example, modelo descargado, catálogos históricos,
  grafo, índices, manifiestos, evidencias y referencia; no se necesita
  copiar recursos adicionales. Se conservan los 18 archivos de artefactos históricos.
- Se verificó git check-ignore de .env, .cache, artifacts, reference y la
  reserva local previa; .gitignore también cubre entorno, resultados, cachés,
  archivos compilados y logs. No se hicieron commits ni pushes.

## B. Arquitectura original
Ver ETAPA-1-ARQUITECTURA.md, documento complementario. Flujo conservado:
metadatos → catálogo técnico → enriquecimiento LLM → propuesta/revisión
humana → catálogo aprobado → grafo NetworkX → índices multilingües →
explorador LangChain → generador T-SQL → SQLGlot/políticas semánticas →
ejecutor pymssql → respuesta basada en los resultados. Sin cambios de
runtime en esta etapa.

## C. Entorno
- Python 3.12.2 detectado. El lock contiene 94 dependencias: las 94 versiones
  coinciden con los paquetes del respaldo, comprobadas sin copiarlo.
  Se usaron temporalmente mediante PYTHONPATH y PYTHONDONTWRITEBYTECODE,
  solo para las pruebas de código en esta sesión.
- El intento pip install del entorno aislado falló por DNS (Errno 11001).
  Se solicitó instalación del nuevo virtualenv en PowerShell normal. El usuario completó la instalación en PowerShell normal. Se verificaron 94/94 versiones del lock, pip check sin dependencias rotas e importaciones de pytest, pymssql, sqlglot, networkx y streamlit correctas.
- Integridad de artefactos históricos: 5/5 SHA256 coinciden con
  approval_manifest.json. Modelo local multilingual MiniLM: 10/10 archivos
  coinciden con download_manifest.json, incluidos pesos.
- Configuración .env: variables SQLSERVER_USER/PASSWORD y GROQ_API_KEY
  presentes, modelos declarados; usuario coincide con cencinai_reader,
  base configurada SIDINACC_LOCAL. No se divulgan valores privados.
- Conexión local TCP denegada por aislamiento de Windows: 10013; no permite
  verificar acceso, autenticación ni permisos en esta sesión. No constituye
  evidencia de fallo de credenciales o de SQL Server.
- Disponibilidad Groq: modelos y prompt constante verificados en PowerShell normal; línea base sintética aprobada.

## D. Línea base funcional
- Catálogo técnico: 12 tablas, 58 columnas y 11 relaciones físicas.
- Catálogo enriquecido histórico: 4 relaciones inferidas aprobadas adicionales.
- Grafo: 12 nodos y 15 aristas. Índices: 12x384 tablas, 58x384 columnas,
  24x384 ejemplos; verificados contra manifiesto e inspeccionados.
- 74 pruebas originales no visuales aprobadas (3,28 s), con dependencias
  históricas temporalmente accesibles. El README refiere 68 históricas:
  no representa la cantidad exacta actual.
- Carga efectiva del modelo: exit 0, inferencia offline de una frase sintética produjo vector (1, 384). Pruebas de UI: 5/5 aprobadas en PowerShell normal (11,94 s); la sesión aislada no había finalizado la ejecución. Ejecución real SQL/Groq: verificada posteriormente por el usuario. Las pruebas de código no acreditan exactitud SQL.
- La comparación de controles sobre SQL Server y el agente con Groq queda
  pendiente del acceso real fuera de esta sesión; no se regeneraron artefactos.

## E. Inventario de bases
Ver ETAPA-1-INVENTARIO.md y ETAPA-1-METADATOS-ESTATICOS.json. El DDL declarado incluye 47 tablas, 377 columnas, 74 FK y 1 vista en SIA; 15 tablas, 82 columnas y 18 FK en SIDINACC (12 tablas, 58 columnas, 11 FK en catálogo histórico). El inventario estático se debe contrastar con sys.* y las intercalaciones efectivas antes de
elaborar catálogo multibase. Las diferencias estáticas de SIDINACC incluyen 3 columnas de contacto familiar y 3 tablas de menores, evaluaciones e indicadores antropométricos, con 7 FK adicionales; no se ha comprobado si están instaladas. La evidencia de DDL/repositorio no acredita
que una migración esté aplicada.

## F. Relaciones entre fuentes
- Hecho reportado y comprobado por el usuario el 3/12/2026: vínculo
  SIA.vinculo_persona.per_id_persona y caso_ai.per_id_persona
  con SIDINACC.CAF_PERSONA.PER_idPersona. nvarchar(20), collation diferente.
- Aplicar COLLATE Latin1_General_100_CI_AS a PER_idPersona en comparación
  con SIA. No modificar collation. Cardinalidad lógica: vínculo a persona
  uno a uno potencial (puede faltar), caso histórico a persona muchos a uno.
- 4434 vínculos (4433 con persona), 796 activos y 650 cerrados (todos con
  persona); 4708 personas (275 sin vínculo). Evidencia aportada por usuario,
  no cifras reejecutadas en esta sesión ni constantes.
- La relación numérica de establecimiento se reportó comprobada previamente;
  las columnas, tipos y coincidencias deben verificarse contra el esquema
  actual. Otras relaciones territoriales no se presumen.
- El nuevo script scripts/diagnose_stage1.py registra metadatos y agregados, sin muestras de filas de personas. Ver ETAPA-1-DIAGNOSTICO.md para ejecución y condiciones.

## G. Conocimiento funcional
Ver ETAPA-1-DOMINIO.md. No convertir reglas provisionales en definitivas.
RN-040 requiere ratificación institucional; deben distinguirse eventos
realizados, asistencia efectiva, personas únicas, casos, estados,
referencias, posibles referencias, versiones de plan y snapshots.

## H. Impacto arquitectónico
Ver ETAPA-1-ARQUITECTURA.md. En etapa 2: evaluar router semántico independiente
frente a integración con explorador; grafo global calificado de tres partes,
relaciones verificadas, condiciones de unión, catálogo revisable e índices
coherentes. En etapa 3: generador, validador, ejecutor, pipeline,
evaluación integrada. No se elige ni implementa todavía ninguna alternativa.

## I. Preparación de etapa 2
Pendiente: instalación y verificación del entorno independiente, diagnóstico
real de las dos bases y Groq, compatibilidad entre metadata viva y catálogo
histórico, reproducción real del agente y sus controles. Revisar resultados
con la persona responsable antes de implementar arquitectura multibase.

Fuera de alcance: cambios funcionales en SIA, React, Datara, malnutrición
predictiva, autorización avanzada, escritura/DDL o permisos en las bases,
aprobación automática de conocimiento.


### Diagnóstico reproducible
El script independiente scripts/diagnose_stage1.py se verificó estáticamente y comprobó los manifiestos locales. Uso: python -m scripts.diagnose_stage1 --synthetic --groq; posteriormente añadir --baseline si las comprobaciones son satisfactorias. Se ejecutó el diagnóstico en la sesión aislada con --synthetic; terminó con código 1, TCP 10013, sin acceso SQL, sin llamadas a Groq. No se han ejecutado los controles SQL ni la línea base real. El resultado se guarda en results/diagnostic_stage1.json (ignorado por Git).


Actualización: instalación independiente completada y comprobada. Diagnóstico real solicitado al usuario con --synthetic --groq; pendiente de recepción de resultados.

## Actualización — diagnóstico real del 3/12/2026

El usuario ejecutó el diagnóstico en PowerShell normal. TCP accesible; ambas
bases con HAS_DBACCESS=1 y permisos efectivos de solo lectura verificados.
Groq confirmó modelos de exploración, generación y ejecución y completó
prompt constante sin datos. No se modificaron bases ni permisos.

Inventario vivo: SIA 47 tablas, 377 columnas de tabla y 9 de una vista,
74 FK; SIDINACC 15 tablas, 82 columnas, 18 FK, sin vistas.
Se corrigió un defecto exclusivo del script de diagnóstico: los códigos
de tipo de objeto de sys.objects estaban rellenados con espacios y debían
normalizarse al comparar. La evidencia viva confirma las ampliaciones
de SIDINACC: 24 columnas nuevas, 7 FK nuevas y 3 PK nuevas en tablas
nuevas; ninguna columna histórica eliminada o de tipo/nulabilidad cambiado
ni FK o PK histórica eliminada. Las adiciones de otras tablas no bloquean
la reproducción del subgrafo histórico. Regresión específica: 1 aprobada.

Controles sintéticos reales: 4434 vínculos, 4433 con persona, 1 sin ella
y sin caso; 796 casos activos y 650 cerrados con correspondencia total;
4708 personas, 4433 con vínculo; 1446 casos con su vínculo y con
establecimiento correspondiente. Coincidencias de oficina y región
1446/1446 acreditan consistencia empírica, todavía no semántica
institucional. No se convierten en nuevas reglas automáticamente.

Línea base Groq → agente original → SQL independiente: solicitada,
pendiente resultado. La línea base real se verificó posteriormente (ver cierre técnico).

## Cierre técnico de línea base (3/12/2026)

El usuario ejecutó --synthetic --groq --baseline en PowerShell normal. Los
tres conteos del pipeline original coincidieron con controles SQL independientes:

| Pregunta | Control SQL | Agente |
|---|---:|---:|
| Personas | 4708 | 4708 |
| Establecimientos | 661 | 661 |
| Familias | 3474 | 3474 |

Los tres llegaron a la etapa execution y matched=true. El modelo, el grafo,
los índices y las fechas de caché originales fueron compatibles. El informe
de diagnóstico vivo registra 47 tablas y 1 vista (386 columnas incluyendo
vista) en SIA y 15 tablas/82 columnas en SIDINACC, 74 y 18 FK respectivamente.
No se regeneró el conocimiento ni se modificó código del motor.
La evidencia acredita estos tres casos agregados, no todas las preguntas
posibles ni la capacidad multibase del agente original.

Revisión humana del diagnóstico antes de autorizar etapa 2.

Reejecución con el entorno independiente instalado: 75 pruebas no visuales aprobadas (74 originales + 1 regresión de diagnóstico), 2,99 s.

## Puerta de cierre de etapa 1

El usuario ejecutó tests/test_app.py desde PowerShell normal: 5 passed
in 11.94s. Resultado consolidado: 80 pruebas aprobadas (79 originales
y una regresión de diagnóstico); 0 fallos observados en las ejecuciones
completadas. Adicionalmente, 3/3 controles del pipeline real coincidieron
con SQL independiente, y las diez comprobaciones agregadas multibase
se realizaron con permisos de lectura. No se implementó la etapa 2.

Estado de ejecución: COMPLETED para el diagnóstico y preparación.
Estado de aceptación: PENDING_USER_APPROVAL. Se requiere revisión del
informe y autorización explícita antes de comenzar la etapa 2.
Las reglas institucionales pendientes, entre ellas RN-040, no se consideran
ratificadas por este diagnóstico. Ninguna modificación a la base de datos,
permisos, código operativo SIA o motor original.

Autorización explícita del usuario, 3/12/2026: cierre de etapa 1 aceptado e inicio de etapa 2 autorizado. No autoriza la etapa 3 ni aprobación final del catálogo.
