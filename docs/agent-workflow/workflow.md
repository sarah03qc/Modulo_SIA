# Workflow supervisado

Leer AGENTS.md y sources-and-validation.md. Un agente tiene un objetivo técnico
concreto y archivos propios por iteración. No revertir trabajo ajeno; coordinar
contratos antes de cambiar otra capa. Los roles están en .cursor/agents/.

Fuentes funcionales locales vigentes: `docs/functional/FUNCTIONAL_SPEC_v0.8.md`
(secciones 1–9 y 11–21) y `docs/functional/USE_CASES_v0.8.md` (sección 10).
Ambas corresponden a Confluence v0.8, página 23330817, consultada el 2026-11-25.
Las menciones explícitamente históricas de v0.7 conservan su contexto y no
prevalecen sobre v0.8. La aprobación de funcionalidades implementadas conserva
las excepciones de integración productiva/UTIC y RN-040 provisional.

1. REQUIREMENT REFINEMENT: A-01 localiza fuente y HU/RF/CU, RN/RNF,
   criterios y conflictos. Ejecutar Gate 1 antes de implementar.
2. TECHNICAL PLANNING: A-00 + A-02 acotan archivos, dependencias, riesgos,
   contratos, pruebas y decisiones reversibles. Usar templates/task.md.
3. IMPLEMENTATION: delegar solo etapas pertinentes a Data, Backend, Frontend
   e Integration. Omitir las irrelevantes con motivo. Entregar templates/handoff.md.
4. QA: A-08 verifica criterios, bordes, errores, permisos y regresión de forma
   adversarial. No modifica implementación para pasar pruebas. Gate 2.
5. SECURITY REVIEW: A-07 cuando hay permisos, datos sensibles, integraciones
   o cambios relevantes; registrar evidencia o no aplicabilidad justificada.
6. CODE REVIEW: A-09 independiente revisa diff y archivos nuevos, contratos,
   alcance, trazabilidad, datos y pruebas. Hallazgos vuelven al propietario.
7. DOCUMENTATION: A-10 registra estado real, trazabilidad y decisiones.
8. HUMAN REVIEW: Gate 3 prepara evidencia; solo revisión humana acepta la historia.

Para tareas de interfaz, aplicar el [flujo de diseño y verificación visual](visual-ui.md)
con inspección del render y revisión independiente de A-08.

Estados funcionales: CONFIRMADO / DRAFT / PROPOSED / NEEDS_VALIDATION /
EXPLORATORIO / OUT_OF_SCOPE. No confundir con ejecución.
Estados de ejecución: COMPLETED / BLOCKED / NEEDS_CHANGES / NOT_APPLICABLE /
PENDING_USER_APPROVAL / NEEDS_VALIDATION. COMPLETED de una subtarea no es DONE
de una historia. Los veredictos de revisión pueden ser específicos, pero el
handoff siempre usa uno de estos estados y registra hallazgos separados.

No implementar reglas ambiguas: registrar fuentes, conflicto, impacto y opción
reversible en sources-and-validation.md o registro de validación de la historia.
Trabajo útil ajeno al objetivo se reporta OUT_OF_SCOPE y no se ejecuta.

## Descubrimiento y mantenimiento

Rules: .cursor/rules/*.mdc. Agentes: .cursor/agents/*.md.
Skills canónicos: .agents/skills/**/SKILL.md; no duplicar nombres entre raíces.
Las antiguas copias de .cursor/skills quedan como LEGACY.md no ejecutable.
Las skills visuales del frontend están en `apps/web/.agents/skills/`. Usa la
[selección por rol y las rutas de entrada](visual-ui.md#selección-por-rol) al asignar o
realizar trabajo visual. Las configuraciones `.codex/agents/` remiten a este workflow.

Ejecutar `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/validate-agent-infrastructure.ps1`.
En Cursor abrir Customize y comprobar reglas, los once roles y skills por nombre;
invocar refine-requirement sobre una solicitud sintética sin fuente: debe
devolver NEEDS_VALIDATION y no generar producto. Si el cliente no descubre un
artefacto, registrar versión y error, sin inventar soporte ni duplicar carpetas.

