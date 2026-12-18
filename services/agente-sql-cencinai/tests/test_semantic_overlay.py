"""Paso 5.4.1: semantic audit and versioned overlay (no LLM, no SQL Server)."""
import hashlib
import json
import re
from pathlib import Path

import pytest

from src import semantic_knowledge as K
from src import semantic_overlay as O

ROOT = Path(__file__).resolve().parents[1]
S, D = "SIA_CENCINAI.dbo.", "SIDINACC_LOCAL.dbo."


@pytest.fixture(scope="module")
def graph():
    from scripts.build_full_schema_context import load_verified_graph
    return load_verified_graph()          # SHA-256 checked against the approval manifest


@pytest.fixture(scope="module")
def full(graph):
    from src.multibase_context import full_schema_context
    return full_schema_context(graph, "q")


@pytest.fixture(scope="module")
def corrected(full):
    return O.apply(full)


# ---- historical artifacts ---------------------------------------------------------------------
def test_historical_artifacts_are_untouched(graph):
    manifest = json.loads((ROOT / "artifacts" / "multibase" / "development_manifest.json").read_text(encoding="utf-8"))
    expected = {**manifest["inputs"], **manifest["artifacts"]}
    assert {"graph.pkl", "graph.json", "catalog_pending.json", "semantic_relationships.json"} <= set(expected)
    for name, digest in expected.items():
        actual = hashlib.sha256((ROOT / "artifacts" / "multibase" / name).read_bytes()).hexdigest()
        assert actual == digest, f"{name} differs from its manifest hash"


def test_overlay_is_bound_to_the_current_descriptions_and_documented(graph):
    assert O.validate(graph) == []
    overlay = O.load()
    assert overlay["version"] == "7.2.1-1" and overlay["corrections"]           # 5.4.1-1 kept in knowledge/history
    for fix in overlay["corrections"]:
        assert fix["old"] != fix["new"] and fix["justification"] and fix["evidence"] in ("verificado", "inferencia")


def test_overlay_is_reproducible_from_the_graph(graph):
    from scripts.build_semantic_overlay import build
    stored = {k: v for k, v in O.load().items() if k != "sha256"}
    assert build(graph) == stored


def test_previous_glossary_is_preserved():
    history = json.loads((K.KNOWLEDGE_DIR / "history" / "glossary-5.3.1-1.json").read_text(encoding="utf-8"))
    assert history["version"] == "5.3.1-1" and K.load()[0]["version"] == "7.2.1-1"
    est = next(c for c in history["concepts"] if c["id"] == "establecimiento")
    assert "o de la referencia" in est["context_dependent"][0]["reading"]


# ---- audit ------------------------------------------------------------------------------------
def test_audit_finds_the_contradictions_in_the_original_and_none_after(graph):
    history = json.loads((K.KNOWLEDGE_DIR / "history" / "glossary-5.3.1-1.json").read_text(encoding="utf-8"))
    before = O.audit(graph, glossary=history)
    categories = {f["category"] for f in before}
    assert categories == {"join_directo_sugerido", "relacion_negada", "compuesta_ambigua", "identificador_sin_relacion",
                          "regla_contradictoria", "glosario_contradictorio"}
    direct = {f["table"] for f in before if f["category"] == "join_directo_sugerido"}
    assert direct == {S + t for t in ("ate_grupal_participante", "ate_individual", "caso_lista_establecimiento",
                                       "prog_persona", "ref_posible", "ref_referencia")}
    assert O.audit(graph, overlay=O.load(), glossary=K.load()[0]) == []


def test_identity_descriptions_never_suggest_unauthorized_joins(graph, corrected):
    relations = O.column_relations(graph)
    for table, entity in corrected.entities.items():
        for column in entity["columns"]:
            if column["name"] == "per_id_persona":
                partners = {r["to_table"] if r["from_table"] == table else r["from_table"]
                            for r in relations.get((table, "per_id_persona"), [])}
                if D + "CAF_PERSONA" not in partners:
                    assert "sin relación autorizada directa con CAF_PERSONA" in column["description"]
                    assert "vinculado a" not in column["description"]


def test_suggested_routes_use_only_enabled_identity_relations(graph):
    from scripts.build_semantic_overlay import authorized_path, person_relations, relations_by_pair
    pairs = person_relations(relations_by_pair(graph))
    shorts = {t.split(".")[-1]: t for t in graph}
    for fix in O.load()["corrections"]:
        match = re.search(r"Ruta autorizada: (.+)\.$", fix["new"])
        if not match:
            continue
        nodes = [shorts[part.split(" (")[0]] for part in match.group(1).split(" → ")]
        for a, b in zip(nodes, nodes[1:]):
            assert (a, b) in pairs or (b, a) in pairs, (fix["id"], a, b)
        assert nodes[-1] == D + "CAF_PERSONA" and nodes[0] == fix["table"]
    referral = next(f for f in O.load()["corrections"] if f["id"] == "identidad_sin_relacion:ref_referencia.per_id_persona")
    assert "ref_referencia → vinculo_persona → CAF_PERSONA" in referral["new"], "identity route, not referencia_id"


