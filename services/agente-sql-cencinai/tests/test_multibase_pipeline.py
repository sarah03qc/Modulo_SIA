"""Paso 6: multibase pipeline integration with simulated model and SQL Server.
Real components: full-schema context (architecture A), generator prompt and tool parsing,
validator, autocorrection, response composer and contract."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

from pipeline_doubles import (DELETE, MISSING_COLLATE, MULTI, NOTOOL, SIA_ONLY, SID_ONLY, UNAPPROVED, FakeDatabase,
                              SynthesisChat, make_pipeline)
from scripts import evaluate_ideal_context as E
from src.chat_contract import STATUSES, ChatResponse, TableResult
from src.inference import InferenceConfig, InferenceConfigError
from src.multibase_pipeline import MESSAGES, MultibasePipeline, normalize_question
from src.response_composer import ResponseComposer, deterministic_answer, unsupported_numbers

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def full():
    from src.context_providers import FullSchemaProvider
    return FullSchemaProvider(E.load_graph()).build("")


def dump(response):
    return json.dumps(response.to_dict(), ensure_ascii=False, default=str)


# ---- successful queries --------------------------------------------------------------------------
@pytest.mark.parametrize("sql, sources, databases", [
    (SIA_ONLY, ["SIA_CENCINAI.dbo.caso_ai"], ["SIA_CENCINAI"]),
    (SID_ONLY, ["SIDINACC_LOCAL.dbo.CAF_PERSONA"], ["SIDINACC_LOCAL"]),
    (MULTI, ["SIA_CENCINAI.dbo.ate_individual", "SIA_CENCINAI.dbo.caso_ai", "SIDINACC_LOCAL.dbo.CAF_PERSONA"],
     ["SIA_CENCINAI", "SIDINACC_LOCAL"]),
], ids=["solo_SIA", "solo_SIDINACC", "multibase"])
def test_success_by_database_scope(full, sql, sources, databases):
    pipeline, db = make_pipeline(full, [sql], FakeDatabase(rows=[{"n": 42}]))
    response = pipeline.run("¿Cuántos registros hay?")
    assert response.status == "exito" and response.ok
    assert response.sql == sql and db.calls == [sql]
    assert response.sources == sources and response.databases == databases
    assert response.table.rows == [{"n": 42}] and response.table.row_count == 1 and not response.table.truncated
    assert "42" in response.message and response.answer_mode == "determinista"
    assert not response.autocorrection.attempted and response.autocorrection.final_status == "valid_first"
    generation = response.usage["generacion"]
    assert generation.llm_calls == 1 and generation.input_tokens == 1000 and generation.output_tokens == 50
    assert generation.cost_usd == pytest.approx(1000 / 1e6 * 0.33 + 50 / 1e6 * 0.71, abs=1e-6)
    assert "correccion" not in response.usage and response.usage["ejecucion"].seconds >= 0
    assert response.totals()["llm_calls"] == 1


def test_prompt_uses_the_full_schema_and_versioned_knowledge(full):
    pipeline, _ = make_pipeline(full, [SIA_ONLY])
    pipeline.run("¿Cuántos casos hay?")
    system, human = pipeline.recorder.llm.messages[0]
    assert "Contexto multibase (JSON compacto, estrategia full_schema)" in human.content
    assert "¿Cuántos casos hay?" in human.content and "Conocimiento complementario" in system.content
    assert len(full.entities) == 55


# ---- autocorrection -------------------------------------------------------------------------------
def test_successful_autocorrection_executes_only_the_approved_sql(full):
    pipeline, db = make_pipeline(full, [UNAPPROVED, MULTI])
    response = pipeline.run("¿Cuántas atenciones por persona registrada?")
    assert response.status == "exito" and response.sql == MULTI and db.calls == [MULTI]
    auto = response.autocorrection
    assert auto.attempted and auto.recovered and auto.first_code == "UNAPPROVED_JOIN"
    assert response.usage["correccion"].llm_calls == 1 and response.totals()["llm_calls"] == 2
    assert UNAPPROVED not in dump(response), "rejected SQL is never returned"
    correction_prompt = pipeline.recorder.llm.messages[1][1].content
    assert "UNAPPROVED_JOIN" in correction_prompt and "Corrección única" in correction_prompt


def test_failed_autocorrection_is_a_controlled_error_without_execution(full):
    pipeline, db = make_pipeline(full, [UNAPPROVED, MISSING_COLLATE])
    response = pipeline.run("¿Cuántas atenciones por persona registrada?")
    assert response.status == "error_controlado" and response.message == MESSAGES["unbuildable"]
    assert db.calls == [] and response.sql is None and response.table is None and response.sources == []
    assert response.technical["code"] == "MISSING_COLLATE" and response.autocorrection.attempted
    assert UNAPPROVED not in dump(response) and MISSING_COLLATE not in dump(response)


def test_disabled_autocorrection_makes_one_call(full):
    pipeline, db = make_pipeline(full, [UNAPPROVED, MULTI], autocorrection=False)
    response = pipeline.run("q")
    assert response.status == "error_controlado" and db.calls == [] and len(pipeline.recorder.llm.messages) == 1
    assert not response.autocorrection.enabled and response.technical["final_status"] == "autocorrection_disabled"


# ---- abstention, clarification and question validation ---------------------------------------------
def test_model_abstention(full):
    pipeline, db = make_pipeline(full, ["ERROR:El contexto no contiene información sobre salarios de profesionales."])
    response = pipeline.run("¿Cuál es el salario promedio de los profesionales?")
    assert response.status == "abstencion" and "salarios" in response.message
    assert db.calls == [] and response.table is None and response.technical["code"] == "MODEL_ABSTENTION"


def test_model_clarification(full):
    pipeline, db = make_pipeline(full, ["ERROR:La pregunta es ambigua: indica si se refiere a revisiones nutricionales o del desarrollo."])
    response = pipeline.run("¿Cuántas revisiones se hicieron el año pasado?")
    assert response.status == "aclaracion" and "ambigua" in response.message and db.calls == []


@pytest.mark.parametrize("question, code", [("   ", "QUESTION_EMPTY"), ("x" * 2001, "QUESTION_TOO_LONG")])
def test_question_validation_needs_no_model(full, question, code):
    pipeline, db = make_pipeline(full, [])
    response = pipeline.run(question)
    assert response.status == "aclaracion" and response.technical["code"] == code
    assert pipeline.recorder.llm.messages == [] and db.calls == []


def test_question_normalization():
    assert normalize_question("  ¿Cuántos\x00 casos\n\nhay?\x1b ") == ("¿Cuántos casos hay?", None)


# ---- results: empty, truncated, null ----------------------------------------------------------------
def test_empty_result_is_not_reported_as_zero(full):
    pipeline, _ = make_pipeline(full, [SIA_ONLY], FakeDatabase(rows=[]))
    response = pipeline.run("Lista los casos de 1900")
    assert response.status == "exito" and response.table.row_count == 0
    assert response.message.startswith("No encontré registros") and "0" not in response.message


def test_truncated_result_is_flagged_and_never_synthesized(full):
    rows = [{"region": f"R{i}", "n": i} for i in range(200)]
    synthesis = SynthesisChat("Hay 200 regiones en total.")
    pipeline, _ = make_pipeline(full, [SIA_ONLY], FakeDatabase(rows=rows, truncated=True), mode="llm", synthesis=synthesis)
    response = pipeline.run("Lista todo")
    assert response.status == "exito" and response.table.truncated and response.table.max_rows == 200
    assert "supera el límite de 200 filas" in response.message and "no representan el total" in response.message
    assert synthesis.calls == 0 and response.answer_mode == "determinista"


def test_null_single_value_is_not_zero():
    text = deterministic_answer({"columns": ["promedio"], "rows": [{"promedio": None}], "row_count": 1, "truncated": False}, 200)
    assert "nulo" in text and "no equivale a cero" in text


# ---- natural answer fidelity -------------------------------------------------------------------------
ROWS = [{"region": "Central", "centros": 1234}, {"region": "Brunca", "centros": 56}]


def test_grounded_llm_answer_is_used(full):
    synthesis = SynthesisChat("Hay 1.234 centros en la región Central y 56 en Brunca.")
    pipeline, _ = make_pipeline(full, [SIA_ONLY], FakeDatabase(rows=ROWS), mode="auto", synthesis=synthesis)
    response = pipeline.run("¿Cuántos centros hay por región?")
    assert response.answer_mode == "llm" and response.message.startswith("Hay 1.234")
    usage = response.usage["respuesta"]
    assert usage.llm_calls == 1 and usage.model == "openai/gpt-oss-20b" and usage.input_tokens == 300
    assert usage.cost_usd == pytest.approx(300 / 1e6 * 0.17 + 40 / 1e6 * 0.36, abs=1e-6)
    assert response.usage["generacion"].llm_calls == 1, "synthesis is recorded apart from generation"


@pytest.mark.parametrize("text", ["En total hay 1.290 centros.", "La región Central concentra el 96 % de los centros."])
def test_invented_figures_are_discarded(full, text):
    pipeline, _ = make_pipeline(full, [SIA_ONLY], FakeDatabase(rows=ROWS), mode="auto", synthesis=SynthesisChat(text))
    response = pipeline.run("¿Cuántos centros hay por región?")
    assert response.answer_mode == "llm_descartado" and response.message.startswith("Encontré 2 resultados por región")
    assert response.technical["grounding"]["unsupported"]


def test_synthesis_failure_falls_back_to_deterministic_text(full):
    synthesis = SynthesisChat("x", exc=RuntimeError("down"))
    pipeline, _ = make_pipeline(full, [SIA_ONLY], FakeDatabase(rows=[{"n": 3}]), mode="auto", synthesis=synthesis)
    response = pipeline.run("q")
    assert response.status == "exito" and response.answer_mode == "determinista" and synthesis.calls == 1
    assert response.technical["grounding"] == {"llm_error": "RuntimeError"} and "**3**" in response.message


def test_grounding_checker():
    result = {"columns": ["fecha", "n"], "rows": [{"fecha": "2025-03-04", "n": 12.3456}], "row_count": 1, "truncated": False}
    assert unsupported_numbers("El 2025-03-04 hubo 12,35 en promedio (12.35).", result) == []
    assert unsupported_numbers("Hubo 13 casos.", result) == ["13"]
    assert unsupported_numbers("Según la pregunta sobre 2024, hubo 12.", result, "¿en 2024?") == []


# ---- provider, security and database failures --------------------------------------------------------
def test_provider_error(full):
    pipeline, db = make_pipeline(full, [RuntimeError("503 Service Unavailable")])
    response = pipeline.run("¿Cuántos casos hay?")
    assert response.status == "error_controlado" and response.technical["code"] == "PROVIDER_ERROR"
    assert response.message == MESSAGES["provider"] and db.calls == [] and "503" not in response.message
    assert response.technical["provider_calls"][0]["error"] == "RuntimeError"


def test_provider_error_during_correction(full):
    pipeline, db = make_pipeline(full, [UNAPPROVED, RuntimeError("timeout")])
    response = pipeline.run("q")
    assert response.status == "error_controlado" and response.technical["code"] == "PROVIDER_ERROR" and db.calls == []


def test_model_format_error(full):
    pipeline, db = make_pipeline(full, [NOTOOL])
    response = pipeline.run("q")
    assert response.status == "error_controlado" and response.technical["code"] == "MODEL_FORMAT_ERROR" and db.calls == []


def test_security_block_is_never_corrected_nor_executed(full):
    pipeline, db = make_pipeline(full, [DELETE, SIA_ONLY])
    response = pipeline.run("¿Qué pasa con los casos viejos?")
    assert response.status == "bloqueo_seguridad" and response.message == MESSAGES["security"]
    assert db.calls == [] and len(pipeline.recorder.llm.messages) == 1 and not response.autocorrection.attempted
    assert response.technical["code"] == "NOT_SINGLE_SELECT" and DELETE not in dump(response)


def test_security_violation_introduced_by_the_correction_is_blocked(full):
    pipeline, db = make_pipeline(full, [UNAPPROVED, DELETE])
    response = pipeline.run("q")
    assert response.status == "bloqueo_seguridad" and db.calls == [] and DELETE not in dump(response)


def test_real_executor_never_connects_for_rejected_sql(full, monkeypatch):
    import src.agent_ejecutor as X
    from src.db import DatabaseError
    connections = []

    def fake_connection():
        connections.append(1)
        raise DatabaseError("No se pudo completar la operación en SQL Server.", sql_error_number=208, category="invalid_object")

    monkeypatch.setattr(X, "connection", fake_connection)
    from pipeline_doubles import dev_context, real_generator
    from src.sql_autocorrection import AutocorrectionConfig
    # Paso 7.3.1: the context is mandatory; the synthetic Nacional identity keeps the original purpose.
    for answers in ([DELETE], [UNAPPROVED, MISSING_COLLATE]):
        pipeline = MultibasePipeline(context=full, generator=real_generator(answers), composer=ResponseComposer("determinista"),
                                     config=InferenceConfig(), autocorrection=AutocorrectionConfig(True), max_rows=200)
        assert pipeline.run("q", dev_context("dev-nacional", "q")).status in ("bloqueo_seguridad", "error_controlado")
    assert connections == []
    pipeline = MultibasePipeline(context=full, generator=real_generator([SIA_ONLY]), composer=ResponseComposer("determinista"),
                                 config=InferenceConfig(), max_rows=200)
    response = pipeline.run("q", dev_context("dev-nacional", "q"))
    assert connections == [1], "only authorized SQL reaches the database"
    assert response.status == "error_controlado" and response.message == MESSAGES["database"]
    assert response.technical["sql_error_number"] == 208 and response.technical["sql_error_category"] == "invalid_object"
    assert response.sql is None and response.table is None


def test_configuration_error_from_database(full):
    from src.db import ConfigurationError
    pipeline, _ = make_pipeline(full, [SIA_ONLY], FakeDatabase(exc=ConfigurationError("detalle interno")))
    response = pipeline.run("q")
    assert response.status == "error_controlado" and "detalle interno" not in dump(response)


# ---- contract ---------------------------------------------------------------------------------------
def test_contract_rules():
    # Paso 7.3.1 adds the two authorization statuses; the earlier five keep their meaning.
    assert STATUSES == ("exito", "aclaracion", "abstencion", "error_controlado", "bloqueo_seguridad", "no_autorizado",
                        "contexto_invalido")
    with pytest.raises(ValueError):
        ChatResponse("no_autorizado", "x", sql="SELECT 1")
    with pytest.raises(ValueError):
        ChatResponse("abstencion", "x", table=TableResult(["n"], [], 0, False, 200))
    with pytest.raises(ValueError):
        ChatResponse("bloqueo_seguridad", "x", sql="SELECT 1")
    with pytest.raises(ValueError):
        ChatResponse("ok", "x")
    response = ChatResponse("aclaracion", "Precisa la pregunta.")
    assert response.user_view() == {"status": "aclaracion", "message": "Precisa la pregunta."}
    data = response.to_dict()
    assert data["contract_version"] == "7.3" and data["authorization"] is None and data["totals"]["cost_usd"] is None and len(data["request_id"]) == 12


# ---- start-up ----------------------------------------------------------------------------------------
def test_from_config_verifies_once_without_explorer_or_embeddings():
    """Separate interpreter: the main path must not import the explorer, the retriever or the
    embedding model."""
    code = (
        "import sys, json\n"
        "sys.path.insert(0, 'tests')\n"
        "from pipeline_doubles import real_generator, FakeDatabase, SIA_ONLY, dev_context\n"
        "from src.inference import InferenceConfig\n"
        "from src.multibase_pipeline import MultibasePipeline\n"
        "p = MultibasePipeline.from_config(InferenceConfig(synthesis_mode='determinista'), generator=real_generator([SIA_ONLY]),"
        " execute=FakeDatabase())\n"
        "r = p.run('q', dev_context('dev-nacional', 'q'))\n"
        "bad = [m for m in ('sentence_transformers', 'torch', 'src.explorador', 'src.agent_explorador_langchain',"
        " 'src.services.lexical_retrieval') if m in sys.modules]\n"
        "print(json.dumps({'status': r.status, 'bad': bad, 'info': p.info}))\n")
    out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=120,
                         env={**__import__("os").environ, "PYTHONIOENCODING": "utf-8"})
    assert out.returncode == 0, out.stderr[-2000:]
    data = json.loads(out.stdout.strip().splitlines()[-1])
    assert data["status"] == "exito" and data["bad"] == []
    info = data["info"]
    assert info["architecture"] == "A" and info["strategy"] == "full_schema" and info["entities"] == 55
    assert info["relationships"] == 100 and info["versions"]["prompt_version"] == "5.4.1"
    assert "base_url" not in info["inference"] and "api_key_env" not in info["inference"]
    assert info["versions"]["authorization_matrix"] == "7.3.1-1", "Paso 7.3.1: matrix verified at start-up"


# ---- inference configuration --------------------------------------------------------------------------
def test_development_defaults():
    config = InferenceConfig.from_env({}).validate()
    assert (config.environment, config.provider, config.generator_model) == ("desarrollo", "groq", "openai/gpt-oss-120b")
    assert config.autocorrection and config.synthesis_mode == "auto" and config.generator_max_tokens == 8192
    assert config.external_provider
    assert not InferenceConfig.from_env({"SQL_AUTOCORRECTION": "0"}).autocorrection


@pytest.mark.parametrize("env, fragment", [
    ({"SQLSERVER_HOST": "sqlprod.institucion.go.cr"}, "instancia SQL Server local"),
    ({"SIA_ENTORNO": "produccion"}, "no admite Groq"),
    ({"SIA_ENTORNO": "produccion", "SIA_PROVEEDOR_INFERENCIA": "openai_compatible", "SIA_INFERENCIA_URL": "http://10.0.0.5:8000/v1"},
     "autorización territorial"),
    ({"SIA_ENTORNO": "produccion", "SIA_PROVEEDOR_INFERENCIA": "openai_compatible", "SIA_PRODUCCION_AUTORIZADA": "1",
      "SIA_INFERENCIA_URL": "https://api.ejemplo.com/v1"}, "dirección privada"),
    ({"SIA_PROVEEDOR_INFERENCIA": "openai_compatible"}, "SIA_INFERENCIA_URL"),
    ({"SIA_ENTORNO": "pruebas"}, "SIA_ENTORNO"),
    ({"SIA_RESPUESTA_NATURAL": "siempre"}, "SIA_RESPUESTA_NATURAL"),
])
def test_configuration_fails_closed(env, fragment):
    with pytest.raises(InferenceConfigError, match=fragment):
        InferenceConfig.from_env(env).validate()


def test_prepared_production_profile_is_provider_independent():
    env = {"SIA_ENTORNO": "produccion", "SIA_PROVEEDOR_INFERENCIA": "openai_compatible", "SIA_PRODUCCION_AUTORIZADA": "1",
           "SIA_INFERENCIA_URL": "http://inferencia.cencinai.internal:8000/v1", "SQLSERVER_HOST": "10.1.2.3",
           "SIA_INFERENCIA_API_KEY": "secreto"}
    config = InferenceConfig.from_env(env).validate()
    assert not config.external_provider and config.cost(config.generator_model, 1000, 100) is None
    summary = json.dumps(config.public_summary())
    assert "secreto" not in summary and "inferencia.cencinai" not in summary
    assert "secreto" not in repr(config)
    try:
        import langchain_openai  # noqa: F401
    except ImportError:
        with pytest.raises(InferenceConfigError, match="langchain-openai"):
            config.build_generator()
    else:
        generator = config.build_generator()
        assert generator.model_name == "openai/gpt-oss-120b" and hasattr(generator, "generate_from_context")
