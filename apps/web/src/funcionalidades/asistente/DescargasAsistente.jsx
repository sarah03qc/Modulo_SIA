/*
 * Autora y responsable del proyecto: Sarah Priscilla Quesada Chaves.
 * Creación: 2026-12-12. Paso 8.3: acciones de descarga del Asistente de datos.
 *
 * Menú «Descargar» de una respuesta (PDF y, si hay tabla autorizada, Excel) y panel compacto de
 * «Descargar conversación». Solo muestran opciones compatibles con la respuesta. El estado indica
 * que la descarga se inició, nunca que el archivo quedó guardado.
 */
import { useEffect, useId, useRef, useState } from 'react';

const POLITICA = 'Gestiona los archivos descargados conforme a las políticas institucionales de información.';

function useCerrarFuera(abierto, cerrar, referencia) {
  useEffect(() => {
    if (!abierto) {
      return undefined;
    }
    function Clic(evento) {
      if (referencia.current && !referencia.current.contains(evento.target)) {
        cerrar();
      }
    }
    function Tecla(evento) {
      if (evento.key === 'Escape') {
        cerrar();
      }
    }
    document.addEventListener('mousedown', Clic);
    document.addEventListener('keydown', Tecla);
    return () => {
      document.removeEventListener('mousedown', Clic);
      document.removeEventListener('keydown', Tecla);
    };
  }, [abierto, cerrar, referencia]);
}

/**
 * Menú de descarga de una respuesta.
 * conGrafico: la respuesta tiene un gráfico compatible; conTabla: hay tabla autorizada (Excel).
 * alDescargar({ formato, modo }) devuelve una promesa con { ok, mensaje }.
 */
export function MenuDescarga({ conGrafico, conTabla, alDescargar, vistaInicial = 'grafico' }) {
  const [abierto, establecerAbierto] = useState(false);
  const [modo, establecerModo] = useState(vistaInicial === 'tabla' ? 'tabla' : 'grafico_tabla');
  const [estado, establecerEstado] = useState({ ocupado: null, mensaje: '', error: false });
  const contenedor = useRef(null);
  const id = useId();
  useCerrarFuera(abierto, () => establecerAbierto(false), contenedor);

  async function Descargar(formato) {
    if (estado.ocupado) {
      return;
    }
    establecerEstado({ ocupado: formato, mensaje: formato === 'xlsx' ? 'Preparando archivo Excel…' : 'Generando documento…', error: false });
    const resultado = await alDescargar({ formato, modo: conGrafico ? modo : 'tabla' });
    if (!resultado) {
      establecerEstado({ ocupado: null, mensaje: '', error: false });
      return;
    }
    establecerEstado({ ocupado: null, mensaje: resultado.mensaje, error: !resultado.ok });
    if (resultado.ok) {
      establecerAbierto(false);
    }
  }

  return (
    <div className="asistente-datos-descarga" ref={contenedor}>
      <button
        type="button"
        className="secundario asistente-datos-accion"
        aria-haspopup="true"
        aria-expanded={abierto}
        aria-controls={`${id}-panel`}
        onClick={() => establecerAbierto(!abierto)}
        disabled={Boolean(estado.ocupado)}
      >
        {estado.ocupado ? (estado.ocupado === 'xlsx' ? 'Preparando archivo Excel…' : 'Generando documento…') : 'Descargar'}
      </button>
      {abierto ? (
        <div className="asistente-datos-descarga-panel" id={`${id}-panel`} role="group" aria-label="Opciones de descarga">
          {conGrafico ? (
            <fieldset className="asistente-datos-descarga-contenido">
              <legend>Contenido del PDF</legend>
              {[['grafico_tabla', 'Gráfico y tabla'], ['grafico', 'Solo gráfico'], ['tabla', 'Solo tabla']].map(([valor, texto]) => (
                <label key={valor}>
                  <input type="radio" name={`${id}-modo`} value={valor} checked={modo === valor} onChange={() => establecerModo(valor)} />
                  {texto}
                </label>
              ))}
            </fieldset>
          ) : null}
          <button type="button" className="asistente-datos-descarga-opcion" onClick={() => Descargar('pdf')} disabled={Boolean(estado.ocupado)}>
            Descargar respuesta en PDF
          </button>
          {conTabla ? (
            <button type="button" className="asistente-datos-descarga-opcion" onClick={() => Descargar('xlsx')} disabled={Boolean(estado.ocupado)}>
              Descargar datos en Excel
            </button>
          ) : null}
          <p className="asistente-datos-descarga-politica">{POLITICA}</p>
        </div>
      ) : null}
      <span className={`asistente-datos-copiado${estado.error ? ' error' : ''}`} role="status">{estado.mensaje}</span>
    </div>
  );
}

