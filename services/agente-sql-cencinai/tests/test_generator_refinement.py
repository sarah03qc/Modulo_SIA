"""Paso 5.2.1: generator refinement (deterministic; no Groq, no SQL Server)."""
import json
import logging
import pickle
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

import pytest

from scripts import evaluate_generator_refinement as R
from scripts import evaluate_ideal_context as E
from src import semantic_knowledge as K

ROOT = Path(__file__).resolve().parents[1]
S, D = E.S, E.D
QUESTION_IDS = ("SIA-1", "SIA-4", "SIA-5", "SID-3", "SID-4", "SID-5", "MB-1", "MB-2", "MB-3",
                "EV-5", "EV-7", "EV-8", "GR-1", "GR-2", "EV-9", "EV-10")


@pytest.fixture(scope="module")
def graph():
    with (ROOT / "artifacts" / "multibase" / "graph.pkl").open("rb") as handle:
        return pickle.load(handle)


@pytest.fixture(scope="module")
def known():
    return E.definitions()


def generator():
    from src.agent_generator_langchain import SQLQueryGeneratorAgent
    return SQLQueryGeneratorAgent.__new__(SQLQueryGeneratorAgent)


def item(items, qid):
    return next(i for i in items if i["id"] == qid)


# ---- complementary knowledge ----------------------------------------------------------------
def test_knowledge_is_valid_against_the_verified_graph(graph):
    assert K.validate(graph) == []
    glossary, granularity, version = K.load()
    assert version["glossary"] and version["granularity"] and len(version["sha256"]) == 64
    covered = {t for c in glossary["concepts"] for t in c.get("entities", [])}
    for table in (S + "caso_ai", S + "ref_referencia", S + "ate_individual", S + "ate_grupal", D + "RCS_ESTABLECIMIENTO",
                  D + "CAF_PERSONA", D + "CAF_SERVICIO", D + "CAF_EVALUACION_MENOR", D + "CAF_FAMILIA"):
        assert table in covered, f"domain concept missing for {table}"


def test_validation_detects_unknown_elements_and_false_uniqueness(graph):
    glossary, granularity, _ = K.load()
    bad_glossary = dict(glossary, concepts=glossary["concepts"] + [
        {"id": "x", "concept": "x", "entities": [S + "no_existe"], "equivalents": ["x"]}])
    bad_grain = {"entities": {D + "CAF_MENOR": {"row": "x", "units": {"menor": {"column": "PER_idPersona", "unique": True}}},
                              S + "caso_ai": {"row": "x", "units": {"caso": {"column": "no_existe", "unique": True}}}}}
    problems = K.validate(graph, bad_glossary, bad_grain)
    assert any("unknown entity" in p for p in problems)
    assert any("not the primary key" in p for p in problems)
    assert any("unknown column" in p for p in problems)


def test_glossary_separates_clear_contextual_and_ambiguous_without_sql_filters():
    glossary, _, _ = K.load()
    for concept in glossary["concepts"]:
        for expression in concept["equivalents"]:
            assert "=" not in expression and "'" not in expression, "equivalents are not filters"
        for entry in concept.get("context_dependent", []):
            assert entry["expressions"] and entry["reading"]
    assert glossary["ambiguous"] and all(a["reason"] for a in glossary["ambiguous"])
    assert any("activo" in a["expressions"] for a in glossary["ambiguous"])


def test_selection_follows_the_context_entities(graph, known):
    sid3 = K.select(E.ideal_context(graph, item(known, "SID-3")))
    assert sid3["granularidad"][D + "CAF_MENOR"]["se_repite_por"] == ["RCS_idPeriodo"]
    assert "(se repite)" in sid3["granularidad"][D + "CAF_MENOR"]["unidades"]["menor"]
    concepts = {c["concepto"] for c in sid3["glosario"]}
    assert any("Red CEN-CINAI" in c for c in concepts) and any("Atención Interdisciplinaria (A.I.)" in c for c in concepts)
    sia1 = K.select(E.ideal_context(graph, item(known, "SIA-1")))
    assert not any("nutricional" in c["concepto"] for c in sia1["glosario"])
    assert set(sia1["granularidad"]) == {S + "caso_ai"}


def test_selection_rejects_grain_columns_absent_from_the_context(graph, known, monkeypatch):
    context = E.ideal_context(graph, item(known, "SIA-1"))
    glossary, granularity, version = K.load()
    broken = {"entities": {S + "caso_ai": {"row": "x", "units": {"caso": {"column": "fantasma", "unique": True}}}}}
    monkeypatch.setattr(K, "load", lambda: (glossary, broken, version))
    with pytest.raises(K.KnowledgeError):
        K.select(context)


