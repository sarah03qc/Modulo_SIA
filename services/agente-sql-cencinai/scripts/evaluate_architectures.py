"""Paso 5.3.1 - configurable architecture benchmark (A full schema, B BM25 + graph, C explorer 4.4).

All architectures share exactly the same generator (prompt and knowledge version), validator,
executor and model. One initial generation per question, no self-correction. References are
the frozen ones of Pasos 5.2 (12 questions) and 5.2.1 (4 questions); their definition hashes
must still match. References that depend on the execution date (GETDATE) are re-executed
read-only at evaluation time and compared alongside the frozen result.

Commands (from services/agente-sql-cencinai):
  estimate  token budget and Groq compatibility per architecture; no LLM, no SQL Server
  run       the benchmark; requires --confirm-llm-calls (real Groq calls)
Examples:
  python -m scripts.evaluate_architectures estimate
  python -m scripts.evaluate_architectures run --architectures B C --questions SIA-1 MB-2 --confirm-llm-calls
"""
import argparse
import json
import math
import os
import statistics
import sys
import time
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import evaluate_ideal_context as E

DEFAULT_MODEL = E.MODEL
LIMITS = {"tpm": 8000, "tpd": 200000, "rpm": 30, "rpd": 1000, "context_window": 131072, "developer_tpm": 250000}
# Observed Paso 5.2/5.2.1 real input tokens / ceil(bytes/4): 0.999-1.050.
RATIO_MAX = 1.05
OUTPUT_EXPECTED, OUTPUT_MAX = 550, 1100      # generator output tokens observed in 5.2.1 (mean ~530, max 1014)
REQUEST_LIMIT = int(LIMITS["tpm"] * 0.95)     # do not send a single request estimated above this
ORIGINS = ("proveedor", "limite_de_cuota", "recuperacion", "abstencion_recuperacion", "abstencion_generacion",
           "generacion_sql", "validacion", "ejecucion", "interpretacion_semantica")


# ---- questions and frozen references --------------------------------------------------------
def load_questions():
    from scripts.evaluate_generator_refinement import new_definitions
    from src.project_paths import resolve_results_path
    known, new = E.definitions(), new_definitions()
    files = {"known": ("ideal_context_references.json", E.definitions_hash(known)),
             "new": ("generator_refinement_references.json", E.definitions_hash(new))}
    references = {}
    for group, (name, digest) in files.items():
        stored = json.loads(resolve_results_path(name).read_text(encoding="utf-8"))
        if stored["definitions_sha256"] != digest:
            raise SystemExit(f"Frozen references {name} do not match their definitions; refusing to continue.")
        references.update(stored["references"])
    items = [dict(q, set="known") for q in known] + [dict(q, set="new") for q in new]
    return items, references


def time_dependent(item):
    return any("GETDATE" in sql.upper() for sql in item["references"])


def select_questions(items, ids):
    if not ids or ids == ["all"]:
        return items
    unknown = set(ids) - {i["id"] for i in items}
    if unknown:
        raise SystemExit(f"Unknown questions: {sorted(unknown)}")
    return [i for i in items if i["id"] in ids]


# ---- request size ---------------------------------------------------------------------------
def tool_schema_bytes():
    from langchain_core.utils.function_calling import convert_to_openai_tool
    from src.agent_generator_langchain import entregar_sql
    return len(json.dumps(convert_to_openai_tool(entregar_sql), ensure_ascii=False).encode("utf-8"))


def request_size(generator, question, context, schema_bytes=None):
    messages = generator.build_multibase_messages(question, context)
    size = sum(len(m.content.encode("utf-8")) for m in messages) + (schema_bytes if schema_bytes is not None else tool_schema_bytes())
    return {"bytes": size, "estimated_input_tokens": math.ceil(size / 4),
            "estimated_input_tokens_max": math.ceil(size / 4 * RATIO_MAX),
            "entities": len(context.entities), "relationships": len(context.relationships)}, messages


# ---- retrieval coverage ---------------------------------------------------------------------
def _relation_key(relation):
    return (relation["from_table"], relation["to_table"], json.dumps(relation["column_pairs"], sort_keys=True))


