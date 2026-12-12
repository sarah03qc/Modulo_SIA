"""Paso 8.2: deterministic visualizations of the Asistente de datos (no LLM, no database).

Selection rules, integrity of the references to table.display, explicit requests, memory preference,
security (personal data, truncation) and the single generation call per turn."""
import json
from dataclasses import replace

import pytest

from pipeline_doubles import D, FakeDatabase, S, make_pipeline
from src import conversation_memory as M
from src import visualization as V

RANK5 = (f"SELECT TOP (5) t1.oficina_local_id AS oficina, COUNT(*) AS casos FROM {S}caso_ai AS t1 "
         f"WHERE t1.estado = N'ACTIVO' GROUP BY t1.oficina_local_id ORDER BY casos DESC")
BY_STATE = f"SELECT t1.estado, COUNT(*) AS casos FROM {S}caso_ai AS t1 GROUP BY t1.estado"
BY_SEX = (f"SELECT t3.CAT_idSexo AS sexo, COUNT(DISTINCT t1.per_id_persona) AS personas FROM {S}caso_ai AS t1 "
          f"JOIN {D}CAF_PERSONA AS t3 ON t3.PER_idPersona COLLATE Latin1_General_100_CI_AS = t1.per_id_persona "
          f"WHERE t1.estado = N'ACTIVO' GROUP BY t3.CAT_idSexo")
BY_MONTH = (f"SELECT MONTH(t1.fecha_atencion) AS mes, COUNT(*) AS atenciones FROM {S}ate_individual AS t1 "
            f"WHERE YEAR(t1.fecha_atencion) = 2025 GROUP BY MONTH(t1.fecha_atencion)")
BY_YEAR_MONTH = (f"SELECT YEAR(t1.fecha_atencion) AS anio, MONTH(t1.fecha_atencion) AS mes, COUNT(*) AS atenciones "
                 f"FROM {S}ate_individual AS t1 GROUP BY YEAR(t1.fecha_atencion), MONTH(t1.fecha_atencion)")
WIDE = (f"SELECT t1.region_id AS region, SUM(CASE WHEN t1.estado = N'ACTIVO' THEN 1 ELSE 0 END) AS activos, "
        f"SUM(CASE WHEN t1.estado = N'CERRADO' THEN 1 ELSE 0 END) AS cerrados FROM {S}caso_ai AS t1 GROUP BY t1.region_id")
MIXED = (f"SELECT t1.region_id AS region, COUNT(*) AS casos, AVG(t1.consecutivo_origen) AS promedio "
         f"FROM {S}caso_ai AS t1 GROUP BY t1.region_id")
LONG = f"SELECT t1.region_id AS region, t1.estado, COUNT(*) AS casos FROM {S}caso_ai AS t1 GROUP BY t1.region_id, t1.estado"
LISTING = f"SELECT t1.caso_id, t1.estado FROM {S}caso_ai AS t1 WHERE t1.estado = N'ACTIVO'"
SCALAR = f"SELECT COUNT(*) AS casos FROM {S}caso_ai AS t1"
BY_OFFICE = (f"SELECT t1.oficina_local_id AS oficina, COUNT(*) AS casos FROM {S}caso_ai AS t1 "
             f"WHERE t1.estado = N'ACTIVO' GROUP BY t1.oficina_local_id")


@pytest.fixture(scope="module")
def full():
    from scripts import evaluate_ideal_context as E
    from src.context_providers import FullSchemaProvider
    return FullSchemaProvider(E.load_graph()).build("")


def run(full, sql, rows, question="¿Cuántos casos hay?", truncated=False, memory=None, labels=False, answers=None):
    pipeline, db = make_pipeline(full, answers or [sql], FakeDatabase(rows=rows, truncated=truncated), prompt_version="7.2")
    pipeline.config = replace(pipeline.config, resolve_labels=labels, memory=True)
    response = pipeline.run(question, memory=memory)
    return response, pipeline, db


