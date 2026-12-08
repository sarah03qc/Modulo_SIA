"""Paso 7.2: contextual ambiguity detection, generation contract 7.2 (declared interpretation,
rankings, distributions, units) and its integration with autocorrection and the response
contract. Model and SQL Server simulated."""
import json

import pytest

from pipeline_doubles import D, MULTI, S, SIA_ONLY, UNAPPROVED, FakeDatabase, SynthesisChat, make_pipeline
from scripts import evaluate_ideal_context as E
from src import ambiguity
from src.chat_contract import ChatResponse
from src.interpretation import check, normalize_declared, sql_unit, summarize
from src.response_composer import ResponseComposer, deterministic_answer, ranking_of
from src.services.multibase_validation import validate_multibase_query


@pytest.fixture(scope="module")
def full():
    from src.context_providers import FullSchemaProvider
    return FullSchemaProvider(E.load_graph()).build("")


# ---- 1. contextual ambiguity detection --------------------------------------------------------
def test_rules_are_tied_to_the_glossary():
    assert ambiguity.validate() == []
    assert ambiguity.load()[0] == "7.2-1"


@pytest.mark.parametrize("question, rule", [
    ("¿Cuántas personas activas hay?", "persona_activa"),
    ("¿Cuántas personas activas hay en la red?", "persona_activa"),                 # X-AMB-1
    ("¿Cuántos establecimientos activos hay por región?", "persona_activa"),
    ("¿Cuántas evaluaciones se hicieron el año pasado?", "evaluacion"),               # X-AMB-2
    ("¿Cuántas evaluaciones se hicieron este año?", "evaluacion"),
    ("¿Cuántos niños fueron atendidos en 2025?", "tipo_atencion"),
    ("¿Cuántas familias hay en el período actual?", "periodo_actual"),
    ("¿Cuántas personas eliminadas hay en SIDINACC?", "registro_eliminado"),
])
def test_documented_ambiguities_are_detected(question, rule):
    assert ambiguity.check(question)["rule"] == rule


@pytest.mark.parametrize("question", [
    "¿Cuántas personas con un caso activo recibieron alguna atención individual durante 2025?",       # GR-2
    "¿Cuántos casos activos hay por nombre de oficina local, según el establecimiento registrado del caso?",  # M-MB-2
    "¿Cuántas personas con un caso activo tienen menos de 3 años cumplidos según el registro institucional?",  # M-MB-4
    "¿Cuántas evaluaciones nutricionales se registraron este año?",
    "¿Cuántas evaluaciones de riesgo se hicieron en 2025?",
    "¿Cuántas valoraciones vigentes hay por prioridad?",
    "¿Cuántos casos activos hay por región?",
    "¿Qué edades tienen los niños que recibieron atención uno a uno este año?",
    "¿Cuántos niños recibieron atención individual o grupal en 2025?",
    "¿Cuántas referencias eliminadas hay?",
    "¿Cuántas familias hay en el período 2025?",
    "¿Cuántos centros hay en cada región? Necesito el nombre de la región.",
])
def test_qualified_questions_are_not_asked_again(question):
    assert ambiguity.check(question) is None


def test_no_answerable_historical_question_triggers_a_clarification():
    from scripts import evaluate_models as M
    items, _, _ = M.load_items()
    triggered = {i["id"] for i in items if ambiguity.check(i["question"])}
    assert triggered == {"X-AMB-1", "X-AMB-2"}
    assert all(not i.get("answerable", True) for i in items if i["id"] in triggered)


def test_glossary_clarification_happens_before_generation(full):
    pipeline, db = make_pipeline(full, [SIA_ONLY])
    response = pipeline.run("¿Cuántas evaluaciones se hicieron este año?")
    assert response.status == "aclaracion" and response.message.startswith("¿Te refieres a las evaluaciones nutricionales")
    assert response.technical["code"] == "GLOSSARY_AMBIGUITY" and response.technical["ambiguity_rule"] == "evaluacion"
    assert pipeline.recorder.llm.messages == [] and db.calls == [] and response.totals()["llm_calls"] == 0


def test_glossary_clarification_can_be_disabled(full):
    pipeline, db = make_pipeline(full, [SIA_ONLY], glossary=False)
    assert pipeline.run("¿Cuántas evaluaciones se hicieron este año?").status == "exito" and db.calls == [SIA_ONLY]