# ---- generator prompt -----------------------------------------------------------------------
def test_prompt_sets_safe_aliases_count_unit_and_abstention(graph, known):
    from src.agent_generator_langchain import MULTIBASE_SYSTEM_PROMPT, PROMPT_VERSION
    assert PROMPT_VERSION >= "5.2.1"      # later versions keep these rules (Paso 5.3.1)
    assert "t1, t2, t3" in MULTIBASE_SYSTEM_PROMPT and "palabras reservadas" in MULTIBASE_SYSTEM_PROMPT
    assert "No uses COUNT(DISTINCT) por costumbre" in MULTIBASE_SYSTEM_PROMPT
    assert "Una diferencia de vocabulario" in MULTIBASE_SYSTEM_PROMPT and "ambigüedad real" in MULTIBASE_SYSTEM_PROMPT
    messages = generator().build_multibase_messages("q", E.ideal_context(graph, item(known, "EV-7")))
    assert "Conocimiento complementario" in messages[0].content and "seguimiento uno a uno" in messages[0].content
    plain = generator().build_multibase_messages("q", E.ideal_context(graph, item(known, "EV-7")), knowledge=False)
    assert "Conocimiento complementario" not in plain[0].content
    assert json.loads(messages[1].content.split("):\n", 1)[1]), "human message keeps the context JSON"


def test_prompt_metadata_records_prompt_and_knowledge_versions():
    from src.agent_generator_langchain import PROMPT_VERSION
    meta = generator().prompt_metadata()
    assert meta["prompt_version"] == PROMPT_VERSION and meta["knowledge"]["sha256"] == K.load()[2]["sha256"]


def test_no_question_specific_exceptions():
    texts = [(ROOT / p).read_text(encoding="utf-8") for p in
             ("src/agent_generator_langchain.py", "src/semantic_knowledge.py", "knowledge/glossary.json", "knowledge/granularity.json")]
    for qid in QUESTION_IDS:
        assert not any(f'"{qid}"' in t or f"'{qid}'" in t for t in texts), qid


def test_all_prompts_fit_the_local_budget(graph, known):
    for q in known + R.new_definitions():
        messages = generator().build_multibase_messages(q["question"], E.ideal_context(graph, q))
        assert E.estimate_tokens(messages) < 6000, q["id"]
        assert not any(ref in m.content for ref in q["references"] for m in messages)


# ---- SQL Server diagnostics -----------------------------------------------------------------
def test_error_number_extraction():
    from src.db import sql_error_number
    assert sql_error_number(SimpleNamespace(args=(156, b"Incorrect syntax"))) == 156
    assert sql_error_number(SimpleNamespace(args=(((20009, b"unreachable"),),))) == 20009
    assert sql_error_number(SimpleNamespace(number=208, args=())) == 208
    assert sql_error_number(SimpleNamespace(args=("text",))) is None


def test_connection_keeps_the_number_locally_but_not_the_server_message(monkeypatch, caplog):
    import pymssql
    import src.db as db

    class Conn:
        def rollback(self):
            pass

        def close(self):
            pass

    monkeypatch.setenv("SQLSERVER_USER", "cencinai_reader")
    monkeypatch.setenv("SQLSERVER_PASSWORD", "x")
    monkeypatch.setattr(db.pymssql, "connect", lambda **kwargs: Conn())
    caplog.set_level(logging.WARNING, logger="src.db")
    with pytest.raises(db.DatabaseError) as info:
        with db.connection():
            raise pymssql.ProgrammingError(156, b"Incorrect syntax near the keyword 'of' secreto_tabla")
    error = info.value
    assert error.sql_error_number == 156 and error.category == "syntax"
    assert "secreto_tabla" not in str(error) and "of" not in str(error).split()
    assert "156" in caplog.text and "secreto_tabla" not in caplog.text


# ---- evaluator fixes and rescoring ----------------------------------------------------------
def test_unicode_literals_are_recognized():
    checks = E.structural_checks(f"SELECT COUNT(*) AS n FROM {S}caso_cierre AS t1 WHERE t1.motivo_codigo = N'TRASLADO'",
                                 {"literals": ["TRASLADO"]})
    assert checks["literal:TRASLADO"]


