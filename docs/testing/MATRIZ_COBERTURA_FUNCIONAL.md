# Matriz de cobertura funcional

Autora: Sarah Priscilla Quesada Chaves.
Fecha: 2026-11-30.
Fuentes: `FUNCTIONAL_SPEC_v0.8.md`, `USE_CASES_v0.8.md`,
`docs/decisions/0004-decisiones-posteriores-v08.md` y las suites del repositorio.

Un recorrido general no equivale a cobertura exhaustiva. El estado describe
la evidencia existente, no un porcentaje de líneas.

Leyenda: `CUBIERTO` exige el escenario y sus bordes relevantes.
`PARCIAL` acredita una parte. `PENDIENTE` no tiene prueba del escenario.
`NEEDS_VALIDATION` no se convierte en aserción.

## Módulos y ámbitos

| Módulo | Ámbitos | Estado | Evidencia principal | Hueco |
| --- | --- | --- | --- | --- |
| Referencias y Posibles | Establecimiento, Oficina Local | PARCIAL | API `reference-*`, `posibles-referencias`; E2E `referencias-navegador`, `posibles-referencia`, `referencias-casos` | Carga de plantilla válida en navegador; recorrido de admisión no reejecutado en este corte |
| Sesiones y valoración | Oficina Local | PARCIAL | `proceso-servicio`, `sesiones-casos`, recorridos previos | Valoración Ninguno y sesión sin caso siguen en los recorridos largos, no en suite propia |
| Apertura, expediente, traslado y cierre | Oficina Local; consulta Regional y Nacional | PARCIAL | `ciclo-*`, `expediente-critico`, `ambitos-operacion` | Traslado y revaloración sin E2E dedicado |
| Atenciones | Oficina Local | PARCIAL | `atenciones-servicio`, `ambitos-operacion` | Alta individual y grupal siguen en el expediente crítico |
| Programación | Oficina Local; consulta Regional y Nacional | PARCIAL | `programacion-servicio`, `ambitos-operacion` | RN-015 posterior a v0.8: `NEEDS_VALIDATION` |
| Documentos, coordinaciones y exportaciones | Oficina Local | PARCIAL | `exportacion-ambito`, tramo de expediente | Hash de duplicados cubierto en API, no en E2E propio |
| Reportería | Cuatro ámbitos | PARCIAL | `reporteria-*`, `informes-ambito`, `informe-historico` | RN-040 sigue provisional. Informes anteriores a la migración 113 no tienen gráfico guardado |
| Inicio, búsqueda y autorización | Cuatro ámbitos | PARCIAL | `authorization-model`, `inicio`, visual, `ambitos-operacion` | Sesión SIDINACC: `NEEDS_VALIDATION` |

## Referencias y Posibles referencias

