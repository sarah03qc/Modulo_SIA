# Registro local posterior a la especificación v0.8

Autora: Sarah Priscilla Quesada Chaves.
Fecha: 2026-12-03.

Este registro no sustituye `docs/functional/FUNCTIONAL_SPEC_v0.8.md`
ni `docs/functional/USE_CASES_v0.8.md`. Conserva decisiones confirmadas
después de la v0.8 para sincronizarlas después con Confluence.
No se modificó Confluence. Donde una decisión de este registro contradice
un párrafo de la v0.8 o del registro 0004, prevalece este registro.

## Decisiones cerradas

1. Posibles referencias.
   Una alerta con caso activo de Atención Interdisciplinaria no genera una
   posible referencia. Sin caso activo, puede sugerirse aunque existan
   referencias anteriores o casos cerrados. No se clasifica recaída,
   condición persistente ni condición nueva. Los antecedentes no bloquean
   de forma permanente. Se mantiene la prevención del mismo evento de
   detección, de otra sugerencia equivalente pendiente y de una referencia
   formal en `PENDIENTE_REVISION` de la misma persona y establecimiento.
   Las fuentes, códigos y equivalencias productivas siguen con UTIC.

2. Actividades educativas y comunitarias.
   El alcance es solo la intervención asociada a Atención Interdisciplinaria.
   No se registran participantes sin caso activo. Se retira del alcance
   vigente la necesidad de RF-074 de incorporar personas sin caso. No hay
   módulo independiente de actividades comunitarias. Talleres, charlas y
   actividades educativas se registran como atención grupal. La asistencia
   efectiva queda en el historial y cuenta como atención. Quien no asistió
   no cuenta como persona atendida.

3. Consulta de Región y Nacional.
   El perfil autorizado consulta el expediente de su ámbito: caso,
   referencias asociadas en el resumen del caso, valoraciones, factores,
   planes y versiones, atenciones individuales y grupales, seguimientos
   visibles en el expediente, programación asociada, coordinaciones,
   documentos, historial, y motivos de traslado o cierre. La delimitación
   territorial se conserva. No se conceden apertura, modificación, traslado,
   cierre ni eliminación. La descarga del documento y del PDF del expediente
   usa el mismo ámbito. La asignación productiva de perfiles sigue con UTIC.

4. HU-030.
   Se retira por redundancia. La exportación y descarga del expediente
   individual ya están en HU-025, RF-055 y CU-13. No se elimina
   `doc_reporte_caso` ni su ruta histórica. La Reportería de los cuatro
   ámbitos y el PDF del expediente no cambian.

5. Documentos y coordinaciones interinstitucionales.
   Siguen siendo flexibles. El documento admite nombre descriptivo y texto
   libre, sin plantilla institucional no definida. Se conservan formato,
   tamaño, contenido, almacenamiento, duplicado por SHA-256, autorización
   y vínculo con el expediente.
   La denominación visible es «Coordinaciones interinstitucionales».
   Corresponde al registro y la trazabilidad de gestiones, referencias y
   contra-referencias asociadas al expediente individual. Registra
   institución, motivo, profesional responsable, fecha, estado e
   información complementaria. Conserva catálogos y texto libre.
   No envía referencias a otras instituciones, no crea integraciones
   externas y no gestiona procesos ajenos al SIA. Los paneles
   experimentales de RISA y denuncias del prototipo permanecen fuera
   del alcance. No se renombran tablas ni endpoints.

6. Administración de catálogos.
   No hay interfaz administrativa ni rol administrador en esta entrega.
   `catalog.manage` está modelada y no forma parte de una función
   disponible. UTIC mantiene los catálogos por procedimientos controlados.
   Los valores ligados a reglas pueden exigir código. Los catálogos de base
   se mantienen con scripts o migraciones incrementales. El texto libre
   cubre valores descriptivos. Se conservan identificadores, integridad,
   historial y desactivación.

## Permanece pendiente

- RN-040. La fórmula implementada se conserva. La ratificación sigue con
  Alina. No es un defecto de esta entrega.
- Auditoría de lecturas sensibles. La definición definitiva espera respuesta
  de UTIC. Se conserva la auditoría actual, incluida `CONSULTA_EXPEDIENTE`.
  No se establece una política general nueva de lecturas.
- Sesión productiva, traducción de perfiles, permisos y ámbitos productivos,
  y contratos de detección de SIDINACC. Responsable: UTIC.

## Ampliación futura

Sugerir factores de riesgo y protección a partir de información
institucional queda fuera de esta entrega. No es un defecto pendiente.
La selección profesional y el cálculo de prioridad de RN-009 se conservan.
La sugerencia automática es una propuesta exploratoria, sujeta a
validación institucional antes de cualquier diseño.

## Evidencia que ya cumplía y no se reimplementó

- El registro grupal rechaza un caso que no está activo y guarda `asistio`.
  Los conteos efectivos usan asistencia confirmada.
- Documentos y coordinaciones ya aceptan texto libre cuando no hay ítem
  de catálogo.
- El PDF del expediente y la Reportería de los cuatro ámbitos se conservan.
- La fórmula de RN-040 no se modificó.
