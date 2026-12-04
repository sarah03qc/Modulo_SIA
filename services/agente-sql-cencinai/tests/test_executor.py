from contextlib import contextmanager
from decimal import Decimal
import pytest
import src.agent_ejecutor as executor
from src.services.security_check import SecurityError

class Cursor:
 description = [('total',)]
 def execute(self, sql):
  self.sql = sql
 def fetchmany(self, count):
  return [(Decimal('1.5'),)] * count
 def close(self):
  self.closed = True

class Conn:
 def __init__(self):
  self.cur = Cursor()
 def cursor(self):
  return self.cur

def test_bounded_and_closed(monkeypatch):
 conn = Conn()
 closed = []
 @contextmanager
 def connection():
  try:
   yield conn
  finally:
   closed.append(True)
 monkeypatch.setattr(executor, 'connection', connection)
 monkeypatch.setattr(executor, 'verify_readonly', lambda conn: None)
 monkeypatch.setattr(executor, 'limits', lambda: (3,5))
 result = executor.execute_query('SELECT total FROM dbo.Persona', {'dbo.Persona':{}})
 assert result['row_count']==3 and result['truncated']
 assert len(result['rows'])==3 and closed and conn.cur.closed
 assert result['rows'][0]['total']=='1.5'

def test_invalid_never_connects(monkeypatch):
 def fail():
  pytest.fail('No debe abrir conexión')
 monkeypatch.setattr(executor,'connection',fail)
 with pytest.raises(SecurityError):
  executor.execute_query('DELETE FROM dbo.Persona', {'dbo.Persona':{}})


def test_summary_keeps_unknown_null_and_numeric_counts(monkeypatch):
 import json
 from types import SimpleNamespace
 captured=[]
 class LLM:
  def invoke(self,messages):
   captured.extend(messages)
   return SimpleNamespace(content='NULL: 3524 registros; estado desconocido.')
 monkeypatch.setattr(executor,'build_llm',lambda *args:LLM())
 monkeypatch.setattr(executor,'execute_query',lambda *args:dict(columns=['valor','cantidad'],rows=[dict(valor=None,cantidad=3524)],row_count=1,truncated=False,elapsed_ms=1))
 agent=executor.AgentEjecutor()
 result=agent.run('Muestra el conteo y un valor NULL','SELECT NULL AS valor, COUNT(*) cantidad FROM dbo.CAF_FAMILIA_DETALLE',{'dbo.CAF_FAMILIA_DETALLE':{}})
 payload=json.loads(captured[-1].content)
 assert payload['rows'][0]['valor'] is None
 assert payload['rows'][0]['cantidad']==3524
 assert result['success']


def test_literal_indicator_distribution_has_no_model_state_interpretation():
 from src.agent_ejecutor import literal_indicator_answer
 data=dict(columns=['FAD_inActiva','cantidad'],rows=[dict(FAD_inActiva=None,cantidad=3524)],truncated=False)
 answer=literal_indicator_answer('SELECT FAD_inActiva,COUNT(*) cantidad FROM dbo.CAF_FAMILIA_DETALLE GROUP BY FAD_inActiva',data,{'dbo.CAF_FAMILIA_DETALLE':{}})
 assert 'NULL (desconocido/no registrado)' in answer
 assert '3,524' in answer


@pytest.fixture
def response_context(monkeypatch):
 import json
 from types import SimpleNamespace
 calls=[]
 class LLM:
  def invoke(self,messages):
   calls.append(messages)
   return SimpleNamespace(content='Resultado de prueba.')
 monkeypatch.setattr(executor,'build_llm',lambda *args:LLM())
 def run(rows,question='Lista todas las oficinas locales.'):
  data=dict(columns=list(rows[0]),rows=rows,row_count=len(rows),truncated=False,elapsed_ms=1)
  monkeypatch.setattr(executor,'execute_query',lambda *args:data)
  result=executor.AgentEjecutor().run(question,'SELECT * FROM dbo.CAF_CAT_OFICINA_LOCAL',{'dbo.CAF_CAT_OFICINA_LOCAL':{}})
  return result,json.loads(calls[-1][-1].content),calls[-1]
 return run


@pytest.mark.parametrize('count',[1,41,50,51,200])
def test_dynamic_response_rows_do_not_change_execution_result(response_context,count):
 import json
 rows=[dict(CAT_idOficinaLocal=i,OFL_nombre=f'Oficina {i}') for i in range(count)]
 result,payload,messages=response_context(rows)
 assert payload['included_rows']==min(count,50)
 assert payload['sample_only']==(count>50)
 assert payload['returned_rows']==count
 assert len(json.dumps(payload['rows'],ensure_ascii=False))<=14000
 assert payload['rows']==rows[:50]
 assert result['rows']==rows and result['row_count']==count
 assert not result['truncated']


def test_response_character_budget_marks_real_partial_context(response_context):
 import json
 rows=[dict(nombre='x'*480,descripcion='y'*480,id=i) for i in range(41)]
 result,payload,messages=response_context(rows)
 assert 0<len(payload['rows'])<41
 assert len(json.dumps(payload['rows'],ensure_ascii=False))<=14000
 assert payload['sample_only'] is True
 assert payload['included_rows']==len(payload['rows'])
 assert result['rows']==rows


def test_general_response_instructions_keep_semantic_rules_silent(response_context):
 result,payload,messages=response_context([dict(oficina='Alajuela',personas=10)],'Dame las oficinas locales y su conteo de personas.')
 instructions='\n'.join(message.content for message in messages[:-1])
 assert 'Si la consulta no filtra indicadores, explica' not in instructions
 assert 'Protecciones internas silenciosas' in instructions
 assert 'No menciones indicadores' in instructions
 assert 'NULL significa desconocido/no registrado' in instructions
 assert 'No añadir filtros de estado o eliminación por defecto' in instructions


def test_explicit_bit_distribution_keeps_semantic_cautions():
 data=dict(columns=['BIT_eliminado','cantidad'],rows=[dict(BIT_eliminado=0,cantidad=4695),dict(BIT_eliminado=1,cantidad=5)],truncated=False)
 answer=executor.literal_indicator_answer('SELECT BIT_eliminado,COUNT(*) cantidad FROM dbo.CAF_PERSONA GROUP BY BIT_eliminado',data,{'dbo.CAF_PERSONA':{}})
 assert 'BIT_eliminado' in answer
 assert 'significado de negocio confirmado' in answer
