"""Regression and on-disk integrity checks for provisional Step 3 artifacts."""
from collections import Counter
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import pickle

import networkx as nx
import numpy as np
import pytest


ROOT = Path(__file__).resolve().parents[1]
MB = ROOT / "artifacts" / "multibase"
SIA, SID = "SIA_CENCINAI.dbo.", "SIDINACC_LOCAL.dbo."


def json_file(filename):
    return json.loads((MB / filename).read_text(encoding="utf-8"))


def read_pickle(filename):
    with (MB / filename).open("rb") as handle:
        return pickle.load(handle)


@pytest.fixture(scope="module")
def catalog():
    return json_file("catalog_pending.json")


@pytest.fixture(scope="module")
def logical():
    return json_file("semantic_relationships.json")


@pytest.fixture(scope="module")
def graph():
    return read_pickle("graph.pkl")


@pytest.fixture(scope="module")
def index():
    return read_pickle("embedding_index.pkl")


@pytest.fixture(scope="module")
def manifest():
    return json_file("development_manifest.json")


def relationships(graph):
    return [r for _, _, data in graph.edges(data=True) for r in data["relationships"]]


def eligible(catalog):
    return {k: v for k, v in catalog.items() if v["recovery_active"]}


def test_all_and_only_eligible_nodes_keep_qualified_identity(catalog, graph):
    active = eligible(catalog)
    assert isinstance(graph, nx.DiGraph)
    assert graph.graph["status"] == "provisional_development"
    assert set(graph.nodes) == set(active)
    assert len(graph) == 56
    assert Counter(v["database"] for _, v in graph.nodes(data=True)) == {
        "SIA_CENCINAI": 41, "SIDINACC_LOCAL": 15,
    }
    for table, info in active.items():
        assert graph.nodes[table]["status"] == "pending_review"
        assert graph.nodes[table]["table"] == table
        assert graph.nodes[table]["database"] == table.split(".")[0]
        assert graph.nodes[table]["columns"] == info["columns"]
        assert graph.nodes[table]["description"] == info["description"]


def test_pickle_and_json_graph_equivalent(graph):
    restored = nx.node_link_graph(json_file("graph.json"))
    assert nx.utils.graphs_equal(restored, graph)


def test_physical_relationships_preserve_each_constraint_and_pairs(catalog, graph):
    physical = [r for r in relationships(graph) if r["is_declared_fk"]]
    active = eligible(catalog)
    expected = {(r["from_table"], r["to_table"], r["constraint_name"]): r
                for table in active.values() for r in table["foreign_key_constraints"]
                if r["to_table"] in active}
    actual = {(r["from_table"], r["to_table"], r["constraint_name"]): r for r in physical}
    assert len(actual) == len(physical) == len(expected) == 90
    assert sum(len(r["column_pairs"]) > 1 for r in physical) == 31
    assert set(expected) == set(actual)
    for key, constraint in expected.items():
        relation = actual[key]
        assert relation["kind"] == "declared_fk"
        assert all(relation[field] == value for field, value in constraint.items())
        assert relation["column_pairs"] == constraint["columns"]
        target = active[relation["to_table"]]
        source = active[relation["from_table"]]
        for pair in relation["column_pairs"]:
            assert pair["from_column"] in {col["name"] for col in source["columns"]}
            assert pair["to_column"] in {col["name"] for col in target["columns"]}
        assert relation in graph[relation["from_table"]][relation["to_table"]]["foreign_keys"]
        if len(relation["column_pairs"]) > 1:
            assert len(relation["column_pairs"]) == len(constraint["columns"])
            assert "AND" in relation["join_condition"].upper()


