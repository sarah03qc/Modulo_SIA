"""Paso 7.2.1 - extract verified values of small functional catalogs (read-only; no LLM).

Every query is a fixed single-table SELECT validated by the chatbot's multibase validator on the
full-schema context and executed with the read-only account (execute_multibase_query). Output:
knowledge/catalog_values.json (versioned; an existing file is never overwritten: a new
extraction is written next to it for review).

Included:
  * cat_item (SIA): every catalog type (codigo_catalogo) with at most MAX_ITEMS items, with
    cat_item_id, codigo, etiqueta and activo; for each, the columns that point to it, derived from
    the cat_item relations of the verified graph and the catalog codes actually stored there.
  * SIDINACC small non-territorial catalogs: CAF_CAT_SEXO, CAF_CAT_TIPO_CLIENTE, RCS_PERIODO.
Excluded: personal records, territorial catalogs, CAF_SERVICIO (demonstration values) and any
value marked as synthetic demonstration ("SINTETICO", "Demo").
Usage: .\\.venv\\Scripts\\python.exe -m scripts.build_catalog_values
"""
import json
import re
import sys
import time
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

VERSION = "7.2.1-1"
MAX_ITEMS = 60
CAT_ITEM = "SIA_CENCINAI.dbo.cat_item"
SIDINACC_TABLES = {  # table: (key, label)
    "SIDINACC_LOCAL.dbo.CAF_CAT_SEXO": ("CAT_idSexo", "SNB_descripcion"),
    "SIDINACC_LOCAL.dbo.CAF_CAT_TIPO_CLIENTE": ("CAT_idTipoCliente", "SNB_descripcion"),
    "SIDINACC_LOCAL.dbo.RCS_PERIODO": ("RCS_idPeriodo", "RCS_descripcion"),
}
DEMO = re.compile(r"sintetic|\bdemo\b", re.I)


def cat_item_relations(context):
    """(table, item_column, catalog_column) for every enabled relation to cat_item."""
    out = []
    for relation in context.relationships:
        if relation["to_table"] != CAT_ITEM:
            continue
        pairs = {p["to_column"]: p["from_column"] for p in relation["column_pairs"]}
        if "cat_item_id" in pairs and "codigo_catalogo" in pairs:
            out.append((relation["from_table"], pairs["cat_item_id"], pairs["codigo_catalogo"]))
    return out


def extract(context, execute):
    run = lambda sql: execute(sql, context, None)[0]["rows"]
    used = {}
    for table, item_column, catalog_column in cat_item_relations(context):
        for row in run(f"SELECT DISTINCT t1.{catalog_column} AS catalogo FROM {table} AS t1 WHERE t1.{catalog_column} IS NOT NULL"):
            used.setdefault(row["catalogo"], []).append({"table": table, "item_column": item_column, "catalog_column": catalog_column})
    sizes = {r["catalogo"]: r["n"] for r in run(f"SELECT t1.codigo_catalogo AS catalogo, COUNT(*) AS n FROM {CAT_ITEM} AS t1 GROUP BY t1.codigo_catalogo")}
    catalogs, skipped = {}, {}
    for code, size in sorted(sizes.items()):
        if size > MAX_ITEMS:
            skipped[code] = f"{size} valores (> {MAX_ITEMS})"
            continue
        rows = run(f"SELECT t1.cat_item_id AS id, t1.codigo AS codigo, t1.etiqueta AS etiqueta, t1.activo AS activo, t1.orden AS orden "
                   f"FROM {CAT_ITEM} AS t1 WHERE t1.codigo_catalogo = N'{code.replace(chr(39), chr(39) * 2)}'")
        items = [{"id": r["id"], "codigo": r["codigo"], "etiqueta": (r["etiqueta"] or "")[:80], "activo": bool(r["activo"]),
                  "orden": r["orden"]} for r in rows if not DEMO.search(f"{r['codigo']} {r['etiqueta']}")]
        items.sort(key=lambda i: (i["orden"] is None, i["orden"], i["codigo"]))
        if items:
            catalogs[code] = {"items": items, "used_by": used.get(code, [])}
    tables = {}
    for table, (key, label) in SIDINACC_TABLES.items():
        rows = run(f"SELECT t1.{key} AS clave, t1.{label} AS etiqueta FROM {table} AS t1")
        if len(rows) <= MAX_ITEMS:
            tables[table] = {"key": key, "label": label,
                             "items": [{"key": str(r["clave"]).removesuffix(".0"), "label": r["etiqueta"]} for r in rows
                                       if r["etiqueta"] and not DEMO.search(str(r["etiqueta"]))]}
    return {"version": VERSION, "extracted": time.strftime("%Y-%m-%d %H:%M"),
            "source": "Consultas fijas de solo lectura validadas por el validador multibase (scripts/build_catalog_values.py)",
            "cat_item": {"key": ["cat_item_id", "codigo_catalogo"], "catalogs": catalogs, "skipped": skipped},
            "tables": tables,
            "excluded": ["registros personales", "catálogos territoriales (región, oficina local, establecimiento)",
                         "CAF_SERVICIO (valores de demostración)", "valores marcados como sintéticos de demostración"]}


def main(argv=None):
    from scripts.build_full_schema_context import load_verified_graph
    from src.agent_ejecutor import execute_multibase_query
    from src.catalog_values import VALUES_PATH, render, validate
    from src.multibase_context import full_schema_context
    graph = load_verified_graph()
    context = full_schema_context(graph, "")
    data = extract(context, lambda sql, ctx, q: execute_multibase_query(sql, ctx, q, max_rows=1000))
    problems = validate(graph, data)
    if problems:
        raise SystemExit("Catalog values do not match the graph: " + "; ".join(problems))
    target = VALUES_PATH if not VALUES_PATH.exists() else VALUES_PATH.with_name(f"catalog_values.{time.strftime('%Y%m%d%H%M')}.json")
    target.write_text(json.dumps(data, ensure_ascii=False, indent=1, default=str) + "\n", encoding="utf-8")
    text = render(data)
    print(json.dumps({"file": target.name, "cat_item_catalogs": len(data["cat_item"]["catalogs"]),
                      "items": sum(len(c["items"]) for c in data["cat_item"]["catalogs"].values()),
                      "skipped": data["cat_item"]["skipped"], "sidinacc_tables": list(data["tables"]),
                      "render_chars": len(text), "render_tokens_estimate": round(len(text) / 3.6)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
