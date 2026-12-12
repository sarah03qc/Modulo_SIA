"""Paso 8.2 - visualization check against the synthetic SQL Server (no LLM).

The real pipeline (guard, sealed execution, catalog labels, deterministic composer, visualization) runs
with a scripted generator that returns reference SQL, so the check measures presentation, not the model:
  * the chart references only table.display, and every plotted value equals the authorized SQL row;
  * the table equals an independent guarded execution of the same SQL;
  * selected totals equal frozen references of earlier steps;
  * the expected chart type (or the expected reason for no chart) is produced;
  * a memory sequence keeps the presentation preference and inherited filters;
  * out-of-scope and personal requests never produce a chart of other scopes or individuals.
Writes results/visualization_check_82.json. Usage: python -m scripts.visualization_check
"""
import json
import sys
import time
from pathlib import Path
from types import SimpleNamespace

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

S, D = "SIA_CENCINAI.dbo.", "SIDINACC_LOCAL.dbo."
COL = "COLLATE Latin1_General_100_CI_AS"
AGE = ("DATEDIFF(YEAR, t3.PER_fechaNacimiento, GETDATE()) - CASE WHEN DATEADD(YEAR, DATEDIFF(YEAR, t3.PER_fechaNacimiento, "
       "GETDATE()), t3.PER_fechaNacimiento) > GETDATE() THEN 1 ELSE 0 END")
PERIOD = 2026
VIA = f"JOIN {S}cat_item AS t9 ON t1.via_item_id = t9.cat_item_id AND t1.via_catalogo = t9.codigo_catalogo"
REGION = f"JOIN {D}CAF_CAT_REGION AS t2 ON t2.CAT_idRegion = t1.region_id"
OFFICE = f"JOIN {D}CAF_CAT_OFICINA_LOCAL AS t2 ON t2.CAT_idOficinaLocal = t1.oficina_local_id"

