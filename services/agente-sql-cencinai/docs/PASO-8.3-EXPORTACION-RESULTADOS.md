# Paso 8.3 — Exportación de resultados y conversaciones del Asistente de datos

Fecha: 12 de diciembre de 2026. Todo el trabajo usó datos sintéticos (SQL Server local `sidinacc-local-sql` y respuestas guionadas). No se hizo commit ni push.

## 1. Resumen

El Asistente de datos permite ahora tres descargas:

- **PDF de una respuesta.** Menú «Descargar» de cada respuesta, junto a «Copiar respuesta».
- **PDF de la conversación visible.** Botón «Descargar conversación», junto a «Nueva conversación».
- **Excel (.xlsx) de una tabla autorizada.** Desde el mismo menú «Descargar». Está disponible tanto si en pantalla se ve el gráfico como la tabla.

Los documentos se generan bajo demanda en Node, en memoria, con el marco institucional de los PDF de SIA (logo, encabezado, pie y numeración) y con ExcelJS. Se usan exclusivamente los datos que la respuesta ya entregó. Generar un documento no llama al modelo, no ejecuta SQL y no guarda nada en el servidor ni en el navegador.

## 2. Estado inicial

| Elemento | Estado |
|---|---|
| Rama | Árbol limpio en `8845523 incorporar visualizaciones dinámicas de resultados` |
| Pruebas Python | 980 aprobadas + 2 omitidas |
| Pruebas Node | 281 aprobadas (+31 omitidas, requieren SQL Server) |
| Pruebas React | 80 aprobadas |

Infraestructura documental existente:

| Pieza | Uso hasta este paso |
|---|---|
| `apps/api/src/common/pdf-presentacion.js` | Generador PDF propio sin dependencias, usado por Reportería (informe analítico) y por los PDF del expediente (`ciclo-caso/pdf-texto.js`) |
| `reporteria/capturar-graficos.js` | Dibuja fuera de pantalla las mismas opciones de ECharts con lienzo, `pixelRatio 2` y fondo blanco, y envía el PNG al servidor |
| `exceljs 4.4.0` | Consolidación de Reportería, que ya protegía las celdas contra fórmulas con apóstrofo |
| `DescargarArchivo` y `SolicitarApi({ archivo: true })` | Mecanismo de descarga de la aplicación web |
| Capacidad `reporting.export` | Distinta de `reporting.read`: SIA ya separa consultar de exportar |

## 3. Arquitectura seleccionada

Se evaluaron dos variantes:

- **Generación en el navegador.** No permite reutilizar el generador PDF institucional ni ExcelJS, que viven en Node. Además obliga a confiar en el cliente.
- **Generación en Node** (elegida). El problema era cómo verificar sin retener resultados. La solución es un sello HMAC sin estado.

```
POST /api/asistente/consultas ──► Node filtra la respuesta (7.3.1, 8.2) y agrega
                                  exportacion = { sello, emitido }
                                  sello = HMAC-SHA256(clave, {v, emitido, huella del acceso, contenido exportable})

POST /api/asistente/exportaciones/respuesta      { formato, pregunta, datos, vista, modo, grafico? }
POST /api/asistente/exportaciones/conversacion   { opciones, entradas[] }
      │ assistant.query + reporting.export (antes de leer el cuerpo y otra vez en el servicio)
      │ recalcula el contenido exportable con la misma lista blanca y verifica el sello
      │ verifica la vigencia (2 h) y la huella del acceso actual
      ▼
   PDF (pdf-presentacion + documento-asistente) o XLSX (libro-asistente), en memoria
```

**Contenido exportable.** Solo entran en el sello y en el documento estos campos:

- `pregunta`, `status`, `message`, `consulta_interpretada`, `created_at`, `notes` (tipo y texto);
- `table.display`, `row_count`, `truncated`, `caption`, `single_value`;
- `visualization` ya validada por Node;
- `authorization.ambito`, `modo`, `codigo` y las marcas de datos personales o sensibles;
- `databases` y `conversacion` (`id`, `reiniciada`, `motivo`).

Quedan fuera:

- `sql`, `technical` y `exportacion`;
- las filas crudas (`table.rows`, `columns`, `labels`);
- cualquier campo que no esté en la lista.

