/*
 * Autora y responsable del proyecto: Sarah Priscilla Quesada Chaves.
 * Creación: 2026-12-12. Paso 8.2: gráfico o tabla de una respuesta del Asistente de datos.
 *
 * Alternar entre gráfico y tabla, o entre tipos compatibles, es local: no llama a la API, al
 * modelo ni vuelve a ejecutar SQL. Solo se ofrecen los tipos que el servidor declaró compatibles.
 * Si el gráfico no puede construirse, se muestra la tabla.
 */
import { useMemo } from 'react';
import { GraficoECharts } from '../../componentes/visualizacion/GraficoECharts';
import { AlturaGrafico, NOMBRES_TIPO, OpcionesVisualizacion } from './visualizacion';

export default function VisualizacionResultado({ especificacion, tabla, vista, alCambiarVista, tablaRenderizada, titulo }) {
  const modo = vista && vista.modo ? vista.modo : (especificacion.initial_view === 'table' ? 'tabla' : 'grafico');
  const tipo = vista && vista.tipo && especificacion.alternatives.includes(vista.tipo) ? vista.tipo : especificacion.type;
  const construido = useMemo(() => {
    try {
      return { opciones: OpcionesVisualizacion(especificacion, tabla.display, tipo), error: null };
    } catch (error) {
      return { opciones: null, error };
    }
  }, [especificacion, tabla, tipo]);
  const fallo = Boolean(construido.error);
  const altura = AlturaGrafico(especificacion, tipo);   // más de 28rem: el marco se desplaza verticalmente
  const mostrarGrafico = modo === 'grafico' && !fallo;
  const n = especificacion.layout === 'pivot' ? especificacion.category.order.length : especificacion.row_indices.length;
  const descripcion = `${especificacion.title}. Gráfico de ${NOMBRES_TIPO[tipo].toLowerCase()} con ${n} categorías; `
    + 'los mismos datos están disponibles en la vista de tabla.';

  return (
    <div className="asistente-datos-visual">
      <div className="asistente-datos-visual-controles">
        <div className="asistente-datos-alternar" role="group" aria-label={`Presentación de: ${titulo}`}>
          <button type="button" aria-pressed={mostrarGrafico} disabled={fallo}
            onClick={() => alCambiarVista({ modo: 'grafico', tipo })}>Gráfico</button>
          <button type="button" aria-pressed={!mostrarGrafico}
            onClick={() => alCambiarVista({ modo: 'tabla', tipo })}>Tabla</button>
        </div>
        {mostrarGrafico && especificacion.alternatives.length > 1 ? (
          <label className="asistente-datos-tipo">
            <span>Tipo</span>
            <select value={tipo} onChange={(evento) => alCambiarVista({ modo: 'grafico', tipo: evento.target.value })}>
              {especificacion.alternatives.map((t) => <option key={t} value={t}>{NOMBRES_TIPO[t]}</option>)}
            </select>
          </label>
        ) : null}
      </div>
      {especificacion.requested_rejected ? (
        <p className="asistente-datos-visual-aviso">{especificacion.requested_rejected.message}</p>
      ) : null}
      {fallo && modo === 'grafico' ? (
        <p className="asistente-datos-visual-aviso">No fue posible dibujar el gráfico; se muestra la tabla con los mismos datos.</p>
      ) : null}
      {mostrarGrafico ? (
        <figure className="asistente-datos-grafico">
          <figcaption>{especificacion.title}</figcaption>
          <div className={`asistente-datos-grafico-marco${parseFloat(altura) > 28 ? ' desplazable' : ''}`}>
            <GraficoECharts descripcion={descripcion} opciones={construido.opciones} altura={altura} />
          </div>
          {especificacion.notes.length ? (
            <ul className="asistente-datos-grafico-notas">
              {especificacion.notes.map((nota) => <li key={nota}>{nota}</li>)}
            </ul>
          ) : null}
          <p className="asistente-datos-grafico-pie">
            {especificacion.is_partial ? 'Resultado parcial. ' : ''}{tabla.caption}
          </p>
        </figure>
      ) : tablaRenderizada}
    </div>
  );
}
