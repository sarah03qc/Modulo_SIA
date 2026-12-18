"""Paso 5.3.1: validator fix, stabilized generator, context providers and benchmark evaluator.
Deterministic: no Groq, no SQL Server (models, explorer agent and executor are simulated)."""
import json
import pickle
from pathlib import Path
from types import SimpleNamespace

import pytest

from scripts import evaluate_architectures as A
from scripts import evaluate_ideal_context as E
from src.services.multibase_validation import evaluate_multibase_query

ROOT = Path(__file__).resolve().parents[1]
S, D = E.S, E.D
COL = "COLLATE Latin1_General_100_CI_AS"


class NoEmbeddings:
    """Lexical retrieval must never embed the question."""
    def encode(self, *args, **kwargs):
        raise AssertionError("embedding requested")

    def get_sentence_embedding_dimension(self):
        return 384


@pytest.fixture(scope="module")
def graph():
    with (ROOT / "artifacts" / "multibase" / "graph.pkl").open("rb") as handle:
        return pickle.load(handle)


@pytest.fixture(scope="module")
def explorer():
    from src.explorador import Explorer
    return Explorer(multibase=True, model=NoEmbeddings(), retrieval_strategy="lexical")


@pytest.fixture(scope="module")
def full(graph):
    from src.multibase_context import full_schema_context
    return full_schema_context(graph)


@pytest.fixture(scope="module")
def questions():
    return A.load_questions()


def generator():
    from src.agent_generator_langchain import SQLQueryGeneratorAgent
    return SQLQueryGeneratorAgent.__new__(SQLQueryGeneratorAgent)


