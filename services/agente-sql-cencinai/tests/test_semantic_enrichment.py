import json
import src.enrich_with_LLM_langchain as semantic


def test_strict_schema_and_pending_review(monkeypatch):
    calls = []

    class LLM:
        def with_structured_output(self, schema, *, method, strict):
            assert method == 'json_schema' and strict is True
            definition = schema.model_json_schema()
            assert definition['additionalProperties'] is False
            assert definition['$defs']['ColumnDescription']['additionalProperties'] is False
            return self

        def invoke(self, prompt):
            calls.append(prompt)
            return semantic.Description(
                table_description='Propuesta pendiente',
                column_descriptions=[semantic.ColumnDescription(column_name='Id', description='Identificador')],
                example_questions=['Cuantos registros hay'],
            )

    monkeypatch.setattr(semantic, 'build_llm', lambda *args: LLM())
    raw = {'dbo.Test': {'columns': [{'name': 'Id'}], 'foreign_keys': [], 'description': None}}
    result = semantic.enrich(raw)
    assert result['dbo.Test']['status'] == 'pending_review'
    assert result['dbo.Test']['columns'][0]['description'] == 'Identificador'
    assert raw['dbo.Test']['description'] is None
    assert 'sample_rows' not in calls[0]


def test_review_distinguishes_inferred_relationships():
    info = dict(description='Pendiente', row_count=10, foreign_keys=[], example_questions=['Pregunta'],
        relationship_proposals=[dict(from_table='dbo.A', from_column='B', to_table='dbo.B',
            to_column='Id', orphan_rows=0, null_rows=1, source_type='int', target_type='int', note='Sin aprobar')])
    text = semantic.review_text({'dbo.A': info})
    assert 'pending_review' in text and '10' in text
    assert 'no son FK' in text and 'Sin aprobar' in text
