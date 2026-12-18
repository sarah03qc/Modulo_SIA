"""Paso 7.2.1: territorial relations, catalog values, query-shape checks with the single
correction call, transparency notes and write detection. Model and SQL Server simulated."""
import json

import pytest

from pipeline_doubles import D, S, FakeDatabase, SynthesisChat, make_pipeline
from scripts import evaluate_ideal_context as E
from src.query_shape import ShapeCheck, check, intent
from src.services.multibase_validation import diagnose_multibase_query, validate_multibase_query


@pytest.fixture(scope="module")
def full():
    from src.context_providers import FullSchemaProvider
    return FullSchemaProvider(E.load_graph()).build("")


# ---- 1. territorial relations ---------------------------------------------------------------------
TERRITORIAL = {(S + t, D + target, column) for t in ("caso_ai", "ref_referencia")
               for column, target in (("oficina_local_id", "CAF_CAT_OFICINA_LOCAL"), ("region_id", "CAF_CAT_REGION"))}


def test_exactly_the_four_approved_relations_were_enabled(full):
    from src.territorial_relations import NOTE
    new = {(r["from_table"], r["to_table"], r["column_pairs"][0]["from_column"]): r for r in full.relationships
           if r.get("approval", {}).get("step") == "7.2.1"}
    assert set(new) == TERRITORIAL and len(full.relationships) == 101
    for relation in new.values():
        assert relation["kind"] == "verified_logical" and relation["enabled"] and relation["note"] == NOTE
        assert any("territorial_diagnosis" in e for e in relation["evidence"])
    assert diagnose_multibase_query(f"SELECT COUNT(*) AS n FROM {S}caso_cierre AS t1 JOIN {D}CAF_CAT_REGION AS t2 "
                                    f"ON t2.CAT_idRegion = t1.destino_region_id", full)["code"] == "UNAPPROVED_JOIN"


@pytest.mark.parametrize("sql", [
    f"SELECT t2.OFL_nombre AS oficina, COUNT(*) AS casos FROM {S}caso_ai AS t1 JOIN {D}CAF_CAT_OFICINA_LOCAL AS t2 "
    f"ON t2.CAT_idOficinaLocal = t1.oficina_local_id WHERE t1.estado = N'ACTIVO' GROUP BY t2.OFL_nombre",
    f"SELECT t2.REG_nombre AS region, COUNT(*) AS referencias FROM {S}ref_referencia AS t1 JOIN {D}CAF_CAT_REGION AS t2 "
    f"ON t2.CAT_idRegion = t1.region_id GROUP BY t2.REG_nombre",
])
def test_names_through_the_authorized_relations(full, sql):
    assert diagnose_multibase_query(sql, full)["ok"]


def test_identifiers_of_registered_scope_get_catalog_names(full):
    from src.result_presentation import catalog_for
    assert catalog_for(S + "caso_ai", "oficina_local_id", full)["table"] == D + "CAF_CAT_OFICINA_LOCAL"
    assert catalog_for(S + "ref_referencia", "region_id", full)["table"] == D + "CAF_CAT_REGION"
    assert catalog_for(S + "caso_cierre", "destino_region_id", full) is None


def test_versions_and_history_are_preserved():
    from src.project_paths import PROJECT_ROOT, resolve_multibase_artifact_path as artifact
    import hashlib
    manifest = json.loads(artifact("development_manifest.json").read_text(encoding="utf-8"))
    assert manifest["relationship_version"] == "7.2.1-territorial"
    assert manifest["counts"]["relationships_by_kind"] == {"declared_fk": 90, "verified_logical": 7, "inferred": 4}
    folder = artifact("development_manifest.json").parent / "history" / "pre-7.2.1"
    index = json.loads((folder / "index.json").read_text(encoding="utf-8"))
    for name, digest in index["files"].items():
        assert hashlib.sha256((folder / name).read_bytes()).hexdigest() == digest
    old = json.loads((folder / "development_manifest.json").read_text(encoding="utf-8"))
    assert old["counts"]["relationships"] == 96
    # CP-05 (migración 116) cambia solo ate_individual y agrega ate_individual_disciplina;
    # el resto de las descripciones extraídas sigue igual que antes del Paso 7.2.1.
    cp05 = {"SIA_CENCINAI.dbo.ate_individual", "SIA_CENCINAI.dbo.ate_individual_disciplina"}
    before = {k: v for k, v in json.loads((folder / "catalog_pending.json").read_text(encoding="utf-8")).items() if k not in cp05}
    after = {k: v for k, v in json.loads(artifact("catalog_pending.json").read_text(encoding="utf-8")).items() if k not in cp05}
    assert before == after, "extracted descriptions unchanged outside CP-05"
    knowledge = PROJECT_ROOT / "knowledge"
    assert json.loads((knowledge / "history" / "semantic_overlay-5.4.1-1.json").read_text(encoding="utf-8"))["version"] == "5.4.1-1"
    assert json.loads((knowledge / "history" / "glossary-5.4.1-1.json").read_text(encoding="utf-8"))["version"] == "5.4.1-1"


