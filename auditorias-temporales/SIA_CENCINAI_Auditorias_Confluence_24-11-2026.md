# SIA-CENCINAI — Auditorías funcionales para actualización de Confluence

Documento de trabajo para Codex CLI con MCP de Confluence

Este archivo reúne íntegramente las dos auditorías proporcionadas el 24/11/2026 y no sustituye el contraste con el repositorio local ni con el contenido actual de Confluence

---

# PRIMERA AUDITORÍA — Consistencia documental


# Auditoría de consistencia y actualización documental de SIA-CENCINAI

## 1. Criterio de auditoría

La fuente de Confluence analizada es **Historias de Usuario y Requerimientos**, versión 0.7, todavía definida como backlog vivo de descubrimiento y refinamiento funcional.

La comparación se realizó contra:

`docs/functional/FUNCTIONAL_SPEC_v0.7.md`  
`docs/functional/USE_CASES_v0.7.md`  
`docs/architecture/AUTHORIZATION_MODEL.md`  
`docs/architecture/SIDINACC_LOCAL_REPLICA_SPEC.md`  
`docs/architecture/POSIBLES_REFERENCIAS.md`  
`docs/architecture/REFERENCES_MODULE.md`  
`docs/architecture/ENTREGA_PRACTICA_ESTADO.md`  
`docs/agent-workflow/sources-and-validation.md`  
ADR `0002-authorization-model.md` y `0003-local-office-actors.md`  
implementación en `apps/api`, `apps/web`, migraciones, seeds y pruebas publicadas en `main`.

Las diferencias se clasifican como **documentación desactualizada**, **decisión funcional posterior**, **implementación incompleta**, **inconsistencia documental/técnica**, **detalle técnico que no debe convertirse en requisito**, o **NEEDS_VALIDATION**.

---

# 2. Matriz de hallazgos

## A. Usuarios, roles, autorización y ámbitos

| Identificador / sección | Página y apartado Confluence | Documentado actualmente | Evidencia del repositorio publicado | Hallazgo / tipo | Cambio recomendado | Redacción propuesta | Justificación | Prioridad | ¿Confirmación? |
|---|---|---|---|---|---|---|---|---|---|
| **ACT-01, RF-002, RF-086, HU-050, CU-38, §5.1, §17.3** | Actores; Modelo jerárquico; Reportería | Establecimiento **no recibe Reportería**; visualizaciones/KPI siguen pendientes de validación. | `FUNCTIONAL_SPEC_v0.7.md:159-174` ahora declara Reportería limitada para Establecimiento. `capabilities.js:71-80` concede `REPORTING_READ` y `REPORTING_EXPORT`. `servicio-proceso.js:973-986` habilita consulta e informe. `rutas-reporteria.js:155-175` publica rutas específicas. Commit `f21b8b4…` modificó deliberadamente especificación y código el 20/11. | **Decisión posterior implementada + contradicción documental.** No parece accidente del código, pero la fuente institucional que la autoriza no está cerrada: `sources-and-validation.md` todavía mantiene NV-AUTH-07 como pendiente. | No “corregir” Confluence automáticamente. Primero ratificar la decisión del 20/11. Si se confirma, actualizar **todas** las referencias a permisos de Establecimiento de forma atómica. Si no se confirma, corresponde revisar la implementación. | **Si se confirma:** “Establecimiento dispone de Reportería limitada exclusivamente a sus establecimientos autorizados y al universo de sus referencias. No accede al catálogo de casos y atenciones de Oficina Local ni a información de unidades superiores.” | Es la discrepancia con mayor riesgo porque afecta autorización y exposición de información. El código no debe convertirse unilateralmente en requisito institucional. | **Alta** | **Sí** |
| **ACT-02, ACT-03, ACT-04 / RF-002** | §4 Actores, §5.2 Oficina Local | Los tres actores se describen con funciones diferentes, pudiendo interpretarse como permisos técnicos diferentes. | `docs/decisions/0003-local-office-actors.md`: Profesional EE.II., Equipo Interdisciplinario y Jefatura se mapean al mismo rol interno `OFICINA_LOCAL` y comparten capacidades de SIA. | **Omisión de decisión posterior.** Las responsabilidades institucionales pueden diferir, pero no existen tres perfiles de autorización dentro de SIA. | Añadir una aclaración al final de ACT-02/03/04 y §5.2 sin eliminar los actores históricos. | “ACT-02, ACT-03 y ACT-04 representan actores institucionales diferenciados por su función, pero para efectos de autorización interna de SIA-CENCINAI se mapean al mismo nivel `OFICINA_LOCAL` y comparten las capacidades autorizadas para dicho ámbito, salvo decisión institucional posterior.” | Evita que Codex o futuros desarrolladores inventen subroles que el ADR rechazó. | **Media** | No |
| **RF-104 / RNF-001, RNF-002 / §16–17.4** | Integraciones; Seguridad | Se prevé autenticación institucional, pero no queda suficientemente explícita la separación entre integración productiva y entorno técnico actual. | `SIDINACC_LOCAL_REPLICA_SPEC.md:588-683`: relación usuario→perfil→establecimientos no está suficientemente definida por CAH y no debe inventarse. `AUTHORIZATION_MODEL.md`: proveedor de desarrollo/sintético mientras UTIC define sesión real. | **Ambigüedad de estado de implementación.** Al leer solo Confluence puede parecer que la autenticación SIDINACC ya está integrada o que la réplica local representa el contrato productivo. | Añadir nota de estado técnico, sin cambiar el requisito futuro. | “El entorno actual utiliza un proveedor de identidad de desarrollo y una réplica local de SIDINACC/CAH para validación técnica. Esto no certifica el mecanismo productivo de autenticación. Sesión institucional, traducción perfil→rol y fuente de establecimientos autorizados permanecen pendientes de definición con UTIC.” | Distingue con claridad **funcionalidad objetivo** de **infraestructura de prueba**. | **Alta** | Sí, para el contrato productivo |
| **ACT-07 / RF-099–RF-101** | Actores; Administración funcional | El administrador autorizado “gestiona catálogos, versiones y configuraciones”. | `sources-and-validation.md:52-53`: `catalog.manage` existe como capacidad, pero ningún rol interno la posee. | **Implementación incompleta.** No debe rebajarse el requisito para acomodar el código. | Mantener ACT-07/RF vigentes y añadir estado de implementación pendiente. | “La administración funcional permanece como capacidad requerida. La asignación productiva del rol autorizado y el mecanismo de acceso administrativo todavía no están implementados/validados.” | Impide que documentación de entrega confunda “capacidad modelada” con “módulo disponible”. | **Media** | Sí |
| **HU-011, HU-012, HU-033, HU-035 / RF-019, RF-056** | Consulta Regional/Nacional; §17.4 | Permisos sensibles permanecen “a refinar”. | `sources-and-validation.md:48-49`: la implementación actual retira valoración, riesgo, protección, plan, atenciones y documentos de las consultas superiores mientras no exista autorización. | **Pendiente funcional correctamente identificado, pero falta documentar el comportamiento seguro actual.** | Conservar el pendiente y agregar cuál es la política provisional de la implementación. | “Hasta validación institucional, Regional y Nacional operan con exposición restringida de detalle sensible. La ausencia actual de determinados campos es una política provisional de mínimo privilegio y no resuelve definitivamente qué información podrá consultarse en producción.” | Evita interpretar la UI actual como definición funcional definitiva. | **Media** | Sí |
| **RF-002 / modelo de ámbito** | §5 Modelo jerárquico; §17.4 Seguridad | Se explica un único nivel institucional por sesión, pero no se define combinación de roles/ámbitos. | `sources-and-validation.md:40-47`: siguen abiertos multirol entre niveles y unión simultánea de varias OL/regiones; hoy se deniega en lugar de ampliar ámbito. | **Omisión de decisión pendiente.** | Incorporar dos preguntas explícitas en §17.4, sin diseñar solución. | “Pendiente: definir si una persona puede poseer simultáneamente autorizaciones de distintos niveles y cómo se resuelve el ámbito efectivo. Pendiente: definir si múltiples Oficinas Locales o Regiones del mismo nivel pueden consultarse como un único ámbito.” | Son reglas de seguridad que no deben resolverse por inferencia técnica. | **Media** | **Sí** |

---

## B. Búsqueda de personas, SIDINACC y réplica institucional

| Identificador / sección | Página / apartado | Documentado actualmente | Evidencia del repositorio | Hallazgo / tipo | Cambio recomendado | Redacción propuesta | Justificación | Prioridad | ¿Confirmación? |
|---|---|---|---|---|---|---|---|---|---|
| **RF-001, RF-011, RF-112 / §16–17.7** | Identidad; Integraciones | Identidad única y reutilización de datos maestros, dejando el mecanismo definitivo pendiente. | `SIDINACC_LOCAL_REPLICA_SPEC.md`: SIA usa `PER_idPersona` provisionalmente; datos maestros viven en la fuente institucional y SIA conserva snapshots históricos cuando corresponde; la clave definitiva `PER_idPersona` vs `RCS_idPersona` sigue TODO-UTIC. | **Regla arquitectónica importante insuficientemente explicitada.** | Añadir distinción “identificador externo vs snapshot histórico”; no trasladar detalles de DDL a RF. | “SIA no será la fuente maestra de identidad. Mantendrá el identificador institucional de integración y conservará únicamente los snapshots históricos requeridos por los registros de SIA. La clave institucional definitiva de interoperabilidad permanece pendiente de confirmación con UTIC.” | Evita duplicación futura de personas y protege la separación entre los dominios SIDINACC y SIA. | **Media** | Sí, para clave definitiva |
| **RF-008–RF-016** | Búsqueda contextual | Ya elimina pantalla general Personas/Clientes y conserva búsqueda contextual. | `sidinacc-person-reader.js`, `person-query-service.js`, `territorial-scope.js` implementan lectura filtrada por ámbito; réplica local es de solo lectura. | **Sin contradicción funcional relevante.** Falta solo registrar el estado técnico actual. | No modificar RF/HU. Añadir nota de implementación bajo integración. | “La implementación publicada resuelve la búsqueda contextual mediante un adaptador de lectura sobre la réplica local; la integración productiva con la fuente institucional continúa pendiente.” | Esta es una zona donde **no conviene reescribir requisitos** solo porque la implementación ya existe. | **Baja** | No |

---

## C. Referencias y posibles referencias

| Identificador / sección | Página / apartado | Documentado actualmente | Evidencia del repositorio | Hallazgo / tipo | Cambio recomendado | Redacción propuesta | Justificación | Prioridad | ¿Confirmación? |
|---|---|---|---|---|---|---|---|---|---|
| **HU-013 CA-25/26, HU-014, RF-114, RF-115, RN-030, CU-04/CU-05** | EP-02; RF Detección y referencia; RN | Confluence todavía dice “**Asignar consecutivo institucional**” y permite interpretar que el sistema lo construye/asigna. | `FUNCTIONAL_SPEC_v0.7.md:990-996, 3095-3097`; `USE_CASES_v0.7.md:13`: decisión confirmada por Alina 05/11. `reference-rules.js:92-116`; `030_references.sql`: consecutivo manual, sin secuencia automática. | **Documentación desactualizada por decisión funcional posterior confirmada.** | Actualizar todas las trazas asociadas, no solo RF-114. | **CA-25:** “La persona usuaria digita el consecutivo institucional completo. El sistema valida patrón y unicidad, conserva el valor canónico y no genera números, no completa la serie ni exige correlatividad.” **RF-114:** mismo principio; normalización limitada a recortar espacios extremos y mayúsculas. | Es una corrección funcional explícitamente confirmada, no una decisión técnica del desarrollador. | **Alta** | **No** |
| **HU-049 / RF-127 / CU-37 / §16 y §17.2** | Posibles referencias | Correctamente declara que la detección automática depende de fuentes autorizadas/UTIC y no es productiva. | `docs/architecture/POSIBLES_REFERENCIAS.md`: pantalla, persistencia, conciliación y detección **sintética local** ya existen; modo `INSTITUCIONAL` no aplica equivalencias clínicas no validadas. Commit `092c234…` implementó el módulo. | **Estado de implementación incompleto en Confluence.** Puede parecer que toda la funcionalidad está pendiente. | Mantener intacta la limitación institucional, pero distinguir tres estados: experiencia/UI implementada, detección sintética local implementada, integración institucional pendiente. | “La sección, persistencia, filtros y flujo hacia creación de referencia están implementados. Existe detección sintética únicamente para validación local. La detección institucional automática no se declara productiva: fuente, códigos, equivalencias y mecanismo de integración requieren validación con UTIC.” | Evita tanto subestimar lo construido como declarar productivo un mecanismo clínico no validado. | **Alta** | No para el estado; Sí para la integración |
| **HU-014 / RF-036–037 / §17.6** | Plantilla Excel | Estructura final, una vs múltiples referencias y versionamiento siguen pendientes. | `REFERENCES_MODULE.md` y código actual tienen una versión técnica `SIA-REF-PLANTILLA-1`, una referencia por archivo y validaciones concretas. | **Implementación concreta coexistiendo con diseño institucional pendiente.** | No convertir la implementación v1 en requisito definitivo. Documentarla como versión técnica provisional. | “La implementación actual utiliza una plantilla técnica v1 de una referencia por archivo. Esta decisión de implementación no cierra la definición institucional final de estructura, multiplicidad ni política de compatibilidad/versionamiento.” | Responde directamente a la distinción entre “ya funciona” y “ya fue aprobado”. | **Media** | Sí, si se quiere convertir en diseño definitivo |
| **HU-013 CA-12/13, RF-024 / catálogos de valoración** | Referencia y valoración | Requisitos describen categorías y reglas, pero no reflejan completamente los catálogos usados en la validación de fidelidad posterior. | `AUDITORIA_FIDELIDAD_VISTAS.md`: el 18/11 se aplicaron **localmente** 13 motivos de Salud, 3 motivos de factor de riesgo y valoración v2 de 9 categorías/74 factores. Los scripts siguen publicados bajo `database/.../pending/100`, `101`, `102`; las pruebas dicen expresamente “scripts pendientes, sin activarlos”. | **Diferencia entre código publicado y estado local.** No existe base para afirmar que toda instalación de `main` ya posee estos catálogos. | No copiar ciegamente el estado local a Confluence. Añadir una nota de formalización/estado de catálogos y, si esos catálogos son decisión funcional vigente, promoverlos formalmente a la especificación y al mecanismo de migración correspondiente. | “Los catálogos de referencia y valoración deben versionarse y desplegarse de manera controlada. La validación local del 18/11 no equivale por sí sola a una migración publicada/aplicada en todos los entornos.” | Es exactamente el tipo de diferencia local/publicada que la auditoría debía preservar. | **Alta** | **Sí** |