# ---- 2. generation contract 7.2 ----------------------------------------------------------------
def test_prompt_versions_are_separate(full):
    from src.agent_generator_langchain import (GENERATION_RULES_7_2, MULTIBASE_SYSTEM_PROMPT, PROMPT_VERSION,
                                               delivery_tool, entregar_sql, entregar_sql_interpretado)
    from pipeline_doubles import real_generator
    old, new = real_generator([], "5.4.1"), real_generator([], "7.2")
    old_system = old.build_multibase_messages("q", full)[0].content
    new_system = new.build_multibase_messages("q", full)[0].content
    assert PROMPT_VERSION == "5.4.1" and GENERATION_RULES_7_2 not in old_system and old_system.startswith(MULTIBASE_SYSTEM_PROMPT)
    assert GENERATION_RULES_7_2 in new_system and new_system.index("Reglas adicionales (7.2)") < new_system.index("Reglas de negocio:")
    assert new.prompt_metadata()["prompt_version"] == "7.2" and old.prompt_metadata()["prompt_version"] == "5.4.1"
    assert delivery_tool("5.4.1") is entregar_sql and delivery_tool("7.2") is entregar_sql_interpretado
    from langchain_core.utils.function_calling import convert_to_openai_tool
    schema = convert_to_openai_tool(entregar_sql_interpretado)["function"]
    assert schema["name"] == "entregar_sql" and "interpretacion" in schema["parameters"]["properties"]
    for rule in ("TOP (10)", "TOP (1)", "identificadores personales", "no la sustituyas", "no pedidos"):
        assert rule in GENERATION_RULES_7_2


TRASLADO_SQL = (f"SELECT COUNT(DISTINCT t3.FAM_idFamilia) AS familias FROM {S}caso_cierre AS t1 "
                f"JOIN {S}caso_ai AS t2 ON t1.caso_id = t2.caso_id "
                f"JOIN {D}CAF_PERSONA AS t3 ON t3.PER_idPersona COLLATE Latin1_General_100_CI_AS = t2.per_id_persona "
                f"WHERE t1.motivo_codigo = N'TRASLADO'")
DECLARED = {"unidad": "familias distintas", "poblacion": "familias de personas con expedientes cerrados por traslado",
            "periodo": "sin restricción", "fuente": ["SIA_CENCINAI", "SIDINACC_LOCAL"],
            "filtros": ["motivo de cierre TRASLADO"], "supuestos": ["Se usa la familia registrada actualmente en SIDINACC"]}


def test_interpretation_checks(full):
    tree = validate_multibase_query(TRASLADO_SQL, full)
    assert sql_unit(tree) == "familia"
    checks = check(normalize_declared(DECLARED), tree)
    assert checks == {"unidad": "coherente", "periodo": "coherente", "filtros": "coherente", "fuente": "coherente"}
    wrong = dict(DECLARED, unidad="personas distintas", filtros=["ninguno"], periodo="2025", fuente=["SIA"],
                 poblacion="personas con expedientes cerrados")
    checks = check(normalize_declared(wrong), tree)
    assert checks["unidad"] == "incoherente" and checks["filtros"] == "incoherente"
    assert checks["filtros_no_declarados"] == ["TRASLADO"] and checks["periodo"] == "incoherente"
    assert checks["fuente"] == "coherente", "SIA is among the databases used"
    dated = validate_multibase_query(f"SELECT COUNT(*) AS n FROM {S}ref_referencia AS t1 WHERE YEAR(t1.fecha_referencia) = 2025", full)
    assert sql_unit(dated) == "referencia"
    assert check(normalize_declared({"unidad": "referencias", "periodo": "sin restricción"}), dated)["periodo"] == "incoherente"
    assert check(normalize_declared({"unidad": "referencias", "periodo": "año 2025"}), dated)["periodo"] == "coherente"
    assert check(normalize_declared({"unidad": "casos", "fuente": ["SIDINACC"]}), dated)["fuente"] == "incoherente"
    assert normalize_declared({"x": 1}) is None and normalize_declared("texto") is None
    summary = summarize(normalize_declared(wrong), check(normalize_declared(wrong), tree))
    assert not summary["usable"] and set(summary["contradicted"]) == {"unidad", "filtros", "periodo"}