def coverage(graph, item, context):
    """Does the context contain the ideal entities and relations (the question's needs)?"""
    ideal = E.ideal_context(graph, item)
    tables = set(context.tables())
    needed = set(ideal.tables())
    relations = {_relation_key(r) for r in context.relationships}
    needed_relations = {_relation_key(r) for r in ideal.relationships}
    return {"entities_found": len(needed & tables), "entities_needed": len(needed),
            "missing_entities": sorted(needed - tables), "relations_found": len(needed_relations & relations),
            "relations_needed": len(needed_relations), "complete": needed <= tables and needed_relations <= relations,
            "extra_entities": len(tables - needed)}


# ---- one question under one architecture ----------------------------------------------------
def classify(row):
    if row["provider_error"]:
        return "proveedor"
    if row["status"] == "budget_blocked":
        return "limite_de_cuota"
    if row["retrieval_status"] in ("clarification", "unsupported"):
        return "abstencion_recuperacion"
    if row["retrieval_status"] != "ready":
        return "recuperacion"
    if not row["generated"]:
        return "abstencion_generacion" if row["coverage"]["complete"] else "recuperacion"
    if not row["validated"]:
        return "validacion" if row["coverage"]["complete"] else "recuperacion"
    if not row["executed"]:
        return "ejecucion"
    if not row["execution_accuracy"]:
        return "interpretacion_semantica" if row["coverage"]["complete"] else "recuperacion"
    if not all(row["structural_checks"].values()):
        return "interpretacion_semantica"
    return None


def evaluate_question(graph, architecture, provider, item, references, generator, recorder, pacer,
                      execute=None, explorer_estimate=6000):
    from src.services.multibase_validation import evaluate_multibase_query
    execute = execute or E._execute
    row = {"architecture": architecture, "id": item["id"], "set": item["set"], "domain": item["domain"],
           "question": item["question"], "status": "", "retrieval_status": None, "provider_error": False,
           "provider_detail": None, "retrieval": {}, "context_size": None, "coverage": None,
           "generated": False, "sql": "", "generator_error": "", "validated": False, "validation_error": None,
           "executed": False, "execution_error": None, "sql_error_number": None, "execution_accuracy": False,
           "execution_accuracy_frozen": None, "comparison": None, "structural_checks": {},
           "generation": {"llm_calls": 0, "input_tokens": 0, "output_tokens": 0, "seconds": 0.0, "quota_wait_seconds": 0.0},
           "validation_seconds": 0.0, "execution_seconds": 0.0, "result": None, "manual_review": None}
    # retrieval
    wait = pacer.wait(explorer_estimate + E.OUTPUT_RESERVE) if architecture == "C" else 0.0
    outcome = provider.run(item["question"])
    retrieval = dict(outcome.retrieval)
    retrieval["quota_wait_seconds"] = round(retrieval.get("quota_wait_seconds", 0.0) + wait, 3)
    if retrieval.get("llm_calls"):
        pacer.spend((retrieval["input_tokens"] + retrieval["output_tokens"]) or explorer_estimate)
    row.update(retrieval=retrieval, retrieval_status=outcome.status)
    if outcome.status == "provider_error":
        row.update(status="provider_error", provider_error=True, provider_detail=outcome.message)
        row["error_origin"] = classify(row)
        return row
    if outcome.status != "ready":
        row.update(status=outcome.status, generator_error=outcome.message)
        row["error_origin"] = classify(row)
        return row
    context = outcome.context
    row["coverage"] = coverage(graph, item, context)
    size, messages = request_size(generator, item["question"], context)
    row["context_size"] = size
    row["prompt_contains_reference"] = any(ref in m.content for ref in item["references"] for m in messages)
    if size["estimated_input_tokens_max"] > REQUEST_LIMIT:
        row.update(status="budget_blocked", generator_error=f"Solicitud estimada {size['estimated_input_tokens_max']} > {REQUEST_LIMIT} tokens; no se envía.")
        row["error_origin"] = classify(row)
        return row
    # generation (one call, no self-correction)
    gen_wait = pacer.wait(size["estimated_input_tokens"] + E.OUTPUT_RESERVE)
    before = len(recorder.calls)
    started = time.perf_counter()
    generation = generator.generate_from_context(item["question"], context)
    seconds = round(time.perf_counter() - started, 3)
    call = recorder.calls[before] if len(recorder.calls) > before else {}
    usage = call.get("usage") or {}
    pacer.spend(usage.get("total_tokens") or size["estimated_input_tokens"] + E.OUTPUT_RESERVE)
    row["generation"] = {"llm_calls": 1 if call else 0, "input_tokens": usage.get("input_tokens", 0),
                         "output_tokens": usage.get("output_tokens", 0), "seconds": seconds, "quota_wait_seconds": gen_wait}
    if "error_type" in call:
        row.update(status="provider_error", provider_error=True,
                   provider_detail={"http_status": call.get("http_status"), "error_type": call.get("error_type")})
        row["error_origin"] = classify(row)
        return row
    row.update(generated=generation["success"], sql=generation["sql"], generator_error=generation["error"])
    if not generation["success"]:
        row["status"] = "generator_abstention"
        row["error_origin"] = classify(row)
        return row
    row["structural_checks"] = E.structural_checks(generation["sql"], item["checks"])
    started = time.perf_counter()
    ok, error = evaluate_multibase_query(generation["sql"], context, item["question"])
    row.update(validated=ok, validation_error=error or None, validation_seconds=round(time.perf_counter() - started, 4))
    if not ok:
        row["status"] = "rejected"
        row["error_origin"] = classify(row)
        return row
    started = time.perf_counter()
    try:
        result = execute(generation["sql"], context, item["question"])
    except Exception as exc:
        row.update(status="execution_error", execution_error=f"{type(exc).__name__}",
                   sql_error_number=getattr(exc, "sql_error_number", None),
                   execution_seconds=round(time.perf_counter() - started, 3))
        row["error_origin"] = classify(row)
        return row
    row.update(executed=True, execution_seconds=round(time.perf_counter() - started, 3),
               result={k: result[k] for k in ("columns", "row_count", "truncated")} | {"rows": result["rows"][:20]})
    matches = [dict(E.compare_results(ref, result, item["mode"]), reference=ref["index"])
               for ref in references if ref.get("status") == "ok"]
    match = next((m for m in matches if m["match"]), None)
    row.update(execution_accuracy=match is not None, comparison=match or (matches[0] if matches else None))
    frozen = item.get("_frozen_references")
    if frozen is not None:
        row["execution_accuracy_frozen"] = any(E.compare_results(ref, result, item["mode"])["match"]
                                               for ref in frozen if ref.get("status") == "ok")
    if item["checks"].get("order_desc") and match:
        column = match["mapping"][references[match["reference"]]["columns"][-1]]
        row["structural_checks"]["rows_descending"] = E.is_descending(result, column)
    row["status"] = "ok" if row["execution_accuracy"] else "inaccurate"
    row["error_origin"] = classify(row)
    return row


