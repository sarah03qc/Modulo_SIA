/*
 * Autora y responsable del proyecto: Sarah Priscilla Quesada Chaves.
 * Creación: 2026-12-10. Paso 8: Asistente de datos (RF-105 a RF-111, HU-047, CU-35).
 *
 * Consultas en lenguaje natural sobre datos institucionales de solo lectura.
 * - Solo habla con la API de SIA (POST /api/asistente/consultas); nunca con el servicio Python.
 * - El ámbito y las capacidades los decide el servidor con la sesión; aquí no se eligen.
 * - Paso 8.1: admite preguntas de seguimiento. La memoria conversacional vive en el servidor;
 *   aquí solo se conserva el historial visual y el identificador opaco de la conversación, en
 *   memoria de la aplicación. Se borra con Nueva conversación, al salir o al cambiar de identidad.
 *   No se guarda en el navegador.
 * - Paso 8.2: gráficos de la respuesta. Las órdenes solo visuales ("Mostrame la tabla", "Cambialo a
 *   columnas") se aplican a la respuesta anterior sin llamar a la API ni ejecutar SQL.
 * - Paso 8.3: descargas en PDF y Excel desde las respuestas visibles. Node verifica el sello de cada
 *   respuesta, la sesión y reporting.export; aquí solo se dibuja el gráfico con el tipo elegido.
 *   Una descarga que termina después de Nueva conversación o de un cambio de identidad se descarta.
 */
import { useEffect, useRef, useState } from 'react';
import { Aviso } from '../../componentes/interfaz';
import { DescargarArchivo } from '../../servicios/cliente-api';
import {
  ConsultarAsistente, ConsultarDisponibilidad, ConversacionActual, EliminarConversacion, MAX_PREGUNTA, NormalizarPregunta
} from './cliente-asistente';
import { SugerenciasPara } from './presentacion';
import { ComandoVisual, NOMBRES_TIPO, TipoCompatible } from './visualizacion';
import RespuestaAsistente from './RespuestaAsistente';
import { DescargaConversacion } from './DescargasAsistente';
import {
  DescargarConversacion, DescargarRespuesta, IntercambiosDescargables, MAX_INTERCAMBIOS, MensajeDescarga
} from './exportacion';
import './asistente.css';

let secuencia = 0;

function Compositor({ valor, alCambiar, alEnviar, ocupado, bloqueado, referencia, inicial }) {
  const pregunta = NormalizarPregunta(valor);
  const valida = pregunta.length > 0 && pregunta.length <= MAX_PREGUNTA;
  const restante = MAX_PREGUNTA - valor.length;

  useEffect(() => {
    const campo = referencia.current;
    if (campo) {
      campo.style.height = 'auto';
      campo.style.height = `${Math.min(campo.scrollHeight, 192)}px`;
    }
  }, [valor, referencia]);

  function Enviar(evento) {
    evento.preventDefault();
    if (valida && !ocupado && !bloqueado) {
      alEnviar(pregunta);
    }
  }

  function Teclas(evento) {
    if (evento.key === 'Enter' && !evento.shiftKey && !evento.nativeEvent.isComposing) {
      Enviar(evento);
    }
  }

  return (
    <form className={`asistente-datos-compositor${inicial ? ' inicial' : ''}`} onSubmit={Enviar} aria-label="Preguntar al Asistente de datos">
      <label className="asistente-datos-oculto" htmlFor="asistente-datos-pregunta">Pregunta para el Asistente de datos</label>
      <div className="asistente-datos-caja">
        <textarea
          id="asistente-datos-pregunta"
          ref={referencia}
          rows={1}
          value={valor}
          maxLength={MAX_PREGUNTA}
          placeholder="Escribe tu pregunta, por ejemplo: ¿cuántos casos activos hay por establecimiento?"
          onChange={(evento) => alCambiar(evento.target.value)}
          onKeyDown={Teclas}
          aria-describedby="asistente-datos-ayuda"
        />
        <button type="submit" className="asistente-datos-enviar" disabled={!valida || ocupado || bloqueado}>
          {ocupado ? 'Consultando…' : 'Enviar'}
        </button>
      </div>
      <p id="asistente-datos-ayuda" className="asistente-datos-ayuda">
        Puedes hacer preguntas de seguimiento sobre la consulta anterior, por ejemplo «ahora por región».
        {' '}Enter envía; Mayús + Enter agrega una línea.
        {restante <= 200 ? <span className="asistente-datos-contador">{` Quedan ${restante} caracteres.`}</span> : null}
      </p>
    </form>
  );
}

