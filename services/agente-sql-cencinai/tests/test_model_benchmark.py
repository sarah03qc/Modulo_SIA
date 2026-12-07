"""Paso 5.3.3: model benchmark preparation (no Groq, no SQL Server)."""
import json
import pickle
from pathlib import Path
from types import SimpleNamespace

import pytest

from scripts import evaluate_architectures as A
from scripts import evaluate_ideal_context as E
from scripts import evaluate_models as M
from scripts import model_battery as B
from src import provider_limits as P

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def graph():
    with (ROOT / "artifacts" / "multibase" / "graph.pkl").open("rb") as handle:
        return pickle.load(handle)


# ---- battery ----------------------------------------------------------------------------------
def test_battery_composition_and_independence():
    items = B.definitions()
    answerable = [q for q in items if q["answerable"]]
    controls = [q for q in items if not q["answerable"]]
    assert sorted(q["domain"] for q in answerable).count("SIA") == 2
    assert sorted(q["domain"] for q in answerable).count("SIDINACC") == 2
    assert sum(q["domain"] == "MULTIBASE" for q in answerable) == 4
    assert sorted(q["kind"] for q in controls) == ["ambigua", "ambigua", "no_disponible", "no_disponible"]
    historical, _ = A.load_questions()
    assert not {q["id"] for q in items} & {q["id"] for q in historical}
    assert not {q["question"] for q in items} & {q["question"] for q in historical}
    assert {"cotidiana", "granularidad", "catalogo"} <= {q["kind"] for q in answerable}


def test_new_questions_are_not_in_the_glossary_or_prompt():
    from src.agent_generator_langchain import MULTIBASE_SYSTEM_PROMPT
    texts = [MULTIBASE_SYSTEM_PROMPT, (ROOT / "knowledge" / "glossary.json").read_text(encoding="utf-8")]
    for q in B.definitions():
        assert not any(q["question"] in t or q["id"] in t for t in texts)


def test_references_validate_in_ideal_and_full_contexts_and_meet_their_checks(graph):
    from src.multibase_context import full_schema_context
    from src.services.multibase_validation import evaluate_multibase_query
    full = full_schema_context(graph)
    for q in B.definitions():
        if not q["answerable"]:
            assert q["references"] == [] and q["expected"]
            continue
        for sql in q["references"]:
            for context in (E.ideal_context(graph, q), full):
                ok, error = evaluate_multibase_query(sql, context, q["question"])
                assert ok, (q["id"], error)
        assert all(E.structural_checks(q["references"][0], q["checks"]).values()), q["id"]
    assert [q["id"] for q in B.definitions() if A.time_dependent(q)] == ["M-MB-4"]


def test_battery_hash_freezes_definitions():
    a = B.definitions()
    assert E.definitions_hash(a) == E.definitions_hash(B.definitions())
    assert E.definitions_hash([dict(a[0], question="x")] + a[1:]) != E.definitions_hash(a)


# ---- models and generation parameters -----------------------------------------------------------
def test_model_catalog_is_compatible():
    assert set(M.MODELS) == {"openai/gpt-oss-120b", "qwen/qwen3.8-27b", "openai/gpt-oss-20b"}
    assert M.DEFAULT_MAX_TOKENS <= min(m["max_completion_tokens"] for m in M.MODELS.values())
    assert all(m["context_window"] >= 131072 and m["status"] in ("production", "preview") for m in M.MODELS.values())


def test_equivalent_generation_parameters(monkeypatch):
    from src.agent_generator_langchain import SQLQueryGeneratorAgent
    monkeypatch.setenv("GROQ_API_KEY", "gsk_test_dummy")
    for model in M.MODELS:
        generator = M.configure_generation(SQLQueryGeneratorAgent("groq", model), 8192)
        assert generator.llm.bound.max_tokens == 8192 and generator.llm.bound.temperature < 1e-6   # langchain-groq maps 0 to 1e-08
        assert generator.llm.bound.model_name == model
        assert generator.llm.kwargs["tool_choice"]["function"]["name"] == "entregar_sql"


def test_cli_guards(monkeypatch):
    monkeypatch.setenv("SQLSERVER_MAX_ROWS", "200")
    with pytest.raises(SystemExit, match="confirm-llm-calls"):
        M.main(["run"])
    with pytest.raises(SystemExit, match="confirm"):
        M.main(["run", "--confirm-llm-calls"])
    with pytest.raises(SystemExit, match="max-tokens"):
        M.main(["estimate", "--max-tokens", "20000"])