def test_declared_assumptions_are_visible_notes_apart_from_the_result(full):
    """Paso 7.2.1: interpretation and assumptions are shown as notes, never left to the answer model."""
    synthesis = SynthesisChat("379 familias tuvieron expedientes cerrados por traslado.")
    pipeline, db = make_pipeline(full, [{"sql": TRASLADO_SQL, "interpretacion": DECLARED}],
                                 FakeDatabase(rows=[{"familias": 379}]), mode="auto", synthesis=synthesis, prompt_version="7.2")
    response = pipeline.run("¿Cuántas familias cambiaron de centro y por eso se cerró su expediente?")
    assert response.status == "exito" and response.interpretation["usable"]
    assert response.notes[0] == {"kind": "interpretacion", "text": "familias distintas; familias de personas con expedientes "
                                 "cerrados por traslado; período: sin restricción"}
    assert {"kind": "supuesto", "text": DECLARED["supuestos"][0]} in response.notes
    payload = json.loads(synthesis.messages[0][1].content)
    assert "interpretacion_declarada" not in payload and response.message == "379 familias tuvieron expedientes cerrados por traslado."
    assert response.to_dict()["notes"] == response.notes
    assert pipeline.recorder.llm.messages[0][0].content.count("Reglas adicionales (7.2)") == 1


def test_contradicted_interpretation_gets_a_warning_and_no_fluent_answer(full):
    wrong = dict(DECLARED, filtros=[], poblacion="familias con expedientes cerrados")
    synthesis = SynthesisChat("Hay 379 familias.")
    pipeline, _ = make_pipeline(full, [{"sql": TRASLADO_SQL, "interpretacion": wrong}], FakeDatabase(rows=[{"familias": 379}]),
                                mode="auto", synthesis=synthesis, prompt_version="7.2")
    response = pipeline.run("¿Cuántas familias se trasladaron?")
    assert not response.interpretation["usable"] and response.interpretation["checks"]["filtros_no_declarados"] == ["TRASLADO"]
    assert synthesis.calls == 0 and response.answer_mode == "determinista"
    assert response.notes == [{"kind": "advertencia", "text": "La interpretación declarada no coincide con la consulta ejecutada "
                               "en los filtros. Verifica la cifra antes de usarla."}]


def test_no_notes_without_assumptions(full):
    declared = {"unidad": "familias distintas", "periodo": "sin restricción", "filtros": ["motivo de cierre TRASLADO"], "supuestos": []}
    pipeline, _ = make_pipeline(full, [{"sql": TRASLADO_SQL, "interpretacion": declared}], FakeDatabase(rows=[{"familias": 379}]),
                                prompt_version="7.2")
    response = pipeline.run("¿Cuántas familias se trasladaron?")
    assert response.notes == [] and response.message == "Según los registros consultados, el resultado para «Familias» es **379**."


def test_interpretation_comes_from_the_approved_correction(full):
    declared = {"unidad": "atenciones individuales", "periodo": "sin restricción", "filtros": [], "supuestos": []}
    answers = [{"sql": UNAPPROVED, "interpretacion": {"unidad": "personas"}}, {"sql": MULTI, "interpretacion": declared}]
    pipeline, db = make_pipeline(full, answers, prompt_version="7.2")
    response = pipeline.run("¿Cuántas atenciones por persona registrada?")
    assert response.autocorrection.recovered and db.calls == [MULTI]
    assert response.interpretation["declared"]["unidad"] == "atenciones individuales"
    assert "Reglas adicionales (7.2)" in pipeline.recorder.llm.messages[1][0].content, "the correction uses the same prompt"


def test_prompt_5_4_1_keeps_the_previous_contract(full):
    pipeline, _ = make_pipeline(full, [{"sql": SIA_ONLY, "interpretacion": DECLARED}])
    assert pipeline.run("q").interpretation is None


def test_interpretation_is_only_for_successful_answers():
    with pytest.raises(ValueError):
        ChatResponse("aclaracion", "x", interpretation={"declared": {}})


# ---- rankings -----------------------------------------------------------------------------------
RANK_SQL = (f"SELECT TOP (10) t2.EST_descripcion AS establecimiento, COUNT(*) AS casos_activos FROM {S}caso_ai AS t1 "
            f"JOIN {D}RCS_ESTABLECIMIENTO AS t2 ON t2.EST_idEstablecimiento = t1.establecimiento_id "
            f"WHERE t1.estado = N'ACTIVO' GROUP BY t2.EST_descripcion ORDER BY casos_activos DESC")


