"""Nine synthetic evaluation questions; no SQL or institutional rows."""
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


def main(argv=None):
    import argparse
    from datetime import datetime, timezone
    parser = argparse.ArgumentParser()
    parser.add_argument("--ids", nargs="+", choices=[c[0] for c in CASES])
    options = parser.parse_args(argv)
    selected = [c for c in CASES if options.ids is None or c[0] in options.ids]
    path = resolve_results_path("explorer_multibase_evaluation.json")
    results = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
    if not isinstance(results, list):
        raise ValueError("Existing evaluation history must be a list")
    run = datetime.now(timezone.utc).isoformat()
    run_start = perf_counter()
    cumulative = {"input_tokens": 0, "output_tokens": 0}
    explorer = Explorer(multibase=True)
    agent = AgentExplorerLC(explorer, "groq", os.getenv("GROQ_EXPLORER_MODEL", "openai/gpt-oss-120b"))
    passed_all = True

    def save(record):
        diagnostics = record.get("result", {}).get("diagnostics") or record.get("diagnostics") or {}
        usage = record.get("result", {}).get("usage") or diagnostics.get("usage", {})
        for key in cumulative:
            cumulative[key] += usage.get(key, 0) or 0
        record.update(run_id=run, cumulative_seconds=round(perf_counter()-run_start, 3),
                      cumulative_usage=dict(cumulative))
        results.append(record)
        temp = path.with_suffix(".json.tmp")
        temp.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
        temp.replace(path)

    for name, question, expected, edges in selected:
        status = {"AMB": "clarification", "NO": "unsupported"}.get(name, "ready")
        start = perf_counter()
        try:
            result = agent.retrieve(question)
        except Exception as exc:
            record = {"id": name, "status": "blocked", "error_type": type(exc).__name__,
                      "http_status": getattr(exc, "status_code", None),
                      "elapsed_seconds": round(perf_counter()-start, 3),
                      "diagnostics": getattr(agent, "last_diagnostics", {})}
            save(record)
            print(json.dumps(record, ensure_ascii=True), flush=True)
            return 1
        actual = {(r["from_table"], r["to_table"]) for r in result["relationships"]}
        passed = (result["status"] == status and set(result["tables"]) == set(expected)
                  and set(edges) <= actual)
        passed_all = passed_all and passed
        record = {"id": name, "question": question, "expected_tables": expected,
                  "expected_relationships": edges, "expected_status": status,
                  "passed": passed, "elapsed_seconds": round(perf_counter()-start, 3),
                  "result": result}
        save(record)
        diagnostics = result.get("diagnostics") or {}
        print(json.dumps({**{k: record[k] for k in ("id", "passed", "elapsed_seconds", "cumulative_seconds", "cumulative_usage")},
                          "status": result["status"], "sources": result["sources"],
                          "tables": result["tables"], "usage": result["usage"],
                          **{k: diagnostics.get(k) for k in ("llm_calls", "wait_seconds", "llm_seconds",
                                                             "local_seconds", "refinement_used")}},
                         ensure_ascii=True), flush=True)
    return 0 if passed_all else 2


if __name__ == "__main__":
    raise SystemExit(main())