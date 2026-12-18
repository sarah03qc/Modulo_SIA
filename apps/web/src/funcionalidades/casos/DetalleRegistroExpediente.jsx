/*
 * Autora y responsable del proyecto: Sarah Priscilla Quesada Chaves.
 * Creación: 2026-12-18.
 * Consulta de solo lectura del detalle de una atención individual, una
 * participación grupal o una actividad programada desde el historial del
 * expediente. Usa los datos que ya entrega el detalle del caso: no hace
 * otra consulta, no permite editar y no muestra campos que el registro
 * no tiene. En las grupales no se muestran los demás participantes.
 * HU-025 y HU-031 (consulta del expediente). CP-05 (varias disciplinas).
 */
import { useEffect, useRef } from 'react';
import { DatosDetalle } from '../../componentes/VistaDetalle';
import './detalle-registro.css';

export const TIPOS_CONSULTABLES = {
  ATENCION_INDIVIDUAL: 'Atención individual',
  ATENCION_GRUPAL: 'Atención grupal',
  PROGRAMACION: 'Actividad programada'
};

const ESTADOS_ACTIVIDAD = {
  PROGRAMADA: 'Programada',
  REALIZADA: 'Realizada',
  REPROGRAMADA: 'Reprogramada',
  CANCELADA: 'Cancelada'
};

/**
 * Busca el registro de origen de un evento de la línea de tiempo.
 *
 * @param {object} detalle Detalle del caso.
 * @param {object} evento Evento con tipo y referenciaId.
 * @returns {object|null} Registro encontrado o null.
 */
export function BuscarRegistro(detalle, evento) {
  if (!evento || evento.referenciaId === undefined || evento.referenciaId === null) {
    return null;
  }
  const id = Number(evento.referenciaId);
  if (evento.tipo === 'ATENCION_INDIVIDUAL') {
    return (detalle.atenciones || []).find((item) => item.atencionId === id) || null;
  }
  if (evento.tipo === 'ATENCION_GRUPAL') {
    return (detalle.participacionesGrupales || [])
      .find((item) => item.atencionGrupalId === id) || null;
  }
  if (evento.tipo === 'PROGRAMACION') {
    return (detalle.programacion || []).find((item) => item.actividadId === id) || null;
  }
  return null;
}

function Seccion({ titulo, children }) {
  return (
    <section className="detalle-registro-seccion">
      <h3>{titulo}</h3>
      {children}
    </section>
  );
}

function Texto({ valor, vacio = 'No registrado' }) {
  return valor
    ? <p className="detalle-registro-texto">{valor}</p>
    : <p className="detalle-registro-vacio">{vacio}</p>;
}

function Disciplinas({ lista }) {
  if (lista === null || lista === undefined) {
    return (
      <p className="detalle-registro-vacio">
        No disponible para la cuenta técnica actual.
      </p>
    );
  }
  if (lista.length === 0) {
    return <p className="detalle-registro-vacio">No registradas</p>;
  }
  return (
    <ul className="detalle-registro-chips" aria-label={`${lista.length} disciplinas`}>
      {lista.map((disciplina) => (
        <li key={disciplina.itemId || disciplina.codigo}>{disciplina.etiqueta}</li>
      ))}
    </ul>
  );
}

function Asistencia(valor) {
  if (valor === true) {
    return 'Asistió';
  }
  if (valor === false) {
    return 'No asistió';
  }
  return 'Sin confirmar';
}

function Estrategia(registro) {
  if (registro.estrategia && registro.estrategiaOtra) {
    return `${registro.estrategia}: ${registro.estrategiaOtra}`;
  }
  return registro.estrategia || registro.estrategiaOtra || null;
}

function ContenidoIndividual({ registro }) {
  const hayProxima = Boolean(registro.proximaAccion || registro.fechaProxima);
  return (
    <>
      <Seccion titulo="Datos de la atención">
        <DatosDetalle
          datos={[
            { etiqueta: 'Fecha de atención', valor: registro.fechaAtencion },
            { etiqueta: 'Estrategia de intervención', valor: Estrategia(registro) },
            { etiqueta: 'Registrada el', valor: registro.fechaRegistro }
          ]}
        />
      </Seccion>
      <Seccion titulo="Disciplinas participantes">
        <Disciplinas lista={registro.disciplinas} />
      </Seccion>
      <Seccion titulo="Profesionales">
        <DatosDetalle
          datos={[
            { etiqueta: 'Profesional responsable', valor: registro.profesional },
            ...(registro.digitador && registro.digitador !== registro.profesional
              ? [{ etiqueta: 'Digitada por', valor: registro.digitador }]
              : [])
          ]}
        />
      </Seccion>
      <Seccion titulo="Acciones realizadas">
        <Texto valor={registro.acciones} />
      </Seccion>
      <Seccion titulo="Recomendaciones">
        <Texto valor={registro.recomendaciones} vacio="No registradas" />
      </Seccion>
      <Seccion titulo="Próxima acción">
        {hayProxima ? (
          <DatosDetalle
            datos={[
              { etiqueta: 'Acción', valor: registro.proximaAccion },
              { etiqueta: 'Fecha prevista', valor: registro.fechaProxima }
            ]}
          />
        ) : <p className="detalle-registro-vacio">No registrada</p>}
      </Seccion>
    </>
  );
}

