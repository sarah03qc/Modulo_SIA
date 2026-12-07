"""Common multibase context for SQL generation, validation and execution (Paso 5.1).

Every context source (A full compact schema, B BM25 + graph, C explorer 4.4,
D manually prepared ideal context) produces the same `MultibaseContext`. Generator,
validator and executor depend only on this object, never on how it was obtained.

Relationships are always the canonical, enabled relations of the verified graph:
a provider may choose which relationships to include, never their content.
"""
import json
import re
from dataclasses import dataclass, field
from typing import Protocol

from src.semantic_policy import RULES
from src.services.explorer_tools import COLUMN_ROLES, _edge_relations

DATABASES = ("SIA_CENCINAI", "SIDINACC_LOCAL")
SCHEMA = "dbo"
STRATEGIES = ("full_schema", "bm25_graph", "explorer_4_4", "ideal")
SELECTED_ROLES = COLUMN_ROLES + ("join_key",)
ENTITY_LIMIT = 80          # the whole eligible schema has 55 entities
_COLUMN_FIELDS = ("name", "type", "nullable", "is_pk", "collation", "description")


class ContextError(ValueError):
    """A context that references unknown, ineligible or unverified schema elements."""


@dataclass(frozen=True)
class MultibaseContext:
    question: str
    strategy: str
    entities: dict                      # qualified name -> entity metadata
    relationships: tuple                # canonical enabled relations among the entities
    selected_columns: dict = field(default_factory=dict)   # qualified -> [{"column", "roles"}]
    rules: str = RULES
    notes: tuple = ()

    def tables(self):
        return list(self.entities)

    def databases(self):
        return sorted({entity["database"] for entity in self.entities.values()})

    def column_index(self):
        """{qualified name (casefold): {column (casefold): real column name}}."""
        return {table.casefold(): {c["name"].casefold(): c["name"] for c in entity["columns"]}
                for table, entity in self.entities.items()}


class ContextProvider(Protocol):
    """Interface for the four strategies compared later (not implemented in 5.1)."""
    strategy: str

    def build(self, question: str) -> MultibaseContext: ...


def _canonical(graph, relation):
    for candidate in _edge_relations(graph, relation.get("from_table"), relation.get("to_table")):
        if (candidate.get("constraint_name"), candidate.get("column_pairs")) == (
                relation.get("constraint_name"), relation.get("column_pairs")):
            return candidate
    return None


def _entity(graph, table):
    node = graph.nodes[table]
    return {"database": node["database"], "description": node.get("description", ""),
            "primary_key": list(node.get("primary_key") or []),
            "columns": [{key: column.get(key) for key in _COLUMN_FIELDS} for column in node["columns"]]}


def build_context(graph, question, tables, *, strategy, relationships=None, selected_columns=None, notes=()):
    """Validated context from qualified table names.

    relationships=None includes every enabled relation among the tables; otherwise each
    given relation must exist in the graph (same endpoints, constraint and column pairs)
    and its canonical copy is used. selected_columns is optional generator guidance.
    """
    if strategy not in STRATEGIES:
        raise ContextError(f"Unknown context strategy: {strategy}")
    tables = list(dict.fromkeys(tables))
    if not tables or len(tables) > ENTITY_LIMIT:
        raise ContextError("A context needs between 1 and 80 entities")
    for table in tables:
        parts = table.split(".")
        if table not in graph or len(parts) != 3 or parts[0] not in DATABASES or parts[1] != SCHEMA:
            raise ContextError(f"Unknown or ineligible entity: {table}")
    scope = set(tables)
    if relationships is None:
        chosen, seen = [], set()
        for i, a in enumerate(tables):
            for b in tables[i:]:
                for relation in _edge_relations(graph, a, b):
                    key = (relation["from_table"], relation["to_table"], relation.get("constraint_name"),
                           json.dumps(relation.get("column_pairs"), sort_keys=True))
                    if key not in seen:
                        seen.add(key)
                        chosen.append(relation)
    else:
        chosen = []
        for relation in relationships:
            canonical = _canonical(graph, relation)
            if canonical is None or not {canonical["from_table"], canonical["to_table"]} <= scope:
                raise ContextError("Relationship not enabled in the graph or outside the context entities")
            if canonical not in chosen:
                chosen.append(canonical)
    entities = {table: _entity(graph, table) for table in tables}
    selected = {}
    for table, uses in (selected_columns or {}).items():
        if table not in entities:
            raise ContextError(f"Selected column of an entity outside the context: {table}")
        names = {c["name"] for c in entities[table]["columns"]}
        for use in uses:
            roles = use.get("roles") or []
            if use.get("column") not in names or not roles or any(r not in SELECTED_ROLES for r in roles):
                raise ContextError(f"Invalid selected column: {table}.{use.get('column')}")
        selected[table] = [{"column": u["column"], "roles": list(u["roles"])} for u in uses]
    return MultibaseContext(question=question, strategy=strategy, entities=entities,
                            relationships=tuple(chosen), selected_columns=selected, notes=tuple(notes))


