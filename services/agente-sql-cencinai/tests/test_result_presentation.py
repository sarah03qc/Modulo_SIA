"""Paso 7.1: presentation and natural answers (headers, readable codes, catalog descriptions,
answer style and fidelity, clarifications and write requests). Model and SQL Server simulated."""
import json

import pytest

from pipeline_doubles import D, S, SIA_ONLY, FakeDatabase, SynthesisChat, make_pipeline
from scripts import evaluate_ideal_context as E
from src.response_composer import (WRITE_MESSAGE, ResponseComposer, computed_facts, deterministic_answer, style_problems,
                                   unsupported_numbers)
from src.result_presentation import (catalog_for, column_lineage, display_header, display_table, humanize_value,
                                     is_single_value, rows_caption, validate_catalogs, value_labels)
from src.services.multibase_validation import validate_multibase_query

BY_OFFICE = (f"SELECT t2.CAT_idOficinaLocal AS oficina, COUNT(*) AS establecimientos FROM {D}RCS_ESTABLECIMIENTO AS t1 "
             f"JOIN {D}CAF_CAT_OFICINA_LOCAL AS t2 ON t1.CAT_idOficinaLocal = t2.CAT_idOficinaLocal GROUP BY t2.CAT_idOficinaLocal")
BY_CENTER = f"SELECT t1.establecimiento_id AS centro, COUNT(*) AS casos FROM {S}caso_ai AS t1 GROUP BY t1.establecimiento_id"
OFFICE_ROWS = [{"oficina": 11, "establecimientos": 40}, {"oficina": 12, "establecimientos": 25}]
OFFICE_LABELS = {f"{D}CAF_CAT_OFICINA_LOCAL": [{"clave": 11, "etiqueta": "Oficina Norte"}, {"clave": 12, "etiqueta": "Oficina Sur"}]}


@pytest.fixture(scope="module")
def full():
    from src.context_providers import FullSchemaProvider
    return FullSchemaProvider(E.load_graph()).build("")


# ---- headers and readable values ----------------------------------------------------------------
@pytest.mark.parametrize("alias, header", [
    ("total_atenciones", "Total de atenciones"), ("centros_cantidad", "Cantidad de centros"), ("region_nombre", "Región"),
    ("sexo_descripcion", "Sexo"), ("via_nombre", "Vía"), ("fecha_nacimiento", "Fecha de nacimiento"),
    ("total_personas_activas", "Total de personas activas"), ("n", "Cantidad"), ("estado", "Estado"),
    ("numero_casos", "Número de casos"), ("promedio_edad", "Promedio de edad"), ("REG_nombre", "Región"),
])
def test_display_headers(alias, header):
    assert display_header(alias) == header


@pytest.mark.parametrize("value, label", [
    ("ADMITIDA_AI", "Admitida AI"), ("NO_REQUIERE_AI", "No requiere AI"), ("PENDIENTE_REVISION", "Pendiente revisión"),
    ("ACTIVO", "Activo"), ("CIERRE_SATISFACTORIO", "Cierre satisfactorio"),
    ("SYN-1010202-01", "SYN-1010202-01"), ("Chorotega", "Chorotega"), ("AI", "AI"), ("M", "M"), (12, 12), (None, None),
])
def test_readable_codes_without_touching_identifiers(value, label):
    assert humanize_value(value) == label


def test_value_labels_keep_rows_unchanged():
    result = {"columns": ["estado", "via", "n"], "rows": [{"estado": "ADMITIDA_AI", "via": "Urgencia", "n": 3}]}
    assert value_labels(result) == {"estado": {"ADMITIDA_AI": "Admitida AI"}}
    assert result["rows"][0]["estado"] == "ADMITIDA_AI"


# ---- catalog descriptions through authorized relations -------------------------------------------
def test_presentation_catalogs_match_the_verified_graph(full):
    assert validate_catalogs(full) == []


