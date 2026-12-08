"""Paso 4.4: lexical retrieval integration, deterministic paths and structured columns.

Real graph and persisted index; LLM responses are controlled; no provider calls.
"""
import json
import os
import pickle
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
# Paso 7.2.1: the frozen 4.4 explorer / local retriever are tested on the graph they were evaluated
# with (archived before the territorial relations were enabled); the current graph is covered by
# the architecture-A tests.
MB = ROOT / "artifacts" / "multibase" / "history" / "pre-7.2.1"
SIA, SID = "SIA_CENCINAI.dbo.", "SIDINACC_LOCAL.dbo."
CASE, PERSON, SEX = SIA + "caso_ai", SID + "CAF_PERSONA", SID + "CAF_CAT_SEXO"
REGION, OFFICE, ESTABLISHMENT = SID + "CAF_CAT_REGION", SID + "CAF_CAT_OFICINA_LOCAL", SID + "RCS_ESTABLECIMIENTO"
EVALUATION = SID + "CAF_EVALUACION_MENOR"


class FixedQueryModel:
    def __init__(self, vector):
        self.vector, self.calls = vector, []

    def encode(self, texts, normalize_embeddings=True):
        self.calls.append(list(texts))
        return np.repeat(np.asarray(self.vector)[None, :], len(texts), axis=0)

    def get_sentence_embedding_dimension(self):
        return 384


@pytest.fixture(scope="module")
def local_index():
    with (MB / "embedding_index.pkl").open("rb") as handle:
        return pickle.load(handle)


@pytest.fixture(scope="module")
def graph():
    with (MB / "graph.pkl").open("rb") as handle:
        return pickle.load(handle)


def make_explorer(local_index, **kwargs):
    from src.explorador import Explorer

    vector = local_index["table_embeddings"][local_index["table_names"].index(CASE)]
    return Explorer(multibase=True, model=FixedQueryModel(vector), **kwargs)


def hits(graph_explorer, *tables, evidence=None):
    from src.services.explorer_tools import _multibase_hit

    out = [_multibase_hit(graph_explorer, t, 1.0 - i / 10) for i, t in enumerate(tables)]
    if evidence is not None:
        for hit in out:
            hit["evidence_columns"] = evidence.get(hit["table"], [])
    return out


def reply(args, call_id="final"):
    from langchain_core.messages import AIMessage

    return AIMessage(content="", tool_calls=[{"name": "select_context", "args": args, "id": call_id}],
                     usage_metadata={"input_tokens": 50, "output_tokens": 5, "total_tokens": 55})


def mocked_agent(monkeypatch, explorer, replies, search_tables=None):
    from src import agent_explorador_langchain as implementation

    class Model:
        def bind_tools(self, tools, **kwargs):
            return self

    queue, calls = iter(replies), []

    def invoke(model, messages):
        calls.append(messages)
        return next(queue)

    monkeypatch.setattr(implementation, "build_llm", lambda *a, **k: Model())
    monkeypatch.setattr(implementation, "invoke_with_backoff", invoke)
    if search_tables is not None:
        monkeypatch.setattr(implementation, "search_tables_impl", lambda ex, q, *a, **k: search_tables)
    agent = implementation.AgentExplorerLC(explorer)
    agent.tpm_limit = 0
    return agent, calls


@pytest.fixture
def graph_explorer(graph):
    return SimpleNamespace(multibase=True, graph=graph, _combined_scores=lambda q: {t: 0.0 for t in graph})


# ---- retrieval strategy -----------------------------------------------------------
def test_lexical_is_the_default_and_vector_stays_configurable(local_index, monkeypatch):
    monkeypatch.delenv("EXPLORER_RETRIEVAL_STRATEGY", raising=False)
    assert make_explorer(local_index).retrieval_strategy == "lexical"
    monkeypatch.setenv("EXPLORER_RETRIEVAL_STRATEGY", "vector")
    assert make_explorer(local_index).retrieval_strategy == "vector"
    assert make_explorer(local_index, retrieval_strategy="lexical").retrieval_strategy == "lexical"
    with pytest.raises(ValueError):
        make_explorer(local_index, retrieval_strategy="hybrid")


