"""Business logic shared by the Explorer agent adapters."""
import json
import hashlib
import re
import unicodedata
from copy import deepcopy
from itertools import islice

import networkx as nx


_PROVIDER_MAX_COLUMNS = 3


def _brief(value, limit):
    """Clip prose only, never identifiers or join conditions."""
    if not isinstance(value, str) or len(value) <= limit:
        return value
    return value[:limit - 1].rstrip() + "…"


def _words(value):
    # General lexical fallback for Spanish/English identifiers and prose:
    # split snake/camel case, normalize accents and common plural forms.
    value = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", str(value or ""))
    value = unicodedata.normalize("NFKD", value.casefold())
    value = "".join(c for c in value if not unicodedata.combining(c))
    stop = {"de", "del", "la", "las", "el", "los", "un", "una", "por", "para",
            "con", "y", "en", "al", "que", "cual", "cuantos", "cuantas", "the",
            "of", "and", "for", "with", "in", "to", "a"}
    tokens = re.findall(r"[a-z0-9]+", value)
    result = set()
    for token in tokens:
        if token in stop or len(token) < 2:
            continue
        result.add(token)
        if len(token) > 5 and token.endswith("es"):
            result.add(token[:-2])
        if len(token) > 3 and token.endswith("s"):
            result.add(token[:-1])
    return result


def _provider_description(description, query, limit=300):
    """Prefer a table's defining sentence and query-relevant whole sentences."""
    if not isinstance(description, str) or len(description) <= limit:
        return description
    parts = re.split(r"(?<=[.!?])\s+", description)
    if len(parts) < 2 or len(parts[0]) >= limit:
        return _brief(description, limit)
    terms = _words(query)
    selected = {0}
    remaining = sorted(range(1, len(parts)),
                       key=lambda i: (-len(terms & _words(parts[i])), i))
    for i in remaining:
        if len(" ".join(parts[n] for n in sorted(selected | {i}))) <= limit - 2:
            selected.add(i)
    text = " ".join(parts[i] for i in sorted(selected))
    return text + " …" if len(selected) < len(parts) else text


def _provider_columns(explorer, table, cols, query):
    terms = _words(query)
    # Reuse similarities from the table retrieval when available. Never
    # encode again merely to project metadata for a provider request.
    cached = getattr(explorer, "_last_column_scores", {})
    if getattr(explorer, "_last_column_query", None) != query:
        cached = {}

    def rank(col):
        name = col["name"]
        lexical = len(terms & _words(name)) * 3 + len(terms & _words(col.get("description")))
        return (-lexical, -cached.get((table, name), 0.0), not col.get("is_pk", False), name.casefold())

    selected = sorted(cols, key=rank)[:_PROVIDER_MAX_COLUMNS]
    return [{**{key: col.get(key) for key in ("name", "type")},
             "description": _brief(col.get("description", ""), 80)}
            for col in selected]


def _stable_id(prefix, value):
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return prefix + hashlib.sha256(payload.encode("utf-8")).hexdigest()[:20]


def _relation_id(relation):
    # Identity is independent of traversal direction and evidence prose.
    identity = {key: relation.get(key) for key in
                ("from_table", "to_table", "kind", "constraint_name", "column_pairs")}
    return _stable_id("rel_", identity)


def _provider_relationship(relation):
    result = {"relationship_id": _relation_id(relation)}
    for key in ("from_table", "to_table", "kind", "status", "is_declared_fk",
                "constraint_name", "column_pairs", "cardinality", "join_condition",
                "join_aliases", "collation", "additional_join_conditions"):
        if key in relation:
            result[key] = deepcopy(relation[key])
    # Provenance is conveyed via kind/status and one source reference, not
    # repeated verbose evidence or duplicate representations of the FK pairs.
    evidence = relation.get("evidence", [])
    if evidence:
        result["evidence"] = [_brief(evidence[0], 100)]
    if relation.get("note"):
        result["note"] = _brief(relation["note"], 120)
    return result