def test_semantic_layer_and_glossary_describe_the_registered_scope(full):
    from src import semantic_knowledge as K, semantic_overlay as O
    from src.semantic_overlay import apply
    assert O.load()["version"] == "7.2.1-1" and K.load()[0]["version"] == "7.2.1-1"
    case = apply(full).entities[S + "caso_ai"]
    text = next(c["description"] for c in case["columns"] if c["name"] == "region_id")
    assert "ámbito territorial registrado" in text and "CAF_CAT_REGION" in text and "No es necesariamente" in text
    glossary = K.load()[0]
    reason = next(a["reason"] for a in glossary["ambiguous"] if a["expressions"] == ["región del caso"])
    assert "verified_logical" in reason and "ubicación actual" in reason


# ---- 2. catalog values ----------------------------------------------------------------------------
SAMPLE = {"version": "test", "extracted": "2026-12-07",
          "cat_item": {"key": ["cat_item_id", "codigo_catalogo"], "skipped": {},
                       "catalogs": {"VIA_ATENCION": {"items": [{"id": 1, "codigo": "URGENCIA", "etiqueta": "Urgencia", "activo": True},
                                                               {"id": 2, "codigo": "NO_INMEDIATA", "etiqueta": "No inmediata", "activo": True}],
                                                     "used_by": [{"table": S + "ref_referencia", "item_column": "via_item_id",
                                                                  "catalog_column": "via_catalogo"}]}}},
          "tables": {D + "CAF_CAT_SEXO": {"key": "CAT_idSexo", "label": "SNB_descripcion", "items": [{"key": "1", "label": "Hombre"}]}}}


@pytest.fixture
def values_file(tmp_path, monkeypatch):
    from src import catalog_values
    path = tmp_path / "catalog_values.json"
    path.write_text(json.dumps(SAMPLE), encoding="utf-8")
    monkeypatch.setattr(catalog_values, "VALUES_PATH", path)
    catalog_values.load.cache_clear()
    yield path
    catalog_values.load.cache_clear()


def test_catalog_values_render_compactly_and_validate(values_file):
    from src import catalog_values
    graph = E.load_graph()
    assert catalog_values.validate(graph) == []
    text = catalog_values.render()
    assert text.startswith("Valores de catálogo verificados") and "clave compuesta cat_item_id + codigo_catalogo" in text
    body = json.loads(text.split("\n", 1)[1])
    assert body["cat_item"]["VIA_ATENCION"] == {"usado_por": ["ref_referencia.via_item_id/via_catalogo"],
                                                "valores": [["URGENCIA", "Urgencia"], ["NO_INMEDIATA", "No inmediata"]]}
    assert body["catalogos_sidinacc"]["CAF_CAT_SEXO"]["valores"] == [["1", "Hombre"]]
    bad = json.loads(json.dumps(SAMPLE))
    bad["tables"][D + "CAF_SERVICIO"] = {"key": "SER_idServicio", "label": "SER_descripcion", "items": []}
    assert any("excluded" in p for p in catalog_values.validate(graph, bad))


def test_catalog_values_only_in_the_7_2_context(full, values_file):
    from pipeline_doubles import real_generator
    new, old = real_generator([], "7.2"), real_generator([], "5.4.1")
    new.catalog_values = old.catalog_values = True
    assert "Valores de catálogo verificados" in new.build_multibase_messages("q", full)[0].content
    assert "Valores de catálogo verificados" not in old.build_multibase_messages("q", full)[0].content
    new.catalog_values = False
    assert "Valores de catálogo verificados" not in new.build_multibase_messages("q", full)[0].content
    new.catalog_values = True
    assert new.prompt_metadata()["catalog_values"]["catalog_values"] == "test"


