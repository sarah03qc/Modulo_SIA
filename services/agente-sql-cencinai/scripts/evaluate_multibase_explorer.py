"""Real multibase explorer evaluation through Groq; synthetic questions, no SQL or rows.

CASES keeps the nine original questions and their historical expectations unchanged
(the legacy `passed` criterion: status, exact tables and expected edges). Paso 4.4 adds
detailed metrics from the shared battery (scripts/retrieval_battery.py): entity and
column coverage, relation recall, precision/recall/F1 against a coherent reference,
exact match, redundant and optional entities, status, sources and JOIN/COLLATE integrity.
Default run: retrieval_battery.GROQ_BATTERY_IDS (nine originals + five new questions).
"""
import json
import os
from pathlib import Path
from time import perf_counter

from src.agent_explorador_langchain import AgentExplorerLC
from src.explorador import Explorer
from src.project_paths import resolve_results_path

S = "SIA_CENCINAI.dbo."
D = "SIDINACC_LOCAL.dbo."
CASES = [
    ("SIA-1", "¿Cuántos casos de Atención Interdisciplinaria existen por estado registrado?", [S+"caso_ai"], []),
    ("SIA-2", "¿Cuántos registros de participación grupal tienen asistencia efectiva registrada?", [S+"ate_grupal_participante"], []),
    ("SID-1", "¿Cuántas personas institucionales distintas tienen una fecha de nacimiento registrada?", [D+"CAF_PERSONA"], []),
    ("SID-2", "¿Cuántos registros de detalle familiar hay por código de período registrado?", [D+"CAF_FAMILIA_DETALLE"], []),
    ("MB-1", "¿Cuántos casos SIA existen por identificador de sexo registrado en la persona institucional, no por snapshot?", [S+"caso_ai", D+"CAF_PERSONA"], [(S+"caso_ai", D+"CAF_PERSONA")]),
    ("MB-2", "¿Cuántos casos SIA hay por nombre de región institucional según el establecimiento registrado del caso, no según domicilio familiar ni snapshot?", [S+"caso_ai", D+"RCS_ESTABLECIMIENTO", D+"CAF_CAT_OFICINA_LOCAL", D+"CAF_CAT_REGION"], [(S+"caso_ai", D+"RCS_ESTABLECIMIENTO"), (D+"RCS_ESTABLECIMIENTO", D+"CAF_CAT_OFICINA_LOCAL"), (D+"CAF_CAT_OFICINA_LOCAL", D+"CAF_CAT_REGION")]),
    ("MB-3", "¿Cuántos casos SIA hay por descripción del establecimiento del catálogo SIDINACC, usando el establecimiento registrado del caso?", [S+"caso_ai", D+"RCS_ESTABLECIMIENTO"], [(S+"caso_ai", D+"RCS_ESTABLECIMIENTO")]),
    ("AMB", "¿Cuántas personas activas hay actualmente?", [], []),
    ("NO", "¿Cuál fue el presupuesto ejecutado de cada institución durante 2025?", [], []),
]
EXPECTED_STATUS = {"AMBIGUOUS": "clarification", "UNAVAILABLE": "unsupported"}


def legacy_expectation(item):
    """Historical expectation for the nine CASES; battery-derived for new questions."""
    for name, _, tables, edges in CASES:
        if name == item["id"]:
            return tables, edges
    return item["entities"] + item["intermediates"], [tuple(r[:2]) for r in item["relations"]]