def test_lexical_indices_are_built_once_at_initialization(local_index, monkeypatch):
    from src.services import lexical_retrieval
    from src.services.explorer_tools import search_tables

    built = []
    original = lexical_retrieval.LexicalIndex.__init__

    def counting(self, graph):
        built.append(1)
        original(self, graph)

    monkeypatch.setattr(lexical_retrieval.LexicalIndex, "__init__", counting)
    explorer = make_explorer(local_index, retrieval_strategy="lexical")
    index = explorer.lexical_index
    for question in ("casos por estado", "nombre de la región", "servicios por mes"):
        search_tables(explorer, question)
    assert built == [1] and explorer.lexical_index is index


def test_lexical_search_uses_bm25_and_attaches_column_evidence(local_index):
    from src.services.explorer_tools import search_tables

    explorer = make_explorer(local_index, retrieval_strategy="lexical")
    found = search_tables(explorer, "¿Cuántos casos hay por nombre de región institucional?")
    by_table = {h["table"]: h for h in found}
    assert REGION in by_table
    assert "REG_nombre" in by_table[REGION]["evidence_columns"]
    assert all("evidence_columns" in h for h in found)
    assert explorer.model.calls == [], "lexical mode does not encode the question"
    assert [h["table"] for h in found] == explorer.lexical_index.rank_tables(
        "¿Cuántos casos hay por nombre de región institucional?")[:6]


def test_vector_alternative_keeps_the_original_combination(local_index):
    from src.services.explorer_tools import search_tables

    explorer = make_explorer(local_index, retrieval_strategy="vector")
    found = [h["table"] for h in search_tables(explorer, "Consulta sintética")]
    scores = explorer._combined_scores("Consulta sintética")
    assert found == sorted(scores, key=lambda t: (-scores[t], t))[:6]
    assert found[0] == CASE


def test_historical_sidinacc_mode_is_untouched():
    import networkx as nx
    from src.services.explorer_tools import search_tables

    graph = nx.DiGraph()
    graph.add_node("dbo.Persona", description="x", columns=[{"name": "id"}])
    legacy = SimpleNamespace(graph=graph, _combined_scores=lambda q: {"dbo.Persona": 0.7},
                             retrieval_scores=lambda q: pytest.fail("multibase-only scorer used"))
    result = search_tables(legacy, "persona")
    assert result == [{"table": "dbo.Persona", "score": 0.7, "description": "x",
                       "columns": [{"name": "id", "type": None, "is_pk": False}]}]


# ---- deterministic, focused path preparation --------------------------------------
PROBE = r"""
import json, pickle, sys
from types import SimpleNamespace
sys.path.insert(0, ".")
from src.services.explorer_tools import find_join_path, prepare_multibase_context, _multibase_hit
g = pickle.load(open("artifacts/multibase/history/pre-7.2.1/graph.pkl", "rb"))
ex = SimpleNamespace(graph=g, multibase=True)
S, D = "SIA_CENCINAI.dbo.", "SIDINACC_LOCAL.dbo."
pairs = [(S + "caso_ai", D + "CAF_MENOR"), (S + "caso_ai", D + "CAF_CAT_REGION"),
         (S + "ate_individual", D + "CAF_SERVICIO"), (D + "CAF_FAMILIA", S + "ses_valoracion")]
out = {"paths": [[p["nodes"] for p in find_join_path(ex, a, b)["paths"]] for a, b in pairs]}
for tables in ([S + "ref_referencia", D + "CAF_EVALUACION_MENOR", S + "caso_plan_disciplina",
                S + "inf_informe", S + "doc_coordinacion", S + "caso_plan_estrategia"],
               [S + "caso_ai", D + "CAF_MENOR", S + "vinculo_persona", D + "CAF_SERVICIO_CLIENTE",
                S + "ses_valoracion", D + "RCS_PERIODO"]):
    hits = [_multibase_hit(ex, t, 0.0) for t in tables]
    ctx = prepare_multibase_context(ex, hits)
    out.setdefault("prepared", []).append([ctx["intermediates"], [p["nodes"] for p in ctx["paths"]]])
print(json.dumps(out))
"""


