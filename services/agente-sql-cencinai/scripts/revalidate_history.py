"""Paso 5.3.1 - re-validate the historical generated SQL with the corrected validator (no Groq).

Sources: results/ideal_context_evaluation.json (Paso 5.2) and
results/generator_refinement_evaluation.json (Paso 5.2.1). Every stored SQL is validated
again with the same ideal context; only the SQL the corrected validator approves is
executed (read-only) and compared with the frozen references. Date-dependent references
(GETDATE) are also re-executed so that both comparisons are reported.
Original and corrected metrics are kept apart.

Usage: python -m scripts.revalidate_history [--no-execute]
"""
import json
import os
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import evaluate_ideal_context as E

FOCUS = ("EV-5", "MB-2", "EV-7", "EV-8")
SOURCES = (("5.2", "ideal_context_evaluation.json"), ("5.2.1", "generator_refinement_evaluation.json"))


def _metrics(rows, validated_key, executed_key, accuracy_key):
    return {"generated": sum(r["generated"] for r in rows), "validated": sum(bool(r[validated_key]) for r in rows),
            "executed": sum(bool(r[executed_key]) for r in rows), "execution_accuracy": sum(bool(r[accuracy_key]) for r in rows),
            "total": len(rows)}


def revalidate(graph, items, references, sources, execute=None, fresh=None):
    from src.services.multibase_validation import evaluate_multibase_query
    if execute is None:
        execute = E._execute          # execute=False: validation only
    fresh = fresh or {}
    by_id = {i["id"]: i for i in items}
    out = {}
    for step, report in sources:
        rows = []
        for row in report["rows"]:
            item = by_id[row["id"]]
            new = {"id": row["id"], "focus": row["id"] in FOCUS, "generated": row["generated"], "sql": row["sql"],
                   "original": {"validated": row["validated"], "validation_error": row["validation_error"],
                                "executed": row["executed"], "execution_accuracy": row["execution_accuracy"]},
                   "validated": False, "validation_error": None, "executed": False, "execution_accuracy": False,
                   "execution_accuracy_fresh": None, "execution_error": None, "sql_error_number": None}
            if row["generated"]:
                context = E.ideal_context(graph, item)
                ok, error = evaluate_multibase_query(row["sql"], context, item["question"])
                new.update(validated=ok, validation_error=error or None)
                if ok and execute is not False:
                    try:
                        result = execute(row["sql"], context, item["question"])
                        new["executed"] = True
                        new["execution_accuracy"] = any(E.compare_results(ref, result, item["mode"])["match"]
                                                        for ref in references[row["id"]] if ref["status"] == "ok")
                        if row["id"] in fresh:
                            new["execution_accuracy_fresh"] = any(E.compare_results(ref, result, item["mode"])["match"]
                                                                  for ref in fresh[row["id"]] if ref["status"] == "ok")
                        new["result"] = {"columns": result["columns"], "row_count": result["row_count"], "rows": result["rows"][:10]}
                    except Exception as exc:
                        new.update(execution_error=type(exc).__name__, sql_error_number=getattr(exc, "sql_error_number", None))
            new["changed"] = (new["validated"], new["executed"], new["execution_accuracy"]) != (
                row["validated"], row["executed"], row["execution_accuracy"])
            rows.append(new)
        originals = [dict(r["original"], generated=r["generated"]) for r in rows]
        out[step] = {"original_metrics": _metrics(originals, "validated", "executed", "execution_accuracy"),
                     "corrected_validator_metrics": _metrics(rows, "validated", "executed", "execution_accuracy"),
                     "focus": [r for r in rows if r["focus"]], "changed": [r["id"] for r in rows if r["changed"]],
                     "rows": rows}
    return out


def main(argv=None):
    from src.project_paths import resolve_results_path
    from scripts.evaluate_architectures import load_questions, time_dependent
    argv = argv if argv is not None else sys.argv[1:]
    os.environ["SQLSERVER_MAX_ROWS"] = str(E.MAX_ROWS)
    items, references = load_questions()
    graph = E.load_graph()
    sources = [(step, json.loads(resolve_results_path(name).read_text(encoding="utf-8"))) for step, name in SOURCES]
    execute = False if "--no-execute" in argv else None
    fresh = {} if execute is False else E.run_references(graph, [i for i in items if time_dependent(i)])
    out = revalidate(graph, items, references, sources, execute=execute, fresh=fresh)
    out["note"] = "Sin llamadas a Groq. Solo se ejecutan los SQL que aprueba el validador corregido."
    resolve_results_path("history_revalidation.json").write_text(json.dumps(out, ensure_ascii=False, indent=1, default=str),
                                                                encoding="utf-8")
    for step in ("5.2", "5.2.1"):
        print(step, out[step]["original_metrics"], "->", out[step]["corrected_validator_metrics"], "changed:", out[step]["changed"])
        for r in out[step]["focus"]:
            print("  ", r["id"], "valid", r["validated"], r["validation_error"], "exec", r["executed"], "EA", r["execution_accuracy"],
                  "fresh", r["execution_accuracy_fresh"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
