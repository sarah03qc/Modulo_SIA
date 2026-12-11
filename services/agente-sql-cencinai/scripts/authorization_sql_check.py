"""Paso 7.3.1 (F5): authorization guard against the synthetic SQL Server databases. No LLM.

Read-only account of .env (db_datareader, checked before every execution). Four checks:

  1. Nacional equivalence: every historical SQL (results/*.json) authorized for Nacional returns
     exactly the same rows through the guard as without it.
  2. Rows inside the scope: for every synthetic identity, guarded queries that project the
     territorial columns return no row outside the scope.
  3. Independent references: guarded counts per identity equal hand-written reference SQL that
     follows the backend repositories (caso_ai / ref_referencia filters, ClausulaGrupal,
     sidinacc-person-reader PERSON_FROM with SIDINACC_PERIOD_ID), including a multibase query.
  4. Inclusion: Oficina Local 101 <= Región 1 <= Nacional; the offices of Región 1 add up to it.
Denied queries are counted by code and never executed.

Usage (Windows, from services/agente-sql-cencinai):
  .\\.venv\\Scripts\\python.exe -m scripts.authorization_sql_check [--period 2026]
  .\\.venv\\Scripts\\python.exe -m scripts.authorization_sql_check --dry-run   (no database)
Output: results/authorization_sql_731.json
"""
import argparse
import json
import sys
import time
from collections import Counter
from pathlib import Path

from src.project_paths import PROJECT_ROOT

S, D = "SIA_CENCINAI.dbo.", "SIDINACC_LOCAL.dbo."
COL = "COLLATE Latin1_General_100_CI_AS"
ENVIRON = {"SIA_ENTORNO": "desarrollo", "SIA_AUTORIZACION_DESARROLLO": "1"}
IDENTITIES = ("dev-establecimiento-unico", "dev-establecimiento-multiple", "dev-establecimiento-6080404",
              "dev-oficina-hatillo", "dev-oficina-perez-zeledon", "dev-oficina-504", "dev-region-central-sur",
              "dev-region-brunca", "dev-nacional")

# Guarded queries whose projected territorial ids must stay inside the scope (check 2).
SCOPED_PROJECTIONS = {
    "caso_ai": f"SELECT t1.establecimiento_id, t1.oficina_local_id, t1.region_id FROM {S}caso_ai AS t1",
    "caso_lista": f"SELECT t1.establecimiento_id, t1.oficina_local_id, t1.region_id FROM {S}caso_lista_establecimiento AS t1",
    "ref_posible": f"SELECT t1.establecimiento_id, t1.oficina_local_id, t1.region_id FROM {S}ref_posible AS t1",
    "prog_actividad": f"SELECT t1.establecimiento_id, t1.oficina_local_id, t1.region_id FROM {S}prog_actividad AS t1",
    "atencion_por_caso": (f"SELECT t2.establecimiento_id, t2.oficina_local_id, t2.region_id FROM {S}ate_individual AS t1 "
                          f"JOIN {S}caso_ai AS t2 ON t1.caso_id = t2.caso_id AND t1.per_id_persona = t2.per_id_persona"),
    "establecimientos": f"SELECT t1.EST_idEstablecimiento AS establecimiento_id, t1.CAT_idOficinaLocal AS oficina_local_id FROM {D}RCS_ESTABLECIMIENTO AS t1",
    "oficinas": f"SELECT t1.CAT_idOficinaLocal AS oficina_local_id, t1.CAT_idRegion AS region_id FROM {D}CAF_CAT_OFICINA_LOCAL AS t1",
}

# Guarded count (generated-style SQL) and its independent reference (fixed SQL, backend rules).
# {ids} {office} {region} {period} are filled from the identity; None = not readable at that level.
PERSON_FROM = (f"FROM {D}CAF_PERSONA AS person JOIN {D}CAF_FAMILIA_DETALLE AS fd ON fd.FAM_idFamilia = person.FAM_idFamilia "
               f"AND fd.RCS_idPeriodo = {{period}} AND COALESCE(fd.BIT_eliminado, 0) = 0 "
               f"JOIN {D}RCS_ESTABLECIMIENTO AS est ON est.EST_idEstablecimiento = fd.EST_idEstablecimientoActual "
               f"AND est.EST_inActivo = 1 AND COALESCE(est.BIT_eliminado, 0) = 0 "
               f"JOIN {D}CAF_CAT_OFICINA_LOCAL AS ofi ON ofi.CAT_idOficinaLocal = est.CAT_idOficinaLocal AND COALESCE(ofi.BIT_eliminado, 0) = 0 "
               f"JOIN {D}CAF_CAT_REGION AS reg ON reg.CAT_idRegion = ofi.CAT_idRegion AND COALESCE(reg.BIT_eliminado, 0) = 0 "
               f"WHERE COALESCE(person.BIT_eliminado, 0) = 0")
PERSON_SCOPE = {"ESTABLECIMIENTO": " AND est.EST_idEstablecimiento IN ({ids})",
                "OFICINA_LOCAL": " AND ofi.CAT_idOficinaLocal = {office} AND reg.CAT_idRegion = {region}",
                "REGION": " AND reg.CAT_idRegion = {region}", "NACIONAL": ""}
