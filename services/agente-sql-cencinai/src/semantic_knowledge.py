"""Complementary semantic knowledge for SQL generation (Paso 5.2.1).

Two explicit, versioned layers kept outside the original catalog/graph artifacts:
- knowledge/glossary.json: institutional concepts and natural-language equivalents
  (clear equivalents, context-dependent readings, ambiguous expressions).
- knowledge/granularity.json: row grain of countable entities, countable units and the
  columns by which a unit repeats.
Both are validated against the verified graph (tables, columns, primary keys). The
structure is independent of the generator so a retriever can reuse it later.
"""
import hashlib
import json
from functools import lru_cache

from src.project_paths import PROJECT_ROOT

KNOWLEDGE_DIR = PROJECT_ROOT / "knowledge"
GLOSSARY_PATH = KNOWLEDGE_DIR / "glossary.json"
GRANULARITY_PATH = KNOWLEDGE_DIR / "granularity.json"


class KnowledgeError(ValueError):
    pass


def _read(path):
    return json.loads(path.read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def load():
    """(glossary, granularity, version) with a content hash of both files."""
    glossary, granularity = _read(GLOSSARY_PATH), _read(GRANULARITY_PATH)
    digest = hashlib.sha256(GLOSSARY_PATH.read_bytes() + b"\0" + GRANULARITY_PATH.read_bytes()).hexdigest()
    version = {"glossary": glossary["version"], "granularity": granularity["version"], "sha256": digest}
    return glossary, granularity, version


def _columns(graph, table):
    from src.multibase_context import _entity
    return {c["name"]: c for c in _entity(graph, table)["columns"]}


def _split(qualified):
    table, column = qualified.rsplit(".", 1)
    return table, column


def validate(graph, glossary=None, granularity=None):
    """Every referenced entity and column must exist in the verified graph; a unit marked
    unique must be the single-column primary key. Returns the list of problems."""
    if glossary is None or granularity is None:
        glossary, granularity, _ = load()
    problems, seen = [], set()
    for concept in glossary["concepts"]:
        if concept["id"] in seen:
            problems.append(f"duplicate concept {concept['id']}")
        seen.add(concept["id"])
        if not concept.get("equivalents"):
            problems.append(f"{concept['id']}: no equivalents")
        if concept.get("scope") != "global" and not concept.get("entities"):
            problems.append(f"{concept['id']}: no entities")
        for table in concept.get("entities", []):
            if table not in graph:
                problems.append(f"{concept['id']}: unknown entity {table}")
        for identifier in concept.get("identifiers", []):
            if not any(identifier in _columns(graph, table) for table in graph):
                problems.append(f"{concept['id']}: identifier column {identifier} not found in any entity")
        if concept.get("count_unit"):
            table, column = _split(concept["count_unit"])
            if table not in graph or column not in _columns(graph, table):
                problems.append(f"{concept['id']}: unknown count unit {concept['count_unit']}")
    for table, info in granularity["entities"].items():
        if table not in graph:
            problems.append(f"granularity: unknown entity {table}")
            continue
        columns = _columns(graph, table)
        pk = [name for name, c in columns.items() if c["is_pk"]]
        for unit, spec in info["units"].items():
            if spec["column"] not in columns:
                problems.append(f"{table}: unknown column {spec['column']} for {unit}")
            elif spec["unique"] and pk != [spec["column"]]:
                problems.append(f"{table}: {unit} marked unique but {spec['column']} is not the primary key")
        for column in info.get("repeats_by", []):
            if column not in columns:
                problems.append(f"{table}: unknown repeats_by column {column}")
    return problems


def select(context):
    """Knowledge relevant to a MultibaseContext: global concepts; concepts whose entity is in
    the context or whose identifier columns appear in a context entity (Paso 5.3.1); temporal
    and ambiguous expressions; and the grain of the context entities. Raises KnowledgeError if
    a selected grain entry names a column absent from the context."""
    glossary, granularity, version = load()
    tables = set(context.tables())
    column_names = {c["name"] for entity in context.entities.values() for c in entity["columns"]}
    concepts = []
    for concept in glossary["concepts"]:
        present = [t for t in concept.get("entities", []) if t in tables]
        linked = [i for i in concept.get("identifiers", []) if i in column_names]
        if concept.get("scope") == "global" or present or linked:
            entry = {"concepto": concept["concept"], "equivalentes": concept["equivalents"]}
            if present:
                entry["entidades"] = present
            elif linked:
                # Concept reached only through an identifier column: short form (no readings),
                # to keep the prompt small; the general rules live in the generator prompt.
                entry["identificadores_en_contexto"] = linked
            if concept.get("context_dependent") and (present or concept.get("scope") == "global"):
                entry["dependiente_del_contexto"] = concept["context_dependent"]
            concepts.append(entry)
    grain = {}
    for table in context.tables():
        info = granularity["entities"].get(table)
        if not info:
            continue
        names = {c["name"] for c in context.entities[table]["columns"]}
        for column in [s["column"] for s in info["units"].values()] + info.get("repeats_by", []):
            if column not in names:
                raise KnowledgeError(f"Granularity column {table}.{column} is not in the context")
        grain[table] = {"fila": info["row"],
                        "unidades": {u: s["column"] + (" (única por fila)" if s["unique"] else " (se repite)")
                                     for u, s in info["units"].items()},
                        **({"se_repite_por": info["repeats_by"]} if info.get("repeats_by") else {})}
    return {"version": version, "glosario": concepts, "expresiones_temporales": glossary["temporal"],
            "expresiones_ambiguas": glossary["ambiguous"], "granularidad": grain}


def render(selected):
    """Compact JSON for the prompt (version metadata stays out of the model input; the usage
    rules live once in the generator prompt, Paso 5.3.1)."""
    payload = {k: v for k, v in selected.items() if k != "version"}
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