def check_integrity(response):
    """Every referenced field exists in table.display, every referenced value is the same number, no row is
    duplicated and no row is omitted silently."""
    public = response.public_dict("produccion")
    spec, display = public["visualization"], public["table"]["display"]
    assert spec["eligible"]
    columns = display["columns"]
    for serie in spec["series"]:
        assert serie["field"] in columns
        for i in spec["row_indices"]:
            value = display["rows"][i][serie["field"]]
            assert value is None or isinstance(value, (int, float))
    if spec["category"]["field"] is not None:
        assert spec["category"]["field"] in columns
    assert len(set(spec["row_indices"])) == len(spec["row_indices"])
    if spec["layout"] != "measures":
        assert sorted(spec["row_indices"]) == list(range(len(display["rows"]))), "no silent omission"
    json.dumps(spec)
    return spec, display


# ---- selection ----------------------------------------------------------------------------------------
def test_scalar_has_no_chart(full):
    response, _, _ = run(full, SCALAR, [{"casos": 7}])
    spec = response.public_dict()["visualization"]
    assert spec == {"version": V.VERSION, "eligible": False, "reason": "SCALAR", "message": None, "requested": None}


def test_ranking_is_horizontal_bars_in_sql_order_without_donut(full):
    rows = [{"oficina": 203, "casos": 42}, {"oficina": 104, "casos": 23}, {"oficina": 105, "casos": 23},
            {"oficina": 501, "casos": 20}, {"oficina": 101, "casos": 18}]
    response, pipeline, _ = run(full, RANK5, rows, "¿Cuáles son las 5 oficinas locales con más casos activos?")
    spec, display = check_integrity(response)
    assert spec["type"] == "bar_h" and spec["alternatives"] == ["bar_h", "bar_v"] and spec["sort"] == "sql"
    assert spec["row_indices"] == [0, 1, 2, 3, 4] and [display["rows"][i]["Casos"] for i in spec["row_indices"]] == [42, 23, 23, 20, 18]
    assert spec["series"][0]["unit"] == "casos" and spec["initial_view"] == "chart"
    assert len(pipeline.recorder.calls) == 1, "no model call for the chart"


def test_exhaustive_distribution_may_be_a_donut(full):
    rows = [{"estado": "ACTIVO", "casos": 797}, {"estado": "CERRADO", "casos": 650}]
    response, _, _ = run(full, BY_STATE, rows, "¿Cómo se distribuyen los casos según su estado?")
    spec, _ = check_integrity(response)
    assert spec["type"] == "donut" and "donut" in spec["alternatives"] and spec["sort"] == "desc"


def test_distinct_counts_never_offer_a_donut_and_an_explicit_donut_is_rejected(full):
    rows = [{"sexo": 1, "personas": 269}, {"sexo": 2, "personas": 300}, {"sexo": 3, "personas": 228}]
    response, _, _ = run(full, BY_SEX, rows, "Mostrame las personas con caso activo por sexo en un gráfico de anillos")
    spec, _ = check_integrity(response)
    assert "donut" not in spec["alternatives"] and spec["type"] == "bar_v"
    assert spec["requested"] == "donut" and spec["requested_rejected"]["type"] == "donut"
    assert "anillos" in spec["requested_rejected"]["message"]


def test_monthly_series_is_a_chronological_line(full):
    rows = [{"mes": 3, "atenciones": 40}, {"mes": 1, "atenciones": 31}, {"mes": 2, "atenciones": 0}]
    response, _, _ = run(full, BY_MONTH, rows, "¿Cuántas atenciones individuales hubo por mes en 2025?")
    spec, display = check_integrity(response)
    assert spec["type"] == "line" and spec["sort"] == "chronological" and spec["row_indices"] == [1, 2, 0]
    assert spec["category"]["labels"] == ["enero", "febrero", "marzo"]
    assert display["rows"][2]["Atenciones"] == 0, "zero kept as zero"
    assert "donut" not in spec["alternatives"]


