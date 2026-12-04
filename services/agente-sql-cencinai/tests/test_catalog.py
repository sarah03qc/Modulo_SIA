from src.build_graph import build_graph
from src.enrich_with_LLM_langchain import fingerprint, review_text

def test_composite_foreign_keys_and_inactive_tables():
 pairs=[dict(from_column='A',to_table='dbo.Parent',to_column='A',constraint_name='FK',ordinal=1),dict(from_column='B',to_table='dbo.Parent',to_column='B',constraint_name='FK',ordinal=2)]
 def info(fks,status='active'):
  return dict(description='Propuesta',columns=[],row_count=0,foreign_keys=fks,status=status,example_questions=['¿Cuántas filas hay?'])
 catalog={'dbo.Child':info(pairs),'dbo.Parent':info([]),'dbo.Pending':info([],'pending_review')}
 graph=build_graph(catalog)
 assert 'dbo.Pending' not in graph
 assert len(graph['dbo.Child']['dbo.Parent']['foreign_keys'])==2
 assert len(graph.nodes['dbo.Child']['foreign_keys'])==2
 text=review_text(catalog)
 assert 'dbo.Child' in text and 'posición 2' in text
 changed={**catalog,'dbo.Extra':info([])}
 assert fingerprint(changed)!=fingerprint(catalog)
