"""Paso 7.3.1: authorization guard over the historical SQL corpus (no LLM, no database).

Collects every unique SQL saved under results/*.json by earlier steps, keeps those the current
validator accepts and, for each synthetic Node identity with a usable scope, runs the full
authorization path (analysis + rewrite + verification). Checks:
  * an authorized query always rewrites and re-verifies (0 guard failures);
  * every base table instance of the executed SQL is a recorded guard or anchor instance;
  * below Nacional every guard of a territorial entity carries its predicate;
  * Nacional only removes columns/entities of the matrix: no predicate is added.
Denials are classified by code (entity, column, detail level, out-of-scope literal).

Usage: python -m scripts.authorization_corpus [--out results/authorization_corpus_731.json]
"""
import argparse
import json
import sys
from collections import Counter
from pathlib import Path

from src.project_paths import PROJECT_ROOT

IDENTITIES = ("dev-establecimiento-unico", "dev-establecimiento-multiple", "dev-establecimientos-por-rol",
              "dev-establecimiento-6080404", "dev-oficina-hatillo", "dev-oficina-perez-zeledon", "dev-oficina-504",
              "dev-region-central-sur", "dev-region-brunca", "dev-nacional")


def corpus(root=None):
    root = Path(root or PROJECT_ROOT / "results")
    found = []

    def walk(value):
        if isinstance(value, dict):
            for key, item in value.items():
                if key in ("sql", "sql_final", "first_sql", "corrected_sql", "reference_sql") and isinstance(item, str) \
                        and item.strip().upper().startswith(("SELECT", "WITH")):
                    found.append(item.strip())
                else:
                    walk(item)
        elif isinstance(value, list):
            for item in value:
                walk(item)
    for path in sorted(root.glob("*.json")):
        try:
            walk(json.loads(path.read_text(encoding="utf-8")))
        except (ValueError, UnicodeDecodeError):
            continue
    return list(dict.fromkeys(found))


def run(sqls, context, period=2026):
    sys.path.insert(0, str(PROJECT_ROOT / "tests"))
    from src.authorization.contract import development_context
    from src.authorization.guard import authorize_sql, verify_for_execution
    from src.authorization.matrix import build_profile
    from src.services.multibase_validation import validate_multibase_query
    from src.services.security_check import SecurityError
    environ = {"SIA_ENTORNO": "desarrollo", "SIA_AUTORIZACION_DESARROLLO": "1"}
    valid = []
    for sql in sqls:
        try:
            validate_multibase_query(sql, context)
            valid.append(sql)
        except SecurityError:
            continue
    report = {"unique_sql": len(sqls), "valid_sql": len(valid), "identities": {}}
    for identity in IDENTITIES:
        profile = build_profile(context, development_context(identity, "q", period_id=period, environ=environ))
        stats, failures = Counter(), []
        for sql in valid:
            try:
                tree, analysis, guarded = authorize_sql(sql, context, profile)
            except SecurityError as exc:
                stats[exc.code] += 1
                if exc.category != "authorization":
                    failures.append({"sql": sql[:300], "code": exc.code})
                continue
            verify_for_execution(guarded, context)
            guards = [alias for alias in guarded.plan if alias.startswith("__sia_g")]
            if profile.authorization.level == "NACIONAL" and any(guarded.plan[g][1] for g in guards):
                failures.append({"sql": sql[:300], "code": "NATIONAL_PREDICATE"})
            stats["authorized"] += 1
            stats["guard_instances"] += len(guarded.plan)
        report["identities"][identity] = {"level": profile.authorization.level, **dict(stats), "failures": failures}
    report["guard_failures"] = sum(len(v["failures"]) for v in report["identities"].values())
    return report


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default=str(PROJECT_ROOT / "results" / "authorization_corpus_731.json"))
    args = parser.parse_args(argv)
    from scripts.build_full_schema_context import load_verified_graph
    from src.multibase_context import full_schema_context
    report = run(corpus(), full_schema_context(load_verified_graph()))
    Path(args.out).write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in report.items() if k != "identities"}, ensure_ascii=False))
    for identity, stats in report["identities"].items():
        print(identity, {k: v for k, v in stats.items() if k != "failures"}, "fallos:", len(stats["failures"]))


if __name__ == "__main__":
    main()