/**
 * conversacion / alActualizar viven en Aplicacion: sobreviven a la navegación dentro de la sesión
 * y se vacían al salir o al entrar con otra identidad.
 */
export default function AsistenteDatosPagina({
  direccionApi, identidad, contexto, solicitarApi, conversacion = [], alActualizar
}) {
  const [borrador, establecerBorrador] = useState('');
  const [disponible, establecerDisponible] = useState(undefined);
  const campo = useRef(null);
  const final = useRef(null);
  const ultimoTurno = useRef(null);
  // Paso 8.3: contexto vigente de las descargas (identidad y generación de la conversación)
  const generacion = useRef(0);
  const identidadVigente = useRef(identidad);
  const montada = useRef(true);
  identidadVigente.current = identidad;
  const puedeExportar = Boolean(contexto && contexto.puedeExportarAsistente);
  const ocupado = conversacion.some((entrada) => entrada.pendiente);
  const resueltas = conversacion.filter((entrada) => !entrada.pendiente).length;
  const sugerencias = SugerenciasPara(contexto);

  async function Comprobar() {
    establecerDisponible(undefined);
    establecerDisponible(await ConsultarDisponibilidad({ direccionApi, identidad, solicitarApi }));
  }

  useEffect(() => {
    let vigente = true;
    ConsultarDisponibilidad({ direccionApi, identidad, solicitarApi }).then((valor) => {
      if (vigente) {
        establecerDisponible(valor);
      }
    });
    return () => { vigente = false; };
  }, [direccionApi, identidad, solicitarApi]);

  useEffect(() => {
    montada.current = true;
    return () => {
      montada.current = false;
      generacion.current += 1;
    };
  }, []);

  /*
    Ejecuta una descarga y solo la entrega si la sesión y la conversación siguen siendo las mismas.
    Devuelve { ok, mensaje } para el estado del menú.
  */
  async function Entregar(trabajo) {
    const inicio = { generacion: generacion.current, identidad };
    try {
      const archivo = await trabajo();
      if (!montada.current || generacion.current !== inicio.generacion || identidadVigente.current !== inicio.identidad) {
        return { ok: false, mensaje: 'La sesión ya no se encuentra vigente; la descarga se canceló.' };
      }
      DescargarArchivo(archivo.blob, archivo.nombre);
      return { ok: true, mensaje: 'Descarga iniciada.' };
    } catch (fallo) {
      return { ok: false, mensaje: MensajeDescarga(fallo) };
    }
  }

  function DescargaDeEntrada(entrada) {
    if (!puedeExportar) {
      return null;
    }
    return ({ formato, modo }) => Entregar(() => DescargarRespuesta({
      direccionApi, identidad, entrada, formato, modo, solicitarApi
    }));
  }

  function DescargarTodo(opciones) {
    return Entregar(() => DescargarConversacion({
      direccionApi, identidad, conversacion, opciones, solicitarApi
    }));
  }

  useEffect(() => {
    if (final.current && typeof final.current.scrollIntoView === 'function') {
      final.current.scrollIntoView({ block: 'end', behavior: 'smooth' });
    }
  }, [conversacion.length]);

  // Al llegar una respuesta, se muestra desde su inicio (la pregunta) para leerla completa.
  useEffect(() => {
    if (resueltas > 0 && ultimoTurno.current && typeof ultimoTurno.current.scrollIntoView === 'function') {
      ultimoTurno.current.scrollIntoView({ block: 'start', behavior: 'smooth' });
    }
  }, [resueltas]);

  function CambiarVista(id, vista) {
    alActualizar((anterior) => anterior.map((e) => (e.id === id ? { ...e, vista } : e)));
  }

  /*
    Orden visual sobre la última respuesta con tabla: se resuelve aquí, sin solicitud.
    Devuelve true si la atendió.
  */
  function AplicarComandoVisual(pregunta, id) {
    const comando = ComandoVisual(pregunta);
    const ultima = [...conversacion].reverse().find((e) => !e.local && e.resultado && e.resultado.tipo === 'respuesta'
      && e.resultado.datos.status === 'exito' && e.resultado.datos.table && e.resultado.datos.table.display
      && e.resultado.datos.table.display.rows.length > 0);
    if (!comando || !ultima) {
      return false;
    }
    const especificacion = ultima.resultado.datos.visualization;
    let mensaje;
    let vista = null;
    if (comando.vista === 'tabla') {
      vista = { modo: 'tabla', tipo: ultima.vista ? ultima.vista.tipo : null };
      mensaje = 'Muestro la tabla de la respuesta anterior, sin una nueva consulta.';
    } else if (!especificacion || !especificacion.eligible) {
      mensaje = (especificacion && especificacion.message) || 'Este resultado no tiene un gráfico adecuado; se mantiene la tabla.';
    } else {
      const tipo = TipoCompatible(especificacion, comando.tipo);
      if (tipo) {
        vista = { modo: 'grafico', tipo };
        mensaje = `Muestro la respuesta anterior como gráfico de ${NOMBRES_TIPO[tipo].toLowerCase()}, sin una nueva consulta.`;
      } else {
        mensaje = `Ese tipo de gráfico no es adecuado para la respuesta anterior. Tipos disponibles: ${especificacion.alternatives
          .map((t) => NOMBRES_TIPO[t].toLowerCase()).join(', ')}.`;
      }
    }
    alActualizar((anterior) => [
      ...anterior.map((e) => (vista && e.id === ultima.id ? { ...e, vista } : e)),
      { id, pregunta, pendiente: false, local: true, mensaje }
    ]);
    establecerBorrador('');
    return true;
  }

  async function Preguntar(pregunta) {
    if (ocupado) {
      return;
    }
    secuencia += 1;
    const id = `${Date.now()}-${secuencia}`;
    if (AplicarComandoVisual(pregunta, id)) {
      return;
    }
    alActualizar((anterior) => [...anterior, { id, pregunta, pendiente: true, resultado: null }]);
    establecerBorrador('');
    const conversacionId = ConversacionActual(conversacion);
    const resultado = await ConsultarAsistente({ direccionApi, identidad, pregunta, conversacionId, solicitarApi });
    alActualizar((anterior) => anterior.map((e) => (e.id === id ? { ...e, pendiente: false, resultado } : e)));
    if (resultado.tipo === 'error' && resultado.codigo === 'HTTP_503') {
      establecerDisponible(false);
    }
    if (campo.current) {
      campo.current.focus();
    }
  }

  function Editar(pregunta) {
    establecerBorrador(pregunta);
    if (campo.current) {
      campo.current.focus();
    }
  }

  function Sugerir(pregunta) {
    establecerBorrador(pregunta);
    if (campo.current) {
      campo.current.focus();
    }
  }

  function Nueva() {
    generacion.current += 1;
    EliminarConversacion({ direccionApi, identidad, conversacionId: ConversacionActual(conversacion), solicitarApi });
    alActualizar(() => []);
    establecerBorrador('');
    if (campo.current) {
      campo.current.focus();
    }
  }

  const vacia = conversacion.length === 0;
  const aviso = disponible === false ? (
    <div className="asistente-datos-disponibilidad">
      <Aviso tipo="pendiente">
        El Asistente de datos no está disponible en este momento. El resto de SIA sigue funcionando.
      </Aviso>
      <button type="button" className="secundario" onClick={Comprobar}>Comprobar de nuevo</button>
    </div>
  ) : null;
  const compositor = (
    <Compositor
      valor={borrador}
      alCambiar={establecerBorrador}
      alEnviar={Preguntar}
      ocupado={ocupado}
      bloqueado={disponible === false}
      referencia={campo}
      inicial={vacia}
    />
  );

  return (
    <section className={`asistente-datos${vacia ? ' vacia' : ''}`} aria-labelledby="asistente-datos-titulo">
      <header className="asistente-datos-encabezado">
        <div>
          <p className="contexto">Análisis</p>
          <h1 id="asistente-datos-titulo">Asistente de datos</h1>
        </div>
        {!vacia ? (
          <div className="asistente-datos-encabezado-acciones">
            {puedeExportar ? (
              <DescargaConversacion
                total={IntercambiosDescargables(conversacion).length}
                maximo={MAX_INTERCAMBIOS}
                deshabilitado={ocupado}
                alDescargar={DescargarTodo}
              />
            ) : null}
            <button type="button" className="secundario" onClick={Nueva} disabled={ocupado}>Nueva conversación</button>
          </div>
        ) : null}
      </header>

      {vacia ? (
        <div className="asistente-datos-inicio">
          <h2>¿Qué información necesitas consultar?</h2>
          <p className="introduccion">Explora los datos institucionales mediante preguntas en lenguaje natural.</p>
          {aviso}
          {compositor}
          {sugerencias.length ? (
            <div className="asistente-datos-sugerencias">
              <p id="asistente-datos-sugerencias-titulo">Puedes empezar con:</p>
              <ul aria-labelledby="asistente-datos-sugerencias-titulo">
                {sugerencias.map((texto) => (
                  <li key={texto}>
                    <button type="button" className="asistente-datos-sugerencia" onClick={() => Sugerir(texto)}>{texto}</button>
                  </li>
                ))}
              </ul>
            </div>
          ) : null}
          <p className="asistente-datos-alcance">
            Solo lectura. Las respuestas se limitan a la información autorizada para tu perfil y ámbito.
          </p>
        </div>
      ) : (
        <>
          <ol className="asistente-datos-conversacion" aria-label="Conversación con el Asistente de datos">
            {conversacion.map((entrada, indice) => (
              <li
                key={entrada.id}
                className="asistente-datos-turno"
                ref={indice === conversacion.length - 1 ? ultimoTurno : undefined}
              >
                <div className="asistente-datos-pregunta">
                  <p>{entrada.pregunta}</p>
                  {!entrada.pendiente ? (
                    <button type="button" className="asistente-datos-reusar" onClick={() => Editar(entrada.pregunta)}>
                      Usar esta pregunta
                    </button>
                  ) : null}
                </div>
                {entrada.pendiente ? (
                  <p className="asistente-datos-procesando" role="status">
                    <span className="puntos" aria-hidden="true"><span /><span /><span /></span>
                    Consultando los datos…
                  </p>
                ) : entrada.local ? (
                  <p className="asistente-datos-respuesta asistente-datos-local" role="status">{entrada.mensaje}</p>
                ) : (
                  <RespuestaAsistente
                    resultado={entrada.resultado}
                    pregunta={entrada.pregunta}
                    alReintentar={Preguntar}
                    alEditar={Editar}
                    vista={entrada.vista || null}
                    alCambiarVista={(vista) => CambiarVista(entrada.id, vista)}
                    descarga={DescargaDeEntrada(entrada)}
                  />
                )}
              </li>
            ))}
          </ol>
          <div ref={final} />
          <div className="asistente-datos-zona-compositor">
            {aviso}
            {compositor}
          </div>
        </>
      )}
    </section>
  );
}
