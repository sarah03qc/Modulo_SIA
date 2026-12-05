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


def _multibase_hit(explorer, table, score):
    node = explorer.graph.nodes[table]
    return {
        "table": table, "database": node["database"],
        "score": None if score is None else round(float(score), 3),
        "description": node["description"],
        "columns": [{k: col.get(k) for k in ("name", "type", "is_pk", "description")}
                    for col in node["columns"]],
        "semantic_rules": node.get("semantic_rules", ""),
        "review_notes": node.get("review_notes", []),
    }


_EVIDENCE_DEPTH = 15


def column_evidence(explorer, query, depth=_EVIDENCE_DEPTH):
    """{table: [columns]} for the best-ranked catalog columns of the last scored query.

    Uses the column ranking cached by the configured retrieval strategy (BM25 columns
    in lexical mode). Columns with a zero score are never evidence.
    """
    if getattr(explorer, "_last_column_query", None) != query:
        return {}
    return evidence_from_scores(getattr(explorer, "_last_column_scores", {}) or {}, depth)


def evidence_from_scores(scores, depth=_EVIDENCE_DEPTH):
    """{table: [columns]} from {(table, column): score}; ties broken by name."""
    best = sorted(((s, t, c) for (t, c), s in scores.items() if s > 0), key=lambda x: (-x[0], x[1], x[2]))
    evidence = {}
    for _, table, column in best[:depth]:
        evidence.setdefault(table, []).append(column)
    return evidence


def search_tables(explorer, query: str, top_n: int = 6, database: str | None = None) -> list:
    """Return the highest-scoring schema tables for a natural-language query."""
    multibase = getattr(explorer, "multibase", False)
    scorer = getattr(explorer, "retrieval_scores", None) if multibase else None
    scores = scorer(query) if callable(scorer) else explorer._combined_scores(query)
    if database is not None:
        if not multibase or database not in {"SIA_CENCINAI", "SIDINACC_LOCAL"}:
            raise ValueError("Unknown or unavailable database filter")
        scores = {t: s for t, s in scores.items() if explorer.graph.nodes[t]["database"] == database}
    if multibase:
        ranked = sorted(scores.items(), key=lambda item: (-item[1], item[0]))[:max(1, min(int(top_n), 6))]
        evidence = column_evidence(explorer, query)
        hits = [_multibase_hit(explorer, table, score) for table, score in ranked]
        for hit in hits:
            hit["evidence_columns"] = evidence.get(hit["table"], [])
        return hits
    ranked = sorted(scores.items(), key=lambda item: -item[1])[:max(1, min(int(top_n), 6))]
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


_UNDIRECTED = {}


def _undirected(graph):
    """Undirected copy built in sorted order, so equal-length paths are enumerated in the
    same order whatever PYTHONHASHSEED is (a to_undirected view merges neighbour sets)."""
    cached = _UNDIRECTED.get(id(graph))
    if cached is not None and cached[0] is graph and cached[1] == graph.number_of_edges():
        return cached[2]
    undirected = nx.Graph()
    undirected.add_nodes_from(sorted(graph))
    undirected.add_edges_from(sorted({tuple(sorted((a, b))) for a, b in graph.edges()}))
    _UNDIRECTED[id(graph)] = (graph, graph.number_of_edges(), undirected)
    return undirected


def find_join_path(explorer, source: str, target: str) -> dict:
    """Three shortest simple candidates, maximum five hops; not a semantic recommendation."""
    graph = explorer.graph
    if source not in graph or target not in graph:
        return {"paths": [], "error": "Unknown entity"}
    if source == target:
        return {"paths": [], "error": "Use neighbors for self-relations"}
    paths = []
    try:
        for nodes in islice(nx.shortest_simple_paths(_undirected(graph), source, target), 3):
            if len(nodes) > 6:
                break
            segments = [{"from_node": a, "to_node": b, "relationships": _edge_relations(graph, a, b)}
                        for a, b in zip(nodes, nodes[1:])]
            if all(s["relationships"] for s in segments):
                paths.append({"nodes": nodes, "segments": segments})
    except nx.NetworkXNoPath:
        pass
    return {"paths": paths, "warning": "Candidates only; shortest does not imply functional correctness."}


_RELATION_SOURCES = ("table_neighbors", "prepare_context")
_PATH_SOURCES = ("find_join_path", "prepare_context")


