"""Step 4.1: provider projection and budget regressions (no live Groq calls)."""
from copy import deepcopy
import json
from pathlib import Path
import pickle
from types import SimpleNamespace

import pytest


ROOT = Path(__file__).resolve().parents[1]
MB = ROOT / "artifacts" / "multibase"
SIA, SID = "SIA_CENCINAI.dbo.", "SIDINACC_LOCAL.dbo."
CASE, PERSON = SIA + "caso_ai", SID + "CAF_PERSONA"
REGION = SID + "CAF_CAT_REGION"


@pytest.fixture
def explorer():
    with (MB / "graph.pkl").open("rb") as handle:
        graph = pickle.load(handle)
    preferred = [CASE, PERSON, SID + "RCS_ESTABLECIMIENTO", REGION,
                 SIA + "vinculo_persona", SID + "CAF_CAT_OFICINA_LOCAL"]
    scores = {table: 0.9 - i * 0.03 for i, table in enumerate(preferred)}
    scores.update({table: 0.1 for table in graph if table not in scores})
    return SimpleNamespace(multibase=True, graph=graph,
                           _combined_scores=lambda question: dict(scores))


def make_reply(name, args, call_id):
    from langchain_core.messages import AIMessage

    return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": call_id}],
                     usage_metadata={"input_tokens": 100, "output_tokens": 5, "total_tokens": 105})


def mocked_agent(monkeypatch, explorer, replies, budget=6000):
    from src import agent_explorador_langchain as implementation

    class Model:
        def bind_tools(self, tools):
            return self

    calls = []
    queue = iter(replies)

    def invoke(model, messages):
        calls.append(deepcopy(messages))
        reply = next(queue)
        if isinstance(reply, Exception):
            raise reply
        return reply

    monkeypatch.setattr(implementation, "build_llm", lambda *a, **kw: Model())
    monkeypatch.setattr(implementation, "invoke_with_backoff", invoke)
    agent = implementation.AgentExplorerLC(explorer, context_budget_tokens=budget)
    agent.tpm_limit = 0  # mocked LLM: no provider TPM quota
    return agent, calls


def size(value):
    return len(json.dumps(value, ensure_ascii=False))


def test_global_search_projection_is_smaller_and_contains_qualified_candidates(explorer):
    from src.services.explorer_tools import search_tables, compact_tool_result

    query = "¿Cuántos casos de Atención Interdisciplinaria existen por estado registrado?"
    full = search_tables(explorer, query)
    before = deepcopy(full)
    compact = compact_tool_result(explorer, "search_tables", full, query)
    encoded = json.dumps(compact, ensure_ascii=False)
    assert size(compact) < size(full)
    assert full == before, "Provider projection must not mutate the full semantic result"
    assert CASE in encoded and PERSON in encoded
    assert "SIA_CENCINAI" in encoded and "SIDINACC_LOCAL" in encoded
    assert "estado" in encoded.lower()
    assert str(full[0]["score"]) in encoded
    for source, item in zip(full, compact):
        assert {k: item[k] for k in ("table", "database", "score")} == {
            k: source[k] for k in ("table", "database", "score")}
        assert len(item["columns"]) <= 5
        assert item["omitted_columns"] == len(source["columns"]) - len(item["columns"])
        assert all(c["name"] in {col["name"] for col in source["columns"]}
                   for c in item["columns"])


def test_neighbor_projection_keeps_real_join_pairs_and_collation(explorer):
    from src.services.explorer_tools import table_neighbors, compact_tool_result

    full = table_neighbors(explorer, CASE)
    before = deepcopy(full)
    compact = compact_tool_result(explorer, "table_neighbors", full, "Casos por sexo institucional")
    encoded = json.dumps(compact, ensure_ascii=False)
    assert size(compact) < size(full)
    assert full == before
    for term in (CASE, PERSON, "per_id_persona", "PER_idPersona", "Latin1_General_100_CI_AS"):
        assert term in encoded
    assert "verified_logical" in encoded and "declared_fk" in encoded
    compound = next(r for r in full["relationships"] if len(r["column_pairs"]) > 1)
    for pair in compound["column_pairs"]:
        assert pair["from_column"] in encoded
        assert pair["to_column"] in encoded
    assert len(full["relationships"]) == len(compact["relationships"])
    for source, projected in zip(full["relationships"], compact["relationships"]):
        for field in ("from_table", "to_table", "column_pairs", "kind", "join_condition",
                      "collation", "additional_join_conditions"):
            assert projected[field] == source[field]


