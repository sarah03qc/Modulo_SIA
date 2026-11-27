# Informe consolidado de pruebas — SIA-CENCINAI

Autora: Sarah Priscilla Quesada Chaves.
Fecha del corte: 2026-11-27.
Fuentes: código vigente, `docs/functional/FUNCTIONAL_SPEC_v0.8.md`
y las corridas locales de esta fecha.

Este informe registra lo que se ejecutó en el equipo de desarrollo.
No es una certificación de producción, de carga ni de la sesión
institucional de SIDINACC.

## 1. Resumen ejecutivo

La corrida integral de 2026-11-27 terminó sin fallos ni pruebas
omitidas en las suites que se lanzaron.

- API (Jest): 261 aprobadas, 0 fallidas, 0 omitidas. 38 suites.
- Web (Jest): 36 aprobadas, 0 fallidas, 0 omitidas. 13 suites.
- Navegador: 11 aprobadas, 0 fallidas, 0 omitidas.

La cobertura de líneas de esa corrida fue 75.98 % en la API
(4709/6197) y 54.99 % en la web (1150/2091). Jest no mide el
recorrido de Playwright, así que el porcentaje de la web no incluye
los flujos E2E.

Dos verificaciones que estaban abiertas quedaron ejecutadas, sin
cambiar reglas funcionales:

- Después de reprogramar, la actividad no admite realizada,
  cancelada ni una segunda reprogramación. Eso coincide con RN-015.
- Exportar fuera del ámbito autorizado responde 401, 403 o 404,
  según el caso, y el cuerpo no trae el expediente ni el identificador.

## 2. Inventario de suites

### API — `apps/api/tests` (Jest)

| Suite | Pruebas |
| --- | ---: |
| `concurrencia-local.test.js` | 2 |
| `escenarios-criticos.test.js` | 5 |
| `referencias-en-vivo.test.js` | 1 |
| `exportacion-ambito.test.js` | 3 |
| `reference-live.test.js` | 5 |
| `reporteria-sql.test.js` | 2 |
| `institutional-live.test.js` | 9 |
| `reference-service.test.js` | 24 |
| `institutional-http.test.js` | 5 |
| `reporteria-http.test.js` | 5 |
| `reference-http.test.js` | 9 |
| `authorization-model.test.js` | 17 |
| `proceso-http.test.js` | 4 |
| `ciclo-http.test.js` | 3 |
| `http.test.js` | 7 |
| `sidinacc-reader-permissions.test.js` | 2 |
| `reporteria-corte.test.js` | 20 |
| `reporteria-servicio.test.js` | 7 |
| `reporteria-informe.test.js` | 8 |
| `ciclo-sql-local.test.js` | 3 |
| `posibles-referencias.test.js` | 16 |
| `database-gateway.test.js` | 5 |
| `consulta-superior.test.js` | 5 |
| `database-connectivity.test.js` | 1 |
| `ciclo-servicio.test.js` | 15 |
| `ciclo-repositorio.test.js` | 3 |
| `reference-rules.test.js` | 10 |
| `institutional-policy.test.js` | 20 |
| `atenciones-servicio.test.js` | 4 |
| `proceso-servicio.test.js` | 12 |
| `catalogos-fidelidad-pendientes.test.js` | 5 |
| `reglas-prioridad.test.js` | 1 |
| `load-config.test.js` | 5 |
| `programacion-servicio.test.js` | 8 |
| `fecha-local.test.js` | 3 |
| `logger.test.js` | 1 |
| `escrituras-sql-locales.test.js` | 4 |
| `proteccion-proceso.test.js` | 2 |

### Web — `apps/web/tests` (Jest)

| Suite | Pruebas |
| --- | ---: |
| `fidelidad-vistas.test.jsx` | 3 |
| `envio-referencia.test.jsx` | 2 |
| `bienvenida.test.jsx` | 6 |
| `paginas-recuperacion.test.jsx` | 6 |
| `reporteria.test.jsx` | 3 |
| `recorrido.test.jsx` | 1 |
| `inicio.test.jsx` | 2 |
| `casos-carrera.test.jsx` | 1 |
| `expediente.test.jsx` | 2 |
| `programacion.test.jsx` | 1 |
| `atenciones-paneles.test.jsx` | 1 |
| `resultados.test.jsx` | 4 |
| `estado-tecnico.test.js` | 4 |

### Navegador (Playwright, Chrome)

| Configuración | Spec | Pruebas |
| --- | --- | ---: |
| `playwright.config.mjs` | `tests/visual/inicio.spec.mjs` | 3 viewports |
| `playwright.config.mjs` | `tests/visual/laboratorio.spec.mjs` | 3 viewports |
| `playwright.referencias.config.mjs` | `expediente-critico.spec.js` | 1 |
| `playwright.referencias.config.mjs` | `posibles-referencia.spec.js` | 2 |
| `playwright.referencias.config.mjs` | `referencias-navegador.spec.js` | 1 |
| `playwright.informes.config.mjs` | `tests/e2e/informes-ambito.spec.mjs` | 1 |