---

## D. Sesiones, valoración, casos y expediente

| Identificador / sección | Página / apartado | Documentado actualmente | Evidencia del repositorio | Hallazgo / tipo | Cambio recomendado | Redacción propuesta | Justificación | Prioridad | ¿Confirmación? |
|---|---|---|---|---|---|---|---|---|---|
| **HU-020, HU-022 / RF-041–048 / RN-009** | Sesión y valoración | Revaloraciones sucesivas, preservación histórica y prioridad recalculada ya están descritas. | `servicio-proceso.js`, `repositorio-proceso.js`, `040_sessions_and_assessments.sql`, `050_cases_and_plans.sql`, pruebas de proceso. | **Coherente.** | No reescribir. Mantener como referencia canónica. | Sin cambio funcional. | Aquí el código y Confluence están alineados; tocarlo aumentaría riesgo sin beneficio. | **Baja** | No |
| **HU-027 / RF-059–060 / CU-19** | Coordinaciones interinstitucionales | Institución, responsable, motivo, fecha y estado. | `USE_CASES_v0.7.md` documenta decisión 18/11: institución, **modalidad**, motivo, estado y **observaciones** separados. `validacion-ciclo.js:101-116`, `servicio-ciclo.js:480-548`, migración `110...sql:87-90` implementan modalidad y observaciones. | **Decisión posterior no propagada a HU/RF canónicos.** | Actualizar HU-027 CA-03 y RF-059, preservando RF-060. | “La coordinación deberá conservar fecha, institución, modalidad cuando aplique, profesional responsable, motivo, estado y observaciones. Digitador y profesional responsable podrán ser distintos y conservarán trazabilidad independiente.” | La decisión aparece tanto en el resumen funcional posterior como en código y esquema. | **Media** | No, salvo que la “modalidad” aún no haya sido validada institucionalmente |
| **HU-026 / RF-058** | Documentos | Requisito funcional general: cargar/consultar documentos y metadatos. | `almacen-documentos.js`: formatos implementados y SHA-256; migración `110...sql:92-135`: hash y unicidad por caso; `servicio-ciclo.js:636-727`: carga, descarga y PDF de inventario. | **Funcionalidad implementada con decisiones técnicas más específicas que el requisito.** | **No** elevar SHA-256, ruta de almacenamiento o extensiones actuales a requisitos institucionales salvo necesidad. Añadir solo una nota de implementación técnica en documentación de arquitectura. | “La implementación actual conserva archivos asociados al expediente, permite su descarga y evita duplicados binarios por caso mediante una huella técnica. Estos mecanismos son internos y no alteran RF-058.” | Respeta la separación “requisito institucional vs detalle de implementación” exigida en la auditoría. | **Baja** | No |
| **HU-030 / RF-064–065 / CU-22** | Reporte individual de caso | El requisito objetivo contempla reporte estructurado reutilizando historial y trazabilidad. | `servicio-ciclo.js:6,31-32,133,189`: plantilla sigue `NEEDS_VALIDATION`; el registro conservado guarda básicamente fecha, tipo, responsable y motivo. `USE_CASES_v0.7.md` decisión 18/11: “la pestaña operativa de reportes no se usa”. | **Implementación incompleta respecto al requisito objetivo.** | No debilitar HU-030. En la sección de pendientes/estado indicar que el registro/trazabilidad parcial existe, pero la salida institucional completa y su UI siguen pendientes. | “HU-030 continúa siendo requisito objetivo. Actualmente existe conservación de metadatos y una vista provisional; el documento institucional definitivo y su presentación operativa permanecen pendientes de validación.” | Impide que un comportamiento parcial sea presentado como HU-030 completamente terminado. | **Alta** | Sí, si se pretende retirar/modificar HU-030 |
| **HU-028, HU-029; RF-061–063; CU-20/CU-21** | Traslado | Ya establece cierre del origen, nueva referencia independiente y retiro de continuidad. | `servicio-ciclo.js`, pruebas de ciclo y `AUDITORIA_FIDELIDAD_VISTAS.md` mantienen exactamente el mismo comportamiento. | **Sin inconsistencia. Control de no regresión.** | **No cambiar la regla.** Conservar identificadores retirados y su trazabilidad. | “El traslado únicamente cierra el caso de origen con motivo Traslado. No crea bandeja de recepción, ingreso pendiente, confirmación de continuidad, vínculo obligatorio ni caso automático en destino.” | Es importante conservarlo expresamente porque versiones históricas sí tenían otro flujo. | **Alta — protección** | No |

---

## E. Reportería, indicadores e informes

| Identificador / sección | Página / apartado | Documentado actualmente | Evidencia del repositorio | Hallazgo / tipo | Cambio recomendado | Redacción propuesta | Justificación | Prioridad | ¿Confirmación? |
|---|---|---|---|---|---|---|---|---|---|
| **§15.3, RF-083–091, HU-038/040/042** | Reportería | Doce visualizaciones y filtros están descritos, pero el `.md` todavía usa una definición más general de edad y no contiene la decisión de presentación del 20/11. | `FUNCTIONAL_SPEC_v0.7.md:3494-3505`: nueva §15.5. Nacional agrega inicialmente por Región; Regional por OL; OL por establecimiento; estado vigente separado del período; porcentajes definidos; “Ver datos”. `USE_CASES_v0.7.md` recoge además decisión 18/11 sobre sexo y grupos de edad. | **Documentación desactualizada por decisiones posteriores.** | Incorporar §15.5 y propagar sus semánticas a HU/RF/CU correspondientes. | “La visualización territorial adapta el nivel de agregación al ámbito: Nacional→Región, Regional→Oficina Local, Oficina Local→establecimiento. Los indicadores de estado vigente se identifican como ‘Estado al dd/MM/yyyy’; los indicadores temporales como ‘Período: aaaa’. La fecha de consulta se muestra una sola vez.” | Aclara una diferencia analítica real; no es decoración de UI. | **Alta** | No, salvo el acceso de Establecimiento |
| **HU-038/040/042, §15.3** | Sexo y edad | Confluence dice que pueden usarse agrupaciones analíticas adecuadas “sin inventar grupos etarios institucionales”. | `USE_CASES_v0.7.md` registra decisión 18/11: sexo visible Hombre/Mujer y filtro Todos; edades `0–2`, `3–5`, `6–12`, `13–17`, `18+`. `FUNCTIONAL_SPEC_v0.7.md` ya incorporó esos grupos. | **Decisión posterior aún no reflejada en Confluence.** | Sustituir la formulación abierta por los grupos analíticos acordados, dejando claro que son agrupaciones de reportería, no categorías institucionales clínicas. | “Para fines analíticos de Reportería se utilizarán 0–2, 3–5, 6–12, 13–17 y 18 años o más. Estas agrupaciones no constituyen una clasificación clínica o normativa adicional.” | Elimina ambigüedad sin atribuir a los grupos una naturaleza que no tienen. | **Media** | No |
| **HU-050 / RF-130–131 / CU-38** | Informe analítico | Confluence limita el flujo principal a 5–12 visualizaciones del catálogo de doce y mantiene Reportería de Establecimiento pendiente. §17.3 lo dice expresamente. | Implementación posterior: Establecimiento tiene **7** indicadores propios (`ensamblar-corte.js:1220-1332`) y puede generar informe. `USE_CASES_v0.7.md` reconoce Establecimiento como actor de CU-38, pero el propio CU-38 todavía habla de “las doce opciones”. | **Inconsistencia interna posterior al cambio del 20/11.** | Si se ratifica Reportería de Establecimiento, reescribir HU-050/CU-38 de forma genérica por “visualizaciones autorizadas y disponibles” y documentar el catálogo reducido de Establecimiento. | “El usuario seleccionará al menos cinco visualizaciones autorizadas y disponibles para su ámbito, hasta el máximo disponible y sin superar doce. En Establecimiento el universo es el catálogo reducido de indicadores de referencias; Oficina Local, Regional y Nacional utilizan el catálogo principal de doce.” | Actualmente el código tiene 7 opciones para Establecimiento, mientras parte de la documentación todavía presume 12. | **Alta** | **Sí**, ligada al hallazgo de permisos |
| **HU-050 / RNF-005/017** | Informe analítico | La instantánea histórica es “cuando técnicamente viable”; formato final pendiente. | `servicio-reporteria.js:640-719`, `111_informe_unicidad_ambito.sql`: persistencia e idempotencia de informes por ámbito; rutas actuales descargan HTML. | **Implementación más avanzada que el requisito, sin que cambie la decisión funcional de formato.** | Añadir estado técnico: persistencia histórica ya implementada; **no** convertir HTML en formato institucional obligatorio. | “La implementación actual conserva el corte y contexto del informe para consulta histórica. El formato de descarga usado técnicamente en esta etapa no fija el formato institucional definitivo.” | Separa capacidad de trazabilidad ya disponible de una decisión de presentación todavía pendiente. | **Media** | No |
| **RN-040 / RF-129** | KPI cobertura | Definición operativa provisional, pendiente de ratificación con Alina. | Código de reportería implementa exactamente ese N/D, pero la propia especificación sigue calificándolo de provisional. | **Correctamente documentado.** | No cambiar su estatus a “confirmado” por el hecho de estar implementado. | Mantener “definición operativa provisional pendiente de ratificación”. | El código no sustituye validación funcional. | **Alta — protección** | Sí para cerrar el pendiente |

---

## F. Integridad, auditoría y trazabilidad

