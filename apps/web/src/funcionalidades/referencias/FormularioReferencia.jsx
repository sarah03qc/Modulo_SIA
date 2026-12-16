/*
 * Autora y responsable del proyecto: Sarah Priscilla Quesada Chaves.
 * Creación: 2026-11-14.
 * Modificación: 2026-11-18. Orden de motivos según el catálogo.
 * Modificación: 2026-11-17. Etapas, grupos de motivo y nombres de campo.
 * Modificación: 2026-11-19. La confirmación de envío no deja el formulario activo.
 * Modificación: 2026-12-16. CP-01 ayuda contextual y CP-02 contexto de riesgo obligatorio.
 * Modificación: 2026-12-16. CP-03 y CP-04 condiciones específicas de malnutrición y
 *   necesidades especiales, con selección múltiple obligatoria.
 * HU-013 y HU-014. El envío exige revisión explícita. El consecutivo no se genera.
 */
import { useEffect, useState } from 'react';
import { Aviso, AyudaContextual, Cargando, Campo } from '../../componentes/interfaz';
import { DescargarArchivo, SolicitarApi } from '../../servicios/cliente-api';

const VACIO = {
  personId: '',
  referenceDate: '',
  attentionRouteCode: '',
  originCode: '',
  consecutive: '',
  motives: [],
  riskContext: { INDIVIDUAL: '', HOGAR_FAMILIAR: '', COMUNITARIO: '' },
  previousActions: '',
  previousResults: '',
  complementaryInformation: ''
};

const ETAPAS = [
  'Cliente/beneficiaria y trazabilidad',
  'Motivo',
  'Información complementaria',
  'Revisar'
];

const GRUPOS = [
  ['CRECIMIENTO', 'Crecimiento'],
  ['DESARROLLO', 'Desarrollo'],
  ['SALUD', 'Salud'],
  ['FACTORES_RIESGO', 'Factores de riesgo']
];

function Cuerpo(formulario, origen, version) {
  return {
    personId: formulario.personId.trim(),
    referenceDate: formulario.referenceDate,
    attentionRouteCode: formulario.attentionRouteCode,
    originCode: formulario.originCode,
    consecutive: formulario.consecutive.trim(),
    motives: formulario.motives,
    riskContext: formulario.riskContext,
    previousActions: formulario.previousActions,
    previousResults: formulario.previousResults,
    complementaryInformation: formulario.complementaryInformation,
    captureOrigin: origen,
    templateVersion: version
  };
}

function TextoTerritorio(unidad) {
  if (!unidad) {
    return 'No disponible';
  }
  return unidad.name || unidad.id || 'No disponible';
}

const FACTORES_IDENTIFICADOS = 'FACTORES_IDENTIFICADOS';

function EnMinuscula(texto) {
  return texto.charAt(0).toLowerCase() + texto.slice(1);
}

/**
 * Omisiones del contexto de riesgo (CP-02). Repite en la interfaz la regla
 * que el API aplica al validar y al enviar.
 */
function OmisionesRiesgo(catalogos, formulario) {
  const categorias = catalogos?.riskContext?.categories || [];
  const estado = formulario.riskContext || {};
  const sinDocumentar = categorias.filter((categoria) => !estado[categoria.code]);
  const sinDescripcion = categorias.filter((categoria) => {
    if (estado[categoria.code] !== FACTORES_IDENTIFICADOS) {
      return false;
    }
    const motivo = formulario.motives.find((item) => item.code === categoria.motiveCode);
    return !motivo || !String(motivo.specification || '').trim();
  });
  return { sinDocumentar, sinDescripcion };
}

function MensajesRiesgo(omisiones) {
  const mensajes = [];
  if (omisiones.sinDocumentar.length > 0) {
    mensajes.push(
      `Falta documentar ${omisiones.sinDocumentar.map((item) => EnMinuscula(item.label)).join(', ')}. `
      + 'Describa los factores identificados o indique «Ninguno identificado», '
      + '«Se desconoce» o «No aplica».'
    );
  }
  for (const categoria of omisiones.sinDescripcion) {
    mensajes.push(`Describa los ${EnMinuscula(categoria.label)} identificados.`);
  }
  return mensajes;
}

/**
 * Motivos seleccionados que admiten condiciones específicas (CP-03 y CP-04)
 * y todavía no cumplen la regla: al menos una condición y «Otro» especificado.
 * Repite en la interfaz la validación del API.
 */
