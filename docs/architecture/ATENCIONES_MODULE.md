# Módulo de atenciones

Historias HU-036 (atención individual) y HU-037 (atención grupal). Caso de uso CU-24. Decisión de cierre CP-05: `docs/decisions/0006-reunion-validacion-diciembre-2026.md`, parte 3.

## Capas

`apps/api/src/modules/atenciones/`

| Pieza | Responsabilidad |
| --- | --- |
| `rutas-atenciones.js` | HTTP. Exige `attention.write` y nivel Oficina Local |
| `validacion-atenciones.js` | DTO. Fechas, textos, listas de disciplinas y participantes |
| `servicio-atenciones.js` | Ámbito, caso activo, catálogo vigente, responsable de la sesión |
| `repositorio-atenciones.js` | SQL parametrizado y transacciones de registro |

Solo Oficina Local registra atenciones, sobre casos activos de su oficina. Establecimiento, Región y Nacional reciben `403`. Un caso de otra oficina responde `404`. Una atención registrada no se edita: la aplicación no tiene `UPDATE` sobre `ate_individual`, y la corrección posterior sigue en `NEEDS_VALIDATION`.

## API

Prefijo `/api/atenciones`.

| Método y ruta | Efecto |
| --- | --- |
| `GET /catalogos` | Disciplinas, estrategias y tipos vigentes |
| `GET /casos/:casoId` | Confirma que el caso está activo y en el ámbito |
| `POST /individuales` | Registra una atención individual |
| `POST /grupales` | Registra una actividad grupal con sus participantes |

### `POST /individuales` (CP-05)

```json
{
  "casoId": 1,
  "fechaAtencion": "2026-12-18",
  "disciplinas": [39, 40],
  "estrategiaId": 2,
  "estrategiaOtraTexto": null,
  "acciones": "...",
  "recomendaciones": "...",
  "proximaAccion": null,
  "fechaProxima": null
}
```

`disciplinas` es una lista de `cat_item_id` del catálogo `DISCIPLINA` vigente, con al menos uno y como máximo doce, sin repetir. El campo anterior `disciplinaId` se rechaza. Respuestas `400`:

| Caso | Mensaje |
| --- | --- |
| Lista vacía o ausente | Seleccione al menos una disciplina. |
| Valor que no es lista | Las disciplinas deben enviarse como lista. |
| Disciplina repetida | Una disciplina no puede repetirse en la misma atención. |
| Identificador inválido | El dato disciplina no es válido. |
| Ítem fuera del catálogo vigente | Una disciplina no pertenece al catálogo vigente. |
| Campo `disciplinaId` | Las disciplinas se envían en la lista «disciplinas». |

La respuesta `201` incluye `atencionId` y `disciplinas` como lista de `{ itemId, codigo, etiqueta }`. La atención, sus disciplinas y el evento de auditoría se insertan en una transacción, con el caso bloqueado y comprobado como `ACTIVO`.

### Lectura

`GET /api/proceso/casos/:casoId` devuelve cada atención individual con `disciplinas` (`itemId`, `codigo`, `etiqueta`), en el orden del catálogo. La línea de tiempo tiene un evento por atención. El PDF del expediente (`GET /api/ciclo/casos/:casoId/exportacion`) agrega «Disciplinas: A, B.» a cada atención.

## Persistencia

`ate_individual` guarda la atención; `ate_individual_disciplina` (migración 116) guarda una fila por disciplina. La atención grupal usa `ate_grupal_disciplina` con el mismo patrón. El detalle está en `docs/architecture/database-design/current/DATABASE_DESIGN_SELECTED.md`, sección 10.

## Conteos

Una atención con varias disciplinas es una atención, una persona y un caso atendidos. La reportería lee las disciplinas aparte y las agrupa por atención, así que el `JOIN` no multiplica los totales. El filtro de disciplina incluye la atención si una de sus disciplinas coincide; por eso la suma de las atenciones por disciplina puede superar el total de atenciones únicas. En SQL, contar con `COUNT(DISTINCT atencion_individual_id)` cuando se une con `ate_individual_disciplina`.

## Interfaz

`apps/web/src/funcionalidades/atenciones/AtencionesPagina.jsx`. La atención individual usa un grupo de casillas «Disciplinas participantes» con el conteo de seleccionadas. Sin disciplina, el formulario no envía y marca el grupo. Una captura guardada antes de CP-05, con una sola disciplina, se restaura como lista. El expediente (`ExpedienteOperativo.jsx`) muestra las disciplinas antes de las acciones.

## Pruebas

- API: `apps/api/tests/atenciones-disciplinas.test.js`, `atenciones-servicio.test.js`, `reporteria-corte.test.js`.
- Web: `apps/web/tests/atenciones-disciplinas.test.jsx`.
- E2E: `apps/web/tests/e2e/expediente-critico.spec.js` registra una atención con Nutrición y Psicología y la contrasta en SQL.