| Identificador / sección | Página / apartado | Documentado actualmente | Evidencia del repositorio | Hallazgo / tipo | Cambio recomendado | Redacción propuesta | Justificación | Prioridad | ¿Confirmación? |
|---|---|---|---|---|---|---|---|---|---|
| **RNF-003 Auditoría** | RNF | Exige registrar **accesos y cambios relevantes**, usuario, rol, fecha/hora, acción y entidad, además de cambios sensibles. | Se observaron eventos de auditoría para mutaciones importantes —referencias, cierres, detecciones, etc.—, pero en las rutas de consulta inspeccionadas no encontré evidencia equivalente de un registro sistemático de **todos los accesos de lectura relevantes**. | **Posible implementación parcial del RNF.** | No reducir RNF-003. Crear/actualizar una matriz técnica “evento requerido → evento auditado” y marcar lectura sensible como gap hasta probar cobertura. | “Estado de implementación: auditoría de mutaciones principales implementada; cobertura integral de accesos de lectura relevantes requiere verificación/completitud.” | RNF-003 es más amplio que registrar únicamente writes. | **Alta** | No para reconocer el gap |
| **RNF-007, unicidad e idempotencia** | Integridad | Ya cubre transacciones críticas y concurrencia. | Índices únicos, transacciones, `claveOperacion`, unicidad de caso activo, conciliación de posibles referencias, `111_informe_unicidad_ambito.sql`. | **La arquitectura contiene garantías adicionales que no deben convertirse automáticamente en nuevos requisitos funcionales.** | Mantener RNF-007; documentar idempotencia y claves de operación en arquitectura/contratos técnicos, no como nuevas reglas institucionales salvo necesidad. | Sin modificación funcional requerida. | Respeta la frontera entre “qué debe pasar” y “cómo se garantiza técnicamente”. | **Baja** | No |
| **Estado de implementación / fuentes** | §18–20 y documentación técnica | Confluence no distingue exhaustivamente decisiones publicadas, evidencia de base local y documentos históricos de entrega. | `AUDITORIA_FIDELIDAD_VISTAS.md` dice explícitamente qué se aplicó en una **base local**; `ENTREGA_PRACTICA_ESTADO.md` es una fotografía del 16/11 y por ello quedó anterior a cambios del 18/20; `sources-and-validation.md` conserva pendientes que ya chocan con código posterior. | **Documentación de estado envejecida / riesgo de falsas conclusiones.** | Añadir una convención de estado: `FUNCIONAL CONFIRMADO`, `IMPLEMENTADO EN MAIN`, `VALIDADO SOLO LOCALMENTE`, `PENDIENTE/NEEDS_VALIDATION`, `HISTÓRICO`. | “La existencia de código, scripts o evidencia de ejecución local no equivale por sí sola a decisión funcional aprobada ni a despliegue productivo.” | Esta convención simplificaría futuras auditorías y evitaría repetir el problema actual. | **Alta** | No |

---

# 3. Conclusión del diagnóstico

La documentación adjunta **no necesita una reescritura general**. La mayoría del modelo funcional de v0.7 sigue siendo válida. Los cambios que sí deben propagarse son relativamente localizados, pero algunos atraviesan muchas trazas.

El cambio más claro y seguro es el **consecutivo manual de referencia**, confirmado el 5 de noviembre y ya implementado de extremo a extremo. El segundo bloque firme son las decisiones del 18 de noviembre sobre presentación de Reportería, grupos de edad, coordinaciones y otros refinamientos.

La única decisión que **no recomendaría pasar directamente a Confluence sin revisión funcional** es la ampliación de Reportería a Establecimiento del 20 de noviembre. Está demasiado implementada como para considerarla un accidente —cambió capacidades, rutas, servicio, interfaz, pruebas, especificación y CU—, pero todavía contradice las fuentes de autorización/pending anteriores. Por seguridad, debe cerrarse expresamente la pregunta “¿Establecimiento tiene Reportería limitada y puede generar informe?” antes de convertirla en verdad institucional consolidada.

También debe mantenerse con absoluta claridad que **Traslado = cierre del caso de origen**. La documentación actual ya está correcta: HU-029, RF-062/RF-063 y CU-21 se conservan únicamente por trazabilidad histórica y no deben reactivarse.

---

# Plan de actualización para Codex

La actualización debería ejecutarse sobre la página de Confluence **“SIA-CENCINAI — Historias de Usuario, Requerimientos y Casos de Uso”** exportada en el `.md`. No recomiendo crear identificadores nuevos para sustituir los existentes. Cuando una decisión cambió un requisito, se modifica conservando HU/RF/RN/RNF/CU y se registra la actualización en el historial.

| Orden | Página / apartados a modificar | Instrucción exacta para Codex |
|---:|---|---|
| **1** | Encabezado, §2 Cambios de alcance, §19 Fuentes, §20 Registro de cambios | Crear una nueva revisión documental posterior a v0.7 —sin borrar el historial de v0.7— e identificar expresamente decisiones del **05/11, 18/11 y 20/11/2026**. No atribuir a Alina decisiones que el repositorio no identifique expresamente como validadas por ella. |
| **2** | HU-013 CA-25/26, HU-014; RF-037, RF-114, RF-115; RN-030; CU-04/CU-05/CU-06; modelo conceptual | Sustituir toda interpretación de “asignar/generar” consecutivo por **digitación manual completa + validación de formato/unicidad + no correlatividad**. Mantener el mismo identificador RF-114. Registrar como fuente la aclaración confirmada 05/11/2026. |
| **3** | §4 Actores y §5.2 Oficina Local | Añadir que ACT-02, ACT-03 y ACT-04 conservan su identidad institucional pero comparten el rol interno/capacidades `OFICINA_LOCAL`. No fusionar ni eliminar los actores. |
| **4** | §16 Integraciones; §17.4 Seguridad; §17.7 Arquitectura e integraciones | Añadir la separación entre **réplica local de solo lectura / proveedor de desarrollo** y futura autenticación/integración productiva SIDINACC. Conservar como pendientes UTIC: sesión institucional, perfil→rol, establecimientos autorizados, clave `PER_idPersona` vs `RCS_idPersona`, multirol y múltiples ámbitos. |
| **5** | HU-049, RF-127, CU-37, §17.2 | Actualizar **estado de implementación**, no el requisito institucional: sección/UI/persistencia y detección sintética local implementadas; detección institucional productiva sigue pendiente de fuente, equivalencias y UTIC. No declarar códigos sintéticos como reglas clínicas. |
| **6** | HU-014/RF-036–037 y §17.6 | Documentar `SIA-REF-PLANTILLA-1` como implementación técnica provisional de una referencia por archivo. Mantener pendientes la plantilla institucional definitiva y política de compatibilidad/versionamiento; no convertir automáticamente esta implementación en decisión funcional final. |
| **7** | HU-027; RF-059/RF-060; CU-19 | Incorporar la decisión del 18/11: coordinación con institución, modalidad cuando aplique, motivo, estado, observaciones y responsables diferenciados. Mantener la institución/catálogos sujetos a validación cuando corresponda. |
| **8** | HU-026/RF-058/CU-18 y documentación técnica correspondiente | No sobrecargar RF-058 con SHA-256 o almacenamiento. Añadir en documentación técnica que la implementación permite carga/descarga, control de duplicado binario por caso e inventario PDF. Mantener esos elementos como implementación, no requisito institucional. |
| **9** | HU-030, RF-064–065, CU-22 y §17.3 | Mantener el requisito objetivo de reporte individual. Añadir estado: metadatos/trazabilidad parcial implementados; plantilla/salida institucional completa y presentación operativa siguen pendientes. **No retirar HU-030 solo porque la pestaña actual no se use.** |
| **10** | §15, HU-038/HU-040/HU-042, RF-083–091, CU-29/CU-30/CU-31/CU-32 | Incorporar decisiones de presentación del 18/20 de noviembre: desagregación territorial, diferencia `Estado al` vs `Período`, fecha de consulta, porcentajes, “Ver datos”, grupos de edad 0–2/3–5/6–12/13–17/18+, sexo Hombre/Mujer/Todos. No cambiar RN-040 de provisional a confirmado. |
| **11 — BLOQUEADO HASTA CONFIRMACIÓN** | ACT-01, §5.1, HU-050, RF-002, RF-086, RF-128–131, RN-041, CU-38, §17.3, §18 | Resolver primero la decisión **Reportería de Establecimiento**. Si se confirma la decisión del 20/11, actualizar todas esas referencias simultáneamente: Establecimiento tendrá un catálogo reducido de **7 indicadores de referencias**, no las doce visualizaciones de casos; podrá generar informe dentro de su ámbito. Reescribir la regla de selección como mínimo 5 entre las visualizaciones autorizadas/disponibles, máximo 12. Si no se confirma, no tocar Confluence y abrir discrepancia contra la implementación. |
| **12** | RNF-003 y documentación de seguridad/auditoría | Mantener RNF-003 íntegro. Añadir una matriz técnica separada de cobertura de auditoría y marcar como pendiente cualquier acceso de lectura sensible que no tenga evidencia verificable de auditoría. No redefinir “auditoría” como solo eventos de escritura. |
| **13** | §17 Preguntas abiertas, §18 Priorización y §20 Registro de cambios | Limpiar pendientes que realmente quedaron resueltos, pero **no** cerrar: autenticación SIDINACC, permisos sensibles Regional/Nacional, rol administrador, catálogo institucional de coordinaciones, atención grupal vs educativa, formato final de informes, RN-040, catálogo/permiso de Reportería Establecimiento hasta confirmación y aspectos de plantilla Excel. |
| **14** | HU-028/HU-029, RF-061/RF-062/RF-063, CU-20/CU-21 | Ejecutar una comprobación de no regresión textual. Deben seguir diciendo que Traslado cierra origen y que continuidad automática está retirada. **No eliminar los identificadores retirados. No crear bandeja de recepción. No crear estado Pendiente de continuidad.** |
| **15** | Documento completo | Ejecutar una última búsqueda global por términos potencialmente obsoletos: `generar consecutivo`, `asignar consecutivo`, `continuidad`, `ingreso pendiente`, `recibida`, `Reportería de Establecimiento`, `cinco a doce`, `grupos de edad`, `pestaña de reportes`, `personas/clientes`. Validar que cada aparición sea histórica, vigente o pendiente de forma explícita. |
| **16** | Documento completo | Verificar trazabilidad bidireccional HU↔RF↔RN↔RNF↔CU. No renumerar ni reutilizar identificadores. Actualizar Registro de cambios indicando fuente y fecha de cada decisión. |

## Resultado esperado para Codex

Después de ejecutar ese plan, Codex debería poder dejar Confluence en un estado donde se pueda distinguir sin inferencias:

**requisito funcional vigente**, **decisión posterior confirmada**, **funcionalidad implementada**, **funcionalidad implementada solo para validación local**, **funcionalidad parcialmente implementada**, **pendiente institucional/UTIC** y **funcionalidad histórica retirada**.

Eso es especialmente importante en SIA-CENCINAI porque actualmente hay casos donde el repositorio es más reciente que Confluence, otros donde la implementación es deliberadamente más conservadora que el requisito, y otros —como algunos catálogos— donde existe evidencia de ejecución **local** que no debe confundirse con el estado garantizado del código publicado.

---

# SEGUNDA AUDITORÍA — Revisión funcional CODE-FIRST

SIA-CENCINAI — Segunda auditoría funcional CODE-FIRST
1. Alcance y criterio de revisión
Esta segunda auditoría cambia la jerarquía de evidencia respecto a la anterior. El objetivo ya no es únicamente comprobar si el software cumple la especificación, sino reconstruir la especificación funcional a partir del comportamiento efectivamente implementado.

Aplicaré los siguientes criterios:
- Las funcionalidades efectivamente implementadas se consideran decisiones funcionales aprobadas para este proyecto.
- Reportería de Establecimiento y la generación de informes en los cuatro ámbitos quedan aprobadas. Se elimina el bloqueo de confirmación identificado en la auditoría anterior.
- La autenticación institucional y la asignación productiva de roles, permisos y ámbitos dependientes de UTIC conservan su condición de pendientes.
- Una funcionalidad de demostración no se presentará como una integración institucional productiva.
- Los mecanismos internos de implementación se documentarán en el apartado técnico correspondiente, sin convertir innecesariamente sus detalles en restricciones institucionales.
- Los identificadores HU, RF, RN, RNF y CU existentes se conservarán.
Referencia del repositorio: GitHub — Modulo_SIA, commit fb112e3.

He comprobado que sigue siendo el HEAD de main, por lo que ambas auditorías pueden consolidarse sobre la misma versión publicada.

No se realizarán modificaciones en Confluence, GitHub ni las bases de datos.
2. Inventario del sistema publicado
La estructura del repositorio identifica nueve módulos de backend y doce áreas funcionales de frontend. Inicio, Casos, Expedientes y Seguimiento no necesariamente tienen un módulo independiente en el backend: utilizan servicios compartidos de otros módulos.
Módulo backend	Funcionalidades asociadas
institutional	Búsqueda contextual, perfiles, filtros territoriales
references	Creación, consulta, impresión e importación de referencias
posibles-referencias	Detección, conciliación y gestión de sugerencias
proceso-interdisciplinario	Inicio, sesiones, valoración, resolución, apertura, casos y planes
atenciones	Atenciones individuales y grupales
programacion	Actividades programadas, vencimientos y cambios de estado
ciclo-caso	Expediente operativo, cierre, documentos y coordinaciones
reporteria	Indicadores, agregaciones, exportaciones e informes analíticos
technical	Disponibilidad técnica de las conexiones y servicios