def test_relation_wording_matches_the_graph(graph):
    relations = O.column_relations(graph)
    for fix in O.load()["corrections"]:
        if fix["category"] in ("relacion_negada", "relacion_explicita") and fix["column"]:
            assert relations.get((fix["table"], fix["column"])), fix["id"]
        if fix["category"] == "identificador_sin_relacion":
            assert not relations.get((fix["table"], fix["column"])), fix["id"]
        if fix["category"] == "compuesta_explicita":
            rel = [r for r in relations[(fix["table"], fix["column"])] if r["from_table"] == fix["table"]]
            composite = any(len(r["column_pairs"]) > 1 for r in rel)
            assert fix["new"].startswith("ref compuesta") == composite, fix["id"]


def test_no_question_specific_content():
    text = O.OVERLAY_PATH.read_text(encoding="utf-8")
    for marker in ("EV-7", "EV-8", "MB-2", "seguimiento uno a uno", "enviados al equipo", "M-MB"):
        assert marker not in text


# ---- application ------------------------------------------------------------------------------
def test_overlay_keeps_every_entity_column_relation_and_selection(full, corrected):
    assert list(corrected.entities) == list(full.entities) and len(corrected.entities) == 56
    for table, entity in full.entities.items():
        before = [(c["name"], c["type"], c["nullable"], c["is_pk"], c["collation"]) for c in entity["columns"]]
        after = [(c["name"], c["type"], c["nullable"], c["is_pk"], c["collation"]) for c in corrected.entities[table]["columns"]]
        assert before == after
    assert sum(len(e["columns"]) for e in corrected.entities.values()) == 420
    assert corrected.relationships == full.relationships and corrected.selected_columns == full.selected_columns


def test_only_overlay_targets_and_two_rules_change(full, corrected):
    targets = {(f["table"], f["column"]) for f in O.load()["corrections"]}
    for table, entity in full.entities.items():
        if entity["description"] != corrected.entities[table]["description"]:
            assert (table, None) in targets
        for old, new in zip(entity["columns"], corrected.entities[table]["columns"]):
            if old["description"] != new["description"]:
                assert (table, old["name"]) in targets
    changed = [a for a, b in zip(full.rules.split("\n"), corrected.rules.split("\n")) if a != b]
    assert len(changed) == 2


def test_compact_context_distinguishes_relations_composites_collate_and_cardinality(corrected):
    from src.multibase_context import compact_payload_v2
    payload = compact_payload_v2(corrected)
    joins = payload["relationships"]
    assert len(joins) == 101 and all(r.get("card") for r in joins)      # + 4 territorial (Paso 7.2.1), CP-05 +1
    assert sum("COLLATE Latin1_General_100_CI_AS" in r["join"] for r in joins) == 2
    assert sum(" AND " in r["join"] for r in joins) == 31
    assert {r.get("kind") for r in joins} == {None, "inferred", "verified_logical"}
    lines = {line.split(" ")[0]: line for e in payload["entities"] if e["name"] == S + "ate_individual" for line in e["columns"]}
    disciplinas = {line.split(" ")[0]: line for e in payload["entities"]
                   if e["name"] == S + "ate_individual_disciplina" for line in e["columns"]}
    assert "ref compuesta cat_item.cat_item_id, junto con disciplina_catalogo" in disciplinas["disciplina_item_id"]
    assert "disciplina_item_id" not in lines                            # CP-05
    assert "Ruta autorizada: ate_individual → caso_ai (clave compuesta caso_id + per_id_persona) → CAF_PERSONA (COLLATE)" \
        in lines["per_id_persona"]


def test_generator_applies_the_overlay_and_the_identity_rule(full):
    from src.agent_generator_langchain import MULTIBASE_SYSTEM_PROMPT, PROMPT_VERSION, SQLQueryGeneratorAgent
    assert PROMPT_VERSION == "5.4.1"
    assert "Que dos columnas compartan nombre o identificador no autoriza un JOIN" in MULTIBASE_SYSTEM_PROMPT
    generator = SQLQueryGeneratorAgent.__new__(SQLQueryGeneratorAgent)
    with_layer = generator.build_multibase_messages("q", full)
    without = generator.build_multibase_messages("q", full, overlay=False)
    assert "sin relación autorizada directa con CAF_PERSONA" in with_layer[1].content
    assert "sin relación autorizada directa con CAF_PERSONA" not in without[1].content
    assert "según indicadores de SIDINACC sin semántica confirmada" in with_layer[0].content
    growth = sum(len(m.content) for m in with_layer) / sum(len(m.content) for m in without)
    assert growth < 1.07, "the overlay must not enlarge the context considerably"
    meta = generator.prompt_metadata()
    assert meta["semantic_overlay"]["overlay"] == "7.2.1-1" and meta["knowledge"]["glossary"] == "7.2.1-1"