function ContenidoGrupal({ registro }) {
  return (
    <>
      <Seccion titulo="Datos de la atención">
        <DatosDetalle
          datos={[
            { etiqueta: 'Fecha de atención', valor: registro.fechaAtencion },
            { etiqueta: 'Tipo de atención grupal', valor: registro.tipo },
            { etiqueta: 'Lugar', valor: registro.lugar },
            { etiqueta: 'Registrada el', valor: registro.fechaRegistro }
          ]}
        />
      </Seccion>
      <Seccion titulo="Asistencia de la persona">
        <p className="detalle-registro-texto">
          <span className={`detalle-registro-estado estado-${registro.asistio === true ? 'si' : registro.asistio === false ? 'no' : 'pendiente'}`}>
            {Asistencia(registro.asistio)}
          </span>
        </p>
      </Seccion>
      <Seccion titulo="Disciplinas participantes">
        <Disciplinas lista={registro.disciplinas} />
      </Seccion>
      <Seccion titulo="Profesionales">
        {Array.isArray(registro.profesionales) ? (
          registro.profesionales.length > 0 ? (
            <ul className="detalle-registro-lista">
              {registro.profesionales.map((profesional) => (
                <li key={profesional}>{profesional}</li>
              ))}
            </ul>
          ) : <p className="detalle-registro-vacio">No registrados</p>
        ) : (
          <p className="detalle-registro-vacio">
            No disponible para la cuenta técnica actual.
          </p>
        )}
        {registro.digitador ? (
          <p className="detalle-registro-nota">Digitada por {registro.digitador}.</p>
        ) : null}
      </Seccion>
      <Seccion titulo="Acciones realizadas">
        <Texto valor={registro.acciones} />
      </Seccion>
      <Seccion titulo="Recomendaciones">
        <Texto valor={registro.recomendaciones} vacio="No registradas" />
      </Seccion>
      <p className="detalle-registro-nota">
        Por confidencialidad no se muestran los demás participantes de la atención.
      </p>
    </>
  );
}

function ContenidoProgramacion({ registro }) {
  const cambios = registro.cambios;
  return (
    <>
      <Seccion titulo="Datos de la actividad">
        <DatosDetalle
          datos={[
            {
              etiqueta: 'Estado',
              valor: (
                <span className={`detalle-registro-estado estado-${String(registro.estado || '').toLowerCase()}`}>
                  {ESTADOS_ACTIVIDAD[registro.estado] || registro.estado}
                </span>
              )
            },
            { etiqueta: 'Tipo de actividad', valor: registro.tipo },
            { etiqueta: 'Fecha prevista', valor: registro.fechaPrevista },
            { etiqueta: 'Fecha vigente', valor: registro.fechaVigente },
            { etiqueta: 'Programada por', valor: registro.responsable },
            { etiqueta: 'Registrada el', valor: registro.creadaEn }
          ]}
        />
      </Seccion>
      {registro.motivo ? (
        <Seccion titulo="Motivo vigente">
          <Texto valor={registro.motivo} />
        </Seccion>
      ) : null}
      <Seccion titulo="Observaciones">
        <Texto valor={registro.observaciones} vacio="No registradas" />
      </Seccion>
      <Seccion titulo="Cambios y reprogramaciones">
        {Array.isArray(cambios) ? (
          cambios.length > 0 ? (
            <ol className="detalle-registro-cambios">
              {cambios.map((cambio) => (
                <li key={cambio.numero}>
                  <p>
                    <strong>
                      {cambio.estadoAnterior
                        ? `${ESTADOS_ACTIVIDAD[cambio.estadoAnterior] || cambio.estadoAnterior} → `
                        : ''}
                      {ESTADOS_ACTIVIDAD[cambio.estadoNuevo] || cambio.estadoNuevo}
                    </strong>
                    {cambio.ocurridoEn ? ` · ${cambio.ocurridoEn}` : ''}
                    {cambio.usuario ? ` · ${cambio.usuario}` : ''}
                  </p>
                  {cambio.fechaAnterior && cambio.fechaNueva
                    && cambio.fechaAnterior !== cambio.fechaNueva ? (
                      <p>Fecha: {cambio.fechaAnterior} → {cambio.fechaNueva}</p>
                    ) : null}
                  {!(cambio.fechaAnterior && cambio.fechaNueva
                    && cambio.fechaAnterior !== cambio.fechaNueva)
                    && (cambio.fechaNueva || cambio.fechaAnterior) ? (
                      <p>Fecha: {cambio.fechaNueva || cambio.fechaAnterior}</p>
                    ) : null}
                  {cambio.motivo ? <p>Motivo: {cambio.motivo}</p> : null}
                </li>
              ))}
            </ol>
          ) : <p className="detalle-registro-vacio">Sin cambios registrados</p>
        ) : (
          <p className="detalle-registro-vacio">
            No disponible para la cuenta técnica actual.
          </p>
        )}
      </Seccion>
    </>
  );
}

