"""Read-only technical metadata extraction for the two local databases.

No row samples, enrichment, inferred relationships or graph generation.
The historical catalog is never written by this module.
"""
import json
import os
from src.db import connection, verify_readonly, ConfigurationError, DatabaseError
from src.project_paths import PROJECT_ROOT

DATABASES = ("SIA_CENCINAI", "SIDINACC_LOCAL")
OUTPUT_PATH = PROJECT_ROOT / "artifacts" / "multibase" / "catalog_raw.json"

COLUMN_SQL = """SELECT s.name AS schema_name,o.name AS table_name,
    RTRIM(o.type) AS object_type,c.name AS column_name,c.column_id,
    ty.name AS data_type,c.max_length,c.precision,c.scale,c.is_nullable,
    c.collation_name,
    COALESCE((SELECT MAX(ic.key_ordinal) FROM sys.index_columns ic
      JOIN sys.indexes i ON i.object_id=ic.object_id AND i.index_id=ic.index_id
      WHERE ic.object_id=c.object_id AND ic.column_id=c.column_id
        AND i.is_primary_key=1 AND ic.key_ordinal>0),0) AS pk_ordinal,
    CASE WHEN o.type='U' THEN
      (SELECT SUM(p.rows) FROM sys.partitions p WHERE p.object_id=o.object_id
       AND p.index_id IN (0,1)) ELSE NULL END AS row_count
    FROM sys.objects o JOIN sys.schemas s ON s.schema_id=o.schema_id
    JOIN sys.columns c ON c.object_id=o.object_id
    JOIN sys.types ty ON ty.user_type_id=c.user_type_id
    WHERE o.is_ms_shipped=0 AND o.type IN ('U','V')
    ORDER BY s.name,o.name,c.column_id"""

FK_SQL = """SELECT fk.name AS constraint_name,
    SCHEMA_NAME(a.schema_id) AS from_schema,a.name AS from_name,ca.name AS from_column,
    SCHEMA_NAME(b.schema_id) AS to_schema,b.name AS to_name,cb.name AS to_column,
    fc.constraint_column_id AS ordinal,fk.is_disabled,fk.is_not_trusted
    FROM sys.foreign_keys fk JOIN sys.foreign_key_columns fc
      ON fc.constraint_object_id=fk.object_id
    JOIN sys.tables a ON a.object_id=fc.parent_object_id
    JOIN sys.tables b ON b.object_id=fc.referenced_object_id
    JOIN sys.columns ca ON ca.object_id=a.object_id AND ca.column_id=fc.parent_column_id
    JOIN sys.columns cb ON cb.object_id=b.object_id AND cb.column_id=fc.referenced_column_id
    WHERE a.is_ms_shipped=0 AND b.is_ms_shipped=0
    ORDER BY from_schema,from_name,fk.name,fc.constraint_column_id"""


def qualified(database, schema, name):
    return f"{database}.{schema}.{name}"


