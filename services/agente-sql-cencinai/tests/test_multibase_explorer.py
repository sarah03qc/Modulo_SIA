"""Step 4 regressions: verified artifact loading, graph tools and controlled agent turns.

Only the query embedding/model and LLM are substituted; source graph and persisted
embedding index used by these tests are the real local development artifacts.
"""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import pickle
import shutil
from types import SimpleNamespace

import networkx as nx
import numpy as np
import pytest


ROOT = Path(__file__).resolve().parents[1]
# Paso 7.2.1: the frozen 4.4 explorer / local retriever are tested on the graph they were evaluated
# with (archived before the territorial relations were enabled); the current graph is covered by
# the architecture-A tests.
MB = ROOT / "artifacts" / "multibase" / "history" / "pre-7.2.1"
SIA, SID = "SIA_CENCINAI.dbo.", "SIDINACC_LOCAL.dbo."
CASE, PERSON, LINK = SIA + "caso_ai", SID + "CAF_PERSONA", SIA + "vinculo_persona"
FILES = ("catalog_pending.json", "semantic_relationships.json", "graph.pkl",
         "graph.json", "embedding_index.pkl", "development_manifest.json")


class FixedQueryModel:
    """A deterministic query vector; never rebuilds the persisted index."""

    def __init__(self, vector):
        self.vector = vector
        self.calls = []

    def encode(self, texts, normalize_embeddings=True):
        self.calls.append((texts, normalize_embeddings))
        return np.repeat(np.asarray(self.vector)[None, :], len(texts), axis=0)


@pytest.fixture(scope="module")
def local_index():
    with (MB / "embedding_index.pkl").open("rb") as handle:
        return pickle.load(handle)


@pytest.fixture
def explorer(local_index, copied_artifacts):      # Paso 7.2.1: archived pre-7.2.1 artifacts
    from src.explorador import Explorer

    vector = local_index["table_embeddings"][local_index["table_names"].index(CASE)]
    return Explorer(multibase=True, model=FixedQueryModel(vector))


@pytest.fixture
def vector_explorer(local_index, copied_artifacts):
    """The original vector combination, kept as a configurable alternative."""
    from src.explorador import Explorer

    vector = local_index["table_embeddings"][local_index["table_names"].index(CASE)]
    return Explorer(multibase=True, model=FixedQueryModel(vector), retrieval_strategy="vector")


@pytest.fixture
def copied_artifacts(tmp_path, monkeypatch):
    import src.explorador as implementation

    for filename in FILES:
        shutil.copyfile(MB / filename, tmp_path / filename)
    monkeypatch.setattr(implementation, "resolve_multibase_artifact_path",
                        lambda filename: tmp_path / filename)
    return tmp_path


def fake_query_model(local_index):
    return FixedQueryModel(local_index["table_embeddings"][0])


def test_multibase_loader_uses_real_persisted_artifacts_without_reindexing(explorer, local_index):
    assert explorer.multibase is True
    assert isinstance(explorer.graph, nx.DiGraph)
    assert len(explorer.graph) == 55
    assert CASE in explorer.graph and PERSON in explorer.graph
    assert SIA + "schema_migracion" not in explorer.graph
    assert explorer.model.calls == []
    assert explorer.table_names == local_index["table_names"]
    assert explorer.col_to_table == local_index["col_to_table"]
    assert explorer.example_to_table == local_index["example_to_table"]
    for key in ("table_embeddings", "col_embeddings", "example_embeddings"):
        assert np.array_equal(getattr(explorer, key), local_index[key])


def test_global_scoring_uses_stored_vectors_from_both_databases(explorer):
    scores = explorer._combined_scores("Pregunta sintética")
    assert set(scores) == set(explorer.graph)
    assert {table.split(".")[0] for table in scores} == {"SIA_CENCINAI", "SIDINACC_LOCAL"}
    assert max(scores, key=scores.get) == CASE
    assert np.isclose(scores[CASE], 1.0)
    assert explorer.model.calls == [(["Pregunta sintética"], True)]


@pytest.mark.parametrize("filename", FILES[:-1])
def test_loader_rejects_modified_artifact_before_deserialization(copied_artifacts, filename,
                                                               local_index, monkeypatch):
    from src.explorador import Explorer

    target = copied_artifacts / filename
    target.write_bytes(target.read_bytes() + b"tampered")
    model = fake_query_model(local_index)

    def forbidden(*args, **kwargs):
        pytest.fail("Pickle must not be loaded until all hashes have been checked")

    monkeypatch.setattr(pickle, "loads", forbidden)
    monkeypatch.setattr(pickle, "load", forbidden)
    with pytest.raises(ValueError):
        Explorer(multibase=True, model=model)
    assert model.calls == []


