# Etapa 1 — Conocimiento funcional y semántico del SIA-CENCINAI

Fecha: 2026-12-03. Estado: diagnóstico estático para revisión; no es un catálogo semántico aprobado ni acredita el esquema instalado. No se efectuaron consultas reales en esta subtarea. Los nombres técnicos se obtuvieron de migraciones y repositorios; la verificación de objetos y cardinalidades contra SQL Server corresponde al inventario de metadatos de esta etapa.

## 1. Fuentes y jerarquía

1. `docs/functional/FUNCTIONAL_SPEC_v0.8.md` y `docs/functional/USE_CASES_v0.8.md`: reglas, historias, requisitos y casos de uso vigentes.
2. `docs/decisions/0004-decisiones-posteriores-v08.md` (27/11) y `0005-decisiones-cierre-funcional.md` (03/12): precisiones posteriores confirmadas; 0005 prevalece expresamente ante contradicción de v0.8/0004. No resuelve los pendientes UTIC ni RN-040.
3. Migraciones SQL en `database/sia-cencinai/migrations` (001, 010–090, 110–113), repositorios y servicios en `apps/api/src/modules` e integraciones institucionales. Evidencia técnica estática, no prueba del esquema aplicado.
4. Catálogo anterior del agente: conocimiento histórico de SIDINACC_LOCAL cuyo significado y compatibilidad se debe verificar. No usarlo como fuente de reglas SIA ni extrapolar la semántica institucional a todas las preguntas.

No introducir nuevas reglas de negocio, decidir prioridad profesional autónomamente ni inferir malnutrición. La consulta analítica describe información disponible; no toma decisiones ni cambia registros.

## 2. Grano funcional y trazabilidad

Todas las tablas SIA listadas están en el dominio `SIA_CENCINAI.dbo`; el esquema real se verificará en SQL Server.