def test_year_and_month_compose_one_period_axis(full):
    rows = [{"anio": 2025, "mes": 2, "atenciones": 5}, {"anio": 2024, "mes": 12, "atenciones": 7}, {"anio": 2025, "mes": 1, "atenciones": 6}]
    spec, _ = check_integrity(run(full, BY_YEAR_MONTH, rows, "¿Cuántas atenciones hubo por mes?")[0])
    assert spec["type"] == "line" and spec["category"]["labels"] == ["2024-12", "2025-01", "2025-02"]
    assert spec["notes"] == [], "consecutive months: no gap note"
    gaps = [{"anio": 2025, "mes": 3, "atenciones": 62}, {"anio": 2025, "mes": 5, "atenciones": 261}]
    spec, _ = check_integrity(run(full, BY_YEAR_MONTH, gaps, "¿Cuántas atenciones hubo por mes?")[0])
    assert spec["row_indices"] == [0, 1] and any("no se representan como cero" in n for n in spec["notes"])


def test_compatible_measures_are_grouped_and_incompatible_ones_are_not_plotted(full):
    rows = [{"region": 1, "activos": 115, "cerrados": 125}, {"region": 2, "activos": 80, "cerrados": 82}]
    spec, _ = check_integrity(run(full, WIDE, rows, "Compará casos activos y cerrados por región")[0])
    assert spec["type"] == "grouped_v" and len(spec["series"]) == 2 and spec["layout"] == "rows"
    assert spec["title"] == "Activos y cerrados por region" or spec["title"].startswith("Activos y cerrados por")
    mixed = run(full, MIXED, [{"region": 1, "casos": 3, "promedio": 2.5}, {"region": 2, "casos": 4, "promedio": 1.0}])[0]
    assert mixed.visualization["reason"] == "INCOMPATIBLE_UNITS"


def test_long_format_is_pivoted_without_inventing_cells(full):
    rows = [{"region": 1, "estado": "ACTIVO", "casos": 115}, {"region": 1, "estado": "CERRADO", "casos": 125},
            {"region": 2, "estado": "ACTIVO", "casos": 80}]
    spec, _ = check_integrity(run(full, LONG, rows, "Casos por región y estado")[0])
    assert spec["layout"] == "pivot" and spec["series_field"] == "Estado" and spec["series_values"] == ["Activo", "Cerrado"], "display labels, not codes"
    assert spec["category"]["order"] == [1, 2] and "stacked_v" in spec["alternatives"]
    assert spec["row_indices"] == [0, 1, 2], "3 cells only: the missing (2, CERRADO) is not filled with zero"


def test_listing_empty_and_truncated_results_have_no_chart(full):
    assert run(full, LISTING, [{"caso_id": 1, "estado": "ACTIVO"}, {"caso_id": 2, "estado": "ACTIVO"}])[0].visualization["reason"] == "INDIVIDUAL_ROWS"
    assert run(full, BY_STATE, [])[0].visualization["reason"] == "EMPTY"
    truncated = run(full, BY_OFFICE, [{"oficina": i, "casos": i} for i in range(1, 30)], truncated=True)[0].visualization
    assert truncated["reason"] == "TRUNCATED" and truncated["message"], "the reason is visible even without a request"


def test_category_limits_and_requested_scroll(full):
    many = [{"oficina": i, "casos": 100 - i} for i in range(1, 31)]
    assert run(full, BY_OFFICE, many)[0].visualization["reason"] == "TOO_MANY_CATEGORIES"
    spec, _ = check_integrity(run(full, BY_OFFICE, many, "Mostrame los casos activos por oficina en un gráfico")[0])
    assert spec["alternatives"] == ["bar_h"] and any("30 categorías" in n for n in spec["notes"])
    too_many = run(full, BY_OFFICE, [{"oficina": i, "casos": 1} for i in range(1, 70)], "en un gráfico")[0].visualization
    assert too_many["reason"] == "TOO_MANY_CATEGORIES" and "69" in too_many["message"]


def test_missing_values_are_not_zero(full):
    rows = [{"region": 1, "activos": 3, "cerrados": None}, {"region": None, "activos": 2, "cerrados": 1}]
    spec, display = check_integrity(run(full, WIDE, rows, "Activos y cerrados por región")[0])
    assert any("sin dato" in n for n in spec["notes"]) and any(V.NULL_LABEL in n for n in spec["notes"])
    assert display["rows"][0]["Cerrados"] is None