# ---- validator: CTE, aliases and subqueries ------------------------------------------------
VALID = {
    "two CTEs joined by an approved relation": (
        f"WITH t1 AS (SELECT c.caso_id AS caso_id, c.per_id_persona AS per_id_persona FROM {S}caso_ai AS c WHERE c.estado = 'ACTIVO'), "
        f"t2 AS (SELECT p.PER_idPersona AS PER_idPersona, p.CAT_idSexo AS CAT_idSexo FROM {D}CAF_PERSONA AS p) "
        f"SELECT t2.CAT_idSexo AS sexo, COUNT(*) AS n FROM t1 JOIN t2 ON t2.PER_idPersona {COL} = t1.per_id_persona GROUP BY t2.CAT_idSexo"),
    "CTE referenced through an alias": (
        f"WITH activos AS (SELECT c.per_id_persona FROM {S}caso_ai AS c WHERE c.estado = 'ACTIVO') "
        f"SELECT COUNT(*) AS n FROM activos AS a JOIN {D}CAF_PERSONA AS p ON p.PER_idPersona {COL} = a.per_id_persona"),
    "CTE built on another CTE": (
        f"WITH a AS (SELECT c.caso_id, c.establecimiento_id FROM {S}caso_ai AS c), b AS (SELECT a.establecimiento_id FROM a) "
        f"SELECT COUNT(*) AS n FROM b JOIN {D}RCS_ESTABLECIMIENTO AS e ON e.EST_idEstablecimiento = b.establecimiento_id"),
    "unused CTE": (
        f"WITH sin_uso AS (SELECT c.caso_id FROM {S}caso_ai AS c), usado AS (SELECT c.estado FROM {S}caso_ai AS c) "
        f"SELECT u.estado, COUNT(*) AS n FROM usado AS u GROUP BY u.estado"),
    "derived table joined by an approved relation": (
        f"SELECT e.EST_descripcion, x.n FROM (SELECT c.establecimiento_id AS est, COUNT(*) AS n FROM {S}caso_ai AS c "
        f"GROUP BY c.establecimiento_id) AS x JOIN {D}RCS_ESTABLECIMIENTO AS e ON e.EST_idEstablecimiento = x.est"),
    "composite key through a CTE": (
        f"WITH a AS (SELECT i.caso_id, i.per_id_persona FROM {S}ate_individual AS i) SELECT COUNT(*) AS n FROM a "
        f"JOIN {S}caso_ai AS c ON a.caso_id = c.caso_id AND a.per_id_persona = c.per_id_persona"),
    "correlated EXISTS with a CTE": (
        f"WITH a AS (SELECT c.caso_id, c.per_id_persona FROM {S}caso_ai AS c) SELECT COUNT(*) AS n FROM a WHERE EXISTS "
        f"(SELECT 1 FROM {D}CAF_PERSONA AS p WHERE p.PER_idPersona {COL} = a.per_id_persona)"),
}
INVALID = {
    "two CTEs without a join": (
        f"WITH t1 AS (SELECT c.caso_id FROM {S}caso_ai AS c), t2 AS (SELECT p.PER_idPersona FROM {D}CAF_PERSONA AS p) "
        f"SELECT COUNT(*) AS n FROM t1 CROSS JOIN t2", "cartesianos"),
    "CTE alias and table in a comma join": (
        f"WITH a AS (SELECT c.per_id_persona FROM {S}caso_ai AS c) SELECT COUNT(*) AS n FROM a AS x, {D}CAF_PERSONA AS p", "cartesianos"),
    "derived table not joined": (
        f"SELECT COUNT(*) AS n FROM (SELECT c.caso_id FROM {S}caso_ai AS c) AS x, {D}CAF_CAT_REGION AS r", "cartesianos"),
    "CTE joined through an unapproved relation": (
        f"WITH a AS (SELECT c.destino_region_id FROM {S}caso_cierre AS c) SELECT COUNT(*) AS n FROM a JOIN {D}CAF_CAT_REGION AS r "
        f"ON r.CAT_idRegion = a.destino_region_id", "relación aprobada"),          # Paso 7.2.1: caso_ai.region_id approved
    "CTE without COLLATE": (
        f"WITH a AS (SELECT c.per_id_persona FROM {S}caso_ai AS c) SELECT COUNT(*) AS n FROM a AS x "
        f"JOIN {D}CAF_PERSONA AS p ON p.PER_idPersona = x.per_id_persona", "COLLATE"),
    "partial composite key through a CTE": (
        f"WITH a AS (SELECT i.per_id_persona FROM {S}ate_individual AS i) SELECT COUNT(*) AS n FROM a "
        f"JOIN {S}caso_ai AS c ON a.per_id_persona = c.per_id_persona", "compuesta"),
    "SELECT * lineage is not verifiable": (
        f"WITH t1 AS (SELECT * FROM {S}caso_ai), t2 AS (SELECT * FROM {D}RCS_ESTABLECIMIENTO) SELECT t2.EST_descripcion, COUNT(*) AS n "
        f"FROM t1 JOIN t2 ON t2.EST_idEstablecimiento = t1.establecimiento_id GROUP BY t2.EST_descripcion", "no existe en la subconsulta"),
    "computed CTE column used as a join key": (
        f"WITH a AS (SELECT c.establecimiento_id + 0 AS est FROM {S}caso_ai AS c) SELECT COUNT(*) AS n FROM a "
        f"JOIN {D}RCS_ESTABLECIMIENTO AS e ON e.EST_idEstablecimiento = a.est", "calculado"),
    "write disguised after a CTE": (f"WITH a AS (SELECT c.caso_id FROM {S}caso_ai AS c) DELETE FROM {S}caso_ai", "SELECT"),
}


@pytest.mark.parametrize("name", sorted(VALID))
def test_corrected_validator_accepts_ctes_aliases_and_subqueries(full, name):
    ok, error = evaluate_multibase_query(VALID[name], full)
    assert ok, (name, error)


@pytest.mark.parametrize("name", sorted(INVALID))
def test_corrected_validator_still_rejects_real_cartesians_and_unverifiable_lineage(full, name):
    sql, reason = INVALID[name]
    ok, error = evaluate_multibase_query(sql, full)
    assert not ok and reason.casefold() in error.casefold(), (name, error)


def test_historical_sql_revalidation_without_groq(graph, questions):
    from scripts.revalidate_history import SOURCES, revalidate
    from src.project_paths import resolve_results_path
    paths = [resolve_results_path(name) for _, name in SOURCES]
    if not all(p.exists() for p in paths):
        pytest.skip("historical results not present")
    items, references = questions
    sources = [(step, json.loads(p.read_text(encoding="utf-8"))) for (step, _), p in zip(SOURCES, paths)]
    out = revalidate(graph, items, references, sources, execute=False)
    later = {r["id"]: r for r in out["5.2.1"]["rows"]}
    assert later["EV-5"]["validated"] and not later["EV-5"]["original"]["validated"]
    assert "no existe en la subconsulta" in later["MB-2"]["validation_error"]
    assert "no existe en la subconsulta" in later["EV-8"]["validation_error"]
    assert "compuesta" in later["EV-7"]["validation_error"]
    for step in ("5.2", "5.2.1"):
        for row in out[step]["rows"]:
            if row["original"]["validated"]:
                assert row["validated"], (step, row["id"], "the fix never rejects what was approved")


