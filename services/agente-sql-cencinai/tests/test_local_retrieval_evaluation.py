"""Paso 4.3: deterministic checks of the experimental local retrieval evaluation.

No LLM, no query model: the real graph and the persisted embedding index are read;
query vectors are taken from stored vectors where a vector is needed.
"""
from collections import Counter
import json
import pickle
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from scripts import evaluate_local_retrieval as ev

ROOT = Path(__file__).resolve().parents[1]
# Paso 7.2.1: the frozen 4.4 explorer / local retriever are tested on the graph they were evaluated
# with (archived before the territorial relations were enabled); the current graph is covered by
# the architecture-A tests.
MB = ROOT / "artifacts" / "multibase" / "history" / "pre-7.2.1"
S, D = ev.S, ev.D


@pytest.fixture(scope="module")
def graph():
    with (MB / "graph.pkl").open("rb") as handle:
        return pickle.load(handle)


@pytest.fixture(scope="module")
def index():
    with (MB / "embedding_index.pkl").open("rb") as handle:
        return pickle.load(handle)


@pytest.fixture(scope="module")
def explorer(graph, index):
    """Explorer-shaped object over the persisted artifacts; the 'model' returns a stored vector."""
    vector = index["table_embeddings"][index["table_names"].index(S + "caso_ai")]

    class StoredVector:
        def encode(self, texts, normalize_embeddings=True):
            return np.repeat(vector[None, :], len(texts), axis=0)

    fields = {k: index[k] for k in ("table_names", "table_embeddings", "col_to_table", "col_embeddings",
                                    "example_to_table", "example_embeddings")}
    return SimpleNamespace(multibase=True, graph=graph, embedding_index=index, model=StoredVector(), **fields)


@pytest.fixture(scope="module")
def battery():
    return ev.load_battery()


# ---- battery -----------------------------------------------------------------
def test_battery_has_required_distribution_and_development_flags(battery):
    assert len(battery) == 32
    base = [i for i in battery if i["phase"] == "4.3"]
    everyday = [i for i in battery if i["phase"] == "4.4-everyday"]
    assert Counter(i["domain"] for i in base) == {
        "SIA": 6, "SIDINACC": 6, "MULTIBASE": 8, "AMBIGUOUS": 2, "UNAVAILABLE": 2}
    assert Counter(i["domain"] for i in everyday) == {"SIA": 2, "SIDINACC": 2, "MULTIBASE": 4}
    development = {i["id"] for i in battery if i["development"]}
    assert development == {"SIA-1", "SIA-2", "SID-1", "SID-2", "MB-1", "MB-2", "MB-3", "AMB", "NO"}
    assert len({i["id"] for i in battery}) == 32
    assert all(isinstance(i["question"], str) and i["question"].strip() for i in battery)


def test_development_wording_is_taken_from_the_multibase_evaluation(battery):
    from scripts.evaluate_multibase_explorer import CASES

    wording = {case[0]: case[1] for case in CASES}
    for item in battery:
        if item["development"]:
            assert item["question"] == wording[item["id"]]


def test_expectations_exist_in_catalog_and_graph(battery, graph):
    for item in battery:
        names = [*item["entities"], *item["intermediates"], *item["acceptable"], *item["related"],
                 *(t for a in item["alternatives"] for t in a)]
        assert all(t in graph for t in names), item["id"]
        scored = set(item["entities"]) | set(item["intermediates"])
        for qualified in item["columns"]:
            table, column = qualified.rsplit(".", 1)
            assert table in scored, (item["id"], qualified)
            assert column in {c["name"] for c in graph.nodes[table]["columns"]}, (item["id"], qualified)
        for relation in item["relations"]:
            assert any(ev.relation_matches(r, relation)
                       for r in ev._edge_relations(graph, relation[0], relation[1])), (item["id"], relation)


def test_answerable_questions_define_entities_columns_and_databases(battery):
    for item in battery:
        answerable = item["domain"] in ev.ANSWERABLE
        assert bool(item["entities"]) is answerable and bool(item["columns"]) is answerable
        if item["domain"] == "MULTIBASE":
            assert item["databases"] == ["SIA_CENCINAI", "SIDINACC_LOCAL"]
        elif answerable:
            assert len(item["databases"]) == 1
        if len(item["entities"]) + len(item["intermediates"]) > 1:
            assert item["relations"], item["id"]


# ---- lexical normalization and BM25 ------------------------------------------
@pytest.mark.parametrize("text,expected", [
    ("Evaluaciones NUTRICIONALES", ["evaluacion", "nutricional"]),
    ("PER_fechaNacimiento", ["per", "fecha", "nacimiento"]),
    ("¿Cuántos menores?", ["menor"]),
    ("región Región regiones", ["region", "region", "region"]),
])
def test_normalization_folds_case_accents_identifiers_and_simple_plurals(text, expected):
    assert ev.normalize_tokens(text) == expected