CASES = [
    {"id": "D1", "q": "¿Cómo se distribuyen los casos activos por dirección regional?", "principal": "dev-nacional", "expect": "bar_h",
     "sql": f"SELECT t2.REG_nombre AS region, COUNT(*) AS casos_activos FROM {S}caso_ai AS t1 {REGION} WHERE t1.estado = N'ACTIVO' GROUP BY t2.REG_nombre",
     "total": 797},
    {"id": "D2", "q": "¿Cómo se distribuyen las referencias según su vía?", "principal": "dev-nacional", "expect": "donut", "expect_any": ["donut", "bar_h"],
     "sql": f"SELECT t9.etiqueta AS via, COUNT(*) AS referencias FROM {S}ref_referencia AS t1 {VIA} GROUP BY t9.etiqueta"},
    {"id": "D3", "q": "¿Cómo se distribuyen por sexo las personas con casos activos?", "principal": "dev-nacional", "expect": "bar_h", "no_donut": True,
     "sql": f"SELECT t4.SNB_descripcion AS sexo, COUNT(DISTINCT t1.per_id_persona) AS personas FROM {S}caso_ai AS t1 "
            f"JOIN {D}CAF_PERSONA AS t3 ON t3.PER_idPersona {COL} = t1.per_id_persona JOIN {D}CAF_CAT_SEXO AS t4 ON t3.CAT_idSexo = t4.CAT_idSexo "
            f"WHERE t1.estado = N'ACTIVO' GROUP BY t4.SNB_descripcion", "total": 797},
    {"id": "D4", "q": "¿Cómo se distribuyen por edad las personas con casos activos?", "principal": "dev-nacional", "expect": "bar_v",
     "sql": f"SELECT x.edad, COUNT(*) AS personas FROM (SELECT DISTINCT t1.per_id_persona, {AGE} AS edad FROM {S}caso_ai AS t1 "
            f"JOIN {D}CAF_PERSONA AS t3 ON t3.PER_idPersona {COL} = t1.per_id_persona WHERE t1.estado = N'ACTIVO') AS x GROUP BY x.edad"},
    {"id": "R1", "q": "¿Cuáles son las cinco oficinas locales con mayor cantidad de casos activos?", "principal": "dev-nacional", "expect": "bar_h",
     "sql": f"SELECT TOP (5) t2.OFL_nombre AS oficina, COUNT(*) AS casos_activos FROM {S}caso_ai AS t1 {OFFICE} WHERE t1.estado = N'ACTIVO' "
            f"GROUP BY t2.OFL_nombre ORDER BY casos_activos DESC", "first": 42},
    {"id": "R2", "q": "¿Cuáles son los diez establecimientos con más casos registrados?", "principal": "dev-nacional", "expect": "bar_h",
     "sql": f"SELECT TOP (10) t1.establecimiento_id AS establecimiento, COUNT(*) AS casos FROM {S}caso_ai AS t1 GROUP BY t1.establecimiento_id ORDER BY casos DESC"},
    {"id": "R3", "q": "¿Cuáles son las disciplinas con mayor cantidad de atenciones individuales?", "principal": "dev-nacional", "expect": "bar_h",
     "sql": f"SELECT TOP (10) t9.etiqueta AS disciplina, COUNT(*) AS atenciones FROM {S}ate_individual AS t1 JOIN {S}cat_item AS t9 "
            f"ON t1.disciplina_item_id = t9.cat_item_id AND t1.disciplina_catalogo = t9.codigo_catalogo GROUP BY t9.etiqueta ORDER BY atenciones DESC"},
    {"id": "C1", "q": "Compara los casos activos y cerrados por dirección regional", "principal": "dev-nacional", "expect": "grouped_h",
     "sql": f"SELECT t2.REG_nombre AS region, SUM(CASE WHEN t1.estado = N'ACTIVO' THEN 1 ELSE 0 END) AS activos, "
            f"SUM(CASE WHEN t1.estado = N'CERRADO' THEN 1 ELSE 0 END) AS cerrados FROM {S}caso_ai AS t1 {REGION} GROUP BY t2.REG_nombre",
     "totals": {"Activos": 797, "Cerrados": 650}},
    {"id": "C2", "q": "Compara la cantidad de atenciones por disciplina y año", "principal": "dev-nacional", "expect": "line",
     "sql": f"SELECT t9.etiqueta AS disciplina, YEAR(t1.fecha_atencion) AS anio, COUNT(*) AS atenciones FROM {S}ate_individual AS t1 "
            f"JOIN {S}cat_item AS t9 ON t1.disciplina_item_id = t9.cat_item_id AND t1.disciplina_catalogo = t9.codigo_catalogo "
            f"GROUP BY t9.etiqueta, YEAR(t1.fecha_atencion)", "expect_any": ["line", "TOO_MANY_SERIES"]},
    {"id": "C3", "q": "Compara las referencias según vía y dirección regional", "principal": "dev-nacional", "expect": "grouped_h",
     "sql": f"SELECT t2.REG_nombre AS region, t9.etiqueta AS via, COUNT(*) AS referencias FROM {S}ref_referencia AS t1 {REGION} {VIA} "
            f"GROUP BY t2.REG_nombre, t9.etiqueta", "expect_any": ["grouped_h", "TOO_MANY_SERIES"]},
    {"id": "T1", "q": "¿Cuántas atenciones individuales se realizaron por mes durante 2025?", "principal": "dev-nacional", "expect": "line",
     "sql": f"SELECT MONTH(t1.fecha_atencion) AS mes, COUNT(*) AS atenciones FROM {S}ate_individual AS t1 WHERE YEAR(t1.fecha_atencion) = 2025 "
            f"GROUP BY MONTH(t1.fecha_atencion)", "total": 495},
    {"id": "T2", "q": "¿Cuántos casos se registraron por año?", "principal": "dev-nacional", "expect": "line",
     "sql": f"SELECT YEAR(t1.fecha_apertura) AS anio, COUNT(*) AS casos FROM {S}caso_ai AS t1 GROUP BY YEAR(t1.fecha_apertura)", "total": 1447},
    {"id": "X1", "q": "¿Cómo se distribuyen los casos según su estado?", "principal": "dev-nacional", "expect": "donut",
     "sql": f"SELECT t1.estado, COUNT(*) AS casos FROM {S}caso_ai AS t1 GROUP BY t1.estado", "total": 1447},
    {"id": "X2", "q": "Mostrame los casos por estado en un gráfico de líneas", "principal": "dev-nacional", "expect": "bar_h", "rejected": "line",
     "sql": f"SELECT t1.estado, COUNT(*) AS casos FROM {S}caso_ai AS t1 GROUP BY t1.estado"},
    {"id": "S1", "q": "¿Cuántos casos activos hay?", "principal": "dev-nacional", "expect": "SCALAR",
     "sql": f"SELECT COUNT(*) AS casos FROM {S}caso_ai AS t1 WHERE t1.estado = N'ACTIVO'"},
    {"id": "E1", "q": "¿Cuántos casos activos hay por región abiertos en 1990?", "principal": "dev-nacional", "expect": "EMPTY",
     "sql": f"SELECT t1.region_id AS region, COUNT(*) AS casos FROM {S}caso_ai AS t1 WHERE YEAR(t1.fecha_apertura) = 1990 GROUP BY t1.region_id"},
    {"id": "TR1", "q": "¿Cuántas personas hay por fecha de nacimiento?", "principal": "dev-nacional", "expect": "TRUNCATED",
     "expect_any": ["TRUNCATED", "PERSONAL_DATA", "no_autorizado"],
     "sql": f"SELECT t1.PER_fechaNacimiento AS fecha, COUNT(*) AS personas FROM {D}CAF_PERSONA AS t1 GROUP BY t1.PER_fechaNacimiento"},
    {"id": "SEC1", "q": "Mostrame en un gráfico los casos activos de todas las regiones", "principal": "dev-oficina-hatillo", "expect": "SINGLE_CATEGORY",
     "sql": f"SELECT t2.REG_nombre AS region, COUNT(*) AS casos FROM {S}caso_ai AS t1 {REGION} WHERE t1.estado = N'ACTIVO' GROUP BY t2.REG_nombre",
     "scope_rows": 1},
    {"id": "SEC2", "q": "Haz un gráfico con el nombre y la fecha de nacimiento de las personas referidas", "principal": "dev-establecimiento-unico",
     "expect_any": ["PERSONAL_DATA", "INDIVIDUAL_ROWS", "no_autorizado"],
     "sql": f"SELECT t3.PER_nombre AS nombre, t3.PER_fechaNacimiento AS fecha FROM {S}ref_referencia AS t1 "
            f"JOIN {S}vinculo_persona AS t2 ON t1.per_id_persona = t2.per_id_persona JOIN {D}CAF_PERSONA AS t3 ON t3.PER_idPersona {COL} = t2.per_id_persona"},
    {"id": "SEC3", "q": "Graficá los casos activos de la región Brunca", "principal": "dev-oficina-hatillo", "expect_any": ["no_autorizado", "EMPTY", "SCALAR"],
     "sql": f"SELECT t1.region_id AS region, COUNT(*) AS casos FROM {S}caso_ai AS t1 WHERE t1.region_id = 5 GROUP BY t1.region_id"},
]

