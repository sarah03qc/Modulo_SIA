# Diagnóstico reproducible de etapa 1

El script independiente no modifica el motor original, las bases, las
intercalaciones, los permisos ni los artefactos históricos. Escribe solamente
`results/diagnostic_stage1.json`, excluido de Git. El informe contiene metadatos
técnicos e indicadores agregados, no muestras de filas ni secretos.

Ejecutar **PowerShell normal** desde la raíz del agente, después de instalar las
dependencias del entorno virtual independiente y comprobar que ambos catálogos
locales contienen exclusivamente datos sintéticos:

~~~powershell
cd 'C:\Users\prisi\OneDrive\Escritorio\modulo\services\agente-sql-cencinai'
.\.venv\Scripts\python.exe -m scripts.diagnose_stage1 --synthetic
~~~

La opción sin `--synthetic` comprueba únicamente configuración, acceso,
permisos y metadatos. La opción `--synthetic` habilita controles agregados de
correspondencia por persona, casos activos/cerrados, vínculos, establecimientos
y candidatos de oficina/región (estos últimos requieren validación semántica).
La intercalación explícita se aplica solo al lado SIDINACC del ID textual.
El resultado no interpreta coincidencia de IDs como FK ni equipara snapshots
históricos del SIA con entidad institucional actual.

Para comprobar modelos configurados y realizar una llamada de prueba cuyo
mensaje constante no contiene información de SQL Server:

~~~powershell
.\.venv\Scripts\python.exe -m scripts.diagnose_stage1 --synthetic --groq
~~~

Solo con SQL, Groq y artefactos íntegros, reproducir opcionalmente el pipeline
original SIDINACC_LOCAL y contrastar tres preguntas de conteo con SELECT
independientes. Requiere que `.env` ya configure SIDINACC_LOCAL como catálogo
predeterminado. **No modificar credenciales ni artefactos para forzar el éxito.**

~~~powershell
.\.venv\Scripts\python.exe -m scripts.diagnose_stage1 --synthetic --groq --baseline
~~~

El baseline está bloqueado si el manifiesto o el modelo no concuerdan, las
fechas de archivos impedirían reutilizar el índice, cambian columnas/claves
históricas o falta el catálogo predeterminado correcto. Registra SQL de control,
resultado agregado esperado, observado (entero escalar), fase, hash del SQL
generado y coincidencia exacta, no respuestas textuales ni SQL libre del LLM.
Puede incurrir en consumo de Groq. No reutiliza las cantidades reportadas
por el usuario como constantes. Las tres pruebas son comprobaciones reales,
no simulaciones.

El script conserva los predicados del verificador original de permisos y
comprueba ambas bases (mediante USE de nombres constantes), permisos efectivos
de UPDATE por columna y acceso HAS_DBACCESS. La visibilidad del inventario está
acotada por los permisos de la cuenta dedicada. No intenta ejecutar DML/DDL.
Un código de salida distinto de cero señala bloqueo, fallo de control o
diagnóstico incompleto; revisar las secciones del JSON. Windows 10013 indica
denegación de acceso al socket desde el entorno de ejecución, no un resultado
de autenticación SQL Server. Las excepciones del proveedor y del controlador
no se imprimen para proteger credenciales y configuración.

Los detalles del inventario incluyen tablas/vistas, tipos, longitudes,
precisión, escala, nulabilidad, collation, PK/unique keys (incluidos compuestos),
FK y ordinales. El delta del catálogo SIDINACC histórico se compara por
atributos de columnas, PK y FK. Es un inventario técnico, no un nuevo catálogo
semántico. Se preserva todo archivo previo de catálogo, revisión y aprobación.
