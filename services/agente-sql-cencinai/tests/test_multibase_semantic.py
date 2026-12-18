"""Verify the Step 2 proposal against the extracted schema and approved history."""
import hashlib
import json
from pathlib import Path

import pytest


ARTIFACTS = Path(__file__).resolve().parents[1] / "artifacts"
MULTIBASE = ARTIFACTS / "multibase"
SIA = "SIA_CENCINAI.dbo."
SID = "SIDINACC_LOCAL.dbo."


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def raw():
    return read_json(MULTIBASE / "catalog_raw.json")


@pytest.fixture(scope="module")
def proposal():
    return read_json(MULTIBASE / "catalog_pending.json")


@pytest.fixture(scope="module")
def logical():
    return read_json(MULTIBASE / "semantic_relationships.json")


@pytest.fixture(scope="module")
def historical():
    return read_json(ARTIFACTS / "catalog_enriched_llm.json")


def column_names(catalog, table):
    return {column["name"] for column in catalog[table]["columns"]}


def relation_key(relationship):
    return (relationship["from_table"], relationship["to_table"],
            tuple((pair["from_column"], pair["to_column"])
                  for pair in relationship["column_pairs"]))


def single_pair(source, target, source_column, target_column):
    return (source, target, ((source_column, target_column),))


def test_proposal_preserves_every_object_with_qualified_identity(raw, proposal):
    assert len(raw) == 64                                   # CP-05: + ate_individual_disciplina
    assert set(proposal) == set(raw)
    for key, info in proposal.items():
        assert key == ".".join((info["database"], info["schema"], info["name"]))
        assert info["table"] == key
        assert info["database"] in ("SIA_CENCINAI", "SIDINACC_LOCAL")
    assert sum(v["object_type"] == "table" for v in proposal.values()) == 63
    assert sum(v["object_type"] == "view" for v in proposal.values()) == 1


def test_technical_fields_unchanged(raw, proposal):
    """Semantic additions cannot replace any extracted column or technical value."""
    assert sum(len(v["columns"]) for v in proposal.values()) == 469   # CP-05: -2 en ate_individual, +3 en la tabla nueva
    for key, original in raw.items():
        enriched = proposal[key]
        for field, value in original.items():
            if field not in {"columns", "description", "status"}:
                assert enriched[field] == value, (key, field)
        assert len(enriched["columns"]) == len(original["columns"])
        for source, target in zip(original["columns"], enriched["columns"]):
            for field, value in source.items():
                assert target[field] == value, (key, source["name"], field)


def test_proposal_is_not_approved_and_exclusions_are_explicit(proposal):
    excluded = set()
    for key, info in proposal.items():
        assert info["status"] == "pending_review", key
        assert isinstance(info["recovery_active"], bool), key
        assert isinstance(info["description"], str) and info["description"].strip(), key
        assert isinstance(info["example_questions"], list), key
        assert info["evidence"], key
        for col in info["columns"]:
            assert isinstance(col["description"], str) and col["description"].strip(), (key, col["name"])
        if not info["recovery_active"]:
            excluded.add(key)
            assert info["exclusion_reason"].strip(), key
    assert SIA + "schema_migracion" in excluded
    assert any(v["recovery_active"] for v in proposal.values())


def test_physical_foreign_key_integrity_and_pair_order(raw, proposal):
    total = composite = 0
    for name, info in proposal.items():
        total += len(info["foreign_key_constraints"])
        for relation in info["foreign_key_constraints"]:
            assert relation["from_table"] == name
            target = relation["to_table"]
            assert target in raw
            assert target.split(".")[0] == name.split(".")[0]
            pairs = relation["columns"]
            assert [pair["ordinal"] for pair in pairs] == list(range(1, len(pairs) + 1))
            composite += len(pairs) > 1
            for pair in pairs:
                assert pair["from_column"] in column_names(raw, name)
                assert pair["to_column"] in column_names(raw, target)
            flattened = [(r["from_column"], r["to_column"], r["ordinal"])
                         for r in info["foreign_keys"]
                         if r["constraint_name"] == relation["constraint_name"]]
            assert flattened == [(p["from_column"], p["to_column"], p["ordinal"]) for p in pairs]
    assert total == 93                                      # CP-05: -1 + 2
    assert composite == 31


def test_historical_artifact_unchanged():
    manifest = read_json(ARTIFACTS / "approval_manifest.json")
    historic_path = ARTIFACTS / "catalog_enriched_llm.json"
    assert hashlib.sha256(historic_path.read_bytes()).hexdigest() == (
        manifest["files"][historic_path.name])


def test_historical_compatible_descriptions_examples_and_columns_preserved(historical, proposal):
    count = 0
    for old_key, old in historical.items():
        new = proposal["SIDINACC_LOCAL." + old_key]
        assert new["description"] == old["description"], old_key
        assert set(old["example_questions"]) <= set(new["example_questions"]), old_key
        by_name = {col["name"]: col for col in new["columns"]}
        for col in old["columns"]:
            current = by_name[col["name"]]
            for field in ("type", "max_length", "precision", "scale", "nullable", "is_pk"):
                assert current[field] == col[field], (old_key, col["name"], field)
            assert current["description"] == col["description"], (old_key, col["name"])
            count += 1
    assert len(historical) == 12
    assert count == 58