**Huella del acceso.** Es la misma del Paso 8.1 (`HuellaAcceso`): principal, origen, nivel, región, oficina, establecimientos, roles, capacidades, catálogo de capacidades y periodo. Si cambia la identidad, el ámbito, los permisos o la política, el sello deja de corresponder.

**Clave del sello.** Se deriva con HKDF-SHA256 de la clave Ed25519 que ya firma los contextos (`ASSISTANT_SIGNING_KEY_FILE`). No se crea, no se guarda y no se configura otra clave, y la clave sobrevive a los reinicios de desarrollo. Sin clave de firma (dobles de prueba) se usa una clave aleatoria del proceso.

**Resultado:**

- Ningún dato enviado por React sirve como evidencia de autorización: cualquier cambio en filas, celdas, columnas, pregunta, ámbito, notas, gráfico o fecha de emisión invalida el sello.
- No hay retención de resultados en el servidor. El sello viaja con la respuesta que el usuario ya tiene en su historial visual.

## 4. Componentes documentales reutilizados

- **`pdf-presentacion.js`.** El encabezado, el logo y el pie (`MarcoPagina`) y la serialización (`SerializarPdf`) se extrajeron como funciones compartidas. Se añadieron:
  - parámetros opcionales para el tamaño de página (páginas horizontales), el subtítulo y fuentes adicionales (oblicuas);
  - signos frecuentes del juego WinAnsi (• … " " ' ' ° € ·, espacios duros), que antes salían como «?».

  `CrearPdfPresentacion` produce exactamente los mismos bytes que antes. Se verificó con el mismo documento de prueba: SHA-256 `9ed944f9…35ce0` antes y después. Reportería y el expediente no cambian.
- **Captura de gráficos.** Se sigue el mismo procedimiento que `capturar-graficos.js` de Reportería: ECharts en lienzo fuera de pantalla, con las mismas opciones que la vista (`OpcionesVisualizacion` del Paso 8.2), `pixelRatio 2`, fondo blanco, sin animación, sin tooltip ni controles.
- **ExcelJS.** Se aplica el mismo criterio de texto seguro que la consolidación de Reportería.
- **Descarga.** Se usan `DescargarArchivo` y `SolicitarApi({ archivo: true })`. `NombreDeArchivo` ahora lee `filename*=UTF-8''…` para conservar tildes, y mantiene el nombre ASCII como respaldo.

## 5. PDF de una respuesta

Título: «Resultado de consulta — Asistente de datos». En orden, el documento contiene:

1. Logo y encabezado institucional (con «Asistente de datos» en el subtítulo).
2. Datos generales:
   - fecha y hora de generación (hora de Costa Rica, `dd/mm/aaaa hh:mm`);
   - fecha de la consulta;
   - ámbito aplicado;
   - fuentes;
   - filas devueltas, con la marca de resultado parcial.
3. Pregunta.
4. Consulta interpretada, si existe.
5. Respuesta:
   - cifra destacada en un recuadro discreto si el resultado es escalar;
   - texto con párrafos, listas, negrita y cursiva interpretados (sin marcas Markdown visibles).
6. Gráfico: título, imagen, notas de la especificación (por ejemplo, períodos sin registros) y tipo de gráfico.
7. Tabla de resultados o de valores.
8. Avisos de resultado parcial, advertencias y alcance.
9. Consideraciones, con la aclaración de que no son datos verificados.
10. Procedencia y uso: «No constituye una certificación oficial de los datos» y la nota de gestión conforme a las políticas institucionales, una sola vez y no en cada página.
11. Pie con «Página n de N».

**Contenido según el tipo de respuesta:**

- Si la respuesta tiene gráfico, el menú ofrece «Gráfico y tabla», «Solo gráfico» o «Solo tabla». Por omisión se propone el modo que corresponde a la vista en pantalla.
- Si es texto o un valor escalar, no hay opciones: se descarga directamente.
- En cualquier modalidad se conservan la pregunta, la respuesta y las advertencias. Si se omite la tabla, el documento lo dice expresamente.

**Aclaraciones, abstenciones y rechazos.** Se exportan con su estado real («Se necesita precisar la pregunta», «Consulta no autorizada»…). Un rechazo indica «La consulta no se ejecutó; no hay resultados asociados», y nunca se presenta como ejecutado. Estos casos no ofrecen Excel.

## 6. PDF de la conversación

Título: «Conversación de análisis de datos».