def test_budget_estimate(graph):
    items = [q for q in A.load_questions()[0]] + B.definitions()
    report = M.estimate(graph, [dict(q, group="x") for q in items], list(M.MODELS), 8192,
                        P.resolve("developer", confirm_developer=True))
    assert report["questions"] == 28
    for model, info in report["models"].items():
        assert info["fits_context_window"] and info["fits_profile_tpm"] and info["cost_usd"][0] <= info["cost_usd"][1]
    qwen, base = report["models"]["qwen/qwen3.8-27b"], report["models"]["openai/gpt-oss-120b"]
    assert qwen["cost_usd"][0] > base["cost_usd"][0] > report["models"]["openai/gpt-oss-20b"]["cost_usd"][0]


# ---- benchmark loop with simulated models -------------------------------------------------------
class FakeGenerator:
    def __init__(self, recorder, reply):
        from src.agent_generator_langchain import SQLQueryGeneratorAgent
        self.real, self.recorder, self.reply, self.calls = SQLQueryGeneratorAgent.__new__(SQLQueryGeneratorAgent), recorder, reply, 0

    def build_multibase_messages(self, question, context):
        return self.real.build_multibase_messages(question, context)

    def generate_from_context(self, question, context):
        self.calls += 1
        self.recorder.invoke([])
        return self.reply(question, context)


def usage(messages):
    return SimpleNamespace(usage_metadata={"input_tokens": 18600, "output_tokens": 600, "total_tokens": 19200})


def setup(graph, items, replies):
    from src.context_providers import FullSchemaProvider
    generators, pacers = {}, {}
    for model, reply in replies.items():
        recorder = E.RecordingLLM(SimpleNamespace(invoke=usage))
        generators[model] = (FakeGenerator(recorder, reply), recorder)
        pacers[model] = P.QuotaPacer(P.QuotaProfile("t", tpm=10**7, rpm=10**4, tpd=None, rpd=None),
                                     clock=lambda: 0.0, sleep=lambda s: None)
    return FullSchemaProvider(graph), generators, pacers


def test_benchmark_scores_answers_controls_and_resumes(graph):
    historical, references = A.load_questions()
    sia1 = next(q for q in historical if q["id"] == "SIA-1")
    control = next(q for q in B.definitions() if q["id"] == "X-NA-1")
    items = [dict(sia1, group="historica"), dict(control, group="control", set="new_5_3_3")]
    refs = {"SIA-1": references["SIA-1"], "X-NA-1": []}

    def good(question, context):
        if question == control["question"]:
            return {"success": False, "sql": "", "error": "No hay datos de salarios.", "strategy": "full_schema"}
        return {"success": True, "sql": sia1["references"][0], "error": "", "strategy": "full_schema"}

    def answers_everything(question, context):
        return {"success": True, "sql": sia1["references"][0], "error": "", "strategy": "full_schema"}

    ref = references["SIA-1"][0]
    execute = lambda sql, context, question: {k: ref[k] for k in ("columns", "rows", "row_count", "truncated")}
    provider, generators, pacers = setup(graph, items, {"openai/gpt-oss-120b": good, "openai/gpt-oss-20b": answers_everything})
    state, saves = A.load_state(Path("no-existe.json"), {"header": "x"}), []   # fresh state, as in a real run
    models = ["openai/gpt-oss-120b", "openai/gpt-oss-20b"]
    assert M.benchmark(graph, items, refs, models, provider, generators, pacers, state, lambda s: saves.append(1),
                       request_limit=131072, today="2026-12-07", execute=execute)
    rows = {(r["model"], r["id"]): r for r in state["rows"]}
    assert len(saves) == 4 and rows[("openai/gpt-oss-120b", "SIA-1")]["execution_accuracy"]
    assert rows[("openai/gpt-oss-120b", "X-NA-1")]["abstention_appropriate"] is True
    assert rows[("openai/gpt-oss-20b", "X-NA-1")]["abstention_appropriate"] is False
    assert rows[("openai/gpt-oss-20b", "X-NA-1")]["error_origin"] == "respuesta_indebida"
    base_cost = rows[("openai/gpt-oss-120b", "SIA-1")]["cost_usd"]
    assert base_cost == pytest.approx(18600 / 1e6 * 0.33 + 600 / 1e6 * 0.71)
    assert rows[("openai/gpt-oss-20b", "SIA-1")]["cost_usd"] < base_cost, "per-model prices"
    calls = sum(generators[m][0].calls for m in models)
    M.benchmark(graph, items, refs, models, provider, generators, pacers, state, lambda s: None,
                request_limit=131072, today="2026-12-07", execute=execute)
    assert sum(generators[m][0].calls for m in models) == calls, "resume never repeats completed requests"
    comparison = M.compare(state["rows"], models)
    assert comparison["models"]["openai/gpt-oss-120b"]["control"]["controls_abstained"] == "1/1"
    assert comparison["models"]["openai/gpt-oss-20b"]["control"]["controls_abstained"] == "0/1"
    assert comparison["disagreements"] == [{"id": "X-NA-1", "correct": ["openai/gpt-oss-120b"], "failed": ["openai/gpt-oss-20b"]}]
    assert set(comparison["ev7_ev8"]) == {"EV-7", "EV-8"}