def test_literal_alternatives_count_distinct_lists_and_exists():
    sql = f"SELECT COUNT(*) AS n FROM {S}caso_ai AS t1 WHERE t1.estado <> 'CERRADO'"
    assert E.structural_checks(sql, {"literals": [["ACTIVO", "CERRADO"]]})["literal:ACTIVO|CERRADO"]
    gr2 = item(R.new_definitions(), "GR-2")
    assert all(E.structural_checks(gr2["references"][1], gr2["checks"]).values()), "EXISTS form accepted"
    wrong = gr2["references"][0].replace("COUNT(DISTINCT c.per_id_persona)", "COUNT(*)")
    assert not E.structural_checks(wrong, gr2["checks"])["count_distinct"]


def test_rescore_keeps_original_metrics_and_only_reclassifies_checks(known):
    sql = f"SELECT COUNT(DISTINCT cc.caso_id) AS total FROM {S}caso_cierre AS cc WHERE cc.motivo_codigo = N'TRASLADO' AND YEAR(cc.fecha_cierre) = 2025"
    row = {"id": "SIA-5", "domain": "SIA", "generated": True, "validated": True, "executed": True, "execution_accuracy": True,
           "sql": sql, "provider": {"error": False}, "usage": {}, "generation_seconds": 1, "quota_wait_seconds": 0,
           "structural_checks": {"literal:TRASLADO": False}, "correct_automatic": False, "provisional_error_origin": "x"}
    report = {"rows": [row], "metrics": {"marker": "original"}}
    out = R.rescore(report, known)
    assert out["original_metrics"] == {"marker": "original"} and out["no_new_llm_calls"]
    assert out["rows"][0]["correct_automatic"] and out["changes"][0]["correct_automatic"] == [False, True]


def test_known_definitions_hash_is_preserved(known):
    path = ROOT / "results" / "ideal_context_evaluation.json"
    if not path.exists():
        pytest.skip("Paso 5.2 results not present")
    assert json.loads(path.read_text(encoding="utf-8"))["definitions_sha256"] == E.definitions_hash(known)


def test_alias_rename_changes_only_aliases():
    import sqlglot
    sql = (f"SELECT rg.REG_nombre AS region_nombre, COUNT(DISTINCT ca.caso_id) AS total FROM {S}caso_ai AS ca "
           f"JOIN {D}RCS_ESTABLECIMIENTO AS es ON es.EST_idEstablecimiento = ca.establecimiento_id "
           f"JOIN {D}CAF_CAT_OFICINA_LOCAL AS of ON of.CAT_idOficinaLocal = es.CAT_idOficinaLocal "
           f"JOIN {D}CAF_CAT_REGION AS rg ON rg.CAT_idRegion = of.CAT_idRegion GROUP BY rg.REG_nombre")
    variant = R.rename_aliases(sql, {"of": "ofl"})
    import re
    assert variant.count("ofl") == 3 and not re.search(r"\bof\b", variant) and "AS region_nombre" in variant
    assert sqlglot.parse_one(variant, read="tsql").sql() == sqlglot.parse_one(sql.replace(" of", " ofl").replace("of.", "ofl."), read="tsql").sql()


# ---- new control questions ------------------------------------------------------------------
def test_new_questions_are_two_granularity_and_two_everyday(known):
    new = R.new_definitions()
    assert sorted(q["kind"] for q in new) == ["cotidiana", "cotidiana", "granularidad", "granularidad"]
    assert not {q["id"] for q in new} & {q["id"] for q in known}
    assert not {q["question"] for q in new} & {q["question"] for q in known}
    for q in new:
        assert q["intent"] and q["unit"] and q["expected"] and q["references"] and q["checks"]["tables"]


def test_new_references_validate_and_satisfy_their_checks(graph):
    from src.services.multibase_validation import evaluate_multibase_query
    for q in R.new_definitions():
        context = E.ideal_context(graph, q)
        for sql in q["references"]:
            ok, error = evaluate_multibase_query(sql, context, q["question"])
            assert ok, (q["id"], error)
        assert all(E.structural_checks(q["references"][0], q["checks"]).values()), q["id"]


def test_new_definitions_hash_is_frozen():
    a, b = R.new_definitions(), R.new_definitions()
    assert E.definitions_hash(a) == E.definitions_hash(b)
    changed = [dict(a[0], question="otra")] + a[1:]
    assert E.definitions_hash(changed) != E.definitions_hash(a)