def test_lexical_index_finds_tables_and_columns_by_catalog_terms(graph):
    lexical = ev.LexicalIndex(graph)
    assert lexical.rank_tables("nombre de la región institucional")[:10].count(D + "CAF_CAT_REGION") == 1
    assert D + "CAF_CAT_REGION.REG_nombre" in lexical.rank_columns("nombre de la región")[:5]
    assert lexical.rank_tables("participantes de atención grupal")[0].startswith(S + "ate_grupal")


def test_bm25_rewards_rarer_terms():
    bm25 = ev.BM25([["caso", "region"], ["caso"], ["caso"]])
    scores = bm25.scores(["caso", "region"])
    assert scores[0] > scores[1] == scores[2] > 0


# ---- fusion and column-oriented retrieval ------------------------------------
def test_rrf_uses_k60_and_is_deterministic_on_ties():
    order, scores = ev.rrf(["a", "b", "c"], ["b", "a", "d"])
    assert scores["a"] == pytest.approx(1 / 61 + 1 / 62)
    assert scores["d"] == pytest.approx(1 / 63)
    assert order[:2] == ["a", "b"], "tie broken by name"
    assert ev.rrf(["x"], k=10)[1]["x"] == pytest.approx(1 / 11)


def test_column_oriented_groups_columns_by_entity_and_keeps_evidence():
    vector = ["T1.a", "T2.x", "T1.b", "T1.c", "T1.d"]
    lexical = ["T2.x", "T1.a", "T3.z"]
    entities, evidence, fused = ev.column_oriented(vector, lexical, per_entity=3)
    assert set(entities) == {"T1", "T2", "T3"}
    assert evidence["T1"] == ["T1.a", "T1.b", "T1.c"], "at most three motivating columns, best first"
    assert evidence["T2"] == ["T2.x"]
    assert fused[0] in ("T1.a", "T2.x")


def test_vector_signals_reproduce_the_explorer_max_combination(explorer):
    q = explorer.model.encode(["x"])
    signals, origin, columns = ev.vector_signals(explorer, q)
    for table in explorer.table_names:
        assert signals["max"][table] == pytest.approx(max(
            signals["table"][table], signals["column"][table], signals["example"][table]))
        assert signals[origin[table]][table] == signals["max"][table]
    assert ev.ranked(signals["max"])[0] == S + "caso_ai", "stored caso_ai vector retrieves caso_ai first"
    assert len(columns) == len(explorer.col_to_table)


def test_strategies_return_full_rankings_for_every_entity(explorer, graph):
    run = ev.strategies(explorer, ev.LexicalIndex(graph), explorer.model.encode(["x"]), "casos por estado")
    for name in ev.STRATEGIES:
        assert sorted(run["strategies"][name]) == sorted(graph), name
    assert set(run["columns"]) == {"signal_column", "B", "D"}
    assert all(t >= 0 for t in run["timings_ms"].values())


# ---- metrics -----------------------------------------------------------------
def test_entity_metrics_use_alternatives_and_count_intermediates_as_relevant():
    item = {"entities": ["E1", "E2"], "intermediates": ["I"], "acceptable": ["X"], "alternatives": [["E3"]]}
    metrics = ev.entity_metrics(item, ["E3", "I", "N1", "N2"], 4)
    assert metrics["recall"] == 1.0 and metrics["complete"], "alternative set fully covered"
    assert metrics["precision"] == pytest.approx(0.5) and metrics["extra"] == 2
    partial = ev.entity_metrics(item, ["E1", "N1", "N2"], 3)
    assert partial["recall"] == 0.5 and not partial["complete"]
    assert partial["f1"] == pytest.approx(2 * (1 / 3) * 0.5 / (1 / 3 + 0.5))
    assert ev.exact_match(item, ["E2", "E1", "N1"]) and ev.exact_match(item, ["E3"])
    assert not ev.exact_match(item, ["E1", "N1", "E2"])


def test_column_recall_and_relation_discriminator(graph):
    item = {"columns": ["T.a", "T.b"]}
    assert ev.column_recall(item, ["T.b", "U.x", "T.a"], 2) == 0.5
    assert ev.column_recall({"columns": []}, ["T.a"], 5) is None
    menor, persona = D + "CAF_MENOR", D + "CAF_PERSONA"
    relations = ev._edge_relations(graph, menor, persona)
    matching = [r for r in relations if ev.relation_matches(r, [menor, persona, "PER_idPersona"])]
    assert len(relations) == 4 and len(matching) == 1, "madre/padre/encargado FKs are not the right join"


