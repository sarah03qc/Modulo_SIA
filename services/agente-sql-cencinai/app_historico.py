"""Historical single-base CEN-CINAI chatbot (kept for regression; the multibase interface is app.py)."""
import math
import streamlit as st
from src.project_paths import resolve_graph_path

st.set_page_config(page_title='Consultas CEN-CINAI',page_icon='💬',layout='centered')
# Paso 7.3.1: this historical flow applies no user scope; it only opens with the explicit
# development configuration over synthetic data, never in produccion.
from src.authorization.contract import development_enabled
if not development_enabled():
    st.error('La interfaz histórica no aplica ámbito territorial. Solo se abre con SIA_ENTORNO=desarrollo y '
             'SIA_AUTORIZACION_DESARROLLO=1 sobre las bases sintéticas.')
    st.stop()
st.title('Consultas CEN-CINAI')
st.caption('Conversa con la base de datos sintética.')
if 'messages' not in st.session_state:
    st.session_state.messages = []
if st.sidebar.button('Limpiar conversación', use_container_width=True):
    st.session_state.messages = []
    st.session_state.pop('pipeline',None)
    st.rerun()
ready = resolve_graph_path().exists()
if not ready:
    st.info('Estamos preparando el catálogo de la base de datos. Las consultas estarán disponibles después de su revisión y aprobación.')


def show_result(result, key):
    if not result.get('success'):
        if result.get('stage') == 'clarification':
            st.info(result['error'])
        else:
            st.error(result.get('error','No se pudo completar la consulta.'))
        return
    data = result['execution']
    st.write(data['answer'])
    with st.expander('Ver detalles de la consulta'):
        st.write('Tablas seleccionadas:', ', '.join(result['exploration'].get('tables',[])))
        st.code(result['generation']['sql'],language='sql')
        st.caption(f"{data['row_count']} filas retornadas · {data['elapsed_ms']} ms" + (' · resultado limitado' if data['truncated'] else ''))
        rows = data['rows']
        if rows:
            if len(rows) <= 20:
                st.dataframe(rows,use_container_width=True,hide_index=True)
            else:
                pages = math.ceil(len(rows)/20)
                page = st.number_input('Página de resultados',min_value=1,max_value=pages,value=1,step=1,key=f'page_{key}')
                st.dataframe(rows[(page-1)*20:page*20],use_container_width=True,hide_index=True)
                st.caption(f'Página {page} de {pages}. Máximo 20 filas por página.')

# Both existing and newly submitted messages render above the inline composer.
conversation = st.container()
with conversation:
    for i, message in enumerate(st.session_state.messages):
        with st.chat_message(message['role']):
            if message['role']=='user':
                st.write(message['content'])
            else:
                show_result(message['result'], i)

with st.container():
    question = st.chat_input('¿Qué deseas saber sobre la base de datos?',disabled=not ready,max_chars=2000)

if question:
    st.session_state.messages.append(dict(role='user',content=question))
    with conversation.chat_message('user'):
        st.write(question)
    with conversation.chat_message('assistant'):
        with st.spinner('Consultando la base de datos…'):
            try:
                from src.query_pipeline import QueryPipeline
                if 'pipeline' not in st.session_state:
                    st.session_state.pipeline = QueryPipeline.from_defaults()
                result = st.session_state.pipeline.run(question)
            except Exception:
                result = dict(success=False,error='No se pudo iniciar la consulta. Revisa la configuración y el catálogo con el diagnóstico.')
        st.session_state.messages.append(dict(role='assistant',result=result))
        show_result(result,len(st.session_state.messages)-1)
    # Keep memory bounded. Prior messages are displayed but never sent as database context.
    st.session_state.messages = st.session_state.messages[-40:]