# ---- aggregation ----------------------------------------------------------------------------
def summarize(rows):
    def count(key, subset):
        return sum(1 for r in subset if r[key])
    out = {}
    for architecture in sorted({r["architecture"] for r in rows}):
        subset = [r for r in rows if r["architecture"] == architecture]
        model_rows = [r for r in subset if not r["provider_error"] and r["status"] != "budget_blocked"]
        sizes = [r["context_size"]["estimated_input_tokens"] for r in subset if r["context_size"]]
        correct = [r for r in model_rows if r["execution_accuracy"] and all(r["structural_checks"].values())]
        out[architecture] = {
            "questions": len(subset), "provider_errors": sum(1 for r in subset if r["provider_error"]),
            "budget_blocked": sum(1 for r in subset if r["status"] == "budget_blocked"),
            "evaluated": len(model_rows),
            "execution_accuracy": count("execution_accuracy", model_rows),
            "correct_automatic": len(correct),
            "semantic_manual": None,     # filled by manual review after a real run
            "retrieval_complete": sum(1 for r in model_rows if r["coverage"] and r["coverage"]["complete"]),
            "abstentions": {"retrieval": sum(1 for r in subset if r["retrieval_status"] in ("clarification", "unsupported")),
                            "generation": sum(1 for r in subset if r["status"] == "generator_abstention")},
            "errors_by_origin": {o: sum(1 for r in subset if r.get("error_origin") == o) for o in ORIGINS},
            "llm_calls": {"retrieval": sum(r["retrieval"].get("llm_calls", 0) for r in subset),
                          "generation": sum(r["generation"]["llm_calls"] for r in subset)},
            "tokens": {"retrieval": {k: sum(r["retrieval"].get(k, 0) for r in subset) for k in ("input_tokens", "output_tokens")},
                       "generation": {k: sum(r["generation"][k] for r in subset) for k in ("input_tokens", "output_tokens")}},
            "seconds": {"retrieval": round(sum(r["retrieval"].get("seconds", 0) for r in subset), 3),
                        "generation": round(sum(r["generation"]["seconds"] for r in subset), 3),
                        "validation": round(sum(r["validation_seconds"] for r in subset), 3),
                        "execution": round(sum(r["execution_seconds"] for r in subset), 3)},
            "quota_wait_seconds": round(sum(r["retrieval"].get("quota_wait_seconds", 0) + r["generation"]["quota_wait_seconds"]
                                            for r in subset), 3),
            "context_tokens": {"mean": round(statistics.mean(sizes)) if sizes else None, "max": max(sizes) if sizes else None},
        }
    return out