- **Encabezado:** fecha de generación, ámbito aplicado, número de intercambios (consultas y ajustes de presentación) y contenido elegido.
- **Cuerpo:** cada intercambio en orden cronológico, separado con una línea: «Consulta 01», «Consulta 02», «Intercambio 03 · Ajuste de presentación». Cada uno incluye:
  - la hora;
  - la pregunta;
  - la consulta interpretada;
  - la respuesta (texto, cifra, gráfico y tabla);
  - las advertencias y las consideraciones.
- **Fuente del contenido.** Se usa el historial visual completo que sigue en la sesión de React. No se reconstruye nada desde la memoria semántica del servidor (Paso 8.1), que no cambia: la exportación no lee ni escribe en el almacén de conversaciones, como verifica una prueba.
- **Ajustes visuales locales** («Mostrame esos datos en un gráfico de columnas»): aparecen como ajuste de presentación sin consulta. La respuesta anterior muestra el tipo de gráfico elegido.
- **Errores de comunicación:** se muestran como «No se completó la consulta» con un mensaje del servidor elegido por código. El navegador no aporta texto de error.
- **Respuestas que vencieron** (más de 2 h): se indican como no disponibles para exportación y no se reconstruyen.
- **Conversación reiniciada por inactividad o por cambio de permisos:** se conserva el aviso de la pantalla («…esta pregunta se respondió sin el contexto anterior»).
- **Conversaciones de identidades distintas no se combinan.** Todas las respuestas deben verificar con la huella del acceso actual; si una no corresponde, no se genera el documento. React vacía el historial al salir o al cambiar de identidad.
- **Opciones del panel compacto:** «Tablas», «Gráficos» y «Consideraciones de las consultas», todas incluidas por omisión. Las advertencias de alcance, seguridad y truncamiento se incluyen siempre.

## 7. Exportación Excel

**Hoja «Resultados».** Contiene solo `table.display`: encabezados semánticos en una única fila y las filas entregadas, en el mismo orden.

- Primera fila inmovilizada, autofiltro y encabezados diferenciados (negrita morada sobre fondo claro).
- Anchos de columna razonables, sin celdas combinadas, sin título encima de la tabla y sin fórmulas.

Tipos por columna, deterministas:

| Contenido de la columna | Resultado en Excel |
|---|---|
| Números del contrato | Números (`#,##0` o `#,##0.00`) |
| Todos los valores presentes son decimales en texto (`Decimal` serializado) | Número |
| Todos son fechas ISO válidas | Fecha (`dd/mm/yyyy` u hora) |
| Identificadores como «00123» | Texto |
| Faltantes | Celda vacía |
| Ceros reales | Cero |

**Hoja «Información de la consulta».** Incluye:

- pregunta, consulta interpretada y respuesta en texto plano;
- fecha de generación y de la consulta;
- ámbito, detalle autorizado y fuentes;
- filas exportadas y resultado parcial (con la advertencia correspondiente);
- advertencias, consideraciones y nota de uso.

No incluye SQL ni datos técnicos.

**Protección contra fórmulas.** Los textos que empiezan con `= + - @`, tabulación o retorno se guardan como texto precedido de apóstrofo, igual que la consolidación de Reportería. Los negativos legítimos son números y no se tocan. No hay macros, enlaces externos ni contenido activo.

## 8. Fidelidad de los gráficos

- El PNG se dibuja en el navegador con `OpcionesVisualizacion(especificación, display, tipo)`, la misma función que la vista. El `tipo` es el elegido en pantalla: si el usuario cambió de barras a columnas, el PDF muestra columnas.
- Se conservan datos, categorías, series, colores, orden, leyenda, ejes, unidades, patrones accesibles (decal) y la regla de no unir períodos faltantes.
- Dimensiones: 680 px de ancho y la misma altura que en pantalla (tope de 820 px), con `pixelRatio 2`.
- Node acepta el gráfico solo en estas condiciones:
  - la respuesta sellada tiene una especificación elegible;
  - el tipo está entre sus `alternatives` (si no, se usa el tipo de la especificación);
  - el PNG es válido y razonable (≤ 3 MB, ≤ 16 Mpx).
- La imagen nunca se divide entre páginas: si no cabe en lo que queda, pasa a la página siguiente con su título. Si es más alta que una página, se reduce proporcionalmente.
- Si el gráfico no está montado porque el usuario mira la tabla, se reconstruye desde la especificación autorizada, sin modelo ni SQL.
- No se captura la interfaz: solo el lienzo del gráfico.
- Limitación conocida: Node no puede verificar los píxeles. La imagen la dibuja el propio navegador del usuario con datos ya autorizados, como en Reportería, y la tabla de valores (opción por omisión) respalda las cifras.