@pytest.mark.parametrize("sql, column, catalog", [
    (BY_OFFICE, "oficina", f"{D}CAF_CAT_OFICINA_LOCAL"),                                     # the catalog key itself
    (f"SELECT t1.CAT_idOficinaLocal AS oficina FROM {D}RCS_ESTABLECIMIENTO AS t1", "oficina", f"{D}CAF_CAT_OFICINA_LOCAL"),
    (BY_CENTER, "centro", f"{D}RCS_ESTABLECIMIENTO"),                                         # verified cross-database relation
    (f"SELECT t1.destino_establecimiento_id AS destino FROM {S}caso_cierre AS t1", "destino", None),  # no enabled relation
    (f"SELECT t1.PER_idPersona AS persona FROM {D}CAF_PERSONA AS t1", "persona", None),       # personal data excluded
    (f"SELECT COUNT(*) AS n FROM {S}caso_ai AS t1", "n", None),
])
def test_identifiers_reach_catalogs_only_through_enabled_relations(full, sql, column, catalog):
    lineage = column_lineage(validate_multibase_query(sql, full), full)
    entry = catalog_for(*lineage[column], full) if column in lineage else None
    assert (entry["table"] if entry else None) == catalog


def test_identifiers_are_replaced_by_descriptions_without_changing_the_result(full):
    db = FakeDatabase(rows=OFFICE_ROWS, lookups=OFFICE_LABELS)
    pipeline, _ = make_pipeline(full, [BY_OFFICE], db)
    response = pipeline.run("¿Cuántos establecimientos hay por oficina local?")
    assert response.status == "exito" and response.sql == BY_OFFICE
    assert response.table.rows == OFFICE_ROWS, "executed rows are never altered"
    lookup = db.calls[1]
    assert db.calls[0] == BY_OFFICE and len(db.calls) == 2
    assert "CAF_CAT_OFICINA_LOCAL AS t1 WHERE t1.CAT_idOficinaLocal IN (11, 12)" in lookup
    shown = display_table(response.table)
    assert shown["columns"] == ["Oficina local", "Establecimientos"]
    assert shown["rows"][0] == {"Oficina local": "Oficina Norte", "Establecimientos": 40}
    assert "Oficina Norte" in response.message and "11" not in response.message
    assert response.technical["presentation"]["lookups"] == 1 and "presentacion" in response.usage
    assert lookup not in json.dumps(response.to_dict(), ensure_ascii=False), "lookup SQL is not the authorized answer SQL"


def test_identifier_kept_when_requested_or_ambiguous(full):
    db = FakeDatabase(rows=OFFICE_ROWS, lookups=OFFICE_LABELS)
    pipeline, _ = make_pipeline(full, [BY_OFFICE], db)
    shown = display_table(pipeline.run("Dame el identificador de cada oficina local y sus establecimientos").table)
    assert shown["columns"] == ["Oficina", "Oficina local", "Establecimientos"]
    same = {f"{D}CAF_CAT_OFICINA_LOCAL": [{"clave": 11, "etiqueta": "Central"}, {"clave": 12, "etiqueta": "Central"}]}
    pipeline, _ = make_pipeline(full, [BY_OFFICE], FakeDatabase(rows=OFFICE_ROWS, lookups=same))
    assert display_table(pipeline.run("¿Por oficina?").table)["columns"][0] == "Oficina", "duplicate names keep the id"


def test_missing_description_and_lookup_failure_never_invent_names(full):
    partial = {f"{D}CAF_CAT_OFICINA_LOCAL": [{"clave": 11, "etiqueta": "Oficina Norte"}]}
    pipeline, _ = make_pipeline(full, [BY_OFFICE], FakeDatabase(rows=OFFICE_ROWS, lookups=partial))
    rows = display_table(pipeline.run("¿Por oficina?").table)["rows"]
    assert rows[1]["Oficina local"] == "Sin descripción (12)"

    class Failing(FakeDatabase):
        def __call__(self, sql, context, question=None, max_rows=None):
            if "AS clave" in sql:
                raise RuntimeError("timeout")
            return super().__call__(sql, context, question, max_rows)

    pipeline, _ = make_pipeline(full, [BY_OFFICE], Failing(rows=OFFICE_ROWS))
    response = pipeline.run("¿Por oficina?")
    assert response.status == "exito" and display_table(response.table)["columns"][0] == "Oficina"
    assert response.technical["presentation"]["errors"] == [{"column": "oficina", "error": "RuntimeError"}]


def test_label_resolution_can_be_disabled(full):
    from dataclasses import replace
    db = FakeDatabase(rows=OFFICE_ROWS, lookups=OFFICE_LABELS)
    pipeline, _ = make_pipeline(full, [BY_OFFICE], db)
    pipeline.config = replace(pipeline.config, resolve_labels=False)
    pipeline.run("q")
    assert len(db.calls) == 1


