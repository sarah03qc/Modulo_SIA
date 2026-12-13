/*
 * Autora y responsable del proyecto: Sarah Priscilla Quesada Chaves.
 * Creación: 2026-12-10. Paso 8: Asistente de datos.
 * Representación de una respuesta del contrato del agente. Sin HTML arbitrario: el texto se
 * convierte en elementos React (párrafos, listas y énfasis).
 * Paso 8.3: menú «Descargar» (PDF y Excel) junto a las acciones de copia, solo si el perfil puede
 * exportar y la respuesta trae su sello de exportación.
 */
import { useState } from 'react';
import VisualizacionResultado from './VisualizacionResultado';
import { MenuDescarga } from './DescargasAsistente';
import { DatosPersonales, TieneTabla, TipoEnPantalla } from './exportacion';
import {
  AgruparNotas, ColumnaNumerica, NombreBase, TablaATsv, TextoPlano, ValorUnico, ValorVisible
} from './presentacion';

// ---- texto ----------------------------------------------------------------------------------
function Enfasis(texto, clave) {
  const partes = [];
  const patron = /\*\*(.+?)\*\*|\*(.+?)\*/g;
  let ultimo = 0;
  let coincidencia;
  let n = 0;
  while ((coincidencia = patron.exec(texto)) !== null) {
    if (coincidencia.index > ultimo) {
      partes.push(texto.slice(ultimo, coincidencia.index));
    }
    partes.push(coincidencia[1] !== undefined
      ? <strong key={`${clave}-${n}`}>{coincidencia[1]}</strong>
      : <em key={`${clave}-${n}`}>{coincidencia[2]}</em>);
    n += 1;
    ultimo = patron.lastIndex;
  }
  if (ultimo < texto.length) {
    partes.push(texto.slice(ultimo));
  }
  return partes;
}