## 9. Paginación y tablas extensas

- Los anchos de texto se miden con las métricas AFM de Helvetica y Helvetica-Bold. No se corta texto: las palabras largas se parten por caracteres.
- Una tabla que cabe en una página no se parte; si no cabe en el espacio restante, empieza en la siguiente.
- Las tablas largas repiten el encabezado en cada página con «(continuación)». Las filas no se dividen entre páginas.
- Columnas:
  - el encabezado puede ocupar varias líneas antes que los valores;
  - con muchas columnas se usa una página horizontal (con aviso) y luego se vuelve a la vertical;
  - si ni en horizontal cabe con legibilidad (letra de 8,5 pt), el documento lo informa y remite a la descarga Excel. Nunca se eliminan columnas ni filas en silencio.
- No se reduce la letra para encajar: la tabla se mantiene en 8,5 pt y el texto en 9,5–10,5 pt.

## 10. Seguridad

**Paso 7.3.1 intacto.** Las exportaciones parten de la respuesta ya filtrada por Node, de `table.display` y de la especificación del Paso 8.2 ya validada. Nunca se usan filas crudas ni columnas excluidas.

**Capacidades.** Se exigen `assistant.query` y `reporting.export` en la ruta, antes de leer el cuerpo, y otra vez en el servicio. `contexto.puedeExportarAsistente` oculta las acciones a quien no las tiene. Hoy todos los niveles con `assistant.query` tienen también `reporting.export`.

**Verificación del sello.** Una respuesta alterada, de otra identidad, de otro ámbito, con otras capacidades o con otra pregunta devuelve 400 («no pudieron verificarse»), sin distinguir la causa para no ofrecer un oráculo. Una respuesta vencida devuelve 409 («ya no están disponibles»).

**Criterio conservador para datos personales.** Si la tabla presenta datos personales identificables, la descarga se limita así:

- Se usa la misma señal que bloquea los gráficos en 8.2 (`PERSONAL_DATA`) o, si falta la especificación, la marca de datos personales o sensibles de la autorización.
- No se ofrece Excel.
- Los PDF omiten la tabla con un aviso explícito.

Esto se aplica mientras no exista una política institucional de exportación de esos datos. Los agregados calculados a partir de datos personales (por ejemplo, edades agrupadas) sí se exportan. Validado en Windows: Hatillo, «nombre y cédula…», 18 filas sintéticas → solo PDF, sin cédulas ni nombres.

**Contenido de los documentos.** No incluyen SQL, tokens, contextos firmados, sellos, identificadores internos ni detalles de arquitectura. Las pruebas buscan expresamente `SELECT`, `sello`, `exportacion` y textos técnicos.

**Sesión.**

- Una descarga que termina después de «Nueva conversación», de un cambio de identidad o de salir del asistente se descarta en el navegador («la descarga se canceló»).
- El servidor exige además la huella vigente.
- No se aceptan identificadores de conversación del navegador como prueba de nada.

**Límites y abuso.**

| Límite | Valor |
|---|---|
| Cuerpo JSON, respuesta individual | 6 MB |
| Cuerpo JSON, conversación | 24 MB |
| Intercambios por conversación | 30 |
| PNG por gráfico | ≤ 3 MB |
| Descargas simultáneas por principal | 1 (la segunda recibe 409) |

**Auditoría.** El evento `asistente.exportacion` registra formato, alcance, filas, número de gráficos, bytes y duración. No registra la pregunta, las filas ni el contenido.

## 11. Ciclo de vida y archivos temporales

- No hay archivos temporales: el PDF y el XLSX se construyen en `Buffer` y se envían con `Cache-Control: no-store`. No queda nada que borrar, tampoco ante un error.
- No se almacenan conversaciones, resultados, imágenes ni documentos en el servidor.
- El navegador no usa localStorage, sessionStorage ni IndexedDB. La URL del objeto se revoca después de iniciar la descarga (mecanismo existente).
- El mensaje de la interfaz es «Descarga iniciada.», nunca «guardado». Si el navegador pregunta dónde guardar, eso queda fuera de SIA.

## 12. Nombres y formatos