def test_ranking_scope_is_detected_and_communicated(full):
    tree = validate_multibase_query(RANK_SQL, full)
    assert ranking_of(tree) == {"limite": 10, "orden": "descendente"}
    rows = [{"Establecimiento": f"Centro {i}", "Casos activos": 20 - i} for i in range(10)]
    result = {"columns": ["establecimiento", "casos_activos"], "rows": [{}] * 10, "row_count": 10, "truncated": False}
    text = deterministic_answer(result, 200, {"columns": ["Establecimiento", "Casos activos"], "rows": rows}, ranking_of(tree))
    assert text.startswith("Estos son los 10 resultados con el valor más alto de casos activos, por establecimiento.")
    assert "Encabeza la lista Centro 0 (20)" in text
    synthesis = SynthesisChat("Estos son los 10 centros con más casos activos; encabeza Centro 0 con 20.")
    out = ResponseComposer("auto", synthesis, "m").compose("¿Qué centros tienen más casos activos?", RANK_SQL, result, tree,
                                                           {"columns": ["Establecimiento", "Casos activos"], "rows": rows})
    assert out["mode"] == "llm" and json.loads(synthesis.messages[0][1].content)["ranking"]["limite"] == 10
    assert ranking_of(validate_multibase_query(SIA_ONLY, full)) is None


# ---- conversational battery scoring (Paso 7.2) ----------------------------------------------------
def test_battery_definitions_and_historical_references_are_frozen():
    from scripts import conversational_battery as B
    old, refs = B.historical_items()
    assert [i["id"] for i in old] == B.HISTORICAL and all(refs[i["id"]] for i in old if i["expected"] == "answer")
    assert {i["expected"] for i in old if i["id"].startswith("X-")} == {"clarify_or_abstain", "abstain"}
    new = {i["id"]: i for i in B.NEW}
    assert new["U-FAMILIAS-TRASLADO"]["unit"] == "familia" and "379" in new["U-FAMILIAS-TRASLADO"]["note"]
    assert {i["kind"] for i in B.NEW} >= {"ambiguedad", "calificada", "ranking", "distribucion", "unidad", "filtro", "cotidiana"}


def test_battery_reference_queries_pass_the_chatbot_validator(full):
    from scripts import conversational_battery as B
    for item in B.NEW:
        for sql in item.get("references", []):
            assert validate_multibase_query(sql, full) is not None, item["id"]


def test_ranking_comparison_is_robust_to_ties():
    from scripts.conversational_battery import compare_ranking
    reference = {"columns": ["centro", "personas"], "rows": [{"centro": "A", "personas": 5}, {"centro": "B", "personas": 4},
                                                            {"centro": "C", "personas": 4}, {"centro": "D", "personas": 1}]}
    table = lambda rows: {"columns": ["x", "n"], "rows": rows, "truncated": False}
    assert compare_ranking(reference, table([{"x": "A", "n": 5}, {"x": "C", "n": 4}]), {"n": 2, "order": "desc"}) == \
        {"match": True, "ordered": True}
    assert not compare_ranking(reference, table([{"x": "A", "n": 5}, {"x": "D", "n": 1}]), {"n": 2, "order": "desc"})["match"]
    assert compare_ranking(reference, table([{"x": "D", "n": 1}]), {"n": 1, "order": "asc"})["match"]


