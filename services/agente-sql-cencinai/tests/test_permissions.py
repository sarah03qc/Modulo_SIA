import pytest
from src.db import verify_readonly, ConfigurationError

class Cursor:
 def __init__(self,role=(0,0,1),db=None,objects=None):
  self.role=role
  self.db=db or ['CONNECT','SELECT','VIEW DEFINITION']
  self.objects=objects or ['SELECT']
 def execute(self,sql,*args):
  self.sql=sql
 def fetchone(self):
  return self.role
 def fetchall(self):
  if "'DATABASE'" in self.sql:
   return [(p,) for p in self.db]
  if "'SERVER'" in self.sql:
   return [('CONNECT SQL',),('VIEW ANY DATABASE',)]
  if 'FROM sys.schemas' in self.sql:
   return [('dbo',)]
  if "'SCHEMA'" in self.sql:
   return [('SELECT',)]
  if 'FROM sys.objects' in self.sql:
   return [('[dbo].[Persona]',)]
  return [(p,) for p in self.objects]

class Conn:
 def __init__(self,**kwargs):
  self.cur=Cursor(**kwargs)
 def cursor(self):
  return self.cur

def test_readonly_permissions():
 verify_readonly(Conn())

@pytest.mark.parametrize('kwargs',[{'role':(1,0,1)},{'role':(0,1,1)},{'role':(0,0,0)},{'role':(None,0,1)},{'db':['SELECT','CONTROL']},{'objects':['SELECT','UPDATE']},{'objects':['SELECT','EXECUTE']}])
def test_rejects_elevated_or_unknown_permissions(kwargs):
 with pytest.raises(ConfigurationError):
  verify_readonly(Conn(**kwargs))


def test_sql_server_metadata_definition_permissions_are_readonly():
 verify_readonly(Conn(db=['CONNECT','SELECT','VIEW DEFINITION','VIEW SECURITY DEFINITION','VIEW PERFORMANCE DEFINITION']))

@pytest.mark.parametrize('permission',['INSERT','UPDATE','DELETE','ALTER','CREATE TABLE','CREATE VIEW','CREATE PROCEDURE','CONTROL','TAKE OWNERSHIP','ALTER ANY ROLE','ALTER ANY USER'])
def test_database_write_and_ddl_permissions_remain_rejected(permission):
 with pytest.raises(ConfigurationError):
  verify_readonly(Conn(db=['CONNECT','SELECT',permission]))
