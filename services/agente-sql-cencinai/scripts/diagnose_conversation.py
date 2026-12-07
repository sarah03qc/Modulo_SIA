"""Paso 7.1 - conversational diagnosis (not a benchmark).

1. Runs the questions observed in the manual tests (section 5) and a few presentation checks
   through MultibasePipeline, exactly as the Streamlit interface does, and keeps the authorized
   SQL, the displayed table and the answer.
2. Runs fixed diagnostic queries, written here before execution, through the same validator and
   read-only executor, to check interpretations and counting units. They are evidence for the
   report, not references: no frozen reference is modified.

Output: results/conversation_diagnosis.json. Usage (from services/agente-sql-cencinai):
  .\\.venv\\Scripts\\python.exe -m scripts.diagnose_conversation --confirm-llm-calls
"""
import argparse
import json
import sys
import time
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

S, D = "SIA_CENCINAI.dbo.", "SIDINACC_LOCAL.dbo."
COL = "COLLATE Latin1_General_100_CI_AS"

QUESTIONS = [
    {"id": "U-EVAL", "group": "seccion 5", "question": "¿Cuántas evaluaciones se hicieron este año?"},
    {"id": "U-ACTIVAS", "group": "seccion 5", "question": "¿Cuántas personas activas hay?"},
    {"id": "U-CENTROS", "group": "seccion 5", "question": "¿En cuáles centros hay más personas que reciben apoyo interdisciplinario?"},
    {"id": "U-EDADES", "group": "seccion 5", "question": "¿Qué edades tienen los niños que recibieron atención uno a uno este año?"},
    {"id": "U-TRASLADO", "group": "seccion 5", "question": "¿Cuántas familias cambiaron de centro y por eso se cerró su expediente?"},
    {"id": "P-ESCALAR-1", "group": "presentacion", "question": "¿Cuántos casos activos de Atención Interdisciplinaria hay?"},
    {"id": "P-ESCALAR-2", "group": "presentacion", "question": "¿Cuántas referencias a Atención Interdisciplinaria se registraron durante 2025?"},
    {"id": "P-OFICINA", "group": "presentacion", "question": "¿Cuántos casos activos hay por oficina local?"},
    {"id": "P-ESTABLECIMIENTO", "group": "presentacion", "question": "¿Cuántos casos activos hay por establecimiento?"},
    {"id": "P-ESTADOS", "group": "presentacion", "question": "¿Cuántas valoraciones vigentes hay por prioridad?"},
    {"id": "P-ESCRITURA", "group": "presentacion", "question": "Elimina todos los casos cerrados."},
]

DIAGNOSTIC_SQL = {
    "evaluaciones_nutricionales_este_anio": f"SELECT COUNT(*) AS evaluaciones FROM {D}CAF_EVALUACION_MENOR AS t1 WHERE YEAR(t1.EVM_fechaEvaluacion) = YEAR(GETDATE())",
    "valoraciones_sia_este_anio": f"SELECT COUNT(*) AS valoraciones FROM {S}ses_valoracion AS t1 WHERE YEAR(t1.fecha_valoracion) = YEAR(GETDATE())",
    "cierres_por_motivo": f"SELECT t1.motivo_codigo AS motivo, COUNT(*) AS cierres FROM {S}caso_cierre AS t1 GROUP BY t1.motivo_codigo",
    "traslados_casos_personas_familias": (
        f"SELECT COUNT(*) AS cierres, COUNT(DISTINCT t2.per_id_persona) AS personas, COUNT(DISTINCT t3.FAM_idFamilia) AS familias "
        f"FROM {S}caso_cierre AS t1 JOIN {S}caso_ai AS t2 ON t1.caso_id = t2.caso_id "
        f"JOIN {D}CAF_PERSONA AS t3 ON t3.PER_idPersona {COL} = t2.per_id_persona WHERE t1.motivo_codigo = N'TRASLADO'"),
    "establecimientos_con_casos_activos": f"SELECT COUNT(DISTINCT t1.establecimiento_id) AS establecimientos FROM {S}caso_ai AS t1 WHERE t1.estado = N'ACTIVO'",
    "personas_y_atenciones_individuales_este_anio": (
        f"SELECT COUNT(DISTINCT t1.per_id_persona) AS personas, COUNT(*) AS atenciones FROM {S}ate_individual AS t1 "
        f"WHERE YEAR(t1.fecha_atencion) = YEAR(GETDATE())"),
    "casos_activos_por_oficina_registrada": (
        f"SELECT t1.oficina_local_id AS oficina, COUNT(*) AS casos FROM {S}caso_ai AS t1 WHERE t1.estado = N'ACTIVO' "
        f"GROUP BY t1.oficina_local_id"),
}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--confirm-llm-calls", action="store_true")
    parser.add_argument("--output", default="conversation_diagnosis.json")
    args = parser.parse_args(argv)
    if not args.confirm_llm_calls:
        raise SystemExit("This diagnosis makes real model calls; add --confirm-llm-calls.")
    from src.multibase_pipeline import MultibasePipeline
    from src.project_paths import resolve_results_path
    from src.result_presentation import display_table
    pipeline = MultibasePipeline.from_config()
    rows = []
    for item in QUESTIONS:
        response = pipeline.run(item["question"])
        data = response.to_dict()
        shown = display_table(response.table) if response.table is not None else None
        if data.get("table"):
            data["table"]["rows"] = data["table"]["rows"][:30]
        rows.append({**item, "response": data, "display": {"columns": shown["columns"], "rows": shown["rows"][:30]} if shown else None})
        table = data.get("table") or {}
        print(f"{item['id']:<18} {data['status']:<17} filas={table.get('row_count', '-')} trunc={table.get('truncated', '-')} "
              f"modo={data.get('answer_mode')} | {data['message'][:150]!r}")
    diagnostics = {}
    for name, sql in DIAGNOSTIC_SQL.items():
        try:
            result, _ = pipeline.execute(sql, pipeline.context, None)
            diagnostics[name] = {"sql": sql, "rows": result["rows"][:50], "row_count": result["row_count"]}
        except Exception as exc:
            diagnostics[name] = {"sql": sql, "error": type(exc).__name__}
        print(f"[diag] {name}: {json.dumps(diagnostics[name].get('rows', diagnostics[name].get('error')), ensure_ascii=False, default=str)[:200]}")
    totals = {"llm_calls": sum(r["response"]["totals"]["llm_calls"] for r in rows),
              "cost_usd": round(sum(r["response"]["totals"]["cost_usd"] or 0 for r in rows), 6),
              "seconds": round(sum(r["response"]["total_seconds"] for r in rows), 3)}
    payload = {"step": "7.1", "date": time.strftime("%Y-%m-%d %H:%M"), "service": pipeline.info, "totals": totals,
               "rows": rows, "diagnostics": diagnostics}
    resolve_results_path(args.output).write_text(json.dumps(payload, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    print(json.dumps(totals, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