Esta separación es relevante porque una auditoría basada únicamente en los nombres de pantallas podría omitir reglas transversales que se aplican desde los servicios, repositorios o controles de autorización.
3. Nuevos hallazgos de la auditoría CODE-FIRST
Los identificadores CF-001, CF-002, etc., son identificadores de auditoría. No sustituyen ni crean requerimientos institucionales.
3.1. Inicio e indicadores operativos
Este módulo contiene más funcionalidades de las que se desprenden de una descripción general de Inicio como pantalla resumen. La implementación distingue indicadores, acciones directas, disponibilidad de datos, alertas, agenda y comparación territorial.
Hallazgo	Comportamiento implementado y diferencia	Confluence afectado	Prioridad
CF-001	Inicio de Establecimiento presenta cuatro indicadores específicos de referencias.	HU-001, RF-003, CU-01	Alta
CF-002	Inicio de Oficina Local funciona como centro de trabajo operativo, con seis indicadores y accesos contextualizados.	HU-002, RF-004, CU-01	Alta
CF-003	Existe agenda del día y acceso directo a actividades concretas.	HU-002, RF-004, RF-075–080	Media
CF-004	Inicio Regional y Nacional presentan comparación territorial y métricas propias.	HU-003, HU-004, CU-01	Alta
CF-005	Los indicadores distinguen información disponible, parcial, bloqueada y no disponible; no sustituyen ausencia de datos por cero.	HU-001–004, RNF-022	Alta
CF-006	Existen próximas acciones de seguimiento derivadas de los casos activos.	HU-002, HU-025, HU-048, RF-068	Media

CF-001 — Indicadores específicos de Establecimiento

El componente InicioEstablecimiento, en apps/web/src/funcionalidades/inicio/InicioOperativo.jsx:355-453, diferencia:
- Posibles referencias.
- Referencias enviadas.
- Referencias pendientes de revisión.
- Referencias con resultado.
Los indicadores ofrecen navegación hacia las secciones correspondientes.

Redacción propuesta:
El Inicio de Establecimiento presentará un resumen de las referencias correspondientes exclusivamente a sus establecimientos autorizados, diferenciando posibles referencias pendientes, referencias enviadas, referencias pendientes de revisión y referencias con resultado. Los indicadores permitirán acceder a las funcionalidades relacionadas cuando el usuario posea la capacidad correspondiente.

CF-002 — Inicio operativo de Oficina Local

Evidencia: InicioOperativo.jsx:456-540, servicio-proceso.js, función ObtenerResumen, y apps/web/tests/inicio.test.jsx.

La pantalla presenta posibles referencias, referencias pendientes, casos activos, próximas sesiones, actividades vencidas y atenciones registradas. Además, las acciones prioritarias aparecen de acuerdo con los conteos y las capacidades disponibles.

Redacción propuesta:
El Inicio de Oficina Local constituirá un centro de consulta y acceso operativo que presentará posibles referencias pendientes, referencias pendientes de revisión, casos activos, próximas sesiones interdisciplinarias, actividades programadas vencidas y atenciones registradas. Permitirá acceder directamente a los módulos relacionados y destacará las actividades que requieren gestión según los indicadores disponibles.

CF-003 — Agenda del día

Evidencia: servicio-proceso.js:815-864, función LeerAgendaHoy; InicioOperativo.jsx, funciones PanelAgenda y AbrirAgenda.

Redacción propuesta:
El Inicio de Oficina Local incluirá una agenda de las actividades correspondientes al día actual, limitada al ámbito autorizado, que permita identificar las actividades previstas y acceder a su funcionalidad de gestión.

CF-004 — Inicio de los ámbitos superiores

Evidencia: InicioOperativo.jsx:571-635, función InicioSuperior; servicio-proceso.js:753-813, función LeerDistribucion.

Redacción propuesta:
Los niveles Regional y Nacional dispondrán de un Inicio orientado a consulta y seguimiento agregado, con indicadores de casos activos, referencias pendientes, referencias registradas, atenciones registradas y actividades vencidas, complementados con comparaciones territoriales dentro de su ámbito autorizado. La consulta de estos indicadores no concede capacidades de gestión operativa sobre los casos o actividades.

CF-005 — Disponibilidad y significado de los indicadores

Evidencia: InicioOperativo.jsx:34-60,210-219; servicio-proceso.js:636-658, LeerIndicadorAtenciones.

El código permite presentar, por ejemplo, un conteo parcial de atenciones individuales cuando la información de asistencia grupal no está disponible.

Redacción propuesta:
Los indicadores deberán distinguir un conteo válido de cero de la ausencia, indisponibilidad o disponibilidad parcial de información. Cuando un indicador solo pueda calcularse utilizando una parte de sus fuentes, se identificará expresamente su alcance, sin presentar el resultado como un conteo completo.

CF-006 — Próximas acciones de seguimiento

Evidencia: servicio-proceso.js:660-684, LeerProximasAcciones; InicioOperativo.jsx:542-568, Seguimientos; repositorio-programacion.js:318-345.

Redacción propuesta:
El Inicio de Oficina Local podrá presentar próximas acciones de seguimiento asociadas a casos activos de su ámbito y permitir la navegación directa al expediente correspondiente. Estas acciones derivan de los registros efectivos de atención y no equivalen necesariamente a actividades formalmente incorporadas al módulo de Programación.

3.2. Referencias: borradores, validaciones y recuperación de captura
Aquí aparece una funcionalidad importante que merece una definición propia en Confluence: la gestión de borradores personales de referencias, que es diferente de la bandeja de referencias enviadas.
Hallazgo	Comportamiento implementado y diferencia	Confluence afectado	Prioridad
CF-007	Guardado, recuperación y eliminación de borradores privados del autor.	RF-098, HU-013, CU-04	Alta
CF-008	El borrador no tiene estado de referencia ni comprobante de envío.	RF-030, RF-098, RN-028, RN-029	Alta
CF-009	Validación de la referencia en servidor antes del envío definitivo, diferenciada de la persistencia.	HU-013, RF-021–030, CU-04	Alta
CF-010	El cliente no puede establecer el estado, responsable o comprobante de una referencia enviada.	RF-027, RF-030, RN-029	Alta
CF-011	La búsqueda por nombre excesivamente amplia exige precisar el criterio.	RF-117, RNF-013, RNF-014	Media

CF-007 — Ciclo de vida de borradores

Evidencia directa:

apps/api/src/modules/references/reference-service.js:825-950

Funciones:
- ContenidoBorrador
- GuardarBorrador
- ListarBorradores
- EliminarBorrador
El servicio identifica al autor desde la sesión, permite recuperar sus borradores y evita que una persona elimine borradores de otra.

La recuperabilidad de capturas extensas ya existe como necesidad funcional general. Sin embargo, el código ha definido un comportamiento mucho más específico.

Redacción propuesta para ampliar RF-098:
El sistema permitirá al usuario autorizado guardar referencias en elaboración como borradores personales, recuperarlas posteriormente, continuar su captura y eliminarlas antes del envío. Los borradores serán accesibles únicamente para su autor en la implementación vigente. No formarán parte de las referencias enviadas ni estarán disponibles para revisión interdisciplinaria hasta su confirmación definitiva.

CF-008 — Separación entre borrador y referencia

El resultado de GuardarBorrador contiene expresamente submitted: false, status: null y sentAt: null.

Redacción propuesta:
Guardar un borrador no constituye el envío de una referencia. El borrador no adquiere el estado Pendiente de revisión, no genera comprobante de entrega digital ni se contabiliza como referencia enviada. Al confirmar posteriormente el envío deberán aplicarse las mismas validaciones y restricciones de una referencia registrada directamente.

CF-009 — Validación previa y confirmación definitiva

Evidencia: reference-service.js, funciones PrepararReferencia, PresentarRevision, ValidarReferencia y EnviarReferencia.

Redacción propuesta:
La revisión previa de una referencia comprenderá la comprobación de la persona seleccionada, su ámbito institucional, los catálogos vigentes, el consecutivo, los datos obligatorios y las restricciones funcionales aplicables. Esta revisión no constituye el envío. Al confirmar el registro definitivo, el sistema volverá a verificar las condiciones necesarias para impedir operaciones incompatibles con el estado vigente de la información.

CF-010 — Campos controlados exclusivamente por el sistema

Evidencia: reference-validation.js:220-246, reference-service.js:165-185,825-840.

Redacción propuesta:
El estado de la referencia, el responsable de su registro y el comprobante de envío serán determinados por el sistema. Estos valores no podrán sustituirse mediante la captura manual, la carga de una plantilla o la recuperación de un borrador.

CF-011 — Búsquedas excesivamente amplias

Evidencia: reference-service.js:546-567, función IdentificadoresPorNombre; servicio-proceso.js:600-613.

Redacción propuesta:
Cuando el criterio de búsqueda por nombre produzca un conjunto de coincidencias demasiado amplio para su resolución eficiente y segura, el sistema solicitará precisar la búsqueda. No realizará una carga indiscriminada del universo institucional de personas.


3.3. Sesiones interdisciplinarias, valoraciones y planes
La revisión del servicio demuestra que sesión, situación analizada, valoración, resolución y apertura constituyen operaciones diferenciadas. No son simplemente pasos visuales de un mismo formulario.
Hallazgo	Comportamiento implementado y diferencia	Confluence afectado	Prioridad
CF-012	La hora de finalización de una sesión debe ser posterior a la de inicio.	HU-019, RF-038–040, CU-07	Media
CF-013	Una situación de sesión corresponde a una referencia o un caso activo, de forma excluyente.	HU-019, HU-020, CU-07/CU-08	Alta
CF-014	Se valida la pertenencia de categorías y factores al instrumento vigente.	RF-042, RF-120, RN-008	Alta
CF-015	La valoración confirmada no se edita libremente y conserva la versión de instrumento y matriz utilizada.	RF-041–044, RNF-005/019	Alta
CF-016	Registrar una decisión positiva no abre automáticamente un caso.	RF-045–048, CU-09/CU-10	Alta
CF-017	La revaloración puede incorporar una actualización del abordaje; la valoración inicial no permite hacerlo por esa misma operación.	RF-047, RF-118, HU-022/HU-025	Alta
CF-018	El abordaje exige propósitos, estrategias, disciplinas y frecuencia válidos.	HU-022, RF-047	Alta

CF-012 — Validación temporal de sesiones

Evidencia: apps/api/src/modules/proceso-interdisciplinario/validacion-proceso.js:156-169, función LeerSesion.

Redacción propuesta:
La sesión interdisciplinaria deberá registrar una fecha y un intervalo horario válido. La hora de finalización deberá ser posterior a la hora de inicio; el sistema impedirá confirmar sesiones con intervalos inconsistentes.

CF-013 — Situaciones interdisciplinarias diferenciadas

Evidencia: validacion-proceso.js:172-181, servicio-proceso.js:1239-1263.

Redacción propuesta:
Cada situación analizada dentro de una sesión interdisciplinaria deberá asociarse exclusivamente a una referencia pendiente de revisión o a un caso A.I. activo. En el primer supuesto se analizará la necesidad de ingreso; en el segundo se realizará seguimiento o revaloración. Una situación no podrá representar simultáneamente ambos flujos.

CF-014 — Integridad del instrumento de valoración

Evidencia: servicio-proceso.js:455-499, función ValidarCategorias; validacion-proceso.js:194-235.

Además de la regla existente de Ninguno excluyente, se comprueba:
- Pertenencia de la categoría al instrumento vigente.
- Pertenencia de cada factor a su categoría.
- Ausencia de factores repetidos.
- Respuesta de todas las categorías obligatorias.
- Especificación de factores abiertos.
Redacción propuesta:
La valoración situacional utilizará exclusivamente las categorías y factores pertenecientes a la versión vigente del instrumento. Todas las categorías requeridas deberán responderse explícitamente. No se admitirán factores duplicados, factores de otras categorías ni factores abiertos sin su especificación correspondiente. La respuesta Ninguno será mutuamente excluyente con la selección de factores de la misma categoría.

CF-015 — Conservación de valoraciones confirmadas

Evidencia: servicio-proceso.js:1265-1324, función RegistrarValoracion.

El registro conserva número de valoración, versión del instrumento, versión de matriz, riesgo, protección, prioridad, responsable, fecha y categorías. La respuesta de la operación indica editable: false.

Redacción propuesta:
Cada valoración confirmada constituirá un registro histórico individual no editable mediante el flujo ordinario. Se conservarán los factores y especificaciones registrados, niveles profesionales de riesgo y protección, prioridad calculada, fecha, responsable y versiones del instrumento y matriz aplicados. Una nueva valoración se registrará como un evento posterior, sin sobrescribir las anteriores.