def context_from_explorer_result(graph, question, result):
    """Adapter for the Paso 4.4 explorer output (strategy C); the explorer is not modified."""
    if result.get("status") != "ready":
        raise ContextError("Only a ready explorer result can feed SQL generation")
    return build_context(graph, question, result["tables"], strategy="explorer_4_4",
                         relationships=result.get("relationships") or [],
                         selected_columns=result.get("columns_used") or {},
                         notes=tuple(result.get("warnings") or ()))


def full_schema_context(graph, question=""):
    """Every eligible entity and every enabled relation (experimental strategy A input)."""
    return build_context(graph, question, sorted(graph), strategy="full_schema")


# ---------------------------------------------------------------------------
# Compact prompt representation and size measurement
# ---------------------------------------------------------------------------
def _column_line(column, descriptions):
    flags = [flag for flag, on in (("PK", column.get("is_pk")), ("NULL", column.get("nullable"))) if on]
    if column.get("collation"):
        flags.append(column["collation"])
    text = f'{column["name"]} {column.get("type") or "?"}' + (f' [{",".join(flags)}]' if flags else "")
    if descriptions and column.get("description"):
        text += " — " + column["description"]
    return text


def compact_payload(context, *, column_descriptions=True):
    """Compact, complete generator input: every entity, column and relation appears once.

    Relations keep the canonical JOIN condition (all composite pairs, COLLATE and the
    self-join aliases). Domain rules appear once.
    """
    entities = []
    for table, entity in context.entities.items():
        item = {"name": table, "description": entity["description"],
                "columns": [_column_line(c, column_descriptions) for c in entity["columns"]]}
        if table in context.selected_columns:
            item["selected"] = {u["column"]: u["roles"] for u in context.selected_columns[table]}
        entities.append(item)
    relations = []
    for relation in context.relationships:
        item = {"from": relation["from_table"], "to": relation["to_table"], "kind": relation["kind"],
                "join": relation["join_condition"]}
        if relation.get("join_aliases"):
            item["aliases"] = relation["join_aliases"]
        if relation.get("cardinality"):
            item["cardinality"] = relation["cardinality"]
        relations.append(item)
    return {"databases": context.databases(), "rules": context.rules, "entities": entities,
            "relationships": relations}


# ---- Paso 5.3.1: compact serialization (same content, fewer repeated tokens) ----------
PAYLOAD_VERSION = "5.3.1-compact"
_BOILERPLATE = re.compile(r".* registrad[oa] para \w+\.?")
_REFERENCE = re.compile(r"Referencia a (\w+)\.dbo\.(\w+)\.(\w+);.*")


def _short(qualified):
    return qualified.split(".")[-1]


