# Paso 8.2 — Visualizaciones dinámicas del Asistente de datos

Fecha: 12 de diciembre de 2026. Datos exclusivamente sintéticos (SQL Server local `sidinacc-local-sql`). Sin commit ni push.

## 1. Resumen

El Asistente de datos acompaña ahora los resultados agregados con un gráfico (barras horizontales, columnas, líneas, anillo, barras agrupadas y columnas apiladas), elegido por reglas deterministas a partir de la estructura del resultado autorizado. La estrategia es híbrida:

- **Interpretación semántica existente.** Se reutiliza el plan de presentación, la intención de forma (`ranking_of`, temporal, unidad) y el árbol SQL ya analizado.
- **Metadatos estructurales del resultado.** Encabezados visibles, tipos reales de los valores, agregados del SELECT exterior, número de filas y truncamiento.
- **Reglas deterministas con la última palabra.** El modelo no escribe código de gráficos ni elige el tipo. No hay llamada adicional al modelo, agente de visualización ni embeddings.

Python decide la especificación, Node la valida contra la tabla autorizada y la reconstruye con una lista blanca, y React la dibuja con el componente ECharts existente.

## 2. Estado inicial

| Elemento | Estado |
|---|---|
| Rama | Árbol limpio en `1411f09 incorporar memoria conversacional semántica y eficiente` |
| Pruebas Python | 953 aprobadas + 2 omitidas |
| Pruebas Node | 267 aprobadas (+31 omitidas, requieren SQL) |
| Pruebas React | 62 aprobadas |
| Gráficos disponibles | ECharts 6.1 con `GraficoECharts.jsx` (renderizador SVG, carga diferida) y `perfil-visual` ya usados en Reportería |

## 3. Arquitectura y contrato

```
React ── POST /api/asistente/consultas ──► Express ── contexto firmado ──► Python (127.0.0.1:8765) ──► SQL Server
  ▲                                           │                               │
  │   visualization (validada)                │ ValidarVisualizacion          │ visualization.build()
  └──────────── respuesta filtrada ◄──────────┘◄──── respuesta + spec ◄───────┘
```

`visualization.build()` se ejecuta en `multibase_pipeline` después de la ejecución autorizada y del cálculo de memoria. Recibe `table.display` (lo que el usuario ya ve), el árbol sqlglot, el análisis del guardián, el turno, la forma y la preferencia recordada. Si falla, la respuesta continúa con `{"eligible": false, "reason": "ERROR"}`: un fallo del gráfico nunca anula la respuesta.

**Especificación elegible.** La especificación referencia columnas de `display` por encabezado y filas por índice. Nunca copia valores, SQL, nombres de tablas ni roles.

```json
{
  "version": "8.2-1", "eligible": true, "type": "bar_h",
  "alternatives": ["bar_h", "bar_v"],
  "title": "Casos activos por región",
  "category": {"field": "Región", "label": "Región", "kind": "nominal"},
  "series": [{"field": "Casos activos", "label": "Casos activos", "aggregate": "count_star", "unit": "casos"}],
  "layout": "rows", "row_indices": [0,1,2,3,4,5,6,7,8], "sort": "desc",
  "is_partial": false, "notes": [], "requested": null, "requested_rejected": null, "initial_view": "chart"
}
```

**Especificación no elegible.**

```json
{"version": "8.2-1", "eligible": false, "reason": "TRUNCATED",
 "message": "El resultado está truncado; …", "requested": null}
```

El mensaje se incluye cuando el usuario pidió un gráfico. En el caso de truncamiento se incluye siempre.

**Disposiciones.**

| Disposición | Significado |
|---|---|
| `rows` | Una fila por categoría |
| `pivot` | Dos dimensiones: `series_field` y `series_values` en etiquetas visibles; celdas únicas sin inventar ceros |
| `measures` | Una fila con varias medidas de conteo |

**Node (`visualizacion-asistente.js`).** `ValidarVisualizacion(spec, tabla)` acepta solo tipos, disposiciones, clases y órdenes de la lista blanca. Comprueba que:

- los índices de fila existan, sean únicos y no pasen de 120;
- cada campo de serie exista en la tabla y sea numérico o nulo en las filas referenciadas;
- el campo de categoría exista;
- en `pivot`, las celdas sean únicas y estén dentro de `series_values` y `order`;
- los textos no superen 300 caracteres.

Luego reconstruye el objeto solo con claves conocidas. Si algo no cumple, devuelve `null` y React muestra la tabla. Solo se adjunta cuando `status = exito` y existe tabla.

## 4. Reglas de selección (R1–R11)