CF-016 — Resolución positiva y apertura independientes

Evidencia: servicio-proceso.js:1326-1390, funciones RegistrarResolucion y AbrirCaso.

La resolución devuelve casoAbierto: false, incluso cuando determina que la persona requiere A.I. La apertura posterior exige comprobar esa decisión profesional y completar el abordaje.
Flujo funcional reconstruido desde el servicio
Redacción propuesta:
La resolución profesional de que una persona requiere Atención Interdisciplinaria no constituirá por sí sola la apertura del caso. La apertura será una operación posterior y explícita que exigirá una resolución positiva, un abordaje inicial válido y la comprobación de las restricciones de unicidad de caso activo. La resolución negativa requerirá justificación y no permitirá la apertura del caso mediante esa referencia.

CF-017 — Actualización del abordaje durante la revaloración

Evidencia: servicio-proceso.js:1293-1323.

El servicio admite un abordaje asociado a una revaloración cuando existe un caso activo. Rechaza este mismo campo cuando todavía se está valorando una referencia sin caso abierto.

Redacción propuesta:
Durante la revaloración de un caso activo, el equipo interdisciplinario podrá conservar el abordaje vigente o registrar una actualización del mismo. La nueva valoración y, cuando corresponda, la actualización del plan quedarán asociadas al historial del caso. En una valoración inicial de referencia, el abordaje se definirá mediante el flujo independiente de apertura.

CF-018 — Completitud del abordaje

Evidencia: validacion-proceso.js:265-303, función LeerContenidoAbordaje; servicio-proceso.js:866-895, PrepararAbordaje.

Redacción propuesta:
La confirmación de un abordaje inicial o su actualización requerirá al menos un propósito con contenido, estrategias de intervención, disciplinas participantes y una frecuencia seleccionada del catálogo vigente. No se admitirán identificadores de opciones inexistentes o no vigentes.


3.4. Atenciones individuales y grupales
En esta área encontré una diferencia funcional importante respecto al diseño original: la atención grupal actual exige participantes vinculados a casos activos, mientras RF-074 contemplaba condicionalmente participantes sin caso activo.
Hallazgo	Comportamiento implementado y diferencia	Confluence afectado	Prioridad
CF-019	El responsable de la atención individual se obtiene de la sesión.	RF-068, RNF-006, HU-036	Media
CF-020	Una fecha de próxima acción exige describir la acción.	RF-068, HU-036	Media
CF-021	La estrategia Otra requiere especificación; las estrategias cerradas no admiten ese campo.	RF-068, HU-036	Media
CF-022	Los participantes de una grupal se identifican mediante casos activos autorizados.	RF-071–074, HU-037	Alta
CF-023	Cada participante debe tener una asistencia explícita: sí o no.	RF-072, HU-037	Alta
CF-024	Existen límites de captura y validaciones concretas de contenido.	RF-068, RF-070–072, RNF-021	Media

CF-019 — Responsable de una atención individual

Evidencia: apps/api/src/modules/atenciones/servicio-atenciones.js, funciones ExigirResponsable y RegistrarIndividual; validacion-atenciones.js:96-127.

Redacción propuesta:
El profesional responsable de la atención individual será obtenido automáticamente de la identidad autorizada de la sesión. La fecha real de la atención se registrará de forma independiente de la fecha de incorporación del registro al sistema.

El origen productivo de esa identidad permanece sujeto a UTIC, pero la regla funcional de responsabilidad automática queda aprobada.

CF-020 — Dependencia entre próxima acción y fecha

Evidencia: validacion-atenciones.js:104-127.

Redacción propuesta:
La atención individual permitirá registrar opcionalmente una próxima acción de seguimiento y su fecha prevista. Cuando se indique una fecha de próxima acción será obligatorio describir la acción correspondiente. Se permitirá registrar una próxima acción sin fijar todavía su fecha.

CF-021 — Especificación de estrategias abiertas

Evidencia: servicio-atenciones.js:148-155, función ExigirTextoEstrategia.

Redacción propuesta:
Las estrategias de atención que requieran especificación deberán acompañarse de una descripción textual obligatoria. Las estrategias estructuradas que no admitan especificación no permitirán incorporar un valor correspondiente a Otra estrategia.

CF-022 — Participación grupal restringida a casos activos

Evidencia: validacion-atenciones.js:131-179; servicio-atenciones.js:256-309, RegistrarGrupal; repositorio-atenciones.js:181-245; componente SelectorCasoActivo.jsx.

Confluence contempla en RF-074 la posibilidad de registrar participantes sin caso activo bajo determinadas condiciones. La implementación actual no ofrece ese comportamiento: exige un identificador de caso por participante y verifica su estado activo.

Redacción propuesta para RF-071:
Los participantes de una atención grupal A.I. deberán seleccionarse entre personas que posean un caso A.I. activo dentro del ámbito autorizado de la Oficina Local. El sistema impedirá incorporar casos ajenos al ámbito, casos cerrados o participantes duplicados.

Redacción propuesta para RF-074:
RETIRADO DEL ALCANCE OPERATIVO VIGENTE. La implementación actual de atención grupal A.I. requiere que cada participante esté asociado a un caso activo autorizado. La eventual participación de personas sin caso activo en actividades educativas o comunitarias se conserva únicamente como posibilidad de evolución futura. Se mantiene este identificador para trazabilidad histórica.

No eliminar RF-074 ni reutilizar su identificador.

CF-023 — Asistencia explícita

Evidencia: validacion-atenciones.js:131-145, función LeerParticipante.

Redacción propuesta:
Para cada participante de una atención grupal deberá registrarse expresamente si asistió o no asistió. El sistema no interpretará automáticamente la inclusión de una persona en la actividad como asistencia efectiva. Los indicadores de personas atendidas considerarán únicamente la asistencia registrada afirmativamente.

CF-024 — Restricciones actuales de captura

Las validaciones publicadas establecen los siguientes límites:
Elemento	Restricción actual
Participantes por atención grupal	1–40
Profesionales adicionales	Hasta 6
Disciplinas seleccionadas	1–12
Acciones realizadas	Hasta 2.000 caracteres
Recomendaciones	Hasta 2.000 caracteres
Próxima acción	Hasta 500 caracteres
Especificación de estrategia	Hasta 300 caracteres
Tema grupal	Hasta 500 caracteres
Lugar	Hasta 200 caracteres

Evidencia: validacion-atenciones.js:11-23,104-179.

Redacción propuesta:
Los formularios de atención aplicarán validaciones de obligatoriedad, longitud y cantidad de elementos antes de confirmar los registros. Las restricciones concretas de la implementación vigente se mantendrán documentadas en el anexo de validaciones de captura.

Recomiendo que los valores numéricos anteriores se incorporen en una tabla técnica de validaciones, en lugar de repetirlos en todos los RF y CU.
3.5. Programación: estados, fechas, restricciones y trazabilidad
El código define una máquina de estados más restrictiva que la descrita inicialmente en Confluence.
Hallazgo	Comportamiento implementado y diferencia	Confluence afectado	Prioridad
CF-025	No se permite crear actividades con fecha anterior al día actual.	RF-075, HU-044, CU-26	Alta
CF-026	Solo las actividades en estado Programada pueden resolverse.	RF-076–078, CU-26	Alta
CF-027	Reprogramar exige una fecha diferente y no anterior al día actual.	RF-077, HU-044	Alta
CF-028	Cancelar conserva la fecha; marcar Realizada no admite motivo ni nueva fecha.	RF-076, RF-078	Media
CF-029	Se conserva un historial estructurado de cambios de estado y fechas.	RNF-003, RNF-005, RF-076–078	Media
CF-030	Los reintentos de una misma operación no deben duplicar la actividad.	RNF-007	Media
CF-031	Regional y Nacional tienen indicadores de programación, pero el acceso al módulo de gestión/consulta de programación está restringido en el servicio actual.	RF-081, RF-082, HU-045, HU-046	Alta

El documento original establece la creación de actividades y sus cambios a Realizada, Reprogramada o Cancelada, pero no recoge todas las condiciones de transición implementadas. 
Historias de Usuario y Requerimientos_reciente.md

CF-025 — Fecha de actividades nuevas

Evidencia: apps/api/src/modules/programacion/validacion-programacion.js, función LeerActividad.

Redacción propuesta:
Las actividades programadas nuevas deberán tener una fecha igual o posterior al día actual, calculado según el calendario local de Costa Rica. El sistema impedirá registrar como nueva programación una actividad cuya fecha prevista ya haya transcurrido.

CF-026 — Transiciones permitidas

Evidencia: repositorio-programacion.js:422-490, función Resolver.
Transiciones implementadas en el repositorio SQL
Redacción propuesta:
Una actividad nueva iniciará en estado Programada. Únicamente las actividades que permanezcan en dicho estado podrán resolverse como Realizada, Reprogramada o Cancelada. La implementación vigente no contempla nuevas transiciones sobre una actividad previamente resuelta.

Observación importante: el código no permite volver a resolver una actividad que ya quedó Reprogramada. Por tanto, no se debe documentar que una misma actividad puede reprogramarse sucesivamente o marcarse realizada después de haber pasado a Reprogramada. Tampoco he comprobado una creación automática de una actividad sustituta.

Esta limitación debe quedar visible, aunque posteriormente se decida mejorar el comportamiento.

CF-027 — Nueva fecha de reprogramación

Evidencia: servicio-programacion.js:316-332; repositorio-programacion.js, función Resolver.

Redacción propuesta:
La reprogramación exigirá una nueva fecha distinta de la fecha vigente, igual o posterior al día actual, y un motivo obligatorio. No será posible confirmar una reprogramación sin modificar efectivamente la fecha.

CF-028 — Datos requeridos según resolución

Evidencia: validacion-programacion.js:142-168, función LeerResolucion.
Resolución	Motivo	Nueva fecha
Realizada	No se admite	No se admite
Reprogramada	Obligatorio	Obligatoria
Cancelada	Obligatorio	No se admite

Redacción propuesta:
Los datos requeridos dependerán de la resolución seleccionada. Marcar una actividad como Realizada conservará su fecha vigente y no solicitará motivo. Cancelarla exigirá motivo y conservará su fecha. Reprogramarla exigirá tanto motivo como nueva fecha.

CF-029 — Historial de programación

Evidencia: repositorio-programacion.js:348-490; operaciones sobre dbo.prog_actividad, dbo.prog_cambio y dbo.prog_persona.

Redacción propuesta:
Cada actividad conservará la fecha prevista originalmente, su fecha vigente y el historial de cambios registrados, incluyendo estado anterior y nuevo, fechas anterior y nueva, motivo cuando corresponda, usuario responsable y momento del cambio. La consulta del estado vigente no sustituirá ni eliminará el historial.

CF-030 — Prevención de duplicados ante reintentos

Evidencia: repositorio-programacion.js, funciones BuscarClave, Crear y Resolver.

Redacción propuesta para RNF-007:
Los reintentos de una misma operación de creación o resolución de programación deberán preservar la consistencia del registro previamente confirmado, evitando duplicar actividades o cambios de estado.

El mecanismo concreto de claves de operación pertenece a la arquitectura técnica.

CF-031 — Programación Regional y Nacional

Evidencia: servicio-proceso.js:969-972 y servicio-programacion.js, función ExigirOficina.

Confluence contempla consultas directas de programación para ambos niveles, mientras el contexto de capacidades de la aplicación restringe la consulta y gestión de programación a Oficina Local.

Debe diferenciarse consultar indicadores agregados de programación en Inicio o Reportería de acceder al módulo operativo de Programación.

Redacción propuesta:
La gestión y consulta operativa del módulo de Programación está disponible para Oficina Local. Regional y Nacional consultan los indicadores de programación autorizados mediante sus funcionalidades de Inicio y Reportería. La consulta directa del listado operativo desde los niveles superiores no forma parte de la implementación disponible actualmente.

RF-081 y RF-082 deben conservar sus identificadores y pasar a estado no disponible en la implementación vigente, sin inventar pantallas ni capacidades de consulta que no existan.

3.6. Casos, expedientes y seguimiento
Hallazgo	Comportamiento implementado y diferencia	Confluence afectado	Prioridad
CF-032	La búsqueda de casos admite identificación o nombre, pero no ambos criterios simultáneamente.	RF-049–053	Media
CF-033	Existe un límite técnico de exportación de 2.000 casos.	RF-054, RNF-017	Media
CF-034	La implementación de exportación incluye protección frente a fórmulas introducidas en CSV.	RNF-017, RNF-004	Media
CF-035	La consulta de seguimiento admite un año o intervalo explícito de hasta un año.	HU-048, RF-125, CU-36	Alta
CF-036	El expediente distingue secciones bloqueadas de secciones sin registros.	RF-055, RNF-022	Alta