Nombres de archivo (fecha local real de generación, sin datos de la pregunta):

- `Asistente de datos - Resultado de consulta - 2026-12-12.pdf`
- `Asistente de datos - Conversación - 2026-12-12.pdf`
- `Asistente de datos - Resultados - 2026-12-12.xlsx`

`Content-Disposition` lleva el nombre ASCII y `filename*` UTF-8.

Formatos: los números en los PDF usan el formato de Costa Rica, el mismo que la pantalla (`toLocaleString('es-CR')`). La fecha de generación está separada de la fecha de la consulta y del período consultado.

## 13. Pruebas automatizadas

| Suite | Antes | Después |
|---|---|---|
| Python | 980 + 2 omitidas | 980 + 2 omitidas (sin cambios en el servicio Python) |
| Node | 281 (+31 omitidas) | **304 (+31 omitidas)**: +23 en `asistente-exportacion.test.js` |
| React | 80 | **91**: +11 en `asistente-exportacion.test.jsx` |
| ESLint (archivos del paso y todo `apps/api/src` y `apps/web/src`) | — | Sin hallazgos en lo modificado (ver §17) |

**Node.**

- *Sello:* excluye SQL, filas crudas y datos técnicos; derivación estable de la clave.
- *Manipulación rechazada:* celda, fila añadida, columna añadida, truncamiento, alternativas del gráfico, ámbito, notas, fecha de emisión, pregunta.
- *Identidad y permisos:* otra identidad, otro ámbito o capacidades distintas → 400; sin `reporting.export` → 403; vencimiento.
- *PDF:* escalar con logo, cifra y notas; gráfico con el tipo elegido y los tres modos; imagen ausente o inválida; tipo incompatible; tabla de 200 filas truncada (varias páginas, encabezado repetido, aviso parcial, tildes «Ñandú»); aclaración y rechazo; partición de texto sin pérdida.
- *Excel:* encabezados, filas, identificador como texto, fecha, decimal en texto, negativo, cero, faltante, fórmulas neutralizadas, hoja de información, truncamiento, sin SQL.
- *Datos personales:* sin Excel y sin tabla en el PDF; los agregados sí se exportan.
- *Conversación:* orden cronológico, ajuste local, error HTTP, aclaración, gráfico, advertencias siempre presentes, consideraciones desactivadas, respuesta alterada que invalida todo, respuesta vencida indicada sin reconstruir, vacía, más de 30, entrada desconocida, de otra identidad, 30 intercambios con gráficos.
- *Concurrencia:* dos descargas simultáneas → 409.
- *HTTP:* encabezados `Content-Disposition`, `no-store`, 401 sin sesión, 403 sin capacidad, 400 con otra identidad.
- *Otros:* `puedeExportarAsistente` en el contexto; la memoria conversacional no se toca; 0 llamadas al cliente del agente durante las exportaciones.

**React.**

- Intercambios descargables (sin pendientes ni respuestas sin sello).
- El cuerpo enviado es la respuesta tal como llegó, con el tipo elegido; sin captura para Excel ni para «Solo tabla».
- La conversación respeta la vista de tabla, los ajustes locales y los errores (solo el código).
- Mensajes de error sin detalle técnico; nombre con tildes desde `filename*`.
- Menú con radios y Excel, accesible (axe), «Descarga iniciada.» sin decir «guardado», sin nueva consulta.
- Escalar: solo PDF. Sin permiso: sin menú ni botón de conversación. Rechazo: sin menú.
- Sesión vencida: «La sesión ya no se encuentra vigente.»
- Panel de conversación con sus opciones.
- Descarga pendiente descartada al cambiar de identidad.
- Datos personales: sin Excel.

## 14. Validación documental

Se generaron documentos reales con respuestas sintéticas mediante el módulo real (`.local/asistente/p83/humo83.js`). Se rasterizaron con `pdftoppm`, se revisaron página por página y se corrigió lo encontrado:

- la línea de sección rozaba los descendentes;
- un título huérfano antes de una tabla horizontal;
- el pie de tabla quedaba en otra página;
- tablas pequeñas partidas sin necesidad;
- tramos de texto fragmentados;
- pluralización.

Verificado:

- logo, márgenes, encabezados, pie, numeración y saltos de página;
- encabezados de tabla repetidos y página horizontal;
- tildes y «¿¡«»—»;
- sin texto cortado y sin páginas vacías.