def test_path_projection_keeps_route_candidates_and_join_conditions(explorer):
    from src.services.explorer_tools import find_join_path, compact_tool_result

    full = find_join_path(explorer, CASE, REGION)
    before = deepcopy(full)
    compact = compact_tool_result(explorer, "find_join_path", full, "Casos por región")
    encoded = json.dumps(compact, ensure_ascii=False)
    assert size(compact) < size(full)
    assert full == before
    for path in full["paths"]:
        for node in path["nodes"]:
            assert node in encoded
    for source, projected in zip(full["paths"], compact["paths"]):
        assert source["nodes"] == projected["nodes"]
        for original, segment in zip(source["segments"], projected["segments"]):
            assert len(original["relationships"]) == len(segment["relationship_ids"])
            for relation, rid in zip(original["relationships"], segment["relationship_ids"]):
                assert compact["relationships"][rid]["column_pairs"] == relation["column_pairs"]
                assert compact["relationships"][rid]["join_condition"] == relation["join_condition"]
    assert "establecimiento_id" in encoded
    assert "EST_idEstablecimiento" in encoded


def test_agent_preserves_full_local_trace_and_schema_while_sending_compact_results(monkeypatch,
                                                                                explorer):
    from src.services.explorer_tools import table_neighbors, finalize_multibase

    payload = {"tables": [CASE, PERSON], "reasoning": "Consulta sintética"}
    agent, calls = mocked_agent(monkeypatch, explorer, [
        make_reply("table_neighbors", {"table": CASE}, "neighbors"),
        make_reply("deliver_final_tables", payload, "final"),
    ], budget=15000)
    result = agent.retrieve("Casos por sexo institucional")
    assert result["status"] == "ready"
    trace = result["trace"]
    assert trace[1]["result"] == table_neighbors(explorer, CASE)
    for key, value in finalize_multibase(explorer, payload, trace).items():
        assert result[key] == value
    assert result["schema_context"][CASE]["columns"] == explorer.graph.nodes[CASE]["columns"]
    assert result["schema_context"][PERSON]["columns"] == explorer.graph.nodes[PERSON]["columns"]
    assert len(calls) == 2
    assert len(calls[-1][-1].content) < size(trace[1]["result"])
    assert "Latin1_General_100_CI_AS" in calls[-1][-1].content
    diagnostics = result["diagnostics"]
    assert len(diagnostics["calls"]) == 2
    assert len(diagnostics["tool_responses"]) == 2
    assert diagnostics["usage"] == {"input_tokens": 200, "output_tokens": 10}
    for call in diagnostics["calls"]:
        assert call["estimated_input_tokens"] > 0
        assert call["request_bytes_estimated"] > 0
        assert call["status"] == "ok"
    assert all(r["sent_bytes"] < r["original_bytes"] for r in diagnostics["tool_responses"])


def test_pre_call_budget_blocks_before_any_provider_invocation(monkeypatch, explorer):
    agent, calls = mocked_agent(monkeypatch, explorer, [], budget=1)
    result = agent.retrieve("Pregunta sintética")
    assert result["status"] == "failed"
    assert "budget" in result["message"].lower() or "presupuesto" in result["message"].lower()
    assert not result["tables"] and not result["schema_context"]
    assert calls == []
    assert result["diagnostics"]["calls"][0]["status"] == "budget_blocked"
    assert result["diagnostics"]["calls"][0]["estimated_input_tokens"] > 1


