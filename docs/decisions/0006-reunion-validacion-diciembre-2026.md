# Correcciones aprobadas en la reunión de validación de diciembre de 2026

Autora: Sarah Priscilla Quesada Chaves.
Fecha del registro: 2026-12-16.

Reunión de demostración y validación con Alina Gamboa, Ana Semira y otras
funcionarias de CEN-CINAI. El sistema recibió una valoración favorable.
No se pidió rediseño ni ampliación de alcance. Este registro conserva las
correcciones puntuales aprobadas. Igual que `0005`, no modifica la
especificación v0.8 ni Confluence; prevalece sobre ellas en lo que trata.

## Parte 1. Contexto de riesgo en la referencia

### CP-01. Ayuda contextual de los factores de riesgo

Cada una de las tres categorías de factores de riesgo de la etapa Motivo
(individual, hogar o familiar y comunitario) muestra una ayuda contextual
con ejemplos. Se abre al pasar el cursor, al enfocar el icono con teclado
o con clic, y se cierra al salir, con Escape o con un clic fuera. No ocupa
espacio del formulario, no es un listado de selección y no se guarda.

Fuente de los ejemplos: Procedimiento para la Atención Interdisciplinaria
PRO.D-AI-P-01 (mayo de 2026), tabla de factores por ámbito, columna
«Factores de riesgo» (págs. 50 y 51), con apoyo de la sección «Datos
contextuales» de la boleta de referencia DNCC-DT-UNAT-F-27 (Anexo 2a).
Se muestra una selección, no el catálogo: el procedimiento cierra cada lista
con «Entre otros». Los ejemplos están en `RISK_CONTEXT_CATEGORIES`
(`apps/api/src/modules/references/reference-constants.js`) y el API los
publica en `GET /api/references/catalogs` (`riskContext.categories[].examples`).

Limitaciones:

- La anemia y la parasitosis, mencionadas en la reunión, no aparecen en
  los documentos institucionales del repositorio. No se agregaron.
  La ausencia de lactancia materna se representa con el texto del
  procedimiento: «Falta de conocimiento sobre lactancia y cuidado infantil».
- El PDF del procedimiento lleva la marca «En revisión». Si la versión
  oficial cambia la tabla, se actualiza la constante. `NEEDS_VALIDATION`
  si CEN-CINAI quiere otra selección de ejemplos.

### CP-02. Documentación obligatoria del contexto de riesgo

Una referencia nueva no puede enviarse si alguna de las tres categorías
queda sin documentar. La obligación es documentar, no declarar riesgos.
Cada categoría admite:

| Código | Texto visible | Efecto |
| --- | --- | --- |
| `FACTORES_IDENTIFICADOS` | Se identificaron factores | Exige descripción. Se guarda como el motivo `FACTOR_RIESGO_*` con su especificación, igual que antes. |
| `NINGUNO_IDENTIFICADO` | Ninguno identificado | Categoría revisada. No crea motivo. |
| `SE_DESCONOCE` | Se desconoce | Categoría revisada. No crea motivo. |
| `NO_APLICA` | No aplica | Categoría revisada. No crea motivo. |

Reglas:

- Una categoría pendiente (sin opción) se distingue de una revisada sin
  factores. La primera bloquea el envío; la segunda no.
- «Se desconoce», «Ninguno identificado» y «No aplica» no cuentan como
  riesgo. No generan fila en `ref_motivo`, no aparecen en el filtro
  «Factores de riesgo» de la bandeja y no alimentan valoración ni prioridad.
- Si una categoría no tiene factores identificados, su motivo de riesgo
  no puede venir seleccionado.
- Se conserva la regla de al menos un motivo. Si las tres categorías
  quedan sin factores, hace falta otro motivo del catálogo.
- El API aplica la regla en `POST /validation` y en `POST /`
  (`NormalizarContextoRiesgo`, `reference-rules.js`). La interfaz repite la
  comprobación antes de salir de la etapa Motivo y señala la categoría.
- Aplica igual en Establecimiento, en Oficina Local y desde una posible
  referencia. No cambia permisos ni ámbitos.
- Cuándo corresponde «No aplica» no está definido institucionalmente.
  Queda disponible sin restricción adicional. `NEEDS_VALIDATION`.

Persistencia: migración `114_referencia_contexto_riesgo`. Agrega a
`ref_contexto` las columnas anulables `riesgo_individual`,
`riesgo_hogar_familiar` y `riesgo_comunitario` con un CHECK de los cuatro
códigos. `NULL` significa referencia anterior a esta regla. No se modifican
filas existentes.

Referencias históricas: se consultan e imprimen como antes. El detalle
responde `riskContext: null` y el documento no agrega la sección. No se
completan respuestas en su nombre.