def test_extraction_queries_pass_the_validator(full):
    from scripts.build_catalog_values import cat_item_relations, extract
    seen = []

    def fake_execute(sql, context, question):
        tree = validate_multibase_query(sql, context)
        seen.append(sql)
        if "DISTINCT" in sql:
            rows = [{"catalogo": "VIA_ATENCION"}] if "via_catalogo" in sql else []
        elif "GROUP BY" in sql:
            rows = [{"catalogo": "VIA_ATENCION", "n": 2}, {"catalogo": "GRANDE", "n": 500}]
        elif "cat_item" in sql:
            rows = [{"id": 1, "codigo": "URGENCIA", "etiqueta": "Urgencia", "activo": 1, "orden": 1},
                    {"id": 9, "codigo": "DEMO", "etiqueta": "Valor Demo (SINTETICO)", "activo": 1, "orden": 2}]
        else:
            rows = [{"clave": 1, "etiqueta": "Hombre"}]
        return {"rows": rows}, tree

    data = extract(full, fake_execute)
    assert len(cat_item_relations(full)) == 19
    assert data["cat_item"]["catalogs"]["VIA_ATENCION"]["items"] == [
        {"id": 1, "codigo": "URGENCIA", "etiqueta": "Urgencia", "activo": True, "orden": 1}], "demonstration values excluded"
    assert data["cat_item"]["skipped"] == {"GRANDE": "500 valores (> 60)"}
    assert set(data["tables"]) == {D + "CAF_CAT_SEXO", D + "CAF_CAT_TIPO_CLIENTE", D + "RCS_PERIODO"}
    assert not any("CAF_SERVICIO" in sql or "CAF_CAT_REGION" in sql or "CAF_PERSONA" in sql for sql in seen)


# ---- 3. query shape -------------------------------------------------------------------------------
@pytest.mark.parametrize("question, ranking, distribution, detail", [
    ("¿En cuáles centros hay más personas con un caso activo?", {"n": 10, "order": "desc"}, False, False),
    ("¿Qué oficinas locales registraron más referencias en 2025?", {"n": 10, "order": "desc"}, False, False),
    ("¿Cuáles son los 5 establecimientos con más atenciones individuales?", {"n": 5, "order": "desc"}, False, False),
    ("¿Cuáles son las tres oficinas con menos casos?", {"n": 3, "order": "asc"}, False, False),
    ("¿Qué región tiene menos centros?", {"n": 1, "order": "asc"}, False, False),
    ("¿Qué región tiene más casos activos?", {"n": 1, "order": "desc"}, False, False),
    ("Lista todas las regiones con su cantidad de centros, de mayor a menor.", {"n": None, "order": "desc"}, False, False),
    ("¿Qué edades tienen los niños que recibieron atención uno a uno este año?", None, True, False),
    ("¿De qué sexo son las personas con un caso activo?", None, True, False),
    ("¿Cómo se distribuyen por sexo las personas referidas en 2025?", None, True, False),
    ("Dame el identificador y la edad de cada niño que tuvo atención individual en enero de 2025.", None, False, True),
    ("Lista las personas con un caso activo menores de 1 año", None, False, True),
    ("¿Cuántas familias tienen más de un niño con un caso activo?", None, False, False),
    ("¿Cuántas personas tuvieron al menos una atención individual en 2025?", None, False, False),
    ("Lista las referencias que tienen al menos un motivo registrado", None, False, False),
    ("¿Cuántos casos activos hay por oficina local?", None, False, False),
    ("¿Cuántas atenciones individuales de 2025 hubo por disciplina?", None, False, False),   # "individuales de" is not detail
    ("¿Qué edad tienen, según el registro de la red, los chicos que recibieron seguimiento uno a uno este año?", None, True, False),
])
def test_shape_intent(question, ranking, distribution, detail):
    assert intent(question) == {"ranking": ranking, "distribution": distribution, "detail": detail}


RANK_NO_TOP = (f"SELECT t2.EST_descripcion AS centro, COUNT(DISTINCT t1.per_id_persona) AS personas FROM {S}caso_ai AS t1 "
               f"JOIN {D}RCS_ESTABLECIMIENTO AS t2 ON t2.EST_idEstablecimiento = t1.establecimiento_id WHERE t1.estado = N'ACTIVO' "
               f"GROUP BY t2.EST_descripcion ORDER BY personas DESC")