function OmisionesCondiciones(catalogos, formulario) {
  const pendientes = [];
  for (const elegido of formulario.motives) {
    const motivo = (catalogos?.motives || []).find((item) => item.code === elegido.code);
    if (!motivo || !motivo.conditions) {
      continue;
    }
    const condiciones = elegido.conditions || [];
    const sinEspecificar = condiciones.filter((condicion) => {
      const opcion = motivo.conditions.options.find((item) => item.code === condicion.code);
      return opcion && opcion.requiresSpecification && !String(condicion.specification || '').trim();
    });
    if (condiciones.length === 0) {
      pendientes.push({ motivo, mensaje: `Seleccione al menos una condición específica de «${motivo.label}».` });
    } else if (sinEspecificar.length > 0) {
      pendientes.push({ motivo, mensaje: `Especifique la condición «Otro» de «${motivo.label}».` });
    }
  }
  return pendientes;
}

function ResumenCondiciones(cantidad) {
  if (cantidad === 0) {
    return 'Pendiente';
  }
  return cantidad === 1 ? '1 seleccionada' : `${cantidad} seleccionadas`;
}

function TextoCondiciones(motivoCatalogo, condiciones) {
  return (condiciones || []).map((condicion) => {
    const opcion = motivoCatalogo?.conditions?.options.find((item) => item.code === condicion.code);
    const etiqueta = opcion ? opcion.label : condicion.code;
    return condicion.specification ? `${etiqueta} (${condicion.specification})` : etiqueta;
  }).join(', ');
}

function MotivosDe(catalogos, codigo) {
  return (catalogos.motives || [])
    .filter((motivo) => motivo.category === codigo)
    .slice()
    .sort((a, b) => (Number(a.order) || 0) - (Number(b.order) || 0));
}