CF-032 — Criterios de búsqueda de casos

Evidencia: apps/api/src/modules/proceso-interdisciplinario/servicio-proceso.js:1392-1435, función ListarCasos.

Redacción propuesta:
La búsqueda textual de casos se realizará por identificación o nombre, utilizando un único criterio textual a la vez. Dicho criterio podrá combinarse con los filtros territoriales, de estado y prioridad autorizados.

CF-033 — Exportación acotada

Evidencia: servicio-proceso.js:35-37,1436-1498, función ExportarCasos.

El requerimiento RF-054 contempla exportar el listado autorizado, pero no define un límite de registros. 
Historias de Usuario y Requerimientos_reciente.md

Redacción propuesta:
La exportación de casos conservará los filtros y el ámbito autorizado. Cuando el resultado exceda el límite operativo de exportación, el sistema solicitará reducir el conjunto mediante filtros antes de generar el archivo, evitando entregar una exportación silenciosamente incompleta.

Registrar en las restricciones técnicas el límite vigente de 2.000 registros.

CF-034 — Seguridad del contenido exportado

Evidencia: servicio-proceso.js:523-530, función CeldaCsv.

El código protege valores que podrían interpretarse como fórmulas al abrir una exportación en una hoja de cálculo.

Redacción propuesta para RNF-017:
Las exportaciones deberán preservar la información autorizada y aplicar mecanismos que impidan que los valores textuales registrados por los usuarios se ejecuten como fórmulas al abrir los archivos en herramientas de hojas de cálculo.

CF-035 — Período de seguimiento

Evidencia: validacion-proceso.js:316-374, función LeerPeriodoSeguimiento; servicio-proceso.js:1922-1950, función ListarSinAtencion.

Redacción propuesta:
La consulta de casos activos sin atención permitirá seleccionar un año calendario o un intervalo explícito mediante fecha inicial y final. Ambos mecanismos serán mutuamente excluyentes. Los intervalos deberán presentar un orden cronológico válido y no superar un año.

CF-036 — Disponibilidad parcial del expediente

Evidencia: servicio-proceso.js, funciones LeerOpcional, PresentarDocumentos, PresentarConteo y ObtenerCaso.

Redacción propuesta:
La consulta del expediente distinguirá entre información consultada sin registros, información disponible con registros e información que no pudo consultarse por restricciones de acceso o disponibilidad. Una sección bloqueada o no disponible no deberá presentarse como si se hubiera comprobado que está vacía.


3.7. Personas y consulta institucional
Hallazgo	Comportamiento implementado y diferencia	Confluence afectado	Prioridad
CF-037	La búsqueda contextual exige al menos dos caracteres.	RF-008–010, RNF-013	Media
CF-038	Una ubicación institucional ambigua bloquea la consulta en lugar de elegir arbitrariamente un establecimiento.	RF-001, RF-112, RNF-021	Alta
CF-039	Una persona no disponible en el ámbito no revela si existe fuera de él.	RNF-001, RNF-004	Alta

CF-037 — Criterio mínimo de búsqueda

Evidencia: apps/api/src/modules/institutional/request-validation.js:46-99, función LeerConsultaBusqueda.

Redacción propuesta:
La búsqueda contextual de personas requerirá un criterio de identificación o nombre válido, con una longitud mínima de dos caracteres. Los resultados se entregarán mediante paginación y límites de consulta, sin transferir indiscriminadamente los registros de la fuente institucional.

CF-038 — Ubicación institucional no resoluble

Evidencia: person-query-service.js:126-165, función ObtenerPersona.

Redacción propuesta:
Cuando la fuente institucional no permita determinar inequívocamente la ubicación vigente de una persona, el sistema impedirá continuar con operaciones que dependan de esa asociación territorial e informará que la ubicación requiere resolución. No seleccionará arbitrariamente un establecimiento ni ampliará el ámbito autorizado para resolver la ambigüedad.

La determinación definitiva de la fila institucional vigente sigue siendo parte del contrato pendiente de UTIC.

CF-039 — Protección frente a consultas fuera del ámbito

Evidencia: person-query-service.js:142-145.

Redacción propuesta:
Las consultas de personas no disponibles dentro del ámbito autorizado deberán responder sin divulgar información personal ni confirmar innecesariamente la existencia o ubicación de registros pertenecientes a otros ámbitos.


3.8. Posibles referencias
Además del hallazgo de la primera auditoría sobre la existencia de detección sintética, el módulo implementa comportamientos adicionales que deben documentarse.
Hallazgo	Comportamiento implementado y diferencia	Confluence afectado	Prioridad
CF-040	La detección tiene una ejecución explícita y evita ejecuciones simultáneas.	RF-127, HU-049, CU-37	Media
CF-041	Se conserva información de la última ejecución de detección.	RF-127, RNF-003	Media
CF-042	La detección puede configurarse automáticamente para el entorno local, sin activarse necesariamente al iniciar el sistema.	RF-127, §16, §17.2	Media
CF-043	Una sugerencia gestionada conserva la asociación con la referencia creada y no equivale a una referencia enviada desde su detección.	RF-127, RN-002, HU-049	Alta

CF-040 — Ejecución controlada

Evidencia: apps/api/src/modules/posibles-referencias/servicio-posibles.js:188-283, funciones DetectarEnAmbito y Detectar.

Redacción propuesta:
La detección de posibles referencias podrá ejecutarse de forma controlada dentro del ámbito autorizado. El sistema impedirá ejecuciones concurrentes incompatibles del proceso de detección y mantendrá las reglas de conciliación necesarias para evitar sugerencias duplicadas.

CF-041 — Trazabilidad de detección

Evidencia: servicio-posibles.js:415-448, funciones Ejecutar, Ultima y ContarPendientes; documentación complementaria POSIBLES_REFERENCIAS.md.

Redacción propuesta:
El sistema conservará información sobre las ejecuciones de detección de posibles referencias y permitirá conocer el resultado o disponibilidad de la última ejecución, sin exponer innecesariamente identificadores personales en los registros técnicos del proceso.

CF-042 — Detección automática configurable

Evidencia: servicio-posibles.js, función ProgramarDeteccion; configuracion-nutricion.js; documentación complementaria POSIBLES_REFERENCIAS.md.

Redacción propuesta:
La implementación de desarrollo contempla ejecución manual y ejecución automática configurable de la detección sintética. Esta capacidad no implica que exista una integración automática productiva con vigilancia, nutrición, EDIN II o EVADE. Las fuentes, equivalencias clínicas y condiciones de operación institucional deberán corresponder a los contratos autorizados.

No se debe establecer la periodicidad técnica local de 24 horas como obligación institucional.

CF-043 — Gestión de sugerencias

Evidencia: reference-service.js, EnviarReferencia; servicio-posibles.js, Considerar; conciliacion-posible.js.

Redacción propuesta:
Una posible referencia constituye una sugerencia pendiente de gestión, no una referencia enviada ni un caso A.I. El usuario autorizado podrá utilizarla para iniciar el formulario de referencia y revisar sus datos. Únicamente al confirmar satisfactoriamente la nueva referencia se resolverá la sugerencia y se conservará su asociación con el registro creado.


3.9. Documentos, coordinaciones y ciclo de caso
Los hallazgos anteriores sobre modalidades de coordinación, almacenamiento de documentos y traslado se mantienen. Los siguientes amplían sus reglas concretas.
Hallazgo	Comportamiento implementado y diferencia	Confluence afectado	Prioridad
CF-044	Solo se adjuntan documentos a casos activos autorizados.	RF-058, HU-026, CU-18	Alta
CF-045	Se rechazan documentos binariamente idénticos dentro del mismo caso.	RF-058, RNF-021	Media
CF-046	El PDF del expediente incorpora un inventario documental, no los archivos adjuntos.	RF-055, RF-058, HU-025	Alta
CF-047	Determinados estados de coordinación solo son válidos para intercambios documentales formales.	RF-059, HU-027, CU-19	Alta
CF-048	El reporte individual conservado, la exportación del expediente y el informe analítico son tres operaciones distintas.	HU-030, RF-064–065, HU-050	Alta

CF-044 — Documentos y estado del caso

Evidencia: apps/api/src/modules/ciclo-caso/servicio-ciclo.js:636-704, funciones RegistrarDocumento y DescargarDocumento.

Redacción propuesta:
Oficina Local podrá incorporar documentos únicamente a casos activos de su ámbito autorizado. Los documentos previamente incorporados conservarán su asociación histórica y podrán consultarse o descargarse según las capacidades autorizadas.

CF-045 — Duplicidad documental

Evidencia: almacen-documentos.js:13-78; migración 110_catalogos_y_expediente_operativo.sql:131-135.

Redacción propuesta:
El sistema impedirá asociar nuevamente al mismo caso un documento cuyo contenido sea idéntico al de un archivo previamente registrado. La comprobación se realizará sobre el contenido del archivo, independientemente de su nombre.

La técnica SHA-256 y el índice único deben explicarse en arquitectura. Los formatos actualmente admitidos —PDF, PNG, JPG/JPEG, DOC y DOCX— pueden registrarse en el anexo de validaciones.

CF-046 — Exportación del expediente

Evidencia: servicio-ciclo.js:710-735, generación del PDF e inventario documental.

Redacción propuesta:
Oficina Local podrá exportar el expediente autorizado de un caso mediante un documento PDF que organice la información registrada y presente un inventario de sus documentos asociados. La exportación del expediente no incrustará ni fusionará los archivos adjuntos originales; estos permanecerán disponibles mediante sus operaciones autorizadas de consulta y descarga.

CF-047 — Coherencia entre modalidad y estado de coordinación

Evidencia: servicio-ciclo.js:480-548, función RegistrarCoordinacion, particularmente la comprobación del ámbito INTERCAMBIO_FORMAL.

Redacción propuesta:
Las coordinaciones interinstitucionales deberán registrar una modalidad y un estado compatibles con sus respectivos catálogos vigentes. Los estados reservados al intercambio documental formal no podrán utilizarse para modalidades que no correspondan a dicho tipo de coordinación.

CF-048 — Diferenciación de productos documentales

Evidencia: servicio-ciclo.js, RegistrarReporte, exportación de expediente; reporteria/servicio-reporteria.js, GenerarInforme.
Producto	Finalidad	Estado de implementación
Reporte individual de caso	Registrar una salida relacionada con un caso específico	Conservación de metadatos y vista provisional; pestaña operativa no utilizada
Exportación de expediente	Obtener una representación documental del expediente	Generación de PDF con inventario
Informe analítico	Interpretar indicadores mediante análisis humano	Generación de informe por los cuatro ámbitos
Consolidación tabular	Exportar cifras y resultados de un corte	Operación independiente de los informes

Redacción propuesta:
SIA-CENCINAI diferenciará las salidas documentales de expediente, reporte individual de caso, consolidación tabular e informe analítico. Cada una tendrá finalidad, contenido, condiciones de acceso y trazabilidad propios. Ninguna generación documental implicará por sí misma el cierre de un caso.

En HU-030 se deberá documentar el comportamiento provisional disponible, evitando presentar su pestaña operativa como funcionalidad terminada.

3.10. Reportería e informes analíticos
Con tu aprobación expresa, la reportería debe documentarse ahora como una capacidad de los cuatro ámbitos institucionales, aunque no todos posean el mismo catálogo ni las mismas opciones de descarga.
Matriz funcional de Reportería
Capacidad	Establecimiento	Oficina Local	Regional	Nacional
Consultar Reportería				
Indicadores propios de referencias		Incluidos en métricas	Incluidos en métricas	Incluidos en métricas
Catálogo principal de 12 visualizaciones				
Generar informe analítico				
Descargar consolidación tabular				
KPI de cobertura RN-040				

Evidencia: capabilities.js, servicio-proceso.js:973-986, rutas-reporteria.js, ensamblar-corte.js:1220-1332.
Catálogo exclusivo de Establecimiento
Representación conceptual de las siete visualizaciones disponibles; sin datos simulados.Indicador 1Referencias enviadas
—


Indicador 2Pendientes de revisión
—


Indicador 3Admitidas a A.I.
—


Indicador 4No requiere A.I.
—


Indicador 5Posibles referencias pendientes
—


Indicador 6Motivos de referencia


Indicador 7Referencias por mes
Evolución según el mes de la fecha de referencia.