| ID | HU / RF / CU / RN | Escenario | Nivel | Estado | Evidencia |
| --- | --- | --- | --- | --- | --- |
| TC-REF-001 | HU-013, RF-030, CU-04 | Enviar y dejar pendiente de revisión | E2E | PARCIAL | `referencias-navegador.spec.js` |
| TC-REF-007 | HU-013, RF-030, RF-098, RN-028, CU-04 | Guardar y recuperar borrador sin envío | E2E | CUBIERTO en navegador | `referencias-casos.spec.mjs`, corrida 2026-11-30 |
| TC-REF-008 | HU-013, RF-028, CU-04 | Persona obligatoria antes de continuar | E2E | CUBIERTO en navegador | `referencias-casos.spec.mjs`, corrida 2026-11-30 |
| TC-REF-011 | RF-024, CU-04 | Motivo obligatorio antes de continuar | E2E | CUBIERTO en navegador | `referencias-casos.spec.mjs`, corrida 2026-11-30 |
| TC-REF-010 | RF-024, CU-04 | Motivo fuera de catálogo | API | CUBIERTO | `reference-rules.test.js` |
| TC-REF-012 | HU-014, CU-05, RN-021 | Precarga de plantilla válida | API | CUBIERTO | `reference-service.test.js` |
| TC-REF-013 | CU-05 | Archivo de plantilla inválido | E2E | CUBIERTO en navegador | `referencias-casos.spec.mjs`, corrida 2026-11-30 |
| TC-REF-015 | HU-015, RF-117, CU-06 | Filtro de bandeja sin resultados | E2E | CUBIERTO en navegador | `referencias-casos.spec.mjs`, corrida 2026-11-30 |
| TC-REF-016 | HU-018, RF-034, CU-06 | Admitida y No requiere; otra oficina no ve | E2E | PARCIAL | `referencias-navegador.spec.js` |
| TC-REF-018 | HU-016, RNF-001 | Denegación fuera de ámbito | E2E + API | PARCIAL | recorrido de oficinas y `reference-http` |
| TC-REF-019 | HU-014, RF-036, CU-05 | Descarga de plantilla técnica y rechazo de archivo inválido | E2E | CUBIERTO en navegador | `referencias-casos.spec.mjs`, corrida 2026-11-30 |
| TC-REF-020 | HU-049, RF-127, CU-37 | Filtro de Posibles referencias | E2E | CUBIERTO en navegador | `referencias-casos.spec.mjs`, corrida 2026-11-30 |
| TC-REF-021 | HU-049, RN-037, CU-37 | Crear referencia desde sugerencia sin duplicar | E2E | PARCIAL | `posibles-referencia.spec.js` |
| TC-REF-024 | RF-002, 0002, 0003 | Regional, Nacional y sin capacidades no operan la bandeja | E2E + API | CUBIERTO en navegador y API | `referencias-casos.spec.mjs`, corrida 2026-11-30 |
| TC-REF-026 | RF-035, CU-06 | Impresión desde el navegador sin cambiar el estado | E2E | CUBIERTO en navegador | `referencias-casos.spec.mjs`, corrida 2026-11-30 |
| TC-REF-CP01 | HU-013, RF-024, CU-04; decisión 0006 | Ayuda contextual de factores de riesgo con cursor, teclado y clic | Unitaria web | CUBIERTO | `contexto-riesgo-referencia.test.jsx` |
| TC-REF-CP02 | HU-013, HU-014, RF-024, RF-036, CU-04, CU-05; decisión 0006 | Contexto de riesgo obligatorio, sin motivos inexistentes; plantilla 1 y 2; detalle, documento e históricas | API + unitaria web | CUBIERTO en pruebas automatizadas; E2E actualizado sin corrida | `reference-service.test.js`, `reference-rules.test.js`, `contexto-riesgo-referencia.test.jsx`, `referencias-casos.spec.mjs` |
| TC-REF-CP03-04 | HU-013, HU-014, RF-024, CU-04; decisión 0006 | Condiciones de malnutrición y necesidades especiales: obligatorias, catálogo cerrado, «Otro» con especificación; borradores; plantilla 1, 2 y 3; detalle, documento e históricas | API + unitaria web + E2E + verificación local API y SQL | CUBIERTO, corrida 2026-12-16 | `reference-service.test.js`, `condiciones-motivo-referencia.test.jsx`, `referencias-casos.spec.mjs` (TC-REF-011) |
| TC-ATE-CP05 | HU-036, RF-068, RF-069, CU-24; decisión 0006 | Una atención individual con una o varias disciplinas: obligatoria, sin repetidos, catálogo vigente; transacción; expediente, PDF, reportería sin multiplicar totales; históricas migradas; asistente | API + unitaria web + E2E + verificación local API y SQL | CUBIERTO, corrida 2026-12-18 | `atenciones-disciplinas.test.js`, `reporteria-corte.test.js`, `atenciones-disciplinas.test.jsx`, `expediente-critico.spec.js` |
| TC-REF-NV-01 | HU-049, §17.2 | Detección productiva | — | NEEDS_VALIDATION | No se aserta |
| TC-REF-NV-02 | §17.4 | Sesión institucional SIDINACC | — | NEEDS_VALIDATION | Solo identidades `dev-*` |
| TC-REF-NV-03 | RF-035, 0004 | Plantilla gráfica oficial | — | NEEDS_VALIDATION | Se prueba la plantilla técnica, no un formato oficial |

## Revisión A-09