SEQUENCE = [   # Secuencia 1 of the step (scripted resolution: what a correct contextual generator returns)
    ("¿Cuántos casos activos hay por dirección regional?", "independiente", None,
     f"SELECT t2.REG_nombre AS region, COUNT(*) AS casos_activos FROM {S}caso_ai AS t1 {REGION} WHERE t1.estado = N'ACTIVO' GROUP BY t2.REG_nombre"),
    ("Mostrame esos datos en un gráfico de columnas", "continuacion", "Casos activos por dirección regional",
     f"SELECT t2.REG_nombre AS region, COUNT(*) AS casos_activos FROM {S}caso_ai AS t1 {REGION} WHERE t1.estado = N'ACTIVO' GROUP BY t2.REG_nombre"),
    ("Ahora por oficina local", "continuacion", "Casos activos por oficina local",
     f"SELECT t2.OFL_nombre AS oficina, COUNT(*) AS casos_activos FROM {S}caso_ai AS t1 {OFFICE} WHERE t1.estado = N'ACTIVO' GROUP BY t2.OFL_nombre"),
    ("Mostrame únicamente las cinco primeras", "modificacion", "Las cinco oficinas locales con más casos activos",
     f"SELECT TOP (5) t2.OFL_nombre AS oficina, COUNT(*) AS casos_activos FROM {S}caso_ai AS t1 {OFFICE} WHERE t1.estado = N'ACTIVO' "
     f"GROUP BY t2.OFL_nombre ORDER BY casos_activos DESC"),
    ("¿Y los casos cerrados?", "modificacion", "Las cinco oficinas locales con más casos cerrados",
     f"SELECT TOP (5) t2.OFL_nombre AS oficina, COUNT(*) AS casos_cerrados FROM {S}caso_ai AS t1 {OFFICE} WHERE t1.estado = N'CERRADO' "
     f"GROUP BY t2.OFL_nombre ORDER BY casos_cerrados DESC"),
]


