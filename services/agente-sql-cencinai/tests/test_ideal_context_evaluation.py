"""Paso 5.2: deterministic checks of the ideal-context evaluation (no Groq, no SQL Server)."""
import pickle
from pathlib import Path
from types import SimpleNamespace

import pytest

from scripts import evaluate_ideal_context as E

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def graph():
    with (ROOT / "artifacts" / "multibase" / "graph.pkl").open("rb") as handle:
        return pickle.load(handle)


@pytest.fixture(scope="module")
def items():
    return E.definitions()


def messages_for(graph, item):
    from src.agent_generator_langchain import SQLQueryGeneratorAgent
    generator = SQLQueryGeneratorAgent.__new__(SQLQueryGeneratorAgent)
    return generator.build_multibase_messages(item["question"], E.ideal_context(graph, item))


# ---- battery definition ---------------------------------------------------------------------
def test_selection_has_three_sia_three_sidinacc_six_multibase(items):
    by_domain = {d: [i["id"] for i in items if i["domain"] == d] for d in ("SIA", "SIDINACC", "MULTIBASE")}
    assert by_domain == E.SELECTION
    assert {"MB-1", "MB-2", "MB-3"} <= set(by_domain["MULTIBASE"])
    assert {"EV-5", "EV-7", "EV-8"} <= set(by_domain["MULTIBASE"]), "everyday questions failed by the 4.4 explorer"


def test_questions_keep_the_battery_wording(items):
    wording = E.battery_wording()
    assert all(item["question"] == wording[item["id"]] and item["question"] for item in items)


def test_every_question_defines_intent_unit_expectation_references_and_checks(items):
    for item in items:
        assert item["intent"] and item["unit"] and item["expected"] and item["references"]
        assert item["mode"] in ("bag", "set") and item["checks"]["tables"]


def test_definitions_hash_is_stable_and_detects_changes(items):
    assert E.definitions_hash(items) == E.definitions_hash(E.definitions())
    changed = [dict(items[0], references=["SELECT 1"])] + items[1:]
    assert E.definitions_hash(changed) != E.definitions_hash(items)


# ---- ideal contexts -------------------------------------------------------------------------
def test_ideal_contexts_hold_only_the_needed_entities_and_relations(graph, items):
    for item in items:
        context = E.ideal_context(graph, item)
        assert context.strategy == "ideal" and set(context.tables()) == set(item["tables"])
        assert len(context.relationships) == len(item["relations"])
    sid3 = E.ideal_context(graph, next(i for i in items if i["id"] == "SID-3"))
    menor = [r for r in sid3.relationships if r["from_table"].endswith("CAF_MENOR")]
    assert [p["from_column"] for p in menor[0]["column_pairs"]] == ["PER_idPersona"], "the menor, not madre/padre/encargado"
    sia4 = E.ideal_context(graph, next(i for i in items if i["id"] == "SIA-4"))
    assert len(sia4.relationships[0]["column_pairs"]) == 2, "complete composite key"
    ev7 = E.ideal_context(graph, next(i for i in items if i["id"] == "EV-7"))
    assert any(r.get("collation") for r in ev7.relationships)


def test_prompts_never_contain_reference_sql_intent_or_results(graph, items):
    for item in items:
        text = "\n".join(m.content for m in messages_for(graph, item))
        assert not any(reference in text for reference in item["references"])
        assert item["intent"] not in text and item["expected"] not in text and "Intención" not in text


def test_prompts_fit_the_local_budget(graph, items):
    assert max(E.estimate_tokens(messages_for(graph, item)) for item in items) < 6000


def test_references_are_authorized_by_the_validator_with_their_question(graph, items):
    from src.services.multibase_validation import evaluate_multibase_query
    for item in items:
        context = E.ideal_context(graph, item)
        for sql in item["references"]:
            ok, error = evaluate_multibase_query(sql, context, item["question"])
            assert ok, (item["id"], error)


def test_primary_references_satisfy_their_own_structural_checks(items):
    for item in items:
        checks = E.structural_checks(item["references"][0], item["checks"])
        assert all(checks.values()), (item["id"], checks)