Plantilla Excel: versión técnica `SIA-REF-PLANTILLA-2`, con tres columnas
nuevas al final (`contexto_riesgo_individual`,
`contexto_riesgo_hogar_familiar`, `contexto_riesgo_comunitario`).
La descripción de factores identificados sigue en `motivos` y
`especificaciones`. Un archivo `SIA-REF-PLANTILLA-1` todavía se precarga:
el contexto queda pendiente, la precarga lo advierte y el envío exige que la
persona funcionaria lo documente en el formulario. La referencia conserva
`plantilla_version = SIA-REF-PLANTILLA-1`.

### Fuera del alcance de esta parte

No se trasladó el catálogo del análisis situacional a la referencia, no se
agregaron factores protectores ni signos de alerta, y no cambiaron sesiones,
valoración, niveles de riesgo, protección o prioridad, seguimiento, criterios
de posibles referencias, reportería, asistente de datos, autenticación ni
roles. Los catálogos de malnutrición y necesidades especiales se tratan en
la parte 2 (CP-03 y CP-04). El selector de disciplinas de las atenciones
individuales se trata en una tarea aparte.

## Parte 2. Condiciones específicas de malnutrición y necesidades especiales

### CP-03. Condiciones de malnutrición

Al marcar el motivo `CONDICION_MALNUTRICION` («Condición de malnutrición»)
aparece la lista «Condiciones de malnutrición», de selección múltiple.
Hay que marcar al menos una condición.

| Código | Texto visible |
| --- | --- |
| `OBESIDAD` | Obesidad |
| `SOBREPESO` | Sobrepeso |
| `DESNUTRICION` | Desnutrición |
| `DESNUTRICION_SEVERA` | Desnutrición severa |
| `BAJO_PESO` | Bajo peso |
| `BAJO_PESO_SEVERO` | Bajo peso severo |
| `PESO_ALTO` | Peso alto |
| `BAJA_TALLA` | Baja talla |
| `BAJA_TALLA_SEVERA` | Baja talla severa |

No se agregaron reglas de exclusión clínica entre condiciones: por ejemplo,
«Obesidad» y «Baja talla» pueden marcarse juntas. Si CEN-CINAI define
combinaciones imposibles, se trata aparte (`NEEDS_VALIDATION`).

### CP-04. Necesidades especiales

Al marcar el motivo existente `MALNUTRICION_NECESIDADES_ESPECIALES`
(«Malnutrición con necesidades especiales») aparece la lista «Necesidades
especiales», de selección múltiple. Hay que marcar al menos una opción.

| Código | Texto visible | Especificación |
| --- | --- | --- |
| `SINDROME_DOWN` | Síndrome de Down | No admite |
| `ACONDROPLASIA` | Acondroplasia | No admite |
| `PARALISIS_CEREBRAL_INFANTIL` | Parálisis cerebral infantil | No admite |
| `OTRA_NECESIDAD_ESPECIAL` | Otro | Obligatoria, hasta 200 caracteres |

### Reglas comunes

- Las listas siguen el patrón de los factores del análisis situacional:
  bloque plegable con el conteo de seleccionadas («Pendiente»,
  «1 seleccionada», «N seleccionadas»). Plegar no borra la selección.
- Desmarcar el motivo descarta sus condiciones. Desmarcar «Otro» descarta
  su especificación.
- Se guardan identificadores estables (grupo y código), no texto
  concatenado. Las etiquetas salen de `MOTIVE_CONDITION_GROUPS`
  (`apps/api/src/modules/references/reference-constants.js`) y el API las
  publica en `GET /api/references/catalogs` (`motives[].conditions`).
- El texto libre del motivo se conserva como «Observaciones complementarias
  (opcional)».
- El API rechaza en `POST /validation` y en `POST /`
  (`NormalizarCondiciones`, `reference-rules.js`): motivo sin condiciones,
  código fuera del catálogo o de otro grupo, condición repetida, «Otro» sin
  especificación o con especificación excesiva, especificación en una opción
  cerrada y condiciones en un motivo que no las admite. Las condiciones viajan
  dentro de su motivo, así que no pueden enviarse sin él.
- Aplica igual en Establecimiento, en Oficina Local y desde una posible
  referencia. La detección de posibles referencias no cambia y no infiere
  condiciones.

Persistencia: migración `115_referencia_condiciones_motivo`. Crea
`dbo.ref_motivo_condicion` (una fila por condición, hija de `ref_motivo`),
con clave única (`motivo_id`, `condicion_codigo`), un CHECK de los pares
grupo y código, y otro que exige especificación solo para
`OTRA_NECESIDAD_ESPECIAL`. Permisos en
`security/100_grant_referencia_condiciones_to_app.sql`. No modifica filas
existentes ni `SIDINACC_LOCAL`.