def selection_metrics(item, result, graph=None):
    """Detailed metrics of one final selection against the battery expectation.

    Reference sets: required = indispensable + intermediate entities (or a valid
    alternative + intermediates). Optional acceptable entities are reported apart and
    excluded from the precision denominator; any other extra entity is redundant.
    """
    from scripts.evaluate_local_retrieval import ANSWERABLE, _integrity_ok, relation_matches

    expected_status = EXPECTED_STATUS.get(item["domain"], "ready")
    status = result.get("status")
    selected = set(result.get("tables") or [])
    metrics = {"status": status, "expected_status": expected_status, "status_ok": status == expected_status,
               "sources": result.get("sources") or [], "selected": sorted(selected)}
    if item["domain"] not in ANSWERABLE:
        metrics["no_entities_ok"] = not selected
        metrics["covered"] = metrics["status_ok"] and not selected
        return metrics
    optional_pool = set(item["acceptable"])
    best = None
    for group in [set(item["entities"])] + [set(a) for a in item["alternatives"]]:
        required = group | set(item["intermediates"])
        scored = selected - (optional_pool - required)
        tp = len(selected & required)
        precision = tp / len(scored) if scored else 0.0
        recall = tp / len(required)
        f1 = 0.0 if precision + recall == 0 else 2 * precision * recall / (precision + recall)
        candidate = {"precision": precision, "recall": recall, "f1": f1, "required": sorted(required),
                     "entities_complete": group <= selected, "exact": selected == required,
                     "exact_ignoring_optional": (selected - optional_pool) == (required - optional_pool),
                     "redundant": sorted(selected - required - optional_pool),
                     "optional_selected": sorted((selected & optional_pool) - required)}
        if best is None or (candidate["f1"], candidate["recall"]) > (best["f1"], best["recall"]):
            best = candidate
    metrics.update(best)
    relationships = result.get("relationships") or []
    found = [r for r in item["relations"] if any(relation_matches(x, r) for x in relationships)]
    metrics["relations_found"] = len(found)
    metrics["relations_expected"] = len(item["relations"])
    metrics["relation_recall"] = len(found) / len(item["relations"]) if item["relations"] else None
    output_columns = {f"{table}.{use['column']}" for table, uses in (result.get("columns_used") or {}).items()
                      for use in uses}
    expected_columns = set(item["columns"])
    metrics["column_coverage"] = (len(expected_columns & output_columns) / len(expected_columns)
                                  if expected_columns else None)
    metrics["columns_missing"] = sorted(expected_columns - output_columns)
    metrics["sources_ok"] = sorted(metrics["sources"]) == item["databases"]
    metrics["join_integrity_ok"] = (all(_integrity_ok(graph, r) for r in relationships)
                                    if graph is not None else None)
    metrics["covered"] = bool(metrics["status_ok"] and metrics["entities_complete"]
                              and metrics["relation_recall"] in (None, 1.0))
    return metrics


def summarize(records):
    """Aggregate per domain group; blocked records are counted apart."""
    from scripts.evaluate_local_retrieval import _avg, _pct
    groups = {"ALL": None, "SIA": ("SIA",), "SIDINACC": ("SIDINACC",), "MULTIBASE": ("MULTIBASE",),
              "NONANSWERABLE": ("AMBIGUOUS", "UNAVAILABLE")}
    summary = {}
    for group, domains in groups.items():
        rows = [r for r in records if "metrics" in r and (domains is None or r["domain"] in domains)]
        if not rows:
            continue
        m = [r["metrics"] for r in rows]
        answer = [x for x in m if "precision" in x]
        diagnostics = [r["result"].get("diagnostics") or {} for r in rows]
        summary[group] = {
            "questions": len(rows), "status_ok_pct": _pct(x["status_ok"] for x in m),
            "covered_pct": _pct(x["covered"] for x in m), "legacy_passed_pct": _pct(r["passed"] for r in rows),
            "entities_complete_pct": _pct(x["entities_complete"] for x in answer),
            "precision": _avg(x["precision"] for x in answer), "recall": _avg(x["recall"] for x in answer),
            "f1": _avg(x["f1"] for x in answer), "exact_pct": _pct(x["exact"] for x in answer),
            "exact_ignoring_optional_pct": _pct(x["exact_ignoring_optional"] for x in answer),
            "redundant_mean": _avg(len(x["redundant"]) for x in answer),
            "relation_recall": _avg(x["relation_recall"] for x in answer),
            "column_coverage": _avg(x["column_coverage"] for x in answer),
            "sources_ok_pct": _pct(x["sources_ok"] for x in answer),
            "join_integrity_ok_pct": _pct(x["join_integrity_ok"] for x in answer),
            "llm_calls": sum(d.get("llm_calls", 0) for d in diagnostics),
            "input_tokens": sum((r["result"].get("usage") or {}).get("input_tokens", 0) for r in rows),
            "output_tokens": sum((r["result"].get("usage") or {}).get("output_tokens", 0) for r in rows),
            "llm_seconds": round(sum(d.get("llm_seconds", 0) for d in diagnostics), 3),
            "local_seconds": round(sum(d.get("local_seconds", 0) for d in diagnostics), 3),
            "wait_seconds": round(sum(d.get("wait_seconds", 0) for d in diagnostics), 3),
        }
    return summary