Los Excel se abrieron con openpyxl y en el navegador (inspección del XML): estructura de hojas, encabezados, filas, formatos, ausencia de fórmulas y faltantes vacíos.

Ejemplos (fuera del control de versiones: `.local/` está en `.gitignore`), en `.local/asistente/p83/ejemplos/`:

1. `Ejemplo 1 - Respuesta escalar.pdf`
2. `Ejemplo 2 - Respuesta con grafico.pdf` (columnas, solo gráfico)
3. `Ejemplo 3 - Respuesta con grafico y tabla.pdf` (barras agrupadas con patrones y tabla)
4. `Ejemplo 4 - Conversacion completa.pdf` (9 intercambios, 13 páginas)
5. `Ejemplo 5 - Resultados tabulares.xlsx`
6. `Ejemplo 6 - Resultado truncado.pdf` (200 filas, 8 páginas)
7. `Ejemplo 7 - Tipos de datos y formulas.xlsx`

En estos ejemplos los gráficos se dibujaron con el renderizado SSR de ECharts y `resvg`, con las mismas opciones que la aplicación. Los PDF descargados desde la aplicación en Windows usan el lienzo del navegador.

## 15. Validación en Windows (`npm run dev`, vista en 127.0.0.1:5175)

| # | Escenario | Resultado |
|---|---|---|
| 1–2 | Consulta escalar (797) y PDF individual | Descarga real iniciada (111 KB), «Descarga iniciada.» ✓ |
| 3–4 | Casos activos por región; Excel | 9 filas, mismo orden que la tabla visible, sin fórmulas ✓ |
| 5–6 | PDF con gráfico | Barras horizontales capturadas del navegador ✓ |
| 7–8 | Cambio a «Columnas» y PDF «Solo gráfico» | El PDF muestra columnas (captura del visor PDF) ✓ |
| 9 | PDF gráfico y tabla | La tabla pasa entera a la página 2 ✓ |
| 10 | Seguimiento por memoria («Ahora desglósalos…», «¿Y los casos cerrados?») | Correcto ✓ |
| 11–12 | Conversación de 7 intercambios (escalar, regional, ajuste local a columnas, cerrados, comparación, truncada, abstención) | PDF de 13 páginas, 3 gráficos (el regional en columnas, como en pantalla), tabla de 200 filas con «(continuación)» y aviso parcial, sin texto técnico ✓ |
| 13 | Resultado truncado | PDF con aviso parcial y Excel de 200 filas ✓ |
| 14 | Datos personales y rechazo | Ver nota a continuación |
| 15 | Descarga pendiente + «Nueva conversación» | Archivo descartado (0 descargas entregadas; el servidor sí lo había generado) ✓ |
| 16 | Cambio de identidad a Hatillo | Historial vacío; exportación propia correcta; el sello de Nacional usado con Hatillo o Brunca → 400; sin capacidades → 403; celda o columna alterada, o pregunta distinta → 400 ✓ |

Nota sobre el escenario 14: Hatillo, «nombre y cédula…» → solo PDF, sin cédulas ni nombres (aviso «Tabla no incluida»). La «consulta no autorizada» se probó con respuestas controladas; en vivo, la consulta de diagnósticos devolvió una abstención y quedó registrada como tal en la conversación.

Tiempos del servidor en Windows (registro `asistente.exportacion`):

| Documento | Tiempo |
|---|---|
| PDF individual | 9–883 ms (la primera generación incluye la decodificación del logo) |
| Excel | 46–478 ms |
| Conversación de 7 intercambios con 3 gráficos | 748 ms, 364 KB |

## 16. Rendimiento y costos

| Concepto | Resultado |
|---|---|
| Llamadas adicionales al modelo | **0** |
| Consultas SQL adicionales | **0** |
| Tokens del prompt | Sin cambios (el servicio Python no se modificó) |
| Memoria conversacional | Sin cambios de presupuesto ni de contenido (+0 bytes) |
| PDF individual | 5–340 ms; 110–200 KB (unos 100 KB son el logo institucional) |
| Excel | 40–200 ms; 8–14 KB |
| Conversación de 9 intercambios con 4 gráficos | 0,5–1,2 s; 310 KB |
| Conversación de 30 intercambios con 30 gráficos de 2040×882 px | 4,8 s; 1,9 MB; 143 MB RSS |
| Peso de la respuesta de consulta | +~80 bytes (el sello) |
| Costo experimental | 15 consultas reales al proveedor durante la validación en Windows, ≈ US$0,12 estimado (presupuesto US$0,15); la generación de documentos costó US$0 |