# ---- stabilized generator ------------------------------------------------------------------
def test_prompt_5_3_1_rules():
    from src.agent_generator_langchain import MULTIBASE_SYSTEM_PROMPT, PROMPT_VERSION
    assert PROMPT_VERSION >= "5.3.1"      # later versions keep these rules (Paso 5.4.1)
    for rule in ("Nunca uses SELECT *", "Usa WITH solo si aporta una necesidad funcional", "Alias de tabla en FROM y JOIN",
                 "años cumplidos", "no son restricciones de edad", "No añadas estados", "todas las columnas de las claves compuestas"):
        assert rule in MULTIBASE_SYSTEM_PROMPT, rule


def test_compact_payload_keeps_every_column_relation_collate_and_composite(full):
    from src.multibase_context import compact_payload, compact_payload_v2, serialize
    payload = compact_payload_v2(full)
    assert sum(len(e["columns"]) for e in payload["entities"]) == 420 and len(payload["relationships"]) == 101   # 96 + 4 territorial (Paso 7.2.1) + 1 CP-05
    joins = [r["join"] for r in payload["relationships"]]
    assert sum(COL in j for j in joins) == 2 and any(j.count(" AND ") == 3 for j in joins)
    assert len(serialize(payload)) < 0.7 * len(serialize(compact_payload(full)))
    lines = {line.split(" ")[0]: line for e in payload["entities"] if e["name"] == S + "caso_ai" for line in e["columns"]}
    assert "Estado vigente ACTIVO o CERRADO" in lines["estado"], "informative descriptions are kept"
    assert payload["databases"]["SIA_CENCINAI"]["default_collation"] == "Latin1_General_100_CI_AS"


def test_knowledge_reaches_concepts_through_identifier_columns(graph, questions):
    from src import semantic_knowledge as K
    assert K.validate(graph) == []
    items, _ = questions
    ev10 = next(i for i in items if i["id"] == "EV-10")
    selected = K.select(E.ideal_context(graph, ev10))
    persona = next(c for c in selected["glosario"] if c["concepto"].startswith("Persona"))
    assert persona["identificadores_en_contexto"] == ["per_id_persona"] and "dependiente_del_contexto" not in persona
    caso = next(c for c in selected["glosario"] if c["concepto"].startswith("Caso"))
    assert "dependiente_del_contexto" in caso
    glossary = K.load()[0]
    persona_full = next(c for c in glossary["concepts"] if c["id"] == "persona")
    assert "No es una restricción demográfica" in persona_full["context_dependent"][0]["caution"]


def test_metadata_versions_prompt_payload_and_knowledge():
    meta = generator().prompt_metadata()
    assert meta["prompt_version"] >= "5.3.1" and meta["payload_version"] == "5.3.1-compact"
    assert meta["knowledge"]["glossary"] >= "5.3.1-1" and len(meta["knowledge"]["sha256"]) == 64


# ---- context providers -------------------------------------------------------------------
def test_provider_a_is_the_complete_schema(graph):
    from src.context_providers import FullSchemaProvider
    result = FullSchemaProvider(graph).run("¿Cuántos casos hay?")
    assert result.status == "ready" and len(result.context.entities) == 56 and len(result.context.relationships) == 101
    assert result.retrieval["llm_calls"] == 0


def test_provider_b_is_deterministic_without_llm(explorer, monkeypatch):
    import src.services.agent_services as services
    from src.context_providers import DeterministicRetrievalProvider
    monkeypatch.setattr(services, "build_llm", lambda *a, **k: pytest.fail("B must not call an LLM"))
    provider = DeterministicRetrievalProvider(explorer)
    question = "¿Cuántos casos SIA existen por identificador de sexo registrado en la persona institucional, no por snapshot?"
    first, second = provider.run(question), provider.run(question)
    assert first.status == "ready" and first.context.strategy == "bm25_graph" and first.retrieval["llm_calls"] == 0
    assert first.context.tables() == second.context.tables() and first.context.relationships == second.context.relationships
    assert len(first.retrieval["candidates"]) <= 6
    assert {S + "caso_ai", D + "CAF_PERSONA"} <= set(first.context.tables())
    assert any((r.get("collation") or {}).get("name") == "Latin1_General_100_CI_AS" for r in first.context.relationships)