export default function FormularioReferencia({
  direccionApi,
  identidad,
  personIdInicial = '',
  posibleIdInicial = null,
  solicitarApi = SolicitarApi
}) {
  const [catalogos, establecerCatalogos] = useState(null);
  const [formulario, establecerFormulario] = useState({ ...VACIO, personId: personIdInicial });
  const [persona, establecerPersona] = useState(null);
  const [coincidencias, establecerCoincidencias] = useState(null);
  const [criterio, establecerCriterio] = useState(personIdInicial);
  const [paso, establecerPaso] = useState(0);
  const [revision, establecerRevision] = useState(null);
  const [confirmado, establecerConfirmado] = useState(false);
  const [enviada, establecerEnviada] = useState(false);
  const [borradores, establecerBorradores] = useState([]);
  const [borradorId, establecerBorradorId] = useState(null);
  const [mensaje, establecerMensaje] = useState('');
  const [error, establecerError] = useState('');
  const [origenCaptura, establecerOrigenCaptura] = useState('MANUAL');
  const [versionPlantilla, establecerVersionPlantilla] = useState(null);
  const [intentoMotivo, establecerIntentoMotivo] = useState(false);
  const [condicionesCerradas, establecerCondicionesCerradas] = useState([]);

  useEffect(() => {
    let vigente = true;
    Promise.all([
      solicitarApi(direccionApi, '/api/references/catalogs', { identidad }),
      solicitarApi(direccionApi, '/api/references/drafts', { identidad })
    ]).then(([catalogo, lista]) => {
      if (!vigente) {
        return;
      }
      establecerCatalogos(catalogo);
      establecerBorradores(lista.items || []);
    }).catch((fallo) => {
      if (vigente) {
        establecerError(fallo.message);
      }
    });
    return () => {
      vigente = false;
    };
  }, [direccionApi, identidad, solicitarApi]);

  function LimpiarRevision(cambio) {
    establecerRevision(null);
    establecerConfirmado(false);
    cambio();
  }

  function Actualizar(campo, valor) {
    LimpiarRevision(() => {
      establecerFormulario((actual) => ({ ...actual, [campo]: valor }));
    });
  }

  function AlternarMotivo(codigo) {
    LimpiarRevision(() => {
      establecerFormulario((actual) => {
        const existe = actual.motives.some((motivo) => motivo.code === codigo);
        const catalogo = (catalogos?.motives || []).find((item) => item.code === codigo);
        const nuevo = catalogo && catalogo.conditions
          ? { code: codigo, specification: '', conditions: [] }
          : { code: codigo, specification: '' };
        return {
          ...actual,
          // Al quitar el motivo, sus condiciones y especificaciones salen con él.
          motives: existe
            ? actual.motives.filter((motivo) => motivo.code !== codigo)
            : [...actual.motives, nuevo]
        };
      });
    });
    establecerCondicionesCerradas((actual) => actual.filter((item) => item !== codigo));
  }

  function AlternarCondicion(codigoMotivo, codigoCondicion) {
    LimpiarRevision(() => {
      establecerFormulario((actual) => ({
        ...actual,
        motives: actual.motives.map((motivo) => {
          if (motivo.code !== codigoMotivo) {
            return motivo;
          }
          const condiciones = motivo.conditions || [];
          const existe = condiciones.some((item) => item.code === codigoCondicion);
          return {
            ...motivo,
            // Al desmarcar «Otro», su especificación se descarta.
            conditions: existe
              ? condiciones.filter((item) => item.code !== codigoCondicion)
              : [...condiciones, { code: codigoCondicion }]
          };
        })
      }));
    });
  }

  function EspecificarCondicion(codigoMotivo, codigoCondicion, texto) {
    LimpiarRevision(() => {
      establecerFormulario((actual) => ({
        ...actual,
        motives: actual.motives.map((motivo) => (
          motivo.code !== codigoMotivo
            ? motivo
            : {
              ...motivo,
              conditions: (motivo.conditions || []).map((item) => (
                item.code === codigoCondicion ? { ...item, specification: texto } : item
              ))
            }
        ))
      }));
    });
  }

  function AlternarListaCondiciones(codigo, abierta) {
    establecerCondicionesCerradas((actual) => (
      abierta ? actual.filter((item) => item !== codigo) : [...new Set([...actual, codigo])]
    ));
  }

  function Especificar(codigo, texto) {
    LimpiarRevision(() => {
      establecerFormulario((actual) => ({
        ...actual,
        motives: actual.motives.map((motivo) => (
          motivo.code === codigo ? { ...motivo, specification: texto } : motivo
        ))
      }));
    });
  }

  function DocumentarRiesgo(categoria, estadoRiesgo) {
    LimpiarRevision(() => {
      establecerFormulario((actual) => {
        const existe = actual.motives.find((motivo) => motivo.code === categoria.motiveCode);
        const resto = actual.motives.filter((motivo) => motivo.code !== categoria.motiveCode);
        return {
          ...actual,
          riskContext: { ...(actual.riskContext || {}), [categoria.code]: estadoRiesgo },
          motives: estadoRiesgo === FACTORES_IDENTIFICADOS
            ? [...resto, existe || { code: categoria.motiveCode, specification: '' }]
            : resto
        };
      });
    });
  }

  function SeleccionarPersona(item) {
    LimpiarRevision(() => {
      establecerPersona(item);
      establecerFormulario((actual) => ({ ...actual, personId: item.personId }));
    });
  }

  async function BuscarPersona(evento) {
    evento.preventDefault();
    establecerError('');
    establecerCoincidencias(null);
    try {
      const datos = await solicitarApi(
        direccionApi,
        `/api/institutional/persons/search?q=${encodeURIComponent(criterio.trim())}`,
        { identidad }
      );
      establecerCoincidencias(datos.result || { items: [], returned: 0, total: 0 });
    } catch (fallo) {
      establecerError(fallo.message);
    }
  }

  function MensajeDeEtapa() {
    if (paso === 0) {
      if (!formulario.personId.trim()) {
        return 'Seleccione una persona válida antes de continuar.';
      }
      if (!formulario.referenceDate) {
        return 'Indique la fecha de la referencia.';
      }
      if (!formulario.attentionRouteCode) {
        return 'Seleccione la Vía de Atención.';
      }
      if (!formulario.originCode) {
        return 'Seleccione el origen.';
      }
      if (!formulario.consecutive.trim()) {
        return 'Digite el consecutivo institucional completo.';
      }
    }
    if (paso === 1) {
      const mensajes = [];
      if (formulario.motives.length === 0) {
        mensajes.push('Seleccione al menos un motivo del catálogo vigente.');
      }
      mensajes.push(...OmisionesCondiciones(catalogos, formulario).map((item) => item.mensaje));
      mensajes.push(...MensajesRiesgo(OmisionesRiesgo(catalogos, formulario)));
      return mensajes.join(' ');
    }
    return '';
  }

  function Continuar() {
    const aviso = MensajeDeEtapa();
    if (aviso) {
      establecerError(aviso);
      if (paso === 1) {
        establecerIntentoMotivo(true);
        // Una lista con omisiones se vuelve a desplegar para corregirla.
        const pendientes = OmisionesCondiciones(catalogos, formulario).map((item) => item.motivo.code);
        establecerCondicionesCerradas((actual) => actual.filter((item) => !pendientes.includes(item)));
      }
      return;
    }
    establecerError('');
    establecerPaso((actual) => Math.min(actual + 1, ETAPAS.length - 1));
  }

  function Retroceder() {
    establecerError('');
    establecerPaso((actual) => Math.max(actual - 1, 0));
  }

  async function Validar() {
    establecerError('');
    establecerMensaje('');
    try {
      const resultado = await solicitarApi(direccionApi, '/api/references/validation', {
        identidad,
        metodo: 'POST',
        json: Cuerpo(formulario, origenCaptura, versionPlantilla)
      });
      establecerRevision(resultado);
      if (!resultado.valid) {
        establecerError(resultado.message || 'La referencia no puede enviarse.');
      }
    } catch (fallo) {
      establecerRevision(null);
      establecerError(fallo.message);
    }
  }

  async function Enviar() {
    establecerError('');
    try {
      const enviado = await solicitarApi(direccionApi, '/api/references', {
        identidad,
        metodo: 'POST',
        json: {
          ...Cuerpo(formulario, origenCaptura, versionPlantilla),
          draftId: borradorId,
          posibleId: posibleIdInicial || undefined
        }
      });
      establecerMensaje(
        `Referencia enviada. Consecutivo ${enviado.consecutive}. Quedó pendiente de revisión.`
      );
      establecerRevision(null);
      establecerConfirmado(false);
      establecerEnviada(true);
    } catch (fallo) {
      establecerError(fallo.message);
    }
  }

  async function GuardarBorrador() {
    establecerError('');
    try {
      const guardado = await solicitarApi(direccionApi, '/api/references/drafts', {
        identidad,
        metodo: 'PUT',
        json: {
          draftId: borradorId,
          personId: formulario.personId || null,
          content: formulario
        }
      });
      establecerBorradorId(guardado.draftId);
      establecerMensaje('Borrador guardado. Todavía no es una referencia enviada.');
    } catch (fallo) {
      establecerError(fallo.message);
    }
  }

  async function DescargarPlantilla() {
    establecerError('');
    try {
      const archivo = await solicitarApi(direccionApi, '/api/references/template', {
        identidad,
        archivo: true
      });
      DescargarArchivo(archivo.blob, archivo.nombre);
    } catch (fallo) {
      establecerError(fallo.message);
    }
  }

  async function Precargar(evento) {
    const archivo = evento.target.files && evento.target.files[0];
    if (!archivo) {
      return;
    }
    establecerError('');
    try {
      const precarga = await solicitarApi(direccionApi, '/api/references/template', {
        identidad,
        metodo: 'POST',
        cuerpo: await archivo.arrayBuffer(),
        encabezados: { 'Content-Type': 'application/octet-stream' }
      });
      establecerOrigenCaptura('PLANTILLA');
      establecerVersionPlantilla(precarga.templateVersion);
      establecerFormulario({
        ...VACIO,
        ...precarga.referral,
        motives: precarga.referral.motives || [],
        riskContext: { ...VACIO.riskContext, ...(precarga.referral.riskContext || {}) }
      });
      establecerPersona(null);
      establecerRevision(null);
      establecerConfirmado(false);
      establecerPaso(0);
      establecerMensaje('Plantilla precargada. Revise los datos y confirme el envío.');
      if (precarga.issues && precarga.issues.length > 0) {
        establecerError(precarga.issues.map((issue) => issue.message).join(' '));
      }
    } catch (fallo) {
      establecerError(fallo.message);
    }
  }

  function PrepararOtra() {
    establecerFormulario(VACIO);
    establecerPersona(null);
    establecerCriterio('');
    establecerCoincidencias(null);
    establecerRevision(null);
    establecerConfirmado(false);
    establecerBorradorId(null);
    establecerPaso(0);
    establecerMensaje('');
    establecerError('');
    establecerOrigenCaptura('MANUAL');
    establecerVersionPlantilla(null);
    establecerEnviada(false);
    establecerIntentoMotivo(false);
  }

  function RenderizarRiesgo(clave, etiqueta) {
    const { categories, options } = catalogos.riskContext;
    const omisiones = OmisionesRiesgo(catalogos, formulario);
    return (
      <fieldset key={clave} className="grupo-motivo grupo-riesgo">
        <legend>{etiqueta}</legend>
        <p className="ayuda">
          Documente las tres categorías. Si no hay información o no se identificaron
          factores, indíquelo.
        </p>
        {categories.map((categoria) => {
          const estadoRiesgo = formulario.riskContext?.[categoria.code] || '';
          const motivo = formulario.motives.find((item) => item.code === categoria.motiveCode);
          const pendiente = intentoMotivo && omisiones.sinDocumentar.includes(categoria);
          const sinDescripcion = intentoMotivo && omisiones.sinDescripcion.includes(categoria);
          const titulo = `titulo-riesgo-${categoria.code}`;
          return (
            <div
              key={categoria.code}
              className={`categoria-riesgo${pendiente || sinDescripcion ? ' categoria-riesgo-pendiente' : ''}`}
            >
              <div className="encabezado-riesgo">
                <h3 id={titulo}>{categoria.label}</h3>
                <AyudaContextual
                  id={`ayuda-riesgo-${categoria.code}`}
                  etiqueta={`Ejemplos de ${EnMinuscula(categoria.label)}`}
                  titulo="Ejemplos orientativos"
                >
                  <ul>
                    {categoria.examples.map((ejemplo) => <li key={ejemplo}>{ejemplo}</li>)}
                  </ul>
                  <p>No es una lista cerrada. Describa la situación concreta de la persona.</p>
                </AyudaContextual>
              </div>
              <div
                role="radiogroup"
                aria-labelledby={titulo}
                aria-required="true"
                aria-invalid={pendiente ? 'true' : undefined}
                className="opciones-riesgo"
              >
                {options.map((opcion) => {
                  const deshabilitada = opcion.code === FACTORES_IDENTIFICADOS && !categoria.motiveAvailable;
                  return (
                    <label key={opcion.code}>
                      <input
                        type="radio"
                        name={`riesgo-${categoria.code}`}
                        value={opcion.code}
                        checked={estadoRiesgo === opcion.code}
                        disabled={deshabilitada}
                        onChange={() => DocumentarRiesgo(categoria, opcion.code)}
                      />
                      {opcion.label}
                    </label>
                  );
                })}
              </div>
              {pendiente ? <p className="mensaje-campo">Indique una opción para esta categoría.</p> : null}
              {estadoRiesgo === FACTORES_IDENTIFICADOS ? (
                <Campo id={`detalle-${categoria.motiveCode}`} etiqueta="Descripción de los factores identificados">
                  <textarea
                    id={`detalle-${categoria.motiveCode}`}
                    required
                    aria-invalid={sinDescripcion ? 'true' : undefined}
                    value={motivo ? motivo.specification || '' : ''}
                    onChange={(evento) => Especificar(categoria.motiveCode, evento.target.value)}
                  />
                </Campo>
              ) : null}
            </div>
          );
        })}
      </fieldset>
    );
  }

  /**
   * Lista desplegable de condiciones específicas de un motivo (CP-03 y CP-04).
   * Sigue el patrón de las categorías del análisis situacional: un resumen con
   * la cantidad seleccionada y el detalle contraíble sin perder lo marcado.
   */
  function RenderizarCondiciones(motivo, elegido) {
    const condiciones = elegido.conditions || [];
    const omision = intentoMotivo
      ? OmisionesCondiciones(catalogos, { motives: [elegido] })[0]
      : null;
    const abierta = !condicionesCerradas.includes(motivo.code);
    const grupo = `condiciones-${motivo.code}`;
    return (
      <details
        className={`categoria condiciones-motivo${omision ? ' categoria-riesgo-pendiente' : ''}`}
        open={abierta}
        onToggle={(evento) => {
          if (evento.currentTarget.open !== abierta) {
            AlternarListaCondiciones(motivo.code, evento.currentTarget.open);
          }
        }}
      >
        <summary>
          {motivo.conditions.label}
          <span className="resumen-categoria">{ResumenCondiciones(condiciones.length)}</span>
        </summary>
        <fieldset
          className="categoria-cuerpo"
          aria-describedby={omision ? `${grupo}-mensaje` : undefined}
          aria-invalid={omision ? 'true' : undefined}
        >
          <legend className="solo-lectores">
            {motivo.conditions.label}. Seleccione una o varias.
          </legend>
          {motivo.conditions.options.map((opcion) => {
            const seleccionada = condiciones.find((item) => item.code === opcion.code);
            const idEspecificacion = `${grupo}-${opcion.code}-especificacion`;
            return (
              <div key={opcion.code}>
                <label>
                  <input
                    type="checkbox"
                    checked={Boolean(seleccionada)}
                    onChange={() => AlternarCondicion(motivo.code, opcion.code)}
                  />
                  {opcion.label}
                </label>
                {seleccionada && opcion.requiresSpecification ? (
                  <Campo id={idEspecificacion} etiqueta={`Especifique «${opcion.label}»`}>
                    <input
                      id={idEspecificacion}
                      required
                      maxLength={200}
                      aria-invalid={omision && !String(seleccionada.specification || '').trim() ? 'true' : undefined}
                      value={seleccionada.specification || ''}
                      onChange={(evento) => EspecificarCondicion(motivo.code, opcion.code, evento.target.value)}
                    />
                  </Campo>
                ) : null}
              </div>
            );
          })}
          {omision ? <p id={`${grupo}-mensaje`} className="mensaje-campo">{omision.mensaje}</p> : null}
        </fieldset>
      </details>
    );
  }

  if (!catalogos && !error) {
    return <Cargando texto="Cargando el formulario." />;
  }

  if (enviada) {
    return (
      <>
        <p className="contexto">Detección y referencia</p>
        <h1>Nueva referencia</h1>
        <Aviso tipo="ok">{mensaje}</Aviso>
        <p>Puede volver a la bandeja o preparar otra referencia.</p>
        <button type="button" onClick={PrepararOtra}>Preparar otra referencia</button>
      </>
    );
  }

  const sinClasificar = (catalogos?.motives || []).filter(
    (motivo) => !GRUPOS.some(([codigo]) => codigo === motivo.category)
  );
  const items = coincidencias ? coincidencias.items || [] : [];
  const revisionDatos = revision && revision.review;

  return (
    <>
      <p className="contexto">Detección y referencia</p>
      <h1>Nueva referencia</h1>
      {posibleIdInicial ? (
        <Aviso tipo="pendiente">
          La persona viene de una posible referencia. El envío se confirma en la revisión
          y recién entonces se vincula la sugerencia.
        </Aviso>
      ) : null}
      {error ? <Aviso>{error}</Aviso> : null}
      {mensaje ? <Aviso tipo="ok">{mensaje}</Aviso> : null}
      <div className="acciones">
        <button type="button" className="secundario" onClick={DescargarPlantilla}>
          Descargar plantilla Excel
        </button>
      </div>
      <Campo id="archivo-plantilla" etiqueta="Cargar Excel estandarizado">
        <input
          id="archivo-plantilla"
          type="file"
          accept=".xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
          onChange={Precargar}
        />
      </Campo>
      {borradores.length > 0 ? (
        <Campo id="borrador" etiqueta="Recuperar borrador">
          <select id="borrador" value={borradorId || ''} onChange={(evento) => {
            const id = Number(evento.target.value);
            const encontrado = borradores.find((item) => item.draftId === id);
            establecerBorradorId(id || null);
            if (encontrado && encontrado.content) {
              establecerFormulario({
                ...VACIO,
                ...encontrado.content,
                riskContext: { ...VACIO.riskContext, ...(encontrado.content.riskContext || {}) }
              });
              establecerPersona(null);
              establecerRevision(null);
              establecerPaso(0);
            }
          }}>
            <option value="">Seleccione</option>
            {borradores.map((item) => (
              <option key={item.draftId} value={item.draftId}>
                {item.personId || 'Sin persona'} — {item.updatedAt}
              </option>
            ))}
          </select>
        </Campo>
      ) : null}
      <ol className="pasos">
        {ETAPAS.map((etiqueta, indice) => (
          <li key={etiqueta} aria-current={indice === paso ? 'step' : undefined}>
            {etiqueta}
          </li>
        ))}
      </ol>
      {paso === 0 ? (
        <section aria-labelledby="etapa-persona">
          <h2 id="etapa-persona">Cliente/beneficiaria y trazabilidad</h2>
          <form onSubmit={BuscarPersona}>
            <Campo id="buscar-referencia" etiqueta="Buscar por identificación o nombre">
              <input
                id="buscar-referencia"
                value={criterio}
                minLength={2}
                onChange={(evento) => establecerCriterio(evento.target.value)}
              />
            </Campo>
            <button type="submit" className="secundario">Buscar en el ámbito</button>
          </form>
          {coincidencias ? (
            <p>{coincidencias.returned} de {coincidencias.total}</p>
          ) : null}
          {items.length === 0 && coincidencias ? <p>No hay coincidencias en el ámbito autorizado.</p> : null}
          {items.length > 0 ? (
            <ul>
              {items.map((item) => (
                <li key={item.personId}>
                  <button type="button" className="secundario" onClick={() => SeleccionarPersona(item)}>
                    {item.fullName || 'Sin nombre disponible'} — {item.personId}
                    {item.establishment ? ` — ${TextoTerritorio(item.establishment)}` : ''}
                  </button>
                </li>
              ))}
            </ul>
          ) : null}
          <section className="panel" aria-label="Persona seleccionada">
            <h3>Persona seleccionada</h3>
            <p>Identificación: {formulario.personId || 'Sin selección'}</p>
            <p>Nombre: {persona && persona.fullName ? persona.fullName : 'No disponible'}</p>
            <p>Región: {persona ? TextoTerritorio(persona.region) : 'No disponible'}</p>
            <p>Oficina Local: {persona ? TextoTerritorio(persona.localOffice) : 'No disponible'}</p>
            <p>Establecimiento: {persona ? TextoTerritorio(persona.establishment) : 'No disponible'}</p>
          </section>
          <p>
            Quién realiza la referencia: {identidad}. Proviene de la sesión y no se edita.
          </p>
          <Campo id="fecha-referencia" etiqueta="Fecha de la referencia">
            <input
              id="fecha-referencia"
              type="date"
              required
              value={formulario.referenceDate}
              onChange={(evento) => Actualizar('referenceDate', evento.target.value)}
            />
          </Campo>
          <Campo id="via-referencia" etiqueta="Vía de Atención">
            <select
              id="via-referencia"
              required
              value={formulario.attentionRouteCode}
              onChange={(evento) => Actualizar('attentionRouteCode', evento.target.value)}
            >
              <option value="">Seleccione</option>
              {(catalogos?.attentionRoutes || []).map((item) => (
                <option key={item.code} value={item.code}>{item.label}</option>
              ))}
            </select>
          </Campo>
          <Campo id="origen-referencia" etiqueta="Origen">
            <select
              id="origen-referencia"
              required
              value={formulario.originCode}
              onChange={(evento) => Actualizar('originCode', evento.target.value)}
            >
              <option value="">Seleccione</option>
              {(catalogos?.origins || []).map((item) => (
                <option key={item.code} value={item.code}>{item.label}</option>
              ))}
            </select>
          </Campo>
          <Campo id="consecutivo" etiqueta="Consecutivo institucional">
            <input
              id="consecutivo"
              required
              value={formulario.consecutive}
              onChange={(evento) => Actualizar('consecutive', evento.target.value)}
            />
          </Campo>
        </section>
      ) : null}
      {paso === 1 && catalogos ? (
        <section aria-labelledby="etapa-motivo">
          <h2 id="etapa-motivo">Motivo</h2>
          {GRUPOS.map(([codigo, etiqueta]) => {
            if (codigo === 'FACTORES_RIESGO' && catalogos.riskContext) {
              return RenderizarRiesgo(codigo, etiqueta);
            }
            const motivos = MotivosDe(catalogos, codigo);
            return (
              <fieldset key={codigo} className="grupo-motivo">
                <legend>{etiqueta}</legend>
                {motivos.length === 0 ? (
                  <p>
                    {codigo === 'FACTORES_RIESGO' && catalogos.riskFactors
                      ? catalogos.riskFactors.message
                      : 'No hay motivos vigentes en este grupo.'}
                  </p>
                ) : (
                  <div className="opciones-motivo">
                    {motivos.map((motivo) => {
                      const elegido = formulario.motives.find((item) => item.code === motivo.code);
                      return (
                        <div key={motivo.code}>
                          <label>
                            <input
                              type="checkbox"
                              checked={Boolean(elegido)}
                              onChange={() => AlternarMotivo(motivo.code)}
                            />
                            {motivo.label}
                          </label>
                          {elegido && motivo.conditions
                            ? RenderizarCondiciones(motivo, elegido)
                            : null}
                          {elegido ? (
                            <Campo
                              id={`detalle-${motivo.code}`}
                              etiqueta={motivo.conditions
                                ? 'Observaciones complementarias (opcional)'
                                : 'Detalle del factor (opcional)'}
                            >
                              <input
                                id={`detalle-${motivo.code}`}
                                value={elegido.specification || ''}
                                onChange={(evento) => Especificar(motivo.code, evento.target.value)}
                              />
                            </Campo>
                          ) : null}
                        </div>
                      );
                    })}
                  </div>
                )}
              </fieldset>
            );
          })}
          {sinClasificar.length > 0 ? (
            <fieldset className="grupo-motivo">
              <legend>Sin clasificación confirmada</legend>
              {sinClasificar.map((motivo) => (
                <label key={motivo.code}>
                  <input
                    type="checkbox"
                    checked={formulario.motives.some((item) => item.code === motivo.code)}
                    onChange={() => AlternarMotivo(motivo.code)}
                  />
                  {motivo.label}
                </label>
              ))}
            </fieldset>
          ) : null}
        </section>
      ) : null}
      {paso === 2 ? (
        <section aria-labelledby="etapa-complemento">
          <h2 id="etapa-complemento">
            Información complementaria asociada al motivo de referencia
          </h2>
          <Campo id="acciones-previas" etiqueta="Acciones realizadas previo a la referencia">
            <textarea
              id="acciones-previas"
              value={formulario.previousActions}
              onChange={(evento) => Actualizar('previousActions', evento.target.value)}
            />
          </Campo>
          <Campo id="resultados-previos" etiqueta="Resultados obtenidos previo a la referencia">
            <textarea
              id="resultados-previos"
              value={formulario.previousResults}
              onChange={(evento) => Actualizar('previousResults', evento.target.value)}
            />
          </Campo>
          <Campo
            id="informacion-complementaria"
            etiqueta="Información complementaria asociada al motivo de referencia"
          >
            <textarea
              id="informacion-complementaria"
              value={formulario.complementaryInformation}
              onChange={(evento) => Actualizar('complementaryInformation', evento.target.value)}
            />
          </Campo>
        </section>
      ) : null}
      {paso === 3 ? (
        <section className="panel" aria-labelledby="titulo-revision">
          <h2 id="titulo-revision">Revisar</h2>
          <article className="grupo-motivo">
            <h3>Datos de la persona</h3>
            <p>Identificación: {revisionDatos ? revisionDatos.person.personId : formulario.personId}</p>
            <p>
              Nombre: {revisionDatos
                ? revisionDatos.person.fullName || 'No disponible'
                : (persona && persona.fullName) || 'No disponible'}
            </p>
            {revisionDatos ? (
              <>
                <p>Fecha de nacimiento: {revisionDatos.person.birthDate || 'No disponible'}</p>
                <p>Edad: {revisionDatos.person.ageYears ?? 'No disponible'}</p>
                <p>Sexo: {revisionDatos.person.sex || 'No disponible'}</p>
                <p>Región: {TextoTerritorio(revisionDatos.territory.region)}</p>
                <p>Oficina Local: {TextoTerritorio(revisionDatos.territory.localOffice)}</p>
                <p>Establecimiento: {TextoTerritorio(revisionDatos.territory.establishment)}</p>
              </>
            ) : null}
          </article>
          <article className="grupo-motivo">
            <h3>Trazabilidad</h3>
            <p>Consecutivo: {revisionDatos ? revisionDatos.consecutive : formulario.consecutive}</p>
            <p>Fecha de la referencia: {formulario.referenceDate}</p>
            <p>Quién realiza la referencia: {identidad}. No es editable.</p>
            <p>
              Vía de Atención: {(catalogos?.attentionRoutes || []).find(
                (item) => item.code === formulario.attentionRouteCode
              )?.label || formulario.attentionRouteCode}
            </p>
            <p>
              Origen: {(catalogos?.origins || []).find(
                (item) => item.code === formulario.originCode
              )?.label || formulario.originCode}
            </p>
          </article>
          <article className="grupo-motivo">
            <h3>Motivos y detalle</h3>
            {GRUPOS.map(([codigo, etiqueta]) => {
              if (codigo === 'FACTORES_RIESGO' && catalogos?.riskContext) {
                return (
                  <div key={codigo}>
                    <h4>{etiqueta}</h4>
                    <ul>
                      {catalogos.riskContext.categories.map((categoria) => {
                        const estadoRiesgo = formulario.riskContext?.[categoria.code];
                        const opcion = catalogos.riskContext.options.find((item) => item.code === estadoRiesgo);
                        const motivo = formulario.motives.find((item) => item.code === categoria.motiveCode);
                        return (
                          <li key={categoria.code}>
                            {categoria.label}: {opcion ? opcion.label : 'Sin documentar'}
                            {estadoRiesgo === FACTORES_IDENTIFICADOS && motivo?.specification
                              ? ` — ${motivo.specification}`
                              : ''}
                          </li>
                        );
                      })}
                    </ul>
                  </div>
                );
              }
              const elegidos = formulario.motives.filter((motivo) => (
                MotivosDe(catalogos || { motives: [] }, codigo).some((item) => item.code === motivo.code)
              ));
              if (elegidos.length === 0) {
                return null;
              }
              return (
                <div key={codigo}>
                  <h4>{etiqueta}</h4>
                  <ul>
                    {elegidos.map((motivo) => {
                      const catalogo = (catalogos?.motives || []).find((item) => item.code === motivo.code);
                      return (
                        <li key={motivo.code}>
                          {catalogo ? catalogo.label : motivo.code}
                          {motivo.conditions && motivo.conditions.length > 0
                            ? `: ${TextoCondiciones(catalogo, motivo.conditions)}`
                            : ''}
                          {motivo.specification ? ` — ${motivo.specification}` : ''}
                        </li>
                      );
                    })}
                  </ul>
                </div>
              );
            })}
          </article>
          <article className="grupo-motivo">
            <h3>Información complementaria</h3>
            <p>Acciones realizadas previo a la referencia: {formulario.previousActions || 'No disponible'}</p>
            <p>Resultados obtenidos previo a la referencia: {formulario.previousResults || 'No disponible'}</p>
            <p>
              Información complementaria asociada al motivo de referencia:
              {' '}
              {formulario.complementaryInformation || 'No disponible'}
            </p>
          </article>
          {revision && revision.message ? <Aviso>{revision.message}</Aviso> : null}
          {revision && !revision.message ? <p>La validación no reservó el consecutivo.</p> : null}
          <label>
            <input
              type="checkbox"
              checked={confirmado}
              onChange={(evento) => establecerConfirmado(evento.target.checked)}
            />
            Confirmo el envío de esta referencia.
          </label>
          <div className="acciones">
            <button type="button" className="secundario" onClick={Validar}>
              Validar consecutivo y datos
            </button>
            <button
              type="button"
              disabled={!confirmado || !revision || !revision.valid}
              onClick={Enviar}
            >
              Confirmar y enviar referencia
            </button>
          </div>
        </section>
      ) : null}
      <div className="acciones">
        {paso > 0 ? (
          <button type="button" className="secundario" onClick={Retroceder}>Atrás</button>
        ) : null}
        {paso < ETAPAS.length - 1 ? (
          <button type="button" onClick={Continuar}>Continuar</button>
        ) : null}
        <button type="button" className="secundario" onClick={GuardarBorrador}>Guardar borrador</button>
      </div>
    </>
  );
}
