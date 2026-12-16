/*
 * Autora y responsable del proyecto: Sarah Priscilla Quesada Chaves.
 * Creación: 2026-11-14.
 * Modificación: 2026-11-18. Contador de resultados y panel plegable.
 * Modificación: 2026-12-16. Ayuda contextual discreta (CP-01).
 */
import { useEffect, useRef, useState } from 'react';

export function Aviso({ tipo = 'error', children }) {
  const rol = tipo === 'error' ? 'alert' : 'status';
  return <p className={`aviso aviso-${tipo}`} role={rol}>{children}</p>;
}

export function Cargando({ texto = 'Cargando.' }) {
  return <p className="estado-carga" role="status">{texto}</p>;
}

export function Vacio({ texto }) {
  return <p className="vacio">{texto}</p>;
}

export function Campo({ id, etiqueta, children }) {
  return (
    <div className="campo">
      <label htmlFor={id}>{etiqueta}</label>
      {children}
    </div>
  );
}

export function ResumenResultados({
  filtrados,
  totalAmbito,
  pagina = 1,
  tamano,
  hayFiltros = false
}) {
  const coincidencias = Number(filtrados) || 0;
  const ambito = Number.isFinite(Number(totalAmbito))
    ? Number(totalAmbito)
    : coincidencias;
  const texto = hayFiltros
    ? `${coincidencias} de ${ambito} resultados`
    : `${coincidencias} resultados`;
  const porPagina = Number(tamano);
  const muestraPagina = Number.isFinite(porPagina)
    && porPagina > 0
    && coincidencias > porPagina;
  const inicio = coincidencias === 0 ? 0 : ((pagina - 1) * porPagina) + 1;
  const fin = Math.min(pagina * porPagina, coincidencias);
  return (
    <p className="resumen-resultados">
      {texto}
      {muestraPagina ? (
        <span>{`Mostrando ${inicio}–${fin} de ${coincidencias}`}</span>
      ) : null}
    </p>
  );
}

export function PanelPlegable({ id, titulo, abierto, alAlternar, children }) {
  return (
    <section className={`panel-plegable${abierto ? ' abierto' : ''}`}>
      <h2>
        <button
          type="button"
          aria-expanded={abierto}
          aria-controls={id}
          onClick={alAlternar}
        >
          <span aria-hidden="true">{abierto ? '▾' : '▸'}</span>
          {titulo}
        </button>
      </h2>
      <div className="cuerpo" id={id} hidden={!abierto}>
        {children}
      </div>
    </section>
  );
}

export function ClasePrioridad(codigo) {
  if (codigo === 'ALTO') {
    return 'prioridad-alto';
  }
  if (codigo === 'MODERADO') {
    return 'prioridad-moderado';
  }
  if (codigo === 'BAJO') {
    return 'prioridad-bajo';
  }
  return undefined;
}

/**
 * Ayuda contextual que no ocupa espacio en el formulario.
 * Se muestra al pasar el cursor o al enfocar el botón, y queda fija con clic,
 * Intro o Espacio. Se oculta al salir, con Escape o con un clic fuera.
 * Es solo orientativa: no selecciona ni guarda datos.
 */
export function AyudaContextual({ id, etiqueta, titulo, children }) {
  const [abierta, establecerAbierta] = useState(false);
  const [fija, establecerFija] = useState(false);
  const contenedor = useRef(null);
  const boton = useRef(null);

  function Cerrar() {
    establecerFija(false);
    establecerAbierta(false);
  }

  useEffect(() => {
    if (!abierta) {
      return undefined;
    }
    function ClicFuera(evento) {
      if (contenedor.current && !contenedor.current.contains(evento.target)) {
        Cerrar();
      }
    }
    function Tecla(evento) {
      if (evento.key === 'Escape') {
        Cerrar();
        if (contenedor.current && contenedor.current.contains(document.activeElement)) {
          boton.current.focus();
        }
      }
    }
    document.addEventListener('mousedown', ClicFuera);
    document.addEventListener('keydown', Tecla);
    return () => {
      document.removeEventListener('mousedown', ClicFuera);
      document.removeEventListener('keydown', Tecla);
    };
  }, [abierta]);

  return (
    <div
      className="ayuda-contextual"
      ref={contenedor}
      onMouseEnter={() => establecerAbierta(true)}
      onMouseLeave={() => {
        if (!fija) {
          establecerAbierta(false);
        }
      }}
    >
      <button
        type="button"
        ref={boton}
        className="ayuda-contextual-boton"
        aria-label={etiqueta}
        aria-expanded={abierta}
        aria-controls={id}
        onFocus={() => establecerAbierta(true)}
        onBlur={(evento) => {
          if (!fija && !(contenedor.current && contenedor.current.contains(evento.relatedTarget))) {
            establecerAbierta(false);
          }
        }}
        onClick={() => {
          if (fija) {
            Cerrar();
            return;
          }
          establecerFija(true);
          establecerAbierta(true);
        }}
      >
        <svg viewBox="0 0 20 20" width="16" height="16" aria-hidden="true" focusable="false">
          <circle cx="10" cy="10" r="8.5" fill="none" stroke="currentColor" strokeWidth="1.6" />
          <circle cx="10" cy="6.2" r="1.15" fill="currentColor" />
          <path d="M10 9v5.6" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
        </svg>
      </button>
      <div id={id} className="ayuda-contextual-panel" role="note" hidden={!abierta}>
        {titulo ? <p className="ayuda-contextual-titulo">{titulo}</p> : null}
        {children}
      </div>
    </div>
  );
}