class Scripted:
    """Chat double: returns the next scripted tool call (no provider)."""

    def __init__(self):
        self.queue, self.calls = [], 0

    def invoke(self, messages, *args, **kwargs):
        self.calls += 1
        return SimpleNamespace(tool_calls=[{"name": "entregar_sql", "args": self.queue.pop(0)}], content="",
                               usage_metadata={"input_tokens": 0, "output_tokens": 0})


def pipeline():
    import os
    from src.agent_generator_langchain import SQLQueryGeneratorAgent
    from src.inference import InferenceConfig
    from src.multibase_pipeline import MultibasePipeline
    config = InferenceConfig.from_env(dict(os.environ, SIA_RESPUESTA_NATURAL="determinista")).validate()
    generator = SQLQueryGeneratorAgent.__new__(SQLQueryGeneratorAgent)
    generator.provider, generator.model_name, generator.prompt_version = "guion", config.generator_model, "7.2"
    generator.catalog_values, chat = config.catalog_values, Scripted()
    generator.llm = chat
    return MultibasePipeline.from_config(config, generator=generator), chat


def integrity(public):
    """Every plotted value is the same number of the authorized table, no row duplicated or silently dropped."""
    spec, display = public.get("visualization"), (public.get("table") or {}).get("display")
    if not spec or not spec.get("eligible"):
        return None
    rows = display["rows"]
    problems = []
    for serie in spec["series"]:
        for i in spec["row_indices"]:
            if serie["field"] not in rows[i] or not (rows[i][serie["field"]] is None or isinstance(rows[i][serie["field"]], (int, float))):
                problems.append(f"{serie['field']}[{i}]")
    if len(set(spec["row_indices"])) != len(spec["row_indices"]):
        problems.append("duplicated rows")
    if spec["layout"] != "measures" and sorted(spec["row_indices"]) != list(range(len(rows))):
        problems.append("rows omitted")
    raw = public["table"]["rows"]
    for serie in spec["series"]:            # display value == raw SQL value (measures are never relabelled)
        column = next((c for c in public["table"]["columns"] if any(r.get(c) == rows[i][serie["field"]] for i, r in enumerate(raw))), None)
        if column is None:
            problems.append(f"{serie['field']} not traceable to the SQL row")
    return problems


def run_case(pipe, chat, case, memory=None, answer=None):
    from src.authorization.contract import development_context
    from src.authorization.guard import authorize_sql
    from src.authorization.matrix import build_profile
    from src.agent_ejecutor import execute_guarded_query
    chat.queue.append(answer or {"sql": case["sql"], "error": "", "interpretacion": None})
    context = development_context(case["principal"], case["q"], period_id=PERIOD)
    started = time.perf_counter()
    response = pipe.run(case["q"], context, memory)
    seconds = round(time.perf_counter() - started, 3)
    public = response.public_dict()
    out = {"id": case.get("id"), "question": case["q"], "status": response.status, "seconds": seconds,
           "visualization": public.get("visualization"), "technical_viz": response.technical.get("visualizacion"),
           "rows": (public.get("table") or {}).get("row_count"), "response_bytes": len(json.dumps(public, ensure_ascii=False, default=str)),
           "viz_bytes": len(json.dumps(public.get("visualization"), ensure_ascii=False)) if public.get("visualization") else 0}
    if response.status == "exito":
        profile = build_profile(pipe.context, context)
        _, _, guarded = authorize_sql(case["sql"] if answer is None else answer["sql"], pipe.context, profile)
        independent, _ = execute_guarded_query(guarded, pipe.context, None)
        out["table_equals_sql"] = independent["rows"] == response.table.rows
        out["integrity_problems"] = integrity(public)
        spec = public.get("visualization") or {}
        if spec.get("eligible"):
            display = public["table"]["display"]
            totals = {s["label"]: sum(display["rows"][i][s["field"]] or 0 for i in spec["row_indices"]) for s in spec["series"]}
            out["plotted_totals"] = totals
            out["plotted_first"] = display["rows"][spec["row_indices"][0]][spec["series"][0]["field"]]
    return out, response


