"""Versioned semantic overlay (Paso 5.4.1).

Corrects descriptions that contradict the enabled relations of the verified graph, without
touching the historical catalog/graph artifacts (their hashes are preserved). The overlay
is a JSON file (knowledge/semantic_overlay.json) with one entry per correction (previous
text, new text, category, justification, evidence) built by scripts/build_semantic_overlay.py.

Rules of the layer:
- The enabled relations of the graph remain the only source of truth for JOINs.
- A description may say two columns represent the same concept; it never suggests a direct
  relation that is not enabled.
- Each correction applies only if the stored previous text equals the current description
  (the overlay is bound to the exact historical artifact version).

audit() detects the contradiction patterns on any view of the descriptions, so tests can
show findings on the original catalog and none once the overlay is applied.
"""
import hashlib
import json
import re
from dataclasses import replace
from functools import lru_cache

from src.project_paths import PROJECT_ROOT

OVERLAY_PATH = PROJECT_ROOT / "knowledge" / "semantic_overlay.json"


class OverlayError(ValueError):
    pass


@lru_cache(maxsize=1)
def load():
    data = json.loads(OVERLAY_PATH.read_text(encoding="utf-8"))
    data["sha256"] = hashlib.sha256(OVERLAY_PATH.read_bytes()).hexdigest()
    return data


def version():
    data = load()
    return {"overlay": data["version"], "sha256": data["sha256"], "corrections": len(data["corrections"])}


# ---- relations of the verified graph ----------------------------------------------------------
def column_relations(graph):
    """{(table, column): [relation, ...]} for every enabled relation, both endpoints."""
    from src.services.explorer_tools import _edge_relations
    out, seen = {}, set()
    tables = list(graph)
    for i, a in enumerate(tables):
        for b in tables[i:]:
            for relation in _edge_relations(graph, a, b):
                key = (relation["from_table"], relation["to_table"], json.dumps(relation["column_pairs"], sort_keys=True))
                if key in seen:
                    continue
                seen.add(key)
                for pair in relation["column_pairs"]:
                    out.setdefault((relation["from_table"], pair["from_column"]), []).append(relation)
                    out.setdefault((relation["to_table"], pair["to_column"]), []).append(relation)
    return out


# ---- application ----------------------------------------------------------------------------
def _index(corrections):
    return {(c["target"], c["table"], c.get("column")): c for c in corrections}


def apply_descriptions(table, entity, corrections):
    """Entity metadata with corrected descriptions (no other field changes)."""
    index = _index(corrections)
    entity = dict(entity)
    fix = index.get(("entity", table, None))
    if fix:
        if entity["description"] != fix["old"]:
            raise OverlayError(f"Overlay does not match the entity description of {table}")
        entity["description"] = fix["new"]
    columns = []
    for column in entity["columns"]:
        fix = index.get(("column", table, column["name"]))
        if fix:
            if (column.get("description") or "") != fix["old"]:
                raise OverlayError(f"Overlay does not match the description of {table}.{column['name']}")
            column = dict(column, description=fix["new"])
        columns.append(column)
    entity["columns"] = columns
    return entity


def apply_rules(rules, rule_fixes):
    lines = rules.split("\n")
    for fix in rule_fixes:
        if fix["old"] not in lines:
            raise OverlayError("Overlay rule does not match the business rules")
        lines[lines.index(fix["old"])] = fix["new"]
    return "\n".join(lines)


def apply(context, overlay=None):
    """MultibaseContext with the overlay applied. Entities, columns, relationships and
    selected columns are unchanged; only descriptions and rule wording are corrected."""
    overlay = overlay or load()
    corrections = overlay["corrections"]
    entities = {table: apply_descriptions(table, entity, corrections) for table, entity in context.entities.items()}
    return replace(context, entities=entities, rules=apply_rules(context.rules, overlay["rules"]))


def validate(graph, overlay=None):
    """Every correction targets an existing element and matches its current text."""
    from src.multibase_context import _entity
    overlay = overlay or load()
    problems = []
    for fix in overlay["corrections"]:
        if fix["table"] not in graph:
            problems.append(f"unknown entity {fix['table']}")
            continue
        entity = _entity(graph, fix["table"])
        if fix["target"] == "entity":
            current = entity["description"]
        else:
            match = [c for c in entity["columns"] if c["name"] == fix.get("column")]
            if not match:
                problems.append(f"unknown column {fix['table']}.{fix.get('column')}")
                continue
            current = match[0].get("description") or ""
        if current != fix["old"]:
            problems.append(f"stale correction {fix['id']}")
        if not fix.get("justification") or fix.get("evidence") not in ("verificado", "inferencia"):
            problems.append(f"undocumented correction {fix['id']}")
    from src.semantic_policy import RULES
    for fix in overlay["rules"]:
        if fix["old"] not in RULES.split("\n"):
            problems.append("stale rule correction")
    return problems


