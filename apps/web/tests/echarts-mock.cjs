/*
 * Autora y responsable del proyecto: Sarah Priscilla Quesada Chaves.
 * Creación: 2026-11-18.
 * Jest no ejecuta el ESM de ECharts. La tabla equivalente se prueba sin el motor.
 */
'use strict';

function init() {
  return {
    setOption() {},
    resize() {},
    dispose() {},
    getDataURL() {
      return 'data:image/png;base64,iVBORw0KGgo=';
    }
  };
}

function use() {}

class Grafico {}
class Componente {}
class Renderizador {}

module.exports = {
  init,
  use,
  BarChart: Grafico,
  LineChart: Grafico,
  PieChart: Grafico,
  AriaComponent: Componente,
  GridComponent: Componente,
  LegendComponent: Componente,
  TooltipComponent: Componente,
  SVGRenderer: Renderizador,
  CanvasRenderer: Renderizador
};