def test_loader_rejects_missing_artifact_without_fallback(copied_artifacts, local_index):
    from src.explorador import Explorer

    (copied_artifacts / "embedding_index.pkl").unlink()
    model = fake_query_model(local_index)
    with pytest.raises(FileNotFoundError):
        Explorer(multibase=True, model=model)
    assert model.calls == []


@pytest.mark.parametrize("field,value", [
    ("status", "active"), ("institutional_approval", True), ("dimension", 2),
])
def test_loader_rejects_incompatible_manifest(copied_artifacts, local_index, field, value):
    from src.explorador import Explorer

    path = copied_artifacts / "development_manifest.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    manifest[field] = value
    path.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(ValueError):
        Explorer(multibase=True, model=fake_query_model(local_index))


def test_loader_does_not_allow_unverified_graph_injection(local_index):
    from src.explorador import Explorer

    with pytest.raises(ValueError):
        Explorer(nx.DiGraph(), multibase=True, model=fake_query_model(local_index))


def test_loader_rejects_inconsistent_manifest_counts(copied_artifacts, local_index):
    from src.explorador import Explorer

    manifest_path = copied_artifacts / "development_manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["counts"]["nodes"] = 56
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(ValueError):
        Explorer(multibase=True, model=fake_query_model(local_index))


def test_loader_rejects_graph_json_mismatch_even_with_updated_hash(copied_artifacts, local_index):
    from src.explorador import Explorer

    path = copied_artifacts / "graph.json"
    graph_json = json.loads(path.read_text(encoding="utf-8"))
    graph_json["nodes"][0]["description"] = "modified without matching the graph"
    payload = json.dumps(graph_json).encode("utf-8")
    path.write_bytes(payload)
    manifest_path = copied_artifacts / "development_manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["artifacts"][path.name] = hashlib.sha256(payload).hexdigest()
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(ValueError):
        Explorer(multibase=True, model=fake_query_model(local_index))


@pytest.mark.parametrize("fault", ["bad_owner", "bad_dimension", "nonfinite", "unnormalized"])
def test_loader_rejects_structurally_invalid_index_even_with_updated_hash(
        copied_artifacts, local_index, fault):
    from src.explorador import Explorer

    path = copied_artifacts / "embedding_index.pkl"
    index = deepcopy(local_index)
    if fault == "bad_owner":
        index["col_to_table"][0] = "SIDINACC_LOCAL.dbo.NoExiste"
    elif fault == "bad_dimension":
        index["col_embeddings"] = index["col_embeddings"][:, :383]
    elif fault == "nonfinite":
        index["col_embeddings"][0, 0] = np.nan
    else:
        index["col_embeddings"][0] *= 3
    payload = pickle.dumps(index)
    path.write_bytes(payload)
    manifest_path = copied_artifacts / "development_manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["artifacts"][path.name] = hashlib.sha256(payload).hexdigest()
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(ValueError):
        Explorer(multibase=True, model=fake_query_model(local_index))


def test_global_search_and_explicit_filters_are_qualified(vector_explorer):
    from src.services.explorer_tools import search_tables

    explorer = vector_explorer
    hits = search_tables(explorer, "Consulta sintética")
    assert hits[0]["table"] == CASE
    assert len(hits) == 6
    for hit in hits:
        assert hit["database"] == hit["table"].split(".")[0]
        assert hit["table"] in explorer.graph
        assert hit["columns"] and "description" in hit["columns"][0]
    for db in ("SIA_CENCINAI", "SIDINACC_LOCAL"):
        hits = search_tables(explorer, "Consulta sintética", top_n=3, database=db)
        assert len(hits) == 3
        assert all(h["database"] == db and h["table"].startswith(db + ".") for h in hits)
    with pytest.raises(ValueError):
        search_tables(explorer, "Consulta sintética", database="inventada")


def test_neighbors_preserve_join_conditions_composites_and_evidence(explorer):
    from src.services.explorer_tools import table_neighbors

    result = table_neighbors(explorer, CASE)
    assert PERSON in result["neighbors"]
    assert SID + "RCS_ESTABLECIMIENTO" in result["neighbors"]
    assert result["truncated"] is False
    verified = next(r for r in result["relationships"] if
                    r["from_table"] == CASE and r["to_table"] == PERSON)
    assert verified["kind"] == "verified_logical"
    assert verified["is_declared_fk"] is False
    assert verified["collation"]["name"] == "Latin1_General_100_CI_AS"
    assert "PER_idPersona COLLATE Latin1_General_100_CI_AS" in verified["join_condition"]
    assert verified["evidence"] and "additional_join_conditions" in verified
    assert any(len(r["column_pairs"]) > 1 and r["is_declared_fk"] for r in result["relationships"])
    assert all(r.get("status") != "pending_review" for r in result["relationships"])
    assert all(r["from_table"] in explorer.graph and r["to_table"] in explorer.graph
               for r in result["relationships"])
    assert table_neighbors(explorer, "dbo.caso_ai")["error"]
    assert table_neighbors(explorer, SIA + "schema_migracion")["error"]


