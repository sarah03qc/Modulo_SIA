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
roles. Los catálogos de malnutrición y necesidades especiales y el selector
de disciplinas de las atenciones individuales se tratan en tareas aparte.
