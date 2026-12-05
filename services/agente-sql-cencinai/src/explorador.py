"""
Stage 4 (indexed) + Stage 5 (Explorer).

Combines three similarity signals per table by taking the maximum of each:
  1. Full-table embedding (table name + description + columns)
  2. Individual-column embedding (useful for field-specific questions)
  3. Example-question embedding (question-to-question often works better than
     question-to-description)

Variable top-k: instead of always returning exactly `top_k` tables,
we cut by absolute and relative thresholds relative to the best score to avoid
forcing filler tables when the question only needs 1-2.

Filtered graph expansion: a neighbor is added only when its own similarity score
exceeds `neighbor_min_score`, not unconditionally.
"""
import json
import os
import pickle
import hashlib
from collections import Counter
from pathlib import Path

import networkx as nx

from src.build_graph import node_to_text, embedding_model_location, multibase_table_text
from src.project_paths import resolve_artifact_path, resolve_graph_path, resolve_multibase_artifact_path


MULTIBASE_MODEL = "paraphrase-multilingual-MiniLM-L12-v2"
MULTIBASE_DIMENSION = 384
# Paso 4.4: BM25 is the primary multibase candidate generator; the original vector
# combination stays available as a configurable alternative.
RETRIEVAL_STRATEGIES = ("lexical", "vector")