def test_numbers_are_never_reconstructed_from_text(full):
    rows = [{"region": 1, "casos": 3, "promedio": "2.50"}, {"region": 2, "casos": 4, "promedio": "1.00"}]
    response = run(full, f"SELECT t1.region_id AS region, AVG(t1.consecutivo_origen) AS promedio FROM {S}caso_ai AS t1 "
                         f"GROUP BY t1.region_id", [{"region": 1, "promedio": "2.50"}, {"region": 2, "promedio": "1.00"}])[0]
    assert response.visualization["reason"] == "NO_NUMERIC_MEASURE"


def test_personal_data_is_never_charted():
    from src.chat_contract import TableResult
    import sqlglot
    table = TableResult(columns=["estado", "casos"], rows=[{"estado": "A", "casos": 1}, {"estado": "B", "casos": 2}],
                        row_count=2, truncated=False, max_rows=200)
    from src.result_presentation import display_table
    spec = V.build(table=table, display=display_table(table), tree=sqlglot.parse_one(BY_STATE, read="tsql"), exposed=True)
    assert spec["reason"] == "PERSONAL_DATA"


def test_table_request_starts_on_the_table(full):
    rows = [{"estado": "ACTIVO", "casos": 797}, {"estado": "CERRADO", "casos": 650}]
    spec = run(full, BY_STATE, rows, "Mostrame los casos por estado como tabla")[0].visualization
    assert spec["eligible"] and spec["initial_view"] == "table" and spec["requested"] == "table"


def test_catalog_labels_replace_identifiers_in_the_chart(full):
    rows = [{"oficina": 101, "casos": 18}, {"oficina": 102, "casos": 9}]
    pipeline, _ = make_pipeline(full, [BY_OFFICE], FakeDatabase(rows=rows, lookups={f"{D}CAF_CAT_OFICINA_LOCAL": [
        {"clave": 101, "etiqueta": "Hatillo"}, {"clave": 102, "etiqueta": "Ciudad Colón"}]}), prompt_version="7.2")
    response = pipeline.run("¿Cuántos casos activos hay por oficina local?")
    spec, display = check_integrity(response)
    labels = [display["rows"][i][spec["category"]["field"]] for i in spec["row_indices"]]
    assert labels == ["Hatillo", "Ciudad Colón"]


@pytest.mark.parametrize("text, expected", [
    ("Mostrame esos datos en un gráfico de barras", {"chart": True, "type": "bar_h", "table": False}),
    ("Representalo mediante un gráfico de líneas", {"chart": True, "type": "line", "table": False}),
    ("Cambialo a un gráfico de columnas", {"chart": True, "type": "bar_v", "table": False}),
    ("Mostrame la tabla", {"chart": False, "type": None, "table": True}),
    ("¿Cuántos casos activos hay por región?", {"chart": False, "type": None, "table": False}),
    ("¿Cuántas personas tienen tabla de crecimiento?", {"chart": False, "type": None, "table": True}),
])
def test_explicit_request_parsing(text, expected):
    assert V.requested(text) == expected


# ---- memory (Paso 8.1) -------------------------------------------------------------------------------------
def test_requested_type_is_remembered_and_reused_without_tokens(full):
    rows = [{"oficina": 101, "casos": 18}, {"oficina": 102, "casos": 9}, {"oficina": 103, "casos": 4}]
    first = run(full, BY_OFFICE, rows, "Casos activos por oficina en un gráfico de columnas")[0]
    assert first.visualization["type"] == "bar_v" and first.memory["estado"]["presentacion"] == {"tipo": "bar_v"}
    state = dict(first.memory["estado"], turno=1)
    memory = M.parse(json.dumps({"contrato": M.MEMORY_CONTRACT, "estados": [state], "aclaracion": None}))
    assert "presentacion" not in memory.render(512)[0], "the preference never reaches the prompt"
    follow = {"sql": BY_OFFICE.replace("ACTIVO", "CERRADO"), "error": "", "tipo": "modificacion",
              "pregunta_resuelta": "Casos cerrados por oficina local"}
    second = run(full, None, rows, "¿Y los cerrados?", memory=memory, answers=[follow])[0]
    assert second.visualization["type"] == "bar_v" and second.visualization["requested"] is None


