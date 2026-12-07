"""Authorized relation routes for structured diagnostics (Paso 5.4.2).

Built only from the relationships of the MultibaseContext (canonical enabled relations of
the verified graph). Nothing is invented and nothing is joined automatically: the routes are
information for the model, ranked but never chosen for it.

Ranking (the shortest path is not assumed to be right):
  1. routes whose relations carry the concept of the columns used in the rejected join
     (e.g. a per_id_persona join -> routes through relations on person identifiers);
  2. fewer hops; 3. stable order by names.
Each hop lists every enabled relation between its two entities (all pairs of composite
keys, COLLATE, cardinality, kind).
"""
import networkx as nx

MAX_HOPS = 3
MAX_ROUTES = 3
MAX_CANDIDATE_PATHS = 25


def _short(table):
    return table.split(".")[-1]


def _relation_view(relation):
    view = {"from": _short(relation["from_table"]), "to": _short(relation["to_table"]),
            "join": relation["join_condition"], "pairs": [f"{p['from_column']}={p['to_column']}" for p in relation["column_pairs"]],
            "cardinality": relation.get("cardinality"), "kind": relation.get("kind")}
    if len(relation["column_pairs"]) > 1:
        view["composite"] = True
    if relation.get("collation"):
        view["collate"] = relation["collation"]["name"] if isinstance(relation["collation"], dict) else relation["collation"]
    if relation.get("join_aliases"):
        view["aliases"] = relation["join_aliases"]
    return view


def relation_graph(context):
    graph = nx.Graph()
    graph.add_nodes_from(context.tables())
    for relation in context.relationships:
        a, b = relation["from_table"], relation["to_table"]
        if a == b:
            continue
        if graph.has_edge(a, b):
            graph[a][b]["relations"].append(relation)
        else:
            graph.add_edge(a, b, relations=[relation])
    return graph


def _concepts(columns):
    """Column names reduced to a comparable concept (per_id_persona ~ PER_idPersona)."""
    return {c.split(".")[-1].replace("_", "").casefold() for c in columns}


def _carries(relation, concepts):
    names = {p["from_column"].replace("_", "").casefold() for p in relation["column_pairs"]} | \
            {p["to_column"].replace("_", "").casefold() for p in relation["column_pairs"]}
    return bool(names & concepts)


def routes_between(context, source, target, *, columns=(), max_hops=MAX_HOPS, limit=MAX_ROUTES):
    """Up to `limit` authorized routes from source to target with at most `max_hops` hops."""
    graph = relation_graph(context)
    if source not in graph or target not in graph or source == target:
        return []
    concepts = _concepts(columns)
    candidates = []
    try:
        for path in nx.shortest_simple_paths(graph, source, target):
            if len(path) - 1 > max_hops or len(candidates) >= MAX_CANDIDATE_PATHS:
                break
            hops = []
            for a, b in zip(path, path[1:]):
                hops.append({"between": [_short(a), _short(b)],
                             "relations": [_relation_view(r) for r in graph[a][b]["relations"]],
                             "carries_columns": any(_carries(r, concepts) for r in graph[a][b]["relations"]) if concepts else None})
            preserves = all(h["carries_columns"] for h in hops) if concepts else None
            candidates.append({"path": [_short(t) for t in path], "hops": hops, "length": len(path) - 1,
                               "preserves_join_columns": preserves})
    except nx.NetworkXNoPath:
        return []
    candidates.sort(key=lambda r: (r["preserves_join_columns"] is False, r["length"], r["path"]))
    return candidates[:limit]


def direct_relations(context, table_a, table_b):
    return [_relation_view(r) for r in context.relationships
            if {r["from_table"], r["to_table"]} == {table_a, table_b}]


def relevant_routes(context, diagnostic):
    """Routes pertinent to one structured diagnostic; empty when routes do not apply."""
    code, details = diagnostic.get("code"), diagnostic.get("details") or {}
    if code == "UNAPPROVED_JOIN":
        a, b = details["tables"]
        columns = [p["from"] for p in details.get("used_pairs", [])] + [p["to"] for p in details.get("used_pairs", [])]
        return {"between": [_short(a), _short(b)], "direct": direct_relations(context, a, b),
                "routes": routes_between(context, a, b, columns=columns)}
    if code in ("INCOMPLETE_COMPOSITE_KEY", "MISSING_COLLATE"):
        a, b = details["tables"]
        return {"between": [_short(a), _short(b)], "direct": direct_relations(context, a, b), "routes": []}
    if code == "CARTESIAN_PRODUCT":
        linked, unlinked = details.get("linked", []), details.get("unlinked", [])
        tables = set(context.tables())
        out = []
        for target in unlinked:
            for source in linked[:2]:
                if source in tables and target in tables:
                    out.append({"between": [_short(source), _short(target)],
                                "routes": routes_between(context, source, target, limit=2)})
        return {"pairs": out[:3]}
    return {}
