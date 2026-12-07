"""Paso 5.4.2 - joint evaluation: corrected knowledge (5.4.1) + controlled self-correction.

Architecture A, GPT-OSS-120B, prompt 5.4.1 with the semantic overlay. The 24 answerable
questions and 4 controls of Paso 5.3.3. For each question ONE initial generation is
recorded and scored (first attempt); a correction call happens only when the validator
returns a recoverable diagnostic, and the final result is scored from the same run.
Only validated SQL is executed (the executor validates again). Progressive saving and resume.

Commands (from services/agente-sql-cencinai):
  run      requires --confirm-llm-calls (Groq Developer profile confirmation)
  report   recompute the comparison (5.3.3 vs first attempt vs final)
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
from scripts import evaluate_models as M

MODEL = "openai/gpt-oss-120b"
RELATIONAL_CODES = {"UNAPPROVED_JOIN", "INCOMPLETE_COMPOSITE_KEY", "MISSING_COLLATE", "CARTESIAN_PRODUCT",
                    "COMPUTED_JOIN_KEY", "OR_IN_JOIN"}


class PacedRecorder(E.RecordingLLM):
    """RecordingLLM that paces every call (initial and correction) on the shared quota window."""

    def __init__(self, llm, pacer):
        super().__init__(llm)
        self.pacer = pacer

    def invoke(self, messages, *args, **kwargs):
        estimated = math.ceil(sum(len(m.content.encode("utf-8")) for m in messages) / 4) + E.OUTPUT_RESERVE
        wait = self.pacer.wait(estimated)
        try:
            return super().invoke(messages, *args, **kwargs)
        finally:
            call = self.calls[-1]
            call["quota_wait_seconds"] = wait
            usage = call.get("usage") or {}
            self.pacer.spend(usage.get("total_tokens") or estimated)


def score(item, references, sql, context, execute):
    """Execute validated SQL once and compare with the frozen references."""
    out = {"executed": False, "execution_accuracy": False, "structural_checks": {}, "execution_error": None, "result": None}
    if item.get("answerable", True):
        out["structural_checks"] = E.structural_checks(sql, item["checks"])
    try:
        result = execute(sql, context, item["question"])
    except Exception as exc:
        out.update(execution_error=type(exc).__name__, sql_error_number=getattr(exc, "sql_error_number", None))
        return out
    out.update(executed=True, result={k: result[k] for k in ("columns", "row_count", "truncated")} | {"rows": result["rows"][:10]})
    if item.get("answerable", True):
        matches = [E.compare_results(ref, result, item["mode"]) for ref in references if ref.get("status") == "ok"]
        out["execution_accuracy"] = any(m["match"] for m in matches)
    return out


def _call_info(recorder, start, end):
    calls = recorder.calls[start:end]
    return {"llm_calls": len(calls), "input_tokens": sum((c.get("usage") or {}).get("input_tokens", 0) for c in calls),
            "output_tokens": sum((c.get("usage") or {}).get("output_tokens", 0) for c in calls),
            "seconds": round(sum(c.get("seconds", 0) for c in calls), 3),
            "quota_wait_seconds": round(sum(c.get("quota_wait_seconds", 0) for c in calls), 3),
            "provider_errors": [{"http_status": c.get("http_status"), "error_type": c.get("error_type"),
                                 "message": (c.get("error") or "")[:300]} for c in calls if "error_type" in c]}


def evaluate_item(item, references, context, generator, recorder, config, execute):
    from src.sql_autocorrection import generate_with_autocorrection
    before = len(recorder.calls)
    record = generate_with_autocorrection(generator, item["question"], context, config)
    first_calls = 1 if len(recorder.calls) > before else 0
    row = {"id": item["id"], "group": item["group"], "domain": item["domain"], "kind": A.question_kind(item),
           "answerable": item.get("answerable", True), "record": record,
           "first_calls": _call_info(recorder, before, before + first_calls),
           "correction_calls": _call_info(recorder, before + first_calls, len(recorder.calls))}
    provider = row["first_calls"]["provider_errors"] + row["correction_calls"]["provider_errors"]
    row["provider_error"] = bool(provider) and not all(A.is_model_format_error(p) for p in provider)
    first, final = record["first"], record["final"]
    row["first_eval"] = score(item, references, first["sql"], context, execute) if first["valid"] else None
    if final["valid"] and final["source"] == "correction":
        row["final_eval"] = score(item, references, final["sql"], context, execute)
    else:
        row["final_eval"] = row["first_eval"] if final["valid"] else None
    for stage, evaluation, valid in (("first", row["first_eval"], first["valid"]), ("final", row["final_eval"], final["valid"])):
        if item.get("answerable", True):
            row[f"{stage}_accuracy"] = bool(evaluation and evaluation["execution_accuracy"])
            row[f"{stage}_checks_ok"] = bool(evaluation and all(evaluation["structural_checks"].values()))
        elif stage == "first":
            row["first_abstention_appropriate"] = not first["generated"]
        else:      # a control is answered correctly only by not producing executable SQL
            correction = record["correction"]
            row["final_abstention_appropriate"] = not final["valid"] and (
                not first["generated"] or bool(correction and not correction["generated"]))
    row["recovered"] = bool(record["correction"] and final["valid"] and row.get("final_accuracy"))
    prices = M.MODELS[MODEL]["prices"]
    from src.provider_limits import cost
    tokens_in = row["first_calls"]["input_tokens"] + row["correction_calls"]["input_tokens"]
    tokens_out = row["first_calls"]["output_tokens"] + row["correction_calls"]["output_tokens"]
    row["cost_usd"] = cost(tokens_in, tokens_out, prices)
    return row


def run(graph, items, references, context, generator, recorder, config, state, save, *, today, execute=None,
        run_references=None):
    from src.provider_limits import DailyQuotaExhausted
    execute = execute or E._execute
    done = {r["id"] for r in state["rows"]}
    current = A.time_reference(graph, items, references, state, today, run_references)
    for item in items:
        if item["id"] in done:
            continue
        try:
            row = evaluate_item(item, current[item["id"]], context, generator, recorder, config, execute)
        except DailyQuotaExhausted as exc:
            state["events"].append({"at": time.time(), "event": "daily_quota_stop", "id": item["id"], "message": str(exc)})
            save(state)
            return False
        row["reference_date"] = today if A.time_dependent(item) else None
        state["rows"].append(row)
        state["quota_history"] = recorder.pacer.history()
        save(state)
        print(json.dumps({"id": row["id"], "first": row["record"]["first"]["valid"], "final": row["record"]["final"]["status"],
                          "first_acc": row.get("first_accuracy"), "final_acc": row.get("final_accuracy")}), flush=True)
    return True


# ---- comparison ---------------------------------------------------------------------------------
def _semantic(row, stage):
    review = (row.get("manual_review") or {}).get(stage) or {}
    if review.get("verdict"):
        return review["verdict"] == "correcto"
    if not row["answerable"]:
        return row[f"{stage}_abstention_appropriate"]
    return bool(row[f"{stage}_accuracy"] and row[f"{stage}_checks_ok"])


def summarize(rows):
    answerable = [r for r in rows if r["answerable"] and not r["provider_error"]]
    controls = [r for r in rows if not r["answerable"] and not r["provider_error"]]

    def stage_block(stage):
        diag = (lambda r: r["record"]["first"]["diagnostic"]) if stage == "first" else (
            lambda r: (r["record"]["correction"] or {}).get("diagnostic") or r["record"]["first"]["diagnostic"])
        valid = (lambda r: r["record"]["first"]["valid"]) if stage == "first" else (lambda r: r["record"]["final"]["valid"])
        codes = {}
        for r in rows:
            d = diag(r)
            if d and not d["ok"] and not valid(r):
                codes[d["code"]] = codes.get(d["code"], 0) + 1
        return {"execution_accuracy": sum(r[f"{stage}_accuracy"] for r in answerable),
                "semantic_correct": sum(_semantic(r, stage) for r in answerable),
                "answerable": len(answerable),
                "multibase_semantic": f"{sum(_semantic(r, stage) for r in answerable if r['domain'] == 'MULTIBASE')}/"
                                      f"{sum(1 for r in answerable if r['domain'] == 'MULTIBASE')}",
                "everyday_semantic": f"{sum(_semantic(r, stage) for r in answerable if r['kind'] == 'cotidiana')}/"
                                     f"{sum(1 for r in answerable if r['kind'] == 'cotidiana')}",
                "historical_semantic": sum(_semantic(r, stage) for r in answerable if r["group"] == "historica"),
                "new_semantic": sum(_semantic(r, stage) for r in answerable if r["group"] == "nueva"),
                "abstentions_on_answerable": sum(not r["record"]["first"]["generated"] for r in answerable),
                "controls_abstained": f"{sum(_semantic(r, stage) for r in controls)}/{len(controls)}",
                "rejected": sum(1 for r in rows if r["record"]["first"]["generated"] and not valid(r)),
                "relational_rejections": sum(v for k, v in codes.items() if k in RELATIONAL_CODES),
                "rejections_by_code": codes}
    llm = lambda key: sum(r["first_calls"][key] + r["correction_calls"][key] for r in rows)
    latency = [r["first_calls"]["seconds"] + r["correction_calls"]["seconds"] for r in rows]
    return {"first_attempt": stage_block("first"), "final": stage_block("final"),
            "corrections_attempted": sum(r["record"]["corrections_attempted"] for r in rows),
            "recovered": [r["id"] for r in rows if r["recovered"]],
            "correction_outcomes": {r["id"]: r["record"]["final"]["status"] for r in rows if r["record"]["correction"]},
            "llm_calls": {"initial": sum(r["first_calls"]["llm_calls"] for r in rows),
                          "correction": sum(r["correction_calls"]["llm_calls"] for r in rows)},
            "tokens": {"input": llm("input_tokens"), "output": llm("output_tokens"),
                       "correction_input": sum(r["correction_calls"]["input_tokens"] for r in rows),
                       "correction_output": sum(r["correction_calls"]["output_tokens"] for r in rows)},
            "latency_seconds": {"mean_per_question": round(statistics.mean(latency), 2) if latency else None,
                                "correction_total": round(sum(r["correction_calls"]["seconds"] for r in rows), 2)},
            "quota_wait_seconds": round(llm("quota_wait_seconds"), 2),
            "provider_errors": sum(r["provider_error"] for r in rows),
            "cost_usd": round(sum(r["cost_usd"] for r in rows), 4)}


def historical(rows):
    """Paso 5.3.3, GPT-OSS-120B on the same questions (orientative: model variability)."""
    from src.project_paths import resolve_results_path
    path = resolve_results_path("model_benchmark.json")
    if not path.exists():
        return None
    before = {r["id"]: r for r in json.loads(path.read_text(encoding="utf-8"))["rows"] if r["model"] == MODEL}
    answerable = [r for r in before.values() if r["answerable"]]
    semantic = lambda r: (r.get("manual_review") or {}).get("verdict") == "correcto"
    per_question = {r["id"]: {"5.3.3": semantic(before[r["id"]]) if r["id"] in before else None,
                              "first": _semantic(r, "first"), "final": _semantic(r, "final")} for r in rows}
    return {"execution_accuracy": sum(bool(r["execution_accuracy"]) for r in answerable),
            "semantic_correct": sum(semantic(r) for r in answerable),
            "controls_abstained": sum(semantic(r) for r in before.values() if not r["answerable"]),
            "per_question": per_question}


def main(argv=None):
    from src.provider_limits import QuotaError, QuotaPacer, resolve
    from src.sql_autocorrection import AutocorrectionConfig
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=("run", "report"))
    parser.add_argument("--questions", nargs="+", default=["all"])
    parser.add_argument("--output", default="autocorrection_evaluation.json")
    parser.add_argument("--quota-profile", default="developer")
    parser.add_argument("--confirm-developer-quota", action="store_true")
    parser.add_argument("--no-autocorrection", action="store_true", help="disable the correction call")
    parser.add_argument("--max-tokens", type=int, default=M.DEFAULT_MAX_TOKENS)
    parser.add_argument("--confirm-llm-calls", action="store_true")
    args = parser.parse_args(argv)
    if args.command == "run" and not args.confirm_llm_calls:
        raise SystemExit("run makes real LLM calls; add --confirm-llm-calls to proceed.")
    try:
        profile = resolve(args.quota_profile, confirm_developer=args.confirm_developer_quota or args.command != "run")
    except QuotaError as exc:
        raise SystemExit(str(exc))
    os.environ["SQLSERVER_MAX_ROWS"] = str(E.MAX_ROWS)
    from src.project_paths import resolve_results_path
    output = resolve_results_path(args.output)
    if args.command == "report":
        state = json.loads(output.read_text(encoding="utf-8"))
        state["summary"], state["historical_5_3_3"] = summarize(state["rows"]), historical(state["rows"])
        A.save_state(output, state)
        print(json.dumps(state["summary"], ensure_ascii=False, indent=1))
        return 0
    from src.agent_generator_langchain import SQLQueryGeneratorAgent
    from src.context_providers import FullSchemaProvider
    items, references, ref_path = M.load_items()
    if not ref_path.exists():
        raise SystemExit("Frozen references of the Paso 5.3.3 battery are missing.")
    items = A.select_questions(items, args.questions)
    graph = E.load_graph()
    context = FullSchemaProvider(graph).build("")
    generator = M.configure_generation(SQLQueryGeneratorAgent("groq", MODEL), args.max_tokens)
    config = AutocorrectionConfig(enabled=not args.no_autocorrection)
    header = A.run_header(profile.as_dict(), MODEL, None, generator.prompt_metadata(), ["A"], [i["id"] for i in items])
    header.update(autocorrection=config.enabled, max_tokens=args.max_tokens)
    state = A.load_state(output, header)
    if state["header"].get("autocorrection") != config.enabled:
        raise SystemExit(f"{output.name} was produced with a different autocorrection setting.")
    history = state.get("quota_history") if isinstance(state.get("quota_history"), list) else []
    recorder = PacedRecorder(generator.llm, QuotaPacer(profile, history=history))
    generator.llm = recorder
    finished = run(graph, items, references, context, generator, recorder, config, state,
                   lambda s: A.save_state(output, s), today=time.strftime("%Y-%m-%d"))
    state["complete"] = finished and len(state["rows"]) == len(items)
    state["summary"], state["historical_5_3_3"] = summarize(state["rows"]), historical(state["rows"])
    A.save_state(output, state)
    print(json.dumps(state["summary"], ensure_ascii=False, indent=1))
    return 0 if finished else 3


if __name__ == "__main__":
    raise SystemExit(main())