def test_path_preparation_is_independent_of_pythonhashseed():
    outputs = set()
    for seed in ("0", "1", "2", "3", "17"):
        env = {**os.environ, "PYTHONHASHSEED": seed, "PYTHONDONTWRITEBYTECODE": "1"}
        completed = subprocess.run([sys.executable, "-c", PROBE], cwd=ROOT, env=env,
                                   capture_output=True, text=True, timeout=120)
        assert completed.returncode == 0, completed.stderr
        outputs.add(completed.stdout.strip())
    assert len(outputs) == 1, "equal-length paths must be ordered the same way for every seed"
    assert json.loads(outputs.pop())["paths"][1], "the establishment route to the region exists"


def test_column_evidence_is_reported_but_never_removes_paths_or_intermediates(graph_explorer):
    """Paso 4.4: focus-based filtering lost necessary intermediates, so it is informational."""
    from src.services.explorer_tools import prepare_multibase_context

    tables = (SID + "CAF_MENOR", CASE, SIA + "ses_valoracion", REGION, SIA + "doc_coordinacion",
              SIA + "caso_plan_estrategia")
    evidence = {CASE: ["establecimiento_id"], REGION: ["REG_nombre"]}
    focused = prepare_multibase_context(graph_explorer, hits(graph_explorer, *tables, evidence=evidence))
    legacy = prepare_multibase_context(graph_explorer, hits(graph_explorer, *tables))
    assert focused["focus"] == [SID + "CAF_MENOR", CASE, REGION], "evidence plus the two best candidates"
    assert [p["nodes"] for p in focused["paths"]] == [p["nodes"] for p in legacy["paths"]]
    assert focused["intermediates"] == legacy["intermediates"]
    assert focused["relationships"] == legacy["relationships"], "direct alternatives are never removed"
    assert any(p["nodes"] in ([CASE, ESTABLISHMENT, OFFICE, REGION], [REGION, OFFICE, ESTABLISHMENT, CASE])
               for p in focused["paths"])


def test_preparation_without_evidence_keeps_previous_behaviour(graph_explorer):
    from src.services.explorer_tools import prepare_multibase_context

    context = prepare_multibase_context(graph_explorer, hits(graph_explorer, CASE, REGION))
    assert context["focus"] == [CASE, REGION]
    assert context["paths"][0]["nodes"] == [CASE, ESTABLISHMENT, OFFICE, REGION]


# ---- structured columns -----------------------------------------------------------
def test_column_uses_are_validated_against_catalog_offered_entities_and_roles(graph):
    from src.services.explorer_tools import validate_column_uses

    valid, invalid = validate_column_uses(graph, [
        {"table": CASE, "column": "estado", "role": "filter_group"},
        {"table": CASE, "column": "no_existe", "role": "requested"},
        {"table": SEX, "column": "SNB_descripcion", "role": "requested"},
        {"table": CASE, "column": "caso_id", "role": "join"},
        "texto",
    ], allowed_tables={CASE, PERSON})
    assert valid == [{"table": CASE, "column": "estado", "role": "filter_group"}]
    assert [i["reason"] for i in invalid] == ["column not in catalog", "entity not retrieved",
                                             "unknown role", "not an object"]


