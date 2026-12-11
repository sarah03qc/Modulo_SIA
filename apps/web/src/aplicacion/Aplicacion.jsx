/*
 * Autora y responsable del proyecto: Sarah Priscilla Quesada Chaves.
 * Primer registro del archivo en Git: 2026-11-06 (5fabddc).
 * Modificación del 2026-11-14: navegación operativa por rol.
 * Modificación del 2026-11-16: atenciones, seguimiento, programación,
 * reportería y consulta Regional y Nacional.
 * Modificación: 2026-11-18. Sección de posibles referencias.
 * Modificación: 2026-11-18. Navegación lateral y orientación por ámbito.
 * Modificación: 2026-11-19. Logotipo oficial sobre el título del sistema.
 * Modificación: 2026-11-19. Título del módulo centrado en la columna.
 * Modificación: 2026-11-19. Iconos discretos en la navegación lateral.
 * Modificación: 2026-12-10. Asistente de datos (Paso 8), con historial solo en memoria de la sesión.
 */
import { lazy, Suspense, useRef, useState } from 'react';
import logoCenCinai from '../activos/logo-cen-cinai.png';
import Icono from '../componentes/Icono';
import { Aviso, Cargando } from '../componentes/interfaz';
import BienvenidaTecnica from '../funcionalidades/bienvenida/BienvenidaTecnica';
import AtencionesPagina from '../funcionalidades/atenciones/AtencionesPagina';
import CasosPagina from '../funcionalidades/casos/CasosPagina';
import ProgramacionPagina from '../funcionalidades/programacion/ProgramacionPagina';
import SeguimientoPagina from '../funcionalidades/seguimiento/SeguimientoPagina';
import InicioOperativo from '../funcionalidades/inicio/InicioOperativo';
import BusquedaContextual from '../funcionalidades/personas/BusquedaContextual';
import FormularioReferencia from '../funcionalidades/referencias/FormularioReferencia';
import ListaReferencias from '../funcionalidades/referencias/ListaReferencias';
import PosiblesReferenciasPagina from '../funcionalidades/posibles/PosiblesReferenciasPagina';
import SesionesPagina from '../funcionalidades/sesiones/SesionesPagina';
import AsistenteDatosPagina from '../funcionalidades/asistente/AsistenteDatosPagina';
import { ConversacionActual, EliminarConversacion } from '../funcionalidades/asistente/cliente-asistente';
import { IDENTIDADES_DESARROLLO } from './identidades-desarrollo';
import { SolicitarApi } from '../servicios/cliente-api';

const ReporteriaPagina = lazy(
  () => import('../funcionalidades/reporteria/ReporteriaPagina')
);

const ETIQUETAS_NIVEL = {
  ESTABLECIMIENTO: 'Establecimiento',
  OFICINA_LOCAL: 'Oficina Local',
  REGION: 'Región',
  NACIONAL: 'Nivel nacional'
};

function VistaActiva(vista, nombre) {
  if (nombre === 'sesiones') {
    return vista.nombre === 'sesiones' || vista.nombre === 'sesion';
  }
  if (nombre === 'referencias') {
    return vista.nombre === 'referencias'
      || vista.nombre === 'bandeja'
      || vista.nombre === 'referencia-nueva';
  }
  return vista.nombre === nombre;
}

function BotonNav({ activa, alActivar, secundario = false, icono, children }) {
  return (
    <button
      type="button"
      className={secundario ? 'secundario' : undefined}
      aria-current={activa ? 'page' : undefined}
      onClick={alActivar}
    >
      {icono ? <Icono nombre={icono} /> : null}
      <span>{children}</span>
    </button>
  );
}

function GrupoNav({ id, titulo, children }) {
  return (
    <div className="grupo-nav">
      <p id={id}>{titulo}</p>
      <div role="group" aria-labelledby={id}>{children}</div>
    </div>
  );
}

/**
 * Aplicación operativa. La identidad de desarrollo solo selecciona un registro del servidor.
 */