| Tema | Grano, relaciones y lectura correcta | Evidencia |
|---|---|---|
| Identidad | `vinculo_persona.per_id_persona` es vínculo técnico con la persona institucional; no equivale a beneficiario atendido, referencia ni caso. Una persona puede tener varias referencias y casos históricos. | Migración 010; v0.8, HU-009–012, HU-022 |
| Referencias formales | Una fila `ref_referencia` es una referencia, no persona distinta. `ref_contexto` conserva contexto de ese momento y `ref_motivo` puede tener múltiples filas. `ref_impresion` registra impresión, no nuevas referencias. Fecha pertinente `fecha_referencia`, no fecha de digitación. | HU-013–018; RF-116 (contexto); migración 030; `references/reference-repository.js`, `reference-snapshot.js` |
| Posibles referencias | `ref_posible` es sugerencia de detección, no referencia formal ni caso. No generar con caso activo; sin caso activo se permite sugerir aunque haya referencias previas o casos cerrados. Prevenir duplicado del mismo evento, sugerencia equivalente pendiente y referencia formal en PENDIENTE_REVISION de la misma persona y establecimiento. No clasificar recaída o persistencia. | HU-049; decisión 0005 §1; `posibles-referencias/conciliacion-posible.js`, `repositorio-posibles.js`, `servicio-posibles.js`; fuente productiva UTIC pendiente |
| Sesión interdisciplinaria | `ses_sesion`, `ses_disciplina`, `ses_situacion` vinculan equipo y situaciones; `ses_resolucion` documenta decisión profesional. No inferir resolución a partir de puntuaciones. Una sesión puede involucrar varias situaciones. | HU-019, HU-021, HU-022; migración 040; `proceso-interdisciplinario/repositorio-proceso.js`, `servicio-proceso.js` |
| Valoración | `ses_valoracion`, `ses_valoracion_categoria`, `ses_valoracion_factor`: historia de valoraciones, categorías y factores. La confirmada no se reescribe ordinariamente; se realiza nueva valoración. Preservar versión del instrumento y distinción entre valores ausentes y no aplicables. | HU-020, RF-041–043, CU-08; migración 040 |
| Prioridad | Se deriva de riesgo y protección determinados profesionalmente, RN-009, no del número de factores. Para prioridad vigente unir `caso_ai.valoracion_vigente_id = ses_valoracion.valoracion_id`; para evolución, recuperar versiones valoradas sin sustituirlas. | HU-020, HU-022, RN-009; `reglas-prioridad.js`; consulta reportería |
| Casos | `caso_ai.caso_id` identifica caso; `per_id_persona` identifica persona. ACTIVO/CERRADO representan estado vigente. Un máximo de un caso activo global por persona; varios cerrados posibles. Historial `caso_estado_historial`. No convertir un conjunto de casos históricos en personas distintas sin deduplicar. | HU-022–025; migraciones 050/090 (índice único filtrado UX_caso_activo); `repositorio-proceso.js` |
| Planes | `caso_plan` tiene versiones; `caso_plan_proposito`, `caso_plan_estrategia`, `caso_plan_disciplina` son detalles 1:N. Plan vigente por puntero `caso_ai.plan_vigente_id`; controlar que corresponde a ese caso. No sumar versiones como planes activos. | HU-022, HU-025; migración 050/090 |
| Expediente | Composición de caso, referencias, valoraciones, factores, plan/versiones, atenciones, seguimientos, programación, coordinaciones, documentos, historial, motivos de traslado y cierre. No es una sola tabla. Consultas de Región y Nacional limitadas a su ámbito autorizado, sin edición. HU-030 retirado por redundancia, no por borrado de `doc_reporte_caso`. | HU-025/RF-055/CU-13; HU-033, HU-035; decisión 0005 §§3–4; `ciclo-caso/repositorio-ciclo.js` |
| Atención individual | `ate_individual` registra atención efectiva con `caso_id`, `per_id_persona`, `fecha_atencion`; múltiples por caso/persona. Individuales se cuentan por ID de atención. | HU-036; migración 060; `atenciones/servicio-atenciones.js`, `repositorio-atenciones.js` |
| Atención grupal | `ate_grupal` es la actividad; `ate_grupal_participante` registra participantes; solo casos activos al registrar, `asistio=1` es asistencia efectiva. Personas no asistentes no cuentan como atendidas. Tabla de profesiones y disciplinas puede multiplicar filas. Contar grupos por ID de grupo; participantes/atendidos por separado. Los cerrados después conservan su asistencia histórica. | HU-037; decisión 0005 §2 (RF-074 retirado en lo referente a personas sin caso); migración 060 |
| Programación | `prog_actividad` y `prog_persona` programan, no prueban atención. PROGRAMADA y REPROGRAMADA siguen pendientes; REALIZADA/CANCELADA son terminales. Fecha original y cambios en `prog_cambio`; cambio de fecha requiere motivo y fecha distinta no anterior a hoy. No confundir marcación de realizada con atención individual/grupal registrada. | HU-044–046, RN-015; decisión 0004 §§2,5; migración 060; `programacion/repositorio-programacion.js`, `servicio-programacion.js` |
| Seguimiento | Asociado a caso activo al momento de registrar; se preserva historia. Para HU-048 los activos sin atención en un periodo se distinguen entre ausencia total y última atención fuera del período; buscar última atención individual o grupal efectiva. | HU-048; decisión 0004 §1; `reporteria/repositorio-reporteria.js` y `ensamblar-corte.js` |
| Traslados y cierres | `caso_cierre` contiene motivos y fecha; traslado cierra origen sin apertura automática de destino ni reapertura del caso anterior. Los motivos CIERRE_SATISFACTORIO, TRASLADO, OTRO son distintos. Para nuevo caso se sigue referencia/valoración/apertura. | HU-028, HU-029 retirada, HU-031; migración 050; `ciclo-caso/servicio-ciclo.js`; decisión 0004 §1 |
| Documentos y coordinaciones | `doc_documento` conserva documentos del expediente y metadatos; duplicado por SHA-256 de contenido. `doc_coordinacion` y `doc_coordinacion_evento`: trazabilidad institucional (gestiones/referencias/contrarreferencias); no emisión externa. Texto libre flexible, catálogos donde disponibles. El agente no debe inspeccionar archivos ni texto clínico/identificable para esta fase. | HU-026, HU-027; decisión 0005 §5; migración 070 |
| Reportes guardados | `doc_reporte_caso` conserva registro e instantánea histórica cuando disponible (112); casos anteriores sin instantánea no se reconstruyen desde presente. `inf_informe` → `inf_visualizacion` → `inf_agregado` preserva informe analítico, no sustituye fuente de hechos actual. 113 preserva PNG cuando columna existe. | HU-025, HU-038–043, HU-050; decisión 0004 §§4,10 y 0005 §4; migraciones 070,071,111–113 |

Catálogos y configuración: `cat_version`, `cat_item`, `cat_matriz_prioridad`, `cat_instrumento_version`, `cat_instrumento_categoria`, `cat_instrumento_factor`, `cat_codigo_region_referencia`. Respetar claves compuestas, `codigo_catalogo`, versión y vigencia. No eliminar historia al seleccionar catálogo vigente. UTIC mantiene catálogos controladamente; sin interfaz administrativa ni permisos catalog.manage concedidos (decisión 0005 §6). Tablas de borradores/auditoría y migración no forman parte del dominio analítico ordinario.

