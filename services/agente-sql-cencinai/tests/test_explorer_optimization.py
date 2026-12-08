"""Step 4.1: provider projection and budget regressions (no live Groq calls)."""
from copy import deepcopy
import json
from pathlib import Path
import pickle
from types import SimpleNamespace

import pytest


ROOT = Path(__file__).resolve().parents[1]
# Paso 7.2.1: the frozen 4.4 explorer / local retriever are tested on the graph they were evaluated
# with (archived before the territorial relations were enabled); the current graph is covered by
# the architecture-A tests.
MB = ROOT / "artifacts" / "multibase" / "history" / "pre-7.2.1"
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
        def bind_tools(self, tools, **kwargs):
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
    from src.services.explorer_tools import finalize_multibase

    payload = {"status": "ready", "tables": [CASE, PERSON], "reasoning": "Consulta sintética"}
    agent, calls = mocked_agent(monkeypatch, explorer, [make_reply("select_context", payload, "final")],
                                budget=15000)
    result = agent.retrieve("Casos por sexo institucional")
    assert result["status"] == "ready"
    trace = result["trace"]
    assert [step["tool"] for step in trace] == ["search_tables", "prepare_context"]
    prepared = trace[1]["result"]
    for key, value in finalize_multibase(explorer, agent._final_args(payload, trace), trace).items():
        assert result[key] == value
    assert result["schema_context"][CASE]["columns"] == explorer.graph.nodes[CASE]["columns"]
    assert result["schema_context"][PERSON]["columns"] == explorer.graph.nodes[PERSON]["columns"]
    assert len(calls) == 1
    sent = calls[0][-1].content
    assert len(sent) < size(trace[0]["result"]) + size(prepared)
    assert "Latin1_General_100_CI_AS" in sent
    diagnostics = result["diagnostics"]
    assert diagnostics["llm_calls"] == 1 and len(diagnostics["calls"]) == 1
    assert diagnostics["usage"] == {"input_tokens": 100, "output_tokens": 5}
    call = diagnostics["calls"][0]
    assert call["estimated_input_tokens"] > 0 and call["request_bytes_estimated"] > 0
    assert call["status"] == "ok" and call["purpose"] == "selection"
    assert diagnostics["contexts"][0]["sent_bytes"] < size(trace[0]["result"])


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
        make_reply("select_context", {"status": "ready", "tables": [CASE], "reasoning": "prueba"}, "final"),
    ])
    result = agent.retrieve("Casos por estado")
    assert result["status"] == "ready" and len(calls) == 1
    diagnostics = result["diagnostics"]
    assert diagnostics["calls"][0]["estimated_input_tokens"] <= diagnostics["budget_estimated_input_tokens"]
    assert diagnostics["contexts"][0]["sent_bytes"] < size(result["trace"][0]["result"])


def test_targeted_mb1_neighbor_and_stable_relation_id_fit_default_budget(monkeypatch, explorer):
    """Live 4.2 MB-1: a relation_id cited towards an undeclared catalog must not add that catalog."""
    from src.services.explorer_tools import _relation_id, _edge_relations

    relation = next(r for r in _edge_relations(explorer.graph, CASE, PERSON)
                    if r["from_table"] == CASE and r["to_table"] == PERSON)
    to_catalog = _edge_relations(explorer.graph, PERSON, SID + "CAF_CAT_SEXO")[0]
    patch_search(monkeypatch, explorer, {"q": [CASE, PERSON, SID + "CAF_CAT_SEXO"]})
    agent, calls = mocked_agent(monkeypatch, explorer, [
        make_reply("select_context", {"status": "ready", "tables": [CASE, PERSON], "reasoning": "prueba",
                                      "relation_ids": [_relation_id(relation), _relation_id(to_catalog)]}, "final"),
    ])
    result = agent.retrieve("q")
    assert result["status"] == "ready", result["message"]
    assert len(calls) == 1
    assert result["tables"] == [CASE, PERSON], "tables is authoritative; undeclared leaf pruned"
    assert [_relation_id(r) for r in result["relationships"]] == [_relation_id(relation)]
    assert result["relationships"][0]["collation"]["name"] == "Latin1_General_100_CI_AS"
    assert result["diagnostics"]["calls"][0]["selection"]["relation_ids"] == [
        _relation_id(relation), _relation_id(to_catalog)], "raw model selection kept for audit"
    assert all(c["estimated_input_tokens"] <= 6000 for c in result["diagnostics"]["calls"])