| Regla | Condición | Resultado |
|---|---|---|
| R1 `EMPTY` | Sin filas | Sin gráfico |
| R2 `SCALAR` | Una fila y un valor | Cifra, sin gráfico |
| R3 `PERSONAL_DATA` | C4 expuesto, o una columna visible con linaje a columnas personales | Solo tabla |
| R4 `INDIVIDUAL_ROWS` | El SELECT exterior no agrega (listados de registros) | Solo tabla |
| R5 `TRUNCATED` | Resultado truncado | Solo tabla, siempre con mensaje |
| R6 `NO_NUMERIC_MEASURE` | Ninguna medida agregada con valores int/float reales | Solo tabla |
| R7 `INCOMPATIBLE_UNITS` | Medidas de familias distintas (p. ej. conteo y promedio) | Solo tabla |
| R8 | Estructura | Ver tabla siguiente |
| R9 | Límites | Ver sección 5 |
| R10 | Anillo | Solo `count_star`/`sum`, ≤ 6 partes, sin ranking, sin truncamiento; por defecto solo con ≤ 4 partes y pregunta de distribución o proporción |
| R11 | Petición explícita | Se acepta si el tipo está entre las alternativas compatibles; si no, `requested_rejected` con el motivo y se usa el tipo determinista |

**Estructuras reconocidas (R8).**

| Forma del resultado | Tipo |
|---|---|
| 1 categoría temporal + 1 medida | Línea, en orden cronológico; año+mes con etiquetas compuestas y nota de períodos sin registros |
| 1 categoría + 1 medida con TOP/ORDER (ranking) | `bar_h` en el orden del SQL |
| 1 categoría ordinal + 1 medida | `bar_v` |
| 1 categoría nominal + 1 medida | `bar_h` de mayor a menor |
| 1 categoría + 2–4 medidas compatibles | Agrupadas (`grouped_h`/`grouped_v`) |
| 2 categorías + 1 medida | Pivote: eje temporal → líneas por serie; si no, agrupadas; `stacked_v` como alternativa solo para conteos y sumas |
| 1 fila con varias medidas de conteo | `measures` |
| id + nombre de la misma entidad (1:1) | Una sola dimensión; se conserva la textual |

## 5. Límites, datos faltantes e integridad

| Límite | Valor | Variable |
|---|---|---|
| Barras por defecto | 20 | `SIA_GRAFICO_MAX_CATEGORIAS` |
| Barras si el usuario pide gráfico | 60, con desplazamiento vertical | `SIA_GRAFICO_MAX_CATEGORIAS_SOLICITADO` |
| Partes del anillo | 6 | `SIA_GRAFICO_MAX_ANILLOS` |
| Series | 4 | `SIA_GRAFICO_MAX_SERIES` |
| Puntos | 120 | `SIA_GRAFICO_MAX_PUNTOS` |

Las reglas de integridad son estas:

- **Sin categorías inventadas.** Solo aparecen las filas del resultado; los meses sin registros no se rellenan.
- **Sin ceros inventados.** Un valor nulo queda como hueco: la línea usa `connectNulls: false`, el pivote no crea celdas y el tooltip muestra «Sin valor registrado». La nota del gráfico advierte los períodos omitidos.
- **Truncamiento visible.** Un resultado truncado nunca se grafica y conserva su aviso.
- **Decimales.** El ejecutor serializa `Decimal` como texto, así que esas medidas no se grafican (R6). Se prefiere no graficar antes que reinterpretar texto como número.

## 6. Seguridad

- **Paso 7.3.1 intacto.** La autorización, el guardián, el ámbito, el contexto firmado y el filtrado de respuesta de Node no cambian. La especificación se calcula después de la ejecución autorizada y solo sobre `display`.
- **Ningún canal alternativo.** La especificación no lleva valores ni etiquetas que no estén ya en la tabla visible, salvo títulos y etiquetas derivados de encabezados y nombres de meses. Node verifica cada campo y cada índice contra la tabla autorizada y descarta lo que no reconoce.
- **Datos personales.** `_chart_exposure` bloquea el gráfico cuando hay exposición C4 o cuando una columna visible proviene de una columna personal. Una edad calculada en una subconsulta interna sí se puede graficar; una fecha de nacimiento visible, no.
- **Registros individuales.** Sin agregado exterior no hay gráfico automático (R4).
- **Sin información técnica.** La especificación no contiene SQL, tablas ni roles. Los tiempos y motivos solo aparecen en el bloque técnico de desarrollo (`visualizacion`).
- **Restricciones del Paso 8.1.** Nada se guarda en localStorage, sessionStorage ni IndexedDB; el frontend no envía roles ni ámbito; React no contacta a Python.