# ---- comparison -----------------------------------------------------------------------------
def res(columns, rows, truncated=False):
    return {"columns": columns, "rows": [dict(zip(columns, row)) for row in rows], "truncated": truncated}


def test_comparison_ignores_names_column_order_and_row_order():
    ref = res(["sexo", "n"], [("Hombre", 2), ("Mujer", 1), (None, 3)])
    gen = res(["total", "descripcion"], [(3, None), (1, "Mujer"), (2, "Hombre")])
    out = E.compare_results(ref, gen)
    assert out["match"] and out["mapping"] == {"sexo": "descripcion", "n": "total"} and not out["extra_columns"]


def test_comparison_preserves_duplicates_nulls_and_meaning():
    ref = res(["a", "n"], [("x", 1), ("x", 1), ("y", 2)])
    assert not E.compare_results(ref, res(["a", "n"], [("x", 1), ("y", 2)]))["match"]
    assert not E.compare_results(res(["a"], [(None,)]), res(["a"], [(0,)]))["match"], "NULL is not zero"
    swapped = res(["a", "n"], [("x", 2), ("y", 1)])
    assert not E.compare_results(res(["a", "n"], [("x", 1), ("y", 2)]), swapped)["match"], "values stay with their row"


def test_comparison_allows_extra_columns_and_normalizes_numbers():
    ref = res(["region", "casos"], [("Brunca", 181), ("Central Sur", 240)])
    gen = res(["id", "region", "casos"], [(7, "Central Sur", "240"), (9, "Brunca  ", 181.0)])
    out = E.compare_results(ref, gen)
    assert out["match"] and out["extra_columns"] == ["id"]


def test_set_mode_compares_distinct_values():
    ref = res(["servicio"], [("Leche",), ("Comidas",)])
    gen = res(["servicio", "personas"], [("Comidas", 5), ("Leche", 2)])
    assert E.compare_results(ref, gen, "set")["match"]
    assert not E.compare_results(ref, res(["servicio"], [("Leche",)]), "set")["match"]


def test_truncated_results_are_never_compared():
    out = E.compare_results(res(["a"], [(1,)]), res(["a"], [(1,)], truncated=True))
    assert not out["match"] and out["reason"] == "truncated result"


def test_descending_order_detection():
    assert E.is_descending(res(["n"], [(5,), (3,), (3,)]), "n")
    assert not E.is_descending(res(["n"], [(3,), (5,)]), "n")


# ---- structural checks --------------------------------------------------------------------
def test_structural_checks_detect_wrong_readings(items):
    sid3 = next(i for i in items if i["id"] == "SID-3")
    wrong = sid3["references"][0].replace("COUNT(DISTINCT m.PER_idPersona)", "COUNT(*)")
    assert E.structural_checks(wrong, sid3["checks"])["count_distinct"] is False
    sia5 = next(i for i in items if i["id"] == "SIA-5")
    no_year = sia5["references"][0].split(" AND k.fecha_cierre")[0]
    checks = E.structural_checks(no_year, sia5["checks"])
    assert not checks["filter:fecha_cierre"] and not checks["literal:2025"]
    sia1 = next(i for i in items if i["id"] == "SIA-1")
    assert not E.structural_checks("SELECT COUNT(*) AS n FROM SIA_CENCINAI.dbo.caso_ai AS c", sia1["checks"])["group_by:estado"]


# ---- provider pacing and recording ----------------------------------------------------------
def test_pacer_waits_until_the_window_has_room():
    now, slept = [0.0], []
    pacer = E.Pacer(limit=8000, margin=0.9, clock=lambda: now[0], sleep=lambda s: (slept.append(s), now.__setitem__(0, now[0] + s)))
    assert pacer.wait(4000) == 0
    pacer.spend(5000)
    now[0] = 10.0
    assert pacer.wait(4000) == pytest.approx(50.5) and slept == [pytest.approx(50.5)]


def test_recording_llm_keeps_provider_errors_apart_and_redacted(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "gsk_secret")

    class Boom(Exception):
        status_code = 413

    def fail(messages):
        raise Boom("Request too large for gsk_secret")

    recorder = E.RecordingLLM(SimpleNamespace(invoke=fail))
    with pytest.raises(Boom):
        recorder.invoke([])
    call = recorder.calls[0]
    assert call["http_status"] == 413 and "gsk_secret" not in call["error"] and call["error_type"] == "Boom"