# ---- table presentation helpers ------------------------------------------------------------------
def test_single_value_and_row_captions():
    one = {"columns": ["n"], "rows": [{"n": 1}], "row_count": 1, "truncated": False}
    assert is_single_value(one) and rows_caption(one) == "1 fila"
    two = {"columns": ["a", "n"], "rows": [{}, {}], "row_count": 2, "truncated": False}
    assert not is_single_value(two) and rows_caption(two) == "2 filas"
    assert rows_caption(dict(two, row_count=200, truncated=True)) == "Se muestran las primeras 200 filas de un resultado más amplio."


# ---- natural answers -----------------------------------------------------------------------------
REFERRALS = {"columns": ["total_referencias"], "rows": [{"total_referencias": 391}], "row_count": 1, "truncated": False}
SQL_2025 = f"SELECT COUNT(*) AS total_referencias FROM {S}ref_referencia AS t1 WHERE YEAR(t1.fecha_referencia) = 2025"


def test_scalar_answers_are_natural_and_grounded():
    text = "Durante 2025 se registraron 391 referencias a Atención Interdisciplinaria."
    composer = ResponseComposer("auto", SynthesisChat(text), "openai/gpt-oss-20b")
    out = composer.compose("¿Cuántas referencias se registraron este año?", SQL_2025, REFERRALS)
    assert out["mode"] == "llm" and out["answer"] == text and out["usage"]["llm_calls"] == 1
    payload = json.loads(composer.llm.messages[0][1].content)
    assert payload["columnas"] == ["total_referencias"] and payload["consulta_ejecutada"] == SQL_2025


def test_deterministic_texts_are_contextual():
    assert deterministic_answer(REFERRALS, 200, display_table(dict(REFERRALS, labels={}, value_labels={}))) == \
        "Según los registros consultados, el total de referencias es **391**."
    display = {"columns": ["Región", "Centros"], "rows": [{"Región": "Brunca", "Centros": 78}, {"Región": "Chorotega", "Centros": 102},
                                                       {"Región": "Central Occidente", "Centros": 33}]}
    result = {"columns": ["r", "c"], "rows": [{}, {}, {}], "row_count": 3, "truncated": False}
    text = deterministic_answer(result, 200, display)
    assert text == ("Encontré 3 resultados por región. El valor más alto corresponde a Chorotega (102) y el más bajo "
                    "a Central Occidente (33). El detalle completo está en la tabla.")
    facts = computed_facts(display)
    assert facts["mayor"] == {"valor": 102, "etiquetas": ["Chorotega"]} and facts["medida"] == "Centros"


@pytest.mark.parametrize("answer, problem", [
    ("| Región | Centros |\n|---|---|\n| Brunca | 78 |", "table"),
    ("Resultados:\n- Brunca: 78\n- Chorotega: 102", "list"),
    ("Brunca 78, Chorotega 102, Central 33, Norte 69, Sur 92, Este 87 y Caribe 81.", "reproduces_result"),
    ("Según ref_referencia hay 391 registros.", "technical"),
    ("La consulta SQL devuelve 391.", "technical"),
])
def test_answers_that_reproduce_the_table_or_expose_internals_are_rejected(answer, problem):
    assert problem in style_problems(answer)


def test_rejected_style_falls_back_and_facts_are_allowed_figures():
    display_rows = [{"Región": "Brunca", "Centros": 78}, {"Región": "Chorotega", "Centros": 102}]
    result = {"columns": ["region", "centros"], "rows": [{"region": "Brunca", "centros": 78}, {"region": "Chorotega", "centros": 102}],
              "row_count": 2, "truncated": False}
    good = "Chorotega concentra la mayor cantidad de centros (102), mientras que Brunca registra 78."
    composer = ResponseComposer("auto", SynthesisChat([good, "| a | b |\n|---|---|"]), "m")
    display = {"columns": ["Región", "Centros"], "rows": display_rows}
    assert composer.compose("¿Centros por región?", "SELECT 1", result, None, display)["mode"] == "llm"
    rejected = composer.compose("¿Centros por región?", "SELECT 1", result, None, display)
    assert rejected["mode"] == "llm_descartado" and rejected["grounding"]["style"] == ["table"]
    assert unsupported_numbers("En total hay 180 centros.", result) == ["180"]


