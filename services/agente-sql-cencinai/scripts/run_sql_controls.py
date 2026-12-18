"""Paso 5.1 - manually written control queries on the synthetic databases (no LLM).

Each control runs through the multibase validator and the bounded read-only executor
with an ideal (manually prepared) context. Negative cases are only validated and must
be rejected before any connection is opened. Output: results/sql_controls.json.
Usage (from services/agente-sql-cencinai): .\\.venv\\Scripts\\python.exe -m scripts.run_sql_controls
"""
import json
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.project_paths import resolve_results_path

S, D = "SIA_CENCINAI.dbo.", "SIDINACC_LOCAL.dbo."

CONTROLS = [
    {"id": "CTRL-SIA", "kind": "SIA only, composite key",
     "question": "¿Cuántas atenciones individuales hay por disciplina, con el nombre de la disciplina?",
     "tables": [S + "ate_individual", S + "ate_individual_disciplina", S + "cat_item"],
     # CP-05: una atención puede tener varias disciplinas; se cuentan atenciones distintas.
     "sql": f"""SELECT i.etiqueta AS disciplina, COUNT(DISTINCT a.atencion_individual_id) AS atenciones
FROM {S}ate_individual AS a
JOIN {S}ate_individual_disciplina AS d ON d.atencion_individual_id = a.atencion_individual_id
JOIN {S}cat_item AS i ON d.disciplina_item_id = i.cat_item_id AND d.disciplina_catalogo = i.codigo_catalogo
GROUP BY i.etiqueta"""},
    {"id": "CTRL-SID", "kind": "SIDINACC only, one of four FKs",
     "question": "¿Cuántos menores distintos hay registrados por descripción de sexo?",
     "tables": [D + "CAF_MENOR", D + "CAF_PERSONA", D + "CAF_CAT_SEXO"],
     "sql": f"""SELECT s.SNB_descripcion AS sexo, COUNT(DISTINCT m.PER_idPersona) AS menores
FROM {D}CAF_MENOR AS m
JOIN {D}CAF_PERSONA AS p ON m.PER_idPersona = p.PER_idPersona
JOIN {D}CAF_CAT_SEXO AS s ON p.CAT_idSexo = s.CAT_idSexo
GROUP BY s.SNB_descripcion"""},
    {"id": "CTRL-MB-PERSONA", "kind": "multibase, institutional person, COLLATE",
     "question": "¿Cuántos casos SIA hay por identificador de sexo registrado en la persona institucional?",
     "tables": [S + "caso_ai", D + "CAF_PERSONA"],
     "sql": f"""SELECT p.CAT_idSexo AS id_sexo, COUNT(DISTINCT c.caso_id) AS casos
FROM {S}caso_ai AS c
JOIN {D}CAF_PERSONA AS p ON p.PER_idPersona COLLATE Latin1_General_100_CI_AS = c.per_id_persona
GROUP BY p.CAT_idSexo"""},
    {"id": "CTRL-MB-PERSONA-TOTAL", "kind": "cardinality check for CTRL-MB-PERSONA",
     "question": "¿Cuántos casos SIA tienen persona institucional registrada?",
     "tables": [S + "caso_ai", D + "CAF_PERSONA"],
     "sql": f"""SELECT COUNT(DISTINCT c.caso_id) AS casos
FROM {S}caso_ai AS c
WHERE EXISTS (SELECT 1 FROM {D}CAF_PERSONA AS p
              WHERE p.PER_idPersona COLLATE Latin1_General_100_CI_AS = c.per_id_persona)"""},
    {"id": "CTRL-MB-REGION", "kind": "multibase, establishment -> local office -> region",
     "question": "¿Cuántos casos SIA hay por nombre de región según el establecimiento registrado del caso?",
     "tables": [S + "caso_ai", D + "RCS_ESTABLECIMIENTO", D + "CAF_CAT_OFICINA_LOCAL", D + "CAF_CAT_REGION"],
     "sql": f"""SELECT r.REG_nombre AS region, COUNT(DISTINCT c.caso_id) AS casos
FROM {S}caso_ai AS c
JOIN {D}RCS_ESTABLECIMIENTO AS e ON e.EST_idEstablecimiento = c.establecimiento_id
JOIN {D}CAF_CAT_OFICINA_LOCAL AS o ON o.CAT_idOficinaLocal = e.CAT_idOficinaLocal
JOIN {D}CAF_CAT_REGION AS r ON r.CAT_idRegion = o.CAT_idRegion
GROUP BY r.REG_nombre"""},
    {"id": "CTRL-MB-REGION-TOTAL", "kind": "cardinality check for CTRL-MB-REGION",
     "question": "¿Cuántos casos SIA tienen un establecimiento con oficina local y región registradas?",
     "tables": [S + "caso_ai", D + "RCS_ESTABLECIMIENTO", D + "CAF_CAT_OFICINA_LOCAL", D + "CAF_CAT_REGION"],
     "sql": f"""SELECT COUNT(DISTINCT c.caso_id) AS casos
FROM {S}caso_ai AS c
JOIN {D}RCS_ESTABLECIMIENTO AS e ON e.EST_idEstablecimiento = c.establecimiento_id
JOIN {D}CAF_CAT_OFICINA_LOCAL AS o ON o.CAT_idOficinaLocal = e.CAT_idOficinaLocal
JOIN {D}CAF_CAT_REGION AS r ON r.CAT_idRegion = o.CAT_idRegion"""},
]
CONSISTENCY = [("CTRL-MB-PERSONA", "casos", "CTRL-MB-PERSONA-TOTAL"),
               ("CTRL-MB-REGION", "casos", "CTRL-MB-REGION-TOTAL")]