def test_relation_to_undeclared_entity_between_declared_ones_is_kept_as_intermediate(monkeypatch, explorer):
    from src.services.explorer_tools import _relation_id, _edge_relations

    patch_search(monkeypatch, explorer, {"q": [CASE, ESTABLISHMENT, OFFICE, REGION]})
    ids = [_relation_id(next(iter(_edge_relations(explorer.graph, a, b))))
           for a, b in ((CASE, ESTABLISHMENT), (ESTABLISHMENT, OFFICE), (OFFICE, REGION))]
    agent, _ = mocked_agent(monkeypatch, explorer, [make_reply("select_context", {
        "status": "ready", "tables": [CASE, REGION], "reasoning": "x", "relation_ids": ids}, "f")])
    result = agent.retrieve("q")
    assert result["status"] == "ready", result["message"]
    assert result["tables"] == [CASE, REGION, ESTABLISHMENT, OFFICE]
    assert sorted(_relation_id(r) for r in result["relationships"]) == sorted(ids)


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


# ---------------------------------------------------------------------------
# Paso 4.2: local deterministic preparation + one structured LLM selection.
# ---------------------------------------------------------------------------
ESTABLISHMENT, OFFICE, SEX = SID + "RCS_ESTABLECIMIENTO", SID + "CAF_CAT_OFICINA_LOCAL", SID + "CAF_CAT_SEXO"


def hits(explorer, *tables):
    from src.services.explorer_tools import _multibase_hit

    return [_multibase_hit(explorer, t, 0.9 - i * 0.05) for i, t in enumerate(tables)]


def patch_search(monkeypatch, explorer, mapping):
    """Deterministic search results per query (first entry is the default)."""
    from src import agent_explorador_langchain as implementation

    default = next(iter(mapping.values()))
    queries = []

    def search(ex, query, top_n=6, database=None):
        queries.append((query, top_n, database))
        return hits(explorer, *mapping.get(query, default))[:top_n]

    monkeypatch.setattr(implementation, "search_tables_impl", search)
    return queries


def test_prepare_recovers_verified_direct_relationships_among_candidates(explorer):
    from src.services.explorer_tools import prepare_multibase_context, _edge_relations

    context = prepare_multibase_context(explorer, hits(explorer, CASE, PERSON, SEX))
    pairs = {(r["from_table"], r["to_table"]) for r in context["relationships"]}
    assert (CASE, PERSON) in pairs and (PERSON, SEX) in pairs
    expected = _edge_relations(explorer.graph, CASE, PERSON)
    assert all(r in context["relationships"] for r in expected)
    assert all(r.get("enabled", True) and r.get("status") != "pending_review" for r in context["relationships"])
    assert context["paths"] == [] and context["intermediates"] == [], "already connected: no extra paths"
    collation = next(r for r in context["relationships"] if r["from_table"] == CASE and r["to_table"] == PERSON)
    assert collation["collation"]["name"] == "Latin1_General_100_CI_AS"


def test_prepare_adds_bounded_paths_with_low_similarity_intermediates(explorer):
    from src.services.explorer_tools import prepare_multibase_context

    context = prepare_multibase_context(explorer, hits(explorer, CASE, REGION))
    assert context["relationships"] == []
    assert 1 <= len(context["paths"]) <= 2
    first = context["paths"][0]["nodes"]
    assert first == [CASE, ESTABLISHMENT, OFFICE, REGION]
    assert ESTABLISHMENT in context["intermediates"] and OFFICE in context["intermediates"]
    for path in context["paths"]:
        assert path["nodes"][0] in (CASE, REGION) and path["nodes"][-1] in (CASE, REGION)
        assert all(s["relationships"] for s in path["segments"])