def _recovered_relation_ids(trace):
    """Stable IDs of canonical relationships actually recovered in this run,
    whichever local tool recovered them."""
    seen = set()
    for call in trace:
        result = call.get("result")
        if not isinstance(result, dict):
            continue
        if call["tool"] in _RELATION_SOURCES:
            seen.update(_relation_id(r) for r in result.get("relationships", []))
        if call["tool"] in _PATH_SOURCES:
            for path in result.get("paths", []):
                for segment in path["segments"]:
                    seen.update(_relation_id(r) for r in segment["relationships"])
    return seen


def _path_from_recovered(graph, nodes, seen_relations):
    """Rebuild a simple path only from enabled, verified and recovered relations."""
    if (not isinstance(nodes, list) or len(nodes) < 2 or len(nodes) > 6
            or len(set(nodes)) != len(nodes) or any(n not in graph for n in nodes)):
        return None
    segments = []
    for a, b in zip(nodes, nodes[1:]):
        relations = [r for r in _edge_relations(graph, a, b) if _relation_id(r) in seen_relations]
        if not relations:
            return None
        segments.append({"from_node": a, "to_node": b, "relationships": relations})
    return {"nodes": list(nodes), "segments": segments}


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
    discovered = {tuple(p["nodes"]): p for call in trace if call["tool"] in _PATH_SOURCES
                  and isinstance(call.get("result"), dict)
                  for p in call["result"].get("paths", [])}
    seen_relations = _recovered_relation_ids(trace)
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
        if path is None:
            path = _path_from_recovered(explorer.graph, nodes, seen_relations)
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


_PATHS_PER_COMPONENT_PAIR = 2
_SELECTION_MAX_PATHS = 6


def prepare_multibase_context(explorer, hits):
    """Local retrieval before the single selection call.

    Candidates come from the configured search. Python adds every verified direct
    relationship among candidates (alternatives included) and, only between
    candidate groups that are not yet connected, the shortest simple paths from
    find_join_path. Intermediate entities enter through those paths regardless of
    similarity. Ordering is total and hash-independent (length, candidate rank,
    node names). "focus" lists the candidates with column evidence plus the two best
    candidates; it is informational. Paso 4.4 measured focus-based filtering and
    prioritization: both lost necessary intermediates (MB-5), so paths are still
    built between every pair of unconnected candidate groups.
    """
    graph = explorer.graph
    candidates = [h for h in hits if h["table"] in graph]
    tables = list(dict.fromkeys(h["table"] for h in candidates))
    rank = {table: i for i, table in enumerate(tables)}
    if any("evidence_columns" in h for h in candidates):
        focus = {h["table"] for h in candidates if h.get("evidence_columns")} | set(tables[:2])
    else:
        focus = set(tables)
    direct, seen = [], set()
    for i, a in enumerate(tables):
        for b in tables[i + 1:]:
            for relation in _edge_relations(graph, a, b):
                identifier = _relation_id(relation)
                if identifier not in seen:
                    seen.add(identifier)
                    direct.append(relation)
    linked = nx.Graph()
    linked.add_nodes_from(tables)
    linked.add_edges_from((r["from_table"], r["to_table"]) for r in direct)
    components = sorted((set(c) for c in nx.connected_components(linked)),
                        key=lambda c: min(rank[t] for t in c))
    paths, seen_paths = [], set()
    for i, left in enumerate(components):
        for right in components[i + 1:]:
            found = []
            for a in sorted(left, key=rank.get):
                for b in sorted(right, key=rank.get):
                    for path in find_join_path(explorer, a, b)["paths"]:
                        nodes = tuple(path["nodes"])
                        # A shorter path from another member of either group exists.
                        if any(n in left or n in right for n in nodes[1:-1]):
                            continue
                        if nodes in seen_paths or tuple(reversed(nodes)) in seen_paths:
                            continue
                        found.append((len(nodes), rank[a] + rank[b], nodes, path))
            found.sort(key=lambda item: item[:3])
            for length, score, nodes, path in found[:_PATHS_PER_COMPONENT_PAIR]:
                seen_paths.add(nodes)
                paths.append((length, score, nodes, path))
    paths.sort(key=lambda item: item[:3])
    paths = [path for *_, path in paths[:_SELECTION_MAX_PATHS]]
    intermediates = list(dict.fromkeys(n for p in paths for n in p["nodes"] if n not in rank))
    return {"candidates": candidates, "tables": tables, "relationships": direct,
            "paths": paths, "intermediates": intermediates,
            "focus": [t for t in tables if t in focus]}


