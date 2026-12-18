# SIA_CENCINAI — diseño físico SQL Server

Scripts de la base de desarrollo. La ejecución local quedó registrada en `docs/DEPLOYMENT_REPORT.md`.
Estos archivos no modifican `SIDINACC_LOCAL`.

## Qué hay

| Carpeta | Contenido |
| --- | --- |
| `migrations/` | Once scripts ordenados, de la base vacía a las FK circulares, la clave del informe y los permisos. |
| `seeds/010_confirmed_catalogs.sql` | Catálogos confirmados y las nueve filas de RN-009. |
| `seeds/020_synthetic_dataset.sql` | Expediente pequeño para las pruebas funcionales. No es semilla productiva. |
| `seeds/030_synthetic_scale.sql` | Generador reproducible `small` / `medium` / `large`. Lee identificadores `SYN-` y no escribe en `SIDINACC_LOCAL`. |
| `seeds/040_territorial_coverage.sql` | Pase posterior: un caso sintético por establecimiento activo que ya tiene personas elegibles y ningún caso. No inventa personas. |
| `seeds/054_corregir_demostracion_servicios.sql` | Corrección puntual de desarrollo: servicios de relleno en `ref_contexto` y etiqueta del tipo de atención grupal. |
| `tests/` | Validación de catálogo, integridad, transacciones, reportería y concurrencia. |
| `queries/` | Consultas de las visualizaciones y conciliaciones. |
| `docs/` | Diseño, migraciones, transacciones, seguridad, pruebas y huecos. |
| `pending/` | Scripts 100, 101 y 102 del catálogo. En el repositorio `@permitir` queda en 0. |

## Orden de ejecución futura

Solo con autorización explícita, en una instancia que no sea institucional:

1. `migrations/001_database_prerequisites.sql`
2. `migrations/010_core_schema.sql`
3. `migrations/020_catalogs_and_configuration.sql`
4. `migrations/030_references.sql`
5. `migrations/040_sessions_and_assessments.sql`
6. `migrations/050_cases_and_plans.sql`
7. `migrations/060_attentions_and_scheduling.sql`
8. `migrations/070_documents_and_reporting.sql`
9. `migrations/071_informe_clave_unica.sql`
10. `migrations/080_audit_and_security.sql`
11. `migrations/090_constraints_and_indexes.sql`
12. `seeds/010_confirmed_catalogs.sql` después de cambiar `@permitir` a 1
13. `seeds/020_synthetic_dataset.sql` después de cambiar `@permitir_sintetico` a 1, solo en desarrollo
14. `seeds/030_synthetic_scale.sql` en desarrollo, con `@permitir_escala = 1`, semilla fija y `@escala` en `small`, luego `medium`, luego `large`
15. `seeds/040_territorial_coverage.sql` en desarrollo, con `@permitir_cobertura = 1` y la misma semilla, solo si la auditoría muestra establecimientos activos elegibles sin caso
16. `seeds/054_corregir_demostracion_servicios.sql` en desarrollo, con `@permitir = 1`, después de corregir `SIDINACC_LOCAL` con `maintenance/100_corregir_servicios_periodos.sql`: recalcula los servicios guardados en las referencias sintéticas y retira la etiqueta «Tipo sintetico de taller»
17. Pruebas, en el orden de `docs/TEST_PLAN.md`

Cada archivo de migración es una invocación aparte. `001` crea la base; el resto empieza con `USE SIA_CENCINAI`.

Las migraciones incrementales `110` a `116` se ejecutan en orden después de la cadena
anterior. `114_referencia_contexto_riesgo` agrega a `ref_contexto` el estado de
documentación de las tres categorías de riesgo (CP-02). Solo agrega columnas `NULL`
y no modifica referencias existentes. La API la necesita para enviar referencias nuevas.
`115_referencia_condiciones_motivo` crea `ref_motivo_condicion` para las condiciones de
malnutrición y necesidades especiales (CP-03 y CP-04). Exige la 114, no modifica filas
existentes y va seguida de `security/100_grant_referencia_condiciones_to_app.sql`.
La API la necesita para enviar referencias con esos motivos. Se ejecuta después de un
respaldo de la base.
`116_atencion_individual_disciplinas` crea `ate_individual_disciplina` (varias disciplinas
por atención individual, CP-05), copia la disciplina de cada atención histórica y retira
`ate_individual.disciplina_item_id` y `disciplina_catalogo`. Exige la 115 y va seguida de
`security/110_grant_atencion_individual_disciplina_to_app.sql`. Las semillas sintéticas 020,
030, 040 y 051 escriben las columnas retiradas: en un ambiente nuevo se ejecutan antes de la
116. Se ejecuta después de un respaldo verificado de la base.

En la base local de desarrollo ya se aplicaron los scripts `pending/100`, `101` y `102`.
No forman parte de la cadena `001` a `090` y no se vuelven a ejecutar con las semillas.
El catálogo vigente de motivos tiene 20 ítems. El instrumento de valoración vigente es la
versión 2, con 9 categorías y 74 factores. La versión 1 queda histórica.

Ejemplo, no ejecutado en este diseño:

```text
sqlcmd -S <instancia-aislada> -E -b -I -i database/sia-cencinai/migrations/001_database_prerequisites.sql
```

`-b` detiene el lote ante un error. `-I` activa `QUOTED_IDENTIFIER`, necesario para los índices filtrados.

## Qué no hace esta carpeta

- No abre una conexión.
- No ejecuta `CREATE DATABASE`, `CREATE TABLE` ni semillas.
- No contiene contraseñas, usuarios de Windows ni cadenas de producción.
- No crea tablas `CAF_*` ni `RCS_*`.
- No crea una FK hacia `SIDINACC_LOCAL`.
- No asigna establecimientos autorizados. Eso sigue en el servicio.

El detalle físico está en `docs/PHYSICAL_DESIGN.md`.