def main(argv=None):
    import argparse
    from datetime import datetime, timezone
    from scripts.retrieval_battery import GROQ_BATTERY_IDS, load_battery
    battery = {item["id"]: item for item in load_battery()}
    parser = argparse.ArgumentParser()
    parser.add_argument("--ids", nargs="+", choices=sorted(battery))
    options = parser.parse_args(argv)
    ids = options.ids or list(GROQ_BATTERY_IDS)
    selected = [battery[i] for i in ids]
    path = resolve_results_path("explorer_multibase_evaluation.json")
    results = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
    if not isinstance(results, list):
        raise ValueError("Existing evaluation history must be a list")
    run = datetime.now(timezone.utc).isoformat()
    run_start = perf_counter()
    cumulative = {"input_tokens": 0, "output_tokens": 0}
    explorer = Explorer(multibase=True)
    agent = AgentExplorerLC(explorer, "groq", os.getenv("GROQ_EXPLORER_MODEL", "openai/gpt-oss-120b"))
    graph = getattr(explorer, "graph", None)
    passed_all = True
    run_records = []

    def save(record):
        diagnostics = record.get("result", {}).get("diagnostics") or record.get("diagnostics") or {}
        usage = record.get("result", {}).get("usage") or diagnostics.get("usage", {})
        for key in cumulative:
            cumulative[key] += usage.get(key, 0) or 0
        record.update(run_id=run, cumulative_seconds=round(perf_counter()-run_start, 3),
                      cumulative_usage=dict(cumulative))
        results.append(record)
        run_records.append(record)
        temp = path.with_suffix(".json.tmp")
        temp.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
        temp.replace(path)

    for item in selected:
        name, question = item["id"], item["question"]
        expected, edges = legacy_expectation(item)
        status = EXPECTED_STATUS.get(item["domain"], "ready")
        start = perf_counter()
        try:
            result = agent.retrieve(question)
        except Exception as exc:
            # Provider errors stop the battery; partial results are already saved.
            record = {"id": name, "domain": item["domain"], "status": "blocked", "error_type": type(exc).__name__,
                      "http_status": getattr(exc, "status_code", None),
                      "elapsed_seconds": round(perf_counter()-start, 3),
                      "diagnostics": getattr(agent, "last_diagnostics", {})}
            save(record)
            print(json.dumps(record, ensure_ascii=True, default=str), flush=True)
            _write_summary(path, run, run_records)
            return 1
        actual = {(r["from_table"], r["to_table"]) for r in result["relationships"]}
        passed = (result["status"] == status and set(result["tables"]) == set(expected)
                  and {tuple(e) for e in edges} <= actual)
        passed_all = passed_all and passed
        record = {"id": name, "domain": item["domain"], "phase": item.get("phase"), "question": question,
                  "expected_tables": expected, "expected_relationships": edges, "expected_status": status,
                  "passed": passed, "elapsed_seconds": round(perf_counter()-start, 3),
                  "metrics": selection_metrics(item, result, graph), "result": result}
        save(record)
        diagnostics = result.get("diagnostics") or {}
        metrics = record["metrics"]
        print(json.dumps({**{k: record[k] for k in ("id", "passed", "elapsed_seconds", "cumulative_seconds", "cumulative_usage")},
                          "status": result["status"], "sources": result["sources"],
                          "tables": result["tables"], "usage": result["usage"],
                          **{k: metrics.get(k) for k in ("covered", "f1", "exact", "redundant", "relation_recall",
                                                         "column_coverage", "join_integrity_ok")},
                          **{k: diagnostics.get(k) for k in ("llm_calls", "wait_seconds", "llm_seconds",
                                                             "local_seconds", "refinement_used")}},
                         ensure_ascii=True), flush=True)
    _write_summary(path, run, run_records)
    return 0 if passed_all else 2


def _write_summary(history_path, run, records):
    """Per-run summary next to the history (the history file itself stays a list)."""
    summary = {"run_id": run, "records": len(records), "summary": summarize(records)}
    target = Path(history_path).with_name("explorer_multibase_summary.json")
    target.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary["summary"].get("ALL", {}), ensure_ascii=True), flush=True)


if __name__ == "__main__":
    raise SystemExit(main())