# ---- estimate (no LLM, no SQL Server) -------------------------------------------------------
def explorer_history():
    """Real Paso 4.4 explorer usage per question (input+output tokens, calls)."""
    from src.project_paths import resolve_results_path
    rows = json.loads(resolve_results_path("explorer_multibase_evaluation.json").read_text(encoding="utf-8"))
    usage = []
    for row in rows:
        result = row.get("result") or {}
        u = result.get("usage") or {}
        if u.get("input_tokens"):
            usage.append((u["input_tokens"] + u.get("output_tokens", 0), result.get("llm_calls") or 1))
    tokens = [u for u, _ in usage]
    return {"questions": len(usage), "tokens_mean": round(statistics.mean(tokens)), "tokens_max": max(tokens),
            "calls_mean": round(statistics.mean(c for _, c in usage), 2), "calls_max": max(c for _, c in usage)}


def estimate(graph, explorer, items, architectures):
    from src.agent_generator_langchain import SQLQueryGeneratorAgent
    from src.context_providers import build_provider
    generator = SQLQueryGeneratorAgent.__new__(SQLQueryGeneratorAgent)
    schema = tool_schema_bytes()
    history = explorer_history() if "C" in architectures else None
    report = {"limits": LIMITS, "request_limit": REQUEST_LIMIT, "ratio_max": RATIO_MAX,
              "output_tokens": {"expected": OUTPUT_EXPECTED, "max": OUTPUT_MAX},
              "metadata": generator.prompt_metadata(), "architectures": {}}
    for architecture in architectures:
        per = []
        for item in items:
            if architecture == "C":
                # The explorer's selection is unknown without the LLM: use the ideal context as a
                # lower bound for the generator request and the 4.4 history for retrieval.
                size, _ = request_size(generator, item["question"], E.ideal_context(graph, item), schema)
                retrieval = {"tokens": history["tokens_mean"], "calls": history["calls_mean"]}
            else:
                provider = build_provider(architecture, graph=graph, explorer=explorer)
                built = provider.build(item["question"])
                context = built[0] if architecture == "B" else built
                size, _ = request_size(generator, item["question"], context, schema)
                retrieval = {"tokens": 0, "calls": 0}
            per.append({"id": item["id"], **size, "retrieval": retrieval})
        generation_tokens = [p["estimated_input_tokens_max"] + OUTPUT_EXPECTED for p in per]
        total = sum(generation_tokens) + sum(p["retrieval"]["tokens"] for p in per)
        blocked = [p["id"] for p in per if p["estimated_input_tokens_max"] > REQUEST_LIMIT]
        calls = len(per) + sum(p["retrieval"]["calls"] for p in per)
        report["architectures"][architecture] = {
            "questions": len(per), "per_question": per,
            "generator_request_tokens": {"mean": round(statistics.mean(p["estimated_input_tokens"] for p in per)),
                                         "max": max(p["estimated_input_tokens_max"] for p in per)},
            "estimated_total_tokens": total, "llm_calls": round(calls, 1),
            "blocked_on_free_tier": blocked,
            "fits_context_window": max(p["estimated_input_tokens_max"] for p in per) + OUTPUT_MAX < LIMITS["context_window"],
            "fits_free_tpd": total <= LIMITS["tpd"],
            "minimum_minutes_at_free_tpm": round(total / (LIMITS["tpm"] * E.TPM_MARGIN), 1),
            "fits_developer_tpm_per_request": max(p["estimated_input_tokens_max"] for p in per) + OUTPUT_MAX < LIMITS["developer_tpm"],
            "note": ("Retrieval tokens from the Paso 4.4 explorer history; generator size uses the ideal context as a lower bound."
                     if architecture == "C" else "Exact local context; tokens estimated as bytes/4 with the observed ratio."),
        }
    if "C" in architectures:
        report["explorer_history"] = history
    runnable = {k: a for k, a in report["architectures"].items() if len(a["blocked_on_free_tier"]) < a["questions"]}
    combined = sum(a["estimated_total_tokens"] for a in runnable.values())
    report["free_tier"] = {"runnable_architectures": sorted(runnable), "combined_tokens": combined,
                           "fits_one_day": combined <= LIMITS["tpd"],
                           "days_needed": math.ceil(combined / LIMITS["tpd"]) if combined else 0}
    return report