# ---- graph evaluation --------------------------------------------------------
def test_graph_evaluation_adds_low_similarity_intermediates_and_keeps_integrity(explorer, battery):
    item = next(i for i in battery if i["id"] == "MB-2")
    ranking = [S + "caso_ai", D + "CAF_CAT_REGION"] + [t for t in explorer.graph
                                                        if t not in (S + "caso_ai", D + "CAF_CAT_REGION")]
    result = ev.graph_evaluation(explorer, item, ranking, 2)
    assert result["direct"] == sorted([S + "caso_ai", D + "CAF_CAT_REGION"])
    assert set(result["via_graph"]) == {D + "RCS_ESTABLECIMIENTO", D + "CAF_CAT_OFICINA_LOCAL"}
    assert result["entities_complete"] and result["connectable"] and not result["missing"]
    assert result["relations_found"] == result["relations_expected"] == 3
    assert result["paths_pertinent"] >= 1, "the establishment route is functionally pertinent"
    assert result["integrity_ok"], "composite pairs, COLLATE and JOIN conditions preserved"
    assert result["context_bytes"] > 0 and result["context_tokens_est"] == (result["context_bytes"] + 3) // 4


def test_graph_evaluation_reports_missing_entities_and_redundant_paths(explorer, battery):
    item = next(i for i in battery if i["id"] == "MB-3")
    ranking = [S + "caso_ai", D + "CAF_MENOR"] + [t for t in explorer.graph
                                                 if t not in (S + "caso_ai", D + "CAF_MENOR")]
    result = ev.graph_evaluation(explorer, item, ranking, 2)
    assert D + "RCS_ESTABLECIMIENTO" in result["missing"]
    assert not result["entities_complete"] and not result["connectable"]
    assert result["paths_redundant"] == result["paths"] >= 1, "caso_ai-CAF_PERSONA-CAF_MENOR is not pertinent"
    assert result["extra_entities"] >= 1


def test_shortest_path_is_not_pertinent_by_length_alone(explorer, battery):
    item = next(i for i in battery if i["id"] == "SID-3")
    ranking = [D + "CAF_MENOR", D + "CAF_CAT_SEXO"] + [t for t in explorer.graph
                                                      if t not in (D + "CAF_MENOR", D + "CAF_CAT_SEXO")]
    result = ev.graph_evaluation(explorer, item, ranking, 2)
    assert result["entities_complete"] and result["via_graph"] == [D + "CAF_PERSONA"]
    assert result["relations_found"] == 2


# ---- historical selections ---------------------------------------------------
def test_historical_analysis_separates_initial_retrieval_from_groq_selection():
    trace = [{"tool": "search_tables", "result": [{"table": "A"}, {"table": "N"}]},
             {"tool": "prepare_context", "result": {}}]
    records = [
        {"id": "MB-1", "run_id": "r", "expected_tables": ["A", "B"], "expected_status": "ready", "passed": False,
         "result": {"status": "ready", "tables": ["A", "B", "X"], "trace": trace}},
        {"id": "NO", "run_id": "r", "expected_tables": [], "expected_status": "unsupported", "passed": True,
         "result": {"status": "unsupported", "tables": [], "trace": trace[:1]}},
        {"id": "MB-2", "status": "blocked"},
    ]
    result = ev.historical_analysis(records)
    first = result["rows"][0]
    assert first["flow"] == "4.2" and first["initial"]["recall"] == 0.5 and not first["initial_complete"]
    assert first["final"]["recall"] == 1.0 and first["final"]["precision"] == pytest.approx(2 / 3)
    assert not first["final_exact"]
    assert result["rows"][1]["initial"] is None and result["rows"][1]["status_ok"]
    assert len(result["rows"]) == 2, "records without a trace are skipped"
    assert result["summary"]["4.2/MB"]["final_recall"] == 1.0
    assert result["summary"]["4.0-4.1/NO"]["nonanswerable_status_ok_pct"] == 100.0


# ---- end-to-end on stored vectors (no LLM) -----------------------------------
def test_evaluate_runs_without_llm_and_scores_only_answerable_questions(explorer, battery):
    subset = [i for i in battery if i["id"] in {"SIA-1", "MB-2", "AMB", "NO-2"}]
    result = ev.evaluate(explorer, battery=subset, history=[])
    by_id = {q["item"]["id"]: q for q in result["questions"]}
    assert set(by_id["SIA-1"]["metrics"]) >= {*ev.STRATEGIES, "signal_table", "signal_column",
                                              "signal_example", "signal_max"}
    assert "metrics" not in by_id["AMB"] and "metrics" not in by_id["NO-2"]
    assert set(by_id["AMB"]["graph"]) == set(ev.STRATEGIES)
    assert by_id["SIA-1"]["metrics"]["signal_max"]["@6"] == by_id["SIA-1"]["metrics"]["A"]["@6"]
    assert set(by_id["MB-2"]["graph"]["D"]) == {"@6", "@10"}
    summary = result["summary"]
    assert set(summary["by_domain"]) == {"ALL", "SIA", "SIDINACC", "MULTIBASE"}
    assert sum(summary["signal_dominance_top6_pct"].values()) == pytest.approx(100, abs=0.2)
    assert {"high_overlap", "low_overlap"} <= set(summary["example_overlap"])
    json.dumps(result, default=ev._json_default)
