"""SIA-CENCINAI multibase chatbot: functional test interface (Paso 6).

Streamlit is an evaluation tool ahead of React. Each question is processed independently by
MultibasePipeline; the history is only visual (no conversational memory). The interface shows
the user part of each ChatResponse and, in an expandable section, the technical part. It never
shows model reasoning, credentials, rejected SQL or server messages.
The historical single-base interface is kept in app_historico.py.
"""
import streamlit as st

from src.result_presentation import display_table, is_single_value, rows_caption

st.set_page_config(page_title="Consultas SIA-CENCINAI", page_icon="💬", layout="centered")
st.markdown("""<style>
.block-container {padding-top: 2rem; max-width: 860px;}
div[data-testid="stChatMessage"] {border-radius: 12px;}
.sia-badge {display:inline-block; padding:2px 10px; border-radius:999px; font-size:0.78rem;
            background:rgba(49,130,206,0.12); color:#2b6cb0; margin-right:6px;}
</style>""", unsafe_allow_html=True)

HISTORY_LIMIT = 40
EXAMPLES = (
    "¿Cuántos centros hay en cada región? Necesito el nombre de la región.",
    "¿Cuántas referencias formales hay por estado y por nombre de la vía de ingreso?",
    "¿Cuántas atenciones individuales hubo en 2025 según el sexo registrado de la persona en la red? Muestra la descripción del sexo.",
)
STATUS_TITLES = {
    "aclaracion": ("Necesito una aclaración", "❓"),
    "abstencion": ("No puedo responder con los datos autorizados", "🚫"),
    "error_controlado": ("No se completó la consulta", "⚠️"),
    "bloqueo_seguridad": ("Consulta bloqueada por seguridad", "🔒"),
}
COMPONENT_LABELS = {"validacion_pregunta": "Validación de la pregunta", "contexto": "Contexto (esquema completo)",
                    "generacion": "Generación SQL", "correccion": "Autocorrección", "ejecucion": "Ejecución SQL",
                    "presentacion": "Etiquetas de catálogo", "respuesta": "Respuesta natural"}


@st.cache_resource(show_spinner="Preparando el servicio de consultas…")
def load_pipeline():
    """Graph, semantic knowledge, context and models are loaded and verified once per process."""
    from src.multibase_pipeline import MultibasePipeline
    return MultibasePipeline.from_config()


def get_pipeline():
    if "pipeline" in st.session_state:                 # injected (tests) or already resolved
        return st.session_state.pipeline, None
    from src.inference import InferenceConfigError
    from src.multibase_pipeline import PipelineInitError
    try:
        return load_pipeline(), None
    except (InferenceConfigError, PipelineInitError) as exc:
        return None, str(exc)
    except Exception:                                    # no internals in the interface
        return None, "No se pudo iniciar el servicio de consultas. Revisa la configuración con el diagnóstico."


def show_technical(data):
    with st.expander("Detalles técnicos"):
        if data.get("sql"):
            st.markdown("**SQL autorizado y ejecutado**")
            st.code(data["sql"], language="sql")
        if data.get("sources"):
            st.markdown("**Fuentes consultadas:** " + ", ".join(f"`{s}`" for s in data["sources"]))
        interpretation = data.get("interpretation")
        if interpretation:
            marks = {"coherente": "✓ coherente con el SQL", "incoherente": "✗ no coincide con el SQL",
                     "no_verificable": "· no verificable"}
            declared, checks = interpretation["declared"], interpretation["checks"]
            lines = ["**Interpretación declarada por el modelo** (no es un hecho verificado):"]
            for key, label in (("unidad", "Unidad"), ("poblacion", "Población"), ("periodo", "Período"),
                               ("fuente", "Fuente"), ("filtros", "Filtros"), ("supuestos", "Supuestos")):
                value = declared.get(key)
                if value:
                    text = "; ".join(value) if isinstance(value, list) else value
                    status = f" — {marks[checks[key]]}" if key in checks else ""
                    lines.append(f"- {label}: {text}{status}")
            if checks.get("filtros_no_declarados"):
                lines.append("- Filtros del SQL no declarados: " + ", ".join(f"`{x}`" for x in checks["filtros_no_declarados"]))
            st.markdown("\n".join(lines))
        auto = data.get("autocorrection") or {}
        if auto:
            if auto.get("recovered"):
                text = f"aplicada: el primer intento fue rechazado ({auto.get('first_code')}) y la corrección fue aprobada."
            elif auto.get("attempted"):
                text = f"intentada sin éxito (primer rechazo: {auto.get('first_code')})."
            else:
                text = "no fue necesaria." if auto.get("enabled") else "desactivada."
            st.markdown("**Autocorrección:** " + text)
        tech = data.get("technical") or {}
        labeled = (tech.get("presentation") or {}).get("labeled_columns")
        if labeled:
            st.markdown("**Descripciones de catálogo para:** " + ", ".join(f"`{c}`" for c in labeled))
        if tech.get("code"):
            st.markdown(f"**Código de diagnóstico:** `{tech['code']}`")
        if tech.get("ambiguity_rule"):
            st.markdown(f"**Ambigüedad documentada:** `{tech['ambiguity_rule']}` (término: «{tech.get('ambiguity_term')}»)")
        rows = []
        for key, label in COMPONENT_LABELS.items():
            usage = (data.get("usage") or {}).get(key)
            if usage:
                rows.append({"Componente": label, "Segundos": usage["seconds"], "Llamadas LLM": usage["llm_calls"],
                             "Tokens entrada": usage["input_tokens"], "Tokens salida": usage["output_tokens"],
                             "Modelo": usage.get("model") or "—"})
        if rows:
            st.dataframe(rows, hide_index=True, use_container_width=True)
        totals = data.get("totals") or {}
        cost = totals.get("cost_usd")
        st.caption(f"Total {data.get('total_seconds', 0)} s · {totals.get('llm_calls', 0)} llamadas · "
                   f"{totals.get('input_tokens', 0)} + {totals.get('output_tokens', 0)} tokens"
                   + (f" · costo estimado US$ {cost:.4f}" if cost is not None else "")
                   + (f" · respuesta {data['answer_mode']}" if data.get("answer_mode") else "")
                   + f" · solicitud {data.get('request_id', '')}")


