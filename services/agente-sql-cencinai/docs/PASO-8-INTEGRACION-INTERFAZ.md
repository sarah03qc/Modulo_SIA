# Paso 8 — Integración del Asistente de datos

Fecha: 2026-12-10. Alcance: incorporar el agente multibase (Pasos 5–7.3.1) a SIA-CENCINAI como la funcionalidad **Asistente de datos**, sin modificar sus controles de autorización. Solo se usaron las bases sintéticas `SIA_CENCINAI` y `SIDINACC_LOCAL`.

## 1. Arquitectura

```
React (apps/web)  ──HTTP──>  Express (apps/api)  ──HTTP loopback──>  Servicio Python (8765)  ──>  SQL Server
  sin rol ni ámbito          req.acceso → contexto        verifica firma, matriz,              cuenta de
  solo la pregunta           Ed25519 firmado (60 s)       guardia AST, ejecutor sellado        solo lectura
```

- React solo envía `{ pregunta }` con la identidad de sesión ya existente (cabecera del cliente HTTP). No transmite identificadores, roles, capacidades, ámbitos, establecimientos ni políticas de campos.
- React nunca se comunica con el servicio Python; la dirección del agente solo existe en `apps/api/.env`.
- La autoridad sigue siendo Node (`req.acceso`); Python verifica la firma. No se tocó ninguna restricción del Paso 7.3.1 (matriz, guardia, ejecutor, auditoría, contrato).

## 2. Ruta en la interfaz

- Grupo de navegación **Análisis → Asistente de datos** (vista interna `asistente` de `Aplicacion.jsx`; la aplicación no usa enrutador por URL).
- Visible solo si `/api/proceso/contexto` devuelve `puedeUsarAsistente: true`, calculado en el servidor con `CAPABILITY.ASSISTANT_QUERY` (`assistant.query`). El grupo Análisis aparece si hay Reportería o Asistente.
- Si se alcanzara la vista sin capacidad, se muestra «Tu perfil no tiene acceso al Asistente de datos.» y no se hace ninguna solicitud. El servidor sigue respondiendo 403 en cualquier caso.

## 3. Componentes (`apps/web/src/funcionalidades/asistente/`)

| Archivo | Función |
|---|---|
| `cliente-asistente.js` | Adaptador mínimo sobre `SolicitarApi`: `ConsultarAsistente` (POST `/api/asistente/consultas`) y `ConsultarDisponibilidad` (GET `/api/asistente/disponibilidad`). Traduce errores HTTP a mensajes sin detalles técnicos. Límite de 2000 caracteres. |
| `presentacion.js` | Funciones puras: nombres visibles de bases, formato de valores (es-CR), columnas numéricas, agrupación de notas, TSV seguro, sugerencias por nivel. |
| `RespuestaAsistente.jsx` | Texto con Markdown seguro (sin HTML), valor destacado, tabla, notas, procedencia, copiar, acciones por estado. |
| `AsistenteDatosPagina.jsx` | Página: estado inicial, conversación, compositor, disponibilidad, «Nueva conversación». |
| `asistente.css` | Estilos con prefijo `asistente-datos-` sobre los tokens de `global.css`. |

Cambios fuera de la carpeta: `Aplicacion.jsx` (navegación, estado de conversación en memoria, limpieza al salir o cambiar de identidad) e `Icono.jsx` (icono `conversacion`).

## 4. Contrato utilizado

- `POST /api/asistente/consultas` con `{ pregunta }` (contrato 7.3 público filtrado por Node: `status`, `message`, `table.display`, `single_value`, `caption`, `notes`, `authorization`, `sources`, `databases`, `row_count`, `truncated`). `sql` y `technical` solo llegan con `ASSISTANT_TECHNICAL_DETAILS=true` en desarrollo; quedaron desactivados.
- Nuevo `GET /api/asistente/disponibilidad` → `{ disponible: boolean }` (exige `assistant.query`; consulta `/v1/salud` del servicio con 3 s de límite). Solo informa; no reemplaza el manejo de 503 en la consulta.
- Nuevo indicador `puedeUsarAsistente` en `/api/proceso/contexto`.
- La presentación (etiquetas de catálogo, títulos de columnas, mensajes de ámbito) se resuelve en el backend; React no reinterpreta códigos ni identificadores.

## 5. Comportamientos y estados