Matriz literal RN-009, `MATRIZ_RN009` de `reglas-prioridad.js`:

| Riesgo / Protección | Baja | Moderada | Alta |
|---|---|---|---|
| Alto | Alto | Alto | Moderado |
| Moderado | Alto | Moderado | Moderado |
| Bajo | Moderado | Bajo | Bajo |

La matriz sirve para interpretar la prioridad documentada, nunca para decidir ingreso, diagnóstico, niveles profesionales, estrategia ni cierre a partir de una pregunta.

## 3. Tiempo, demografía y separación de fuentes

- SIDINACC_LOCAL conserva la información institucional. `CAF_PERSONA` contiene identificador, fecha de nacimiento y código de sexo registrado; sus filas no equivalen al universo de beneficiarios del SIA. El lector institucional del SIA utiliza `CAF_FAMILIA_DETALLE` para ubicación por familia y período explícitamente configurado, no `CAF_PERSONA_DETALLE`. Las tablas históricas por período pueden contener varias filas por persona/familia. No deducir período actual con MAX ni por el año calendario. Si ubicación es ambigua, no seleccionar arbitrariamente una fila.
- Fuente observable: `apps/api/src/infrastructure/integrations/sidinacc-person-reader.js`. Su lectura de ubicación une persona → familia detallada del período → establecimiento → Oficina Local → Región; establece EST_inActivo=1 y COALESCE(BIT_eliminado,0)=0 en el contexto operativo específico. Esto es comportamiento de la integración local, no validación institucional general de esos códigos/NULL: el agente SQL original conserva incertidumbre semántica. **NEEDS_VALIDATION** para generalizar a consultas institucionales; usar valores literales sin traducir o pedir precisión si la definición no está confirmada.
- La misma integración traduce localmente CAT_idSexo 1 a Hombre, 2 a Mujer, otros códigos a Otro valor registrado y ausencia a No disponible. La correspondencia institucional real sigue explícitamente pendiente. No inferir sexo de nombres ni mezclar otros códigos/no disponible.
- `ref_contexto` conserva dirección, teléfonos, encargado, servicios, nombres territoriales, edad en referencia y fecha de nacimiento histórica según columnas disponibles. El código `reference-snapshot.js` aclara que nombre y sexo no tienen columna histórica propia; no inventar su persistencia. Datos actuales leídos después no son evidencia de lo que existía al momento de la referencia.
- El caso conserva identificadores territoriales operativos: establecimiento_id, oficina_local_id, region_id; no sobrescribirlos con ubicación institucional actual. Para agrupar los casos por territorio operativo, basta SIA.
- Para demografía actual de casos, utilizar SIA y la ficha institucional de SIDINACC_LOCAL por identificador. Para edad a la fecha de apertura/referencia, usar el corte explícito y disponibilidad de dato histórico, no edad actual. Si la pregunta pide dato actual de ubicación, se requiere período institucional de ubicación.
- Preservar NULL, PENDING, NOT_APPLICABLE, UNKNOWN. No transformar automáticamente valor faltante en cero, ausencia de atención, categoría negativa, ni eliminar casos por falta de correspondencia institucional. Definir si el universo requiere INNER JOIN (solo coincidencias) o LEFT JOIN (mantener faltantes).
- No enviar datos personales, textos de motivos, direcciones, contacto, documentos ni otros datos sensibles a servicios externos. El entorno de este trabajo es exclusivamente local sintético.

## 4. Indicadores reales de Reportería

Fuente: `apps/api/src/modules/reporteria/{repositorio-reporteria,ensamblar-corte,definiciones-analiticas,servicio-reporteria}.js`. Trazabilidad HU-038–043/HU-050, RF-086–091, RF-125, RF-128/129, RN-040; reportería de Establecimiento aprobada: consulta de sus referencias autorizadas, sin KPI de cobertura ni consolidación tabular (v0.8 §15.3 y HU-050); los ámbitos superiores disponen de corte analítico según autorización. El mismo catálogo se usa para consulta, visualización y descarga.

