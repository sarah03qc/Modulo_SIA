"""Build provisional local graph and indices; never activate historical artifacts."""
import hashlib
import json
import os
import pickle
from collections import Counter
from pathlib import Path

# Fail closed against model downloads and external telemetry.
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"
os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
from src.build_graph import build_multibase_graph, build_embedding_index, embedding_model_location
from src.project_paths import resolve_multibase_artifact_path as artifact
import networkx as nx

MODEL = "paraphrase-multilingual-MiniLM-L12-v2"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def build():

    names = ("catalog_pending.json", "semantic_relationships.json")
    inputs = {name: artifact(name).read_bytes() for name in names}
    catalog, relationships = (json.loads(inputs[name]) for name in names)
    graph = build_multibase_graph(catalog, relationships)
    print(f"Graph: {len(graph)} nodes, {graph.number_of_edges()} edges", flush=True)
    print("Loading local SentenceTransformer...", flush=True)
    import numpy as np
    import torch
    from sentence_transformers import SentenceTransformer
    location = Path(embedding_model_location(MODEL))
    if not location.is_dir():
        raise FileNotFoundError("Local model missing; downloads not allowed.")
    torch.set_num_threads(min(4, os.cpu_count() or 1))
    model = SentenceTransformer(str(location), local_files_only=True, device="cpu")
    print("Encoding tables, columns, examples...", flush=True)
    index = build_embedding_index(graph, MODEL, multibase=True, model=model)
    queries = ["casos activos y prioridad vigente", "familias y personas por período",
               "evaluaciones nutricionales de menores", "asistencia efectiva en atenciones grupales"]
    query_vectors = model.encode(queries, normalize_embeddings=True)
    searches = {}
    for query, vector in zip(queries, query_vectors):
        hits = {}
        for kind, vectors, targets in (
            ("tables", index["table_embeddings"], index["table_names"]),
            ("columns", index["col_embeddings"], index["col_to_table"]),
            ("examples", index["example_embeddings"], index["example_to_table"]),
        ):
            scores = vectors @ vector
            hits[kind] = [{"entity": targets[i], "score": float(scores[i])}
                          for i in np.argsort(-scores)[:3]]
        searches[query] = hits
    payloads = {
        "graph.pkl": pickle.dumps(graph),
        "graph.json": json.dumps(nx.node_link_data(graph), ensure_ascii=False, indent=2).encode("utf-8"),
        "embedding_index.pkl": pickle.dumps(index),
    }
    kinds = Counter(r["kind"] for _, _, edge in graph.edges(data=True) for r in edge["relationships"])
    manifest = {
        "status": "provisional_development",
        "institutional_approval": False,
        "inputs": {name: sha(data) for name, data in inputs.items()},
        "artifacts": {name: sha(data) for name, data in payloads.items()},
        "model": MODEL, "dimension": 384,
        "counts": {
            "nodes": graph.number_of_nodes(),
            "nodes_by_database": dict(Counter(data["database"] for _, data in graph.nodes(data=True))),
            "edges": graph.number_of_edges(),
            "relationships": sum(kinds.values()),
            "relationships_by_kind": dict(kinds),
            "indexed_tables": len(index["table_names"]),
            "indexed_columns": len(index["col_texts"]),
            "indexed_examples": len(index["example_texts"]),
        },
        "local_similarity_checks": searches,
    }
    if any(artifact(name).read_bytes() != data for name, data in inputs.items()):
        raise RuntimeError("Source input modified during build")
    # Stage all files first; publish manifest last as integrity marker.
    payloads["development_manifest.json"] = json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8")
    for name, data in payloads.items():
        artifact(name + ".tmp").write_bytes(data)
    for name in payloads:
        artifact(name + ".tmp").replace(artifact(name))
    print(json.dumps(manifest, ensure_ascii=True, indent=2))
    return manifest


if __name__ == "__main__":
    build()