def show_response(data):
    status = data["status"]
    if status == "exito":
        st.markdown(data["message"])
        notes = data.get("notes") or []
        if notes:
            # Paso 7.2.1: the figure comes from the executed query; the reading and assumptions are the
            # model's declaration (not verified institutional facts); warnings flag contradictions.
            labels = {"interpretacion": "Interpretación de la consulta", "supuesto": "Supuesto no verificado",
                      "advertencia": "⚠️ Advertencia"}
            lines = [f"**{labels.get(n['kind'], n['kind'])}:** {n['text']}" for n in notes]
            st.caption("La cifra proviene de la consulta ejecutada. Lo siguiente lo declaró el modelo y no está verificado como hecho institucional.")
            st.markdown("  \n".join(lines))
        table = data.get("table")
        # A single value is already in the answer; empty results need no table. Truncation is
        # explained once, in the answer, and summarized in the caption.
        if table and table["rows"] and not is_single_value(table):
            shown = display_table(table)
            st.dataframe(shown["rows"], column_order=shown["columns"], hide_index=True, use_container_width=True)
            st.caption(rows_caption(table))
    else:
        title, icon = STATUS_TITLES[status]
        if status in ("error_controlado", "bloqueo_seguridad"):
            st.error(f"**{title}.** {data['message']}", icon=icon)
        else:                       # clarifications and abstentions are already natural sentences
            st.info(data["message"], icon=icon)
    show_technical(data)


if "messages" not in st.session_state:
    st.session_state.messages = []

pipeline, init_error = get_pipeline()

with st.sidebar:
    st.markdown("### SIA-CENCINAI")
    if st.button("Nueva conversación", key="nueva_conversacion", use_container_width=True, type="primary"):
        st.session_state.messages = []
        st.rerun()
    st.markdown("**Ejemplos**")
    example = None
    for i, text in enumerate(EXAMPLES):
        if st.button(text, key=f"example_{i}", use_container_width=True, disabled=pipeline is None):
            example = text
    info = getattr(pipeline, "info", {}) or {}
    inference = info.get("inference") or {}
    if inference:
        st.divider()
        st.caption(f"Entorno: {inference.get('environment')} · datos sintéticos  \n"
                   f"Modelo: {inference.get('generator_model')} ({inference.get('provider')})  \n"
                   f"Autocorrección: {'activada' if inference.get('autocorrection') else 'desactivada'} · "
                   f"respuesta: {inference.get('synthesis_mode')}  \n"
                   f"Esquema: {info.get('entities')} entidades, {info.get('relationships')} relaciones")

st.title("Consultas SIA-CENCINAI")
st.markdown('<span class="sia-badge">Desarrollo</span><span class="sia-badge">Datos sintéticos</span>'
            '<span class="sia-badge">Solo lectura</span>', unsafe_allow_html=True)
st.caption("Pregunta sobre SIA-CENCINAI y SIDINACC. Cada pregunta se responde de forma independiente.")
if init_error:
    st.info(init_error)

conversation = st.container()
with conversation:
    for message in st.session_state.messages:
        with st.chat_message(message["role"]):
            if message["role"] == "user":
                st.markdown(message["content"])
            else:
                show_response(message["response"])

question = st.chat_input("Escribe tu pregunta…", disabled=pipeline is None, max_chars=2000) or example

if question and pipeline is not None:
    st.session_state.messages.append({"role": "user", "content": question})
    with conversation.chat_message("user"):
        st.markdown(question)
    with conversation.chat_message("assistant"):
        with st.spinner("Consultando las bases de datos…"):
            try:
                response = pipeline.run(question).to_dict()
            except Exception:
                response = {"status": "error_controlado", "message": "No se pudo completar la consulta por un error inesperado.",
                            "technical": {"code": "UNEXPECTED_ERROR"}}
        st.session_state.messages.append({"role": "assistant", "response": response})
        show_response(response)
    st.session_state.messages = st.session_state.messages[-HISTORY_LIMIT:]