def test_provider_b_keeps_intermediate_entities_of_verified_paths(explorer):
    from src.context_providers import DeterministicRetrievalProvider
    provider = DeterministicRetrievalProvider(explorer)
    context, prepared = provider.build("¿Qué edad tienen, según el registro de la red, los chicos que recibieron seguimiento uno a uno este año?")
    assert set(prepared["intermediates"]) <= set(context.tables())
    endpoints = {t for r in context.relationships for t in (r["from_table"], r["to_table"])}
    assert endpoints <= set(context.tables())


class FakeAgent:
    def __init__(self, explorer, result=None, error=None):
        self.explorer, self.result, self.error = explorer, result, error
        self.last_diagnostics = {"llm_calls": 1, "usage": {"input_tokens": 100, "output_tokens": 10}, "wait_seconds": 0.0}

    def retrieve(self, question):
        if self.error:
            raise self.error
        return self.result


def test_provider_c_adapts_the_explorer_result(explorer):
    from src.context_providers import ExplorerProvider
    from src.services.explorer_tools import _edge_relations
    relation = next(r for r in _edge_relations(explorer.graph, S + "caso_ai", D + "CAF_PERSONA") if r["from_table"] == S + "caso_ai")
    ready = {"status": "ready", "tables": [S + "caso_ai", D + "CAF_PERSONA"], "relationships": [relation],
             "columns_used": {}, "usage": {"input_tokens": 3500, "output_tokens": 400}, "llm_calls": 1,
             "diagnostics": {"wait_seconds": 12.5, "llm_seconds": 1.2}}
    result = ExplorerProvider(FakeAgent(explorer, ready)).run("q")
    assert result.status == "ready" and result.context.strategy == "explorer_4_4"
    assert result.retrieval["input_tokens"] == 3500 and result.retrieval["quota_wait_seconds"] == 12.5
    clarification = ExplorerProvider(FakeAgent(explorer, {"status": "clarification", "message": "¿Cuál?", "usage": {}})).run("q")
    assert clarification.status == "clarification" and clarification.context is None


def test_provider_c_records_provider_errors_apart(explorer):
    from src.context_providers import ExplorerProvider

    class RateLimit(Exception):
        status_code = 429

    result = ExplorerProvider(FakeAgent(explorer, error=RateLimit("limit"))).run("q")
    assert result.status == "provider_error" and result.retrieval["http_status"] == 429


# ---- evaluator with simulated models -------------------------------------------------------
class FakeGenerator:
    """Shares build_multibase_messages with the real generator; the LLM is simulated."""
    def __init__(self, recorder, reply):
        self.real, self.recorder, self.reply = generator(), recorder, reply

    def build_multibase_messages(self, question, context):
        return self.real.build_multibase_messages(question, context)

    def generate_from_context(self, question, context):
        try:
            self.recorder.invoke([])
        except Exception:
            return {"success": False, "sql": "", "error": "No se pudo generar", "strategy": context.strategy}
        return self.reply(question, context)


def usage(messages):
    return SimpleNamespace(usage_metadata={"input_tokens": 4000, "output_tokens": 500, "total_tokens": 4500})


def run_one(graph, questions, architecture, provider, qid, reply, invoke=usage, execute=None):
    items, references = questions
    item = next(i for i in items if i["id"] == qid)
    recorder = E.RecordingLLM(SimpleNamespace(invoke=invoke))
    pacer = E.Pacer(clock=lambda: 0.0, sleep=lambda s: None)
    return A.evaluate_question(graph, architecture, provider, item, references[qid], FakeGenerator(recorder, reply),
                               recorder, pacer, execute=execute)


def reference_result(questions, qid):
    _, references = questions
    ref = references[qid][0]
    return {k: ref[k] for k in ("columns", "rows", "row_count", "truncated")}


def test_evaluator_scores_a_correct_generation(graph, questions, explorer):
    from src.context_providers import DeterministicRetrievalProvider
    items, _ = questions
    sql = next(i for i in items if i["id"] == "SIA-1")["references"][0]
    row = run_one(graph, questions, "B", DeterministicRetrievalProvider(explorer), "SIA-1",
                  lambda q, c: {"success": True, "sql": sql, "error": "", "strategy": c.strategy},
                  execute=lambda s, c, q: reference_result(questions, "SIA-1"))
    assert row["status"] == "ok" and row["execution_accuracy"] and row["error_origin"] is None
    assert row["coverage"]["complete"] and row["generation"]["input_tokens"] == 4000 and row["generation"]["llm_calls"] == 1
    assert row["retrieval"]["llm_calls"] == 0 and row["context_size"]["entities"] >= 1 and not row["prompt_contains_reference"]


