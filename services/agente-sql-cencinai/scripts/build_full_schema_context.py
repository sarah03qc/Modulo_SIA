"""Paso 5.1 - compact representation of the whole eligible multibase schema (experimental).

Builds strategy-A input from the verified graph without sending anything to an LLM and
measures it. Outputs (local, experimental):
  artifacts/experimental/full_schema_compact.json          column descriptions included
  artifacts/experimental/full_schema_compact_minimal.json  names, types and flags only
  results/full_schema_context_size.json                    sizes and provider compatibility

Token figures are estimates unless an o200k tokenizer (gpt-oss family) is available
locally; the exact count is otherwise only known from the provider's usage field.
Usage (from services/agente-sql-cencinai): .\\.venv\\Scripts\\python.exe -m scripts.build_full_schema_context
"""
import hashlib
import json
import pickle
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.multibase_context import CALIBRATION, compact_payload, full_schema_context, serialize, size_report
from src.project_paths import ARTIFACTS_DIR, ensure_dir, resolve_multibase_artifact_path, resolve_results_path

# Provider limits for openai/gpt-oss-120b on Groq (console.groq.com/docs/rate-limits and the
# model page, consulted 2026-12-05). A single request above the TPM limit is rejected (HTTP 413),
# as observed in Paso 4.1 on this account.
LIMITS = {"model": "openai/gpt-oss-120b", "tier": "on_demand (free)", "tpm": 8000, "tpd": 200000,
          "rpm": 30, "context_window": 131072, "developer_plan_tpm": 250000, "local_budget_bytes4": 6000}


def load_verified_graph():
    """Deserialize the graph only after checking its SHA-256 against the manifest."""
    manifest = json.loads(resolve_multibase_artifact_path("development_manifest.json").read_bytes())
    data = resolve_multibase_artifact_path("graph.pkl").read_bytes()
    if hashlib.sha256(data).hexdigest() != manifest["artifacts"]["graph.pkl"]:
        raise ValueError("Multibase graph SHA-256 mismatch")
    return pickle.loads(data)


def exact_counter():
    """o200k_base tokenizer when available offline; None otherwise (no download attempted)."""
    try:
        import tiktoken
        encoding = tiktoken.get_encoding("o200k_base")
    except Exception:
        return None
    return "tiktoken o200k_base", lambda text: len(encoding.encode(text))


def generator_request_text(question, context, column_descriptions):
    """Everything the generator would send: system prompt, rules, question, context, tool schema."""
    from langchain_core.utils.function_calling import convert_to_openai_tool
    from src.agent_generator_langchain import MULTIBASE_SYSTEM_PROMPT, entregar_sql
    payload = compact_payload(context, column_descriptions=column_descriptions)
    rules = payload.pop("rules")
    human = f"Pregunta del usuario: {question}\n\nContexto multibase (JSON compacto, estrategia {context.strategy}):\n{serialize(payload)}"
    tool = json.dumps(convert_to_openai_tool(entregar_sql), ensure_ascii=False)
    return MULTIBASE_SYSTEM_PROMPT + rules + "\n" + human + "\n" + tool


def compatibility(report):
    high = report["estimated_tokens_range"]["max"]
    low = report["estimated_tokens_range"]["min"]
    return {
        "fits_context_window": high <= LIMITS["context_window"],
        "fits_single_request_tpm_free": high <= LIMITS["tpm"],
        "exceeds_single_request_tpm_free_even_at_min": low > LIMITS["tpm"],
        "fits_local_budget": report["estimated_tokens_bytes4"] <= LIMITS["local_budget_bytes4"],
        "fits_developer_plan_tpm": high <= LIMITS["developer_plan_tpm"],
        "requests_per_minute_free_at_max": LIMITS["tpm"] // high if high else None,
        "requests_per_day_free_at_max": LIMITS["tpd"] // high if high else None,
    }


def main():
    graph = load_verified_graph()
    context = full_schema_context(graph)
    counter = exact_counter()
    relations = context.relationships
    inventory = {
        "entities": len(context.entities),
        "entities_by_database": {db: sum(1 for e in context.entities.values() if e["database"] == db)
                                 for db in context.databases()},
        "columns": sum(len(e["columns"]) for e in context.entities.values()),
        "relationships": len(relations),
        "composite_relationships": sum(1 for r in relations if len(r["column_pairs"]) > 1),
        "collate_relationships": sum(1 for r in relations if r.get("collation")),
        "cross_database_relationships": sum(1 for r in relations
                                            if r["from_table"].split(".")[0] != r["to_table"].split(".")[0]),
    }
    out_dir = ensure_dir(ARTIFACTS_DIR / "experimental")
    question = "¿Cuántos casos SIA hay por nombre de región institucional según el establecimiento registrado del caso?"
    variants = {}
    for label, descriptions, filename in (("with_column_descriptions", True, "full_schema_compact.json"),
                                          ("minimal", False, "full_schema_compact_minimal.json")):
        payload = compact_payload(context, column_descriptions=descriptions)
        text = serialize(payload)
        (out_dir / filename).write_text(text, encoding="utf-8")
        payload_report = size_report(text, counter)
        request_report = size_report(generator_request_text(question, context, descriptions), counter)
        variants[label] = {"artifact": f"artifacts/experimental/{filename}", "payload": payload_report,
                           "generator_request": request_report,
                           "compatibility": compatibility(request_report)}
    result = {"inventory": inventory, "limits": LIMITS, "calibration": CALIBRATION,
              "exact_count_available": counter is not None, "variants": variants,
              "note": "No request was sent to Groq. Estimated tokens are heuristics; the exact count "
                      "is only known from the provider usage field or an offline o200k tokenizer."}
    path = resolve_results_path("full_schema_context_size.json")
    path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