def test_entity_without_columns_that_does_not_connect_is_excluded_and_join_keys_are_added(
        monkeypatch, graph_explorer):
    from src.services.explorer_tools import _edge_relations, _relation_id

    to_person = next(r for r in _edge_relations(graph_explorer.graph, CASE, PERSON) if r["from_table"] == CASE)
    to_sex = _edge_relations(graph_explorer.graph, PERSON, SEX)[0]
    agent, calls = mocked_agent(monkeypatch, graph_explorer, [reply({
        "status": "ready", "tables": [CASE, PERSON, SEX], "reasoning": "x",
        "relation_ids": [_relation_id(to_person), _relation_id(to_sex)],
        "columns_used": [{"table": CASE, "column": "caso_id", "role": "count_unit"},
                         {"table": PERSON, "column": "CAT_idSexo", "role": "requested"}]})],
        search_tables=hits(graph_explorer, CASE, PERSON, SEX))
    result = agent.retrieve("q")
    assert len(calls) == 1
    assert result["status"] == "ready" and result["tables"] == [CASE, PERSON]
    assert result["column_selection"]["dropped_entities"] == [SEX]
    columns = {t: {u["column"]: u["roles"] for u in uses} for t, uses in result["columns_used"].items()}
    assert columns[CASE] == {"caso_id": ["count_unit"], "per_id_persona": ["join_key"]}
    assert columns[PERSON] == {"CAT_idSexo": ["requested"], "PER_idPersona": ["join_key"]}
    assert result["relationships"][0]["collation"]["name"] == "Latin1_General_100_CI_AS"


def test_filter_only_entities_and_connecting_intermediates_are_kept(monkeypatch, graph_explorer):
    from src.services.explorer_tools import _stable_id, prepare_multibase_context

    candidate_hits = hits(graph_explorer, CASE, EVALUATION)
    route = prepare_multibase_context(graph_explorer, candidate_hits)["paths"][0]["nodes"]
    assert route == [CASE, PERSON, EVALUATION]
    agent, _ = mocked_agent(monkeypatch, graph_explorer, [reply({
        "status": "ready", "tables": [CASE, EVALUATION], "reasoning": "x", "path_ids": [_stable_id("path_", route)],
        "columns_used": [{"table": CASE, "column": "estado", "role": "filter_group"},
                         {"table": EVALUATION, "column": "PER_idPersona", "role": "count_unit"}]})],
        search_tables=candidate_hits)
    result = agent.retrieve("q")
    assert result["status"] == "ready", result["message"]
    assert set(result["tables"]) == {CASE, EVALUATION, PERSON}, "filter entity and intermediate both kept"
    assert result["columns_used"][CASE][0] == {"column": "estado", "roles": ["filter_group"]}
    assert {u["column"] for u in result["columns_used"][PERSON]} == {"PER_idPersona"}, "intermediate: join keys only"


def test_invalid_columns_are_reported_and_fall_back_to_declared_tables(monkeypatch, graph_explorer):
    agent, _ = mocked_agent(monkeypatch, graph_explorer, [reply({
        "status": "ready", "tables": [CASE], "reasoning": "x",
        "columns_used": [{"table": CASE, "column": "inventada", "role": "requested"},
                         {"table": REGION, "column": "REG_nombre", "role": "requested"}]})],
        search_tables=hits(graph_explorer, CASE, PERSON))
    result = agent.retrieve("q")
    assert result["status"] == "ready" and result["tables"] == [CASE]
    assert len(result["column_selection"]["invalid"]) == 2
    assert result["columns_used"] == {}


def test_column_of_an_offered_but_undeclared_entity_adds_that_entity(monkeypatch, graph_explorer):
    from src.services.explorer_tools import _edge_relations, _relation_id

    relation = next(r for r in _edge_relations(graph_explorer.graph, CASE, ESTABLISHMENT) if r["from_table"] == CASE)
    agent, _ = mocked_agent(monkeypatch, graph_explorer, [reply({
        "status": "ready", "tables": [CASE], "reasoning": "x", "relation_ids": [_relation_id(relation)],
        "columns_used": [{"table": CASE, "column": "caso_id", "role": "count_unit"},
                         {"table": ESTABLISHMENT, "column": "EST_descripcion", "role": "filter_group"}]})],
        search_tables=hits(graph_explorer, CASE, ESTABLISHMENT))
    result = agent.retrieve("q")
    assert result["tables"] == [CASE, ESTABLISHMENT]
    assert result["sources"] == ["SIA_CENCINAI", "SIDINACC_LOCAL"]


