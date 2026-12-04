"""Business logic shared by the Explorer agent adapters."""


def search_tables(explorer, query: str, top_n: int = 6) -> list:
    """Return the highest-scoring schema tables for a natural-language query."""
    scores = explorer._combined_scores(query)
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


def table_neighbors(explorer, table: str) -> dict:
    """Return graph neighbors and explicitly typed declared/inferred relationships."""
    if table not in explorer.graph:
        return {"error": f"table '{table}' does not exist in the schema"}
    neighbors = list(explorer.graph.successors(table)) + list(
        explorer.graph.predecessors(table)
    )
    relations = []
    for source, target, data in list(explorer.graph.in_edges(table, data=True)) + list(explorer.graph.out_edges(table, data=True)):
        relations.extend(dict(from_table=source, from_column=rel['from_column'],
            to_table=target, to_column=rel['to_column'], kind=rel['kind'], is_declared_fk=rel['is_declared_fk'])
            for rel in data.get('relationships', []))
    return {"neighbors": sorted(set(neighbors))[:12], "relationships": relations[:20], "truncated": len(neighbors)>12}