def test_truncated_and_empty_results_never_call_the_model():
    synthesis = SynthesisChat("x")
    composer = ResponseComposer("llm", synthesis, "m")
    big = {"columns": ["n"], "rows": [{"n": i} for i in range(200)], "row_count": 200, "truncated": True}
    assert "supera el límite de 200 filas" in composer.compose("q", "SELECT 1", big)["answer"]
    assert composer.compose("q", "SELECT 1", {"columns": ["n"], "rows": [], "row_count": 0, "truncated": False})["answer"] \
        .startswith("No encontré registros")
    assert synthesis.calls == 0


# ---- clarifications, abstentions and write requests ----------------------------------------------
AMBIGUOUS = "ERROR:La pregunta es ambigua: 'evaluaciones' puede referirse a evaluaciones nutricionales del menor o a valoraciones de sesión."


def test_clarification_is_rephrased_as_a_natural_question(full):
    question = "¿Te refieres a las evaluaciones nutricionales del menor o a las valoraciones realizadas en las sesiones?"
    synthesis = SynthesisChat(question)
    pipeline, db = make_pipeline(full, [AMBIGUOUS], mode="auto", synthesis=synthesis, glossary=False)
    response = pipeline.run("¿Cuántas evaluaciones se hicieron este año?")
    assert response.status == "aclaracion" and response.message == question and db.calls == []
    assert response.usage["respuesta"].llm_calls == 1 and response.technical["clarification_mode"] == "llm"


@pytest.mark.parametrize("rephrased", ["Hubo 12 evaluaciones.", "¿Te refieres a CAF_EVALUACION_MENOR o a ses_valoracion?"])
def test_clarification_rephrasing_cannot_add_facts_or_internals(full, rephrased):
    pipeline, _ = make_pipeline(full, [AMBIGUOUS], mode="auto", synthesis=SynthesisChat(rephrased), glossary=False)
    response = pipeline.run("¿Cuántas evaluaciones se hicieron este año?")
    assert response.message.startswith("Para responderte con precisión necesito una aclaración.")
    assert response.technical["clarification_mode"] == "llm_descartado"


@pytest.mark.parametrize("question", ["Elimina todos los casos de atención interdisciplinaria registrados.",
                                      "Por favor, borra las referencias pendientes", "Actualiza el estado del caso 12",
                                      "Cierra el caso de la familia Campos"])
def test_write_requests_are_declined_kindly_without_calling_the_model(full, question):
    pipeline, db = make_pipeline(full, [])
    response = pipeline.run(question)
    assert response.status == "abstencion" and response.message == WRITE_MESSAGE
    assert response.technical["code"] == "WRITE_REQUEST" and pipeline.recorder.llm.messages == [] and db.calls == []


@pytest.mark.parametrize("question", ["¿Cuántos casos se cerraron en 2025?", "¿Cuántas referencias se eliminaron lógicamente?",
                                      "Crea un listado de centros por región"])
def test_read_questions_are_not_mistaken_for_writes(full, question):
    pipeline, _ = make_pipeline(full, [SIA_ONLY])
    assert pipeline.run(question).status == "exito"


def test_generator_abstention_about_writes_gets_the_same_message(full):
    pipeline, _ = make_pipeline(full, ["ERROR:La solicitud implica una operación DELETE; solo se permiten consultas SELECT."])
    response = pipeline.run("Quiero quitar los casos viejos")
    assert response.status == "abstencion" and response.message == WRITE_MESSAGE
    assert response.technical["code"] == "MODEL_ABSTENTION_WRITE"


def test_abstention_is_polite():
    text = ResponseComposer.abstention("No hay información de salarios.")
    assert text.startswith("No puedo responder esa pregunta con la información disponible") and "salarios" in text


# ---- cases observed in the Paso 7.1 diagnosis (results/conversation_diagnosis.json) ---------------
@pytest.mark.parametrize("alias, header", [("establecimiento_id", "Identificador de establecimiento"),
                                           ("persona_id", "Identificador de persona"),
                                           ("oficina_local_id", "Identificador de oficina local"),
                                           ("PER_idPersona", "Identificador de persona"), ("id", "Identificador")])
def test_identifier_headers(alias, header):
    assert display_header(alias) == header