/**
 * Botón «Descargar conversación» con su panel de opciones.
 * total: intercambios descargables; maximo: límite del documento.
 */
export function DescargaConversacion({ total, maximo, deshabilitado, alDescargar }) {
  const [abierto, establecerAbierto] = useState(false);
  const [opciones, establecerOpciones] = useState({ tablas: true, graficos: true, consideraciones: true });
  const [estado, establecerEstado] = useState({ ocupado: false, mensaje: '', error: false });
  const contenedor = useRef(null);
  const id = useId();
  useCerrarFuera(abierto, () => establecerAbierto(false), contenedor);
  const excede = total > maximo;

  async function Descargar() {
    if (estado.ocupado || excede || total === 0) {
      return;
    }
    establecerEstado({ ocupado: true, mensaje: 'Generando documento…', error: false });
    const resultado = await alDescargar(opciones);
    if (!resultado) {
      establecerEstado({ ocupado: false, mensaje: '', error: false });
      return;
    }
    establecerEstado({ ocupado: false, mensaje: resultado.mensaje, error: !resultado.ok });
    if (resultado.ok) {
      establecerAbierto(false);
    }
  }

  function Cambiar(clave) {
    establecerOpciones((anterior) => ({ ...anterior, [clave]: !anterior[clave] }));
  }

  return (
    <div className="asistente-datos-descarga asistente-datos-descarga-conversacion" ref={contenedor}>
      <button
        type="button"
        className="secundario"
        aria-haspopup="true"
        aria-expanded={abierto}
        aria-controls={`${id}-panel`}
        onClick={() => establecerAbierto(!abierto)}
        disabled={deshabilitado || total === 0 || estado.ocupado}
      >
        {estado.ocupado ? 'Generando documento…' : 'Descargar conversación'}
      </button>
      {abierto ? (
        <div className="asistente-datos-descarga-panel derecha" id={`${id}-panel`} role="group" aria-label="Opciones de la conversación en PDF">
          <p className="asistente-datos-descarga-resumen">
            {`PDF con ${total} ${total === 1 ? 'intercambio' : 'intercambios'} de esta sesión.`}
          </p>
          <fieldset className="asistente-datos-descarga-contenido">
            <legend>Incluir</legend>
            <label><input type="checkbox" checked={opciones.tablas} onChange={() => Cambiar('tablas')} />Tablas</label>
            <label><input type="checkbox" checked={opciones.graficos} onChange={() => Cambiar('graficos')} />Gráficos</label>
            <label><input type="checkbox" checked={opciones.consideraciones} onChange={() => Cambiar('consideraciones')} />Consideraciones de las consultas</label>
          </fieldset>
          <p className="asistente-datos-descarga-politica">
            Las advertencias de alcance, seguridad y truncamiento se incluyen siempre.
          </p>
          {excede ? (
            <p className="asistente-datos-descarga-aviso" role="alert">
              {`La conversación tiene ${total} intercambios; el documento admite hasta ${maximo}. Descarga las respuestas individualmente o inicia una nueva conversación.`}
            </p>
          ) : null}
          <div className="asistente-datos-descarga-botones">
            <button type="button" onClick={Descargar} disabled={excede || estado.ocupado}>Descargar PDF</button>
            <button type="button" className="secundario" onClick={() => establecerAbierto(false)}>Cancelar</button>
          </div>
          <p className="asistente-datos-descarga-politica">{POLITICA}</p>
        </div>
      ) : null}
      <span className={`asistente-datos-copiado${estado.error ? ' error' : ''}`} role="status">{estado.mensaje}</span>
    </div>
  );
}
