# Guía de pruebas de extremo a extremo

Autora: Sarah Priscilla Quesada Chaves.
Fecha: 2026-11-30.

Estas pruebas usan la aplicación en `http://127.0.0.1:5174`, la API en
`http://127.0.0.1:4000` y SQL Server local. No sustituyen el backend por
simulacros. Los datos son sintéticos (`SYN-*` e identidades `dev-*`).

## Antes de ejecutar

1. `docker start sidinacc-local-sql`
2. API y web de desarrollo ya levantadas (`npm run dev`).
3. Abrir la aplicación como `http://127.0.0.1:5174`, no como `localhost`.
4. Chrome disponible para `channel: 'chrome'`.

La configuración funcional no arranca esos procesos.

## Comandos

Desde la raíz del repositorio:

| Comando | Uso |
| --- | --- |
| `npm run test:e2e` | Todas las pruebas funcionales de navegador |
| `npm run test:e2e:referencias` | Referencias, Posibles referencias y sus recorridos |
| `npm run test:e2e:informes` | Informes de los cuatro ámbitos |
| `npm run test:e2e:rapida` | Regresión corta de Referencias |
| `npm run test:e2e:ui` | Playwright UI Mode |
| `npm run test:e2e:reporte` | Abre el reporte HTML de la corrida funcional |
| `npm run test:visual` | Regresión visual con API simulada; no acredita el backend |

La corrida funcional deja el reporte en
`.local/playwright/funcional/report` y las trazas de fallo en
`.local/playwright/funcional/results`. Esa carpeta es local y no se versiona.

Para inspeccionar una traza:

`npx playwright show-trace .local/playwright/funcional/results/<carpeta>/trace.zip`

## Aislamiento

Las corridas nuevas de Referencias usan consecutivos del rango 860–889 y
borradores marcados por ese consecutivo. La limpieza de referencias enviadas
sigue en `scripts/retirar-residuo-referencia-prueba.js` y solo retira el
manifiesto de la corrida. No borra datos de demostración ni ejecuta
operaciones destructivas generales.

## Mantenimiento

- Preferir `getByRole` y `getByLabel`.
- No agregar esperas arbitrarias ni dependencias entre pruebas.
- Un defecto confirmado conserva su prueba de regresión.
- Lo que una prueba unitaria o de API ya acredita no se duplica en el
  navegador salvo que el recorrido de la interfaz aporte una comprobación
  distinta.
- La matriz vigente es `docs/testing/MATRIZ_COBERTURA_FUNCIONAL.md`.

## Pendiente institucional

La descarga posterior de un informe analítico conserva los gráficos
emitidos solo si la base tiene la migración
`113_informe_imagen_visualizacion`. Los informes anteriores no se
reconstruyen con imágenes.

El envío de referencias nuevas requiere la migración
`114_referencia_contexto_riesgo` y `115_referencia_condiciones_motivo`.
Los recorridos de referencias documentan las tres categorías de riesgo con
«Ninguno identificado» y, al marcar «Condición de malnutrición», eligen
«Bajo peso». TC-REF-011 comprueba además que la condición es obligatoria,
el conteo «2 seleccionadas» y que plegar la lista conserva la selección.

La atención individual requiere la migración `116_atencion_individual_disciplinas`.
`expediente-critico.spec.js` registra una atención con Nutrición y Psicología,
comprueba en SQL una fila en `ate_individual` y dos en `ate_individual_disciplina`
y que el expediente muestre «Nutrición, Psicología.» (CP-05).

La sesión productiva de SIDINACC, la detección automática de Posibles
referencias y la plantilla gráfica oficial siguen en `NEEDS_VALIDATION`.
Estas pruebas no las acreditan.
