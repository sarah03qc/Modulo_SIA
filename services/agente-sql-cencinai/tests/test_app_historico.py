from pathlib import Path
APP = Path(__file__).resolve().parent.parent / "app_historico.py"
from streamlit.testing.v1 import AppTest
import pytest

def test_unconfigured_chat_is_safe(monkeypatch, tmp_path):
 monkeypatch.setattr('src.project_paths.resolve_graph_path', lambda: tmp_path / 'absent.pkl')
 app=AppTest.from_file(APP).run(timeout=30)
 assert not app.exception
 assert app.title[0].value=='Consultas CEN-CINAI'
 assert app.chat_input[0].disabled
 assert len(app.info)==1

def test_paginated_history():
 app=AppTest.from_file(APP)
 rows=[{'total':i} for i in range(43)]
 result=dict(success=True, exploration={'tables':['dbo.Persona']},generation={'sql':'SELECT total FROM dbo.Persona'},execution=dict(answer='Resultado de prueba',rows=rows,row_count=43,elapsed_ms=2,truncated=False))
 app.session_state['messages']=[dict(role='assistant',result=result)]
 app.run(timeout=30)
 assert not app.exception
 assert len(app.dataframe[0].value)==20
 app.number_input[0].set_value(3).run()
 assert len(app.dataframe[0].value)==3
 app.button[0].click().run()
 assert len(app.chat_message)==0


@pytest.mark.parametrize('row_count', [1,20])
def test_small_results_have_no_pagination(row_count):
 app=AppTest.from_file(APP)
 rows=[{'total':i} for i in range(row_count)]
 result=dict(success=True,exploration={'tables':['dbo.Persona']},generation={'sql':'SELECT total FROM dbo.Persona'},execution=dict(answer='Respuesta',rows=rows,row_count=row_count,elapsed_ms=2,truncated=False))
 app.session_state['messages']=[dict(role='assistant',result=result)]
 app.run(timeout=30)
 assert not app.exception
 assert len(app.dataframe[0].value)==row_count
 assert not app.number_input
 assert not any('Página' in caption.value for caption in app.caption)
 assert [caption.value for caption in app.caption][0]=='Conversa con la base de datos sintética.'
 assert not any('Las consultas generales' in caption.value for caption in app.caption)


def test_four_submissions_render_above_inline_input():
 class PresentationPipeline:
  def run(self,question):
   return dict(success=True,exploration={'tables':['dbo.Persona']},generation={'sql':'SELECT total FROM dbo.Persona'},execution=dict(answer='Respuesta '+question,rows=[{'total':1}],row_count=1,elapsed_ms=2,truncated=False))
 app=AppTest.from_file(APP)
 app.session_state['pipeline']=PresentationPipeline()
 app.run(timeout=30)
 for i in range(4):
  app.chat_input[0].set_value(f'Pregunta {i+1}').run(timeout=30)
  assert not app.exception
  elements=list(app.main)
  input_index=next(index for index,element in enumerate(elements) if element.type=='chat_input')
  message_indices=[index for index,element in enumerate(elements) if element.type=='chat_message']
  assert len(message_indices)==2*(i+1)
  assert max(message_indices)<input_index
 assert len(app.dataframe)==4
