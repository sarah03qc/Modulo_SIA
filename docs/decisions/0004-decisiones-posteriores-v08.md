# Registro local posterior a la especificación v0.8

Autora: Sarah Priscilla Quesada Chaves.
Fecha: 2026-11-27.

Este registro no sustituye `docs/functional/FUNCTIONAL_SPEC_v0.8.md`
ni `docs/functional/USE_CASES_v0.8.md`. Conserva decisiones confirmadas
en el encargo de implementación para sincronizarlas después con Confluence.
No se modificó Confluence.

## Decisiones que deben sincronizarse

1. Seguimiento de Atención Interdisciplinaria.
   Corresponde solo a un caso A.I. activo. Un caso cerrado no se incorpora
   como participante nuevo de una atención ni de una actividad vinculada a
   ese caso. La reapertura sigue el proceso de nueva referencia, valoración
   y nuevo caso. La asistencia incidental sin caso activo no se registra como
   atención A.I. Los registros históricos se conservan. Las actividades
   generales, sin casos asociados, siguen permitidas. La clasificación
   institucional de actividades educativas y comunitarias permanece
   `NEEDS_VALIDATION`.

2. RN-015, reprogramación.
   Reprogramar cambia la fecha vigente, exige motivo y una fecha distinta,
   igual o posterior a hoy, y deja la actividad pendiente de realización.
   No la finaliza ni la cancela. Puede realizarse, cancelarse con motivo o
   reprogramarse otra vez. La fecha original y cada cambio quedan en
   `prog_cambio`.
   Alternativa elegida: conservar `REPROGRAMADA` como estado pendiente,
   junto con `PROGRAMADA`. No hace falta migrar filas ya reprogramadas.
   `REALIZADA` y `CANCELADA` siguen siendo terminales. La agenda, el aviso
   de vencida y los filtros usan la fecha vigente y ese estado operativo.
   Las atenciones efectivas de reportería siguen excluyendo lo programado,
   reprogramado o cancelado.

3. Presentación documental.
   No hay plantilla institucional definitiva. El proyecto usa un formato
   provisional común: encabezado CEN-CINAI, logo existente
   `apps/web/src/activos/logo-cen-cinai.png` (el archivo
   `docs/institutional/Logo_Trans.png` es el mismo recurso), título, ámbito,
   metadatos, secciones y pie para impresión en carta. No se presenta como
   plantilla oficial. El PDF de expediente, generado sin una librería de
   imágenes, lleva el mismo texto institucional y no incrusta el logo.
   Excel solo añade la identificación institucional en los metadatos del
   corte. CSV permanece tabular, sin imágenes.

4. HU-030 / RF-064 / RF-065.
   Generar el reporte no cierra el caso. La generación conserva una
   instantánea reproducible en `doc_reporte_caso.instantanea_json`
   (migración `112_reporte_caso_instantanea`, aplicada el 2026-11-27
   en la instancia local con la cuenta administrativa del contenedor).
   La cuenta `sia_cencinai_app` no altera el esquema. Los reportes
   anteriores, sin instantánea, no se reconstruyen con el expediente
   vigente. La carpeta local `var/documentos-caso/reportes` no es
   persistencia institucional: no se usa para conservar ni recuperar
   la instantánea.

5. HU-045 / RF-081 y HU-046 / RF-082.
   Región consulta actividades de su región. Nacional consulta el ámbito
   nacional autorizado. La consulta es paginada, de solo lectura, con
   filtros jerárquicos y la fecha vigente. Crear, editar, resolver y
   cancelar siguen reservados a Oficina Local. El ámbito se comprueba
   en la API.

6. RNF-003.
   La consulta del expediente registra `CONSULTA` / `CONSULTA_EXPEDIENTE`
   en `aud_evento`, sin contenido clínico. Si la cuenta no puede escribir
   la auditoría, la consulta autorizada no se bloquea por ese permiso.

7. Recuperación de capturas.
   Sesiones y atenciones guardan el formulario no enviado en
   `sessionStorage` del navegador para un error de red o una navegación
   accidental. No se envía ese contenido a la auditoría.

8. Documentos duplicados.
   El mismo contenido, con otra extensión, se reconoce por el hash
   SHA-256 ya usado en la clave de almacenamiento.

9. Catálogos.
   `GET /api/proceso/catalogos/versiones` lista las versiones existentes.
   `catalog.manage` no se concede y no se inventan catálogos.

10. Presentación al usuario y descarga del expediente. 2026-11-27.
    La interfaz y los documentos entregados no explican el desarrollo ni
    la provisionalidad del diseño. Esas notas quedan en esta decisión y en
    la especificación. La pestaña Reportes sale de la vista del caso; la
    descarga documental de esa vista es Exportar expediente. La persistencia
    de `doc_reporte_caso` no se borra. El expediente y el informe analítico
    se entregan en PDF con el logo institucional. El informe incrusta los
    gráficos renderizados con las mismas opciones de Reportería. CSV sigue
    tabular.

## Sin cambio

RN-040 permanece con la fórmula operativa provisional: denominador de
personas únicas con caso activo actual; numerador de ese mismo grupo con
atención efectiva en el año del caso activo, incluida la participación
grupal efectiva; se excluyen atenciones de casos cerrados. Sigue pendiente
de ratificación con Alina.
