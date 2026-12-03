/*
 * Autora y responsable del proyecto: Sarah Priscilla Quesada Chaves.
 * Creación: 2026-11-27.
 * Reproduce en lienzo las mismas opciones que Reportería muestra en pantalla.
 */
import { init, use as registrarECharts } from 'echarts/core';
import { BarChart, PieChart } from 'echarts/charts';
import {
  GridComponent,
  LegendComponent,
  TooltipComponent
} from 'echarts/components';
import { CanvasRenderer } from 'echarts/renderers';
import { PrepararGrafico } from './GraficosReporteria';

registrarECharts([
  BarChart,
  PieChart,
  GridComponent,
  LegendComponent,
  TooltipComponent,
  CanvasRenderer
]);

export function CapturarGraficos(visualizaciones) {
  const graficos = [];
  for (const visualizacion of visualizaciones) {
    const preparado = PrepararGrafico(visualizacion);
    if (!preparado) {
      continue;
    }
    const lienzo = document.createElement('div');
    lienzo.style.position = 'fixed';
    lienzo.style.left = '-12000px';
    lienzo.style.top = '0';
    lienzo.style.width = `${preparado.ancho}px`;
    lienzo.style.height = `${preparado.altura}px`;
    document.body.appendChild(lienzo);
    const grafico = init(lienzo, null, {
      renderer: 'canvas',
      width: preparado.ancho,
      height: preparado.altura
    });
    grafico.setOption({
      ...preparado.opciones,
      animation: false,
      textStyle: { fontFamily: 'Arial, Helvetica, sans-serif' }
    });
    const direccion = grafico.getDataURL({
      type: 'png',
      pixelRatio: 2,
      backgroundColor: '#ffffff'
    });
    grafico.dispose();
    lienzo.remove();
    graficos.push({
      numero: visualizacion.numero,
      imagen: direccion.slice(direccion.indexOf(',') + 1)
    });
  }
  return graficos;
}
