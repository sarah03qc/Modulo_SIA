"""Paso 5.2.1 - single controlled refinement of the SQL generator.

Stages (from services/agente-sql-cencinai):
  rescore      re-evaluate the Paso 5.2 SQL with the fixed evaluator (no Groq, no SQL Server)
               -> results/ideal_context_rescored.json (original and corrected metrics)
  diagnose-mb2 run the stored MB-2 SQL as generated and with only its aliases renamed,
               keeping the SQL Server error number -> results/mb2_diagnosis.json
  references   reference SQL of the four NEW control questions (read-only)
               -> results/generator_refinement_references.json
  generate     one generation per question for the 12 known + 4 new questions with the
               versioned prompt and complementary knowledge; no self-correction
               -> results/generator_refinement_evaluation.json

The 12 known questions reuse the Paso 5.2 definitions, ideal contexts and reference results
unchanged (their definitions hash must still match). The four new questions are defined in
NEW_QUESTIONS, frozen by their own hash before any model call.
"""
import json
import re
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import evaluate_ideal_context as E

S, D = E.S, E.D

# Written before any reference run or model call of Paso 5.2.1.
NEW_QUESTIONS = [
    {"id": "GR-1", "domain": "SIDINACC", "kind": "granularidad",
     "question": "¿Cuántas familias tienen detalle familiar registrado en el sistema?",
     "intent": "Familias distintas con al menos un registro en CAF_FAMILIA_DETALLE, en cualquier período.",
     "unit": "familia distinta (CAF_FAMILIA_DETALLE.FAM_idFamilia); el detalle está historizado por período",
     "expected": "Un único valor: familias distintas.",
     "tables": [D + "CAF_FAMILIA_DETALLE"], "relations": [],
     "columns": {D + "CAF_FAMILIA_DETALLE": [("FAM_idFamilia", ["count_unit"])]},
     "mode": "bag",
     "references": [f"SELECT COUNT(DISTINCT d.FAM_idFamilia) AS familias FROM {D}CAF_FAMILIA_DETALLE AS d"],
     "checks": {"tables": [D + "CAF_FAMILIA_DETALLE"], "count_distinct": D + "CAF_FAMILIA_DETALLE.FAM_idFamilia"}},
    {"id": "GR-2", "domain": "SIA", "kind": "granularidad",
     "question": "¿Cuántas personas con un caso activo recibieron alguna atención individual durante 2025?",
     "intent": "Personas distintas con caso en estado ACTIVO y al menos una atención individual con fecha en 2025; la unión con atenciones multiplica filas.",
     "unit": "persona distinta (una persona tiene como máximo un caso activo, por lo que equivale a casos activos)",
     "expected": "Un único valor: personas.",
     "tables": [S + "caso_ai", S + "ate_individual"],
     "relations": [E._r(S + "ate_individual", S + "caso_ai", "caso_id")],
     "columns": {S + "caso_ai": [("estado", ["filter_group"]), ("per_id_persona", ["count_unit"])],
                 S + "ate_individual": [("fecha_atencion", ["filter_group"])]},
     "mode": "bag",
     "references": [
         f"SELECT COUNT(DISTINCT c.per_id_persona) AS personas FROM {S}caso_ai AS c JOIN {S}ate_individual AS a "
         f"ON a.caso_id = c.caso_id AND a.per_id_persona = c.per_id_persona WHERE c.estado = 'ACTIVO' "
         f"AND a.fecha_atencion >= '2025-01-01' AND a.fecha_atencion < '2026-01-01'",
         f"SELECT COUNT(*) AS personas FROM {S}caso_ai AS c WHERE c.estado = 'ACTIVO' AND EXISTS (SELECT 1 FROM {S}ate_individual AS a "
         f"WHERE a.caso_id = c.caso_id AND a.per_id_persona = c.per_id_persona "
         f"AND a.fecha_atencion >= '2025-01-01' AND a.fecha_atencion < '2026-01-01')"],
     "checks": {"tables": [S + "caso_ai", S + "ate_individual"],
                "filter_columns": [S + "caso_ai.estado", S + "ate_individual.fecha_atencion"],
                "literals": ["ACTIVO", "2025"], "allow_exists": True,
                "count_distinct": [S + "caso_ai.per_id_persona", S + "ate_individual.per_id_persona",
                                   S + "caso_ai.caso_id", S + "ate_individual.caso_id"]}},
    {"id": "EV-9", "domain": "SIA", "kind": "cotidiana",
     "question": "¿Cuántos expedientes se cerraron porque la familia cambió de CEN?",
     "intent": "Casos cerrados con motivo TRASLADO, sin restricción de fecha.",
     "unit": "caso cerrado (caso_cierre.caso_id)",
     "expected": "Un único valor: cierres por traslado.",
     "tables": [S + "caso_cierre"], "relations": [],
     "columns": {S + "caso_cierre": [("motivo_codigo", ["filter_group"]), ("caso_id", ["count_unit"])]},
     "mode": "bag",
     "references": [f"SELECT COUNT(*) AS casos FROM {S}caso_cierre AS k WHERE k.motivo_codigo = 'TRASLADO'"],
     "checks": {"tables": [S + "caso_cierre"], "filter_columns": [S + "caso_cierre.motivo_codigo"], "literals": ["TRASLADO"]}},
    {"id": "EV-10", "domain": "MULTIBASE", "kind": "cotidiana",
     "question": "¿En cuántos CEN-CINAI hay niños con un expediente todavía sin cerrar?",
     "intent": "Establecimientos distintos con al menos un caso en estado ACTIVO (estado documentado: ACTIVO o CERRADO).",
     "unit": "establecimiento distinto",
     "expected": "Un único valor: establecimientos.",
     "tables": [S + "caso_ai", D + "RCS_ESTABLECIMIENTO"],
     "relations": [E._r(S + "caso_ai", D + "RCS_ESTABLECIMIENTO", "establecimiento_id")],
     "columns": {S + "caso_ai": [("estado", ["filter_group"]), ("establecimiento_id", ["count_unit", "join_key"])]},
     "mode": "bag",
     "references": [
         f"SELECT COUNT(DISTINCT c.establecimiento_id) AS centros FROM {S}caso_ai AS c WHERE c.estado = 'ACTIVO'",
         f"SELECT COUNT(DISTINCT e.EST_idEstablecimiento) AS centros FROM {S}caso_ai AS c "
         f"JOIN {D}RCS_ESTABLECIMIENTO AS e ON e.EST_idEstablecimiento = c.establecimiento_id WHERE c.estado = 'ACTIVO'"],
     "checks": {"tables": [S + "caso_ai"], "filter_columns": [S + "caso_ai.estado"], "literals": [["ACTIVO", "CERRADO"]],
                "count_distinct": [S + "caso_ai.establecimiento_id", D + "RCS_ESTABLECIMIENTO.EST_idEstablecimiento"]}},
]