function Titulo(tipo, registro) {
  if (tipo === 'ATENCION_GRUPAL') {
    return registro.tema || 'Atención grupal';
  }
  if (tipo === 'PROGRAMACION') {
    return registro.titulo || 'Actividad programada';
  }
  return `Atención del ${registro.fechaAtencion || 'día no registrado'}`;
}

/**
 * Modal de solo lectura. Se cierra con el botón, con Escape o al pulsar
 * fuera del cuadro; al cerrar devuelve el foco al elemento que lo abrió.
 */
export default function DetalleRegistroExpediente({ tipo, registro, alCerrar }) {
  const cuadro = useRef(null);
  const cerrar = useRef(null);

  useEffect(() => {
    const origen = typeof document !== 'undefined' ? document.activeElement : null;
    if (cerrar.current) {
      cerrar.current.focus();
    }
    function Tecla(evento) {
      if (evento.key === 'Escape') {
        evento.stopPropagation();
        alCerrar();
        return;
      }
      if (evento.key === 'Tab' && cuadro.current) {
        const enfocables = cuadro.current.querySelectorAll(
          'button, [href], [tabindex]:not([tabindex="-1"])'
        );
        if (enfocables.length === 0) {
          return;
        }
        const primero = enfocables[0];
        const ultimo = enfocables[enfocables.length - 1];
        if (evento.shiftKey && document.activeElement === primero) {
          evento.preventDefault();
          ultimo.focus();
        } else if (!evento.shiftKey && document.activeElement === ultimo) {
          evento.preventDefault();
          primero.focus();
        }
      }
    }
    document.addEventListener('keydown', Tecla);
    return () => {
      document.removeEventListener('keydown', Tecla);
      if (origen && typeof origen.focus === 'function' && document.contains(origen)) {
        origen.focus();
      }
    };
  }, [alCerrar]);

  return (
    <div
      className="dialogo-fondo"
      role="presentation"
      onMouseDown={(evento) => {
        if (evento.target === evento.currentTarget) {
          alCerrar();
        }
      }}
    >
      <div
        className="dialogo dialogo-amplio detalle-registro"
        role="dialog"
        aria-modal="true"
        aria-labelledby="detalle-registro-titulo"
        aria-describedby="detalle-registro-aviso"
        ref={cuadro}
      >
        <header className="detalle-registro-encabezado">
          <div>
            <p className="detalle-registro-tipo">{TIPOS_CONSULTABLES[tipo]}</p>
            <h2 id="detalle-registro-titulo">{Titulo(tipo, registro)}</h2>
            <p id="detalle-registro-aviso" className="detalle-registro-nota">
              Consulta de solo lectura.
            </p>
          </div>
          <button
            type="button"
            className="secundario detalle-registro-cerrar"
            onClick={alCerrar}
            ref={cerrar}
            aria-label="Cerrar detalle"
          >
            <span aria-hidden="true">×</span>
          </button>
        </header>
        <div
          className="detalle-registro-cuerpo"
          role="region"
          aria-label="Contenido del detalle"
          tabIndex={0}
        >
          {tipo === 'ATENCION_INDIVIDUAL' ? <ContenidoIndividual registro={registro} /> : null}
          {tipo === 'ATENCION_GRUPAL' ? <ContenidoGrupal registro={registro} /> : null}
          {tipo === 'PROGRAMACION' ? <ContenidoProgramacion registro={registro} /> : null}
        </div>
        <div className="acciones detalle-registro-pie">
          <button type="button" className="secundario" onClick={alCerrar}>
            Cerrar
          </button>
        </div>
      </div>
    </div>
  );
}
