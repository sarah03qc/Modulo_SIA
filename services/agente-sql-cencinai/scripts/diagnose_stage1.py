"""Stage 1 diagnostic only: no writes to SQL or historical artifacts, no row samples."""
import argparse
import hashlib
import json
import os
import socket
from datetime import datetime, timezone
from pathlib import Path
import ipaddress

from src.project_paths import PROJECT_ROOT

DATABASES = ("SIA_CENCINAI", "SIDINACC_LOCAL")


def digest(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def safe_hashes(base, entries):
    result = {}
    for name, expected in entries.items():
        # Only files strictly contained in the trusted resource directory.
        path = (base / name).resolve()
        expected = expected.get("sha256") if isinstance(expected, dict) else expected
        result[name] = path.is_relative_to(base.resolve()) and path.is_file() and digest(path) == expected
    return result


def historical_integrity():
    arts = PROJECT_ROOT / "artifacts"
    model = PROJECT_ROOT / ".cache/models/paraphrase-multilingual-MiniLM-L12-v2"
    report = {}
    try:
        manifest = json.loads((arts / "approval_manifest.json").read_text(encoding="utf-8"))
        report["historical_approval_recorded"] = bool(manifest.get("approved_at_utc"))
        report["historical_artifacts_hashes"] = safe_hashes(arts, manifest["files"])
        files = report["historical_artifacts_hashes"]
        report["historical_usable"] = report["historical_approval_recorded"] and all(
            files.get(k) for k in ("catalog_enriched_llm.json", "graph.pkl", "graph.json", "embeddings.pkl")
        ) and all(files.values())
        report["historical_cache_mtime_compatible"] = (
            (arts / "embeddings.pkl").stat().st_mtime >= (arts / "graph.pkl").stat().st_mtime
        )
        downloads = json.loads((model / "download_manifest.json").read_text(encoding="utf-8"))
        report["model_hashes"] = safe_hashes(model, downloads["files"])
        report["model_revision_matches"] = manifest.get("embedding_model_revision") == downloads.get("revision")
        report["model_weights_match_approval"] = digest(model / "model.safetensors") == manifest.get("embedding_weights_sha256")
        report["model_usable"] = bool(report["model_hashes"]) and all(report["model_hashes"].values()) and report["model_revision_matches"] and report["model_weights_match_approval"]
    except (OSError, ValueError, KeyError, TypeError):
        report["status"] = "incomplete_or_invalid_manifest"
    return report


def local_host():
    host = os.getenv("SQLSERVER_HOST", "localhost")
    if host.lower() == "localhost":
        return host
    try:
        if ipaddress.ip_address(host).is_loopback:
            return host
    except ValueError:
        pass
    raise RuntimeError("Nonlocal SQL host")


def rows(cur, query, params=None):
    if params is None:
        cur.execute(query)
    else:
        cur.execute(query, params)
    return [dict(row) for row in cur.fetchall()]


def inventory(cur):
    # Metadata only: names/types/keys, never data values, SQL definitions or credentials.
    columns = rows(cur, """SELECT DB_NAME() AS database_name, s.name AS schema_name,
        o.name AS object_name, o.type AS object_type, c.column_id, c.name AS column_name,
        t.name AS data_type, c.max_length, c.precision, c.scale, c.is_nullable,
        c.collation_name, c.is_identity, c.is_computed
        FROM sys.objects o JOIN sys.schemas s ON s.schema_id=o.schema_id
        JOIN sys.columns c ON c.object_id=o.object_id
        JOIN sys.types t ON t.user_type_id=c.user_type_id
        WHERE o.is_ms_shipped=0 AND o.type IN ('U','V')
        ORDER BY s.name,o.name,c.column_id""")
    keys = rows(cur, """SELECT s.name AS schema_name,o.name AS object_name,i.name AS key_name,
        i.is_primary_key,i.is_unique_constraint,i.has_filter,i.is_disabled,c.name AS column_name,
        ic.key_ordinal
        FROM sys.indexes i JOIN sys.objects o ON o.object_id=i.object_id
        JOIN sys.schemas s ON s.schema_id=o.schema_id
        JOIN sys.index_columns ic ON i.object_id=ic.object_id AND i.index_id=ic.index_id
        JOIN sys.columns c ON c.object_id=ic.object_id AND c.column_id=ic.column_id
        WHERE o.is_ms_shipped=0 AND o.type IN ('U','V') AND i.is_unique=1 AND ic.key_ordinal>0
        ORDER BY s.name,o.name,i.name,ic.key_ordinal""")
    fks = rows(cur, """SELECT fk.name AS constraint_name,ss.name AS from_schema,st.name AS from_table,
        sc.name AS from_column,ts.name AS to_schema,tt.name AS to_table,tc.name AS to_column,
        fkc.constraint_column_id AS ordinal,fk.is_disabled,fk.is_not_trusted
        FROM sys.foreign_keys fk JOIN sys.foreign_key_columns fkc ON fkc.constraint_object_id=fk.object_id
        JOIN sys.tables st ON st.object_id=fkc.parent_object_id JOIN sys.schemas ss ON ss.schema_id=st.schema_id
        JOIN sys.columns sc ON sc.object_id=st.object_id AND sc.column_id=fkc.parent_column_id
        JOIN sys.tables tt ON tt.object_id=fkc.referenced_object_id JOIN sys.schemas ts ON ts.schema_id=tt.schema_id
        JOIN sys.columns tc ON tc.object_id=tt.object_id AND tc.column_id=fkc.referenced_column_id
        WHERE st.is_ms_shipped=0 ORDER BY ss.name,st.name,fk.name,fkc.constraint_column_id""")
    return {"columns": columns, "unique_keys": keys, "foreign_keys": fks,
            "objects": sorted({f"{c['schema_name']}.{c['object_name']}" for c in columns}),
            "counts": {"tables": len({(c["schema_name"],c["object_name"]) for c in columns if c["object_type"].strip()=="U"}),
                       "views":len({(c["schema_name"],c["object_name"]) for c in columns if c["object_type"].strip()=="V"}),
                       "columns":len(columns),"foreign_keys":len({(f["from_schema"],f["from_table"],f["constraint_name"]) for f in fks})}}


def compare_historical(live):
    path = PROJECT_ROOT / "artifacts/catalog_raw.json"
    historical = json.loads(path.read_text(encoding="utf-8"))
    current = {(c["schema_name"]+"."+c["object_name"], c["column_name"]):c
               for c in live["columns"] if c["object_type"].strip()=="U"}
    previous = {(t,c["name"]):c for t,info in historical.items() for c in info["columns"]}
    changed = []
    for key in sorted(previous.keys() & current.keys()):
        a,b=previous[key],current[key]
        pairs=(("type","data_type"),("max_length","max_length"),("precision","precision"),("scale","scale"),("nullable","is_nullable"))
        diff=[old for old,new in pairs if a.get(old)!=b.get(new)]
        if diff:
            changed.append({"table":key[0],"column":key[1],"attributes":diff})
    old_fk = {(f["constraint_name"],f["from_table"],f["from_column"],f["to_table"],f["to_column"],f["ordinal"])
              for t in historical.values() for f in t["foreign_keys"]}
    new_fk = {(f["constraint_name"],f["from_schema"]+"."+f["from_table"],f["from_column"],
               f["to_schema"]+"."+f["to_table"],f["to_column"],f["ordinal"]) for f in live["foreign_keys"]}
    old_pk={(t,c["name"]) for t,info in historical.items() for c in info["columns"] if c["is_pk"]}
    new_pk={(r["schema_name"]+"."+r["object_name"],r["column_name"]) for r in live["unique_keys"] if r["is_primary_key"]}
    return {"added_columns": sorted(current.keys()-previous.keys()), "removed_columns":sorted(previous.keys()-current.keys()),
            "changed_columns":changed,"added_fk_columns":sorted(new_fk-old_fk),"removed_fk_columns":sorted(old_fk-new_fk),
            "added_pk_columns":sorted(new_pk-old_pk),"removed_pk_columns":sorted(old_pk-new_pk)}


def column_permissions(cur):
    return rows(cur, """SELECT COUNT_BIG(*) AS columns_with_write_or_unknown
      FROM sys.objects o JOIN sys.schemas s ON s.schema_id=o.schema_id
      JOIN sys.columns c ON c.object_id=o.object_id
      WHERE o.is_ms_shipped=0 AND o.type IN ('U','V') AND
      COALESCE(HAS_PERMS_BY_NAME(QUOTENAME(s.name)+'.'+QUOTENAME(o.name),'OBJECT','UPDATE',c.name,'COLUMN'),-1)<>0""")


CONTROLS = {
    "vinculos": """SELECT COUNT_BIG(*) AS total,
      (SELECT COUNT_BIG(*) FROM SIA_CENCINAI.dbo.vinculo_persona v2
       WHERE EXISTS(SELECT 1 FROM SIDINACC_LOCAL.dbo.CAF_PERSONA p
       WHERE p.PER_idPersona COLLATE Latin1_General_100_CI_AS=v2.per_id_persona)) AS coincidencias
       FROM SIA_CENCINAI.dbo.vinculo_persona""",
    "casos_activos": """SELECT COUNT_BIG(*) AS total,
      (SELECT COUNT_BIG(*) FROM SIA_CENCINAI.dbo.caso_ai c2 WHERE c2.estado='ACTIVO'
       AND EXISTS(SELECT 1 FROM SIDINACC_LOCAL.dbo.CAF_PERSONA p
       WHERE p.PER_idPersona COLLATE Latin1_General_100_CI_AS=c2.per_id_persona)) AS coincidencias
       FROM SIA_CENCINAI.dbo.caso_ai WHERE estado='ACTIVO'""",
    "casos_cerrados": """SELECT COUNT_BIG(*) AS total,
      (SELECT COUNT_BIG(*) FROM SIA_CENCINAI.dbo.caso_ai c2 WHERE c2.estado='CERRADO'
       AND EXISTS(SELECT 1 FROM SIDINACC_LOCAL.dbo.CAF_PERSONA p
       WHERE p.PER_idPersona COLLATE Latin1_General_100_CI_AS=c2.per_id_persona)) AS coincidencias
       FROM SIA_CENCINAI.dbo.caso_ai WHERE estado='CERRADO'""",
    "personas_sid": """SELECT COUNT_BIG(*) AS total,
      (SELECT COUNT_BIG(*) FROM SIDINACC_LOCAL.dbo.CAF_PERSONA p2 WHERE EXISTS
       (SELECT 1 FROM SIA_CENCINAI.dbo.vinculo_persona v
       WHERE p2.PER_idPersona COLLATE Latin1_General_100_CI_AS=v.per_id_persona)) AS coincidencias
       FROM SIDINACC_LOCAL.dbo.CAF_PERSONA""",
    "casos_vinculo": """SELECT COUNT_BIG(*) AS total,
      (SELECT COUNT_BIG(*) FROM SIA_CENCINAI.dbo.caso_ai c2 WHERE EXISTS
       (SELECT 1 FROM SIA_CENCINAI.dbo.vinculo_persona v WHERE v.per_id_persona=c2.per_id_persona)) AS coincidencias
       FROM SIA_CENCINAI.dbo.caso_ai""",
    "vinculos_no_utilizados": """SELECT COUNT_BIG(*) AS total,
      (SELECT COUNT_BIG(*) FROM SIA_CENCINAI.dbo.vinculo_persona v2 WHERE NOT EXISTS
       (SELECT 1 FROM SIA_CENCINAI.dbo.caso_ai c WHERE c.per_id_persona=v2.per_id_persona)) AS coincidencias
       FROM SIA_CENCINAI.dbo.vinculo_persona""",
    "vinculos_huerfanos_con_caso": """SELECT
      (SELECT COUNT_BIG(*) FROM SIA_CENCINAI.dbo.vinculo_persona v WHERE NOT EXISTS
       (SELECT 1 FROM SIDINACC_LOCAL.dbo.CAF_PERSONA p WHERE p.PER_idPersona COLLATE Latin1_General_100_CI_AS=v.per_id_persona)) AS total,
      (SELECT COUNT_BIG(*) FROM SIA_CENCINAI.dbo.vinculo_persona v WHERE NOT EXISTS
       (SELECT 1 FROM SIDINACC_LOCAL.dbo.CAF_PERSONA p WHERE p.PER_idPersona COLLATE Latin1_General_100_CI_AS=v.per_id_persona)
       AND EXISTS(SELECT 1 FROM SIA_CENCINAI.dbo.caso_ai c WHERE c.per_id_persona=v.per_id_persona)) AS coincidencias""",
    "casos_oficina_candidata": """SELECT COUNT_BIG(*) AS total,
      (SELECT COUNT_BIG(*) FROM SIA_CENCINAI.dbo.caso_ai c2 WHERE EXISTS
       (SELECT 1 FROM SIDINACC_LOCAL.dbo.CAF_CAT_OFICINA_LOCAL o WHERE o.CAT_idOficinaLocal=c2.oficina_local_id)) AS coincidencias
       FROM SIA_CENCINAI.dbo.caso_ai""",
    "casos_region_candidata": """SELECT COUNT_BIG(*) AS total,
      (SELECT COUNT_BIG(*) FROM SIA_CENCINAI.dbo.caso_ai c2 WHERE EXISTS
       (SELECT 1 FROM SIDINACC_LOCAL.dbo.CAF_CAT_REGION r WHERE r.CAT_idRegion=c2.region_id)) AS coincidencias
       FROM SIA_CENCINAI.dbo.caso_ai""",
    "casos_establecimiento": """SELECT COUNT_BIG(*) AS total,
      (SELECT COUNT_BIG(*) FROM SIA_CENCINAI.dbo.caso_ai c2 WHERE EXISTS
       (SELECT 1 FROM SIDINACC_LOCAL.dbo.RCS_ESTABLECIMIENTO e WHERE e.EST_idEstablecimiento=c2.establecimiento_id)) AS coincidencias
       FROM SIA_CENCINAI.dbo.caso_ai""",
}


def sql_diagnostic(report, synthetic):
    from src.db import connection, verify_readonly
    local_host()
    if os.getenv("SQLSERVER_USER","").casefold()!="cencinai_reader":
        raise RuntimeError("Dedicated reader required")
    if os.getenv("SQLSERVER_DATABASE","SIDINACC_LOCAL").upper() not in DATABASES:
        raise RuntimeError("Unsupported database")
    host=local_host()
    try:
        with socket.create_connection((host,int(os.getenv("SQLSERVER_PORT","1433"))),timeout=3):
            report["tcp_accessible"]=True
    except OSError as exc:
        report.update(tcp_accessible=False,tcp_error_code=exc.winerror if getattr(exc,"winerror",None) else exc.errno)
        return False
    report["databases"]={}
    with connection() as conn:
        cur=conn.cursor(as_dict=True)
        report["access"]=rows(cur,"SELECT HAS_DBACCESS('SIA_CENCINAI') AS SIA_CENCINAI,HAS_DBACCESS('SIDINACC_LOCAL') AS SIDINACC_LOCAL")[0]
        for database in DATABASES:
            current=report["databases"].setdefault(database,{})
            if report["access"].get(database)!=1:
                current["status"]="access_denied"
                continue
            # The names are a fixed allowlist, never external input. USE changes session context only.
            cur.execute("USE ["+database+"]")
            try:
                verify_readonly(conn)
                current["effective_readonly"]=column_permissions(cur)[0]["columns_with_write_or_unknown"]==0
            except Exception as exc:
                current.update(effective_readonly=False,permission_check_error_type=type(exc).__name__)
            if current["effective_readonly"]:
                current.update(inventory(cur))
                current["status"]="ok"
            else:
                current["status"]="permissions_not_verified"
        ok=all(report["databases"][db]["status"]=="ok" for db in DATABASES)
        sid=report["databases"]["SIDINACC_LOCAL"]
        if sid["status"]=="ok":
            try:
                report["historical_schema_delta"]=compare_historical(sid)
            except (OSError,ValueError,KeyError,TypeError):
                report["historical_schema_delta_status"]="unavailable"
        if ok and synthetic:
            report["cross_database_controls"]={}
            report["controls_notes"]={"casos_oficina_candidata":"Technical count only; semantics NEEDS_VALIDATION.", "casos_region_candidata":"Technical count only; semantics NEEDS_VALIDATION.", "vinculos_no_utilizados":"Coincidencias means links without a case.", "vinculos_huerfanos_con_caso":"Total means links lacking corresponding SIDINACC person; coincidencias means those links with cases."}
            for name,sql in CONTROLS.items():
                try:
                    data=rows(cur,sql)[0]
                    data["sin_coincidencia"]=data["total"]-data["coincidencias"]
                    report["cross_database_controls"][name]=data
                except Exception as exc:
                    report["cross_database_controls"][name]={"status":"failed","error_type":type(exc).__name__}
        else:
            report["cross_database_controls_status"]="not_run_without_verified_permissions_and_synthetic_opt_in"
    return ok


def groq_diagnostic():
    from groq import Groq
    client=Groq(api_key=os.environ["GROQ_API_KEY"],timeout=20,max_retries=0)
    slots={"explorer":os.getenv("GROQ_EXPLORER_MODEL","openai/gpt-oss-120b"),
           "generator":os.getenv("GROQ_GENERATOR_MODEL","openai/gpt-oss-120b"),
           "executor":os.getenv("GROQ_EXECUTOR_MODEL","openai/gpt-oss-20b")}
    available={m.id for m in client.models.list().data}
    result={"model_slots_available":{slot:model in available for slot,model in slots.items()}}
    if all(result["model_slots_available"].values()):
        response=client.chat.completions.create(model=slots["executor"],messages=[{"role":"user","content":"Responde solamente OK."}],max_completion_tokens=256,temperature=0)
        result["constant_prompt_completion"]=bool(response.choices[0].message.content)
    return result


def historical_schema_incompatible(delta):
    """Additions in new tables do not invalidate the historical subgraph."""
    if not delta or any(delta.get(k) for k in ("removed_columns", "changed_columns", "removed_fk_columns", "removed_pk_columns")):
        return True
    historical = json.loads((PROJECT_ROOT / "artifacts/catalog_raw.json").read_text(encoding="utf-8"))
    return any(f[1] in historical for f in delta.get("added_fk_columns", [])) or any(k[0] in historical for k in delta.get("added_pk_columns", []))


def baseline(report):
    from src.db import connection
    from src.query_pipeline import QueryPipeline
    # Original Explorer writes embeddings on cache mismatch; avoid changing originals.
    integrity=report["integrity"]
    if not all(integrity.get(k) for k in ("historical_usable","historical_cache_mtime_compatible","model_usable")):
        return {"status":"blocked_historical_integrity"}
    if os.getenv("SQLSERVER_DATABASE","SIDINACC_LOCAL")!="SIDINACC_LOCAL":
        return {"status":"blocked_default_database_must_be_SIDINACC_LOCAL"}
    delta=report.get("historical_schema_delta")
    if historical_schema_incompatible(delta):
        return {"status":"blocked_historical_schema_change"}
    os.environ.setdefault("HF_HUB_OFFLINE","1")
    pipeline=QueryPipeline.from_defaults()
    cases=[
        ("personas","¿Cuántas personas hay registradas en total, sin filtrar por indicadores?","SELECT COUNT_BIG(*) AS total FROM dbo.CAF_PERSONA"),
        ("establecimientos","¿Cuántos establecimientos existen en total, sin filtrar por indicadores?","SELECT COUNT_BIG(*) AS total FROM dbo.RCS_ESTABLECIMIENTO"),
        ("familias","¿Cuántas familias están registradas en total, sin filtrar por indicadores?","SELECT COUNT_BIG(*) AS total FROM dbo.CAF_FAMILIA"),
    ]
    result={}
    with connection() as conn:
        cursor=conn.cursor(as_dict=True)
        for key,question,control in cases:
            try:
                expected=rows(cursor,control)[0]["total"]
                observed=pipeline.run(question)
                payload=observed.get("execution",{})
                values=[v for row in payload.get("rows",[]) for v in row.values()]
                sql=observed.get("generation",{}).get("sql")
                result[key]={"stage":observed.get("stage"),"control_sql":control,"expected_aggregate":expected,
                             "observed_aggregate":values[0] if len(values)==1 and type(values[0]) is int and values[0]>=0 else None,
                             "generated_sql_sha256":hashlib.sha256(sql.encode("utf-8")).hexdigest() if isinstance(sql,str) else None,
                             "matched":bool(observed.get("success") and not payload.get("truncated") and values==[expected])}
            except Exception as exc:
                result[key]={"status":"failed","error_type":type(exc).__name__}
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--synthetic",action="store_true",help="Confirm both local databases contain only synthetic data; enables aggregate controls")
    parser.add_argument("--groq",action="store_true",help="Check provider models and constant prompt, no DB data")
    parser.add_argument("--baseline",action="store_true",help="Run original agent on three aggregate controls; requires synthetic opt-in and Groq")
    args=parser.parse_args()
    if args.baseline and not (args.synthetic and args.groq):
        parser.error("--baseline requires --synthetic --groq")
    report={"checked_at_utc":datetime.now(timezone.utc).isoformat(),"synthetic_attestation":args.synthetic,
            "integrity":historical_integrity()}
    try:
        from dotenv import load_dotenv
        load_dotenv(PROJECT_ROOT/".env",override=False)
        report["configured"]={k:bool(os.getenv(k)) for k in ("SQLSERVER_USER","SQLSERVER_PASSWORD","GROQ_API_KEY")}
        sql_ok=sql_diagnostic(report,args.synthetic)
    except Exception as exc:
        report["sql_error_type"]=type(exc).__name__
        sql_ok=False
    if args.groq:
        try:
            report["groq"]=groq_diagnostic()
        except Exception as exc:
            report["groq"]={"status":"failed","error_type":type(exc).__name__}
    if args.baseline and sql_ok and report.get("groq",{}).get("constant_prompt_completion"):
        try:
            report["baseline"]=baseline(report)
        except Exception as exc:
            report["baseline"]={"status":"failed","error_type":type(exc).__name__}
    elif args.baseline:
        report["baseline"]={"status":"blocked_prerequisites"}
    out=PROJECT_ROOT/"results/diagnostic_stage1.json"
    out.parent.mkdir(parents=True,exist_ok=True)
    out.write_text(json.dumps(report,ensure_ascii=False,indent=2,default=str),encoding="utf-8")
    # Paths and statuses only; never print rows, user names, credentials or provider exceptions.
    print("SQL verified:",sql_ok)
    print("TCP error code:",report.get("tcp_error_code"))
    print("Database statuses:",{k:v.get("status") for k,v in report.get("databases",{}).items()})
    print("Groq minimal:",report.get("groq",{}).get("constant_prompt_completion"))
    print("Local report: results/diagnostic_stage1.json")
    groq_ok=not args.groq or bool(report.get("groq",{}).get("constant_prompt_completion"))
    baseline_ok=not args.baseline or all(report.get("baseline",{}).get(k,{}).get("matched") for k in ("personas","establecimientos","familias"))
    controls_ok=not args.synthetic or bool(report.get("cross_database_controls")) and all("total" in r for r in report["cross_database_controls"].values())
    return 0 if sql_ok and groq_ok and baseline_ok and controls_ok else 1


if __name__=="__main__":
    raise SystemExit(main())