def compact_tool_result(explorer, name, result, query=""):
    """Project provider-only metadata without mutating canonical tool results.

    Omitted search column descriptions are not absent columns. The full
    canonical schema, relationship alternatives and discovered paths remain
    available in the local trace and deterministic finalization gate.
    """
    if not getattr(explorer, "multibase", False):
        return deepcopy(result)
    if isinstance(result, dict) and "error" in result:
        return deepcopy(result)
    if name == "search_tables" and isinstance(result, list):
        from src.semantic_policy import RULES
        projected = []
        seen_rules = {}
        for hit in result:
            table = hit["table"]
            columns = hit.get("columns", [])
            node = explorer.graph.nodes[table]
            item = {key: hit[key] for key in ("table", "database", "score")}
            item.update(description=_provider_description(hit.get("description", ""), query),
                        columns=_provider_columns(explorer, table, columns, query),
                        primary_key=deepcopy(node.get("primary_key", [])),
                        omitted_columns=max(0, len(columns) - _PROVIDER_MAX_COLUMNS))
            full_description = hit.get("description", "")
            if re.search(r"\b(?:provisional|NEEDS_VALIDATION)\b", full_description, re.I):
                item["review_flag"] = "Provisional/NEEDS_VALIDATION; see full local metadata"
            rules = hit.get("semantic_rules")
            if rules and rules.strip() == RULES.strip():
                # The system prompt already contains the complete historical
                # domain policy. Do not repeat it on every table/hit/round.
                item["semantic_rules_ref"] = "SIDINACC_LOCAL system policy"
            elif rules:
                rule_id = _stable_id("rules_", rules)
                if rule_id not in seen_rules:
                    item["semantic_rules"] = _brief(rules, 460)
                    item["semantic_rules_id"] = rule_id
                    seen_rules[rule_id] = table
                else:
                    item["semantic_rules_ref"] = rule_id
            if hit.get("review_notes"):
                item["review_notes"] = [_brief(note, 120) for note in hit["review_notes"][:2]]
            projected.append(item)
        return projected
    if name == "table_neighbors" and isinstance(result, dict):
        return {"neighbors": deepcopy(result.get("neighbors", [])),
                "relationships": [_provider_relationship(r) for r in result.get("relationships", [])],
                "truncated": result.get("truncated", False),
                "warnings": [_brief(note, 160) for note in result.get("warnings", [])[:2]]}
    if name == "find_join_path" and isinstance(result, dict):
        paths, relationships = [], {}
        for path in result.get("paths", []):
            segments = []
            for segment in path["segments"]:
                ids = []
                for relation in segment["relationships"]:
                    compact = _provider_relationship(relation)
                    identifier = compact.pop("relationship_id")
                    relationships[identifier] = compact
                    ids.append(identifier)
                # Segment i connects nodes[i] and nodes[i+1]. Endpoint
                # strings already occur in nodes and in each relationship.
                segments.append({"relationship_ids": ids})
            paths.append({"path_id": _stable_id("path_", path["nodes"]),
                          "nodes": deepcopy(path["nodes"]), "segments": segments})
        return {"paths": paths, "relationships": relationships,
                "warning": result.get("warning", "") + " Segments follow adjacent nodes in order."}
    return deepcopy(result)


def search_tables(explorer, query: str, top_n: int = 6, database: str | None = None) -> list:
    """Return the highest-scoring schema tables for a natural-language query."""
    scores = explorer._combined_scores(query)
    multibase = getattr(explorer, "multibase", False)
    if database is not None:
        if not multibase or database not in {"SIA_CENCINAI", "SIDINACC_LOCAL"}:
            raise ValueError("Unknown or unavailable database filter")
        scores = {t: s for t, s in scores.items() if explorer.graph.nodes[t]["database"] == database}
    ranked = sorted(scores.items(), key=lambda item: -item[1])[:max(1, min(int(top_n), 6))]
    if multibase:
        return [{
            "table": table, "database": explorer.graph.nodes[table]["database"],
            "score": round(float(score), 3),
            "description": explorer.graph.nodes[table]["description"],
            "columns": [{k: col.get(k) for k in ("name", "type", "is_pk", "description")}
                        for col in explorer.graph.nodes[table]["columns"]],
            "semantic_rules": explorer.graph.nodes[table].get("semantic_rules", ""),
            "review_notes": explorer.graph.nodes[table].get("review_notes", []),
        } for table, score in ranked]
    return [
        {
            "table": table,
            "score": round(float(score), 3),
            "description": explorer.graph.nodes[table]["description"][:2000],
            "columns": [{"name": col['name'], "type": col.get('type'), "is_pk": col.get('is_pk', False)}
                for col in explorer.graph.nodes[table].get("columns", [])[:80]],
        }
        for table, score in ranked
    ]