def test_bidirectional_path_navigation_does_not_invent_reverse_join(explorer):
    from src.services.explorer_tools import find_join_path

    for source, target in [(CASE, PERSON), (PERSON, CASE)]:
        paths = find_join_path(explorer, source, target)["paths"]
        direct = paths[0]
        assert direct["nodes"] == [source, target]
        assert direct["segments"][0]["from_node"] == source
        assert direct["segments"][0]["to_node"] == target
        relation = direct["segments"][0]["relationships"][0]
        assert relation["from_table"] == CASE
        assert relation["to_table"] == PERSON
        assert relation["collation"]["side"] == "to"
    assert find_join_path(explorer, CASE, "dbo.persona")["paths"] == []
    assert find_join_path(explorer, PERSON, PERSON)["paths"] == []


def test_join_path_reports_real_intermediates_and_pending_links_never_used(explorer):
    from src.services.explorer_tools import find_join_path

    result = find_join_path(explorer, CASE, SID + "CAF_CAT_REGION")
    assert len(result["paths"]) <= 3 and result["paths"]
    for path in result["paths"]:
        assert path["nodes"][0] == CASE and path["nodes"][-1] == SID + "CAF_CAT_REGION"
        assert 3 <= len(path["nodes"]) <= 6
        assert len(path["segments"]) == len(path["nodes"]) - 1
        for s in path["segments"]:
            assert s["relationships"]
            assert all(r.get("enabled", True) and r.get("status") != "pending_review"
                       for r in s["relationships"])
    assert result["warning"]


@pytest.mark.parametrize("tables,sources", [
    ([CASE], ["SIA_CENCINAI"]),
    ([PERSON], ["SIDINACC_LOCAL"]),
    ([CASE, PERSON], ["SIA_CENCINAI", "SIDINACC_LOCAL"]),
    ([CASE, CASE, PERSON], ["SIA_CENCINAI", "SIDINACC_LOCAL"]),
])
def test_finalize_returns_qualified_minimal_context_and_source_list(explorer, tables, sources):
    from src.services.explorer_tools import finalize_multibase

    response = finalize_multibase(explorer, {"tables": tables, "reasoning": "prueba"}, [])
    assert response["status"] == "ready"
    assert response["sources"] == sources
    assert response["tables"] == list(dict.fromkeys(tables))
    assert set(response["schema_context"]) == set(tables)
    assert response["warnings"]
    assert response["join_paths"] == []
    for table, schema in response["schema_context"].items():
        assert schema["columns"] == explorer.graph.nodes[table]["columns"]
        assert schema["database"] == table.split(".")[0]
    if len(sources) == 2:
        assert any(rel["kind"] == "verified_logical" and rel["collation"] for rel in response["relationships"])


@pytest.mark.parametrize("tables,paths", [
    (["dbo.caso_ai"], []),
    ([SIA + "schema_migracion"], []),
    ([SIA + "NoExiste"], []),
    ([], []),
    ([CASE, SID + "CAF_CAT_REGION"], []),
    ([CASE, SID + "CAF_CAT_REGION"], [[CASE, SID + "CAF_CAT_REGION"]]),
    ([CASE], "path"),
])
def test_finalize_fails_closed_for_unknown_entities_or_unproven_paths(explorer, tables, paths):
    from src.services.explorer_tools import finalize_multibase

    result = finalize_multibase(explorer, {
        "tables": tables, "reasoning": "prueba", "join_paths": paths,
    }, [])
    assert result["status"] == "failed"
    assert result["message"]
    assert not result["tables"] and not result["sources"] and not result["schema_context"]


def test_finalize_includes_intermediates_only_from_recovered_path(explorer):
    from src.services.explorer_tools import finalize_multibase, find_join_path

    region = SID + "CAF_CAT_REGION"
    recovered = find_join_path(explorer, CASE, region)
    path = recovered["paths"][0]
    result = finalize_multibase(explorer, {
        "tables": [CASE, region], "reasoning": "prueba",
        "join_paths": [path["nodes"]],
    }, [{"tool": "find_join_path", "result": recovered}])
    assert result["status"] == "ready"
    assert set(result["tables"]) == set(path["nodes"])
    assert result["join_paths"] == [path]
    assert set(result["schema_context"]) == set(path["nodes"])