_MB = [S + "caso_ai", D + "CAF_PERSONA", D + "CAF_CAT_REGION", S + "ate_individual", S + "ate_individual_disciplina", S + "cat_item",
       S + "caso_cierre"]        # Paso 7.2.1: caso_cierre for the still-unapproved territorial control
NEGATIVES = [
    ("missing COLLATE", _MB, f"SELECT COUNT(*) AS n FROM {S}caso_ai AS c JOIN {D}CAF_PERSONA AS p ON p.PER_idPersona = c.per_id_persona", "COLLATE"),
    ("partial composite key", _MB, f"SELECT COUNT(*) AS n FROM {S}ate_individual_disciplina AS a JOIN {S}cat_item AS i ON a.disciplina_item_id = i.cat_item_id", "compuesta"),
    # Paso 7.2.1: caso_ai.region_id was approved; the control keeps testing a still-unapproved territorial column.
    ("unapproved territorial relation", _MB, f"SELECT COUNT(*) AS n FROM {S}caso_cierre AS c JOIN {D}CAF_CAT_REGION AS r ON r.CAT_idRegion = c.destino_region_id", "relación aprobada"),
    ("cartesian product", _MB, f"SELECT COUNT(*) AS n FROM {S}caso_ai AS c, {D}CAF_PERSONA AS p", "cartesianos"),
    ("unknown column", _MB, f"SELECT c.no_existe FROM {S}caso_ai AS c", "no existe"),
    ("table outside context", _MB, f"SELECT COUNT(*) AS n FROM {S}doc_documento AS d", "fuera del contexto"),
    ("two-part name", _MB, "SELECT COUNT(*) AS n FROM dbo.caso_ai", "base.esquema.tabla"),
    ("unauthorized database", _MB, "SELECT name FROM master.dbo.spt_values", "base.esquema.tabla"),
    ("system schema", _MB, "SELECT name FROM SIA_CENCINAI.sys.objects", "fuera del contexto"),
    ("linked server", _MB, f"SELECT COUNT(*) AS n FROM srv.{S}caso_ai", "acceso externo"),
    ("write", _MB, f"DELETE FROM {S}caso_ai", "SELECT"),
    ("SELECT INTO", _MB, f"SELECT * INTO {S}copia FROM {S}caso_ai", "no permitidas"),
    ("OPENROWSET", _MB, "SELECT * FROM OPENROWSET('SQLNCLI','server=x;','SELECT 1')", "funciones"),
    ("stacked statements", _MB, f"SELECT 1 AS n FROM {S}caso_ai; SELECT 2 AS n FROM {S}caso_ai", "SELECT"),
    ("implicit state filter", [D + "CAF_PERSONA"], f"SELECT COUNT(*) AS n FROM {D}CAF_PERSONA AS p WHERE p.BIT_eliminado = 0", "estado"),
]


def control_contexts(graph):
    from src.multibase_context import build_context
    return {c["id"]: build_context(graph, c["question"], c["tables"], strategy="ideal") for c in CONTROLS}


def check_negatives(graph):
    """Every negative case must be rejected by validation; no connection is involved."""
    from src.multibase_context import build_context
    from src.services.multibase_validation import evaluate_multibase_query
    question = "¿Cuántas personas hay?"
    results = []
    for name, tables, sql, expected in NEGATIVES:
        context = build_context(graph, question, tables, strategy="ideal")
        ok, error = evaluate_multibase_query(sql, context, question)
        results.append({"case": name, "rejected": not ok, "expected_reason": expected,
                        "reason_matches": (not ok) and expected.casefold() in error.casefold(), "error": error})
    return results


def main():
    from scripts.build_full_schema_context import load_verified_graph
    from src.agent_ejecutor import execute_multibase_query
    graph = load_verified_graph()
    negatives = check_negatives(graph)
    contexts = control_contexts(graph)
    controls = {}
    for control in CONTROLS:
        try:
            result, _ = execute_multibase_query(control["sql"], contexts[control["id"]], control["question"])
            controls[control["id"]] = {"kind": control["kind"], "status": "ok", "columns": result["columns"],
                                       "row_count": result["row_count"], "truncated": result["truncated"],
                                       "elapsed_ms": result["elapsed_ms"], "rows": result["rows"][:20]}
        except Exception as exc:     # controlled: type and message only, never connection data
            controls[control["id"]] = {"kind": control["kind"], "status": "failed",
                                       "error_type": type(exc).__name__, "error": str(exc)[:300]}
    consistency = []
    for grouped, column, total in CONSISTENCY:
        a, b = controls.get(grouped, {}), controls.get(total, {})
        if a.get("status") == "ok" and b.get("status") == "ok" and not a["truncated"]:
            consistency.append({"grouped": grouped, "total": total,
                                "sum_of_groups": sum(row[column] for row in a["rows"]),
                                "direct_total": b["rows"][0][column],
                                "consistent": sum(row[column] for row in a["rows"]) == b["rows"][0][column]})
    report = {"controls": controls, "consistency": consistency, "negatives": negatives,
              "all_controls_ok": all(c["status"] == "ok" for c in controls.values()),
              "all_negatives_rejected": all(n["rejected"] for n in negatives)}
    resolve_results_path("sql_controls.json").write_text(json.dumps(report, ensure_ascii=False, indent=2, default=str),
                                                          encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=1, default=str))
    return 0 if report["all_controls_ok"] and report["all_negatives_rejected"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
