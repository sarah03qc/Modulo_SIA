from types import SimpleNamespace
import networkx as nx
from src.query_pipeline import QueryPipeline

class ExplorerAgent:
 def retrieve(self, question):
  return {'tables':['dbo.Persona'],'reasoning':'conteo'}

class Generator:
 def __init__(self,sql):
  self.sql=sql
 def generate_sql_query(self,*args):
  return {'success':True,'sql':self.sql}

class Executor:
 def __init__(self):
  self.calls=0
 def run(self,question,sql,context):
  self.calls+=1
  return {'success':True,'rows':[{'total':self.calls}],'answer':str(self.calls)}

def pipeline(sql):
 graph=nx.DiGraph()
 graph.add_node('dbo.Persona',columns=[{'name':'Id','type':'int'}])
 executor=Executor()
 return QueryPipeline(SimpleNamespace(graph=graph),ExplorerAgent(),Generator(sql),executor)

def test_real_validation_between_generation_and_execution():
 p=pipeline('SELECT * FROM dbo.Otra')
 assert p.run('personas')['stage']=='validation'
 assert p.executor.calls==0

def test_repeated_question_gets_fresh_data():
 p=pipeline('SELECT COUNT(*) AS total FROM dbo.Persona')
 first=p.run('personas')
 second=p.run('personas')
 assert first['success'] and second['success']
 assert first['execution']['rows']!=second['execution']['rows']