def test_initial_compact_search_fits_default_budget_for_synthetic_query(monkeypatch, explorer):
    agent, calls = mocked_agent(monkeypatch, explorer, [
        make_reply("deliver_final_tables", {"tables": [CASE], "reasoning": "prueba"}, "final"),
    ])
    result = agent.retrieve("Casos por estado")
    assert result["status"] == "ready" and len(calls) == 1
    diagnostics = result["diagnostics"]
    assert diagnostics["calls"][0]["estimated_input_tokens"] <= diagnostics["budget_estimated_input_tokens"]
    assert diagnostics["tool_responses"][0]["sent_bytes"] < diagnostics["tool_responses"][0]["original_bytes"]


def test_targeted_mb1_neighbor_and_stable_relation_id_fit_default_budget(monkeypatch, explorer):
    from src.services.explorer_tools import compact_tool_result, table_neighbors

    full = table_neighbors(explorer, CASE)
    compact = compact_tool_result(explorer, "table_neighbors", full, "Casos por sexo institucional")
    relation = next(r for r in compact["relationships"] if r["from_table"] == CASE
                    and r["to_table"] == PERSON)
    agent, calls = mocked_agent(monkeypatch, explorer, [
        make_reply("table_neighbors", {"table": CASE, "target": PERSON}, "narrow"),
        make_reply("deliver_final_tables", {"tables": [CASE, PERSON], "reasoning": "prueba",
                                            "relation_ids": [relation["relationship_id"]]}, "final"),
    ])
    result = agent.retrieve("Casos por sexo institucional")
    assert result["status"] == "ready", result["message"]
    assert len(calls) == 2
    assert result["trace"][1]["result"]["neighbors"] == [PERSON]
    assert len(result["trace"][1]["result"]["relationships"]) == 1
    assert result["relationships"] == result["trace"][1]["result"]["relationships"]
    assert result["relationships"][0]["collation"]["name"] == "Latin1_General_100_CI_AS"
    assert all(c["estimated_input_tokens"] <= 6000 for c in result["diagnostics"]["calls"])


def test_path_id_selection_reconstructs_full_local_route_and_rejects_unrecovered_ids(explorer):
    from src.services.explorer_tools import compact_tool_result, finalize_multibase, find_join_path

    full = find_join_path(explorer, CASE, REGION)
    compact = compact_tool_result(explorer, "find_join_path", full, "Casos por región")
    path = compact["paths"][0]
    trace = [{"tool": "find_join_path", "result": full}]
    args = {"tables": [CASE, REGION], "reasoning": "prueba", "path_ids": [path["path_id"]]}
    ready = finalize_multibase(explorer, args, trace)
    assert ready["status"] == "ready"
    assert ready["join_paths"] == [full["paths"][0]]
    assert set(ready["tables"]) == set(path["nodes"])
    for unknown in ([{"tool": "search_tables", "result": []}], []):
        invalid = finalize_multibase(explorer, args, unknown)
        assert invalid["status"] == "failed" and not invalid["tables"]
    invalid = finalize_multibase(explorer, {**args, "path_ids": ["path_inventado"]}, trace)
    assert invalid["status"] == "failed" and not invalid["tables"]


def test_relation_id_requires_recovered_and_in_scope_relation(explorer):
    from src.services.explorer_tools import compact_tool_result, finalize_multibase, table_neighbors

    full = table_neighbors(explorer, CASE)
    compact = compact_tool_result(explorer, "table_neighbors", full)
    relation_id = next(r["relationship_id"] for r in compact["relationships"]
                       if r["from_table"] == CASE and r["to_table"] == PERSON)
    args = {"tables": [CASE, PERSON], "reasoning": "prueba", "relation_ids": [relation_id]}
    for bad_args, trace in ((args, []),
                            ({**args, "relation_ids": ["rel_inventada"]},
                             [{"tool": "table_neighbors", "result": full}]),
                            ({**args, "tables": [CASE]}, [{"tool": "table_neighbors", "result": full}])):
        result = finalize_multibase(explorer, bad_args, trace)
        assert result["status"] == "failed" and not result["tables"]