def new_definitions():
    return [dict(q) for q in NEW_QUESTIONS]


def _results(name):
    from src.project_paths import resolve_results_path
    return resolve_results_path(name)


# ---- rescore Paso 5.2 (no Groq, no SQL Server) ----------------------------------------------
def rescore(report, items):
    """Recompute structural checks of the stored Paso 5.2 SQL with the fixed evaluator.
    Generation, validation, execution and comparison results are kept as recorded."""
    by_id = {i["id"]: i for i in items}
    rows, changes = [], []
    for row in report["rows"]:
        new = dict(row)
        if row["generated"]:
            checks = E.structural_checks(row["sql"], by_id[row["id"]]["checks"])
            if "rows_descending" in row["structural_checks"]:
                checks["rows_descending"] = row["structural_checks"]["rows_descending"]
            new["structural_checks"] = checks
        new["correct_automatic"] = bool(new["execution_accuracy"] and all(new["structural_checks"].values()))
        new["provisional_error_origin"] = E.provisional_origin(new)
        if new["structural_checks"] != row["structural_checks"] or new["correct_automatic"] != row["correct_automatic"]:
            changes.append({"id": row["id"], "before": row["structural_checks"], "after": new["structural_checks"],
                            "correct_automatic": [row["correct_automatic"], new["correct_automatic"]]})
        rows.append(new)
    return {"source": "results/ideal_context_evaluation.json", "no_new_llm_calls": True,
            "original_metrics": report["metrics"], "corrected_metrics": E.metrics(rows), "changes": changes,
            "manual_review_5_2": report.get("manual_review", {}).get("summary"), "rows": rows}


