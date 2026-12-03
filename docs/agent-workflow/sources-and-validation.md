# Fuentes y pendientes — 2026-10-15

Fuente de este bootstrap: solicitud adjunta del usuario del 2026-10-15.
Es una decisión de configuración, no una especificación funcional del producto.
HU/RF/CU/RN/RNF del bootstrap: NOT_APPLICABLE; no se inventan identificadores.

La solicitud actual actualiza expresamente el orden previo de AGENTS.md:
fuente institucional confirmada → especificación funcional vigente → decisiones
aprobadas → implementación → suposiciones técnicas. Se alinea AGENTS.md y
las instrucciones activas. Una contradicción real entre fuentes exige
NEEDS_VALIDATION, evidencia, impacto y alternativas reversibles; no se resuelve
solo por aplicar esta jerarquía.

Los ámbitos Establecimiento → Oficina Local → Región → Nivel Nacional y la
prohibición de asignación paralela de establecimientos provienen de la solicitud.
No se han acreditado aún contra documentos institucionales del repositorio.

## Fuentes funcionales vigentes — sincronización 2026-11-25

- `docs/functional/FUNCTIONAL_SPEC_v0.8.md`: HU, RF, RN, RNF, alcance y trazabilidad.
- `docs/functional/USE_CASES_v0.8.md`: índice y flujos CU-01 a CU-38.
- Fuente principal: Confluence, página 23330817, «Historias de Usuario y
  Requerimientos», versión funcional 0.8 del 2026-11-24, snapshot `d1:19118`.
  Consulta de solo lectura mediante MCP el 2026-11-25.
- La solicitud del proyecto y el plan consolidado del 24/11 aprueban las
  funcionalidades implementadas, incluida Reportería de Establecimiento y los
  informes de los cuatro ámbitos. No acreditan autenticación productiva,
  contratos de sesión, traducción de perfiles ni asignación productiva de
  permisos/ámbitos, sujetos a UTIC; tampoco integración clínica productiva de
  la detección sintética. RN-040 conserva su definición operativa provisional.

Los registros siguientes conservan el contexto del bootstrap y de la
consolidación del 06/11. Las actualizaciones expresas posteriores prevalecen
sin borrar el historial ni reutilizar identificadores.

## NEEDS_VALIDATION — registro de bootstrap del 2026-10-15

- NV-01: el bootstrap registró docs/functional y docs/institutional vacíos.
  La ausencia de fuente funcional local queda superada por los dos documentos
  v0.8 indicados arriba. Los instrumentos y validaciones institucionales aún
  pendientes conservan su estado en la especificación; no se presumen resueltos.
- NV-02: faltan perfiles, permisos y contratos SIDINACC/CAH; no inferir acceso,
  fallback permisivo ni mecanismo de asignación de establecimientos.
- NV-03: faltan manual de identidad, permiso de logo, paleta y tokens aprobados.
  No crear identidad institucional por inferencia.
- NV-04: falta fuente institucional de WCAG 2.2 AA; la solicitud fija objetivo
  de revisión, no certifica adopción ni cumplimiento del producto.
- NV-05: no hay stack ni comandos de compilación/lint/tests aprobados;
  documentarlos con la futura decisión técnica. No seleccionar SQL Server u
  otra tecnología como decisión aprobada solo porque aparezca en un rol.
- NV-06: descubrimiento real en la versión instalada de Cursor pendiente de
  revisión humana en Customize. Validación estática no prueba carga en runtime.

## NEEDS_VALIDATION — autorización interna, 2026-11-06

La consolidación no cierra estos puntos. El comportamiento entregado los deja
denegados o sin mecanismo, no los resuelve por suposición.

- NV-AUTH-01: mecanismo de sesión SIDINACC, formato de credencial, identificador
  de usuario y lugar del que se leen perfil y establecimientos. Responsable: UTIC.
- NV-AUTH-02: correspondencia entre un perfil institucional y un rol interno de
  SIA. El adaptador rechaza una fuente distinta del registro sintético.
- NV-AUTH-03: si una misma persona puede tener roles de distinto nivel y cómo se
  consulta la unión de esos ámbitos. Hoy esa combinación responde 403.
- NV-AUTH-04: si dos oficinas o dos regiones del mismo rol se consultan juntas.
  Hoy tampoco se colapsan en una sola consulta.