def test_compact_selection_context_lists_each_entity_relationship_once(explorer):
    from src.services.explorer_tools import compact_selection_context, prepare_multibase_context

    context = prepare_multibase_context(explorer, hits(explorer, CASE, REGION, PERSON))
    compact = compact_selection_context(explorer, context, "Casos por región del establecimiento")
    tables = [e["table"] for e in compact["entities"]]
    assert len(tables) == len(set(tables))
    roles = {e["table"]: e["role"] for e in compact["entities"]}
    assert roles[CASE] == roles[REGION] == "candidate"
    assert roles[ESTABLISHMENT] == roles[OFFICE] == "intermediate"
    assert "score" not in next(e for e in compact["entities"] if e["table"] == OFFICE)
    referenced = {i for p in compact["paths"] for segment in p["relationship_ids"] for i in segment}
    assert referenced <= set(compact["relationships"])
    encoded = json.dumps(compact, ensure_ascii=False)
    for relation_id in compact["relationships"]:
        assert encoded.count(f'"{relation_id}":') == 1, "relationship details appear only once"
    assert all("evidence" not in r and "column_pairs" not in r for r in compact["relationships"].values())


def test_single_structured_call_selects_path_and_incorporates_intermediates(monkeypatch, explorer):
    from src.services.explorer_tools import _stable_id

    patch_search(monkeypatch, explorer, {"q": [CASE, REGION]})
    route = [CASE, ESTABLISHMENT, OFFICE, REGION]
    agent, calls = mocked_agent(monkeypatch, explorer, [make_reply("select_context", {
        "status": "ready", "tables": [CASE, REGION], "reasoning": "vía establecimiento",
        "path_ids": [_stable_id("path_", route)]}, "final")])
    result = agent.retrieve("q")
    assert result["status"] == "ready", result["message"]
    assert len(calls) == 1 and result["llm_calls"] == 1
    assert result["tables"] == [CASE, REGION, ESTABLISHMENT, OFFICE]
    assert result["join_paths"][0]["nodes"] == route
    assert result["sources"] == ["SIA_CENCINAI", "SIDINACC_LOCAL"]
    edges = {(r["from_table"], r["to_table"]) for r in result["relationships"]}
    assert {(CASE, ESTABLISHMENT), (ESTABLISHMENT, OFFICE), (OFFICE, REGION)} <= edges


def test_single_domain_selection_returns_only_that_source(monkeypatch, explorer):
    patch_search(monkeypatch, explorer, {"q": [CASE, PERSON]})
    agent, _ = mocked_agent(monkeypatch, explorer, [make_reply("select_context", {
        "status": "ready", "tables": [CASE], "reasoning": "solo SIA"}, "final")])
    result = agent.retrieve("q")
    assert result["status"] == "ready" and result["tables"] == [CASE]
    assert result["sources"] == ["SIA_CENCINAI"]


def test_relationship_recovered_by_neighbors_is_as_valid_as_a_find_join_path_route(explorer):
    """A route built from table_neighbors-recovered relations is not rejected for its tool."""
    from src.services.explorer_tools import finalize_multibase, table_neighbors

    route = [CASE, PERSON, SEX]
    trace = [{"tool": "table_neighbors", "result": table_neighbors(explorer, CASE)},
             {"tool": "table_neighbors", "result": table_neighbors(explorer, PERSON)}]
    result = finalize_multibase(explorer, {"tables": [CASE, SEX], "reasoning": "prueba",
                                           "join_paths": [route]}, trace)
    assert result["status"] == "ready", result["message"]
    assert result["join_paths"][0]["nodes"] == route
    assert set(result["tables"]) == set(route)
    # Without the second neighbor lookup the PERSON-SEX relation was never recovered.
    partial = finalize_multibase(explorer, {"tables": [CASE, SEX], "reasoning": "prueba",
                                            "join_paths": [route]}, trace[:1])
    assert partial["status"] == "failed" and not partial["tables"]
    # Nonexistent edges are never accepted, even when both entities were recovered.
    invented = finalize_multibase(explorer, {"tables": [CASE, SEX], "reasoning": "prueba",
                                             "join_paths": [[CASE, SEX]]}, trace)
    assert invented["status"] == "failed"