# ---- run ------------------------------------------------------------------------------------
def refresh_time_dependent(graph, items, references):
    """Re-execute (read-only) the frozen reference SQL of date-dependent questions."""
    fresh = E.run_references(graph, [i for i in items if time_dependent(i)])
    for item in items:
        if item["id"] in fresh:
            item["_frozen_references"] = references[item["id"]]
            references = dict(references, **{item["id"]: fresh[item["id"]]})
    return references


def run(graph, items, references, architectures, providers, generator, recorder, pacer, execute=None):
    rows = []
    for architecture in architectures:
        for item in items:
            row = evaluate_question(graph, architecture, providers[architecture], item, references[item["id"]],
                                    generator, recorder, pacer, execute=execute)
            rows.append(row)
            print(json.dumps({k: row[k] for k in ("architecture", "id", "status", "execution_accuracy")}
                             | {"origin": row.get("error_origin")}), flush=True)
    return rows


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=("estimate", "run"))
    parser.add_argument("--architectures", nargs="+", default=["A", "B", "C"], choices=("A", "B", "C"))
    parser.add_argument("--questions", nargs="+", default=["all"])
    parser.add_argument("--model", default=DEFAULT_MODEL, help="generator model (shared by all architectures)")
    parser.add_argument("--explorer-model", default=None, help="explorer model for C (default: --model)")
    parser.add_argument("--output", default=None, help="results file name")
    parser.add_argument("--confirm-llm-calls", action="store_true", help="required for run (real Groq calls)")
    args = parser.parse_args(argv)
    if args.command == "run" and not args.confirm_llm_calls:
        raise SystemExit("run makes real Groq calls; add --confirm-llm-calls to proceed.")
    os.environ["SQLSERVER_MAX_ROWS"] = str(E.MAX_ROWS)
    from src.explorador import Explorer
    from src.project_paths import resolve_results_path
    items, references = load_questions()
    items = select_questions(items, args.questions)
    graph = E.load_graph()
    explorer = Explorer(multibase=True) if {"B", "C"} & set(args.architectures) or args.command == "estimate" else None
    if args.command == "estimate":
        report = estimate(graph, explorer, items, args.architectures)
        path = resolve_results_path(args.output or "architecture_budget_estimate.json")
        path.write_text(json.dumps(report, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
        print(json.dumps({k: {x: v[x] for x in ("generator_request_tokens", "estimated_total_tokens", "llm_calls",
                                                "blocked_on_free_tier", "fits_free_tpd", "minimum_minutes_at_free_tpm")}
                              for k, v in report["architectures"].items()} | {"free_tier": report["free_tier"]},
                             ensure_ascii=False, indent=1))
        return 0
    from src.agent_explorador_langchain import AgentExplorerLC
    from src.agent_generator_langchain import SQLQueryGeneratorAgent
    from src.context_providers import build_provider
    generator = SQLQueryGeneratorAgent("groq", args.model)
    recorder = E.RecordingLLM(generator.llm)
    generator.llm = recorder
    agent = AgentExplorerLC(explorer, "groq", args.explorer_model or args.model) if "C" in args.architectures else None
    providers = {a: build_provider(a, graph=graph, explorer=explorer, agent=agent) for a in args.architectures}
    references = refresh_time_dependent(graph, items, references)
    rows = run(graph, items, references, args.architectures, providers, generator, recorder, E.Pacer())
    report = {"model": args.model, "explorer_model": args.explorer_model or args.model, "provider": "groq",
              "single_generation": True, "metadata": generator.prompt_metadata(),
              "architectures": args.architectures, "questions": [i["id"] for i in items],
              "rows": rows, "summary": summarize(rows)}
    path = resolve_results_path(args.output or "architecture_benchmark.json")
    path.write_text(json.dumps(report, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    print(json.dumps(report["summary"], ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
