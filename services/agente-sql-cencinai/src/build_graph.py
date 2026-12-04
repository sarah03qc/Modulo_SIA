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


def node_to_text(table_name: str, node_data: dict) -> str:
    """Concatenates name + description + columns for indexing (plain text)."""
    col_names = ", ".join(c["name"] for c in node_data["columns"])
    col_descs = " ".join(
        c.get("description", "") for c in node_data["columns"] if c.get("description")
    )
    return f"{table_name}. {node_data['description']} Columns: {col_names}. {col_descs}"


def build_embedding_index(graph: nx.DiGraph, model_name: str = "paraphrase-multilingual-MiniLM-L12-v2") -> dict:
    """Precompute the schema embeddings so Explorer can reuse them across runs."""
    from sentence_transformers import SentenceTransformer
    model = SentenceTransformer(embedding_model_location(model_name))

    table_names = list(graph.nodes())
    table_texts = [node_to_text(t, graph.nodes[t]) for t in table_names]
    table_embeddings = model.encode(table_texts, normalize_embeddings=True)

    col_texts, col_to_table = [], []
    for t in table_names:
        for col in graph.nodes[t]["columns"]:
            desc = col.get("description", "")
            text = f"{t}.{col['name']}: {desc}" if desc else f"{t}.{col['name']}"
            col_texts.append(text)
            col_to_table.append(t)
    col_embeddings = model.encode(col_texts, normalize_embeddings=True) if col_texts else None

    example_texts, example_to_table = [], []
    for t in table_names:
        for eq in graph.nodes[t].get("example_questions", []):
            example_texts.append(eq)
            example_to_table.append(t)
    example_embeddings = model.encode(example_texts, normalize_embeddings=True) if example_texts else None

    return {
        "table_names": table_names,
        "table_embeddings": table_embeddings,
        "col_texts": col_texts,
        "col_to_table": col_to_table,
        "col_embeddings": col_embeddings,
        "example_texts": example_texts,
        "example_to_table": example_to_table,
        "example_embeddings": example_embeddings,
    }