## 7. Integración con la memoria (Paso 8.1)

- El estado de memoria admite una sola clave nueva, `presentacion: {tipo}`, validada contra la lista de tipos. Se guarda en Node con el resto del estado firmado, no se renderiza en el prompt y no amplía la retención: no se almacenan tablas, filas ni valores.
- Si el usuario pidió un tipo («en columnas»), las preguntas siguientes lo reutilizan cuando es compatible. La preferencia sobrevive a un turno que no admite gráfico (p. ej. 41 oficinas) y se reemplaza cuando el usuario pide otra presentación.
- Una línea añadida a las reglas de generación indica que pedir un gráfico, una tabla o un tipo de gráfico no cambia el SQL ni justifica abstenerse. `prompt_metadata` registra `presentation_rule: "8.2"`.

## 8. Interfaz React

- **`VisualizacionResultado.jsx`.**
  - Alternancia Gráfico/Tabla con `aria-pressed`.
  - Selector «Tipo» que solo ofrece las alternativas compatibles.
  - Aviso cuando se rechazó el tipo pedido.
  - Figura con título, notas y pie con el número de filas.
  - Si la construcción falla, vuelve a la tabla.
- **Accesibilidad.** Los gráficos de varias series y el anillo usan patrones ARIA (decal) además del color, con la paleta institucional.
- **Desplazamiento.** Cuando la altura calculada supera 28 rem (muchas barras), el marco se desplaza verticalmente.
- **Órdenes locales.** `ComandoVisual` reconoce frases completas puramente visuales («Mostrame esos datos en un gráfico de columnas», «Representalo mediante un gráfico de líneas», «Mostrame la tabla»). `AplicarComandoVisual` las aplica a la última respuesta con tabla sin llamar a la API: no hay LLM ni nueva ejecución SQL. Si el tipo no es compatible, se responde localmente con el motivo.
- **Componentes reutilizados.** `GraficoECharts.jsx` (con `LineChart` y `AriaComponent` registrados), `TablaResultados` y los estilos del asistente.

## 9. Validación

### 9.1 Pruebas deterministas

| Suite | Antes | Después |
|---|---|---|
| Python (`pytest`) | 953 + 2 omitidas | **980 + 2 omitidas** (+27, `tests/test_visualization.py`) |
| Node (`jest`) | 267 (+31 omitidas) | **281 (+31 omitidas)** (+14, `asistente-visualizacion.test.js`) |
| React (`jest`) | 62 | **80** (+18, `asistente-visualizacion.test.jsx`) |
| ESLint (archivos web y api modificados) | — | Sin hallazgos |

En Windows, la ejecución de `run_paso82_visualizacion.cmd` también pasó (981 aprobadas, anterior a los ajustes finales de nota y título).

### 9.2 Comprobación contra SQL Server (sin modelo)

`scripts/visualization_check.py` ejecuta el pipeline real con un generador guionado (0 llamadas al modelo) sobre 20 casos y una secuencia de memoria de 5 turnos. Los casos cubren:

- distribución, ranking, comparación, temporal, explícito, escalar, vacío, truncado y seguridad;
- en la secuencia de memoria: M1 `bar_h`, M2 `bar_v` pedido, M3 41 filas → `bar_h` con desplazamiento conservando la preferencia, M4/M5 `bar_v`.

| Indicador | Valor |
|---|---|
| Casos correctos | 20/20 |
| Secuencia de memoria | Correcta |
| Tabla vs ejecución independiente con guardián | Idéntica |
| Valores graficados vs SQL | Coinciden |
| Totales de referencia | 797; 797/650; 495; 1447 |
| Tiempo de construcción | Mediana 1,16 ms; máximo 2,17 ms |
| Especificación más grande | 771 bytes |

### 9.3 Validación visual en Windows (`npm run dev`, perfil Nacional, 1366×768 y 1920×1080)

| # | Prueba | Resultado |
|---|---|---|
| 1 | Casos activos por región | `bar_h` ordenado ✓ |
| 2 | «Mostrame esos datos en un gráfico de columnas» | Local, 0 solicitudes, columnas con tooltip ✓ |
| 3 | «Ahora por oficina local» | 41 filas → tabla con aviso ✓ |
| 4 | «Mostrame únicamente las cinco primeras» | `bar_h` (ranking) ✓ |
| 5 | «¿Y los casos cerrados?» | `bar_h`, memoria correcta ✓ |
| 6 | Evolución mensual 2025 | Línea con etiquetas año-mes, total 495, nota de meses sin registros ✓ |
| 7 | «Representalo mediante un gráfico de líneas» / «Mostrame la tabla» | Locales, 0 solicitudes ✓ |
| 8 | «Ahora para 2024» | Línea ✓ |
| 9 | Casos activos y cerrados por región | Agrupadas con patrones, altura ajustada ✓ |
| 10 | Casos por sexo (multibase) | `bar_h` ✓ |
| 11 | Consulta vacía (1990) | Sin gráfico ✓ |
| 12 | Casos por establecimiento | Aviso de truncamiento + tabla ✓ |