def test_invalid_presentation_in_memory_is_rejected():
    bad = {"turno": 1, "resuelta": "q", "resultado": {"filas": 1, "truncado": False, "vacio": False}, "presentacion": {"tipo": "3d"}}
    with pytest.raises(M.MemoryRejected):
        M.parse(json.dumps({"contrato": M.MEMORY_CONTRACT, "estados": [bad], "aclaracion": None}))


def test_chart_failure_keeps_the_answer(full, monkeypatch):
    monkeypatch.setattr(V, "build", lambda **_: (_ for _ in ()).throw(RuntimeError("x")))
    response = run(full, BY_STATE, [{"estado": "ACTIVO", "casos": 1}, {"estado": "CERRADO", "casos": 2}])[0]
    assert response.status == "exito" and response.visualization["reason"] == "ERROR" and response.table is not None
    assert response.technical["visualizacion"]["elegible"] is False


def test_ages_computed_inside_an_aggregate_are_charted_but_displayed_personal_columns_are_not(full):
    ages = (f"SELECT x.edad, COUNT(*) AS personas FROM (SELECT DISTINCT t1.per_id_persona, DATEDIFF(YEAR, t3.PER_fechaNacimiento, "
            f"GETDATE()) AS edad FROM {S}caso_ai AS t1 JOIN {D}CAF_PERSONA AS t3 ON t3.PER_idPersona COLLATE Latin1_General_100_CI_AS "
            f"= t1.per_id_persona) AS x GROUP BY x.edad")
    spec = run(full, ages, [{"edad": 1, "personas": 5}, {"edad": 2, "personas": 7}])[0].visualization
    assert spec["eligible"] and spec["type"] == "bar_v"
    births = f"SELECT t1.PER_fechaNacimiento AS fecha, COUNT(*) AS personas FROM {D}CAF_PERSONA AS t1 GROUP BY t1.PER_fechaNacimiento"
    assert run(full, births, [{"fecha": "2020-01-01", "personas": 1}, {"fecha": "2020-01-02", "personas": 2}])[0].visualization["reason"] == "PERSONAL_DATA"


def test_remembered_chart_survives_a_turn_without_chart_and_allows_scroll(full):
    state = {"turno": 1, "resuelta": "Casos activos por región", "resultado": {"filas": 9, "truncado": False, "vacio": False},
             "presentacion": {"tipo": "bar_v"}}
    memory = M.parse(json.dumps({"contrato": M.MEMORY_CONTRACT, "estados": [state], "aclaracion": None}))
    follow = {"sql": BY_OFFICE, "error": "", "tipo": "continuacion", "pregunta_resuelta": "Casos activos por oficina local"}
    many = [{"oficina": i, "casos": 100 - i} for i in range(1, 42)]
    response = run(full, None, many, "Ahora por oficina local", memory=memory, answers=[follow])[0]
    assert response.visualization["type"] == "bar_h" and response.visualization["alternatives"] == ["bar_h"]
    assert response.memory["estado"]["presentacion"] == {"tipo": "bar_v"}, "kept for the next turn"


def test_identifier_and_name_of_the_same_dimension_are_one_category(full):
    sql = (f"SELECT t1.region_id, t2.REG_nombre AS region, COUNT(*) AS casos FROM {S}caso_ai AS t1 JOIN {D}CAF_CAT_REGION AS t2 "
           f"ON t2.CAT_idRegion = t1.region_id WHERE t1.estado = N'ACTIVO' GROUP BY t1.region_id, t2.REG_nombre")
    rows = [{"region_id": i, "region": f"Región {i}", "casos": 10 * i} for i in range(1, 10)]
    spec, display = check_integrity(run(full, sql, rows, "¿Cuántos casos activos hay por dirección regional?")[0])
    assert spec["layout"] == "rows" and spec["category"]["field"] == "Región" and spec["type"] == "bar_h"
    assert [display["rows"][i]["Casos"] for i in spec["row_indices"]][:2] == [90, 80]
