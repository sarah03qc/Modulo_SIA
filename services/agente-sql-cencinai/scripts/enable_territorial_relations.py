"""Paso 7.2.1 - enable the four approved territorial relations (versioned; idempotent).

  SIA_CENCINAI.dbo.caso_ai.oficina_local_id        -> SIDINACC_LOCAL.dbo.CAF_CAT_OFICINA_LOCAL.CAT_idOficinaLocal
  SIA_CENCINAI.dbo.caso_ai.region_id               -> SIDINACC_LOCAL.dbo.CAF_CAT_REGION.CAT_idRegion
  SIA_CENCINAI.dbo.ref_referencia.oficina_local_id -> SIDINACC_LOCAL.dbo.CAF_CAT_OFICINA_LOCAL.CAT_idOficinaLocal
  SIA_CENCINAI.dbo.ref_referencia.region_id        -> SIDINACC_LOCAL.dbo.CAF_CAT_REGION.CAT_idRegion

Meaning: territorial scope registered when the referral was made (copied into the case), not
necessarily the current location (that one is establishment -> local office -> region).
No other relation is enabled. Evidence: docs/PASO-7.2-REFINAMIENTO-FUNCIONAL.md section 2.

Commands:
  apply       archive the current inputs and artifacts in artifacts/multibase/history/pre-7.2.1/,
              update semantic_relationships.json and rebuild graph.pkl/graph.json and the
              manifest. catalog_pending.json (extracted descriptions) is not modified: the
              explorer's embedding index is aligned with those texts and cannot be re-encoded
              without the local model. The four column descriptions are corrected in the
              versioned semantic layer (knowledge/semantic_overlay.json 7.2.1-1), its purpose.
  embeddings  re-index with the local embedding model (scripts.build_multibase), if available.
Usage: python -m scripts.enable_territorial_relations apply
"""
import argparse
import hashlib
import json
import pickle
import shutil
import sys
from collections import Counter
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.project_paths import resolve_multibase_artifact_path as artifact

HISTORY = "pre-7.2.1"
FILES = ("catalog_pending.json", "semantic_relationships.json", "graph.pkl", "graph.json", "embedding_index.pkl",
         "development_manifest.json")
from src.territorial_relations import APPROVED, VERSION, relation  # noqa: E402


def sha(data):
    return hashlib.sha256(data).hexdigest()


def _key(r):
    return (r["from_table"], r["to_table"], tuple((p["from_column"], p["to_column"]) for p in r["column_pairs"]))


def archive():
    folder = artifact("development_manifest.json").parent / "history" / HISTORY
    if folder.exists():
        index = json.loads((folder / "index.json").read_text(encoding="utf-8"))
        for name, digest in index["files"].items():
            if sha((folder / name).read_bytes()) != digest:
                raise SystemExit(f"Archived {name} does not match its recorded hash.")
        return folder
    folder.mkdir(parents=True)
    files = {}
    for name in FILES:
        shutil.copy2(artifact(name), folder / name)
        files[name] = sha((folder / name).read_bytes())
    (folder / "index.json").write_text(json.dumps({"archived_before": VERSION, "files": files}, indent=1), encoding="utf-8")
    return folder


def update_inputs():
    relationships = json.loads(artifact("semantic_relationships.json").read_text(encoding="utf-8"))
    wanted = [relation(t, c) for t, c in APPROVED]
    by_key = {_key(r): r for r in wanted}
    removed = [r for r in relationships if _key(r) in by_key and r["kind"] != "verified_logical"]
    present = {_key(r) for r in relationships}
    relationships = [by_key.get(_key(r), r) for r in relationships] + [r for k, r in by_key.items() if k not in present]
    catalog = json.loads(artifact("catalog_pending.json").read_text(encoding="utf-8"))
    return catalog, relationships, removed


def write(name, data):
    artifact(name + ".tmp").write_bytes(data)
    artifact(name + ".tmp").replace(artifact(name))


def apply():
    from src.build_graph import build_multibase_graph
    import networkx as nx
    folder = archive()
    catalog, relationships, removed = update_inputs()
    inputs = {"catalog_pending.json": artifact("catalog_pending.json").read_bytes(),          # unchanged
              "semantic_relationships.json": json.dumps(relationships, ensure_ascii=False, indent=2).encode("utf-8")}
    graph = build_multibase_graph(catalog, relationships)
    payloads = {"graph.pkl": pickle.dumps(graph),
                "graph.json": json.dumps(nx.node_link_data(graph), ensure_ascii=False, indent=2).encode("utf-8")}
    manifest = json.loads(artifact("development_manifest.json").read_text(encoding="utf-8"))
    kinds = Counter(r["kind"] for _, _, edge in graph.edges(data=True) for r in edge["relationships"])
    manifest["inputs"] = {name: sha(data) for name, data in inputs.items()}
    manifest["artifacts"].update({name: sha(data) for name, data in payloads.items()})
    manifest["counts"].update(edges=graph.number_of_edges(), relationships=sum(kinds.values()),
                              relationships_by_kind=dict(kinds))
    manifest["relationship_version"] = VERSION
    manifest["history"] = {"pre-7.2.1": f"artifacts/multibase/history/{HISTORY}/index.json"}
    manifest["embedding_index_note"] = ("Sin cambios: indexa tablas, columnas y ejemplos de catalog_pending.json, que no "
                                        "cambia en el Paso 7.2.1; las relaciones no forman parte del índice.")
    for name, data in {"semantic_relationships.json": inputs["semantic_relationships.json"], **payloads}.items():
        write(name, data)
    write("development_manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8"))
    print(json.dumps({"archived": str(folder), "replaced_candidates": len(removed), "counts": manifest["counts"]["relationships_by_kind"],
                      "edges": manifest["counts"]["edges"]}, ensure_ascii=False))
    return manifest


def embeddings():
    from scripts.build_multibase import MODEL, build
    from src.build_graph import embedding_model_location
    try:
        import sentence_transformers  # noqa: F401
        available = Path(embedding_model_location(MODEL)).is_dir()
    except Exception:
        available = False
    if not available:
        print("Modelo local de embeddings no disponible: el índice se mantiene (ver embedding_index_note).")
        return 0
    previous = json.loads(artifact("development_manifest.json").read_text(encoding="utf-8"))
    manifest = build()
    manifest.update(relationship_version=previous.get("relationship_version"), history=previous.get("history"),
                    embedding_index_note="Regenerado con el modelo local tras el Paso 7.2.1.")
    write("development_manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8"))
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=("apply", "embeddings"))
    args = parser.parse_args(argv)
    if args.command == "apply":
        apply()
        return 0
    return embeddings()


if __name__ == "__main__":
    raise SystemExit(main())