# ---- audit ----------------------------------------------------------------------------------
_POINTS_TO = re.compile(r"(?:vinculad[oa] a|referencia(?:da)? (?:a|en)|se refiere a(?: la tabla)?|clave foránea a)\s+"
                        r"(?:(?:SIA_CENCINAI|SIDINACC_LOCAL)\.dbo\.)?([A-Za-z_]+)", re.IGNORECASE)
_DENIES = re.compile(r"no se confirma una relaci|sin relación declarada|no está declarada como FK|parece referenciar|"
                     r"no se confirma si es una clave foránea|interpretación depende de la lógica|sugiere una relación",
                     re.IGNORECASE)
_VAGUE_COMPOSITE = re.compile(r"si es compuesta", re.IGNORECASE)
_SCOPE_IDS = re.compile(r"^(?:destino_)?(establecimiento_id|oficina_local_id|region_id)$", re.IGNORECASE)
_NO_RELATION_STATED = re.compile(r"sin relación autorizada", re.IGNORECASE)


def _short_tables(graph):
    return {t.split(".")[-1].casefold(): t for t in graph}


def audit(graph, *, overlay=None, glossary=None):
    """Findings on the description view (original if overlay is None, corrected otherwise).

    Categories: join_directo_sugerido, relacion_negada, compuesta_ambigua,
    identificador_sin_relacion, regla_contradictoria, glosario_contradictorio.
    """
    from src.multibase_context import _entity
    from src.semantic_policy import RULES
    relations = column_relations(graph)
    shorts = _short_tables(graph)
    corrections = overlay["corrections"] if overlay else []
    findings = []
    for table in graph:
        entity = apply_descriptions(table, _entity(graph, table), corrections) if overlay else _entity(graph, table)
        for column in entity["columns"]:
            description = column.get("description") or ""
            related = relations.get((table, column["name"]), [])
            partners = {r["to_table"] if r["from_table"] == table else r["from_table"] for r in related}
            for match in _POINTS_TO.finditer(description):
                target = shorts.get(match.group(1).casefold())
                if target and target != table and target not in partners and not _NO_RELATION_STATED.search(description):
                    findings.append({"category": "join_directo_sugerido", "table": table, "column": column["name"],
                                     "target": target, "text": description})
            if related and _DENIES.search(description):
                findings.append({"category": "relacion_negada", "table": table, "column": column["name"], "text": description})
            if _VAGUE_COMPOSITE.search(description):
                findings.append({"category": "compuesta_ambigua", "table": table, "column": column["name"], "text": description})
            if _SCOPE_IDS.match(column["name"]) and not related and not _NO_RELATION_STATED.search(description):
                findings.append({"category": "identificador_sin_relacion", "table": table, "column": column["name"],
                                 "text": description})
        if _DENIES.search(entity["description"]) and any(
                relations.get((table, c["name"])) for c in entity["columns"] if c["name"].casefold() in entity["description"].casefold()):
            findings.append({"category": "relacion_negada", "table": table, "column": None, "text": entity["description"]})
    rules = apply_rules(RULES, overlay["rules"]) if overlay else RULES
    for line in rules.split("\n"):
        if "solicitar aclaración" in line and "activos" in line and "SIDINACC" not in line:
            findings.append({"category": "regla_contradictoria", "text": line,
                             "reason": "caso_ai.estado documenta ACTIVO/CERRADO: los casos activos no son ambiguos"})
        if "fecha del sistema como período actual" in line and "RCS_idPeriodo" not in line.split("fecha del sistema")[1]:
            findings.append({"category": "regla_contradictoria", "text": line,
                             "reason": "prohíbe la fecha de ejecución en general, también para fechas funcionales de SIA"})
    for concept in (glossary or {}).get("concepts", []):
        for item in concept.get("context_dependent", []):
            if re.search(r"o de la referencia", item.get("reading", ""), re.IGNORECASE):
                findings.append({"category": "glosario_contradictorio", "concept": concept["id"], "text": item["reading"],
                                 "reason": "ref_referencia.establecimiento_id no tiene relación autorizada con RCS_ESTABLECIMIENTO"})
    return findings