def test_disabled_or_pending_relationships_are_never_recoverable(explorer):
    from src.services.explorer_tools import _path_from_recovered, _relation_id, prepare_multibase_context

    graph = deepcopy(explorer.graph)
    for relation in graph[CASE][PERSON]["relationships"]:
        relation["enabled"] = False
    disabled = SimpleNamespace(multibase=True, graph=graph, _combined_scores=explorer._combined_scores)
    context = prepare_multibase_context(disabled, hits(disabled, CASE, PERSON))
    assert not any(r["from_table"] == CASE and r["to_table"] == PERSON for r in context["relationships"])
    every_id = {_relation_id(r) for r in explorer.graph[CASE][PERSON]["relationships"]}
    assert _path_from_recovered(graph, [CASE, PERSON], every_id) is None


def test_refinement_is_a_single_extra_call_with_merged_candidates(monkeypatch, explorer):
    from src.services.explorer_tools import _relation_id, _edge_relations

    queries = patch_search(monkeypatch, explorer, {"q": [CASE, PERSON], "establecimiento": [ESTABLISHMENT]})
    relation = next(r for r in _edge_relations(explorer.graph, CASE, ESTABLISHMENT) if r["from_table"] == CASE)
    agent, calls = mocked_agent(monkeypatch, explorer, [
        make_reply("select_context", {"status": "refine", "reasoning": "falta establecimiento",
                                      "refinement_queries": ["establecimiento"], "keep_tables": [CASE]}, "r"),
        make_reply("select_context", {"status": "ready", "tables": [CASE, ESTABLISHMENT], "reasoning": "ok",
                                      "relation_ids": [_relation_id(relation)]}, "final"),
    ])
    result = agent.retrieve("q")
    assert result["status"] == "ready", result["message"]
    assert len(calls) == 2 and result["llm_calls"] == 2
    assert result["diagnostics"]["refinement_used"] is True
    assert [c["purpose"] for c in result["diagnostics"]["calls"]] == ["selection", "refinement"]
    assert queries == [("q", 6, None), ("establecimiento", 4, None)]
    prepared = [s for s in result["trace"] if s["tool"] == "prepare_context"]
    # keep_tables orders and abbreviates; it never discards an earlier anchor.
    assert prepared[1]["input"]["candidates"] == [CASE, ESTABLISHMENT, PERSON]
    second_context = json.loads(calls[1][-1].content.split("(JSON): ", 1)[1].split("\n\n", 1)[0])
    roles = {e["table"]: e["role"] for e in second_context["entities"]}
    assert roles[CASE] == roles[ESTABLISHMENT] == "candidate"
    assert roles[PERSON] == "previous_candidate"
    assert "no uses refine" in calls[1][-1].content


def test_insufficient_retrieval_after_refinement_is_not_converted_to_unsupported(monkeypatch, explorer):
    patch_search(monkeypatch, explorer, {"q": [CASE]})
    refine = {"status": "refine", "reasoning": "falta", "refinement_queries": ["presupuesto"]}
    agent, calls = mocked_agent(monkeypatch, explorer, [make_reply("select_context", refine, "a"),
                                                        make_reply("select_context", refine, "b")])
    result = agent.retrieve("q")
    assert len(calls) == 2, "never more than one refinement call"
    assert result["status"] == "failed" and result["status"] != "unsupported"
    assert "refinement" in result["message"].lower()