def test_repeat_tool_response_uses_short_reference_without_losing_local_trace(monkeypatch, explorer):
    agent, calls = mocked_agent(monkeypatch, explorer, [
        make_reply("table_neighbors", {"table": CASE}, "n1"),
        make_reply("table_neighbors", {"table": CASE}, "n2"),
        make_reply("deliver_final_tables", {"tables": [CASE], "reasoning": "prueba"}, "final"),
    ], budget=15000)
    result = agent.retrieve("Casos por estado")
    assert result["status"] == "ready"
    assert result["trace"][1]["result"] == result["trace"][2]["result"]
    assert len(calls) == 3
    first, repeated = calls[1][-1].content, calls[2][-1].content
    assert len(repeated) < len(first)
    assert any(term in repeated.lower() for term in ("refer", "repet", "previo", "already provided"))
    responses = result["diagnostics"]["tool_responses"]
    assert responses[0]["duplicate"] is False
    assert responses[1]["duplicate"] is False
    assert responses[2]["duplicate"] is True
    assert responses[2]["sent_bytes"] < responses[1]["sent_bytes"]


def test_http_413_keeps_transport_failure_and_sanitized_diagnostics(monkeypatch, explorer):
    monkeypatch.setenv("GROQ_API_KEY", "synthetic_secret_for_redaction")
    error = RuntimeError("413 provider response")
    error.status_code = 413
    error.body = {"error": {"message": "Request too large; API key synthetic_secret_for_redaction "
                                      "Bearer synthetic_bearer_token gsk_synthetic_key"}}
    agent, calls = mocked_agent(monkeypatch, explorer, [error])
    with pytest.raises(RuntimeError) as raised:
        agent.retrieve("Pregunta sintética")
    assert raised.value.status_code == 413
    assert len(calls) == 1
    diagnostics = agent.last_diagnostics
    assert diagnostics["calls"]
    record = diagnostics["calls"][0]
    assert record["http_status"] == 413
    assert record["status"] == "provider_error"
    assert "Request too large" in record["provider_message"]
    assert record["retry_count"] == 0
    encoded = json.dumps(diagnostics)
    for secret in ("synthetic_secret_for_redaction", "synthetic_bearer_token", "gsk_synthetic_key"):
        assert secret not in encoded


def test_prompt_distinguishes_exploration_from_actual_data_execution():
    from src.agent_explorador_langchain import MULTIBASE_PROMPT

    prompt = " ".join(MULTIBASE_PROMPT.lower().split())
    assert "unsupported significa exclusivamente" in prompt
    assert "entidades/campos necesarios no existen" in prompt
    assert "no que no puedas ejecutar sql" in prompt
    assert "ready aunque no puedas ejecutar el conteo" in prompt


def test_filtered_re_evaluation_runs_only_requested_ids_and_preserves_prior_results(monkeypatch, tmp_path):
    from scripts import evaluate_multibase_explorer as evaluation

    path = tmp_path / "explorer_multibase_evaluation.json"
    baseline = [{"id": "SIA-1", "passed": True, "previous_evidence": "preserved"},
                {"id": "MB-2", "passed": False, "previous_run": "earlier"}]
    path.write_text(json.dumps(baseline), encoding="utf-8")
    monkeypatch.setattr(evaluation, "resolve_results_path", lambda filename: path)
    monkeypatch.setattr(evaluation, "Explorer", lambda **kwargs: object())
    questions = []

    class FakeAgent:
        def __init__(self, *args):
            pass

        def retrieve(self, question):
            questions.append(question)
            case = next(c for c in evaluation.CASES if c[1] == question)
            _, _, tables, edges = case
            return {"status": "ready", "tables": tables,
                    "relationships": [{"from_table": a, "to_table": b} for a, b in edges],
                    "sources": sorted({t.split(".")[0] for t in tables}),
                    "usage": {"input_tokens": 100, "output_tokens": 5}}

    monkeypatch.setattr(evaluation, "AgentExplorerLC", FakeAgent)
    assert evaluation.main(["--ids", "SIA-2", "MB-2"]) == 0
    assert len(questions) == 2
    assert questions == [case[1] for case in evaluation.CASES if case[0] in {"SIA-2", "MB-2"}]
    records = json.loads(path.read_text(encoding="utf-8"))
    assert records[:2] == baseline
    assert [r["id"] for r in records[2:]] == ["SIA-2", "MB-2"]
    assert all(r["passed"] for r in records[2:])
    assert records[-1]["cumulative_usage"] == {"input_tokens": 200, "output_tokens": 10}