# ---- MB-2 diagnosis -------------------------------------------------------------------------
def rename_aliases(sql, mapping):
    """Rename table aliases only (alias declarations and alias-qualified columns)."""
    for old, new in mapping.items():
        sql = re.sub(rf"(?i)(\bAS\s+){re.escape(old)}\b", rf"\g<1>{new}", sql)
        sql = re.sub(rf"(?i)(?<![\w.]){re.escape(old)}\.", f"{new}.", sql)
    return sql


def diagnose_mb2(graph, items, report, references):
    item = next(i for i in items if i["id"] == "MB-2")
    original = next(r for r in report["rows"] if r["id"] == "MB-2")["sql"]
    variant = rename_aliases(original, {"of": "ofl"})
    context = E.ideal_context(graph, item)
    out = {"original_sql": original, "variant_sql": variant, "change": "alias 'of' -> 'ofl' only"}
    for name, sql in (("original", original), ("alias_only", variant)):
        try:
            result = E._execute(sql, context, item["question"])
            comparisons = [E.compare_results(ref, result, item["mode"]) | {"reference": ref["index"]}
                           for ref in references["MB-2"] if ref["status"] == "ok"]
            out[name] = {"status": "ok", "row_count": result["row_count"],
                         "execution_accuracy": any(c["match"] for c in comparisons)}
        except Exception as exc:
            out[name] = {"status": "failed", "error_type": type(exc).__name__,
                         "sql_error_number": getattr(exc, "sql_error_number", None),
                         "sql_error_category": getattr(exc, "category", None)}
    number = out["original"].get("sql_error_number")
    out["confirmed"] = (out["original"]["status"] == "failed" and number == 156
                        and out["alias_only"]["status"] == "ok" and out["alias_only"]["execution_accuracy"])
    out["interpretation"] = ("Error 156 (sintaxis cerca de una palabra clave) con el alias original y ejecución exacta "
                             "solo con el alias renombrado: causa confirmada (OF es palabra reservada)." if out["confirmed"]
                             else "Causa no confirmada; ver números de error y estado de la variante.")
    return out


# ---- generation -----------------------------------------------------------------------------
def summarize(rows):
    return {"all": E.metrics(rows), "known": E.metrics([r for r in rows if r["set"] == "known"]),
            "new": E.metrics([r for r in rows if r["set"] == "new"])}


def comparison_with_5_2(rows, report_52, rescored):
    known = {r["id"]: r for r in rows if r["set"] == "known"}
    before = {r["id"]: r for r in report_52["rows"]}
    per_question = {qid: {"5.2": {k: before[qid][k] for k in ("generated", "validated", "executed", "execution_accuracy")},
                          "5.2.1": {k: known[qid][k] for k in ("generated", "validated", "executed", "execution_accuracy")},
                          "tokens_5.2": before[qid]["usage"].get("total_tokens"), "tokens_5.2.1": known[qid]["usage"].get("total_tokens"),
                          "seconds_5.2": before[qid]["generation_seconds"], "seconds_5.2.1": known[qid]["generation_seconds"]}
                    for qid in known}
    return {"metrics_5.2_original": report_52["metrics"], "metrics_5.2_rescored": rescored["corrected_metrics"],
            "manual_5.2": report_52.get("manual_review", {}).get("summary"),
            "metrics_5.2.1_known": E.metrics(list(known.values())), "per_question": per_question}