DIRECT_SCOPE = {"ESTABLECIMIENTO": "establecimiento_id IN ({ids})", "OFICINA_LOCAL": "oficina_local_id = {office} AND region_id = {region}",
                "REGION": "region_id = {region}", "NACIONAL": "1 = 1"}
REFERENCES = {
    "casos": (f"SELECT COUNT(*) AS n FROM {S}caso_ai AS t1", "SELECT COUNT(*) FROM " + S + "caso_ai WHERE {direct}"),
    "referencias": (f"SELECT COUNT(*) AS n FROM {S}ref_referencia AS t1", "SELECT COUNT(*) FROM " + S + "ref_referencia WHERE {direct}"),
    "programacion": (f"SELECT COUNT(*) AS n FROM {S}prog_actividad AS t1", "SELECT COUNT(*) FROM " + S + "prog_actividad WHERE {direct}"),
    "atenciones_individuales": (f"SELECT COUNT(*) AS n FROM {S}ate_individual AS t1",
                                "SELECT COUNT(*) FROM " + S + "ate_individual AS a JOIN " + S + "caso_ai AS c ON c.caso_id = a.caso_id "
                                "AND c.per_id_persona = a.per_id_persona WHERE {direct_c}"),
    "atencion_grupal": (f"SELECT COUNT(*) AS n FROM {S}ate_grupal AS t1", None),          # built per level (ClausulaGrupal)
    "personas_periodo": (f"SELECT COUNT(*) AS n FROM {D}CAF_PERSONA AS t1",
                         "SELECT COUNT(DISTINCT person.PER_idPersona) " + PERSON_FROM + "{person}"),
    "multibase_casos_persona": (f"SELECT COUNT(*) AS n FROM {S}caso_ai AS t1 JOIN {D}CAF_PERSONA AS t2 ON t2.PER_idPersona {COL} = t1.per_id_persona",
                                None),                                                     # built per level
}


def fill(template, auth):
    ids = ", ".join(str(i) for i in auth.establishment_ids) or "0"
    return template.format(ids=ids, office=auth.office_id, region=auth.region_id, period=auth.period_id)


def qualified(direct, alias):
    """Scope condition on the columns of `alias` (Nacional has none)."""
    if direct == "1 = 1":
        return direct
    return " AND ".join(f"{alias}.{part}" for part in direct.split(" AND "))


def reference_sql(name, auth):
    level = auth.level
    direct = fill(DIRECT_SCOPE[level], auth)
    if name == "atencion_grupal":
        if level == "OFICINA_LOCAL":
            return fill(f"SELECT COUNT(*) FROM {S}ate_grupal AS g WHERE g.oficina_local_id = {{office}}", auth)
        if level == "REGION":
            return fill(f"SELECT COUNT(*) FROM {S}ate_grupal AS g WHERE EXISTS (SELECT 1 FROM {S}caso_ai AS c "
                        f"WHERE c.oficina_local_id = g.oficina_local_id AND c.region_id = {{region}})", auth)
        return f"SELECT COUNT(*) FROM {S}ate_grupal"
    if name == "multibase_casos_persona":
        # Each side protected separately: the case in scope and the person in scope for the period.
        person = "" if level == "NACIONAL" else (
            " AND EXISTS (SELECT 1 " + fill(PERSON_FROM + PERSON_SCOPE[level], auth) + f" AND person.PER_idPersona = p.PER_idPersona)")
        return (f"SELECT COUNT(*) FROM {S}caso_ai AS c JOIN {D}CAF_PERSONA AS p ON p.PER_idPersona {COL} = c.per_id_persona "
                f"WHERE {qualified(direct, 'c')}{person}")
    if name == "personas_periodo" and level == "NACIONAL":
        return f"SELECT COUNT(*) FROM {D}CAF_PERSONA"          # Nacional: no row predicate (D1)
    template = REFERENCES[name][1]
    return template.replace("{direct_c}", qualified(direct, "c")).replace("{direct}", direct).replace(
        "{person}", fill(PERSON_SCOPE[level], auth)).format(period=auth.period_id)


def inside(row, auth):
    if auth.level == "NACIONAL":
        return True
    est, office, region = row.get("establecimiento_id"), row.get("oficina_local_id"), row.get("region_id")
    if auth.level == "ESTABLECIMIENTO":
        return est is None or int(est) in auth.establishment_ids
    if auth.level == "OFICINA_LOCAL":
        return (office is None or int(office) == auth.office_id) and (region is None or int(region) == auth.region_id)
    return region is None or int(region) == auth.region_id