Las tablas se transmiten una sola vez por descarga, en el cuerpo de la solicitud. No se duplican en el servidor.

## 17. Limitaciones

- **Píxeles del gráfico.** Node no puede verificarlos (ver §8); se mitiga con la tabla de valores por omisión.
- **Vigencia del sello.** Fija en 2 horas; pasado ese plazo hay que repetir la consulta.
- **Clave derivada.** Rotar la clave Ed25519 invalida las descargas pendientes, lo cual es aceptable.
- **Datos personales.** Exportarlos queda bloqueado hasta que exista una política institucional; no se crearon permisos nuevos.
- **Reinicios en desarrollo.** OneDrive reinicia la API con `node --watch`. En la validación hizo fallar algunas consultas («No se completó la consulta») y una vez borró la memoria («La conversación anterior expiró»), lo que no afecta las exportaciones. Limitación histórica.
- **Limitaciones históricas visibles en los documentos sin ocultarse:**
  - el ámbito se muestra con identificadores («Oficina Local 101 (Región 1)»);
  - las cifras escalares pueden duplicarse con el texto;
  - los decimales no se grafican (en Excel sí son números);
  - una consulta fuera de ámbito devuelve un resultado vacío;
  - se mezclan «tú» y «usted».
- **Medición de rendimiento.** La prueba de 30 gráficos en Jest usa imágenes pequeñas, porque en ese entorno la decodificación PNG es unas 15 veces más lenta. El rendimiento real se midió fuera de Jest (§16).
- **Ruido de ESLint ajeno al paso.** Al revisar todo el repositorio, ESLint informa 5 hallazgos previos en archivos no modificados (`ciclo-caso/documento-reporte.js` y pruebas e2e de Playwright). Los archivos de este paso no tienen hallazgos.
- **Carpeta sin versionar.** `Claude outputs/` contiene las capturas del Paso 8.2 y no debe incluirse en el commit.

## 18. Archivos

**Nuevos**

- `apps/api/src/modules/asistente/exportacion-asistente.js` — sello, verificación, servicio y límites.
- `apps/api/src/modules/asistente/documento-asistente.js` — composición de los PDF del asistente.
- `apps/api/src/modules/asistente/libro-asistente.js` — libro XLSX.
- `apps/api/tests/asistente-exportacion.test.js`
- `apps/web/src/funcionalidades/asistente/exportacion.js` — captura de gráficos y llamadas.
- `apps/web/src/funcionalidades/asistente/DescargasAsistente.jsx` — menú «Descargar» y panel de conversación.
- `apps/web/tests/asistente-exportacion.test.jsx`
- `services/agente-sql-cencinai/docs/PASO-8.3-EXPORTACION-RESULTADOS.md`

**Modificados**

- `apps/api/src/common/pdf-presentacion.js` — marco y serialización compartidos; salida existente idéntica.
- `apps/api/src/modules/asistente/servicio-asistente.js` — sello en cada respuesta.
- `apps/api/src/modules/asistente/crear-modulo-asistente.js` — clave derivada, sellador y servicio de exportación.
- `apps/api/src/modules/asistente/rutas-asistente.js` — dos rutas POST de exportación.
- `apps/api/src/modules/proceso-interdisciplinario/servicio-proceso.js` — `puedeExportarAsistente`.
- `apps/web/src/funcionalidades/asistente/AsistenteDatosPagina.jsx` — acciones, control de sesión y generación.
- `apps/web/src/funcionalidades/asistente/RespuestaAsistente.jsx` — menú por respuesta.
- `apps/web/src/funcionalidades/asistente/asistente.css` — estilos del menú y del panel.
- `apps/web/src/servicios/cliente-api.js` — `filename*`.
- `apps/web/tests/echarts-mock.cjs` — `CanvasRenderer` y `getDataURL`.
- `services/agente-sql-cencinai/README.md` — referencia al paso.

Archivos locales no versionados (`.local/asistente/p83/`): fixtures sintéticas, script de documentos, ejemplos y capturas de revisión.

## 19. Propuesta de commit

```
feat(asistente): incorporar exportación de respuestas y conversaciones en PDF y Excel
```
