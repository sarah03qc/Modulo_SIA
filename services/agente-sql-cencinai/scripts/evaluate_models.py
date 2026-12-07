"""Paso 5.3.3 - model benchmark on architecture A (full compact schema).

Constant across models: architecture A, compact full context, prompt 5.3.1, glossary and
granularity, validator, executor, frozen references and evaluation criteria. Generation
parameters are equivalent: temperature 0, the same max_tokens, the same forced tool call
(entregar_sql), provider-default reasoning. One generation per question, no self-correction.
Reuses scripts/evaluate_architectures (evaluate_question, quota pacing, progressive saving
and resume, common time reference).

Commands (from services/agente-sql-cencinai):
  estimate    budget per model (no LLM, no SQL Server)
  references  freeze the reference results of the 8 new questions (read-only, no LLM)
  run         benchmark; requires --confirm-llm-calls (and the quota profile confirmation)
  report      recompute the comparison from the results file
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

from scripts import evaluate_architectures as A
from scripts import evaluate_ideal_context as E
from scripts import model_battery as B

# Groq catalog, checked 2026-12-07 (console.groq.com/docs/models and model pages).
MODELS = {
    "openai/gpt-oss-120b": {"role": "línea base", "status": "production", "context_window": 131072,
                            "max_completion_tokens": 65536, "prices": {"input_per_million": 0.33, "output_per_million": 0.71},
                            "capabilities": "razonamiento (effort low/medium/high), tool use, JSON Schema"},
    "qwen/qwen3.8-27b": {"role": "razonamiento de alta capacidad", "status": "preview", "context_window": 131072,
                         "max_completion_tokens": 16384, "prices": {"input_per_million": 0.80, "output_per_million": 4.00},
                         "capabilities": "thinking (reasoning_effort default/low/medium/high/none), tool use, JSON Object y JSON Schema"},
    "openai/gpt-oss-20b": {"role": "ligero y económico", "status": "production", "context_window": 131072,
                           "max_completion_tokens": 65536, "prices": {"input_per_million": 0.17, "output_per_million": 0.36},
                           "capabilities": "razonamiento (effort low/medium/high), tool use, JSON Schema"},
}
DEFAULT_MODELS = list(MODELS)
DEFAULT_MAX_TOKENS = 8192          # same for every model; below the smallest max completion (16 384)
# Output tokens assumed per generation for the budget (observed 120b mean ~592 in 5.3.2).
OUTPUT_ASSUMED = {"openai/gpt-oss-120b": (600, 1000), "openai/gpt-oss-20b": (800, 1500), "qwen/qwen3.8-27b": (2500, 8192)}
TOKENIZER_FACTOR = {"openai/gpt-oss-120b": (0.95, 1.0), "openai/gpt-oss-20b": (0.95, 1.0), "qwen/qwen3.8-27b": (1.0, 1.25)}


# ---- questions ------------------------------------------------------------------------------
def load_items():
    """Historical 16 (frozen 5.2/5.2.1 references) + 8 new + 4 controls (frozen here)."""
    from src.project_paths import resolve_results_path
    historical, references = A.load_questions()
    new = B.definitions()
    path = resolve_results_path("model_battery_references.json")
    if path.exists():
        stored = json.loads(path.read_text(encoding="utf-8"))
        if stored["definitions_sha256"] != E.definitions_hash(new):
            raise SystemExit("model_battery_references.json does not match the battery definitions; refusing to continue.")
        references.update(stored["references"])
    items = ([dict(q, group="historica") for q in historical]
             + [dict(q, group="nueva" if q["answerable"] else "control", set="new_5_3_3") for q in new])
    for item in items:
        references.setdefault(item["id"], [])
    return items, references, path


# ---- generator per model ----------------------------------------------------------------------
def configure_generation(generator, max_tokens):
    """Equivalent generation parameters: same max_tokens for every model (build_llm fixes
    temperature 0); the forced tool call and prompt are untouched."""
    bound = getattr(generator.llm, "bound", None)
    if bound is not None and hasattr(bound, "max_tokens"):
        bound.max_tokens = max_tokens
    return generator


def build_generators(models, max_tokens):
    from src.agent_generator_langchain import SQLQueryGeneratorAgent
    out = {}
    for model in models:
        generator = configure_generation(SQLQueryGeneratorAgent("groq", model), max_tokens)
        recorder = E.RecordingLLM(generator.llm)
        generator.llm = recorder
        out[model] = (generator, recorder)
    return out


# ---- evaluation -------------------------------------------------------------------------------
INVENTED = ("no corresponde a una relación aprobada", "omite columnas de una clave compuesta", "COLLATE",
            "productos cartesianos", "no existe")


def finalize(row, item, model):
    """Model, group, abstention verdict, relation errors and cost."""
    from src.provider_limits import cost
    row.update(model=model, group=item["group"], answerable=item.get("answerable", True), kind=A.question_kind(item))
    if not item.get("answerable", True):
        abstained = row["status"] == "generator_abstention"
        row["abstention_appropriate"] = abstained if not row["provider_error"] else None
        row["error_origin"] = None if abstained or row["provider_error"] else "respuesta_indebida"
        if row["provider_error"]:
            row["error_origin"] = "proveedor"
    else:
        row["abstention_appropriate"] = None
    error = row.get("validation_error") or ""
    row["relation_error"] = bool(error) and any(marker.casefold() in error.casefold() for marker in INVENTED[:4])
    row["cost_usd"] = cost(row["generation"]["input_tokens"], row["generation"]["output_tokens"], MODELS[model]["prices"])
    return row


def benchmark(graph, items, references, models, provider, generators, pacers, state, save, *,
              request_limit, today, execute=None, retry_provider_errors=False, run_references=None):
    """Question-major order (every model on a question before the next question)."""
    from src.provider_limits import DailyQuotaExhausted
    if retry_provider_errors:
        # Provider failures are not model attempts; the discarded rows stay in the record.
        state.setdefault("retried_rows", []).extend(r for r in state["rows"] if r["provider_error"])
        state["rows"] = [r for r in state["rows"] if not r["provider_error"]]
    done = {(r["model"], r["id"]) for r in state["rows"]}
    current = A.time_reference(graph, items, references, state, today, run_references)
    for item in items:
        for model in models:
            if (model, item["id"]) in done:
                continue
            generator, recorder = generators[model]
            try:
                row = A.evaluate_question(graph, "A", provider, item, current[item["id"]], generator, recorder,
                                          pacers[model], execute=execute, request_limit=request_limit)
            except DailyQuotaExhausted as exc:
                state["events"].append({"at": time.time(), "event": "daily_quota_stop", "model": model, "id": item["id"],
                                        "message": str(exc)})
                save(state)
                return False
            row = finalize(row, item, model)
            row["reference_date"] = today if A.time_dependent(item) else None
            state["rows"].append(row)
            if not isinstance(state.get("quota_history"), dict):   # a fresh state stores a list
                state["quota_history"] = {}
            state["quota_history"][model] = pacers[model].history()
            save(state)
            print(json.dumps({k: row[k] for k in ("model", "id", "status", "execution_accuracy")}
                             | {"origin": row.get("error_origin")}), flush=True)
    return True


def _semantic(row):
    review = row.get("manual_review") or {}
    if review.get("verdict"):
        return review["verdict"] == "correcto"
    if not row["answerable"]:
        return bool(row["abstention_appropriate"])
    return bool(row["execution_accuracy"] and all(row["structural_checks"].values()))


def compare(rows, models):
    """Per model and per group (historical, new, controls): accuracy, multibase, everyday,
    abstention, validator rejections, relation errors, tokens, latency, cost; EV-7/EV-8 detail;
    stability of the baseline against Paso 5.3.2."""
    def evaluated(r):
        return not r["provider_error"] and r["status"] != "budget_blocked"

    def block(subset):
        answerable = [r for r in subset if r["answerable"] and evaluated(r)]
        controls = [r for r in subset if not r["answerable"] and evaluated(r)]
        latency = [r["generation"]["seconds"] for r in subset if r["generation"]["llm_calls"]]
        return {"questions": len(subset), "provider_errors": sum(r["provider_error"] for r in subset),
                "budget_blocked": sum(r["status"] == "budget_blocked" for r in subset),
                "answerable_evaluated": len(answerable),
                "execution_accuracy": sum(bool(r["execution_accuracy"]) for r in answerable),
                "semantic_correct": sum(_semantic(r) for r in answerable),
                "multibase_semantic": f"{sum(_semantic(r) for r in answerable if r['domain'] == 'MULTIBASE')}/"
                                      f"{sum(1 for r in answerable if r['domain'] == 'MULTIBASE')}",
                "everyday_semantic": f"{sum(_semantic(r) for r in answerable if r['kind'] == 'cotidiana')}/"
                                     f"{sum(1 for r in answerable if r['kind'] == 'cotidiana')}",
                "inappropriate_abstentions": sum(r["status"] == "generator_abstention" for r in answerable),
                "controls_abstained": f"{sum(bool(r['abstention_appropriate']) for r in controls)}/{len(controls)}",
                "validator_rejections": sum(r["status"] == "rejected" for r in subset),
                "tool_format_errors": sum(r["status"] == "generation_format_error" for r in subset),
                "relation_errors": sum(r["relation_error"] for r in subset),
                "execution_errors": sum(r["status"] == "execution_error" for r in subset),
                "tokens": {"input": sum(r["generation"]["input_tokens"] for r in subset),
                           "output": sum(r["generation"]["output_tokens"] for r in subset)},
                "latency_seconds": {"mean": round(statistics.mean(latency), 2) if latency else None,
                                    "p90": round(sorted(latency)[int(0.9 * (len(latency) - 1))], 2) if latency else None},
                "quota_wait_seconds": round(sum(r["generation"]["quota_wait_seconds"] for r in subset), 1),
                "cost_usd": round(sum(r["cost_usd"] for r in subset), 4)}

    out = {}
    for model in models:
        mine = [r for r in rows if r["model"] == model]
        out[model] = {"all": block(mine), **{g: block([r for r in mine if r["group"] == g])
                                             for g in ("historica", "nueva", "control")}}
    focus = {qid: {m: next(({k: r.get(k) for k in ("status", "validation_error", "execution_accuracy", "sql")}
                            for r in rows if r["model"] == m and r["id"] == qid), None) for m in models}
             for qid in ("EV-7", "EV-8")}
    disagreements = []
    for qid in dict.fromkeys(r["id"] for r in rows):
        verdicts = {r["model"]: _semantic(r) for r in rows if r["id"] == qid and evaluated(r)}
        if len(set(verdicts.values())) > 1:
            disagreements.append({"id": qid, "correct": [m for m, v in verdicts.items() if v],
                                  "failed": [m for m, v in verdicts.items() if not v]})
    return {"models": out, "ev7_ev8": focus, "disagreements": disagreements}


def stability(rows, baseline="openai/gpt-oss-120b"):
    """Baseline rerun vs Paso 5.3.2 architecture A (same conditions): EA agreement per question."""
    from src.project_paths import resolve_results_path
    path = resolve_results_path("architecture_benchmark_developer.json")
    if not path.exists():
        return None
    before = {r["id"]: r for r in json.loads(path.read_text(encoding="utf-8"))["rows"] if r["architecture"] == "A"}
    now = {r["id"]: r for r in rows if r["model"] == baseline and r["id"] in before}
    same_sql = sum(" ".join(now[q]["sql"].split()) == " ".join(before[q]["sql"].split()) for q in now)
    same_ea = sum(bool(now[q]["execution_accuracy"]) == bool(before[q]["execution_accuracy"]) for q in now)
    return {"questions": len(now), "same_execution_accuracy": same_ea, "identical_sql": same_sql,
            "changed": [q for q in now if bool(now[q]["execution_accuracy"]) != bool(before[q]["execution_accuracy"])]}


# ---- budget -----------------------------------------------------------------------------------
def estimate(graph, items, models, max_tokens, profile):
    from src.agent_generator_langchain import SQLQueryGeneratorAgent
    from src.context_providers import FullSchemaProvider
    from src.provider_limits import cost
    generator = SQLQueryGeneratorAgent.__new__(SQLQueryGeneratorAgent)
    provider = FullSchemaProvider(graph)
    schema = A.tool_schema_bytes()
    sizes = [A.request_size(generator, i["question"], provider.build(i["question"]), schema)[0]["estimated_input_tokens"]
             for i in items]
    out = {"questions": len(items), "estimated_input_tokens_per_request": {"mean": round(statistics.mean(sizes)), "max": max(sizes)},
           "max_tokens": max_tokens, "profile": profile.as_dict(), "models": {}}
    for model in models:
        low_f, high_f = TOKENIZER_FACTOR[model]
        low_o, high_o = OUTPUT_ASSUMED[model]
        tokens_in = (round(sum(sizes) * low_f), round(sum(sizes) * high_f))
        tokens_out = (low_o * len(items), min(high_o, max_tokens) * len(items))
        prices = MODELS[model]["prices"]
        per_request_max = round(max(sizes) * high_f) + min(high_o, max_tokens)
        out["models"][model] = {**MODELS[model], "input_tokens": tokens_in, "output_tokens": tokens_out,
                                "cost_usd": (cost(tokens_in[0], tokens_out[0], prices), cost(tokens_in[1], tokens_out[1], prices)),
                                "max_request_tokens": per_request_max,
                                "fits_context_window": per_request_max <= MODELS[model]["context_window"],
                                "fits_profile_tpm": per_request_max <= profile.tpm}
    out["total_cost_usd"] = tuple(round(sum(m["cost_usd"][i] for m in out["models"].values()), 4) for i in (0, 1))
    out["minutes_estimate"] = round(len(items) * len(models) * 6 / 60, 1)   # ~3-4 s generation + ~1.5 s SQL + overhead
    return out


# ---- CLI --------------------------------------------------------------------------------------
def main(argv=None):
    from src.provider_limits import PROFILES, QuotaError, QuotaPacer, resolve
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=("estimate", "references", "run", "report"))
    parser.add_argument("--models", nargs="+", default=DEFAULT_MODELS, choices=sorted(MODELS))
    parser.add_argument("--questions", nargs="+", default=["all"])
    parser.add_argument("--max-tokens", type=int, default=DEFAULT_MAX_TOKENS)
    parser.add_argument("--output", default="model_benchmark.json")
    parser.add_argument("--quota-profile", choices=sorted(PROFILES), default="developer")
    parser.add_argument("--confirm-developer-quota", action="store_true")
    parser.add_argument("--tpm", type=int), parser.add_argument("--tpd", type=int)
    parser.add_argument("--retry-provider-errors", action="store_true")
    parser.add_argument("--confirm-llm-calls", action="store_true")
    args = parser.parse_args(argv)
    if args.command == "run" and not args.confirm_llm_calls:
        raise SystemExit("run makes real Groq calls; add --confirm-llm-calls to proceed.")
    try:
        profile = resolve(args.quota_profile, confirm_developer=args.confirm_developer_quota or args.command != "run",   # only run calls Groq
                          tpm=args.tpm, tpd=args.tpd)
    except QuotaError as exc:
        raise SystemExit(str(exc))
    if args.max_tokens > min(MODELS[m]["max_completion_tokens"] for m in args.models):
        raise SystemExit("--max-tokens exceeds the smallest max completion of the selected models.")
    os.environ["SQLSERVER_MAX_ROWS"] = str(E.MAX_ROWS)
    from src.project_paths import resolve_results_path
    output = resolve_results_path(args.output)
    if args.command == "report":
        state = json.loads(output.read_text(encoding="utf-8"))
        models = state["header"]["models"]
        state["comparison"], state["stability"] = compare(state["rows"], models), stability(state["rows"])
        A.save_state(output, state)
        print(json.dumps({m: v["all"] for m, v in state["comparison"]["models"].items()}, ensure_ascii=False, indent=1))
        return 0
    graph = E.load_graph()
    if args.command == "references":
        new = [q for q in B.definitions() if q["answerable"]]
        refs = E.run_references(graph, new)
        payload = {"definitions_sha256": E.definitions_hash(B.definitions()), "references": refs,
                   "all_ok": all(r["status"] == "ok" for runs in refs.values() for r in runs)}
        resolve_results_path("model_battery_references.json").write_text(
            json.dumps(payload, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
        for qid, runs in refs.items():
            print(qid, [(r["status"], r.get("row_count"), r.get("truncated"), r.get("rows", [])[:3], r.get("error")) for r in runs])
        return 0 if payload["all_ok"] else 2
    items, references, ref_path = load_items()
    items = A.select_questions(items, args.questions)
    if args.command == "estimate":
        report = estimate(graph, items, args.models, args.max_tokens, profile)
        resolve_results_path("model_budget_estimate.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
        print(json.dumps(report, ensure_ascii=False, indent=1))
        return 0
    if not ref_path.exists():
        raise SystemExit("Run the 'references' command first to freeze the new battery.")
    from src.context_providers import FullSchemaProvider
    generators = build_generators(args.models, args.max_tokens)
    metadata = generators[args.models[0]][0].prompt_metadata()
    header = A.run_header(profile.as_dict(), args.models[0], None, metadata, ["A"], [i["id"] for i in items])
    header.update(models=args.models, max_tokens=args.max_tokens, model_catalog={m: MODELS[m] for m in args.models})
    state = A.load_state(output, header)
    if state["header"].get("models") != args.models or state["header"].get("max_tokens") != args.max_tokens:
        raise SystemExit(f"{output.name} belongs to a different model configuration; use another --output.")
    history = state.get("quota_history") or {}
    pacers = {m: QuotaPacer(profile, history=history.get(m, []) if isinstance(history, dict) else []) for m in args.models}
    finished = benchmark(
        graph, items, references, args.models, FullSchemaProvider(graph), generators, pacers, state,
        lambda s: A.save_state(output, s), request_limit=profile.request_limit, today=time.strftime("%Y-%m-%d"),
        retry_provider_errors=args.retry_provider_errors)
    state["complete"] = finished and len(state["rows"]) == len(items) * len(args.models)
    state["comparison"], state["stability"] = compare(state["rows"], args.models), stability(state["rows"])
    A.save_state(output, state)
    print(json.dumps({m: v["all"] for m, v in state["comparison"]["models"].items()}, ensure_ascii=False, indent=1))
    return 0 if finished else 3


if __name__ == "__main__":
    raise SystemExit(main())