def _edge_relations(graph, a, b):
    edges = [(a, b)] if a == b else [(a, b), (b, a)]
    return [deepcopy(r) for x, y in edges if graph.has_edge(x, y)
            for r in graph[x][y]["relationships"]
            if r.get("enabled", True) and r.get("status") != "pending_review"]


def table_neighbors(explorer, table: str) -> dict:
    """Return graph neighbors and explicitly typed declared/inferred relationships."""
    if table not in explorer.graph:
        return {"error": f"table '{table}' does not exist in the schema"}
    neighbors = list(explorer.graph.successors(table)) + list(explorer.graph.predecessors(table))
    if getattr(explorer, "multibase", False):
        neighbors = sorted(set(neighbors))
        return {"neighbors": neighbors,
                "relationships": [r for n in neighbors for r in _edge_relations(explorer.graph, table, n)],
                "truncated": False,
                "warnings": explorer.graph.nodes[table].get("review_notes", [])}
    relations = []
    for source, target, data in list(explorer.graph.in_edges(table, data=True)) + list(explorer.graph.out_edges(table, data=True)):
        relations.extend(dict(from_table=source, from_column=rel['from_column'],
            to_table=target, to_column=rel['to_column'], kind=rel['kind'], is_declared_fk=rel['is_declared_fk'])
            for rel in data.get('relationships', []))
    return {"neighbors": sorted(set(neighbors))[:12], "relationships": relations[:20], "truncated": len(neighbors)>12}


def find_join_path(explorer, source: str, target: str) -> dict:
    """Three shortest simple candidates, maximum five hops; not a semantic recommendation."""
    graph = explorer.graph
    if source not in graph or target not in graph:
        return {"paths": [], "error": "Unknown entity"}
    if source == target:
        return {"paths": [], "error": "Use neighbors for self-relations"}
    paths = []
    try:
        for nodes in islice(nx.shortest_simple_paths(graph.to_undirected(as_view=True), source, target), 3):
            if len(nodes) > 6:
                break
            segments = [{"from_node": a, "to_node": b, "relationships": _edge_relations(graph, a, b)}
                        for a, b in zip(nodes, nodes[1:])]
            if all(s["relationships"] for s in segments):
                paths.append({"nodes": nodes, "segments": segments})
    except nx.NetworkXNoPath:
        pass
    return {"paths": paths, "warning": "Candidates only; shortest does not imply functional correctness."}


