"""Paso 6: Streamlit test interface of the multibase chatbot. The pipeline is the real one with a
scripted model and a simulated SQL Server (tests/pipeline_doubles.py)."""
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from pipeline_doubles import DELETE, MULTI, UNAPPROVED, FakeDatabase, make_pipeline
from scripts import evaluate_ideal_context as E

APP = Path(__file__).resolve().parent.parent / "app.py"


@pytest.fixture(scope="module")
def full():
    from src.context_providers import FullSchemaProvider
    return FullSchemaProvider(E.load_graph()).build("")


def start(pipeline):
    app = AppTest.from_file(APP)
    app.session_state["pipeline"] = pipeline
    return app.run(timeout=60)


def texts(app):
    return " ".join([m.value for m in app.markdown] + [i.value for i in app.info] + [e.value for e in app.error]
                    + [c.value for c in app.code] + [c.value for c in app.caption] + [w.value for w in app.warning])


def test_configuration_error_disables_the_chat(monkeypatch):
    monkeypatch.setenv("SIA_ENTORNO", "invalido")
    app = AppTest.from_file(APP).run(timeout=60)
    assert not app.exception
    assert app.title[0].value == "Consultas SIA-CENCINAI"
    assert app.chat_input[0].disabled and any("SIA_ENTORNO" in i.value for i in app.info)


def test_success_with_table_and_technical_section(full):
    rows = [{"region": "Central", "centros": 12}, {"region": "Brunca", "centros": 5}]
    pipeline, db = make_pipeline(full, [UNAPPROVED, MULTI], FakeDatabase(rows=rows))
    app = start(pipeline)
    app.chat_input[0].set_value("¿Cuántos centros hay por región?").run(timeout=60)
    assert not app.exception and db.calls == [MULTI]
    assert len(app.chat_message) == 2 and len(app.dataframe) >= 2       # result + usage table
    assert list(app.dataframe[0].value.columns) == ["Región", "Centros"]
    shown = texts(app)
    assert "Encontré 2 resultados por región" in shown and "2 filas" in shown and MULTI in shown and "Fuentes consultadas" in shown
    assert "aplicada" in shown and "UNAPPROVED_JOIN" in shown
    assert UNAPPROVED not in shown, "rejected SQL is never displayed"
    assert app.expander[0].label == "Detalles técnicos"


def test_security_block_and_clarification_messages(full):
    pipeline, db = make_pipeline(full, [DELETE, "ERROR:La pregunta es ambigua: indica el tipo de evaluación."])
    app = start(pipeline)
    app.chat_input[0].set_value("¿Qué pasa con los casos viejos?").run(timeout=60)
    app.chat_input[0].set_value("¿Cuántas evaluaciones hubo?").run(timeout=60)
    assert not app.exception and db.calls == []
    assert any("Consulta bloqueada por seguridad" in e.value for e in app.error)
    assert any("evaluaciones nutricionales" in i.value for i in app.info), "documented ambiguity, asked before generating"
    assert DELETE not in texts(app) and not app.code
    assert len(app.chat_message) == 4 and not [d for d in app.dataframe if "region" in d.value.columns]


def test_truncated_warning_and_new_conversation(full):
    rows = [{"n": i} for i in range(200)]
    pipeline, _ = make_pipeline(full, [MULTI], FakeDatabase(rows=rows, truncated=True))
    app = start(pipeline)
    app.chat_input[0].set_value("Lista todo").run(timeout=60)
    assert "supera el límite de 200 filas" in texts(app) and not app.warning
    assert "Se muestran las primeras 200 filas de un resultado más amplio." in texts(app)
    app.button(key="nueva_conversacion").click().run(timeout=60)
    assert len(app.chat_message) == 0 and app.session_state["messages"] == []


def test_history_is_visual_and_questions_are_independent(full):
    pipeline, _ = make_pipeline(full, [MULTI, MULTI, MULTI])
    app = start(pipeline)
    for i in range(3):
        app.chat_input[0].set_value(f"Pregunta {i + 1}").run(timeout=60)
        assert not app.exception and len(app.chat_message) == 2 * (i + 1)   # input stays pinned below
    prompts = [messages[1].content for messages in pipeline.recorder.llm.messages]
    assert "Pregunta 3" in prompts[2] and "Pregunta 1" not in prompts[2], "no conversational memory"
    assert len(app.chat_message) == 6


def test_single_value_has_no_redundant_table_and_identifiers_show_descriptions(full):
    from test_result_presentation import BY_OFFICE, OFFICE_LABELS, OFFICE_ROWS
    pipeline, _ = make_pipeline(full, [MULTI, BY_OFFICE], FakeDatabase(rows=[{"total_casos": 797}]))
    app = start(pipeline)
    app.chat_input[0].set_value("¿Cuántos casos activos hay?").run(timeout=60)
    assert not app.exception and "797" in texts(app)
    assert not [d for d in app.dataframe if "Total de casos" in d.value.columns], "no table for a single value"
    assert not any(c.value.endswith("filas") or c.value == "1 fila" for c in app.caption)
    pipeline.execute.rows, pipeline.execute.lookups = OFFICE_ROWS, OFFICE_LABELS
    app.chat_input[0].set_value("¿Cuántos establecimientos hay por oficina local?").run(timeout=60)
    table = next(d.value for d in app.dataframe if "Oficina local" in d.value.columns)
    assert list(table.columns) == ["Oficina local", "Establecimientos"] and table.iloc[0, 0] == "Oficina Norte"
    assert "Descripciones de catálogo para" in texts(app)