def test_finalize_accepts_nullable_optional_join_paths_from_tool_schema(explorer):
    from src.services.explorer_tools import finalize_multibase

    result = finalize_multibase(explorer, {"tables": [CASE], "reasoning": "prueba",
                                           "join_paths": None}, [])
    assert result["status"] == "ready"
    assert result["join_paths"] == []


@pytest.mark.parametrize("status", ["clarification", "unsupported", "failed"])
def test_finalize_nonready_statuses_require_explanation_and_no_schema(explorer, status):
    from src.services.explorer_tools import finalize_multibase

    result = finalize_multibase(explorer, {"tables": [], "status": status,
                                "message": "Solicitud requiere revisión"}, [])
    assert result["status"] == status
    assert result["message"]
    assert not result["tables"] and not result["sources"] and not result["schema_context"]
    bad_result = finalize_multibase(explorer, {"tables": [CASE], "status": status,
                                "message": "Solicitud requiere revisión"}, [])
    assert bad_result["status"] == "failed"
    assert not bad_result["tables"] and not bad_result["schema_context"]


def test_finalize_excessive_entities_fails_without_partial_selection(explorer):
    from src.services.explorer_tools import finalize_multibase

    result = finalize_multibase(explorer, {"tables": list(explorer.graph.nodes)[:9],
                                           "reasoning": "prueba"}, [])
    assert result["status"] == "failed"
    assert "eight-entity" in result["message"]
    assert not result["tables"] and not result["schema_context"]


def test_finalize_excessive_context_fails_without_truncating_metadata(explorer):
    from src.services.explorer_tools import finalize_multibase

    explorer.graph.nodes[CASE]["description"] = "synthetic " * 4000
    result = finalize_multibase(explorer, {"tables": [CASE], "reasoning": "prueba"}, [])
    assert result["status"] == "failed"
    assert "32000" in result["message"]
    assert not result["tables"] and not result["schema_context"]


def fake_agent(monkeypatch, explorer, replies, max_iterations=8):
    """Controlled model responses for orchestration tests, not semantic evaluation."""
    from src import agent_explorador_langchain as implementation

    class Model:
        def bind_tools(self, tools, **kwargs):
            return self

    calls = []
    queue = iter(replies)

    def invoke(model, messages):
        calls.append(list(messages))
        reply = next(queue)
        if isinstance(reply, Exception):
            raise reply
        return reply

    monkeypatch.setattr(implementation, "build_llm", lambda *a, **kw: Model())
    monkeypatch.setattr(implementation, "invoke_with_backoff", invoke)
    agent = implementation.AgentExplorerLC(explorer, max_iterations=max_iterations)
    agent.tpm_limit = 0  # mocked LLM: no provider TPM quota
    return agent, calls


def tool_reply(name, args, call_id="call"):
    from langchain_core.messages import AIMessage

    return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": call_id}],
                     usage_metadata={"input_tokens": 2, "output_tokens": 1, "total_tokens": 3})


@pytest.mark.parametrize("selected", [[CASE], [PERSON], [CASE, PERSON]])
def test_agent_always_starts_with_global_search_then_delivers_only_selected_sources(
        monkeypatch, explorer, selected):
    agent, calls = fake_agent(monkeypatch, explorer, [
        tool_reply("select_context", {"status": "ready", "tables": selected, "reasoning": "prueba"}),
    ])
    assert set(agent.tools_by_name) == {"select_context"}
    result = agent.retrieve("Consulta sintética")
    assert result["status"] == "ready"
    assert result["tables"] == selected
    assert result["sources"] == sorted({x.split(".")[0] for x in selected})
    assert result["trace"][0]["tool"] == "search_tables"
    assert result["trace"][0]["input"] == {"query": "Consulta sintética"}
    assert result["trace"][1]["tool"] == "prepare_context"
    assert len(calls) == 1
    assert result["tool_calls"] == result["llm_calls"] == 1
    assert result["usage"] == {"input_tokens": 2, "output_tokens": 1}
    assert "Contexto candidato recuperado localmente" in calls[0][-1].content