def test_selection_schema_declares_columns_used_with_three_roles():
    from langchain_core.utils.function_calling import convert_to_openai_tool
    from src.agent_explorador_langchain import MULTIBASE_PROMPT, build_tools

    schema = convert_to_openai_tool(build_tools(SimpleNamespace(multibase=True))[0])["function"]["parameters"]
    assert schema["required"] == ["status"]
    text = json.dumps(schema)
    for role in ("requested", "filter_group", "count_unit"):
        assert role in text
    prompt = " ".join(MULTIBASE_PROMPT.split())
    assert "No incluyas claves de JOIN" in prompt and "other_columns" in prompt


def test_compact_context_lists_every_catalog_column_once(graph_explorer):
    from src.services.explorer_tools import compact_selection_context, prepare_multibase_context

    context = prepare_multibase_context(graph_explorer, hits(graph_explorer, CASE, REGION))
    compact = compact_selection_context(graph_explorer, context, "casos por región")
    for entity in compact["entities"]:
        names = [c["name"] for c in entity["columns"]] + entity["other_columns"]
        catalog = [c["name"] for c in graph_explorer.graph.nodes[entity["table"]]["columns"]]
        assert sorted(names) == sorted(catalog) and len(names) == len(set(names))


# ---- evaluator --------------------------------------------------------------------
def test_original_cases_keep_their_historical_expectations():
    from scripts.evaluate_multibase_explorer import CASES, legacy_expectation
    from scripts.retrieval_battery import GROQ_BATTERY_IDS, load_battery

    battery = {i["id"]: i for i in load_battery()}
    assert [c[0] for c in CASES] == ["SIA-1", "SIA-2", "SID-1", "SID-2", "MB-1", "MB-2", "MB-3", "AMB", "NO"]
    for name, question, tables, edges in CASES:
        assert battery[name]["question"] == question
        assert legacy_expectation(battery[name]) == (tables, edges)
    new = [i for i in GROQ_BATTERY_IDS if i not in {c[0] for c in CASES}]
    assert len(GROQ_BATTERY_IDS) == 14 and len(new) == 5
    assert sum(battery[i]["domain"] == "MULTIBASE" for i in new) >= 4


def test_selection_metrics_use_coherent_reference_sets(graph):
    from scripts.evaluate_multibase_explorer import selection_metrics
    from scripts.retrieval_battery import load_battery
    from src.services.explorer_tools import _edge_relations

    item = next(i for i in load_battery() if i["id"] == "MB-1")
    relation = next(r for r in _edge_relations(graph, CASE, PERSON) if r["from_table"] == CASE)
    result = {"status": "ready", "tables": [CASE, PERSON, SIA + "vinculo_persona", SEX],
              "sources": ["SIA_CENCINAI", "SIDINACC_LOCAL"], "relationships": [relation],
              "columns_used": {CASE: [{"column": "per_id_persona", "roles": ["join_key"]}],
                               PERSON: [{"column": "CAT_idSexo", "roles": ["requested"]}]}}
    metrics = selection_metrics(item, result, graph)
    assert metrics["entities_complete"] and metrics["recall"] == 1.0
    assert metrics["optional_selected"] == [SIA + "vinculo_persona"], "optional reported apart"
    assert metrics["redundant"] == [SEX]
    assert metrics["precision"] == pytest.approx(2 / 3), "optional excluded from the denominator"
    assert not metrics["exact"] and not metrics["exact_ignoring_optional"]
    assert metrics["relation_recall"] == 1.0 and metrics["column_coverage"] == 1.0
    assert metrics["sources_ok"] and metrics["join_integrity_ok"] and metrics["covered"]
    tampered = dict(relation, join_condition="caso_ai.per_id_persona = CAF_PERSONA.PER_idPersona")
    assert selection_metrics(item, dict(result, relationships=[tampered]), graph)["join_integrity_ok"] is False
    unavailable = next(i for i in load_battery() if i["id"] == "NO")
    assert selection_metrics(unavailable, {"status": "unsupported", "tables": []})["covered"]