def test_evaluator_blocks_requests_above_the_free_tier(graph, questions):
    from src.context_providers import FullSchemaProvider
    row = run_one(graph, questions, "A", FullSchemaProvider(graph), "SIA-1",
                  lambda q, c: pytest.fail("must not be sent"))
    assert row["status"] == "budget_blocked" and row["error_origin"] == "limite_de_cuota"
    assert row["context_size"]["estimated_input_tokens"] > A.REQUEST_LIMIT


def test_evaluator_separates_provider_errors_abstentions_and_rejections(graph, questions, explorer):
    from src.context_providers import DeterministicRetrievalProvider, ExplorerProvider
    provider = DeterministicRetrievalProvider(explorer)

    class ServerError(Exception):
        status_code = 503

    def fail(messages):
        raise ServerError("unavailable")

    row = run_one(graph, questions, "B", provider, "SIA-1", lambda q, c: None, invoke=fail)
    assert row["provider_error"] and row["error_origin"] == "proveedor"
    row = run_one(graph, questions, "B", provider, "SIA-1",
                  lambda q, c: {"success": False, "sql": "", "error": "Falta información", "strategy": c.strategy})
    assert row["status"] == "generator_abstention" and row["error_origin"] == "abstencion_generacion"
    row = run_one(graph, questions, "B", provider, "SIA-1",
                  lambda q, c: {"success": True, "sql": f"SELECT * FROM {S}caso_ai AS t1, {S}caso_ai AS t2", "error": "", "strategy": c.strategy})
    assert row["status"] == "rejected" and row["error_origin"] == "validacion"
    clarification = ExplorerProvider(FakeAgent(explorer, {"status": "clarification", "usage": {}, "llm_calls": 1}))
    row = run_one(graph, questions, "C", clarification, "SIA-1", lambda q, c: pytest.fail("no generation"))
    assert row["error_origin"] == "abstencion_recuperacion"


def test_summary_reports_every_component(graph, questions, explorer):
    from src.context_providers import DeterministicRetrievalProvider
    items, _ = questions
    sql = next(i for i in items if i["id"] == "SIA-1")["references"][0]
    row = run_one(graph, questions, "B", DeterministicRetrievalProvider(explorer), "SIA-1",
                  lambda q, c: {"success": True, "sql": sql, "error": "", "strategy": c.strategy},
                  execute=lambda s, c, q: reference_result(questions, "SIA-1"))
    summary = A.summarize([row])["B"]
    for key in ("execution_accuracy", "correct_automatic", "semantic_manual", "abstentions", "errors_by_origin",
                "llm_calls", "tokens", "seconds", "quota_wait_seconds", "context_tokens", "provider_errors", "budget_blocked"):
        assert key in summary
    assert summary["execution_accuracy"] == 1 and summary["tokens"]["generation"]["input_tokens"] == 4000


def test_frozen_references_and_selection(questions):
    items, references = questions
    assert len(items) == 16 and {i["id"] for i in items} == set(references)
    assert [i["id"] for i in items if A.time_dependent(i)] == ["EV-7"]
    assert [i["id"] for i in A.select_questions(items, ["MB-2", "GR-1"])] == ["MB-2", "GR-1"]
    with pytest.raises(SystemExit):
        A.select_questions(items, ["NO-EXISTE"])


def test_run_requires_explicit_confirmation(monkeypatch):
    monkeypatch.setenv("SQLSERVER_MAX_ROWS", "200")
    monkeypatch.setattr("src.explorador.Explorer", lambda **kwargs: None)
    with pytest.raises(SystemExit, match="confirm-llm-calls"):
        A.main(["run", "--architectures", "A", "--questions", "SIA-1"])


def test_budget_estimate_per_architecture(graph, explorer, questions):
    items, _ = questions
    report = A.estimate(graph, explorer, items, ["A", "B", "C"])
    a, b, c = (report["architectures"][k] for k in "ABC")
    assert len(a["blocked_on_free_tier"]) == 16 and a["fits_context_window"] and a["fits_developer_tpm_per_request"]
    assert a["generator_request_tokens"]["mean"] > 3 * b["generator_request_tokens"]["mean"]
    assert c["llm_calls"] > b["llm_calls"] == 16
    assert report["metadata"]["prompt_version"] >= "5.3.1"