def _short_description(description, table):
    """Drop generated boilerplate that repeats the column name, the PK flag or the
    relationship list; keep every informative description."""
    if not description or _BOILERPLATE.fullmatch(description) or description.startswith("Componente de clave primaria"):
        return ""
    match = _REFERENCE.fullmatch(description)
    if match:
        return f"ref {match.group(2)}.{match.group(3)}"
    return description


def _short_join(condition, tables):
    for table in sorted(tables, key=len, reverse=True):
        condition = condition.replace(table + ".", _short(table) + ".")
    return condition


def compact_payload_v2(context):
    """Compact generator input (Paso 5.3.1). Every entity, column and relation of the
    context is kept; only redundant serialization is removed: database default collations
    stated once, generated boilerplate descriptions dropped, FK descriptions shortened, and
    JOIN conditions written with short table names (unique across both databases) instead
    of repeated from/to fields and three-part names."""
    defaults = {}
    for database in context.databases():
        counts = {}
        for entity in context.entities.values():
            if entity["database"] == database:
                for column in entity["columns"]:
                    if column.get("collation"):
                        counts[column["collation"]] = counts.get(column["collation"], 0) + 1
        defaults[database] = max(sorted(counts), key=counts.get) if counts else None
    shorts = [_short(t) for t in context.entities]
    if len(set(s.casefold() for s in shorts)) != len(shorts):
        raise ContextError("Short table names must be unique to compact JOIN conditions")
    entities = []
    for table, entity in context.entities.items():
        lines = []
        for column in entity["columns"]:
            flags = [flag for flag, on in (("PK", column.get("is_pk")), ("NULL", column.get("nullable"))) if on]
            if column.get("collation") and column["collation"] != defaults[entity["database"]]:
                flags.append(column["collation"])
            text = f'{column["name"]} {column.get("type") or "?"}' + (f' [{",".join(flags)}]' if flags else "")
            description = _short_description(column.get("description"), table)
            lines.append(text + (" — " + description if description else ""))
        item = {"name": table, "description": entity["description"], "columns": lines}
        if table in context.selected_columns:
            item["selected"] = {u["column"]: u["roles"] for u in context.selected_columns[table]}
        entities.append(item)
    relations = []
    for relation in context.relationships:
        item = {"join": _short_join(relation["join_condition"], context.entities)}
        if relation.get("cardinality"):
            item["card"] = relation["cardinality"]
        if relation.get("kind") and relation["kind"] != "declared_fk":
            item["kind"] = relation["kind"]          # inferred / verified_logical: not physical FKs
        if relation.get("join_aliases"):
            item["aliases"] = relation["join_aliases"]
        relations.append(item)
    return {"databases": {d: {"default_collation": c} for d, c in defaults.items()}, "rules": context.rules,
            "entities": entities, "relationships": relations}


def serialize(payload):
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


# Real Groq input tokens / ceil(bytes/4) over the 16 calls of the Paso 4.4 battery
# (compact JSON with identifiers): min 0.877, median 0.947, max 1.014.
CALIBRATION = {"source": "Paso 4.4 Groq battery, 16 calls", "min": 0.877, "median": 0.947, "max": 1.014}


def size_report(text, exact_counter=None):
    """Size of a prompt component. Estimates are heuristics, never an exact count.

    estimated_tokens_bytes4: ceil(UTF-8 bytes / 4), the local budget heuristic.
    estimated_tokens_range: bytes4 x the observed real/estimate ratios (CALIBRATION).
    exact_tokens: only when a provider-compatible tokenizer (o200k) is supplied.
    """
    data = text.encode("utf-8")
    estimate = (len(data) + 3) // 4
    report = {"bytes": len(data), "characters": len(text), "estimated_tokens_bytes4": estimate,
              "estimated_tokens_range": {key: round(estimate * CALIBRATION[key]) for key in ("min", "median", "max")},
              "exact_tokens": None, "exact_tokenizer": None}
    if exact_counter is not None:
        name, count = exact_counter
        report.update(exact_tokens=count(text), exact_tokenizer=name)
    return report