Regresión de ámbito con el perfil Hatillo:

- «Salir» limpia el historial.
- «Todas las regiones» devuelve solo el ámbito propio (una categoría, tabla).
- «Región Brunca» devuelve vacío dentro del ámbito.

Correcciones durante la revisión visual:

- mayúscula en títulos de segunda serie;
- altura y grosor de barras agrupadas;
- nota de huecos en líneas;
- desbordamiento horizontal del marco desplazable.

## 10. Costos y eficiencia

| Concepto | Impacto |
|---|---|
| Llamadas adicionales al modelo | 0 (las órdenes visuales locales evitan además la llamada que antes habría generado una nueva pregunta) |
| Tokens | +~70 tokens estimados por generación (línea de regla 8.2) |
| Latencia | ~1 ms por respuesta en Python; validación en Node despreciable |
| Tamaño de respuesta | ≤ 771 bytes adicionales |
| Consultas reales al proveedor (Groq gpt-oss-120b) | ~16–18 llamadas, ~US$0,15 estimados (presupuesto US$0,50) |

## 11. Limitaciones conocidas

- Las medidas `Decimal` (promedios o sumas decimales) no se grafican porque el ejecutor las serializa como texto.
- Con `node --watch`, los cambios que OneDrive hace en los archivos reinician la API y una consulta en curso puede fallar. Ocurre solo en desarrollo.
- Una petición fuera de ámbito devuelve un resultado vacío dentro del ámbito en lugar de un rechazo explícito. Es un comportamiento heredado del Paso 7.3.1.
- Las órdenes visuales locales no actualizan la preferencia en la memoria del servidor. Una pregunta nueva usa la última preferencia pedida al servidor.
- No hay barras apiladas al 100 % ni ejes dobles. Las medidas de unidades distintas se muestran como tabla.
- El selector muestra los tipos con nombres en español y no ofrece tipos incompatibles.
- El texto narrativo de la respuesta sigue generándolo el modelo. El gráfico no lo modifica.
- La nota de períodos omitidos solo cubre año y mes numéricos.

## 12. Archivos

**Nuevos**

- `services/agente-sql-cencinai/src/visualization.py` — reglas y especificación.
- `services/agente-sql-cencinai/tests/test_visualization.py`
- `services/agente-sql-cencinai/scripts/visualization_check.py` — comprobación contra SQL Server.
- `services/agente-sql-cencinai/docs/PASO-8.2-VISUALIZACIONES-DINAMICAS.md`
- `apps/api/src/modules/asistente/visualizacion-asistente.js` — validación y reconstrucción.
- `apps/api/tests/asistente-visualizacion.test.js`
- `apps/web/src/funcionalidades/asistente/visualizacion.js` — opciones ECharts, comandos locales.
- `apps/web/src/funcionalidades/asistente/VisualizacionResultado.jsx`
- `apps/web/tests/asistente-visualizacion.test.jsx`

**Modificados**

- `services/agente-sql-cencinai/src/multibase_pipeline.py` — `_visualization`, `_chart_exposure`.
- `services/agente-sql-cencinai/src/chat_contract.py` — campo `visualization`.
- `services/agente-sql-cencinai/src/conversation_memory.py` — clave `presentacion`.
- `services/agente-sql-cencinai/src/agent_generator_langchain.py` — regla de presentación.
- `services/agente-sql-cencinai/README.md` — sección Paso 8.2.
- `apps/api/src/modules/asistente/servicio-asistente.js` — adjunta la especificación validada.
- `apps/web/src/funcionalidades/asistente/RespuestaAsistente.jsx`
- `apps/web/src/funcionalidades/asistente/AsistenteDatosPagina.jsx`
- `apps/web/src/funcionalidades/asistente/asistente.css`
- `apps/web/src/componentes/visualizacion/GraficoECharts.jsx` — registra `LineChart` y `AriaComponent`.
- `apps/web/tests/echarts-mock.cjs`

Los scripts de ejecución en Windows (`results/run_paso82_visualizacion.cmd`, `.local/asistente/*.cmd`) quedan fuera del control de versiones.

## 13. Propuesta de commit

```
feat(asistente): incorporar visualizaciones dinámicas de resultados
```