/** Bloques de texto con listas y énfasis; cualquier marca HTML se muestra como texto. */
export function TextoRespuesta({ texto }) {
  const lineas = String(texto || '').replace(/\r\n/g, '\n').split('\n');
  const bloques = [];
  let actual = null;
  const cerrar = () => {
    if (actual) {
      bloques.push(actual);
      actual = null;
    }
  };
  for (const cruda of lineas) {
    const linea = cruda.trimEnd();
    const vineta = /^\s*[-*•]\s+(.*)$/.exec(linea);
    const numerada = /^\s*\d+[.)]\s+(.*)$/.exec(linea);
    if (!linea.trim()) {
      cerrar();
    } else if (vineta || numerada) {
      const tipo = vineta ? 'ul' : 'ol';
      if (!actual || actual.tipo !== tipo) {
        cerrar();
        actual = { tipo, lineas: [] };
      }
      actual.lineas.push((vineta || numerada)[1]);
    } else {
      if (!actual || actual.tipo !== 'p') {
        cerrar();
        actual = { tipo: 'p', lineas: [] };
      }
      actual.lineas.push(linea.replace(/^#{1,6}\s+/, ''));
    }
  }
  cerrar();
  return (
    <div className="asistente-datos-texto">
      {bloques.map((bloque, i) => {
        if (bloque.tipo === 'p') {
          return (
            <p key={i}>
              {bloque.lineas.map((l, j) => (
                <span key={j}>{j > 0 ? <br /> : null}{Enfasis(l, `${i}-${j}`)}</span>
              ))}
            </p>
          );
        }
        const Lista = bloque.tipo;
        return <Lista key={i}>{bloque.lineas.map((l, j) => <li key={j}>{Enfasis(l, `${i}-${j}`)}</li>)}</Lista>;
      })}
    </div>
  );
}

// ---- resultados -----------------------------------------------------------------------------
export function ValorDestacado({ etiqueta, valor }) {
  return (
    <div className="asistente-datos-valor">
      <span className="asistente-datos-valor-etiqueta">{etiqueta}</span>
      <span className="asistente-datos-valor-cifra">{ValorVisible(valor)}</span>
    </div>
  );
}

export function TablaResultados({ tabla, titulo }) {
  const { columns: columnas, rows: filas } = tabla.display;
  const numericas = new Set(columnas.filter((c) => ColumnaNumerica(filas, c)));
  return (
    <figure className="asistente-datos-tabla">
      <div className="asistente-datos-tabla-marco" tabIndex={0} role="region" aria-label={titulo}>
        <table>
          <thead>
            <tr>
              {columnas.map((c) => <th key={c} scope="col" className={numericas.has(c) ? 'numero' : undefined}>{c}</th>)}
            </tr>
          </thead>
          <tbody>
            {filas.map((fila, i) => (
              <tr key={i}>
                {columnas.map((c) => (
                  <td key={c} className={numericas.has(c) ? 'numero' : undefined}>
                    <span className={fila[c] === null || fila[c] === undefined || fila[c] === '' ? 'faltante' : undefined}>
                      {ValorVisible(fila[c])}
                    </span>
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <figcaption className={tabla.truncated ? 'truncada' : undefined}>
        {tabla.caption}
        {tabla.truncated ? ' El resultado se limitó a las filas mostradas; no representa todos los registros.' : ''}
      </figcaption>
    </figure>
  );
}

// ---- notas y procedencia --------------------------------------------------------------------
function Notas({ notas }) {
  const { advertencias, ambito, consideraciones } = AgruparNotas(notas);
  if (!advertencias.length && !ambito.length && !consideraciones.length) {
    return null;
  }
  return (
    <div className="asistente-datos-notas">
      {advertencias.map((n, i) => (
        <p key={`a${i}`} className="asistente-datos-nota advertencia"><strong>Advertencia:</strong> {n.text}</p>
      ))}
      {ambito.map((n, i) => <p key={`m${i}`} className="asistente-datos-nota ambito">{n.text}</p>)}
      {consideraciones.length ? (
        <details className="asistente-datos-consideraciones">
          <summary>Consideraciones de la consulta</summary>
          <p className="asistente-datos-aclaracion-notas">
            El Asistente de datos las declaró al construir la consulta. No son datos institucionales verificados.
          </p>
          <ul>
            {consideraciones.map((n, i) => (
              <li key={i}><span className="tipo">{n.kind === 'supuesto' ? 'Supuesto' : 'Interpretación'}:</span> {n.text}</li>
            ))}
          </ul>
        </details>
      ) : null}
    </div>
  );
}

function Procedencia({ datos }) {
  const autorizacion = datos.authorization || {};
  const tabla = datos.table;
  const bases = (datos.databases || []).map(NombreBase);
  const elementos = [];
  if (autorizacion.ambito) {
    elementos.push(['Ámbito aplicado', autorizacion.ambito]);
  }
  if (bases.length) {
    elementos.push(['Fuentes', bases.join(' y ')]);
  }
  if (tabla) {
    elementos.push(['Filas devueltas', `${tabla.row_count}${tabla.truncated ? ' (resultado limitado)' : ''}`]);
  }
  if (autorizacion.modo === 'agregado') {
    elementos.push(['Detalle', 'Solo cifras agregadas para su perfil']);
  }
  if (!elementos.length && !datos.sql) {
    return null;
  }
  return (
    <details className="asistente-datos-procedencia">
      <summary>Detalles de la consulta</summary>
      <dl>
        {elementos.map(([termino, valor]) => (
          <div key={termino}><dt>{termino}</dt><dd>{valor}</dd></div>
        ))}
      </dl>
      {datos.sql ? (
        <>
          <p className="asistente-datos-tecnico">Consulta validada (detalle técnico de desarrollo)</p>
          <pre><code>{datos.sql}</code></pre>
        </>
      ) : null}
    </details>
  );
}

// ---- acciones -------------------------------------------------------------------------------
function Copiar({ texto, etiqueta, confirmacion, alAvisar }) {
  async function Ejecutar() {
    try {
      await navigator.clipboard.writeText(texto);
      alAvisar(confirmacion);
    } catch {
      alAvisar('No fue posible copiar. Selecciona el contenido y cópialo manualmente.');
    }
  }
  return <button type="button" className="secundario asistente-datos-accion" onClick={Ejecutar}>{etiqueta}</button>;
}

/**
 * Paso 8.1: lectura de la pregunta cuando el contexto la completó o la modificó.
 * Solo la pregunta resuelta; nunca la memoria interna, el SQL anterior ni la autorización.
 */
function ConsultaInterpretada({ texto }) {
  if (typeof texto !== 'string' || !texto.trim()) {
    return null;
  }
  return (
    <details className="asistente-datos-interpretada">
      <summary>Consulta interpretada</summary>
      <p>{texto}</p>
    </details>
  );
}

const MOTIVOS_REINICIO = {
  expirada: 'La conversación anterior expiró por inactividad',
  permisos_cambiados: 'Tus permisos o tu ámbito cambiaron',
  ajena: 'La conversación anterior no está disponible'
};

function AvisoConversacion({ datos }) {
  const conversacion = datos.conversacion;
  if (!conversacion || !conversacion.reiniciada) {
    return null;
  }
  const motivo = MOTIVOS_REINICIO[conversacion.motivo] || 'La conversación anterior no está disponible';
  return (
    <p className="asistente-datos-reinicio">
      {`${motivo}; esta pregunta se respondió sin el contexto anterior.`}
    </p>
  );
}

const TITULOS = {
  aclaracion: 'Se necesita precisar la pregunta',
  abstencion: 'No es posible responder con los datos disponibles',
  no_autorizado: 'Consulta no autorizada',
  bloqueo_seguridad: 'La consulta no se ejecutó',
  contexto_invalido: 'No se pudo verificar la autorización',
  error_controlado: 'No se completó la consulta'
};

/**
 * Una respuesta del Asistente de datos (resultado de ConsultarAsistente).
 */
function Descarga({ datos, vista, descarga }) {
  if (!descarga || !datos.exportacion) {
    return null;
  }
  const tipo = TipoEnPantalla(datos, vista);
  const modoVista = vista && vista.modo ? vista.modo : (datos.visualization && datos.visualization.initial_view === 'table' ? 'tabla' : 'grafico');
  return (
    <MenuDescarga
      conGrafico={Boolean(tipo)}
      conTabla={TieneTabla(datos) && !DatosPersonales(datos)}
      vistaInicial={modoVista}
      alDescargar={descarga}
    />
  );
}

export default function RespuestaAsistente({
  resultado, pregunta, alReintentar, alEditar, vista = null, alCambiarVista = () => {}, descarga = null
}) {
  const [aviso, establecerAviso] = useState('');
  if (resultado.tipo === 'error') {
    return (
      <div className="asistente-datos-respuesta estado-error">
        <p className="asistente-datos-estado">No se completó la consulta</p>
        <p>{resultado.mensaje}</p>
        {resultado.reintentable ? (
          <div className="asistente-datos-acciones">
            <button type="button" className="secundario asistente-datos-accion" onClick={() => alReintentar(pregunta)}>Reintentar</button>
          </div>
        ) : null}
      </div>
    );
  }
  const datos = resultado.datos;
  const tabla = datos.table;
  if (datos.status !== 'exito') {
    const reintentar = datos.status === 'error_controlado' || datos.status === 'contexto_invalido';
    const editar = datos.status === 'aclaracion' || datos.status === 'abstencion' || datos.status === 'no_autorizado';
    return (
      <div className={`asistente-datos-respuesta estado-${datos.status}`}>
        <p className="asistente-datos-estado">
          {datos.authorization && datos.authorization.codigo === 'OUT_OF_SCOPE_UNIT'
            ? 'Fuera de tu ámbito autorizado'
            : TITULOS[datos.status]}
        </p>
        <TextoRespuesta texto={datos.message} />
        {datos.status === 'aclaracion' ? (
          <p className="asistente-datos-orientacion">
            Puedes responder solo con lo que falta precisar o escribir de nuevo la pregunta completa.
          </p>
        ) : null}
        <AvisoConversacion datos={datos} />
        {reintentar || editar || (descarga && datos.status === 'aclaracion') ? (
          <div className="asistente-datos-acciones">
            {editar ? <button type="button" className="secundario asistente-datos-accion" onClick={() => alEditar(pregunta)}>Editar la pregunta</button> : null}
            {reintentar ? <button type="button" className="secundario asistente-datos-accion" onClick={() => alReintentar(pregunta)}>Reintentar</button> : null}
            {datos.status === 'aclaracion' ? <Descarga datos={datos} vista={vista} descarga={descarga} /> : null}
          </div>
        ) : null}
      </div>
    );
  }
  const unico = ValorUnico(tabla);
  const hayTabla = tabla && !unico && tabla.display && tabla.display.rows.length > 0;
  return (
    <div className="asistente-datos-respuesta estado-exito">
      <AvisoConversacion datos={datos} />
      <ConsultaInterpretada texto={datos.consulta_interpretada} />
      {unico ? <ValorDestacado etiqueta={unico.etiqueta} valor={unico.valor} /> : null}
      {unico && datos.visualization && datos.visualization.message ? (
        <p className="asistente-datos-visual-aviso">{datos.visualization.message}</p>
      ) : null}
      <TextoRespuesta texto={datos.message} />
      {hayTabla && datos.visualization && datos.visualization.eligible ? (
        <VisualizacionResultado
          especificacion={datos.visualization}
          tabla={tabla}
          vista={vista}
          alCambiarVista={alCambiarVista}
          titulo={pregunta}
          tablaRenderizada={<TablaResultados tabla={tabla} titulo={`Resultados de: ${pregunta}`} />}
        />
      ) : null}
      {hayTabla && !(datos.visualization && datos.visualization.eligible) ? (
        <>
          {datos.visualization && datos.visualization.message ? (
            <p className="asistente-datos-visual-aviso">{datos.visualization.message}</p>
          ) : null}
          <TablaResultados tabla={tabla} titulo={`Resultados de: ${pregunta}`} />
        </>
      ) : null}
      <Notas notas={datos.notes} />
      <div className="asistente-datos-pie">
        <div className="asistente-datos-acciones">
          <Copiar texto={TextoPlano(datos.message)} etiqueta="Copiar respuesta" confirmacion="Respuesta copiada." alAvisar={establecerAviso} />
          {hayTabla ? <Copiar texto={TablaATsv(tabla.display)} etiqueta="Copiar tabla" confirmacion="Tabla copiada; puedes pegarla en una hoja de cálculo." alAvisar={establecerAviso} /> : null}
          <Descarga datos={datos} vista={vista} descarga={descarga} />
          <span className="asistente-datos-copiado" role="status">{aviso}</span>
        </div>
        <Procedencia datos={datos} />
      </div>
    </div>
  );
}