Redacción definitiva propuesta para §5.1:
El personal autorizado de Establecimiento podrá consultar Reportería dentro de sus establecimientos asignados. Su catálogo estará compuesto por siete visualizaciones propias del proceso de referencias: referencias enviadas, pendientes de revisión, admitidas a A.I., con resultado No requiere A.I., posibles referencias pendientes cuando la fuente se encuentre disponible, motivos de referencia y evolución mensual de referencias. Podrá generar informes analíticos sobre este mismo universo. No tendrá acceso al catálogo principal de casos y atenciones, indicadores de cobertura ni consolidaciones tabulares reservadas a los otros ámbitos.

Nuevos hallazgos de Reportería
Hallazgo	Comportamiento implementado y diferencia	Confluence afectado	Prioridad
CF-049	Un informe valida nuevamente el corte consultado antes de generarse.	RF-131, RN-041, RNF-007	Alta
CF-050	El servidor determina las cifras, identidad y ámbito del informe.	RF-130–131, RNF-001	Alta
CF-051	No se permiten visualizaciones duplicadas en un informe.	HU-050, CU-38	Media
CF-052	La selección se ordena según la numeración del catálogo.	HU-050, CU-38	Media
CF-053	Existen límites concretos para título y análisis.	RF-130–131, RNF-021	Media
CF-054	Un informe distingue visualizaciones sin información de aquellas no disponibles.	RN-041, RNF-022	Alta
CF-055	La persistencia de informes depende de la disponibilidad de almacenamiento y permisos técnicos.	RF-131, RNF-005	Alta
CF-056	La recuperación histórica directa tiene una ruta específicamente implementada para Oficina Local.	HU-050, RF-131	Media

CF-049 — Consistencia del corte analítico

Evidencia: apps/api/src/modules/reporteria/huella-corte.js; servicio-reporteria.js:656-719, función PersistirInforme; validacion-informe.js, LeerPedidoInforme.

El informe utiliza una huella del corte que permite detectar cambios entre la consulta y la generación.

Redacción propuesta:
Antes de generar un informe analítico, el sistema verificará que las visualizaciones y cifras correspondan al corte consultado por el usuario. Si el corte ha cambiado de manera que comprometa la consistencia del informe, se solicitará actualizar la consulta y revisar nuevamente su contenido antes de confirmar la generación.

CF-050 — Integridad de cifras y metadatos

Evidencia: validacion-informe.js:10-39, función RechazarCampos; LeerPedidoInforme.

El cuerpo de la solicitud solo admite título, clave de operación, huella de corte y análisis asociados a visualizaciones.

Redacción propuesta:
Las cifras, visualizaciones, identidad responsable y ámbito institucional incorporados al informe serán determinados por el sistema a partir del corte autorizado. El usuario aportará el título, la selección de visualizaciones y sus respectivos análisis, sin poder sustituir manualmente los resultados estadísticos o metadatos institucionales utilizados.

CF-051 — Selección única de visualizaciones

Evidencia: validacion-informe.js:96-123.

Redacción propuesta:
Cada visualización podrá incorporarse una sola vez al informe. El sistema impedirá selecciones duplicadas o correspondientes a visualizaciones inexistentes, no autorizadas o no disponibles.

CF-052 — Orden del informe

Evidencia: validacion-informe.js:123, ordenación de la selección por número de visualización.

Redacción propuesta:
Las visualizaciones seleccionadas se incorporarán al informe según el orden establecido en el catálogo correspondiente, manteniendo cada análisis humano directamente asociado a su visualización.

No documentar un mecanismo de reordenamiento libre si no existe en la implementación.

CF-053 — Restricciones de extensión

Evidencia: validacion-informe.js:14-17,61-124.
Campo	Validación
Título	Obligatorio, hasta 300 caracteres
Análisis	Obligatorio por visualización, hasta 4.000 caracteres
Visualizaciones	Mínimo 5, máximo 12
Visualizaciones duplicadas	No permitidas

Redacción propuesta:
El informe exigirá un título no vacío y un análisis humano no vacío por cada visualización seleccionada. Las entradas deberán respetar las longitudes máximas definidas en las validaciones de captura vigentes.

CF-054 — Sin información frente a no disponible

Evidencia: validacion-informe.js:78-112.

El servicio excluye explícitamente las visualizaciones con estado NO_DISPONIBLE, pero no excluye de forma general aquellas que carecen de resultados porque el corte consultado no contiene registros.

Redacción propuesta:
Una visualización autorizada podrá incluirse en el informe aunque el corte no contenga registros, siempre que represente un resultado válido de la consulta. Las visualizaciones no disponibles o no autorizadas no serán seleccionables ni contabilizarán para satisfacer el mínimo requerido.

Esto permite analizar legítimamente la ausencia de actividad sin confundirla con una consulta fallida.

CF-055 — Persistencia no garantizada en todos los entornos

Evidencia: servicio-reporteria.js:685-719; rutas-reporteria.js:33-45.

El servicio distingue persistencia disponible, permiso pendiente y tabla pendiente. En consecuencia, la generación del archivo y su conservación histórica no son necesariamente el mismo resultado.

Redacción propuesta:
El sistema conservará el contexto histórico del informe cuando se encuentre disponible el mecanismo de persistencia autorizado. Si el documento puede generarse pero no conservarse históricamente, deberá distinguirse expresamente esta situación, sin presentar el informe como almacenado cuando la operación de persistencia no pudo efectuarse.

Este hallazgo precisa y corrige la formulación demasiado optimista de la auditoría anterior sobre la conservación histórica.

CF-056 — Recuperación histórica

Evidencia: rutas-reporteria.js:143-150, ruta /oficina/informe/:informeId; servicio-reporteria.js:729-755, ConsultarInformeHistorico.

Redacción propuesta:
La implementación contempla la recuperación de informes previamente conservados mediante su identificador y las restricciones del ámbito correspondiente. La recuperación histórica directa está implementada mediante el servicio de Oficina Local. No se presupone la existencia de una bandeja general de informes históricos para todos los niveles institucionales.


4. Matriz de cobertura de auditoría
Para mantener la precisión del diagnóstico, distingo entre haber inspeccionado las funciones principales de un módulo y haber completado una revisión exhaustiva de todos sus archivos, ramas de ejecución, componentes y pruebas.
Módulos backend identificados9/9

Hallazgos CODE-FIRST formulados56

Documentos modificados0



Módulo o área	Backend	Frontend	SQL	Pruebas	Cobertura
Inicio	Servicios y funciones principales	Componentes principales	Parcial	Identificadas	Amplia, parcial
Institucional/personas	Servicio y validación	Identificado	Parcial	Identificadas	Parcial
Referencias	Servicio y validaciones principales	Parcial	Parcial	Parcial	Amplia, parcial
Posibles referencias	Servicio y conciliación	Parcial	Parcial	Identificadas	Amplia, parcial
Sesiones	Servicio y validación	Parcial	Parcial	Identificadas	Amplia, parcial
Valoraciones	Servicio y validación	Parcial	Parcial	Parcial	Amplia, parcial
Planes y apertura	Servicio y validación	Parcial	Parcial	Identificadas	Amplia, parcial
Casos y expedientes	Servicios principales	Parcial	Parcial	Identificadas	Amplia, parcial
Atenciones	Servicio, repositorio y validación	Parcial	Revisado en operaciones principales	Identificadas	Amplia, parcial
Programación	Servicio, repositorio y validación	Parcial	Revisado en operaciones principales	Identificadas	Amplia, parcial
Seguimiento	Servicio y validación	Parcial	Parcial	Identificadas	Parcial
Ciclo y cierre	Servicio y validación	Parcial	Parcial	Parcial	Amplia, parcial
Documentos	Servicio, almacenamiento y migración	Parcial	Parcial	Identificadas	Amplia, parcial
Coordinaciones	Servicio, validación y migración	Parcial	Parcial	Identificadas	Amplia, parcial
Reportería	Servicios, rutas, validaciones y ensamblado	Parcial	Parcial	Parcial	Amplia, parcial
Técnico y bienvenida	Rutas técnicas	Inventariado	No aplica	Identificadas	Parcial

Limitación de la auditoría: pude acceder al código publicado y localizar evidencia concreta para los comportamientos anteriores, pero no completé una lectura íntegra, línea por línea, de todos los componentes React, consultas SQL y archivos de pruebas. Tampoco ejecuté la aplicación ni su suite de pruebas.

Por esa razón, no certifico ningún módulo como completamente auditado de extremo a extremo. Los 56 hallazgos son entradas de revisión funcional fundamentadas principalmente en código inspeccionado; algunos precisan reglas existentes y no constituyen necesariamente contradicciones totalmente nuevas respecto de cada criterio de aceptación de Confluence.

5. Plan consolidado de actualización para Codex
Este plan sustituye al de la primera auditoría. Incorpora las decisiones que acabas de aprobar, elimina el bloqueo de Reportería de Establecimiento y agrega los comportamientos descubiertos mediante la revisión CODE-FIRST.
5.1. Instrucciones generales de actualización
SIA-CENCINAI — Actualización integral de documentación funcional en Confluence
Objetivo
Actualizar la documentación funcional de SIA-CENCINAI utilizando como fuente principal de comportamiento la implementación vigente del sistema y los hallazgos de las dos auditorías documentales realizadas el 24 de noviembre de 2026.

La actualización debe preservar la estructura académica e institucional existente, sus identificadores, diagramas, casos de uso y relaciones de trazabilidad.
1. Criterio funcional aprobado
Las funcionalidades efectivamente implementadas constituyen decisiones funcionales aprobadas para este proyecto y deberán quedar documentadas.

Excepciones:
- Autenticación institucional productiva.
- Contratos de sesión SIDINACC.
- Traducción de perfiles institucionales a roles internos.
- Asignación productiva de permisos y ámbitos.
- Fuentes y equivalencias institucionales de datos que todavía requieren coordinación con UTIC.
La implementación sintética o local no acredita una integración productiva.

Se encuentra formalmente aprobada la Reportería de Establecimiento, incluyendo sus siete indicadores propios y la generación de informes analíticos dentro del ámbito autorizado.

No solicitar una nueva confirmación de esta decisión.
2. Fuente y delimitación
Repositorio: sarah03qc/Modulo_SIA.

Commit de referencia de las auditorías:

fb112e3192198f92ceb8d7ab7e12538df2a9795c

Antes de editar Confluence:
1. Leer el repositorio local vigente.
2. Comprobar si contiene cambios posteriores al commit auditado.
3. Distinguir código publicado de cambios locales y scripts pendientes de aplicación.
4. Obtener mediante MCP la página original de Historias de Usuario y Requerimientos y sus recursos asociados.
5. Conservar una copia de su contenido y versión previa.
6. Contrastar cada hallazgo de las auditorías con el código actual y el texto completo de Confluence.
No copiar automáticamente la especificación v0.7 del repositorio sobre Confluence. Utilizar las dos auditorías como instrucciones de actualización puntual.
3. Reglas obligatorias de edición
- No eliminar ni renumerar identificadores HU, RF, RN, RNF o CU.
- No reutilizar identificadores retirados.
- No eliminar diagramas o recursos existentes.
- Actualizar los criterios de aceptación, requerimientos, reglas de negocio, casos de uso y trazabilidad afectados por cada cambio.
- No presentar funcionalidades parciales como terminadas.
- Documentar restricciones técnicas en los apartados correspondientes, sin confundirlas con normativa institucional.
- No inventar actas, decisiones de UTIC, integraciones productivas o validaciones institucionales.
- No cerrar pendientes únicamente porque existe infraestructura técnica relacionada.
- No modificar el repositorio ni la aplicación durante la actualización de Confluence.
4. Secuencia de actualización
Fase 1. Alcance, actores y modelo de acceso
Actualizar secciones 2, 4 y 5, RF-002, RF-003 y RNF-001/RNF-002.

Incorporar:
- Equivalencia autorizada de Profesional, ASC2 y ASC3.
- Equivalencia interna de ACT-02, ACT-03 y ACT-04 bajo Oficina Local.
- Reportería de Establecimiento aprobada.
- Separación entre gestión operativa y consulta de niveles superiores.
- Diferencias entre acceso al módulo de Programación e indicadores agregados.
- Estado pendiente de asignación del administrador funcional.
- Separación de identidad de desarrollo y futura autenticación institucional.
Fase 2. Inicio
Actualizar HU-001 a HU-004, RF-004 a RF-007 y CU-01.

Incorporar CF-001 a CF-006.