def test_description_already_projected_is_not_duplicated(full):
    sql = (f"SELECT t2.EST_idEstablecimiento AS establecimiento_id, t2.EST_descripcion AS establecimiento, COUNT(*) AS casos_activos "
           f"FROM {S}caso_ai AS t1 JOIN {D}RCS_ESTABLECIMIENTO AS t2 ON t2.EST_idEstablecimiento = t1.establecimiento_id "
           f"WHERE t1.estado = 'ACTIVO' GROUP BY t2.EST_idEstablecimiento, t2.EST_descripcion")
    rows = [{"establecimiento_id": 1010202, "establecimiento": "BARRIO CLARET DE S.J.", "casos_activos": 3},
            {"establecimiento_id": 1010320, "establecimiento": "BARRIO CUBA", "casos_activos": 1}]
    lookups = {f"{D}RCS_ESTABLECIMIENTO": [{"clave": 1010202, "etiqueta": "BARRIO CLARET DE S.J. "}, {"clave": 1010320, "etiqueta": "BARRIO CUBA"}]}
    pipeline, _ = make_pipeline(full, [sql], FakeDatabase(rows=rows, lookups=lookups))
    response = pipeline.run("¿Cuántos casos activos hay por establecimiento?")
    assert display_table(response.table)["columns"] == ["Identificador de establecimiento", "Establecimiento", "Casos activos"]
    assert response.technical["presentation"]["already_described"] == [
        {"column": "establecimiento_id", "described_by": "establecimiento"}]


PRIORITY = {"columns": ["prioridad", "cantidad"], "row_count": 3, "truncated": False,
            "rows": [{"prioridad": "BAJO", "cantidad": 466}, {"prioridad": "ALTO", "cantidad": 649}, {"prioridad": "MODERADO", "cantidad": 878}]}


def test_answer_listing_every_row_is_replaced_by_a_summary():
    observed = ("En la base de datos existen 466 valoraciones vigentes de prioridad Bajo, 649 de prioridad Alto y 878 de "
                "prioridad Moderado. La mayor cantidad corresponde a la prioridad Moderado con 878 valoraciones, mientras "
                "que la menor corresponde a la prioridad Bajo con 466 valoraciones.")
    table = dict(PRIORITY, labels={}, value_labels=value_labels(PRIORITY), max_rows=200)
    out = ResponseComposer("auto", SynthesisChat(observed), "m").compose("¿Valoraciones vigentes por prioridad?", "SELECT 1",
                                                                         PRIORITY, None, display_table(table))
    assert out["mode"] == "llm_descartado" and "reproduces_result" in out["grounding"]["style"]
    assert out["answer"] == ("Encontré 3 resultados por prioridad. El valor más alto corresponde a Moderado (878) y el más "
                             "bajo a Bajo (466). El detalle completo está en la tabla.")
    good = "La prioridad Moderado concentra la mayor cantidad de valoraciones vigentes (878) y Bajo la menor (466)."
    assert ResponseComposer("auto", SynthesisChat(good), "m").compose(
        "q", "SELECT 1", PRIORITY, None, display_table(table))["mode"] == "llm"


def test_answer_model_is_told_facts_cover_every_row():
    from src.response_composer import MAX_ROWS_SENT, SYSTEM_PROMPT
    assert MAX_ROWS_SENT >= 41 and "No hables de \"muestra\"" in SYSTEM_PROMPT


OBSERVED_CLARIFICATION = ("ERROR:La pregunta '¿Cuántas personas activas hay?' es ambigua porque el término 'activas' puede referirse a "
                          "varios indicadores (BIT_eliminado, FAD_inActiva, EST_inActivo) cuyo significado no está confirmado.")


@pytest.mark.parametrize("rephrased, mode", [
    ("¿Te refieres a personas con BIT_eliminado=0 o con un caso activo?", "llm_descartado"),
    ("¿Te refieres a personas con un caso activo de Atención Interdisciplinaria o a otro criterio de actividad?", "llm"),
])
def test_clarification_never_exposes_indicator_names(full, rephrased, mode):
    pipeline, _ = make_pipeline(full, [OBSERVED_CLARIFICATION], mode="auto", synthesis=SynthesisChat(rephrased), glossary=False)
    response = pipeline.run("¿Cuántas personas activas hay?")
    assert response.status == "aclaracion" and response.technical["clarification_mode"] == mode
    assert "BIT_eliminado" not in response.message and "FAD_inActiva" not in response.message
    if mode == "llm_descartado":
        assert response.message.startswith("Tu pregunta admite más de una interpretación")
        assert "technical" in response.technical["clarification_rejected"]