def canonical_rows(result):
    return sorted(json.dumps(r, sort_keys=True, ensure_ascii=False, default=str) for r in result["rows"])


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--period", type=int, default=2026, help="SIDINACC_PERIOD_ID de apps/api")
    parser.add_argument("--dry-run", action="store_true", help="build and verify every guarded query without SQL Server")
    parser.add_argument("--skip-national", action="store_true",
                        help="omit check 1 (Nacional adds no predicate; useful to re-run checks 2-4 quickly)")
    parser.add_argument("--out", default=str(PROJECT_ROOT / "results" / "authorization_sql_731.json"))
    args = parser.parse_args(argv)
    from scripts.authorization_corpus import corpus
    from scripts.build_full_schema_context import load_verified_graph
    from src.agent_ejecutor import execute_guarded_query, execute_multibase_query
    from src.authorization.contract import development_context
    from src.authorization.guard import authorize_sql
    from src.authorization.matrix import build_profile
    from src.multibase_context import full_schema_context
    from src.services.security_check import SecurityError
    context = full_schema_context(load_verified_graph())
    profiles = {i: build_profile(context, development_context(i, "q", period_id=args.period, environ=ENVIRON)) for i in IDENTITIES}
    report = {"period": args.period, "dry_run": args.dry_run, "national_equivalence": {}, "scope": {}, "references": {},
              "inclusion": {}, "problems": []}
    started = time.perf_counter()

    def guarded(sql, identity):
        return authorize_sql(sql, context, profiles[identity])[2]

    def run_guarded(sql, identity):
        query = guarded(sql, identity)
        return None if args.dry_run else execute_guarded_query(query, context)[0]

    def scalar(sql):
        if args.dry_run:
            return None
        from src.agent_ejecutor import verify_multibase_readonly
        from src.db import connection
        with connection() as conn:                # fixed reference SQL, read-only account verified first
            verify_multibase_readonly(conn)
            cursor = conn.cursor()
            cursor.execute(sql)
            return cursor.fetchone()[0]

    # 1. Nacional equivalence
    stats = Counter()
    for sql in ([] if args.skip_national else corpus()):
        try:
            query = guarded(sql, "dev-nacional")
        except SecurityError as exc:
            stats[exc.code] += 1
            continue
        if args.dry_run:
            stats["built"] += 1
            continue
        try:
            original = execute_multibase_query(sql, context)[0]
            protected = execute_guarded_query(query, context)[0]
        except Exception as exc:                   # noqa: BLE001 - reported, never hidden
            stats["error_" + type(exc).__name__] += 1
            continue
        same = canonical_rows(original) == canonical_rows(protected) and original["truncated"] == protected["truncated"]
        stats["identical" if same else "different"] += 1
        if not same:
            report["problems"].append({"check": "national_equivalence", "sql": sql[:400]})
    report["national_equivalence"] = dict(stats)

    # 2. rows inside the scope
    for identity in IDENTITIES:
        auth = profiles[identity].authorization
        for name, sql in SCOPED_PROJECTIONS.items():
            try:
                result = run_guarded(sql, identity)
            except SecurityError as exc:
                report["scope"].setdefault(identity, {})[name] = {"denied": exc.code}
                continue
            if result is None:
                report["scope"].setdefault(identity, {})[name] = {"built": True}
                continue
            outside = [r for r in result["rows"] if not inside(r, auth)]
            report["scope"].setdefault(identity, {})[name] = {"rows": result["row_count"], "truncated": result["truncated"],
                                                              "outside": len(outside)}
            if outside:
                report["problems"].append({"check": "scope", "identity": identity, "query": name})

    # 3. independent references (counts)
    for identity in IDENTITIES:
        auth = profiles[identity].authorization
        for name, (sql, _) in REFERENCES.items():
            entry = {}
            try:
                result = run_guarded(sql, identity)
                entry["guarded"] = None if result is None else result["rows"][0]["n"]
            except SecurityError as exc:
                report["references"].setdefault(identity, {})[name] = {"denied": exc.code}
                continue
            reference = reference_sql(name, auth)
            entry["reference"] = scalar(reference)
            entry["match"] = None if args.dry_run else entry["guarded"] == entry["reference"]
            report["references"].setdefault(identity, {})[name] = entry
            if entry["match"] is False:
                report["problems"].append({"check": "reference", "identity": identity, "query": name})

    # 4. inclusion
    if not args.dry_run:
        def count(identity):
            return run_guarded(REFERENCES["casos"][0], identity)["rows"][0]["n"]
        office, region, national = count("dev-oficina-hatillo"), count("dev-region-central-sur"), count("dev-nacional")
        by_office = run_guarded(f"SELECT t1.oficina_local_id, COUNT(*) AS n FROM {S}caso_ai AS t1 GROUP BY t1.oficina_local_id",
                                "dev-region-central-sur")
        report["inclusion"] = {"oficina_101": office, "region_1": region, "nacional": national,
                               "ok": office <= region <= national
                               and sum(r["n"] for r in by_office["rows"]) == region and not by_office["truncated"]}
        if not report["inclusion"]["ok"]:
            report["problems"].append({"check": "inclusion"})
    report["seconds"] = round(time.perf_counter() - started, 1)
    Path(args.out).write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"national_equivalence": report["national_equivalence"], "inclusion": report["inclusion"],
                      "problems": len(report["problems"]), "seconds": report["seconds"]}, ensure_ascii=False))
    return 1 if report["problems"] else 0


if __name__ == "__main__":
    sys.exit(main())