def test_only_verified_and_historically_approved_logical_links_are_in_graph(logical, graph):
    included = [r for r in logical if r["enabled"]]
    actual = [r for r in relationships(graph) if not r["is_declared_fk"]]
    assert len(actual) == len(included) == 11          # 7 + 4 territorial relations (Paso 7.2.1)
    assert all(r in actual for r in included)
    assert all(r["status"] != "pending_review" for r in actual)
    verified = [r for r in actual if r["kind"] == "verified_logical"]
    assert len(verified) == 7
    assert all(r["from_table"].startswith(SIA) and r["to_table"].startswith(SID) for r in verified)
    assert sum(r["to_table"] == SID + "CAF_PERSONA" for r in verified) == 2
    for r in verified:
        assert graph.has_edge(r["from_table"], r["to_table"])
        if r["to_table"] == SID + "CAF_PERSONA":
            assert r["collation"]["name"] == "Latin1_General_100_CI_AS"
            assert "PER_idPersona COLLATE Latin1_General_100_CI_AS" in r["join_condition"]
        elif r["to_table"] == SID + "RCS_ESTABLECIMIENTO":
            assert r["from_table"] == SIA + "caso_ai"
        else:                                     # Paso 7.2.1: registered territorial scope
            assert r["to_table"] in (SID + "CAF_CAT_OFICINA_LOCAL", SID + "CAF_CAT_REGION")
            assert r["from_table"] in (SIA + "caso_ai", SIA + "ref_referencia")
            assert r["approval"]["meaning"] == "ambito_registrado_al_referir" and r["collation"] is None
    for r in logical:
        if not r["enabled"]:
            assert r not in actual


def test_graph_connectivity_supports_both_domains(graph):
    undirected = graph.to_undirected()
    assert nx.has_path(undirected, SIA + "caso_ai", SID + "CAF_PERSONA")
    assert nx.has_path(undirected, SIA + "caso_ai", SID + "RCS_ESTABLECIMIENTO")
    assert nx.has_path(undirected, SIA + "vinculo_persona", SID + "CAF_PERSONA_DETALLE")
    assert nx.has_path(undirected, SIA + "caso_ai", SID + "CAF_CAT_REGION")


def test_table_index_matches_eligible_graph_nodes(index, graph):
    names = index["table_names"]
    assert len(names) == len(set(names)) == 56
    assert set(names) == set(graph.nodes)
    assert len(index["table_texts"]) == len(names) == len(index["table_databases"])
    for name, db, text in zip(names, index["table_databases"], index["table_texts"]):
        assert db == name.split(".")[0]
        assert name in text
        assert graph.nodes[name]["description"] in text


def test_column_index_maps_each_qualified_column_exactly_once(index, graph):
    expected = {(table, c["name"]) for table, info in graph.nodes(data=True)
                for c in info["columns"]}
    actual = list(zip(index["col_to_table"], index["col_names"]))
    assert len(actual) == len(set(actual)) == 420
    assert set(actual) == expected
    assert len(index["col_texts"]) == len(index["col_databases"]) == len(actual)
    for (table, name), text, db in zip(actual, index["col_texts"], index["col_databases"]):
        assert db == table.split(".")[0]
        assert text.startswith(table + "." + name)


def test_examples_are_aligned_with_catalog_owners(index, graph):
    expected = Counter((table, question) for table, info in graph.nodes(data=True)
                       for question in info["example_questions"])
    assert len(index["example_to_table"]) == len(index["example_texts"]) == 69
    assert len(index["example_databases"]) == len(index["example_texts"])
    actual = Counter()
    for table, text, db in zip(index["example_to_table"], index["example_texts"],
                               index["example_databases"]):
        assert db == table.split(".")[0]
        matches = [q for q in graph.nodes[table]["example_questions"] if text == f"{table}: {q}"]
        assert len(matches) == 1, (table, text)
        actual[(table, matches[0])] += 1
    assert actual == expected


@pytest.mark.parametrize("key,count", [
    ("table_embeddings", 56), ("col_embeddings", 420), ("example_embeddings", 69),
])
def test_real_embedding_matrices_are_finite_normalized_and_dimensioned(index, key, count):
    matrix = np.asarray(index[key])
    assert matrix.shape == (count, 384)
    assert np.isfinite(matrix).all()
    assert np.allclose(np.linalg.norm(matrix, axis=1), 1.0, atol=1e-5)
    assert len(np.unique(matrix, axis=0)) > 1


def test_manifest_digests_and_counts(manifest, graph, index):
    assert manifest["status"] == "provisional_development"
    assert manifest["institutional_approval"] is False
    assert manifest["model"] == "paraphrase-multilingual-MiniLM-L12-v2"
    assert manifest["dimension"] == 384
    assert {"catalog_pending.json", "semantic_relationships.json"} <= set(manifest["inputs"])
    assert {"graph.pkl", "graph.json", "embedding_index.pkl"} <= set(manifest["artifacts"])
    for filename, digest in {**manifest["inputs"], **manifest["artifacts"]}.items():
        assert hashlib.sha256((MB / filename).read_bytes()).hexdigest() == digest
    counts = manifest["counts"]
    assert counts["nodes"] == len(graph)
    assert counts["nodes_by_database"] == Counter(v["database"] for _, v in graph.nodes(data=True))
    assert counts["edges"] == graph.number_of_edges()
    rels = relationships(graph)
    assert counts["relationships"] == len(rels)
    assert counts["relationships_by_kind"] == Counter(r["kind"] for r in rels)
    assert counts["indexed_tables"] == len(index["table_names"])
    assert counts["indexed_columns"] == len(index["col_to_table"])
    assert counts["indexed_examples"] == len(index["example_to_table"])