def test_nonready_selection_is_normalized_without_entities(monkeypatch, explorer):
    patch_search(monkeypatch, explorer, {"q": [CASE, PERSON]})
    agent, _ = mocked_agent(monkeypatch, explorer, [make_reply("select_context", {
        "status": "clarification", "tables": [PERSON], "relation_ids": ["rel_x"],
        "reasoning": "¿Qué significa activa?"}, "final")])
    result = agent.retrieve("q")
    assert result["status"] == "clarification"
    assert result["message"] == "¿Qué significa activa?"
    assert not result["tables"] and not result["schema_context"]


def test_relation_ids_with_path_ids_keep_alternatives_of_unchosen_segments(monkeypatch, explorer):
    from src.services.explorer_tools import _relation_id, _stable_id, _edge_relations

    patch_search(monkeypatch, explorer, {"q": [CASE, REGION]})
    route = [CASE, ESTABLISHMENT, OFFICE, REGION]
    first = next(r for r in _edge_relations(explorer.graph, CASE, ESTABLISHMENT) if r["from_table"] == CASE)
    agent, _ = mocked_agent(monkeypatch, explorer, [make_reply("select_context", {
        "status": "ready", "tables": [CASE, REGION], "reasoning": "prueba",
        "path_ids": [_stable_id("path_", route)], "relation_ids": [_relation_id(first)]}, "final")])
    result = agent.retrieve("q")
    assert result["status"] == "ready", result["message"]
    assert all(segment["relationships"] for segment in result["join_paths"][0]["segments"])


def test_budget_trims_low_priority_paths_and_only_offered_paths_are_recovered(monkeypatch, explorer):
    from src.services.explorer_tools import _stable_id

    patch_search(monkeypatch, explorer, {"q": [CASE, REGION]})
    probe, _ = mocked_agent(monkeypatch, explorer, [make_reply("select_context", {
        "status": "clarification", "reasoning": "x", "message": "x"}, "p")], budget=100000)
    full = probe.retrieve("q")
    assert full["diagnostics"]["contexts"][0]["paths_sent"] == full["diagnostics"]["contexts"][0]["paths_found"] == 2
    smaller = full["diagnostics"]["calls"][0]["estimated_input_tokens"] - 1
    route = [CASE, ESTABLISHMENT, OFFICE, REGION]
    second = full["trace"][1]["result"]["paths"][1]["nodes"]
    agent, calls = mocked_agent(monkeypatch, explorer, [make_reply("select_context", {
        "status": "ready", "tables": [CASE, REGION], "reasoning": "x",
        "path_ids": [_stable_id("path_", second)]}, "f")], budget=smaller)
    result = agent.retrieve("q")
    assert len(calls) == 1
    context = result["diagnostics"]["contexts"][0]
    assert context["paths_sent"] < context["paths_found"]
    assert result["trace"][1]["result"]["paths"][0]["nodes"] == route
    assert result["status"] == "failed", "a path that was trimmed and never offered is not recovered"


def test_diagnostics_separate_llm_calls_tokens_processing_and_quota_wait(monkeypatch, explorer):
    patch_search(monkeypatch, explorer, {"q": [CASE]})
    agent, _ = mocked_agent(monkeypatch, explorer, [make_reply("select_context", {
        "status": "ready", "tables": [CASE], "reasoning": "x"}, "f")])
    clock = {"now": 1000.0}
    agent._clock = lambda: clock["now"]
    agent._sleep = lambda seconds: clock.__setitem__("now", clock["now"] + seconds)
    agent.tpm_limit = 8000
    agent._tpm_window.append((995.0, 7990))
    result = agent.retrieve("q")
    diagnostics = result["diagnostics"]
    assert diagnostics["llm_calls"] == 1
    assert diagnostics["usage"] == {"input_tokens": 100, "output_tokens": 5}
    assert diagnostics["wait_seconds"] == pytest.approx(55.5)
    assert diagnostics["calls"][0]["wait_seconds"] == pytest.approx(55.5)
    for key in ("llm_seconds", "local_seconds", "elapsed_seconds"):
        assert diagnostics[key] >= 0