class Explorer:
    # Historical default: methods of the original explorer read self.multibase, which only
    # __init__ set since Paso 4; instances built without __init__ (as in historical tests)
    # failed with AttributeError. Every normally constructed instance overrides it.
    multibase = False

    def __init__(self, graph: nx.DiGraph | None = None, model_name: str = MULTIBASE_MODEL,
                 *, multibase: bool = False, model=None, retrieval_strategy: str | None = None):
        self.multibase = multibase
        if multibase:
            if graph is not None:
                raise ValueError("Multibase mode requires the manifest-verified graph, not an injected graph")
            strategy = retrieval_strategy or os.getenv("EXPLORER_RETRIEVAL_STRATEGY", "lexical")
            if strategy not in RETRIEVAL_STRATEGIES:
                raise ValueError(f"Unknown multibase retrieval strategy: {strategy}")
            self.retrieval_strategy = strategy
            self._load_multibase(model_name, model)
            # Lexical indices are built once, from the verified graph, at initialization.
            from src.services.lexical_retrieval import LexicalIndex
            self.lexical_index = LexicalIndex(self.graph)
            return
        if graph is None:
            raise ValueError("The historical Explorer requires a graph")
        self.graph = graph
        if model is None:
            from sentence_transformers import SentenceTransformer
            model = SentenceTransformer(embedding_model_location(model_name))
        self.model = model
        self.table_names = list(graph.nodes())

        graph_path = resolve_graph_path()
        cache_path = resolve_artifact_path("embeddings.pkl")
        cache_is_fresh = cache_path.exists() and graph_path.exists() and cache_path.stat().st_mtime >= graph_path.stat().st_mtime

        if cache_is_fresh:
            try:
                with open(cache_path, "rb") as f:
                    payload = pickle.load(f)
                self.table_names = payload.get("table_names", self.table_names)
                self.table_embeddings = payload.get("table_embeddings")
                self.col_embeddings = payload.get("col_embeddings")
                self.col_to_table = payload.get("col_to_table", [])
                self.example_embeddings = payload.get("example_embeddings")
                self.example_to_table = payload.get("example_to_table", [])
                self.col_texts = payload.get("col_texts", [])
                self.example_texts = payload.get("example_texts", [])
                if self.table_embeddings is not None:
                    return
            except Exception:
                pass

        # Signal 1: full table
        table_texts = [node_to_text(t, graph.nodes[t]) for t in self.table_names]
        self.table_embeddings = self.model.encode(table_texts, normalize_embeddings=True)

        # Signal 2: per-column
        self.col_texts, self.col_to_table = [], []
        for t in self.table_names:
            for col in graph.nodes[t]["columns"]:
                desc = col.get("description", "")
                text = f"{t}.{col['name']}: {desc}" if desc else f"{t}.{col['name']}"
                self.col_texts.append(text)
                self.col_to_table.append(t)
        self.col_embeddings = (
            self.model.encode(self.col_texts, normalize_embeddings=True)
            if self.col_texts else None
        )

        # Signal 3: example questions
        self.example_texts, self.example_to_table = [], []
        for t in self.table_names:
            for eq in graph.nodes[t].get("example_questions", []):
                self.example_texts.append(eq)
                self.example_to_table.append(t)
        self.example_embeddings = (
            self.model.encode(self.example_texts, normalize_embeddings=True)
            if self.example_texts else None
        )

        payload = {
            "table_names": self.table_names,
            "table_embeddings": self.table_embeddings,
            "col_texts": self.col_texts,
            "col_to_table": self.col_to_table,
            "col_embeddings": self.col_embeddings,
            "example_texts": self.example_texts,
            "example_to_table": self.example_to_table,
            "example_embeddings": self.example_embeddings,
        }
        try:
            with open(cache_path, "wb") as f:
                pickle.dump(payload, f)
        except Exception:
            pass

    def _load_multibase(self, model_name: str, model) -> None:
        """Load local provisional artifacts with no legacy fallback or regeneration.

        These pickles are trusted local build outputs. Manifest hashes verify
        consistency/integrity, not authenticity against a hostile local writer.
        """
        manifest_path = resolve_multibase_artifact_path("development_manifest.json")
        manifest = json.loads(manifest_path.read_bytes())
        if (manifest.get("status") != "provisional_development"
                or manifest.get("institutional_approval") is not False):
            raise ValueError("Invalid provisional multibase manifest")
        if (manifest.get("model") != MULTIBASE_MODEL or model_name != MULTIBASE_MODEL
                or manifest.get("dimension") != MULTIBASE_DIMENSION):
            raise ValueError("Multibase embedding model/dimension mismatch")
        payloads = {}
        for category, names in (
                ("inputs", ("catalog_pending.json", "semantic_relationships.json")),
                ("artifacts", ("graph.pkl", "graph.json", "embedding_index.pkl"))):
            hashes = manifest.get(category, {})
            if not isinstance(hashes, dict) or set(hashes) != set(names):
                raise ValueError(f"Invalid multibase manifest hash set: {category}")
            for name in names:
                data = resolve_multibase_artifact_path(name).read_bytes()
                if hashlib.sha256(data).hexdigest() != hashes[name]:
                    raise ValueError(f"Multibase artifact SHA-256 mismatch: {name}")
                payloads[name] = data

        # Deserialize only the exact bytes verified above, never reopening
        # files after validation (which could race with a concurrent build).
        graph = pickle.loads(payloads["graph.pkl"])
        index = pickle.loads(payloads["embedding_index.pkl"])
        catalog = json.loads(payloads["catalog_pending.json"])
        relations = json.loads(payloads["semantic_relationships.json"])
        self._validate_multibase_payloads(graph, index, catalog, relations,
                                          json.loads(payloads["graph.json"]), manifest)
        self.graph = graph
        self.manifest = manifest
        self.embedding_index = index
        for key in ("table_names", "table_embeddings", "col_texts",
                    "col_to_table", "col_embeddings", "example_texts",
                    "example_to_table", "example_embeddings"):
            setattr(self, key, index[key])
        if model is None:
            location = Path(embedding_model_location(model_name))
            if not location.is_dir():
                raise FileNotFoundError("Multibase requires the existing local embedding model")
            os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
            from sentence_transformers import SentenceTransformer
            model = SentenceTransformer(str(location), local_files_only=True, device="cpu")
        if hasattr(model, "get_sentence_embedding_dimension"):
            if model.get_sentence_embedding_dimension() != MULTIBASE_DIMENSION:
                raise ValueError("Local embedding model dimension mismatch")
        self.model = model

    @staticmethod
    def _validate_multibase_payloads(graph, index, catalog, relations, graph_json, manifest):
        """Check source identity, exact graph structure and index alignment."""
        import numpy as np
        if (type(graph) is not nx.DiGraph or not isinstance(index, dict)
                or graph.graph.get("status") != "provisional_development"):
            raise ValueError("Invalid provisional multibase graph/index")
        # Compare the deserialized graph to the independently stored JSON
        # and the eligible source records, not just the manifest's counts.
        if nx.node_link_data(graph) != graph_json:
            raise ValueError("Multibase graph JSON/pickle mismatch")
        eligible = {name: info for name, info in catalog.items()
                    if info.get("recovery_active") is True}
        if set(graph) != set(eligible):
            raise ValueError("Multibase graph eligible source identity mismatch")
        for name, info in eligible.items():
            if (name.count(".") != 2 or name != ".".join(info.get(key, "")
                    for key in ("database", "schema", "name"))
                    or info.get("table") != name
                    or info.get("status") != "pending_review"
                    or dict(graph.nodes[name]) != info):
                raise ValueError(f"Multibase graph node metadata mismatch: {name}")
        # All physical constraints and enabled, verified semantic links must
        # remain intact; no new or disabled relation may appear in the graph.
        expected_physical = {}
        for source, info in eligible.items():
            for fk in info.get("foreign_key_constraints", []):
                target = fk["to_table"]
                if target in eligible:
                    expected_physical[(source, target, fk["constraint_name"])] = fk
        approved = {("verified_logical", "verified"), ("inferred", "historically_approved")}
        expected_logical = []
        for relation in relations:
            if relation.get("enabled") is not True:
                continue
            if ((relation.get("kind"), relation.get("status")) not in approved
                    or relation.get("is_declared_fk") is not False
                    or relation.get("from_table") not in catalog
                    or relation.get("to_table") not in catalog):
                raise ValueError("Multibase source contains an invalid enabled logical relationship")
            if relation["from_table"] in eligible and relation["to_table"] in eligible:
                expected_logical.append(relation)
        kinds = Counter()
        for source, target, edge in graph.edges(data=True):
            if not edge.get("relationships"):
                raise ValueError("Multibase graph edge without relationships")
            for relation in edge["relationships"]:
                kind = relation["kind"]
                kinds[kind] += 1
                if (relation["from_table"], relation["to_table"]) != (source, target):
                    raise ValueError("Multibase relationship direction mismatch")
                if kind == "declared_fk":
                    key = (source, target, relation["constraint_name"])
                    expected = expected_physical.pop(key, None)
                    if (expected is None or any(relation.get(k) != v for k, v in expected.items())
                            or relation.get("column_pairs") != expected["columns"]
                            or relation.get("is_declared_fk") is not True):
                        raise ValueError("Multibase physical relationship source mismatch")
                    # Physical JOIN conditions must contain EVERY pair, in
                    # the exact order and aliases used by the builder.
                    source_ref, target_ref = ("s", "t") if source == target else (source, target)
                    condition = " AND ".join(
                        f'{source_ref}.{pair["from_column"]} = {target_ref}.{pair["to_column"]}'
                        for pair in expected["columns"])
                    if (relation.get("join_condition") != condition
                            or relation.get("join_aliases") !=
                               ({"from": "s", "to": "t"} if source == target else None)
                            or relation.get("collation") is not None
                            or relation.get("additional_join_conditions") != []):
                        raise ValueError("Multibase physical JOIN metadata mismatch")
                elif relation in expected_logical:
                    expected_logical.remove(relation)
                else:
                    raise ValueError("Multibase logical relationship source mismatch")
            if edge.get("foreign_keys") != [r for r in edge["relationships"]
                                            if r["kind"] == "declared_fk"]:
                raise ValueError("Multibase physical relationship index mismatch")
        if expected_physical or expected_logical:
            raise ValueError("Multibase graph is missing source relationships")

        tables = list(graph)
        column_entities, column_names, column_texts = [], [], []
        example_entities, example_texts = [], []
        for table in tables:
            for col in graph.nodes[table]["columns"]:
                column_entities.append(table)
                column_names.append(col["name"])
                desc = col.get("description", "")
                name = f'{table}.{col["name"]}'
                column_texts.append(f"{name}: {desc}" if desc else name)
            for question in graph.nodes[table].get("example_questions", []):
                example_entities.append(table)
                example_texts.append(f"{table}: {question}")
        expected = {
            "table_names": tables,
            "table_texts": [multibase_table_text(t, graph.nodes[t]) for t in tables],
            "col_to_table": column_entities,
            "col_names": column_names,
            "col_texts": column_texts,
            "example_to_table": example_entities,
            "example_texts": example_texts,
        }
        for key, entities in (("table_databases", tables), ("col_databases", column_entities),
                              ("example_databases", example_entities)):
            expected[key] = [graph.nodes[t]["database"] for t in entities]
        for key, values in expected.items():
            if not isinstance(index.get(key), list) or index[key] != values:
                raise ValueError(f"Multibase index alignment mismatch: {key}")
        for key, count in (("table_embeddings", len(tables)),
                           ("col_embeddings", len(column_entities)),
                           ("example_embeddings", len(example_entities))):
            vectors = index.get(key)
            if (not isinstance(vectors, np.ndarray)
                    or vectors.shape != (count, MULTIBASE_DIMENSION)
                    or not np.issubdtype(vectors.dtype, np.floating)
                    or not np.isfinite(vectors).all()
                    or not np.allclose(np.linalg.norm(vectors, axis=1), 1, atol=1e-5)):
                raise ValueError(f"Invalid multibase embeddings: {key}")
        counts = {
            "nodes": len(tables),
            "nodes_by_database": dict(Counter(expected["table_databases"])),
            "edges": graph.number_of_edges(),
            "relationships": sum(kinds.values()),
            "relationships_by_kind": dict(kinds),
            "indexed_tables": len(tables),
            "indexed_columns": len(column_entities),
            "indexed_examples": len(example_entities),
        }
        if manifest.get("counts") != counts:
            raise ValueError("Multibase manifest count mismatch")

    def retrieval_scores(self, question: str) -> dict:
        """Multibase candidate scores under the configured strategy.

        lexical: BM25 table scores; BM25 column scores are cached for column projection
        and evidence. vector: the original max-of-three-signals combination.
        """
        if not self.multibase or self.retrieval_strategy == "vector":
            return self._combined_scores(question)
        self._last_column_query = question
        self._last_column_scores = self.lexical_index.column_scores(question)
        return self.lexical_index.table_scores(question)

    def _combined_scores(self, question: str) -> dict:
        q_emb = self.model.encode([question], normalize_embeddings=True)
        if self.multibase:
            import numpy as np
            q_emb = np.asarray(q_emb)
            if (q_emb.shape != (1, MULTIBASE_DIMENSION)
                    or not np.isfinite(q_emb).all()
                    or not np.allclose(np.linalg.norm(q_emb, axis=1), 1, atol=1e-5)):
                raise ValueError("Invalid multibase query embedding")

        table_sims = (self.table_embeddings @ q_emb.T).flatten()
        scores = {t: table_sims[i] for i, t in enumerate(self.table_names)}

        if self.col_embeddings is not None:
            col_sims = (self.col_embeddings @ q_emb.T).flatten()
            if getattr(self, "multibase", False):
                self._last_column_query = question
                self._last_column_scores = { (t, name): float(score) for t, name, score in zip(self.col_to_table, self.embedding_index["col_names"], col_sims) }
            for table, s in zip(self.col_to_table, col_sims):
                scores[table] = max(scores[table], s)

        if self.example_embeddings is not None:
            ex_sims = (self.example_embeddings @ q_emb.T).flatten()
            for table, s in zip(self.example_to_table, ex_sims):
                scores[table] = max(scores[table], s)

        return scores

    def _load_best_retrieval_params(self) -> dict:
        # Historical tuning does not automatically transfer to multibase.
        if self.multibase:
            return {}
        path = resolve_artifact_path("best_retrieval_params.json")
        if not path.exists():
            return {}
        try:
            with open(path, "r", encoding="utf-8") as f:
                payload = json.load(f)
            return payload if isinstance(payload, dict) else {}
        except Exception:
            return {}

    def _apply_thresholds(
        self,
        scores: dict,
        top_k=None,
        min_score=None,
        relative_gap=None,
        expand_hops=None,
        neighbor_relative_gap=None,
        neighbor_floor_ceiling=None,
    ) -> tuple[list, set]:
        params = self._load_best_retrieval_params()
        top_k = top_k if top_k is not None else params.get("top_k", 5)
        min_score = min_score if min_score is not None else params.get("min_score", 0.55)
        relative_gap = relative_gap if relative_gap is not None else params.get("relative_gap", 0.85)
        expand_hops = expand_hops if expand_hops is not None else params.get("expand_hops", 1)
        neighbor_relative_gap = neighbor_relative_gap if neighbor_relative_gap is not None else params.get("neighbor_relative_gap", 0.7)
        neighbor_floor_ceiling = neighbor_floor_ceiling if neighbor_floor_ceiling is not None else params.get("neighbor_floor_ceiling", 0.5)

        ranked = sorted(scores.items(), key=lambda x: -x[1])
        if not ranked or ranked[0][1] < min_score:
            top_tables = [ranked[0][0]] if ranked else []
        else:
            best_score = ranked[0][1]
            top_tables = [
                t for t, s in ranked[:top_k]
                if s >= min_score and s >= best_score * relative_gap
            ]

        best_score = ranked[0][1] if ranked else 0
        neighbor_floor = min(best_score * neighbor_relative_gap, neighbor_floor_ceiling)

        expanded = set(top_tables)
        for table in top_tables:
            for _ in range(expand_hops):
                for neighbor in list(self.graph.successors(table)) + list(self.graph.predecessors(table)):
                    if scores.get(neighbor, 0) >= neighbor_floor:
                        expanded.add(neighbor)
        return top_tables, expanded

    def retrieve(
        self,
        question: str,
        top_k: int | None = None,
        min_score: float | None = None,
        relative_gap: float | None = None,
        expand_hops: int | None = None,
        neighbor_relative_gap: float | None = None,
        neighbor_floor_ceiling: float | None = None,
    ) -> dict:
        scores = self._combined_scores(question)
        ranked = sorted(scores.items(), key=lambda x: -x[1])
        top_tables, expanded = self._apply_thresholds(
            scores,
            top_k=top_k,
            min_score=min_score,
            relative_gap=relative_gap,
            expand_hops=expand_hops,
            neighbor_relative_gap=neighbor_relative_gap,
            neighbor_floor_ceiling=neighbor_floor_ceiling,
        )

        context_package = {
            "question": question,
            "retrieved_by_similarity": top_tables,
            "expanded_with_graph": sorted(expanded),
            "scores": {t: round(float(s), 3) for t, s in ranked},
            "tables": {},
        }
        for t in expanded:
            data = self.graph.nodes[t]
            context_package["tables"][t] = {
                "description": data["description"],
                "columns": [c["name"] for c in data["columns"]],
                "foreign_keys": data.get('foreign_keys', []),
                "inferred_relationships": data.get('inferred_relationships', []),
            }
        return context_package


Explorador = Explorer