def test_real_similarity_smoke_checks_report_valid_ranked_hits(manifest, graph):
    checks = manifest["local_similarity_checks"]
    assert len(checks) == 4
    all_dbs = set()
    for query, result in checks.items():
        assert query.strip()
        assert set(result) == {"tables", "columns", "examples"}
        for hits in result.values():
            assert len(hits) == 3
            scores = [h["score"] for h in hits]
            assert all(np.isfinite(s) and -1.000001 <= s <= 1.000001 for s in scores)
            assert scores == sorted(scores, reverse=True)
            for hit in hits:
                assert hit["entity"] in graph
                all_dbs.add(graph.nodes[hit["entity"]]["database"])
    assert all_dbs == {"SIA_CENCINAI", "SIDINACC_LOCAL"}


def test_graph_build_is_reproducible_and_does_not_mutate_inputs(catalog, logical, graph):
    from src.build_graph import build_multibase_graph

    before = deepcopy((catalog, logical))
    rebuilt = build_multibase_graph(catalog, logical)
    assert nx.utils.graphs_equal(rebuilt, graph)
    assert (catalog, logical) == before


def test_in_memory_graph_construction_before_indexing(catalog, logical):
    from src.build_graph import build_multibase_graph

    built = build_multibase_graph(catalog, logical)
    assert len(built) == 56
    assert built.number_of_edges() == 95                # + 4 territorial edges (Paso 7.2.1), + 2 CP-05
    assert Counter(r["kind"] for r in relationships(built)) == {
        "declared_fk": 90, "inferred": 4, "verified_logical": 7,
    }
    assert set(built) == set(eligible(catalog))


@pytest.mark.parametrize("failure", [
    "unqualified", "missing_endpoint", "unknown_fk_column", "invalid_pair_order",
    "pending_enabled", "logical_marked_physical",
])
def test_graph_builder_rejects_malformed_inputs(catalog, logical, failure):
    from src.build_graph import build_multibase_graph

    catalog, logical = deepcopy((catalog, logical))
    if failure == "unqualified":
        table = SIA + "caso_ai"
        catalog["dbo.caso_ai"] = catalog.pop(table)
    elif failure == "missing_endpoint":
        relation = next(r for r in logical if r["enabled"])
        relation["to_table"] = SID + "absent"
    elif failure == "unknown_fk_column":
        fk = next(r for r in catalog[SIA + "caso_ai"]["foreign_key_constraints"]
                  if catalog[r["to_table"]]["recovery_active"])
        fk["columns"][0]["from_column"] = "absent_column"
    elif failure == "invalid_pair_order":
        fk = next(r for table in eligible(catalog).values()
                  for r in table["foreign_key_constraints"]
                  if catalog[r["to_table"]]["recovery_active"] and len(r["columns"]) > 1)
        fk["columns"].reverse()
    elif failure == "pending_enabled":
        # Paso 7.2.1 left no pending candidate in the inputs: add one marked enabled
        candidate = deepcopy(next(r for r in logical if r["kind"] == "verified_logical"))
        candidate.update(status="pending_review", enabled=True, kind="inferred")
        candidate["column_pairs"] = [{"from_column": "destino_region_id", "to_column": "CAT_idRegion", "ordinal": 1}]
        candidate.update(from_table=SIA + "caso_cierre", to_table=SID + "CAF_CAT_REGION")
        logical.append(candidate)
    else:
        next(r for r in logical if r["enabled"])["is_declared_fk"] = True
    with pytest.raises(ValueError):
        build_multibase_graph(catalog, logical)


def test_historically_approved_graph_and_index_are_untouched():
    artifacts = ROOT / "artifacts"
    approval = json.loads((artifacts / "approval_manifest.json").read_text(encoding="utf-8"))
    for filename in ("catalog_enriched_llm.json", "graph.pkl", "graph.json", "embeddings.pkl"):
        assert hashlib.sha256((artifacts / filename).read_bytes()).hexdigest() == approval["files"][filename]