def test_prompt_distinguishes_catalog_code_from_description():
    from src.agent_explorador_langchain import MULTIBASE_PROMPT

    prompt = " ".join(MULTIBASE_PROMPT.lower().split())
    assert "código frente a descripción de catálogo" in prompt
    assert "no agregues la tabla de catálogo" in prompt
    assert "descripción, nombre o etiqueta" in prompt
    assert "un contexto inicial incompleto no es motivo de unsupported" in prompt


def test_selection_schema_requires_only_status_and_refinement_guidance_is_generic():
    """Live 4.2 run: Groq rejected a refinement-turn selection that omitted reasoning (HTTP 400)."""
    from langchain_core.utils.function_calling import convert_to_openai_tool
    from src.agent_explorador_langchain import MULTIBASE_PROMPT, build_tools

    schema = convert_to_openai_tool(build_tools(SimpleNamespace(multibase=True))[0])["function"]["parameters"]
    assert schema["required"] == ["status"]
    assert schema["properties"]["status"]["enum"] == ["ready", "clarification", "unsupported", "refine"]
    prompt = " ".join(MULTIBASE_PROMPT.lower().split())
    assert "nunca sql ni nombres de tablas supuestos" in prompt
    assert "refinement_database solo si la pregunta nombra explícitamente esa base" in prompt


def test_selection_without_reasoning_still_finalizes(monkeypatch, explorer):
    patch_search(monkeypatch, explorer, {"q": [CASE]})
    agent, _ = mocked_agent(monkeypatch, explorer, [make_reply("select_context", {
        "status": "unsupported", "message": "No existe presupuesto en el catálogo."}, "f")])
    result = agent.retrieve("q")
    assert result["status"] == "unsupported" and result["message"]



def test_refinement_keeps_anchor_omitted_from_keep_tables_and_connects_new_hits(monkeypatch, explorer):
    """Live 4.2 MB-2: keep_tables omitted the case table, so the route to the new hits was lost."""
    from src import agent_explorador_langchain as implementation
    from src.services.explorer_tools import _stable_id

    patch_search(monkeypatch, explorer, {"q": [SIA + "vinculo_persona", CASE], "región": [OFFICE, REGION]})
    # The route the refined context must offer (orientation follows candidate priority).
    expected = implementation.prepare_multibase_context(explorer, hits(explorer, SIA + "vinculo_persona",
                                                                       OFFICE, REGION, CASE))
    route = next(p["nodes"] for p in expected["paths"] if set(p["nodes"]) == {CASE, ESTABLISHMENT, OFFICE})
    agent, calls = mocked_agent(monkeypatch, explorer, [
        make_reply("select_context", {"status": "refine", "refinement_queries": ["región"],
                                      "keep_tables": [SIA + "vinculo_persona"]}, "r"),
        make_reply("select_context", {"status": "ready", "tables": [CASE, REGION], "reasoning": "x",
                                      "path_ids": [_stable_id("path_", route)]}, "f"),
    ])
    result = agent.retrieve("q")
    assert result["trace"][-1]["input"]["candidates"][-1] == CASE, "omitted anchor kept as previous candidate"
    assert route in [p["nodes"] for p in result["trace"][-1]["result"]["paths"]]
    assert result["status"] == "ready", result["message"]
    assert set(result["tables"]) == {CASE, REGION, OFFICE, ESTABLISHMENT}
    edges = {(r["from_table"], r["to_table"]) for r in result["relationships"]}
    assert {(CASE, ESTABLISHMENT), (ESTABLISHMENT, OFFICE), (OFFICE, REGION)} <= edges