- NV-AUTH-05: si Regional y Nacional ven valoración, riesgo, protección, plan,
  atenciones y documentos al consultar casos. Hoy esos campos se retiran.
- NV-AUTH-07: pendiente histórico de Reportería de Establecimiento, cerrado en
  su alcance funcional por la aprobación del 24/11/2026 indicada abajo.
- NV-AUTH-08: operaciones concretas de ACT-07. `catalog.manage` existe y ningún
  rol interno la tiene.
- NV-AUTH-09: exportación masiva de RF-020. La capacidad `reporting.export`
  está declarada para Oficina Local, Región y Nacional, y no tiene ruta.

Responsable de cierre: revisión humana institucional/técnica según tema.
Cada cierre debe añadir fuente, versión, decisión y alcance afectado; no basta
cambiar una etiqueta. Estos pendientes no impiden completar infraestructura.

## Decisión funcional — actores de Oficina Local, 2026-11-06

NV-AUTH-06 queda cerrado. No se reutiliza ese identificador.

Aclaración del proyecto: ACT-02, ACT-03 y ACT-04 comparten las mismas
capacidades y permisos en SIA-CENCINAI. ACT-03 es el equipo formado por esos
profesionales, no un rol adicional. La jefatura, ACT-04, no recibe permisos
distintos por su liderazgo. El rol interno sigue siendo `OFICINA_LOCAL`.

Fuente: aclaración funcional del 2026-11-06. Registro:
`docs/decisions/0003-local-office-actors.md`. Alcance: autorización del módulo.
No cierra la integración con UTIC ni los demás NV-AUTH.

## Decisión funcional — Reportería e informes, 2026-11-24

NV-AUTH-07 queda cerrado para Reportería de Establecimiento. No se reutiliza
el identificador. Fuente: solicitud expresa del proyecto y Confluence v0.8,
página 23330817, secciones 5.1, 15 y 18; sincronización local del 2026-11-25.

Establecimiento dispone de siete visualizaciones sobre sus referencias:
Referencias enviadas, Pendientes de revisión, Admitidas, No requiere A.I.,
Posibles referencias pendientes, Motivos de referencia y Referencias por mes.
Puede generar informe analítico autorizado, al igual que Oficina Local,
Regional y Nacional. No recibe KPI de cobertura, el catálogo principal de
casos/atenciones ni consolidación tabular. El informe exige al menos cinco
visualizaciones autorizadas y disponibles, hasta siete o doce según catálogo,
y análisis humano obligatorio. HU-050, RF-086, RF-128 a RF-131, RN-041 y CU-38.

Esta aprobación funcional no cierra la asignación productiva de permisos y
ámbitos ni los contratos de identidad con UTIC. RN-040 sigue provisional.

## Decisiones posteriores a la v0.8 — 2026-12-03

Fuente: resolución de decisiones funcionales de esa fecha. Registro:
`docs/decisions/0005-decisiones-cierre-funcional.md`. No sustituye la
especificación v0.8 ni cierra la sincronización con Confluence.

Quedan cerrados como defectos o alcance de esta entrega:

- NV-AUTH-05, en el producto local: Región y Nacional consultan el
  expediente integral de su ámbito, sin permisos de modificación.
  La asignación productiva de perfiles sigue con UTIC.
- La necesidad de RF-074 de registrar participantes sin caso activo.
- HU-030 como reporte individual independiente. La cubre la descarga del
  expediente de HU-025, RF-055 y CU-13.
- La sugerencia automática de factores. Pasa a propuesta exploratoria.
- `catalog.manage` como función administrativa disponible. NV-AUTH-08 no
  abre una pantalla ni un rol nuevo. El mantenimiento técnico queda en UTIC.

Siguen abiertos: RN-040, pendiente de ratificación con Alina; la política
general de auditoría de lecturas sensibles, pendiente de UTIC; NV-AUTH-01 a
NV-AUTH-04 y los contratos productivos de sesión, perfiles y detección.

## Referencias técnicas consultadas

- https://cursor.com/docs/rules — Project Rules y frontmatter.
- https://cursor.com/docs/subagents — agentes de proyecto y metadatos.
- https://cursor.com/docs/skills — ambas raíces de skills, búsqueda recursiva,
  name coincidente con carpeta y description.

Consulta: 2026-10-15. No son fuentes de reglas institucionales.
