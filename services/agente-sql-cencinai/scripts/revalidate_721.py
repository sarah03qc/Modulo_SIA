"""Paso 7.2.1 - re-validate stored historical SQL against the 7.2.1 graph (no LLM, no database).

Every SQL stored by the evaluations of Pasos 5.3.2-7.2 is validated again with the architecture-A
context built from the current graph (96 + 4 territorial relations) and compared with its stored
validation outcome. Expected: no query that was valid becomes invalid (the change only adds
relations); queries that used the newly approved territorial joins may become valid.
Output: results/revalidation_721.json. Frozen references and stored results are not modified.
"""
import json
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

SOURCES = ("architecture_benchmark_developer.json", "model_benchmark.json", "autocorrection_evaluation.json",
           "conversational_battery.json", "chatbot_smoke.json", "conversation_diagnosis.json")


def _stored_ok(node):
    for key in ("diagnostic", "validation"):
        value = node.get(key)
        if isinstance(value, dict) and "ok" in value:
            return bool(value["ok"])
    for key in ("valid", "validated"):
        if isinstance(node.get(key), bool):
            return node[key]
    return None


def collect(node, path="", out=None):
    out = [] if out is None else out
    if isinstance(node, dict):
        sql = node.get("sql")
        if isinstance(sql, str) and sql.strip().upper().startswith(("SELECT", "WITH")):
            out.append({"path": path, "sql": sql, "stored_ok": _stored_ok(node)})
        for key, value in node.items():
            if key not in ("references", "time_references"):
                collect(value, f"{path}/{key}", out)
    elif isinstance(node, list):
        for i, value in enumerate(node):
            label = value.get("id") if isinstance(value, dict) and "id" in value else i
            collect(value, f"{path}[{label}]", out)
    return out


def main(argv=None):
    from scripts.build_full_schema_context import load_verified_graph
    from src.context_providers import FullSchemaProvider
    from src.project_paths import resolve_results_path
    from src.services.multibase_validation import diagnose_multibase_query
    context = FullSchemaProvider(load_verified_graph()).build("")
    report = {"relationships": len(context.relationships), "sources": {}}
    for name in SOURCES:
        path = resolve_results_path(name)
        if not path.exists():
            continue
        entries = collect(json.loads(path.read_text(encoding="utf-8")))
        unique, rows = {}, []
        for entry in entries:
            unique.setdefault(entry["sql"], entry)
        for sql, entry in unique.items():
            now = diagnose_multibase_query(sql, context)
            rows.append({"path": entry["path"], "stored_ok": entry["stored_ok"], "now_ok": now["ok"], "code": now["code"]})
        became_valid = [r for r in rows if r["stored_ok"] is False and r["now_ok"]]
        became_invalid = [r for r in rows if r["stored_ok"] is True and not r["now_ok"]]
        report["sources"][name] = {"sql": len(rows), "valid_now": sum(r["now_ok"] for r in rows),
                                   "stored_valid": sum(r["stored_ok"] is True for r in rows),
                                   "became_valid": became_valid, "became_invalid": became_invalid,
                                   "invalid_now_by_code": {c: sum(1 for r in rows if not r["now_ok"] and r["code"] == c)
                                                           for c in sorted({r["code"] for r in rows if not r["now_ok"]})}}
    resolve_results_path("revalidation_721.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    summary = {k: {x: (len(v[x]) if isinstance(v[x], list) else v[x]) for x in v} for k, v in report["sources"].items()}
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    return 1 if any(v["became_invalid"] for v in report["sources"].values()) else 0


if __name__ == "__main__":
    raise SystemExit(main())
