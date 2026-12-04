"""
Stage 3: navigation graph construction.
Nodes = tables (with their enriched descriptions and columns).
Edges = declared foreign keys and explicitly approved inferred relationships,
with provenance kept separate and no physical constraint changes.
We use networkx in memory, as defined in the architecture for moderate-sized schemas
(without needing a dedicated graph database).
"""
import json
import sys
import pickle
import os
from pathlib import Path

# Standard HTTPS avoids Xet transfer stalls on local Windows networking.
os.environ.setdefault('HF_HUB_DISABLE_XET', '1')

import networkx as nx

if __package__ in (None, ""):
    project_root = Path(__file__).resolve().parent.parent
    if str(project_root) not in sys.path:
        sys.path.insert(0, str(project_root))

from src.project_paths import resolve_artifact_path, PROJECT_ROOT


def embedding_model_location(model_name):
    local = PROJECT_ROOT / '.cache' / 'models' / 'paraphrase-multilingual-MiniLM-L12-v2'
    if model_name == 'paraphrase-multilingual-MiniLM-L12-v2' and (local / 'download_manifest.json').exists():
        return str(local)
    return model_name


def build_graph(catalog: dict) -> nx.DiGraph:
    g = nx.DiGraph()
    print(f"Building graph from catalog (n={len(catalog)} tables)...")

    for table_name, info in catalog.items():
        if info.get("status") != "active":
            continue
        g.add_node(
            table_name,
            description=info["description"],
            columns=info["columns"],
            row_count=info["row_count"],
            example_questions=info.get("example_questions", []),
            foreign_keys=info.get("foreign_keys", []),
            inferred_relationships=info.get("inferred_relationships", []),
            semantic_rules=info.get("semantic_rules", ""),
        )

    for table_name, info in catalog.items():
        if info.get("status") != "active":
            continue
        relationships = [dict(fk, kind='declared_fk', is_declared_fk=True)
            for fk in info["foreign_keys"]]
        relationships += [dict(rel, kind='inferred', is_declared_fk=False)
            for rel in info.get('inferred_relationships', []) if rel.get('status') == 'approved']
        for fk in relationships:
            if fk["to_table"] not in g:
                continue
            target = fk["to_table"]
            if g.has_edge(table_name, target):
                g[table_name][target]["relationships"].append(dict(fk))
                if fk['is_declared_fk']:
                    g[table_name][target]["foreign_keys"].append(dict(fk))
            else:
                g.add_edge(table_name, target, via=fk["from_column"],
                    to_column=fk["to_column"], cardinality="many_to_one",
                    kind=fk['kind'], is_declared_fk=fk['is_declared_fk'],
                    foreign_keys=[dict(fk)] if fk['is_declared_fk'] else [], relationships=[dict(fk)])

    return g


def build_multibase_graph(catalog: dict, relations: list[dict]) -> nx.DiGraph:
    """Build an isolated development graph without activating the catalog.

    Each edge is directed from the referencing entity to the referenced
    entity. The relationship list, not the edge itself, is the unit of JOIN:
    each physical constraint is represented exactly once with all its pairs.
    Reverse navigation is available through graph.predecessors() or a
    graph.to_undirected(as_view=True) traversal; no inverse joins are invented.
    """
    from copy import deepcopy

    graph = nx.DiGraph(status="provisional_development")
    columns = {}
    for table, info in catalog.items():
        if table.count(".") != 2 or table != ".".join(info.get(key, "") for key in ("database", "schema", "name")):
            raise ValueError(f"Invalid qualified identifier: {table}")
        if info.get("table") != table:
            raise ValueError(f"Inconsistent entity identifier: {table}")
        if info.get("recovery_active") is not True:
            continue
        graph.add_node(table, **deepcopy(info))
        columns[table] = {column["name"]: column for column in info["columns"]}

    def validate_pairs(source, target, pairs):
        if not pairs or [pair["ordinal"] for pair in pairs] != list(range(1, len(pairs) + 1)):
            raise ValueError(f"Invalid ordered relationship pairs: {source} -> {target}")
        if any(pair["from_column"] not in columns[source] or
               pair["to_column"] not in columns[target] for pair in pairs):
            raise ValueError(f"Relationship references an unknown column: {source} -> {target}")

    def append_relationship(relation):
        source, target = relation["from_table"], relation["to_table"]
        pairs = relation["column_pairs"]
        validate_pairs(source, target, pairs)
        if not graph.has_edge(source, target):
            graph.add_edge(source, target, relationships=[], foreign_keys=[])
        edge = graph[source][target]
        edge["relationships"].append(deepcopy(relation))
        if relation["is_declared_fk"]:
            edge["foreign_keys"].append(deepcopy(relation))

    for table in graph.nodes:
        info = catalog[table]
        for constraint in info.get("foreign_key_constraints", []):
            source, target = constraint["from_table"], constraint["to_table"]
            if source != table or target not in catalog:
                raise ValueError(f"Invalid physical FK endpoints: {source} -> {target}")
            if target not in graph:
                continue
            pairs = deepcopy(constraint["columns"])
            validate_pairs(source, target, pairs)
            source_cols = {pair["from_column"] for pair in pairs}
            source_pk = set(info.get("primary_key", []))
            unique = bool(source_pk) and source_pk <= source_cols
            optional = any(columns[source][column]["nullable"] for column in source_cols)
            cardinality = "one_to_one" if unique else "many_to_one"
            if optional:
                cardinality += "_optional"
            aliases = {"from": "s", "to": "t"} if source == target else None
            source_ref, target_ref = ("s", "t") if aliases else (source, target)
            relation = {
                **deepcopy(constraint),
                "column_pairs": pairs,
                "kind": "declared_fk",
                "is_declared_fk": True,
                "cardinality": cardinality,
                "cardinality_basis": "Declared FK, source PK and column nullability in technical catalog.",
                "evidence": ["artifacts/multibase/catalog_pending.json: foreign_key_constraints",
                             "artifacts/multibase/catalog_raw.json: SQL Server sys.foreign_keys metadata"],
                "join_condition": " AND ".join(
                    f'{source_ref}.{pair["from_column"]} = {target_ref}.{pair["to_column"]}'
                    for pair in pairs
                ),
                "join_aliases": aliases,
                "collation": None,
                "additional_join_conditions": [],
            }
            append_relationship(relation)

    approved_kinds = {("verified_logical", "verified"), ("inferred", "historically_approved")}
    for relation in relations:
        if relation.get("enabled") is not True:
            continue
        if (relation.get("kind"), relation.get("status")) not in approved_kinds:
            raise ValueError("Enabled relationship has no compatible verified or historical status")
        source, target = relation["from_table"], relation["to_table"]
        if source not in catalog or target not in catalog:
            raise ValueError(f"Invalid logical relationship endpoints: {source} -> {target}")
        if source not in graph or target not in graph:
            continue
        if relation.get("is_declared_fk") is not False:
            raise ValueError("Logical relation must not be marked as a physical FK")
        append_relationship(relation)

    return graph