Documentar los indicadores específicos de cada ámbito, agenda del día, próximas acciones de seguimiento, comparación territorial, navegación contextual, alertas de vencimiento y disponibilidad parcial de información.
Fase 3. Personas e integración
Actualizar HU-005 a HU-012, RF-008 a RF-020, RF-104, RF-112, RF-113, RF-124, CU-02, CU-03 y las secciones 16 y 17.

Incorporar CF-037 a CF-039 y los hallazgos de integración de la primera auditoría.

Mantener la búsqueda contextual sin pantalla general Personas/Clientes.

Documentar la réplica de solo lectura, identidad institucional externa, snapshots históricos, paginación, criterio mínimo de búsqueda, control de ámbito y manejo de ubicaciones ambiguas.

Mantener pendientes los contratos productivos con UTIC.
Fase 4. Referencias
Actualizar HU-013 a HU-018, RF-021 a RF-037, RF-097, RF-098, RF-114 a RF-117, RN-027 a RN-031 y CU-04 a CU-06.

Incorporar:
- Consecutivo manual completo.
- Validación de patrón y unicidad.
- Normalización mediante mayúsculas y recorte de espacios extremos.
- Prohibición de generación automática y correlatividad obligatoria.
- Borradores personales del autor.
- Recuperación y eliminación de borradores.
- Separación entre borrador, validación y envío.
- Responsable y comprobante de envío determinados por el sistema.
- Plantilla técnica vigente de una referencia por archivo.
- Restricciones y validaciones comprobadas de motivos, catálogos y contexto histórico.
Aplicar CF-007 a CF-011.

No declarar desplegados universalmente los catálogos aplicados únicamente en bases locales.
Fase 5. Posibles referencias
Actualizar HU-049, RF-127, CU-37, sección 16 y sección 17.2.

Incorporar CF-040 a CF-043 y los hallazgos anteriores.

Documentar:
- Pantalla independiente implementada.
- Filtros y consulta.
- Detección sintética de desarrollo.
- Ejecución controlada y configurable.
- Prevención de duplicados y concurrencia.
- Vinculación de sugerencia con referencia confirmada.
- Trazabilidad de detección.
- Exclusión de admisión automática y diagnóstico clínico.
- Integración productiva pendiente de fuentes institucionales autorizadas.
Fase 6. Sesiones, valoraciones, resolución y planes
Actualizar HU-019 a HU-022, RF-038 a RF-048, RF-118, RF-120, RN-007 a RN-009 y CU-07 a CU-10.

Incorporar CF-012 a CF-018.

Documentar sesiones con intervalos horarios válidos, situaciones de referencia o caso activo, instrumento versionado, factores obligatorios y abiertos, Ninguno excluyente, valoración confirmada no editable, prioridad calculada exclusivamente mediante RN-009, resolución positiva independiente de apertura y actualización de abordaje durante revaloraciones.

No introducir sugerencias automáticas de riesgo y protección como funcionalidades implementadas.
Fase 7. Casos y expedientes
Actualizar HU-023 a HU-025, HU-032 a HU-035, HU-048, RF-049 a RF-057, RF-125, RF-126 y CU-11 a CU-17/CU-36.

Incorporar CF-032 a CF-036.

Documentar búsqueda textual excluyente, filtros combinables, límites de exportación, protección de archivos exportados, período de seguimiento, última atención y disponibilidad diferenciada de secciones del expediente.

Separar expediente integral de Oficina Local, lista simplificada de Establecimiento y consulta autorizada de niveles superiores.

No ampliar permisos sensibles productivos por inferencia.
Fase 8. Atenciones
Actualizar HU-036, HU-037, RF-067 a RF-074, RN-033, CU-24 y CU-25.

Incorporar CF-019 a CF-024.

Documentar responsabilidad individual derivada de la sesión, campos obligatorios, estrategia Otra, próxima acción y fecha, participantes de casos activos autorizados y asistencia explícita.

RF-074 conservará su identificador y se actualizará para reflejar que la participación sin caso activo no forma parte de la implementación operativa vigente.

Actualizar HU-037 CA-09 y CU-25 FA-03 para evitar que continúen describiendo la participación sin caso activo como disponible.

Mantener los límites concretos de captura en un anexo técnico.
Fase 9. Programación
Actualizar HU-044 a HU-046, RF-075 a RF-082 y CU-26 a CU-28.

Incorporar CF-025 a CF-031.

Documentar:
- Fecha prevista no anterior al día actual.
- Estado inicial Programada.
- Transiciones disponibles.
- Motivos y fechas requeridos según resolución.
- Historial de estados.
- Prevención de duplicados por reintentos.
- Vencimiento según fecha vigente y estado Programada.
- Diferencia entre actividad realizada y atención efectiva.
La consulta directa de Programación en Regional y Nacional deberá identificarse como no disponible en la implementación vigente, sin confundirla con sus indicadores agregados.

No inventar una actividad sustituta automática al reprogramar ni transiciones posteriores no verificadas.
Fase 10. Ciclo, documentos, coordinaciones y cierre
Actualizar HU-026 a HU-031, RF-058 a RF-066 y CU-18 a CU-23.

Incorporar CF-044 a CF-048 y los hallazgos anteriores.

Documentar carga y descarga de documentos, rechazo de duplicados, inventario PDF del expediente, restricciones de casos activos, modalidad y observaciones de coordinaciones, compatibilidad modalidad-estado y separación entre las distintas salidas documentales.

Mantener el comportamiento vigente de traslado:

El traslado únicamente cierra el caso de origen con motivo Traslado.

No genera bandeja de recepción, ingreso pendiente, continuidad automática, vínculo obligatorio entre casos ni apertura de un caso en destino.

Conservar HU-029, RF-062, RF-063 y CU-21 como identificadores históricos retirados.
Fase 11. Reportería
Actualizar HU-038 a HU-043, HU-050, RF-083 a RF-096, RF-128 a RF-131, RN-040, RN-041, CU-29 a CU-32, CU-38 y sección 15.

Eliminar el pendiente de confirmación de Reportería de Establecimiento.

Establecer dos catálogos:
1. Catálogo principal de doce visualizaciones para Oficina Local, Regional y Nacional.
2. Catálogo reducido de siete visualizaciones de referencias para Establecimiento.
Documentar el catálogo reducido completo:
- Referencias enviadas.
- Pendientes de revisión.
- Admitidas.
- No requiere A.I.
- Posibles referencias pendientes.
- Motivos de referencia.
- Referencias por mes.
Documentar también desagregación territorial, estado vigente frente a período, filtros pertinentes, grupos etarios, porcentajes y datos exactos.

Mantener la fórmula operativa vigente de cobertura según RN-040, sin atribuirle una ratificación institucional adicional inexistente.
Fase 12. Informes analíticos
Actualizar HU-050, RF-130, RF-131, RN-041 y CU-38.

Incorporar CF-049 a CF-056.

Establecer que:
- Los cuatro ámbitos generan informes analíticos autorizados.
- Se seleccionan al menos cinco visualizaciones autorizadas y disponibles, hasta el máximo del catálogo correspondiente.
- No se admiten visualizaciones duplicadas.
- El análisis humano es obligatorio.
- El orden corresponde a la numeración del catálogo.
- Título máximo: 300 caracteres.
- Análisis máximo: 4.000 caracteres.
- El servidor determina cifras, identidad y contexto autorizado.
- Se verifica la consistencia del corte antes de generar.
- Sin información y No disponible son estados diferentes.
- Se distingue generación documental de persistencia histórica.
- La implementación genera actualmente documentos HTML.
- No se declara disponible una bandeja histórica general para todos los ámbitos sin evidencia de su existencia.
No imponer HTML como formato institucional definitivo únicamente porque es el mecanismo de descarga actual.
Fase 13. Integridad, auditoría y requisitos no funcionales
Actualizar las precisiones correspondientes de RNF-001 a RNF-007, RNF-013 a RNF-022 y RNF-029/RNF-030.

Documentar controles de ámbito, validación en servidor, transacciones, concurrencia, idempotencia, preservación histórica, resultados no disponibles, exportaciones seguras y consistencia de informes.

Mantener RNF-003 como requisito integral de auditoría. Identificar por separado la cobertura de auditoría efectivamente implementada y los accesos relevantes cuya trazabilidad todavía no haya sido comprobada.
Fase 14. Estado de implementación y decisiones pendientes
Actualizar secciones 16, 17, 18, 19 y 20.

Distinguir expresamente:
- Implementado y aprobado.
- Implementado parcialmente.
- Implementado para desarrollo o demostración.
- Integración productiva pendiente.
- No disponible en la implementación vigente.
- Histórico retirado.
- Exploratorio.
Eliminar confirmaciones innecesarias, especialmente Reportería de Establecimiento.

No atribuir ratificaciones institucionales a personas o fechas que no estén documentadas.
Fase 15. Verificación final
Ejecutar una revisión integral de:
- HU, RF, RN, RNF y CU afectados.
- Criterios de aceptación y flujos alternativos.
- Trazabilidad bidireccional.
- Diagramas que todavía representen comportamientos anteriores.
- Contradicciones entre secciones.
- Permisos por ámbito.
- Estados y transiciones.
- Funcionalidades retiradas.
- Pendientes institucionales y técnicos.
- Registro de cambios.
Entregar un resumen exacto de páginas y apartados modificados, identificadores afectados, diferencias respecto a la versión previa y cualquier comportamiento cuya implementación no haya sido posible verificar.

No dar por completada la actualización si quedan contradicciones introducidas por las propias modificaciones.




5.2. Orden de prioridad para la actualización
Bloque	Hallazgos principales	Prioridad
1. Permisos y Reportería	Cuatro ámbitos, catálogo de Establecimiento, informes y restricciones	Alta
2. Referencias	Consecutivo manual, borradores, revisión y envío	Alta
3. Sesiones y apertura	Valoración, resolución independiente, planes y revaloraciones	Alta
4. Atenciones	Participantes con caso activo, asistencia efectiva	Alta
5. Programación	Máquina de estados, fechas y alcance territorial	Alta
6. Expedientes	Documentos, PDF, coordinaciones y cierre	Alta
7. Consistencia analítica	Cortes, disponibilidad, persistencia y cobertura	Alta
8. Inicio y seguimiento	Indicadores, agenda y próximas acciones	Media
9. Validaciones técnicas	Límites, búsquedas, exportaciones e idempotencia	Media
10. Mantenimiento documental	Historial, trazabilidad, estados de implementación	Media

6. Correcciones de la primera auditoría
Con el criterio funcional que acabas de establecer, estas son las conclusiones anteriores que deben revisarse:
Tema	Criterio anterior	Nuevo criterio
Reportería de Establecimiento	Bloqueada hasta confirmación	Aprobada; actualizar documentación
Coordinaciones ampliadas	Posible confirmación de modalidad	Documentar comportamiento implementado
Plantilla Excel	Diseño funcional pendiente	Documentar versión vigente; distinguir futuras extensiones
Atenciones grupales	Posibilidad de participantes sin caso	Documentar restricción actual a casos activos
Programación superior	Requisito de consulta directa	Distinguir indicadores disponibles de módulo no disponible
Informes históricos	Persistencia descrita como disponible	Documentar persistencia condicionada y alcance real de recuperación
Autenticación institucional	Pendiente UTIC	Se mantiene pendiente UTIC
Traslado	Cierre sin continuidad	Se mantiene exactamente igual

7. Conclusión
Esta segunda revisión identifica diferencias considerablemente más específicas que la primera. Las más relevantes no son únicamente nuevas pantallas, sino reglas funcionales que estaban implícitas en los servicios y validadores:
- Borradores de referencias privados y recuperables.
- Agenda diaria y próximas acciones en Inicio.
- Resolución profesional separada de la apertura.
- Revaloraciones con actualización opcional del plan.
- Participantes grupales restringidos a casos activos.
- Transiciones restrictivas en Programación.
- Exportación del expediente con inventario documental.
- Validación de consistencia de los informes mediante el corte consultado.
- Reportería diferenciada para Establecimiento.
También conviene incorporar un anexo de validaciones funcionales y restricciones operativas dentro de la documentación. Ahí pueden mantenerse longitudes de campos, cantidades máximas, formatos de archivos, límites de exportación y otras condiciones concretas, sin saturar las historias de usuario ni duplicar reglas en múltiples secciones.

El resultado actual constituye una ampliación sustancial del diagnóstico, pero todavía no una certificación exhaustiva de todos los archivos y pruebas del proyecto. El plan consolidado incluye esa verificación complementaria antes de editar, para que Codex no transforme inferencias o comportamientos no comprobados en requisitos vigentes.

No se ha modificado Confluence, el repositorio ni ninguna base de datos.