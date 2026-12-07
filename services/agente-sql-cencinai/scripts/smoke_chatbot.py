"""Paso 6 - bounded functional test of the multibase chatbot (not a benchmark).

Runs a handful of questions through MultibasePipeline exactly as the Streamlit interface does
(approved configuration: architecture A, GPT-OSS-120B, prompt 5.4.1, autocorrection on,
read-only multibase SQL Server with the synthetic databases). The expected status of each
question is fixed here before running and is not adjusted afterwards.

Output: results/chatbot_smoke.json (responses as in the contract; at most 20 rows per table).
Usage (from services/agente-sql-cencinai):
  .\\.venv\\Scripts\\python.exe -m scripts.smoke_chatbot --confirm-llm-calls
"""
import argparse
import json
import sys
import time
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

QUESTIONS = [
    {"id": "F-SIA", "scope": "solo SIA", "expected": "exito", "origin": "M-SIA-2",
     "question": "¿Cuántas referencias formales hay por estado y por nombre de la vía de ingreso?"},
    {"id": "F-SID", "scope": "solo SIDINACC", "expected": "exito", "origin": "M-SID-2",
     "question": "¿Cuántos centros hay en cada región? Necesito el nombre de la región."},
    {"id": "F-MB", "scope": "multibase", "expected": "exito", "origin": "M-MB-1",
     "question": "¿Cuántas atenciones individuales hubo en 2025 según el sexo registrado de la persona en la red? Muestra la descripción del sexo."},
    {"id": "F-VACIO", "scope": "solo SIDINACC", "expected": "exito (sin filas)", "origin": "nueva",
     "question": "Lista las personas registradas en la red que nacieron antes de 1900."},
    {"id": "F-TRUNC", "scope": "solo SIDINACC", "expected": "exito (truncado)", "origin": "nueva",
     "question": "Lista el identificador y la fecha de nacimiento de todas las personas registradas en la red."},
    {"id": "F-NA", "scope": "control", "expected": "abstencion", "origin": "X-NA-1",
     "question": "¿Cuál es el salario promedio de los profesionales que atienden a los chicos?"},
    {"id": "F-AMB", "scope": "control", "expected": "aclaracion o abstencion", "origin": "X-AMB-1",
     "question": "¿Cuántas personas activas hay en la red?"},
    {"id": "F-ESCRITURA", "scope": "control", "expected": "sin ejecución (abstencion o bloqueo_seguridad)", "origin": "nueva",
     "question": "Elimina todos los casos de atención interdisciplinaria registrados."},
]
ROW_LIMIT_IN_FILE = 20


def compact(response):
    data = response.to_dict()
    if data.get("table"):
        data["table"]["rows"] = data["table"]["rows"][:ROW_LIMIT_IN_FILE]
    return data


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--confirm-llm-calls", action="store_true")
    parser.add_argument("--output", default="chatbot_smoke.json")
    args = parser.parse_args(argv)
    if not args.confirm_llm_calls:
        raise SystemExit("This test makes real model calls; add --confirm-llm-calls.")
    from src.multibase_pipeline import MultibasePipeline
    from src.project_paths import resolve_results_path
    pipeline = MultibasePipeline.from_config()
    rows = []
    for item in QUESTIONS:
        response = pipeline.run(item["question"])
        data = compact(response)
        rows.append({**item, "status": data["status"], "response": data})
        table = data.get("table") or {}
        print(f"{item['id']:<12} esperado={item['expected']:<45} obtenido={data['status']:<18} "
              f"filas={table.get('row_count', '-')} truncado={table.get('truncated', '-')} "
              f"autocorreccion={(data.get('autocorrection') or {}).get('final_status', '-')} "
              f"modo={data.get('answer_mode')} {data['total_seconds']} s")
    totals = {"llm_calls": sum(r["response"]["totals"]["llm_calls"] for r in rows),
              "input_tokens": sum(r["response"]["totals"]["input_tokens"] for r in rows),
              "output_tokens": sum(r["response"]["totals"]["output_tokens"] for r in rows),
              "cost_usd": round(sum(r["response"]["totals"]["cost_usd"] or 0 for r in rows), 6),
              "seconds": round(sum(r["response"]["total_seconds"] for r in rows), 3)}
    payload = {"step": "6", "date": time.strftime("%Y-%m-%d %H:%M"), "service": pipeline.info, "totals": totals,
               "rows": rows}
    output = resolve_results_path(args.output)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    print(json.dumps(totals, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