- **Inicio:** título «Asistente de datos», «¿Qué información necesitas consultar?», «Explora los datos institucionales mediante preguntas en lenguaje natural.» y sugerencias según el nivel (Establecimiento, Oficina Local, Región, Nacional). Las sugerencias completan el compositor; no envían.
- **Compositor:** área multilínea con crecimiento automático; Enter envía, Mayús+Enter agrega línea; 2000 caracteres con contador al acercarse; no envía vacío ni mientras hay una consulta en curso.
- **Procesamiento:** «Consultando los datos…» (`role="status"`), sin etapas simuladas ni transmisión parcial.
- **Éxito:** texto; `single_value` como cifra destacada; tablas desde `table.display` con encabezados fijos, columnas numéricas alineadas a la derecha, desplazamiento accesible por teclado y leyenda de filas o truncamiento («Se muestran las primeras 200 filas…»). Resultado vacío: el mensaje del backend, interpretado dentro del ámbito autorizado.
- **Notas:** advertencias visibles; interpretación y supuestos bajo «Consideraciones de la consulta» (desplegable).
- **Aclaración / abstención:** título propio y «Editar la pregunta», que copia la pregunta al compositor; no hay reenvío automático.
- **No autorizado / fuera de ámbito / bloqueo / contexto inválido:** título neutro («Consulta no autorizada», «Fuera de tu ámbito autorizado» cuando `authorization.codigo = OUT_OF_SCOPE_UNIT») y el mensaje del backend, sin detalles técnicos.
- **Errores:** 0/red, 401, 403, 413, 503, 504 y 5xx con mensajes propios; «Reintentar» explícito solo en los recuperables. El aviso de disponibilidad ofrece «Comprobar de nuevo».
- **Procedencia:** «Detalles de la consulta» (cerrado): ámbito aplicado, fuentes, filas devueltas.
- **Copiar:** «Copiar respuesta» (texto plano) y «Copiar tabla» (TSV). Las celdas que empiezan con `= + - @` se prefijan con `'` y se eliminan tabuladores y saltos de línea, para evitar fórmulas en hojas de cálculo.
- **Sin gráficos automáticos.**
- **Accesibilidad:** etiquetas explícitas, anuncio del procesamiento con `role="status"`, foco visible, tabla con `scope` y región con nombre, `prefers-reduced-motion`; prueba `jest-axe` sin violaciones.
- **Desplazamiento:** al agregar una pregunta y al resolverse una respuesta, la vista lleva el turno al inicio de la pantalla.

## 6. Control por capacidad

| Nivel | Navegación | API |
|---|---|---|
| Identidades con `assistant.query` (E, OL, R, N) | visible | 200 dentro de su ámbito |
| `dev-sin-capacidades` | oculta | 403 |
| Sin identidad | — | 401 |

Se verificó en pruebas de API (`asistente.test.js`) y visualmente (la identidad sin capacidades no muestra el grupo Análisis).

## 7. Historial temporal

- Vive solo en el estado de React (`Aplicacion.jsx`), por lo que se conserva al cambiar de vista dentro de la sesión.
- Se borra con «Nueva conversación», al salir y al entrar con otra identidad; una respuesta tardía de una sesión anterior se descarta (contador de sesión).
- No se usa `localStorage`, `sessionStorage`, IndexedDB, base institucional ni servicios externos. En el Paso 8 cada pregunta se respondía de forma independiente; desde el Paso 8.1 hay memoria conversacional acotada en el servidor (ver `PASO-8.1-MEMORIA-CONVERSACIONAL.md`).

## 8. Arranque

- `npm run dev` (raíz) inicia API, web y, de forma opcional, el Asistente de datos: solo si existe `services/agente-sql-cencinai/.venv` y `ASSISTANT_SERVICE_URL` está en `apps/api/.env`. Si falta, SIA arranca igual y la vista muestra el aviso de no disponible.
- `SIA_SIN_ASISTENTE=1` omite el agente; `npm run dev:asistente` lo inicia por separado. `npm run stop` detiene todo lo registrado por `dev-environment.js`.

## 9. Pruebas

| Suite | Resultado |
|---|---|
| Web (Jest + Testing Library + jest-axe), completa | 58/58 (15 suites); `asistente-datos.test.jsx` 19 pruebas |
| API (Jest) | 255 aprobadas, 31 omitidas (requieren SQL Server), 0 fallos |
| Python | sin cambios en el servicio; no se repitió (913/913 en el Paso 7.3.1) |
| ESLint en archivos nuevos y modificados | sin hallazgos |

Pruebas web: acceso y navegación por capacidad; limpieza al cambiar de identidad; sugerencias; envío vacío y Mayús+Enter; estado de procesamiento sin envíos duplicados; Markdown seguro (sin HTML inyectado); valor único; tabla desde `display` y truncamiento; resultado vacío; notas; aclaración; no autorizado; servicio no disponible; 504 y reintento; nueva conversación; copiar y TSV con guardia de fórmulas; unidades de presentación; accesibilidad.

## 10. Integración en Windows (React → Express → Python → SQL Server)

Docker `sidinacc-local-sql` activo, cuenta de solo lectura, claves existentes (no regeneradas). Vista a 1366×768 y 1920×1080.

**Escenarios controlados.** Generador con guion fijo, sin llamadas al proveedor; SQL real a través de la guardia y el ejecutor.

| # | Identidad | Pregunta | Resultado |
|---|---|---|---|
| 1 | Oficina Local Hatillo | total de casos | valor destacado 61 (coincide con referencia 7.3.1) |
| 2 | Oficina Local Hatillo | casos por establecimiento | tabla de 13 filas con nombres de catálogo |
| 3 | Oficina Local Hatillo | personas por sexo (multibase) | Hombre 35, Intersex 16, Mujer 10; fuentes SIA-CENCINAI y SIDINACC |
| 4 | Oficina Local Hatillo | pregunta ambigua | aclaración con «Editar la pregunta» |
| 5 | Oficina Local Hatillo | casos de otra región | fuera de ámbito; «No se ejecutó ninguna consulta» |
| 6 | Región Brunca (tras salir) | casos por oficina local | historial limpio; 6 oficinas, total 181 |
| 7 | Establecimiento | total de casos | no autorizado, sin detalles |
| 8 | Nacional | establecimientos con su oficina local | 200 filas, truncamiento visible, ámbito «Nacional» |
| 9 | Nacional, agente detenido | casos por región | 503 → «El Asistente de datos no está disponible en este momento. El resto de SIA sigue funcionando.», «Reintentar» y aviso con «Comprobar de nuevo» |
| 10 | Sin capacidades | — | sin elemento de navegación |

**Consultas reales con el proveedor configurado** (`npm run dev`; el registro muestra que el agente se inició desde `dev-environment.js`). Identidad Oficina Local Hatillo, 3 llamadas:

- «¿Cuántos casos activos hay por establecimiento?» → tabla de 11 establecimientos (máximo 5).
- «¿Cuántas atenciones individuales se registraron en 2025?» → valor destacado 15.
- «¿Cuántos niños con un caso activo hay por sexo?» → tabla multibase de 3 filas, fuentes SIA-CENCINAI y SIDINACC.

Las tres quedaron en la auditoría con estado `exito` y ámbito «Oficina Local 101 (Región 1)».

## 11. Limitaciones

- La síntesis del modelo puede resumir de forma incompleta: en la primera consulta real mencionó 3 establecimientos con 1 caso cuando la tabla tiene 7. La tabla es la fuente; el texto es un resumen.
- En respuestas escalares la cifra aparece en el valor destacado y en el texto.
- Tono: la interfaz usa «tú» y algunos mensajes del backend usan «usted/su».
- La etiqueta de ámbito usa identificadores («Oficina Local 101 (Región 1)»), tal como la entrega el backend.
- Sugerencias genéricas por nivel; no se adaptan a datos.
- No hay cancelación de una consulta en curso; el tiempo máximo lo controla Node.
- Sin gráficos, exportación ni historial persistente (fuera de alcance).
- Revisión visual: el navegador integrado de la herramienta bloquea solicitudes entre puertos; se usó un proxy de Vite local (`.local/asistente/vite.paso8.config.mjs`, puerto 5175) solo para la revisión. La configuración del proyecto no cambió.

## 12. Archivos

Nuevos:
- `apps/web/src/funcionalidades/asistente/{cliente-asistente.js, presentacion.js, RespuestaAsistente.jsx, AsistenteDatosPagina.jsx, asistente.css}`
- `apps/web/tests/asistente-datos.test.jsx`
- `services/agente-sql-cencinai/docs/PASO-8-INTEGRACION-INTERFAZ.md`

Modificados:
- `apps/api/src/modules/asistente/{cliente-agente.js, servicio-asistente.js, rutas-asistente.js}` — nombre visible en mensajes, `Disponible()`, `GET /disponibilidad`
- `apps/api/src/modules/proceso-interdisciplinario/servicio-proceso.js` — `puedeUsarAsistente`
- `apps/api/tests/asistente.test.js`
- `apps/web/src/aplicacion/Aplicacion.jsx`, `apps/web/src/componentes/Icono.jsx`
- `scripts/dev-environment.js`, `package.json` — arranque opcional y `dev:asistente`
- `README.md`, `services/agente-sql-cencinai/README.md` — menciones mínimas

Locales, no versionados (`.local/asistente/`): generador con guion, scripts `.cmd` de arranque y detención, proxy de revisión y registros.