La visual se ejecutó con un worker y `SIA_VISUAL_CHROME=1`.
Referencias e informes usan la aplicación en `http://127.0.0.1:5174`
y la API en `http://127.0.0.1:4000`.

## 3. Resultados de la corrida del 2026-11-27

| Suite | Aprobadas | Fallidas | Omitidas | No ejecutadas en este corte |
| --- | ---: | ---: | ---: | --- |
| API Jest | 261 | 0 | 0 | Ninguna de las 38 suites |
| Web Jest | 36 | 0 | 0 | Ninguna de las 13 suites |
| Playwright visual | 6 | 0 | 0 | — |
| Playwright referencias | 4 | 0 | 0 | — |
| Playwright informes | 1 | 0 | 0 | — |

No se ejecutó en este corte el script SQL
`database/sia-cencinai/tests/010_schema_validation.sql`.
No forma parte de Jest ni de Playwright.

Comandos de la corrida integral, desde el repositorio:

- `apps/api`: `node --env-file=.env run-tests.js --coverage`
- `apps/web`: `npx jest --runInBand --coverage`
- raíz: Playwright visual, referencias e informes, en ese orden

Evidencia numérica: `.local/api-final.json` y `.local/web-final.json`.
Esos archivos son locales y no forman parte del producto.

## 4. Cobertura de la misma corrida

| Capa | Líneas | Ramas | Funciones | Sentencias |
| --- | --- | --- | --- | --- |
| API | 75.98 % (4709/6197) | 64.51 % (3204/4966) | 83.98 % (1091/1299) | 76.34 % (4866/6374) |
| Web | 54.99 % (1150/2091) | 50.88 % (1289/2533) | 44.39 % (317/714) | 54.99 % (1179/2144) |

El porcentaje no mide por sí solo la cobertura funcional.
Varios repositorios SQL quedan poco cubiertos por el instrumentador
porque el flujo real entra por HTTP y Playwright, que Jest no cuenta.

## 5. Matriz funcional por módulo

La columna de resultado describe la corrida, no un porcentaje inventado.

| Módulo | Qué se ejecutó | Resultado |
| --- | --- | --- |
| Identidad de desarrollo | Capacidades y credencial | Aprobado. No es SIDINACC |
| Personas y ámbito | Búsqueda y filtros | Aprobado en vivo |
| Posibles referencias | Alta, 400, 500 y red | Aprobado |
| Referencias | Envío y permiso entre oficinas | Aprobado. Un consecutivo |
| Sesión y apertura | Admisión y dos aperturas | Aprobado. Un caso activo |
| Expediente | Ciclo contrastado con SQL | Aprobado en Playwright |
| Atenciones | Individual, grupal y duplicado | Aprobado y persistido |
| Programación | Alta, reprogramar y cancelar | Aprobado. Ver sección 6 |
| Documentos y cierre | Carga, PDF y dos cierres | Aprobado. Un cierre |
| Reportería | Informe y consolidación ajena | Aprobado en ese alcance |
| SQL Server local | Concurrencia y pool | Aprobado, alcance corto |

## 6. Escenarios verificados en esta consolidación

### Reprogramación

Regla consultada: RN-015 y el texto vigente de programación en la
especificación v0.8. Solo se resuelve una actividad `PROGRAMADA`.
La reprogramación exige motivo y una fecha distinta de la vigente,
igual o posterior a hoy. No hay una transición posterior acreditada.

Ejecución en `escenarios-criticos.test.js`, con actividad sintética:

| Intento posterior | HTTP | Efecto en SQL |
| --- | --- | --- |
| `REALIZADA` | 409 `CONFLICT` | Sigue `REPROGRAMADA` |
| `CANCELADA` | 409 `CONFLICT` | Sigue `REPROGRAMADA` |
| Segunda `REPROGRAMADA` | 409 `CONFLICT` | Sigue `REPROGRAMADA` |
| Misma clave de la primera reprogramación | 200, `repetida` | El historial no crece |
| Regional marca `REALIZADA` | 403 `FORBIDDEN` | Sin cambio |

El mensaje de conflicto es «La actividad ya no está programada.»
El cuerpo no incluye el identificador sintético ni texto SQL.
No se agregó una transición nueva.

### Exportación y ámbito

Reglas consultadas: RN-020, RF-050, RF-054 y RNF-004.
La prueba `exportacion-ambito.test.js` usa un caso sintético ya
existente de Hatillo. No crea filas.

Expediente `GET /api/ciclo/casos/:id/exportacion`:

| Identidad | HTTP | Código |
| --- | --- | --- |
| Oficina Local de Hatillo | 200 | PDF |
| Oficina Local 504 y Pérez Zeledón | 404 | `NOT_FOUND` |
| Establecimiento, otra región, Nacional y sin capacidades | 403 | `FORBIDDEN` |
| Sin credencial | 401 | `AUTHENTICATION_NOT_CONFIGURED` |
| Credencial no registrada | 401 | `UNAUTHORIZED` |

Listado `GET /api/proceso/casos/exportacion`:

| Identidad | HTTP | Contenido |
| --- | --- | --- |
| Oficina de Hatillo | 200 | CSV que incluye su caso sintético |
| Oficina 504 y Región Brunca, sin filtro ajeno | 200 | CSV sin identificadores `SYN-1100102` |
| Filtro de establecimiento o región fuera del ámbito | 403 | `FORBIDDEN` |
| Establecimiento y cuenta sin capacidades | 403 | `FORBIDDEN` |
| Sin credencial / credencial desconocida | 401 | Los códigos de arriba |

Consolidación `GET /api/reporteria/oficina/consolidacion`:
Oficina 504 con el establecimiento de Hatillo, el establecimiento
y la Región Brunca reciben 403 `FORBIDDEN`. No se entrega el libro.

En los rechazos, el JSON solo tiene `error.code` y `error.message`.
No viajan el PDF, el identificador de la persona ni texto de SQL.
El 404 de otra oficina no confirma que el caso exista.

### Otros escenarios ya ejecutados y repetidos en esta corrida

- Dos aperturas simultáneas: 201 y 409, una fila `ACTIVO`.
- Dos cierres con la misma clave: 201 y 200; el reintento es `repetida`.
  Con claves distintas queda un solo cierre.
- Dos envíos del mismo consecutivo: una sola referencia.
- Doce consultas paralelas, un error de SQL y la consulta siguiente.
  `@@TRANCOUNT` queda en 0. No es una prueba de capacidad.
- Playwright del expediente contrastó la pantalla con los conteos
  de valoración, plan, atención, documento, coordinación, cierre
  y programación, y después retiró solo ese residuo.
- El informe analítico se generó en los cuatro ámbitos de desarrollo.

## 7. Defectos corregidos en las auditorías de pruebas

Estos cambios ya están en el código y las suites actuales pasan.
No se reabrieron como fallos en la corrida del 2026-11-27.

| Hallazgo | Corrección |
| --- | --- |
| El error del pool terminaba el proceso | El pool se marca y se vuelve a abrir |
| Una excepción fatal quedaba a medias | Lo recuperable sigue; lo demás termina |
| Filtros de Casos no repetían la consulta | Se copia el criterio y se ignora lo viejo |
| El consecutivo de Posibles chocaba por ámbito | Se cuenta en SQL y el manifiesto va después |
| La limpieza no retiraba atención o cierre | Borra solo los hijos de la marca |

No hubo un defecto de producto en la reprogramación posterior ni en
la exportación fuera de ámbito. El comportamiento observado coincide
con las reglas citadas. Se agregaron las regresiones de las secciones
anteriores.

## 8. Riesgos y verificaciones pendientes

### Límite del desarrollo actual

- La cobertura de Jest no incluye Playwright. Varias pantallas
  siguen por debajo de la mitad de sus líneas en la medición de Jest
  aunque el flujo principal ya se recorrió en el navegador.
- La prueba de pool es corta y controlada. No estima usuarios
  concurrentes ni el tamaño de producción.
- RN-015 deja la actividad reprogramada sin una transición posterior.
  La especificación lo registra como limitación vigente. Habilitar
  realizada, cancelada o una nueva reprogramación exigiría una
  decisión funcional, no un ajuste de prueba.
- RF-081 conserva la consulta directa de programación para Regional
  como no disponible. En esta corrida Regional recibe 403 al intentar
  resolver una actividad. Eso no habilita el listado regional.
- Pueden existir dos sesiones en la misma fecha y lugar. No hay una
  regla confirmada que lo prohíba.
- Los KPI 11 y 12 de reportería siguen en la formulación provisional
  ya documentada. Esta corrida no los ratifica.
- El script de validación de esquema SQL no se ejecutó en este corte.
- La descarga que el navegador consume como blob deja el buffer de
  Playwright vacío. El clic obtuvo HTTP 200 y los bytes se leyeron
  de esa misma URL. No se observó un archivo distinto en SQL.

### Dependencia institucional de UTIC

- La sesión institucional de SIDINACC sigue `NEEDS_VALIDATION`.
  Las identidades `dev-*` son dobles de desarrollo. Un 401
  `AUTHENTICATION_NOT_CONFIGURED` describe esa ausencia. No prueba
  el mecanismo productivo.
- La réplica `SIDINACC_LOCAL` es de solo lectura y local. No acredita
  la integración productiva ni el directorio institucional.
- No se usaron datos reales de personas, salud ni credenciales.
  Los resultados no se extienden a un ambiente institucional.