def run_generation(graph, known_items, known_refs, new_items, new_refs):
    from src.agent_generator_langchain import SQLQueryGeneratorAgent
    generator = SQLQueryGeneratorAgent("groq", E.MODEL)
    metadata = generator.prompt_metadata()
    recorder = E.RecordingLLM(generator.llm)
    generator.llm = recorder
    pacer = E.Pacer()
    rows = []
    for group, items, refs in (("known", known_items, known_refs), ("new", new_items, new_refs)):
        for item in items:
            row = E.evaluate_one(graph, item, refs[item["id"]], generator, recorder, pacer)
            row["set"] = group
            rows.append(row)
            print(json.dumps({k: row[k] for k in ("id", "set", "generated", "validated", "executed", "execution_accuracy",
                                                   "correct_automatic", "quota_wait_seconds", "generation_seconds")}), flush=True)
    return rows, metadata


def main(argv=None):
    import os
    stage = (argv or sys.argv[1:] or ["rescore"])[0]
    os.environ["SQLSERVER_MAX_ROWS"] = str(E.MAX_ROWS)
    known = E.definitions()
    known_hash = E.definitions_hash(known)
    new = new_definitions()
    new_hash = E.definitions_hash(new)
    report_52 = json.loads(_results("ideal_context_evaluation.json").read_text(encoding="utf-8"))
    if report_52["definitions_sha256"] != known_hash:
        raise SystemExit("Paso 5.2 definitions changed; refusing to continue.")
    if stage == "rescore":
        out = rescore(report_52, known)
        _results("ideal_context_rescored.json").write_text(json.dumps(out, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
        print(json.dumps({k: out[k] for k in ("original_metrics", "corrected_metrics", "changes")}, ensure_ascii=False, indent=1))
        return 0
    graph = E.load_graph()
    known_refs = json.loads(_results("ideal_context_references.json").read_text(encoding="utf-8"))
    if known_refs["definitions_sha256"] != known_hash:
        raise SystemExit("Paso 5.2 reference results do not match the definitions.")
    if stage == "diagnose-mb2":
        out = diagnose_mb2(graph, known, report_52, known_refs["references"])
        _results("mb2_diagnosis.json").write_text(json.dumps(out, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
        print(json.dumps(out, ensure_ascii=False, indent=1))
        return 0
    new_path = _results("generator_refinement_references.json")
    if stage == "references":
        refs = E.run_references(graph, new)
        payload = {"definitions_sha256": new_hash, "references": refs,
                   "all_ok": all(r["status"] == "ok" for runs in refs.values() for r in runs)}
        new_path.write_text(json.dumps(payload, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
        for qid, runs in refs.items():
            print(qid, [(r["status"], r.get("row_count"), r.get("rows", [])[:3], r.get("error")) for r in runs])
        return 0 if payload["all_ok"] else 2
    if stage != "generate":
        raise SystemExit("stage must be rescore, diagnose-mb2, references or generate")
    new_refs = json.loads(new_path.read_text(encoding="utf-8"))
    if new_refs["definitions_sha256"] != new_hash:
        raise SystemExit("New question definitions changed after their reference run; refusing to generate.")
    rescored = json.loads(_results("ideal_context_rescored.json").read_text(encoding="utf-8"))
    rows, metadata = run_generation(graph, known, known_refs["references"], new, new_refs["references"])
    report = {"model": E.MODEL, "provider": "groq", "single_generation": True,
              "definitions_sha256": {"known_5_2": known_hash, "new_5_2_1": new_hash},
              "prompt_version": metadata["prompt_version"], "knowledge": metadata["knowledge"],
              "new_questions": [{k: q[k] for k in ("id", "domain", "kind", "question", "intent", "unit", "expected",
                                                    "mode", "references", "checks")} for q in new],
              "rows": rows, "metrics": summarize(rows),
              "comparison_with_5_2": comparison_with_5_2(rows, report_52, rescored)}
    _results("generator_refinement_evaluation.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    print(json.dumps(report["metrics"], ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