def test_relation_errors_are_flagged(graph):
    row = {"validation_error": "La unión entre X y Y no corresponde a una relación aprobada del contexto.", "status": "rejected",
           "provider_error": False, "generation": {"input_tokens": 1, "output_tokens": 1}}
    out = M.finalize(dict(row), {"group": "historica", "answerable": True, "id": "EV-7"}, "openai/gpt-oss-120b")
    assert out["relation_error"] and out["kind"] == "cotidiana"


def test_offline_commands_do_not_require_the_quota_confirmation(monkeypatch):
    """references/estimate/report make no LLM calls: the developer confirmation is only for run."""
    from src import provider_limits
    seen = []
    real = provider_limits.resolve
    monkeypatch.setattr(provider_limits, "resolve", lambda *a, **k: seen.append(k["confirm_developer"]) or real(*a, **k))
    monkeypatch.setattr(E, "load_graph", lambda: (_ for _ in ()).throw(SystemExit("stop-after-profile")))
    monkeypatch.setenv("SQLSERVER_MAX_ROWS", "200")
    for command in ("references", "estimate"):
        with pytest.raises(SystemExit, match="stop-after-profile"):
            M.main([command])
    assert seen == [True, True]


@pytest.mark.parametrize("sql", [
    "SELECT COUNT(*) AS n FROM (SELECT persona FROM SIDINACC_LOCAL.dbo.CAF_SERVICIO_CLIENTE AS t1) AS x",
    "WITH x AS (SELECT num_servicios FROM SIDINACC_LOCAL.dbo.CAF_SERVICIO_CLIENTE AS t1) SELECT COUNT(*) AS n FROM x WHERE x.num_servicios > 1",
    "SELECT x.persona FROM (SELECT persona FROM SIDINACC_LOCAL.dbo.CAF_SERVICIO_CLIENTE) AS x",
])
def test_validator_rejects_self_referencing_projections_without_recursion(graph, sql):
    """Paso 5.3.3: an unqualified projection missing from its derived source used to recurse
    forever (aborting the benchmark); it is now rejected as an untraceable column."""
    from src.multibase_context import full_schema_context
    from src.services.multibase_validation import evaluate_multibase_query
    ok, error = evaluate_multibase_query(sql, full_schema_context(graph))
    assert not ok and "no existe en la subconsulta" in error


def test_internal_validator_errors_fail_closed(graph, monkeypatch):
    import src.services.multibase_validation as V
    monkeypatch.setattr(V, "evaluate_multibase_query", lambda *a, **k: (_ for _ in ()).throw(ValueError("boom")))
    historical, references = A.load_questions()
    item = dict(next(q for q in historical if q["id"] == "SIA-1"), group="historica")
    reply = lambda q, c: {"success": True, "sql": item["references"][0], "error": "", "strategy": c.strategy}
    provider, generators, pacers = setup(graph, [item], {"m": reply})
    row = A.evaluate_question(graph, "A", provider, item, references["SIA-1"], *generators["m"], pacers["m"],
                              execute=lambda *a: pytest.fail("never executed"), request_limit=131072)
    assert row["status"] == "rejected" and "Error interno del validador" in row["validation_error"]


def test_tool_call_failures_are_model_errors_not_provider_errors(graph):
    class BadRequest(Exception):
        status_code = 400

    def fail(messages):
        raise BadRequest("Error code: 400 - {'error': {'message': 'Failed to call a function. Please adjust your prompt.', "
                         "'code': 'tool_use_failed'}}")

    historical, references = A.load_questions()
    item = dict(next(q for q in historical if q["id"] == "SIA-1"), group="historica")
    from src.context_providers import FullSchemaProvider
    recorder = E.RecordingLLM(SimpleNamespace(invoke=fail))

    class Gen(FakeGenerator):
        def generate_from_context(self, question, context):
            try:
                self.recorder.invoke([])
            except Exception:
                return {"success": False, "sql": "", "error": "No se pudo generar", "strategy": "full_schema"}

    pacer = P.QuotaPacer(P.QuotaProfile("t", tpm=10**7, rpm=10**4, tpd=None, rpd=None), clock=lambda: 0.0, sleep=lambda s: None)
    row = A.evaluate_question(graph, "A", FullSchemaProvider(graph), item, references["SIA-1"], Gen(recorder, None), recorder,
                              pacer, request_limit=131072)
    assert row["status"] == "generation_format_error" and not row["provider_error"]
    assert row["error_origin"] == "generacion_formato" and "tool_use_failed" in row["provider_detail"]["message"]