export default function Aplicacion({
  direccionApi,
  ambiente,
  consultarEstado,
  solicitarApi = SolicitarApi
}) {
  const [elegida, establecerElegida] = useState(IDENTIDADES_DESARROLLO[0].id);
  const [identidad, establecerIdentidad] = useState('');
  const [contexto, establecerContexto] = useState(null);
  const [vista, establecerVista] = useState({ nombre: 'inicio', parametros: {} });
  const [error, establecerError] = useState('');
  // Historial visual del Asistente de datos: solo en memoria, ligado a una sesión de uso.
  // Cada entrada o salida abre una sesión nueva; una respuesta tardía de otra sesión se descarta.
  const [conversacionAsistente, establecerConversacionAsistente] = useState([]);
  const sesionAsistente = useRef(0);

  function ReiniciarAsistente() {
    // Paso 8.1: la limpieza visual también borra la memoria del servidor (con la identidad saliente)
    EliminarConversacion({ direccionApi, identidad, conversacionId: ConversacionActual(conversacionAsistente), solicitarApi });
    sesionAsistente.current += 1;
    establecerConversacionAsistente([]);
  }

  async function Entrar(evento) {
    evento.preventDefault();
    establecerError('');
    try {
      const datos = await solicitarApi(direccionApi, '/api/proceso/contexto', { identidad: elegida });
      ReiniciarAsistente();
      establecerIdentidad(elegida);
      establecerContexto(datos);
      establecerVista({ nombre: 'inicio', parametros: {} });
    } catch (fallo) {
      establecerError(fallo.message);
    }
  }

  function Navegar(nombre, parametros = {}) {
    establecerVista({ nombre, parametros });
  }

  if (!contexto) {
    return (
      <main className="acceso">
        <BienvenidaTecnica
          embebida
          direccionApi={direccionApi}
          ambiente={ambiente}
          consultarEstado={consultarEstado}
        />
        <form className="panel" onSubmit={Entrar}>
          <h2>Entrada de desarrollo</h2>
          <p>La sesión institucional productiva sigue pendiente. Esta lista no asigna un rol.</p>
          <div className="campo">
            <label htmlFor="identidad-desarrollo">Identidad de desarrollo</label>
            <select
              id="identidad-desarrollo"
              value={elegida}
              onChange={(evento) => establecerElegida(evento.target.value)}
            >
              {IDENTIDADES_DESARROLLO.map((item) => (
                <option key={item.id} value={item.id}>{item.etiqueta}</option>
              ))}
            </select>
          </div>
          {error ? <Aviso>{error}</Aviso> : null}
          <button type="submit">Continuar</button>
        </form>
      </main>
    );
  }

  const sesionVigente = sesionAsistente.current;
  function ActualizarAsistente(cambio) {
    if (sesionAsistente.current === sesionVigente) {
      establecerConversacionAsistente(cambio);
    }
  }

  const propiedades = {
    direccionApi,
    identidad,
    contexto,
    navegar: Navegar,
    parametros: vista.parametros,
    solicitarApi
  };
  const etiquetaNivel = ETIQUETAS_NIVEL[contexto.nivel] || 'Sin ámbito confirmado';
  const identidadVisible = IDENTIDADES_DESARROLLO.find((item) => item.id === identidad);
  const puedeCasos = contexto.puedeVerListaSimplificada
    || contexto.puedeVerCasosOficina
    || contexto.puedeVerCasosRegion
    || contexto.puedeVerCasosNacional;
  const puedePersonas = contexto.puedeBuscarPersonas
    || contexto.puedeCrearReferencia
    || contexto.puedeConsultarReferencias
    || contexto.puedeConsultarPosibles
    || contexto.puedeGestionarSesiones;
  const puedeAtencion = contexto.puedeGestionarSesiones
    || puedeCasos
    || contexto.puedeRegistrarAtencion
    || contexto.puedeConsultarSeguimiento
    || contexto.puedeConsultarProgramacion;

  return (
    <div className="aplicacion">
      <a className="saltar" href="#contenido">Saltar al contenido</a>
      <aside className="barra-lateral">
        <div className="marca-bloque">
          <img
            className="logo-institucional"
            src={logoCenCinai}
            width="500"
            height="392"
            alt="Logotipo oficial de CEN-CINAI"
          />
          <p className="marca-sub">Módulo de Atención Interdisciplinaria</p>
        </div>
        <nav className="navegacion" aria-label="Principal">
          <GrupoNav id="nav-trabajo" titulo="Trabajo">
            <BotonNav
              icono="casa"
              activa={VistaActiva(vista, 'inicio')}
              alActivar={() => Navegar('inicio')}
            >
              Inicio
            </BotonNav>
          </GrupoNav>
          {puedePersonas ? (
            <GrupoNav id="nav-personas" titulo="Personas y referencias">
              {contexto.puedeBuscarPersonas ? (
                <BotonNav
                  icono="lupa"
                  activa={VistaActiva(vista, 'buscar')}
                  alActivar={() => Navegar('buscar')}
                >
                  Buscar persona
                </BotonNav>
              ) : null}
              {contexto.puedeConsultarReferencias ? (
                <BotonNav
                  icono="documento"
                  activa={VistaActiva(vista, 'referencias')}
                  alActivar={() => Navegar('referencias')}
                >
                  Referencias
                </BotonNav>
              ) : null}
              {contexto.puedeConsultarPosibles ? (
                <BotonNav
                  icono="personas"
                  activa={VistaActiva(vista, 'posibles')}
                  alActivar={() => Navegar('posibles')}
                >
                  Posibles referencias
                </BotonNav>
              ) : null}
            </GrupoNav>
          ) : null}
          {puedeAtencion ? (
            <GrupoNav id="nav-atencion" titulo="Atención">
              {contexto.puedeGestionarSesiones ? (
                <BotonNav
                  icono="calendario"
                  activa={VistaActiva(vista, 'sesiones')}
                  alActivar={() => Navegar('sesiones')}
                >
                  Sesiones
                </BotonNav>
              ) : null}
              {puedeCasos ? (
                <BotonNav
                  icono="carpeta"
                  activa={VistaActiva(vista, 'casos')}
                  alActivar={() => Navegar('casos')}
                >
                  Casos
                </BotonNav>
              ) : null}
              {contexto.puedeRegistrarAtencion ? (
                <BotonNav
                  icono="corazon"
                  activa={VistaActiva(vista, 'atenciones')}
                  alActivar={() => Navegar('atenciones')}
                >
                  Atenciones
                </BotonNav>
              ) : null}
              {contexto.puedeConsultarSeguimiento && !puedeCasos
                && !contexto.puedeRegistrarAtencion ? (
                  <BotonNav
                    icono="aviso"
                    activa={VistaActiva(vista, 'seguimiento')}
                    alActivar={() => Navegar('seguimiento')}
                  >
                    Sin atención
                  </BotonNav>
                ) : null}
              {contexto.puedeConsultarProgramacion ? (
                <BotonNav
                  icono="calendario"
                  activa={VistaActiva(vista, 'programacion')}
                  alActivar={() => Navegar('programacion')}
                >
                  Programación
                </BotonNav>
              ) : null}
            </GrupoNav>
          ) : null}
          {contexto.puedeConsultarReporteria || contexto.puedeUsarAsistente ? (
            <GrupoNav id="nav-analisis" titulo="Análisis">
              {contexto.puedeConsultarReporteria ? (
                <BotonNav
                  icono="grafico"
                  activa={VistaActiva(vista, 'reporteria')}
                  alActivar={() => Navegar('reporteria')}
                >
                  Reportería
                </BotonNav>
              ) : null}
              {contexto.puedeUsarAsistente ? (
                <BotonNav
                  icono="conversacion"
                  activa={VistaActiva(vista, 'asistente')}
                  alActivar={() => Navegar('asistente')}
                >
                  Asistente de datos
                </BotonNav>
              ) : null}
            </GrupoNav>
          ) : null}
          <GrupoNav id="nav-sistema" titulo="Sistema">
            <BotonNav
              icono="ajuste"
              activa={VistaActiva(vista, 'tecnico')}
              alActivar={() => Navegar('tecnico')}
              secundario
            >
              Estado técnico
            </BotonNav>
          </GrupoNav>
        </nav>
      </aside>
      <div className="columna-trabajo">
        <header className="barra-contexto">
          <p className="ambito">{etiquetaNivel}</p>
          <p className="identidad-sesion">
            {identidadVisible ? identidadVisible.etiqueta : 'Identidad de desarrollo'}
          </p>
          <button
            type="button"
            className="secundario"
            onClick={() => { ReiniciarAsistente(); establecerContexto(null); establecerIdentidad(''); }}
          >
            Salir
          </button>
        </header>
        <main id="contenido">
        {vista.nombre === 'inicio' ? <InicioOperativo {...propiedades} /> : null}
        {vista.nombre === 'buscar' ? <BusquedaContextual {...propiedades} /> : null}
        {vista.nombre === 'referencia-nueva' ? (
          <FormularioReferencia
            direccionApi={direccionApi}
            identidad={identidad}
            personIdInicial={vista.parametros.personId || ''}
            posibleIdInicial={vista.parametros.posibleId || null}
            solicitarApi={solicitarApi}
          />
        ) : null}
        {vista.nombre === 'referencias' ? <ListaReferencias {...propiedades} /> : null}
        {vista.nombre === 'posibles' ? <PosiblesReferenciasPagina {...propiedades} /> : null}
        {vista.nombre === 'bandeja' ? <ListaReferencias {...propiedades} soloPendientes /> : null}
        {vista.nombre === 'sesiones' ? <SesionesPagina {...propiedades} /> : null}
        {vista.nombre === 'sesion' ? <SesionesPagina {...propiedades} /> : null}
        {vista.nombre === 'casos' ? <CasosPagina {...propiedades} /> : null}
        {vista.nombre === 'atenciones' ? <AtencionesPagina {...propiedades} /> : null}
        {vista.nombre === 'seguimiento' ? <SeguimientoPagina {...propiedades} /> : null}
        {vista.nombre === 'programacion' ? <ProgramacionPagina {...propiedades} /> : null}
        {vista.nombre === 'reporteria' ? (
          <Suspense fallback={<Cargando texto="Cargando reportería." />}>
            <ReporteriaPagina {...propiedades} />
          </Suspense>
        ) : null}
        {vista.nombre === 'asistente' && contexto.puedeUsarAsistente ? (
          <AsistenteDatosPagina
            {...propiedades}
            conversacion={conversacionAsistente}
            alActualizar={ActualizarAsistente}
          />
        ) : null}
        {vista.nombre === 'asistente' && !contexto.puedeUsarAsistente ? (
          <>
            <h1>Asistente de datos</h1>
            <Aviso>Tu perfil no tiene acceso al Asistente de datos.</Aviso>
          </>
        ) : null}
        {vista.nombre === 'tecnico' ? (
          <BienvenidaTecnica
            embebida
            direccionApi={direccionApi}
            ambiente={ambiente}
            consultarEstado={consultarEstado}
          />
        ) : null}
        </main>
      </div>
    </div>
  );
}