def test_tpm_pacing_waits_locally_instead_of_sending_a_request_that_would_hit_429(monkeypatch, explorer):
    agent, _ = mocked_agent(monkeypatch, explorer, [])
    clock = {"now": 100.0}
    sleeps = []
    agent._clock = lambda: clock["now"]

    def fake_sleep(seconds):
        sleeps.append(seconds)
        clock["now"] += seconds

    agent._sleep = fake_sleep
    agent.tpm_limit = 8000
    assert agent._pace(4000) == 0  # empty window: no wait
    agent._tpm_window.append((100.0, 5075))
    clock["now"] = 110.0
    waited = agent._pace(4065)  # 5075 + 4065 > 8000, as in the observed MB-1 429
    assert sleeps and waited == pytest.approx(50.5)
    assert not agent._tpm_window, "expired entries leave the 60 s window"
    agent.tpm_limit = 0
    assert agent._pace(10 ** 6) == 0


def test_mb1_redundant_join_path_after_direct_neighbor_stays_within_default_budget(monkeypatch, explorer):
    """Observed live MB-1: neighbors(target) -> find_join_path -> budget_blocked (6113 > 6000)."""
    from src.services.explorer_tools import compact_tool_result, find_join_path, table_neighbors

    relation = next(r for r in compact_tool_result(explorer, "table_neighbors", table_neighbors(explorer, CASE), "")
                    ["relationships"] if r["from_table"] == CASE and r["to_table"] == PERSON)
    agent, calls = mocked_agent(monkeypatch, explorer, [
        make_reply("table_neighbors", {"table": CASE, "target": PERSON}, "narrow"),
        make_reply("find_join_path", {"source": CASE, "target": PERSON}, "path"),
        make_reply("deliver_final_tables", {"tables": [CASE, PERSON], "reasoning": "prueba",
                                            "relation_ids": [relation["relationship_id"]]}, "final"),
    ])
    question = "¿Cuántos casos SIA existen por código de sexo institucional de la persona, no por snapshot?"
    result = agent.retrieve(question)
    assert result["status"] == "ready", result["message"]
    assert result["trace"][2]["result"] == find_join_path(explorer, CASE, PERSON), "full local trace kept"
    sent = json.loads(calls[-1][-1].content)
    assert sent["direct_relation_ids"] == [relation["relationship_id"]]
    assert all(set(p) == {"path_id", "nodes"} for p in sent["paths"])
    assert all(c["estimated_input_tokens"] <= 6000 for c in result["diagnostics"]["calls"])
    assert any(r["from_table"] == CASE and r["to_table"] == PERSON for r in result["relationships"])


def test_refinement_search_sends_only_identity_for_tables_already_sent(monkeypatch, explorer):
    """Observed live MB-2/MB-3/NO: repeated refinement hits pushed the context over budget."""
    from src.services.explorer_tools import search_tables

    agent, calls = mocked_agent(monkeypatch, explorer, [
        make_reply("search_tables", {"query": "región nombre"}, "refine"),
        make_reply("deliver_final_tables", {"tables": [], "reasoning": "", "status": "clarification",
                                            "message": "Aclarar"}, "final"),
    ])
    result = agent.retrieve("Casos por región institucional")
    assert result["trace"][1]["result"] == search_tables(explorer, "región nombre"), "full local trace kept"
    sent = json.loads(calls[-1][-1].content)
    first = {item["table"] for item in result["trace"][0]["result"]}
    for item in sent:
        if item["table"] in first:
            assert item == {"table": item["table"], "database": item["database"],
                            "score": item["score"], "already_sent": True}
        else:
            assert "columns" in item
    assert any(item.get("already_sent") for item in sent)