def node_to_text(table_name: str, node_data: dict) -> str:
    """Concatenates name + description + columns for indexing (plain text)."""
    col_names = ", ".join(c["name"] for c in node_data["columns"])
    col_descs = " ".join(
        c.get("description", "") for c in node_data["columns"] if c.get("description")
    )
    return f"{table_name}. {node_data['description']} Columns: {col_names}. {col_descs}"


def multibase_table_text(table_name, node_data):
    """Index entity-specific descriptions and relevant legacy rules, not global prompts."""
    identifiers = [node_data.get("name", table_name.rsplit(".", 1)[-1])]
    identifiers += [c["name"] for c in node_data["columns"]
                    if c["name"] in {"BIT_eliminado", "FAD_inActiva", "EST_inActivo", "RCS_idPeriodo"}]
    rules = node_data.get("semantic_rules", "")
    lines = rules.splitlines() if isinstance(rules, str) else rules
    relevant = [line for line in lines if any(name.casefold() in line.casefold()
                                               for name in identifiers)]
    parts = [table_name, node_data["description"], *relevant]
    return ". ".join(parts)

def build_embedding_index(graph: nx.DiGraph, model_name: str = "paraphrase-multilingual-MiniLM-L12-v2", *, multibase: bool = False, model=None) -> dict:
    """Precompute the schema embeddings so Explorer can reuse them across runs."""
    from sentence_transformers import SentenceTransformer
    if model is None:
        location = embedding_model_location(model_name)
        if multibase:
            if not Path(location).is_dir():
                raise FileNotFoundError("Multibase requires the existing local embedding model.")
            model = SentenceTransformer(location, local_files_only=True, device="cpu")
        else:
            model = SentenceTransformer(location)

    table_names = list(graph.nodes())
    table_texts = [
        multibase_table_text(t, graph.nodes[t])
        if multibase else node_to_text(t, graph.nodes[t])
        for t in table_names
    ]
    table_embeddings = model.encode(table_texts, normalize_embeddings=True)

    col_texts, col_to_table, col_names = [], [], []
    for t in table_names:
        for col in graph.nodes[t]["columns"]:
            desc = col.get("description", "")
            text = f"{t}.{col['name']}: {desc}" if desc else f"{t}.{col['name']}"
            col_texts.append(text)
            col_to_table.append(t)
            col_names.append(col["name"])
    col_embeddings = model.encode(col_texts, normalize_embeddings=True) if col_texts else None

    example_texts, example_to_table = [], []
    for t in table_names:
        for eq in graph.nodes[t].get("example_questions", []):
            example_texts.append(f"{t}: {eq}" if multibase else eq)
            example_to_table.append(t)
    example_embeddings = model.encode(example_texts, normalize_embeddings=True) if example_texts else None

    index = {
        "table_names": table_names,
        "table_embeddings": table_embeddings,
        "col_texts": col_texts,
        "col_to_table": col_to_table,
        "col_embeddings": col_embeddings,
        "example_texts": example_texts,
        "example_to_table": example_to_table,
        "example_embeddings": example_embeddings,
    }
    if multibase:
        import numpy as np
        index.update(
            table_texts=table_texts,
            table_databases=[graph.nodes[t]["database"] for t in table_names],
            col_databases=[graph.nodes[t]["database"] for t in col_to_table],
            example_databases=[graph.nodes[t]["database"] for t in example_to_table],
            col_names=col_names,
        )
        for key, count in (("table_embeddings", len(table_names)),
                           ("col_embeddings", len(col_texts)),
                           ("example_embeddings", len(example_texts))):
            vectors = index[key]
            if vectors is None or vectors.shape != (count, 384):
                raise ValueError(f"Invalid embeddings shape: {key}")
            if not np.isfinite(vectors).all() or not np.allclose(
                    np.linalg.norm(vectors, axis=1), 1, atol=1e-5):
                raise ValueError(f"Invalid normalized embeddings: {key}")
    return index