A-09 cerró en `APPROVED_WITH_NOTES`.
No hay hallazgos bloqueantes. Las notas menores quedaron así: el cierre
regional exige 403; Regional tampoco puede crear una actividad por la API;
la sesión sin fecha no aumenta el listado. El reintento por clave duplicada
usa el PNG guardado cuando existe. La impresión sigue usando una referencia
pendiente ya presente en el entorno de prueba. No hay script de baja de la
columna `imagen_png`; quitarla no borra los agregados.

## Hallazgos de A-09 incorporados

La revisión independiente del lote anterior no entregó dictamen: el agente
se interrumpió durante la lectura. Se incorporó lo que esa lectura ya
mostraba y lo que el código confirmaba:

- TC-REF-008 anunciaba persona y motivo, pero solo comprobaba la persona.
  El motivo quedó en TC-REF-011.
- Los seis casos nuevos no se tratan como cobertura completa de Referencias.
- La impresión no estaba ejercida en el navegador. Quedó en TC-REF-026.
- La descarga posterior del informe analítico no conservaba los gráficos.
  La emisión sí los incrustaba; la consulta histórica no tenía el PNG.
  La migración `113_informe_imagen_visualizacion` guarda `imagen_png`.
  Los informes anteriores quedan sin imagen y siguen mostrando la serie.

## Corrida del 2026-11-30, continuación

Aprobados en este corte, contra la aplicación `5174` y la API `4000`:

- Referencias: TC-REF-007, 008, 011, 015, 019, 020, 024 y 026.
- Sesiones: TC-SES-003 y TC-SES-004.
- Casos, programación y atenciones: TC-CAS-003, TC-PRG-002 y TC-ATE-002.
- Reportería: TC-REP-002. La descarga posterior conservó título, análisis
  y la misma cantidad de imágenes que la emisión.
- API: `reporteria-informe.test.js`, 8 aprobadas.

Regresión funcional global del mismo corte: `npm run test:e2e`, 19 aprobadas,
0 fallidas. Incluye expediente crítico, posibles referencias, admisión,
informes de los cuatro ámbitos y los casos nuevos.

No se debilitó la aserción de impresión: el clic obtiene HTTP 200 del
documento y una lectura posterior del mismo recurso contiene el consecutivo.
El estado sigue pendiente de revisión.

## Casos que permanecen pendientes


| ID | Módulo | Escenario | Estado |
| --- | --- | --- | --- |
| TC-SES-003 | Sesiones | No guarda sin fecha | CUBIERTO en navegador, 2026-11-30 |
| TC-SES-004 | Sesiones | Establecimiento no crea sesiones | CUBIERTO, 2026-11-30 |
| TC-CAS-003 | Casos | Regional consulta y no cierra | CUBIERTO, 2026-11-30 |
| TC-PRG-002 | Programación | Regional no crea actividades | CUBIERTO, 2026-11-30 |
| TC-ATE-002 | Atenciones | Establecimiento no registra | CUBIERTO, 2026-11-30 |
| TC-REP-002 | Reportería | Descarga posterior conserva gráficos y análisis | CUBIERTO, 2026-11-30 |
| TC-SES-002 | Valoración | Categorías, Ninguno excluyente y confirmación | PENDIENTE como suite propia |
| TC-CAS-001 | Expediente | Ciclo contrastado con SQL | PARCIAL |
| TC-CAS-002 | Traslado | Cierre por traslado sin continuidad automática | PENDIENTE en E2E |
| TC-ATE-001 | Atenciones | Individual, grupal y duplicado | PARCIAL |
| TC-PRG-001 | Programación | Alta, reprogramar y cancelar | PARCIAL |
| TC-PRG-NV | Programación | Nueva transición después de reprogramar | NEEDS_VALIDATION |
| TC-DOC-001 | Documentos | Carga y exportación de ámbito | PARCIAL |
| TC-REP-001 | Reportería | Informe de los cuatro ámbitos | PARCIAL |
| TC-REP-NV | Reportería | Ratificación de RN-040 | NEEDS_VALIDATION |
| TC-INI-001 | Inicio | Resumen por ámbito y búsqueda contextual | PARCIAL |
| TC-AUT-NV | Autorización | Sesión productiva y permisos UTIC | NEEDS_VALIDATION |