class FakeGenerator:
    def __init__(self, recorder, reply):
        self.recorder, self.reply = recorder, reply

    def build_multibase_messages(self, question, context):
        return [SimpleNamespace(content=question)]

    def generate_from_context(self, question, context):
        try:
            self.recorder.invoke([])
        except Exception:
            return {"success": False, "sql": "", "error": "No se pudo generar", "strategy": "ideal"}
        return self.reply


def run_fake(monkeypatch, graph, items, reply, invoke, qid="SIA-1", result=None):
    item = next(i for i in items if i["id"] == qid)
    monkeypatch.setattr(E, "_execute", lambda sql, context, question: result)
    recorder = E.RecordingLLM(SimpleNamespace(invoke=invoke))
    references = [{"index": 0, "status": "ok", **res(["estado", "casos"], [("ACTIVO", 3), ("CERRADO", 2)])}]
    pacer = E.Pacer(clock=lambda: 0.0, sleep=lambda s: None)
    return E.evaluate_one(graph, item, references, FakeGenerator(recorder, reply), recorder, pacer)


def usage_reply(messages):
    return SimpleNamespace(usage_metadata={"input_tokens": 900, "output_tokens": 100, "total_tokens": 1000})


def test_correct_generation_is_accurate(monkeypatch, graph, items):
    sql = items[0]["references"][0]
    row = run_fake(monkeypatch, graph, items, {"success": True, "sql": sql, "error": ""}, usage_reply,
                   result=res(["e", "n"], [("CERRADO", 2), ("ACTIVO", 3)]) | {"row_count": 2, "elapsed_ms": 1})
    assert row["validated"] and row["executed"] and row["execution_accuracy"] and row["correct_automatic"]
    assert row["provisional_error_origin"] is None and row["usage"]["total_tokens"] == 1000
    assert not row["prompt_contains_reference"]


def test_provider_errors_are_not_model_errors(monkeypatch, graph, items):
    class RateLimit(Exception):
        status_code = 429

    def fail(messages):
        raise RateLimit("rate limit")

    row = run_fake(monkeypatch, graph, items, None, fail)
    assert row["provider"]["error"] and row["provisional_error_origin"] == "proveedor"
    assert E.metrics([row])["excluding_provider_errors"]["generated"]["total"] == 0


def test_rejected_and_inaccurate_generations_are_classified(monkeypatch, graph, items):
    unsafe = {"success": True, "sql": "SELECT c.estado FROM SIA_CENCINAI.dbo.caso_ai AS c, SIA_CENCINAI.dbo.caso_ai AS d", "error": ""}
    row = run_fake(monkeypatch, graph, items, unsafe, usage_reply)
    assert not row["validated"] and not row["executed"] and row["provisional_error_origin"] == "generacion_sql"
    wrong = {"success": True, "sql": items[0]["references"][0], "error": ""}
    row = run_fake(monkeypatch, graph, items, wrong, usage_reply,
                   result=res(["e", "n"], [("ACTIVO", 5)]) | {"row_count": 1, "elapsed_ms": 1})
    assert row["executed"] and not row["execution_accuracy"] and row["provisional_error_origin"] == "interpretacion_semantica"
    declined = {"success": False, "sql": "", "error": "No se puede responder"}
    row = run_fake(monkeypatch, graph, items, declined, usage_reply)
    assert not row["generated"] and row["provisional_error_origin"] == "interpretacion_semantica"


def test_generate_stage_refuses_changed_definitions(monkeypatch, tmp_path):
    import json
    path = tmp_path / "ideal_context_references.json"
    path.write_text(json.dumps({"definitions_sha256": "other", "references": {}}), encoding="utf-8")
    monkeypatch.setenv("SQLSERVER_MAX_ROWS", "200")     # main() raises it; restored after the test
    monkeypatch.setattr(E, "load_graph", lambda: None)
    monkeypatch.setattr("src.project_paths.resolve_results_path", lambda name: tmp_path / name)
    with pytest.raises(SystemExit, match="Definitions changed"):
        E.main(["generate"])