Referencias históricas: no tienen filas en la tabla nueva. El detalle
responde `conditions: []` por motivo y el documento muestra el motivo y su
especificación como antes.

Borradores: guardan las condiciones dentro del contenido. Un borrador
anterior se abre sin condiciones y el formulario pide seleccionarlas antes
de continuar.

Plantilla Excel: versión `SIA-REF-PLANTILLA-3`, con tres columnas nuevas al
final: `condiciones_malnutricion` y `condiciones_necesidades_especiales`
(códigos separados por `|`) y `otra_necesidad_especial`. Un archivo
`SIA-REF-PLANTILLA-1` o `-2` todavía se precarga: el texto libre se conserva
como observación, la precarga advierte `MOTIVE_CONDITIONS_PENDING` y el envío
exige seleccionar las condiciones en el formulario. La referencia conserva su
versión de plantilla.

Detalle y PDF: muestran el motivo, las condiciones, la especificación de
«Otro» y las observaciones.

### Fuera del alcance de esta parte

No se modificaron otros catálogos de motivos, alergias alimentarias, motivos
de desarrollo o salud, factores del análisis situacional, sesiones,
valoración, prioridad, seguimiento, traslados, cálculos nutricionales,
criterios de posibles referencias, reportería, asistente de datos,
autenticación, roles ni el selector de disciplinas (tratado en la parte 3,
CP-05). No se agregaron indicadores ni gráficos de condiciones.

## Parte 3. Varias disciplinas en una atención individual

### CP-05. Disciplinas de la atención individual

Una atención individual puede tener una o varias disciplinas del catálogo
institucional `DISCIPLINA`. Una atención realizada en conjunto, por ejemplo por
Nutrición y Psicología, se registra una sola vez con dos disciplinas; no son
dos atenciones.

Reglas:

- Hay que marcar al menos una disciplina. La interfaz usa casillas, como la
  atención grupal, y muestra cuántas están marcadas.
- El API rechaza en `POST /api/atenciones/individuales`: lista vacía o
  ausente, valor que no es lista, disciplina repetida, identificador inválido,
  disciplina fuera del catálogo vigente (incluido un ítem de otro catálogo) y
  el campo anterior `disciplinaId`.
- La atención y sus disciplinas se escriben en una sola transacción, con el
  caso activo bloqueado. Si una disciplina falla, no queda la atención.
- Permisos y ámbito no cambian: solo Oficina Local registra, y solo sobre
  casos activos de su oficina.
- Edición: una atención registrada no se modifica. La aplicación no tiene
  `UPDATE` sobre `ate_individual` y la especificación deja la corrección
  posterior en `NEEDS_VALIDATION`. Agregar o quitar disciplinas solo es
  posible antes de registrar, en el formulario.

Persistencia: migración `116_atencion_individual_disciplinas`. Crea
`dbo.ate_individual_disciplina` (PK atención y disciplina, FK compuesta a
`cat_item`, CHECK del catálogo), copia la disciplina de cada atención
histórica y retira de `ate_individual` las columnas `disciplina_item_id` y
`disciplina_catalogo`. Se retiraron, en lugar de conservarlas, porque la
aplicación no puede actualizar `ate_individual`: una copia de la disciplina
quedaría desincronizada y habría dos fuentes de verdad. Permisos de la
aplicación en `security/110_grant_atencion_individual_disciplina_to_app.sql`.
No modifica `SIDINACC_LOCAL`.

Atenciones históricas: conservan su única disciplina en la tabla nueva. Los
totales de atenciones no cambiaron con la migración.

Conteo y reportería:

- Una atención con tres disciplinas cuenta como una atención, una persona
  atendida y un caso atendido. Las disciplinas no multiplican los totales.
- El filtro de disciplina de reportería incluye la atención si una de sus
  disciplinas coincide. En un desglose por disciplina la suma de las
  categorías puede superar el total de atenciones únicas.
- El expediente, la línea de tiempo y el PDF del expediente muestran las
  disciplinas de cada atención. La línea de tiempo sigue con un evento por
  atención.

Asistente de datos: el grafo, la matriz de autorización y la capa semántica
incluyen `ate_individual_disciplina`. Para contar atenciones por disciplina se
usa `COUNT(DISTINCT atencion_individual_id)`.

### Fuera del alcance de esta parte

No cambiaron la atención grupal, las sesiones, el plan, la valoración, la
programación, los catálogos, los permisos ni las fórmulas de reportería. No se
agregaron indicadores nuevos por disciplina.