def test_agent_selects_only_recovered_path_and_preserves_intermediate_context(monkeypatch, explorer):
    from src import agent_explorador_langchain as implementation
    from src.services.explorer_tools import _multibase_hit, _stable_id

    region = SID + "CAF_CAT_REGION"
    monkeypatch.setattr(implementation, "search_tables_impl",
                        lambda ex, q, *a: [_multibase_hit(ex, CASE, 0.9), _multibase_hit(ex, region, 0.8)])
    prepared = implementation.prepare_multibase_context(
        explorer, [_multibase_hit(explorer, CASE, 0.9), _multibase_hit(explorer, region, 0.8)])
    path = prepared["paths"][0]["nodes"]
    agent, calls = fake_agent(monkeypatch, explorer, [
        tool_reply("select_context", {"status": "ready", "tables": [CASE, region], "reasoning": "prueba",
                                      "path_ids": [_stable_id("path_", path)]}, "final"),
    ])
    result = agent.retrieve("Consulta sintética combinada")
    assert result["status"] == "ready"
    assert set(result["tables"]) == set(path)
    assert result["join_paths"][0]["nodes"] == path
    assert [x["tool"] for x in result["trace"]] == ["search_tables", "prepare_context"]
    assert result["tool_calls"] == 1
    assert len(calls) == 1


@pytest.mark.parametrize("payload", [
    {"tables": ["dbo.caso_ai"], "reasoning": "no calificado"},
    {"tables": [SIA + "schema_migracion"], "reasoning": "excluido"},
    {"tables": [CASE, SID + "CAF_CAT_REGION"], "reasoning": "sin ruta"},
])
def test_agent_finalization_rejects_invalid_model_selected_entities(monkeypatch, explorer, payload):
    agent, _ = fake_agent(monkeypatch, explorer, [tool_reply("select_context", {"status": "ready", **payload})])
    result = agent.retrieve("Consulta sintética")
    assert result["status"] == "failed"
    assert not result["tables"] and not result["sources"]
    assert result["message"]


def test_agent_salvaged_provider_payload_uses_same_validation_gate(monkeypatch, explorer):
    from src import agent_explorador_langchain as implementation

    error = RuntimeError("invalid provider tool payload")
    error.status_code = 400
    monkeypatch.setattr(implementation, "_try_salvage_from_error",
                        lambda exc: {"tables": [SIA + "NoExiste"], "reasoning": "prueba"})
    agent, _ = fake_agent(monkeypatch, explorer, [error])
    result = agent.retrieve("Consulta sintética")
    assert result["status"] == "failed"
    assert result["tables"] == []
    assert result["trace"][0]["tool"] == "search_tables"


def test_agent_does_not_mask_provider_transport_failure(monkeypatch, explorer):
    error = RuntimeError("provider unavailable")
    error.status_code = 503
    agent, _ = fake_agent(monkeypatch, explorer, [error])
    with pytest.raises(RuntimeError, match="provider unavailable"):
        agent.retrieve("Consulta sintética")


def test_agent_empty_or_nonfinal_turns_fail_after_iteration_budget(monkeypatch, explorer):
    from langchain_core.messages import AIMessage

    agent, calls = fake_agent(monkeypatch, explorer, [AIMessage(content="texto sin herramienta"),
                                                      AIMessage(content="otra vez texto")])
    result = agent.retrieve("Consulta sintética")
    assert len(calls) == agent.max_llm_calls == 2
    assert result["status"] == "failed"
    assert result["message"]
    assert not result["tables"] and not result["schema_context"]


def test_agent_clarification_does_not_generate_schema_context(monkeypatch, explorer):
    agent, _ = fake_agent(monkeypatch, explorer, [
        tool_reply("select_context", {"tables": [], "reasoning": "Ambigüedad",
                                      "status": "clarification", "message": "¿Periodo?"}),
    ])
    result = agent.retrieve("Consulta sintética ambigua")
    assert result["status"] == "clarification"
    assert result["message"] == "¿Periodo?"
    assert not result["schema_context"] and not result["tables"]


def test_legacy_agent_keeps_original_tool_contract(monkeypatch):
    graph = nx.DiGraph()
    graph.add_node("dbo.Persona", description="prueba", columns=[])
    explorer = SimpleNamespace(graph=graph, _combined_scores=lambda question: {"dbo.Persona": 1.0})
    agent, _ = fake_agent(monkeypatch, explorer, [
        tool_reply("search_tables", {"query": "Prueba"}, "search"),
        tool_reply("deliver_final_tables", {"tables": ["dbo.Persona"], "reasoning": "prueba"}, "final"),
    ])
    assert set(agent.tools_by_name) == {"search_tables", "table_neighbors", "deliver_final_tables"}
    result = agent.retrieve("Prueba")
    assert set(result) == {"tables", "reasoning", "tool_calls", "usage", "trace"}
    assert result["tables"] == ["dbo.Persona"]