def _slim_relationship(relation):
    result = {key: deepcopy(relation[key]) for key in
              ("from_table", "to_table", "kind", "status", "cardinality", "join_condition")
              if relation.get(key) is not None}
    collation = relation.get("collation")
    if collation:
        result["collation"] = collation.get("name") if isinstance(collation, dict) else collation
    if relation.get("additional_join_conditions"):
        result["additional_join_conditions"] = deepcopy(relation["additional_join_conditions"])
    if relation.get("note"):
        result["note"] = _brief(relation["note"], 120)
    return result


def compact_selection_context(explorer, context, question, max_paths=None):
    """Provider projection: each entity, relationship and path appears once.

    Each entity shows its most relevant columns with descriptions and the names of
    all its other columns, so columns_used can only cite real catalog columns.
    """
    paths = context["paths"] if max_paths is None else context["paths"][:max_paths]
    intermediates = list(dict.fromkeys(n for p in paths for n in p["nodes"]
                                       if n not in context["tables"]))
    hits = list(context["candidates"]) + [_multibase_hit(explorer, t, None) for t in intermediates]
    entities = compact_tool_result(explorer, "search_tables", hits, question)
    brief = set(context.get("brief_tables", ()))
    for entity in entities:
        if entity["table"] in intermediates:
            entity["role"] = "intermediate"
            entity.pop("score", None)
            entity["description"] = _brief(entity.get("description", ""), 160)
        elif entity["table"] in brief:
            # Earlier candidates the model did not ask to keep: still connectable, shorter.
            entity["role"] = "previous_candidate"
            entity["description"] = _brief(entity.get("description", ""), 160)
        else:
            entity["role"] = "candidate"
        shown = {column["name"] for column in entity["columns"]}
        entity.pop("omitted_columns", None)
        entity["other_columns"] = [c["name"] for c in explorer.graph.nodes[entity["table"]]["columns"]
                                   if c["name"] not in shown]
    relationships = {}
    for relation in context["relationships"]:
        relationships[_relation_id(relation)] = _slim_relationship(relation)
    compact_paths = []
    for path in paths:
        segments = []
        for segment in path["segments"]:
            ids = []
            for relation in segment["relationships"]:
                identifier = _relation_id(relation)
                relationships.setdefault(identifier, _slim_relationship(relation))
                ids.append(identifier)
            segments.append(ids)
        compact_paths.append({"path_id": _stable_id("path_", path["nodes"]),
                              "nodes": deepcopy(path["nodes"]), "relationship_ids": segments})
    return {"entities": entities, "relationships": relationships, "paths": compact_paths}


COLUMN_ROLES = ("requested", "filter_group", "count_unit")


def validate_column_uses(graph, column_uses, allowed_tables):
    """Split structured column selections into valid and invalid ones.

    Valid = the column exists in the catalog, its table was offered in the local
    context and the role is known. Returns (valid, invalid) lists of dicts.
    """
    valid, invalid = [], []
    for use in column_uses or []:
        if not isinstance(use, dict):
            invalid.append({"value": use, "reason": "not an object"})
            continue
        table, column, role = use.get("table"), use.get("column"), use.get("role")
        if table not in allowed_tables or table not in graph:
            invalid.append({**use, "reason": "entity not retrieved"})
        elif column not in {c["name"] for c in graph.nodes[table]["columns"]}:
            invalid.append({**use, "reason": "column not in catalog"})
        elif role not in COLUMN_ROLES:
            invalid.append({**use, "reason": "unknown role"})
        else:
            valid.append({"table": table, "column": column, "role": role})
    return valid, invalid


def assemble_selected_columns(result, column_uses):
    """Columns for the future generator: model-selected roles plus JOIN keys taken
    deterministically from every relationship in the finalized context."""
    tables = set(result.get("tables") or [])
    columns = {}

    def add(table, column, role):
        entry = columns.setdefault(table, {})
        roles = entry.setdefault(column, [])
        if role not in roles:
            roles.append(role)

    for use in column_uses:
        if use["table"] in tables:
            add(use["table"], use["column"], use["role"])
    for relation in result.get("relationships") or []:
        for pair in relation.get("column_pairs") or []:
            if relation["from_table"] in tables and relation["to_table"] in tables:
                add(relation["from_table"], pair["from_column"], "join_key")
                add(relation["to_table"], pair["to_column"], "join_key")
    return {table: [{"column": column, "roles": roles} for column, roles in entry.items()]
            for table, entry in columns.items()}