VERIFIED = {
    single_pair(SIA + "caso_ai", SID + "CAF_PERSONA", "per_id_persona", "PER_idPersona"),
    single_pair(SIA + "vinculo_persona", SID + "CAF_PERSONA", "per_id_persona", "PER_idPersona"),
    single_pair(SIA + "caso_ai", SID + "RCS_ESTABLECIMIENTO", "establecimiento_id",
                "EST_idEstablecimiento"),
    # Paso 7.2.1: former candidates approved, plus the same snapshot columns of ref_referencia
    single_pair(SIA + "caso_ai", SID + "CAF_CAT_OFICINA_LOCAL", "oficina_local_id", "CAT_idOficinaLocal"),
    single_pair(SIA + "caso_ai", SID + "CAF_CAT_REGION", "region_id", "CAT_idRegion"),
    single_pair(SIA + "ref_referencia", SID + "CAF_CAT_OFICINA_LOCAL", "oficina_local_id", "CAT_idOficinaLocal"),
    single_pair(SIA + "ref_referencia", SID + "CAF_CAT_REGION", "region_id", "CAT_idRegion"),
}
PENDING = set()


def test_all_logical_relationship_endpoints_and_columns_exist(raw, logical):
    keys = [relation_key(r) for r in logical]
    assert len(keys) == len(set(keys))
    for relation in logical:
        assert relation["from_table"] in raw
        assert relation["to_table"] in raw
        assert relation["column_pairs"]
        assert relation["is_declared_fk"] is False
        assert relation["cardinality"]
        assert relation["evidence"]
        assert isinstance(relation["additional_join_conditions"], list)
        for pair in relation["column_pairs"]:
            assert pair["from_column"] in column_names(raw, relation["from_table"])
            assert pair["to_column"] in column_names(raw, relation["to_table"])


def test_only_evidenced_logical_relationships_enabled(logical):
    historic_links = read_json(ARTIFACTS / "approved_inferred_relationships.json")
    approved = {single_pair("SIDINACC_LOCAL." + r["from_table"],
                            "SIDINACC_LOCAL." + r["to_table"],
                            r["from_column"], r["to_column"]) for r in historic_links}
    assert {relation_key(r) for r in logical} == VERIFIED | PENDING | approved
    assert {relation_key(r) for r in logical if r["enabled"]} == VERIFIED | approved
    assert {relation_key(r) for r in logical if r["kind"] == "verified_logical"} == VERIFIED
    for relation in logical:
        key = relation_key(relation)
        if key in VERIFIED:
            assert relation["status"] == "verified"
        elif key in approved:
            assert relation["status"] == "historically_approved"
            assert relation["kind"] == "inferred"
        else:
            assert relation["status"] == "pending_review"
            assert not relation["enabled"]


def test_verified_cross_database_person_join_requires_explicit_collation(logical):
    for relation in logical:
        if relation_key(relation) not in VERIFIED:
            continue
        condition = relation["join_condition"]
        assert "=" in condition
        for pair in relation["column_pairs"]:
            assert pair["from_column"].lower() in condition.lower()
            assert pair["to_column"].lower() in condition.lower()
        if relation["to_table"] == SID + "CAF_PERSONA":
            assert relation["collation"] == {
                "side": "to", "column": "PER_idPersona", "name": "Latin1_General_100_CI_AS"
            }
            assert "PER_idPersona COLLATE Latin1_General_100_CI_AS".lower() in condition.lower()
        else:
            assert relation["collation"] is None


@pytest.mark.parametrize("failure", ["missing_object", "unknown_column", "technical_overwrite"])
def test_overlay_rejects_invalid_knowledge(failure):
    from src.multibase_semantic import build_proposal

    raw = {SIA + "synthetic": {"columns": [{"name": "id", "type": "int"}], "table": "synthetic"}}
    knowledge = {SIA + "synthetic": {
        "description": "Synthetic table", "columns": {"id": "Synthetic identifier"},
    }}
    if failure == "missing_object":
        knowledge = {}
    elif failure == "unknown_column":
        knowledge[SIA + "synthetic"]["columns"]["absent"] = "Invalid"
    else:
        knowledge[SIA + "synthetic"]["table"] = "overwritten"
    with pytest.raises(ValueError):
        build_proposal(raw, knowledge)


@pytest.mark.parametrize("failure", ["missing_object", "unknown_column", "unverified_enabled",
                                     "duplicate", "empty_pairs"])
def test_relation_validation_rejects_invalid_logical_links(failure):
    from src.multibase_semantic import validate_relations

    source, target = SIA + "synthetic", SID + "synthetic"
    raw = {source: {"columns": [{"name": "id"}]}, target: {"columns": [{"name": "id"}]}}
    relation = {
        "from_table": source, "to_table": target,
        "column_pairs": [{"from_column": "id", "to_column": "id"}],
        "status": "verified", "enabled": True,
    }
    relations = [relation]
    if failure == "missing_object":
        relation["to_table"] = SID + "absent"
    elif failure == "unknown_column":
        relation["column_pairs"][0]["to_column"] = "absent"
    elif failure == "unverified_enabled":
        relation["status"] = "pending_review"
    elif failure == "duplicate":
        relations.append(relation.copy())
    else:
        relation["column_pairs"] = []
    with pytest.raises(ValueError):
        validate_relations(raw, relations)


def test_generated_proposal_is_reproducible_from_local_sources(raw, proposal, logical):
    from copy import deepcopy
    from src.multibase_history import reuse_history, logical_relationships
    from src.multibase_semantic import build_proposal, KNOWLEDGE

    before = deepcopy(raw)
    regenerated = build_proposal(raw, {**read_json(KNOWLEDGE), **reuse_history(raw)})
    assert regenerated == proposal
    assert logical_relationships(raw) == logical
    assert raw == before