def finalize_multibase(explorer, args, trace):
    """The only finalization gate, also used for recovered Groq tool outputs."""
    result = dict(tables=[], reasoning="", status="failed", sources=[], schema_context={},
                  relationships=[], join_paths=[], warnings=[], message="")
    def fail(message):
        return dict(result, status="failed", message=message)
    if not isinstance(args, dict):
        return fail("Invalid final payload")
    status = args.get("status", "ready")
    tables = args.get("tables", [])
    reasoning = args.get("reasoning", "")
    message = args.get("message", "")
    if not isinstance(reasoning, str) or not isinstance(message, str):
        return fail("Invalid final explanation")
    result["reasoning"] = reasoning
    if not isinstance(status, str) or status not in {"ready", "clarification", "unsupported", "failed"}:
        return fail("Invalid final status")
    if not isinstance(tables, list) or any(not isinstance(t, str) or t not in explorer.graph for t in tables):
        return fail("Unknown or invalid entity selected")
    if status != "ready":
        if tables or args.get("join_paths") or args.get("path_ids") or args.get("relation_ids") or not message.strip():
            return fail("Non-ready outcome requires explanation and no selected entities")
        return dict(result, status=status, message=message)
    if not tables:
        return fail("No entities selected")
    tables = list(dict.fromkeys(tables))
    selected_paths = args.get("join_paths")
    if selected_paths is None:
        selected_paths = []
    if not isinstance(selected_paths, list):
        return fail("Invalid path selection")
    path_ids = args.get("path_ids")
    relation_ids = args.get("relation_ids")
    for selection in (path_ids, relation_ids):
        if selection is not None and (not isinstance(selection, list)
                                      or any(not isinstance(identifier, str) for identifier in selection)):
            return fail("Invalid relationship/path ID selection")
    discovered = {tuple(p["nodes"]): p for call in trace if call["tool"] == "find_join_path"
                  for p in call["result"].get("paths", [])}
    paths_by_id = {_stable_id("path_", list(nodes)): p for nodes, p in discovered.items()}
    if path_ids is not None:
        if any(identifier not in paths_by_id for identifier in path_ids):
            return fail("Unknown or unrecovered path ID")
        id_paths = [paths_by_id[identifier]["nodes"] for identifier in path_ids]
        if selected_paths and selected_paths != id_paths:
            return fail("Conflicting path IDs and node sequences")
        selected_paths = id_paths
    paths = []
    initial = set(tables)
    for nodes in selected_paths:
        if not isinstance(nodes, list) or any(not isinstance(n, str) for n in nodes):
            return fail("Invalid path")
        path = discovered.get(tuple(nodes))
        if path is None or nodes[0] not in initial or nodes[-1] not in initial:
            return fail("Path not recovered or endpoints not selected")
        if path not in paths:
            paths.append(path)
        for node in nodes:
            if node not in tables:
                tables.append(node)
    if len(tables) > 8:
        return fail("Required entities exceed the eight-entity limit; narrow the question")
    graph = explorer.graph.subgraph(tables)
    # Preserve all alternatives between selected entities, including self-relations.
    relations = [deepcopy(r) for _, _, edge in graph.edges(data=True)
                 for r in edge["relationships"] if r.get("enabled", True) and r.get("status") != "pending_review"]
    if relation_ids is not None:
        # Only stable IDs derived from previously retrieved canonical
        # relationships are selectable. Compact projections are never the
        # source for full constraint/condition data.
        seen_relations = set()
        for call in trace:
            if call["tool"] == "table_neighbors":
                seen_relations.update(_relation_id(r) for r in call["result"].get("relationships", []))
            elif call["tool"] == "find_join_path":
                for path in call["result"].get("paths", []):
                    for segment in path["segments"]:
                        seen_relations.update(_relation_id(r) for r in segment["relationships"])
        selected_ids = set(relation_ids)
        eligible_ids = {_relation_id(r) for r in relations}
        if not selected_ids <= seen_relations or not selected_ids <= eligible_ids:
            return fail("Unknown, unrecovered or out-of-scope relationship ID")
        relations = [r for r in relations if _relation_id(r) in selected_ids]
        paths = deepcopy(paths)
        for path in paths:
            for segment in path["segments"]:
                segment["relationships"] = [
                    r for r in segment["relationships"] if _relation_id(r) in selected_ids]
                if not segment["relationships"]:
                    return fail("Selected relationships do not cover every selected path segment")
    selected_graph = nx.Graph()
    selected_graph.add_nodes_from(tables)
    selected_graph.add_edges_from((r["from_table"], r["to_table"]) for r in relations)
    if len(tables) > 1 and not nx.is_connected(selected_graph):
        return fail("Selected entities need a recovered join path with intermediate entities")
    schema = {}
    warnings = ["Provisional synthetic-development catalog; not institutional approval."]
    for t in tables:
        node = graph.nodes[t]
        schema[t] = {key: deepcopy(node[key]) for key in
                     ("database", "description", "columns", "primary_key", "semantic_rules",
                      "review_notes", "evidence", "object_type") if key in node}
        warnings.extend(node.get("review_notes", []))
    warnings = list(dict.fromkeys(warnings))
    context = dict(schema_context=schema, relationships=relations, join_paths=paths, warnings=warnings)
    if len(json.dumps(context, ensure_ascii=False)) > 32000:
        return fail("Required schema context exceeds 32000 characters; narrow the question")
    return dict(result, tables=tables, status="ready", sources=sorted({graph.nodes[t]["database"] for t in tables}),
                **context)