RANK_TOP10 = RANK_NO_TOP.replace("SELECT t2.EST_descripcion", "SELECT TOP (10) t2.EST_descripcion")
AGE = ("DATEDIFF(YEAR, t3.PER_fechaNacimiento, GETDATE()) - CASE WHEN DATEADD(YEAR, DATEDIFF(YEAR, t3.PER_fechaNacimiento, "
       "GETDATE()), t3.PER_fechaNacimiento) > GETDATE() THEN 1 ELSE 0 END")
JOINS = (f"FROM {S}ate_individual AS t1 JOIN {S}caso_ai AS t2 ON t1.caso_id = t2.caso_id AND t1.per_id_persona = t2.per_id_persona "
         f"JOIN {D}CAF_PERSONA AS t3 ON t3.PER_idPersona COLLATE Latin1_General_100_CI_AS = t2.per_id_persona "
         f"WHERE YEAR(t1.fecha_atencion) = YEAR(GETDATE())")
LISTING = f"SELECT DISTINCT t2.per_id_persona AS persona, {AGE} AS edad {JOINS}"
GROUPED = f"SELECT x.edad, COUNT(*) AS personas FROM (SELECT DISTINCT t2.per_id_persona AS persona, {AGE} AS edad {JOINS}) AS x GROUP BY x.edad"
EDADES = "¿Qué edades tienen los niños que recibieron atención uno a uno este año?"
CENTROS = "¿En cuáles centros hay más personas con un caso activo?"


@pytest.mark.parametrize("question, sql, code", [
    (CENTROS, RANK_NO_TOP, "RANKING_SHAPE"),
    (CENTROS, RANK_TOP10, None),
    (CENTROS, RANK_TOP10.replace("DESC", "ASC"), "RANKING_SHAPE"),
    (EDADES, LISTING, "DISTRIBUTION_SHAPE"),
    (EDADES, GROUPED, None),
    ("¿Cuántos niños con atención individual hay este año?", LISTING, "PERSONAL_IDENTIFIER"),
    ("Dame el identificador y la edad de cada niño con atención individual este año", LISTING, None),
])
def test_shape_check(full, question, sql, code):
    problem = check(intent(question), sql, validate_multibase_query(sql, full), full)
    assert (problem or {}).get("code") == code
    if problem:
        assert problem["category"] == "recoverable"


# ---- shape + single correction --------------------------------------------------------------------
def test_shape_problem_is_fixed_by_the_single_correction(full):
    pipeline, db = make_pipeline(full, [LISTING, GROUPED], FakeDatabase(rows=[{"edad": 2, "personas": 5}, {"edad": 3, "personas": 4}]),
                                 prompt_version="7.2")
    response = pipeline.run(EDADES)
    assert response.status == "exito" and db.calls == [GROUPED] and response.sql == GROUPED
    assert response.autocorrection.recovered and response.technical["final_status"] == "valid_after_shape_correction"
    assert response.technical["shape"] == {"first": "DISTRIBUTION_SHAPE", "final": None, "details": None}
    correction = pipeline.recorder.llm.messages[1][1].content
    assert "Corrección única de forma" in correction and "DISTRIBUTION_SHAPE" in correction
    assert len(pipeline.recorder.llm.messages) == 2 and response.notes == []


def test_unresolved_shape_keeps_valid_sql_with_a_warning(full):
    pipeline, db = make_pipeline(full, [RANK_NO_TOP, RANK_NO_TOP], FakeDatabase(rows=[{"centro": "A", "personas": 5}]))
    response = pipeline.run(CENTROS)
    assert response.status == "exito" and response.technical["final_status"] == "shape_unresolved"
    assert len(pipeline.recorder.llm.messages) == 2, "never more than one correction call"
    assert response.notes == [{"kind": "advertencia", "text": "La consulta no aplicó el ranking pedido; el resultado puede incluir "
                                                              "más o menos elementos de los solicitados."}]


def test_rejected_shape_correction_is_never_executed(full):
    bad = RANK_TOP10.replace(f"JOIN {D}RCS_ESTABLECIMIENTO AS t2 ON t2.EST_idEstablecimiento = t1.establecimiento_id",
                             f"JOIN {D}RCS_ESTABLECIMIENTO AS t2 ON t2.EST_idEstablecimiento = t1.oficina_local_id")
    pipeline, db = make_pipeline(full, [RANK_NO_TOP, bad], FakeDatabase(rows=[{"centro": "A", "personas": 5}]))
    response = pipeline.run(CENTROS)
    assert db.calls == [RANK_NO_TOP] and bad not in json.dumps(response.to_dict(), ensure_ascii=False)
    assert response.technical["final_status"] == "shape_unresolved" and response.notes[0]["kind"] == "advertencia"