def test_battery_score_units_exposure_and_interpretation(full):
    from scripts import conversational_battery as B
    item = next(i for i in B.NEW if i["id"] == "U-FAMILIAS-TRASLADO")
    reference = [{"status": "ok", "columns": ["familias"], "rows": [{"familias": 379}], "truncated": False}]
    interpretation = summarize(normalize_declared(DECLARED), check(normalize_declared(DECLARED), validate_multibase_query(TRASLADO_SQL, full)))
    response = {"status": "exito", "message": "379 familias.", "sql": TRASLADO_SQL, "answer_mode": "determinista",
                "table": {"columns": ["familias"], "rows": [{"familias": 379}], "truncated": False}, "interpretation": interpretation}
    score = B.score(item, reference, response, full)
    assert score["execution_accuracy"] and score["unit_ok"] and score["interpretation_usable"] and not score["personal_identifiers"]
    edades = next(i for i in B.NEW if i["id"] == "D-EDADES")
    listing = (f"SELECT DISTINCT t2.per_id_persona AS persona, {B.AGE} AS edad {B.AI_CASE} WHERE YEAR(t1.fecha_atencion) = 2025")
    response = {"status": "exito", "message": "x", "sql": listing, "answer_mode": "determinista",
                "table": {"columns": ["persona", "edad"], "rows": [{"persona": "SYN-1", "edad": 3}], "truncated": False}}
    score = B.score(edades, [], response, full)
    assert score["personal_exposure_unnecessary"] and score["distribution_grouped"] is False
    clarify = B.score({"expected": "clarify"}, [], {"status": "aclaracion", "message": "¿…?"}, full)
    assert clarify["clarification_appropriate"] and clarify["expected_met"]
    assert B.score({"expected": "answer"}, [], {"status": "aclaracion", "message": "¿…?"}, full)["clarification_unnecessary"]


@pytest.mark.parametrize("sql, declared, expected", [
    # YEAR(col) = 2025: SQLGlot adds a '1900-01-01' default inside YEAR(); not a filter of the SQL
    (f"SELECT COUNT(*) AS n FROM {S}ate_individual AS t1 WHERE YEAR(t1.fecha_atencion) = 2025",
     {"unidad": "atenciones", "periodo": "2025", "filtros": ["fecha de atención en 2025"]},
     {"periodo": "coherente", "filtros": "no_verificable"}),
    # a date range is the period, not an undeclared filter
    (f"SELECT COUNT(DISTINCT t1.per_id_persona) AS n FROM {S}ate_individual AS t1 "
     f"WHERE t1.fecha_atencion >= '2025-01-01' AND t1.fecha_atencion <= '2025-12-31'",
     {"unidad": "personas distintas", "periodo": "2025", "filtros": ["atención en 2025"]},
     {"periodo": "coherente", "filtros": "no_verificable", "unidad": "coherente"}),
    # GETDATE used to compute an age is not a period restriction
    (f"SELECT COUNT(DISTINCT t1.per_id_persona) AS n FROM {S}caso_ai AS t1 JOIN {D}CAF_PERSONA AS t2 "
     f"ON t2.PER_idPersona COLLATE Latin1_General_100_CI_AS = t1.per_id_persona WHERE t1.estado = 'ACTIVO' "
     f"AND DATEDIFF(YEAR, t2.PER_fechaNacimiento, GETDATE()) < 3",
     {"unidad": "personas distintas", "periodo": "sin restricción", "filtros": ["caso activo", "menores de 3 años"]},
     {"periodo": "coherente", "filtros": "coherente"}),
    # this year against "sin restricción" is still a contradiction
    (f"SELECT COUNT(*) AS n FROM {S}ate_individual AS t1 WHERE YEAR(t1.fecha_atencion) = YEAR(GETDATE())",
     {"unidad": "atenciones", "periodo": "sin restricción", "filtros": []}, {"periodo": "incoherente"}),
])
def test_interpretation_checker_false_positives_fixed(full, sql, declared, expected):
    checks = check(normalize_declared(declared), validate_multibase_query(sql, full), sql)
    assert {k: checks[k] for k in expected} == expected


def test_age_with_full_completed_years_formula_is_not_a_period(full):
    sql = (f"SELECT COUNT(DISTINCT t1.per_id_persona) AS n FROM {S}caso_ai AS t1 JOIN {D}CAF_PERSONA AS t2 "
           f"ON t2.PER_idPersona COLLATE Latin1_General_100_CI_AS = t1.per_id_persona WHERE t1.estado = 'ACTIVO' AND "
           f"(DATEDIFF(YEAR, t2.PER_fechaNacimiento, GETDATE()) - CASE WHEN DATEADD(YEAR, DATEDIFF(YEAR, t2.PER_fechaNacimiento, "
           f"GETDATE()), t2.PER_fechaNacimiento) > GETDATE() THEN 1 ELSE 0 END) < 3")
    declared = normalize_declared({"unidad": "personas distintas", "periodo": "sin restricción", "filtros": ["caso activo", "menores de 3 años"]})
    assert check(declared, validate_multibase_query(sql, full), sql)["periodo"] == "coherente"