def catalog_from_metadata(database, columns, foreign_keys):
    """Pure conversion of metadata to the original per-object structure."""
    if database not in DATABASES:
        raise ValueError("Base de datos no autorizada")
    catalog = {}
    for row in columns:
        name = qualified(database, row["schema_name"], row["table_name"])
        object_type = {"U": "table", "V": "view"}[row["object_type"].strip()]
        info = catalog.setdefault(name, dict(
            table=name, database=database, schema=row["schema_name"],
            name=row["table_name"], object_type=object_type, columns=[],
            primary_key=[], foreign_keys=[], foreign_key_constraints=[],
            row_count=row["row_count"], row_count_is_estimate=object_type == "table",
            description=None, status="pending_review"))
        ordinal = int(row["pk_ordinal"])
        info["columns"].append(dict(
            name=row["column_name"], type=row["data_type"],
            max_length=row["max_length"], precision=row["precision"],
            scale=row["scale"], nullable=bool(row["is_nullable"]),
            collation=row["collation_name"], is_pk=ordinal > 0,
            pk_ordinal=ordinal if ordinal else None))
    for info in catalog.values():
        info["primary_key"] = [c["name"] for c in sorted(
            (c for c in info["columns"] if c["is_pk"]), key=lambda c: c["pk_ordinal"])]
    groups = {}
    for row in foreign_keys:
        source = qualified(database, row["from_schema"], row["from_name"])
        target = qualified(database, row["to_schema"], row["to_name"])
        if source not in catalog or target not in catalog:
            raise ValueError("Metadatos incompletos: extremo de FK fuera del catálogo")
        info = catalog[source]
        pair = dict(constraint_name=row["constraint_name"], from_table=source,
                    from_column=row["from_column"], to_table=target,
                    to_column=row["to_column"], ordinal=int(row["ordinal"]),
                    is_disabled=bool(row["is_disabled"]),
                    is_not_trusted=bool(row["is_not_trusted"]))
        info["foreign_keys"].append(pair)
        col = next(c for c in info["columns"] if c["name"] == pair["from_column"])
        if not any(c["name"] == pair["to_column"] for c in catalog[target]["columns"]):
            raise ValueError("Metadatos incompletos: columna destino de FK")
        reference = f'{target}.{pair["to_column"]}'
        col["is_fk"] = True
        col.setdefault("references", reference)  # compatible con el campo histórico
        col.setdefault("foreign_key_references", []).append(dict(
            constraint_name=pair["constraint_name"], target=reference,
            ordinal=pair["ordinal"]))
        group = groups.setdefault((source, pair["constraint_name"]), dict(
            constraint_name=pair["constraint_name"], from_table=source, to_table=target,
            is_disabled=pair["is_disabled"], is_not_trusted=pair["is_not_trusted"], columns=[]))
        if group["to_table"] != target:
            raise ValueError("Metadatos inconsistentes de FK")
        group["columns"].append(dict(from_column=pair["from_column"],
                                     to_column=pair["to_column"], ordinal=pair["ordinal"]))
    for (source, _), group in groups.items():
        group["columns"].sort(key=lambda p: p["ordinal"])
        if [p["ordinal"] for p in group["columns"]] != list(range(1, len(group["columns"]) + 1)):
            raise ValueError("Metadatos incompletos de FK compuesta")
        catalog[source]["foreign_key_constraints"].append(group)
    for info in catalog.values():
        info["foreign_keys"].sort(key=lambda f: (f["constraint_name"], f["ordinal"]))
    return catalog


def extract_catalog():
    """Use one dedicated connection; verify effective permissions per database."""
    if os.getenv("SQLSERVER_USER", "").casefold() != "cencinai_reader":
        raise ConfigurationError("La extracción multibase exige la cuenta dedicada cencinai_reader.")
    catalog = {}
    with connection() as conn:
        cur = conn.cursor(as_dict=True)
        cur.execute("SELECT HAS_DBACCESS('SIA_CENCINAI') AS sia, HAS_DBACCESS('SIDINACC_LOCAL') AS sid")
        access = cur.fetchone()
        if not access or access["sia"] != 1 or access["sid"] != 1:
            raise ConfigurationError("No hay acceso de lectura a ambas bases.")
        for database in DATABASES:
            # Fixed application allowlist; USE changes only session context.
            cur.execute(f"USE [{database}]")
            verify_readonly(conn)
            cur.execute(COLUMN_SQL)
            columns = cur.fetchall()
            cur.execute(FK_SQL)
            foreign_keys = cur.fetchall()
            extracted = catalog_from_metadata(database, columns, foreign_keys)
            if not extracted:
                raise ConfigurationError(f"No se encontraron objetos visibles en {database}.")
            if catalog.keys() & extracted.keys():
                raise ValueError("Colisión de identificadores multibase")
            catalog.update(extracted)
        cur.close()
    return catalog


def summarize(catalog):
    return {database: {
        "objects": len(items),
        "tables": sum(i["object_type"] == "table" for i in items),
        "views": sum(i["object_type"] == "view" for i in items),
        "columns": sum(len(i["columns"]) for i in items),
        "foreign_keys": sum(len(i["foreign_key_constraints"]) for i in items),
        "foreign_key_pairs": sum(len(i["foreign_keys"]) for i in items),
    } for database in DATABASES
      for items in [[i for i in catalog.values() if i["database"] == database]]}


def save_catalog(catalog):
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    temporary = OUTPUT_PATH.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(catalog, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(OUTPUT_PATH)


if __name__ == "__main__":
    try:
        catalog = extract_catalog()
        save_catalog(catalog)
        print(json.dumps(summarize(catalog), ensure_ascii=False, indent=2))
        print("Catálogo técnico: artifacts/multibase/catalog_raw.json")
    except (ConfigurationError, DatabaseError, ValueError) as exc:
        raise SystemExit(str(exc))