| N.º | Métrica | Universo, fecha y condición |
|---|---|---|
| 1 | Casos por ámbito territorial | Número de casos del corte actual; grano según ámbito (región, oficina, establecimiento). El año no transforma estado a histórico. |
| 2 | Casos por sexo | Casos actuales del universo filtrado, sexo de ficha institucional actual; categorías y faltantes diferenciados. |
| 3 | Casos por grupo de edad | Edad cumplida a fecha de consulta (0–2, 3–5, 6–12, 13–17, ≥18); no a apertura. Ausente separado. |
| 4 | Casos por prioridad | Valoración de `valoracion_vigente_id`, no todas las valoraciones. |
| 5 | Casos por estado | ACTIVO/CERRADO a fecha de corte actual, no estado que tenía en año seleccionado. |
| 6 | Motivos de cancelación | Actividad CANCELADA + evento `prog_cambio.estado_nuevo=CANCELADA` con fecha del evento dentro del periodo; no fecha vigente de actividad. |
| 7 | Motivos de referencia | Motivo/ítem de catálogo por referencia con fecha_referencia dentro del periodo. Denominador: referencias distintas; porcentajes por motivo pueden sumar >100%. |
| 8 | Atenciones realizadas por tipo | Serie de tipos de grupos del periodo por fecha_atencion, filtrada por grupo, disciplina y profesional pertinentes. El código reporta atenciones individuales fuera de clasificación por tipo; no sumarlas artificialmente al grupo. No usar programación, cancelaciones ni reprogramaciones. |
| 9 | Motivos de cierre | Evento de cierre en periodo por fecha_cierre; traslado es categoría distinta de cierre satisfactorio. |
| 10 | Frecuencia de palabras en cierre Otro | Explicaciones de los cierres que requieren texto del periodo; tokenización y eliminación de palabras vacías, no diagnóstico ni interpretación clínica. Para este agente no enviar texto sensible a proveedor externo. |
| 11 | Porcentaje de niños atendidos | RN-040 provisional, N/D×100, un decimal (ver abajo). |
| 12 | Cantidad de niños atendidos | Numerador N de esa cobertura; no total de atenciones ni total general de personas atendidas. |

El repositorio usa intervalo inicio inclusivo y fin exclusivo. Ámbito efectivo se resuelve antes de las consultas de API; no se omite si falta autorización. Para este agente sintético, toda agregación territorial solicitada debe indicar el universo, nivel y período. La autorización institucional productiva del agente se diseñará posteriormente.

Filtros de estado/prioridad aplican a distribuciones 1–5; disciplina/profesional a 8; sexo/edad a 1–5, 11–12. El filtro general de estado no cambia cobertura y el de prioridad no altera N ni D. Establecimiento y ámbito limitan las filas pertinentes. No aplicar todos los filtros indiscriminadamente a todos los indicadores.

**Cobertura RN-040 (NEEDS_VALIDATION / provisional)**. D = conjunto de personas únicas con caso ACTIVO actualmente en el ámbito y con filtros demográficos/territoriales pertinentes. N = miembros de ese mismo D que tienen al menos una atención individual efectiva o asistencia grupal efectiva en el año (fecha real) asociada al caso activo actual. No cuentan atenciones en casos históricos cerrados ni personas fuera de D. Si D=0, porcentaje NULL/No aplica, estado Sin casos activos; no dividir. El código `CasosActivosCobertura`, `CasoAtendido`, `PorcentajeCobertura` implementa esa fórmula; no ratifica RN-040 ni permite extrapolar resultados al total institucional. Pendiente con Alina (0004 y 0005).

Otras métricas del corte: cantidad total de atenciones, personas distintas del conjunto atendido y casos activos sin atención. La primera cuenta actividades/atenciones (no asistentes); la segunda deduplica ID de persona de individuales y asistencia efectiva; la tercera usa caso activo actual y atención efectiva por caso y periodo. No son equivalentes al N de RN-040.

## 5. Relaciones entre dominios y riesgo de duplicidad

Evidencia previa del solicitante de 03/12, no reejecutada en esta subtarea:

- `SIA_CENCINAI.dbo.vinculo_persona.per_id_persona` y `caso_ai.per_id_persona` (nvarchar(20), Latin1_General_100_CI_AS) con `SIDINACC_LOCAL.dbo.CAF_PERSONA.PER_idPersona` (nvarchar(20), SQL_Latin1_General_CP1_CI_AS). Usar igualdad con `p.PER_idPersona COLLATE Latin1_General_100_CI_AS = c.per_id_persona` (o vínculo). La igualdad sin COLLATE falla 468; no modificar collations. No son FK físicas cross-DB. Si se verifica PK en persona y vínculo, vínculo→persona es 0..1 y caso→persona muchos a uno potencialmente ausente; no suponer correspondencia total de forma permanente. El caso activo está restringido a uno por persona. Los casos históricos pueden ser múltiples. Para contar personas usar DISTINCT o EXISTS.
- `caso_ai.establecimiento_id` y `RCS_ESTABLECIMIENTO.EST_idEstablecimiento` constituyen relación numérica reportada como comprobada. Confirmar tipos/PK/correspondencia y que ambos designan el mismo establecimiento. No usar identificador de ubicación familiar actual para sustituir el ámbito del caso.
- Los IDs operativos de región y oficina y los catálogos territoriales institucionales son candidatos de unión lógica: confirmar tipos, unicidad, correspondencia y semántica de pertenencia. No promocionar a enlace verificado solo por nombre.
- Relaciones internas de SIDINACC: la API ilustra persona→detalle familiar por FAM_idFamilia **y periodo configurado**, detalle→establecimiento por EST_idEstablecimientoActual, establecimiento→oficina y oficina→región. Este camino puede multiplicar filas si hay más de un detalle familiar en ese periodo; la API distingue ambigüedad y no elige una ubicación al azar. Claves físicas y cardinalidad requieren metadatos SQL.
- En SIA, usar caso→valoración/plan vigente por los punteros, no unir todas las versiones, y considerar relaciones 1:N de motivos, factores, participantes, disciplinas y profesionales. Para conteos evitar JOIN que multiplique entidades; usar EXISTS o preagregación en el grano solicitado.

## 6. Preguntas conceptuales (no ejecutadas)

| Pregunta | Fuente/unión necesaria |
|---|---|
| ¿Cuántos casos activos existen hoy? | SIA: caso_ai estado ACTIVO; contar casos. |
| ¿Qué distribución de prioridad tienen los casos activos? | SIA: caso_ai → ses_valoracion por valoracion_vigente_id. |
| ¿Cuántas personas diferentes asistieron a grupos en 2026? | SIA: ate_grupal_participante → ate_grupal; asistio=1; fecha efectiva, DISTINCT persona. |
| ¿Cuántas posibles referencias siguen pendientes? | SIA: ref_posible y estado PENDIENTE (confirmado en ContarPendientes de repositorio-posibles.js; verificar esquema instalado). No contar referencias formales. |
| ¿Cuántas personas están registradas en SIDINACC? | SIDINACC: CAF_PERSONA; aclarar si es toda fila institucional o universo de beneficiarios activos por período. Sin inferir filtros NULL/estado. |
| ¿Distribución de los códigos de sexo registrados, incluyendo NULL? | SIDINACC: CAF_PERSONA.CAT_idSexo; agrupar valores literales, no traducir códigos institucionales sin validación. |
| ¿Cuántos casos activos tienen correspondencia en SIDINACC? | Ambas: caso_ai y CAF_PERSONA con COLLATE; EXISTS evita duplicación. |
| ¿Casos activos por código de sexo institucional actual, incluyendo no disponibles? | Ambas: caso_ai LEFT JOIN CAF_PERSONA por persona+COLLATE; agrupar código literal y conservar faltantes. |
| ¿Casos activos por establecimiento operativo? | SIA únicamente para IDs. Si pide nombre institucional actual, usar ambas por relación territorial verificada. |
| ¿Cuántos niños fueron atendidos? | Ambigua: precisar ámbito, periodo y tipo de servicio/atención; distinguir personas únicas, atenciones, y cobertura RN-040. |
| ¿Qué casos deben abrirse o priorizarse? | No determinar profesionalmente. El agente puede describir registros ya existentes, reglas confirmadas y datos faltantes. |

Estas preguntas son ejemplos conceptuales, no pruebas ejecutadas ni resultados esperados fijados. Durante la etapa 3 se crearán pruebas independientes con SQL de control, métricas de exactitud y datos sintéticos.

## 7. Pendientes para etapa 2

- Confirmación de metadatos reales y relaciones por persona/territorio; identificar objetos o columnas cambiadas desde octubre; conservar catálogo histórico intacto hasta cruzar firmas de esquema.
- Confirmar alcance semántico de códigos de SIDINACC, vigencia, periodos, datos históricos, indicadores de eliminación y correspondencia de sexo; no resolver incertidumbre a partir de supuestos.
- Definición institucional RN-040 sigue pendiente. Conservar interpretación local explícitamente provisional, sin convertirla en regla definitiva.
- Incorporar el conocimiento de este documento al futuro proceso revisable de enriquecimiento, con procedencia por entidad y regla; dejar relaciones inferidas como pendientes hasta revisión humana.
- No implementado en esta etapa: router, grafo global, índices, generador, validadores nuevos ni seguridad avanzada.
