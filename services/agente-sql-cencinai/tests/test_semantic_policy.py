import pytest
from src.semantic_policy import clarification, validate_semantics
from src.services.security_check import SecurityError
from src.build_graph import build_graph


@pytest.mark.parametrize('question', ['¿Cuántas familias activas hay?', 'Personas en el período actual', 'Establecimientos vigentes', 'Personas eliminadas'])
def test_unresolved_requests_need_clarification(question):
    assert clarification(question)


def test_literal_distribution_and_explicit_year_allowed():
    assert clarification('Distribución de BIT_eliminado') is None
    assert clarification('Personas distintas en el período 2026') is None
    validate_semantics('SELECT BIT_eliminado, COUNT(*) FROM dbo.CAF_PERSONA GROUP BY BIT_eliminado',
        'Distribución de BIT_eliminado', {'dbo.CAF_PERSONA':{}})


@pytest.mark.parametrize('sql', ['SELECT COUNT(*) FROM dbo.CAF_PERSONA WHERE BIT_eliminado=0',
    'SELECT MAX(RCS_idPeriodo) FROM dbo.RCS_PERIODO'])
def test_no_implicit_business_filters(sql):
    with pytest.raises(SecurityError):
        validate_semantics(sql, '¿Cuántas personas hay?', {'dbo.CAF_PERSONA':{},'dbo.RCS_PERIODO':{}})


def test_unknown_null_indicator_cannot_be_silently_converted_to_zero():
    with pytest.raises(SecurityError):
        validate_semantics('SELECT COALESCE(FAD_inActiva,0) FROM dbo.CAF_FAMILIA_DETALLE',
            'Distribución literal de FAD_inActiva', {'dbo.CAF_FAMILIA_DETALLE':{}})


def test_inferred_links_are_not_physical_foreign_keys():
    base = dict(status='active', description='tabla', columns=[],row_count=0,foreign_keys=[])
    graph = build_graph({'dbo.A':dict(base,inferred_relationships=[dict(status='approved',from_column='B',to_table='dbo.B',to_column='Id')]),'dbo.B':dict(base)})
    relation = graph['dbo.A']['dbo.B']
    assert relation['kind']=='inferred' and relation['is_declared_fk'] is False
    assert relation['foreign_keys']==[]
    assert relation['relationships'][0]['is_declared_fk'] is False
    from src.explorador import Explorer
    explorer = Explorer.__new__(Explorer)
    explorer.graph = graph
    explorer._combined_scores = lambda question: {'dbo.A':1.0,'dbo.B':0.8}
    context = explorer.retrieve('ejemplo', min_score=0)['tables']['dbo.A']
    assert context['foreign_keys']==[]
    assert context['inferred_relationships'][0]['to_table']=='dbo.B'