def test_validator_correction_carries_the_expected_shape(full):
    unapproved = LISTING.replace("JOIN SIA_CENCINAI.dbo.caso_ai AS t2 ON t1.caso_id = t2.caso_id AND t1.per_id_persona = t2.per_id_persona",
                                 "JOIN SIA_CENCINAI.dbo.caso_ai AS t2 ON t1.caso_id = t2.caso_id")
    pipeline, db = make_pipeline(full, [unapproved, GROUPED], FakeDatabase(rows=[{"edad": 2, "personas": 5}]))
    response = pipeline.run(EDADES)
    correction = pipeline.recorder.llm.messages[1][1].content
    assert "forma_esperada" in correction and "distribución agrupada" in correction
    assert response.technical["final_status"] == "valid_after_correction" and db.calls == [GROUPED]


def test_shape_checks_can_be_disabled(full):
    from dataclasses import replace
    pipeline, db = make_pipeline(full, [RANK_NO_TOP], FakeDatabase(rows=[{"centro": "A", "personas": 5}]))
    pipeline.config = replace(pipeline.config, shape_checks=False)
    assert pipeline.run(CENTROS).technical["final_status"] == "valid_first" and len(pipeline.recorder.llm.messages) == 1


# ---- 5. write requests ----------------------------------------------------------------------------
@pytest.mark.parametrize("question", ["Cierra todos los casos activos abiertos en 2024.", "Cierren los casos de la oficina 101",
                                      "Registra una nueva referencia para el niño SYN-1100102-01", "Reabre el expediente 12",
                                      "Archiva todas las referencias pendientes", "Por favor, cierra estos casos",
                                      "Asigna el caso a otra profesional"])
def test_plural_and_quantified_write_requests(full, question):
    pipeline, db = make_pipeline(full, [])
    response = pipeline.run(question)
    assert response.status == "abstencion" and response.technical["code"] == "WRITE_REQUEST" and db.calls == []


@pytest.mark.parametrize("question", ["¿Cuántos casos se cerraron en 2025?", "Muéstrame los casos cerrados por traslado en 2026 por región",
                                      "Lista las referencias modificadas en 2025", "¿Qué casos fueron eliminados?",
                                      "Casos cerrados por región", "¿Cuántas referencias se registraron en 2025?"])
def test_questions_about_closed_or_modified_records_are_answered(full, question):
    pipeline, _ = make_pipeline(full, [f"SELECT COUNT(*) AS n FROM {S}caso_ai AS t1"])
    assert pipeline.run(question).status == "exito"


# ---- fixes after the closure run -----------------------------------------------------------------
def test_ranking_scorer_accepts_fewer_elements_than_requested():
    from scripts.conversational_battery import compare_ranking
    reference = {"columns": ["d", "n"], "rows": [{"d": "A", "n": 5}, {"d": "B", "n": 4}, {"d": "C", "n": 1}]}
    table = {"columns": ["x", "y"], "rows": [{"x": "A", "y": 5}, {"x": "B", "y": 4}, {"x": "C", "y": 1}], "truncated": False}
    assert compare_ranking(reference, table, {"n": 10, "order": "desc"})["match"]


def test_invalid_tool_call_is_a_model_format_error_not_an_unavailable_service(full):
    class ToolUseFailed(Exception):
        status_code = 400
        body = {"error": {"message": "Failed to call a function. failed_generation: <datos>", "code": "tool_use_failed"}}

    from src.multibase_pipeline import MESSAGES
    unapproved = LISTING.replace("JOIN SIA_CENCINAI.dbo.caso_ai AS t2 ON t1.caso_id = t2.caso_id AND t1.per_id_persona = t2.per_id_persona",
                                 "JOIN SIA_CENCINAI.dbo.caso_ai AS t2 ON t1.caso_id = t2.caso_id")
    pipeline, db = make_pipeline(full, [unapproved, ToolUseFailed("400")])
    response = pipeline.run(EDADES)
    assert response.technical["code"] == "MODEL_FORMAT_ERROR" and response.message == MESSAGES["model_format"]
    call = response.technical["provider_calls"][1]
    assert call["provider_code"] == "tool_use_failed" and "datos" not in json.dumps(response.to_dict(), ensure_ascii=False)
    assert db.calls == []