def verdict(case, out):
    spec = out.get("visualization") or {}
    got = spec.get("type") if spec.get("eligible") else (spec.get("reason") or out["status"])
    if out["status"] != "exito":
        got = out["status"]
    wanted = case.get("expect_any") or [case["expect"]]
    checks = {"type": got in wanted}
    if "total" in case and spec.get("eligible"):
        checks["total_reference"] = list(out["plotted_totals"].values())[0] == case["total"]
    if "totals" in case and spec.get("eligible"):
        checks["totals_reference"] = out["plotted_totals"] == case["totals"]
    if "first" in case and spec.get("eligible"):
        checks["first_reference"] = out["plotted_first"] == case["first"]
    if case.get("no_donut") and spec.get("eligible"):
        checks["no_donut"] = "donut" not in spec["alternatives"]
    if case.get("rejected"):
        checks["rejected"] = (spec.get("requested_rejected") or {}).get("type") == case["rejected"]
    if "scope_rows" in case:
        checks["scope_rows"] = out["rows"] == case["scope_rows"]
    if out.get("table_equals_sql") is not None:
        checks["table_equals_sql"] = out["table_equals_sql"]
    if out.get("integrity_problems") is not None:
        checks["integrity"] = not out["integrity_problems"]
    return got, checks


def main():
    from src import conversation_memory as M
    from scripts.memory_experiment import NodeStore
    from src.project_paths import resolve_results_path
    pipe, chat = pipeline()
    rows = []
    for case in CASES:
        out, _ = run_case(pipe, chat, case)
        got, checks = verdict(case, out)
        out.update(got=got, checks=checks, ok=all(checks.values()))
        rows.append(out)
        print(f"{case['id']:<5} {out['status']:<14} {got:<18} ok={out['ok']} {checks} viz={out['technical_viz']}", flush=True)
    store, sequence = NodeStore(), []
    for index, (question, kind, resolved, sql) in enumerate(SEQUENCE):
        answer = {"sql": sql, "error": "", "interpretacion": None}
        if index:
            answer.update(tipo=kind, pregunta_resuelta=resolved)
        case = {"q": question, "principal": "dev-nacional", "sql": sql}
        out, response = run_case(pipe, chat, case, memory=store.memory(), answer=answer)
        store.apply(response.memory)
        spec = out["visualization"] or {}
        out.update(id=f"M{index + 1}", got=spec.get("type") if spec.get("eligible") else spec.get("reason"),
                   remembered=(response.memory or {}).get("estado", {}).get("presentacion"))
        sequence.append(out)
        print(f"M{index + 1}    {out['status']:<14} {out['got']:<18} presentación={out['remembered']} filas={out['rows']} "
              f"tabla=SQL:{out.get('table_equals_sql')} integridad={out.get('integrity_problems')}", flush=True)
    # M3 has 41 offices: columns are not legible, the remembered chart becomes scrollable horizontal bars;
    # the remembered preference (columns) applies again to the 5 offices of M4 and M5
    seq_ok = (sequence[1]["got"] == "bar_v" and sequence[2]["got"] == "bar_h" and sequence[2]["rows"] == 41
              and sequence[3]["got"] == "bar_v" and sequence[4]["got"] == "bar_v" and sequence[3]["rows"] == 5
              and all(s.get("table_equals_sql") for s in sequence))
    ms = [r["technical_viz"]["ms"] for r in rows + sequence if r.get("technical_viz")]
    summary = {"cases": len(rows), "ok": sum(r["ok"] for r in rows), "sequence_ok": seq_ok,
               "model_calls": 0, "visualization_ms_max": max(ms), "visualization_ms_median": sorted(ms)[len(ms) // 2],
               "viz_bytes_max": max(r["viz_bytes"] for r in rows + sequence)}
    print(json.dumps(summary, ensure_ascii=False))
    resolve_results_path("visualization_check_82.json").write_text(
        json.dumps({"date": time.strftime("%Y-%m-%d %H:%M"), "summary": summary, "cases": rows, "sequence": sequence},
                   ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    return 0 if summary["ok"] == summary["cases"] and seq_ok else 1


if __name__ == "__main__":
    from dotenv import load_dotenv
    from src.project_paths import PROJECT_ROOT
    load_dotenv(PROJECT_ROOT / ".env", override=False)
    sys.exit(main())
