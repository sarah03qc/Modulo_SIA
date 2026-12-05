"""Paso 4.3 - experimental evaluation of local semantic retrieval (no LLM calls).

Compares, on the same 24-question battery and the same persisted artifacts:
  signals  table / column / example similarity separately, and their max (current);
  A        current combined vector retrieval (max of the three signals), unchanged;
  B        lexical retrieval (BM25 over names, descriptions, columns, examples);
  C        hybrid: Reciprocal Rank Fusion of A and B (k = 60);
  D        C plus direct column retrieval (vector + lexical), grouped by entity;
  E        (Paso 4.4) RRF of BM25 and the vector table signal only (no examples, no columns).
For every strategy the top-K entities go through the operational local preparation
(prepare_multibase_context) to measure graph paths, intermediates and context size.

Expectations come from the catalog and graph (BATTERY), never from retrieval results.
The operational explorer, catalog, graph and embeddings are only read.

Usage (from services/agente-sql-cencinai, PowerShell; fixed seed for reproducible graph metrics):
    $env:PYTHONHASHSEED=0; .\\.venv\\Scripts\\python.exe -m scripts.evaluate_local_retrieval
"""
import argparse
import json
import os
import sys
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean
from time import perf_counter

import networkx as nx
import numpy as np

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.project_paths import resolve_results_path
from src.services.explorer_tools import (_edge_relations, _multibase_hit, compact_selection_context,
                                         evidence_from_scores, prepare_multibase_context)

S, D = "SIA_CENCINAI.dbo.", "SIDINACC_LOCAL.dbo."
KS = (3, 5, 6, 10)
COLUMN_KS = (5, 10, 20)
GRAPH_KS = (6, 10)          # 6 = operational candidate count
RRF_K = 60
STRATEGIES = ("A", "B", "C", "D", "E")
PHASES = ("4.3", "4.4-everyday")
SIGNALS = ("table", "column", "example", "max")
ANSWERABLE = ("SIA", "SIDINACC", "MULTIBASE")


# Battery and lexical retrieval live in shared modules (no duplicated code).
from scripts.retrieval_battery import BATTERY, entity_sets, load_battery, relevant_entities  # noqa: E402,F401
from src.services.lexical_retrieval import (BM25, LexicalIndex, fold, normalize_tokens,  # noqa: E402,F401
                                            ranked, rrf)


# ---------------------------------------------------------------------------
# 3. Vector signals, fusion and column-oriented retrieval
# ---------------------------------------------------------------------------
def vector_signals(explorer, q_emb):
    """The three existing signals separately plus their current max combination.
    Same arithmetic as Explorer._combined_scores, without re-encoding the question."""
    tables = explorer.table_names
    table = {t: float(s) for t, s in zip(tables, (explorer.table_embeddings @ q_emb.T).flatten())}
    column_sims = (explorer.col_embeddings @ q_emb.T).flatten()
    names = explorer.embedding_index["col_names"]
    column_scores = {f"{t}.{n}": float(s) for t, n, s in zip(explorer.col_to_table, names, column_sims)}
    column = defaultdict(lambda: -1.0)
    for t, s in zip(explorer.col_to_table, column_sims):
        column[t] = max(column[t], float(s))
    example = defaultdict(lambda: -1.0)
    for t, s in zip(explorer.example_to_table, (explorer.example_embeddings @ q_emb.T).flatten()):
        example[t] = max(example[t], float(s))
    combined, origin = {}, {}
    for t in tables:
        parts = {"table": table[t], "column": column[t], "example": example[t]}
        origin[t] = max(parts, key=parts.get)
        combined[t] = parts[origin[t]]
    return ({"table": table, "column": {t: column[t] for t in tables},
             "example": {t: example[t] for t in tables}, "max": combined}, origin, column_scores)


def column_oriented(vector_columns, lexical_columns, per_entity=3, depth=30):
    """Fuse vector and lexical column rankings (RRF) and group the best columns by entity.
    Entity score = sum of the fused scores of its best `per_entity` columns within `depth`."""
    fused_columns, column_score = rrf(vector_columns, lexical_columns)
    grouped = defaultdict(list)
    for name in fused_columns[:depth]:
        table = name.rsplit(".", 1)[0]
        if len(grouped[table]) < per_entity:
            grouped[table].append(name)
    entity_score = {t: sum(column_score[c] for c in cols) for t, cols in grouped.items()}
    return ranked(entity_score), dict(grouped), fused_columns


def strategies(explorer, lexical, q_emb, question):
    """Entity rankings per strategy, column rankings where produced, and local timings (ms)."""
    timings, out = {}, {}
    start = perf_counter()
    signals, origin, column_scores = vector_signals(explorer, q_emb)
    vector_columns = ranked(column_scores)
    signal_rankings = {name: ranked(scores) for name, scores in signals.items()}
    timings["A"] = (perf_counter() - start) * 1000
    out["A"] = signal_rankings["max"]

    start = perf_counter()
    out["B"] = lexical.rank_tables(question)
    lexical_columns = lexical.rank_columns(question)
    timings["B"] = (perf_counter() - start) * 1000

    start = perf_counter()
    out["C"], _ = rrf(out["A"], out["B"])
    timings["C"] = (perf_counter() - start) * 1000 + timings["A"] + timings["B"]

    start = perf_counter()
    entity_columns, evidence, fused_columns = column_oriented(vector_columns, lexical_columns)
    out["D"], _ = rrf(out["A"], out["B"], entity_columns)
    timings["D"] = (perf_counter() - start) * 1000 + timings["C"]

    start = perf_counter()
    out["E"], _ = rrf(out["B"], signal_rankings["table"])
    timings["E"] = (perf_counter() - start) * 1000 + timings["A"] + timings["B"]
    columns = {"signal_column": vector_columns, "B": lexical_columns, "D": fused_columns}
    return {"signals": signal_rankings, "signal_scores": signals, "origin": origin, "strategies": out,
            "columns": columns, "evidence": evidence, "timings_ms": timings}


# ---------------------------------------------------------------------------
# 4. Metrics and graph evaluation
# ---------------------------------------------------------------------------
def entity_metrics(item, ranking, k):
    top = ranking[:k]
    relevant = relevant_entities(item)
    precision = sum(1 for t in top if t in relevant) / k
    recall = max(len(set(top) & group) / len(group) for group in entity_sets(item))
    f1 = 0.0 if precision + recall == 0 else 2 * precision * recall / (precision + recall)
    optional = set(item["acceptable"]) - set(item["entities"]) - set(item["intermediates"])
    return {"precision": precision, "recall": recall, "f1": f1, "complete": recall == 1.0,
            "extra": sum(1 for t in top if t not in relevant),
            "optional": sum(1 for t in top if t in optional)}


def exact_match(item, ranking):
    """Independent strict metric: the top-|E| entities are exactly one valid entity set."""
    return any(set(ranking[:len(group)]) == group for group in entity_sets(item))


def column_recall(item, column_ranking, k):
    expected = set(item["columns"])
    return len(expected & set(column_ranking[:k])) / len(expected) if expected else None


def relation_matches(relation, expected):
    if {relation["from_table"], relation["to_table"]} != {expected[0], expected[1]}:
        return False
    if len(expected) == 3:
        # The discriminating column belongs to the first table of the expected pair.
        side = "from_column" if relation["from_table"] == expected[0] else "to_column"
        return any(p.get(side) == expected[2] for p in relation.get("column_pairs", []))
    return True


def _integrity_ok(graph, relation):
    """An offered relation keeps every composite pair, its COLLATE and its JOIN condition."""
    for canonical in _edge_relations(graph, relation["from_table"], relation["to_table"]):
        if (canonical.get("constraint_name"), canonical.get("column_pairs")) == (
                relation.get("constraint_name"), relation.get("column_pairs")):
            return (canonical.get("collation") == relation.get("collation")
                    and canonical.get("join_condition") == relation.get("join_condition")
                    and bool(relation.get("column_pairs")))
    return False


def graph_evaluation(explorer, item, ranking, k, evidence=None):
    """Run the operational local preparation on the top-k entities (read-only).

    evidence={table: [columns]} reproduces the Paso 4.4 preparation (paths only between
    entities with column evidence plus the two best candidates); None reproduces the
    Paso 4.2 preparation (paths between all candidate groups)."""
    hits = [_multibase_hit(explorer, t, 0.0) for t in ranking[:k]]
    if evidence is not None:
        for hit in hits:
            hit["evidence_columns"] = evidence.get(hit["table"], [])
    start = perf_counter()
    context = prepare_multibase_context(explorer, hits)
    compact = compact_selection_context(explorer, context, item["question"])
    elapsed = (perf_counter() - start) * 1000
    candidates, intermediates = set(context["tables"]), set(context["intermediates"])
    in_context = candidates | intermediates
    required = set(item["entities"]) | set(item["intermediates"])
    relevant = relevant_entities(item)
    offered = list(context["relationships"]) + [r for p in context["paths"]
                                                for s in p["segments"] for r in s["relationships"]]
    found = [e for e in item["relations"] if any(relation_matches(r, e) for r in offered)]
    expected_pairs = [{e[0], e[1]} for e in item["relations"]]
    pertinent = redundant = 0
    for path in context["paths"]:
        nodes = path["nodes"]
        # Pertinent = every node is relevant and every step is an expected relation; never
        # judged by length alone.
        if (set(nodes) <= relevant and len(set(nodes) & required) >= 2
                and all({a, b} in expected_pairs for a, b in zip(nodes, nodes[1:]))):
            pertinent += 1
        else:
            redundant += 1
    linked = nx.Graph()
    linked.add_nodes_from(in_context)
    linked.add_edges_from((r["from_table"], r["to_table"]) for r in offered)
    present = [t for t in item["entities"] if t in in_context]
    connectable = len(present) == len(item["entities"]) and all(
        nx.has_path(linked, present[0], t) for t in present[1:])
    wire = json.dumps(compact, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return {
        "k": k, "direct": sorted(required & candidates), "via_graph": sorted(required & intermediates),
        "missing": sorted(required - in_context),
        "entities_complete": set(item["entities"]) <= in_context,
        "intermediates_recovered": len(set(item["intermediates"]) & in_context),
        "intermediates_expected": len(item["intermediates"]),
        "relations_found": len(found), "relations_expected": len(item["relations"]),
        "connectable": bool(connectable), "paths": len(context["paths"]),
        "paths_pertinent": pertinent, "paths_redundant": redundant,
        "relationships_offered": len(context["relationships"]),
        "relationships_noise": sum(1 for r in context["relationships"]
                                   if not any(relation_matches(r, e) for e in item["relations"])),
        "extra_entities": len(in_context - relevant), "intermediates_added": sorted(intermediates),
        "context_bytes": len(wire), "context_tokens_est": (len(wire) + 3) // 4,
        "integrity_ok": all(_integrity_ok(explorer.graph, r) for r in offered),
        "prepare_ms": round(elapsed, 2),
    }


# ---------------------------------------------------------------------------
# 5. Historical Groq selections (read-only, no new calls)
# ---------------------------------------------------------------------------
def prf(selected, expected):
    selected, expected = set(selected), set(expected)
    if not selected and not expected:
        return {"precision": 1.0, "recall": 1.0, "f1": 1.0}
    precision = len(selected & expected) / len(selected) if selected else 0.0
    recall = len(selected & expected) / len(expected) if expected else 0.0
    f1 = 0.0 if precision + recall == 0 else 2 * precision * recall / (precision + recall)
    return {"precision": precision, "recall": recall, "f1": f1}


def historical_analysis(records):
    """Initial retrieval (first global search) vs final Groq selection, against each record's
    own stored expectation. Records without a trace (blocked calls) are skipped."""
    rows = []
    for record in records:
        result = record.get("result")
        if not isinstance(result, dict) or "expected_tables" not in record:
            continue
        trace = result.get("trace") or []
        if not trace or trace[0].get("tool") != "search_tables":
            continue
        expected = record["expected_tables"]
        answerable = bool(expected)
        initial = [hit["table"] for hit in trace[0]["result"]]
        final = result.get("tables") or []
        rows.append({
            "id": record["id"], "run_id": record.get("run_id"), "domain": record["id"].split("-")[0],
            "flow": "4.2" if any(s.get("tool") == "prepare_context" for s in trace) else "4.0-4.1",
            "answerable": answerable, "status": result.get("status"),
            "expected_status": record.get("expected_status"),
            "status_ok": result.get("status") == record.get("expected_status"),
            "initial": prf(initial, expected) if answerable else None,
            "initial_complete": set(expected) <= set(initial) if answerable else None,
            "final": prf(final, expected), "final_exact": set(final) == set(expected),
            "passed": record.get("passed")})
    summary = {}
    keys = [(flow, None) for flow in ("4.0-4.1", "4.2")] + sorted(
        {(r["flow"], r["domain"]) for r in rows}, key=lambda k: (k[0], k[1]))
    for flow, domain in keys:
        subset = [r for r in rows if r["flow"] == flow and domain in (None, r["domain"])]
        answer = [r for r in subset if r["answerable"]]
        if subset:
            summary[flow if domain is None else f"{flow}/{domain}"] = {
                "records": len(subset), "answerable_records": len(answer),
                "initial_precision": _avg(r["initial"]["precision"] for r in answer),
                "initial_recall": _avg(r["initial"]["recall"] for r in answer),
                "initial_f1": _avg(r["initial"]["f1"] for r in answer),
                "initial_complete_pct": _pct(r["initial_complete"] for r in answer),
                "final_precision": _avg(r["final"]["precision"] for r in answer),
                "final_recall": _avg(r["final"]["recall"] for r in answer),
                "final_f1": _avg(r["final"]["f1"] for r in answer),
                "final_exact_pct": _pct(r["final_exact"] for r in answer),
                "nonanswerable_status_ok_pct": _pct(r["status_ok"] for r in subset if not r["answerable"])}
    return {"rows": rows, "summary": summary}


def _avg(values):
    values = [v for v in values if v is not None]
    return round(mean(values), 4) if values else None


def _pct(values):
    values = [bool(v) for v in values if v is not None]
    return round(100 * sum(values) / len(values), 1) if values else None


def _ratio(rows, found, expected):
    total = sum(r[expected] for r in rows)
    return round(sum(r[found] for r in rows) / total, 4) if total else None


# ---------------------------------------------------------------------------
# 6. Orchestration
# ---------------------------------------------------------------------------
def nearest_example(graph, question):
    """Token Jaccard to the closest catalog example question (overlap control, not a metric)."""
    tokens = set(normalize_tokens(question))
    best = {"table": None, "example": None, "jaccard": 0.0}
    for table in graph:
        for example in graph.nodes[table].get("example_questions", []):
            other = set(normalize_tokens(example))
            score = len(tokens & other) / len(tokens | other) if tokens | other else 0.0
            if score > best["jaccard"]:
                best = {"table": table, "example": example, "jaccard": round(score, 3)}
    return best


HIGH_OVERLAP = 0.5


def evaluate(explorer, battery=None, history=None):
    battery = battery or load_battery()
    lexical = LexicalIndex(explorer.graph)
    questions = []
    for item in battery:
        start = perf_counter()
        q_emb = np.asarray(explorer.model.encode([item["question"]], normalize_embeddings=True))
        encode_ms = (perf_counter() - start) * 1000
        run = strategies(explorer, lexical, q_emb, item["question"])
        evidence = evidence_from_scores(lexical.column_scores(item["question"]))
        record = {"item": item, "encode_ms": round(encode_ms, 2),
                  "timings_ms": {k: round(v, 3) for k, v in run["timings_ms"].items()},
                  "rankings": {n: r[:10] for n, r in run["strategies"].items()},
                  "signals": {n: {"top10": r[:10], "scores": {t: round(run["signal_scores"][n][t], 4) for t in r[:10]}}
                              for n, r in run["signals"].items()},
                  "max_origin_top6": {t: run["origin"][t] for t in run["signals"]["max"][:6]},
                  "column_evidence_D": {t: run["evidence"].get(t, []) for t in run["strategies"]["D"][:10]},
                  "columns": {n: r[:20] for n, r in run["columns"].items()}, "graph": {},
                  "nearest_example": nearest_example(explorer.graph, item["question"])}
        if item["domain"] in ANSWERABLE:
            named = [*run["strategies"].items(), *(("signal_" + s, r) for s, r in run["signals"].items())]
            record["metrics"] = {name: {**{f"@{k}": entity_metrics(item, ranking, k) for k in KS},
                                        "exact": exact_match(item, ranking)} for name, ranking in named}
            record["column_recall"] = {name: {f"@{k}": column_recall(item, ranking, k) for k in COLUMN_KS}
                                       for name, ranking in run["columns"].items()}
            record["graph"] = {name: {f"@{k}": graph_evaluation(explorer, item, ranking, k, evidence) for k in GRAPH_KS}
                               for name, ranking in run["strategies"].items()}
            record["graph_legacy_B"] = {"@6": graph_evaluation(explorer, item, run["strategies"]["B"], 6)}
            relevant = relevant_entities(item)
            record["missing_top6"] = {n: sorted(set(item["entities"]) - set(r[:6])) for n, r in run["strategies"].items()}
            record["irrelevant_top3"] = {n: [t for t in r[:3] if t not in relevant] for n, r in run["strategies"].items()}
        else:
            record["graph"] = {n: {"@6": graph_evaluation(explorer, item, r, 6, evidence)} for n, r in run["strategies"].items()}
            record["top_score_max"] = round(run["signal_scores"]["max"][run["signals"]["max"][0]], 4)
        questions.append(record)
    return {"questions": questions, "summary": summarize(questions),
            "historical": historical_analysis(history) if history is not None else None}


def summarize(questions):
    groups = {"ALL": ANSWERABLE, **{d: (d,) for d in ANSWERABLE}}
    summary = {"by_domain": {}, "development_vs_new": {}, "by_phase": {}}
    names = [*STRATEGIES, *("signal_" + s for s in SIGNALS)]
    for group, domains in groups.items():
        # Comparable with the Paso 4.3 report: 4.3 battery only (everyday questions in by_phase).
        subset = [q for q in questions if q["item"]["domain"] in domains and q["item"].get("phase", "4.3") == "4.3"]
        block = {"questions": len(subset)}
        for name in names:
            stats = {}
            for k in KS:
                rows = [q["metrics"][name][f"@{k}"] for q in subset]
                stats[f"@{k}"] = {"precision": _avg(r["precision"] for r in rows),
                                  "recall": _avg(r["recall"] for r in rows), "f1": _avg(r["f1"] for r in rows),
                                  "complete_pct": _pct(r["complete"] for r in rows),
                                  "extra": _avg(r["extra"] for r in rows),
                                  "optional": _avg(r["optional"] for r in rows)}
            stats["exact_pct"] = _pct(q["metrics"][name]["exact"] for q in subset)
            if name in STRATEGIES:
                for gk in GRAPH_KS:
                    rows = [q["graph"][name][f"@{gk}"] for q in subset]
                    stats[f"graph@{gk}"] = {
                        "entities_complete_pct": _pct(r["entities_complete"] for r in rows),
                        "connectable_pct": _pct(r["connectable"] for r in rows),
                        "relation_recall": _ratio(rows, "relations_found", "relations_expected"),
                        "intermediate_recall": _ratio(rows, "intermediates_recovered", "intermediates_expected"),
                        "paths_pertinent": _avg(r["paths_pertinent"] for r in rows),
                        "paths_redundant": _avg(r["paths_redundant"] for r in rows),
                        "relationships_noise": _avg(r["relationships_noise"] for r in rows),
                        "extra_entities": _avg(r["extra_entities"] for r in rows),
                        "context_bytes": _avg(r["context_bytes"] for r in rows),
                        "context_tokens_est": _avg(r["context_tokens_est"] for r in rows),
                        "integrity_ok_pct": _pct(r["integrity_ok"] for r in rows),
                        "prepare_ms": _avg(r["prepare_ms"] for r in rows)}
                stats["local_ms"] = _avg(q["timings_ms"][name] for q in subset)
            block[name] = stats
        legacy = [q["graph_legacy_B"]["@6"] for q in subset]
        block["B_preparation_4.2_vs_4.4"] = {label: {
            "entities_complete_pct": _pct(r["entities_complete"] for r in rows),
            "relation_recall": _ratio(rows, "relations_found", "relations_expected"),
            "intermediate_recall": _ratio(rows, "intermediates_recovered", "intermediates_expected"),
            "paths": _avg(r["paths"] for r in rows), "paths_redundant": _avg(r["paths_redundant"] for r in rows),
            "extra_entities": _avg(r["extra_entities"] for r in rows),
            "context_tokens_est": _avg(r["context_tokens_est"] for r in rows)}
            for label, rows in (("4.2", legacy), ("4.4", [q["graph"]["B"]["@6"] for q in subset]))}
        block["column_recall"] = {name: {f"@{k}": _avg(q["column_recall"][name][f"@{k}"] for q in subset)
                                         for k in COLUMN_KS} for name in ("signal_column", "B", "D")}
        summary["by_domain"][group] = block
    origins = Counter(o for q in questions for o in q["max_origin_top6"].values())
    summary["signal_dominance_top6_pct"] = {k: round(100 * v / sum(origins.values()), 1) for k, v in origins.items()}
    by_origin = defaultdict(lambda: {"relevant": 0, "irrelevant": 0})
    for q in questions:
        if q["item"]["domain"] not in ANSWERABLE:
            continue
        relevant = relevant_entities(q["item"])
        for table, origin in q["max_origin_top6"].items():
            by_origin[origin]["relevant" if table in relevant else "irrelevant"] += 1
    summary["max_origin_relevance_top6"] = {
        origin: {**counts, "precision": round(counts["relevant"] / (counts["relevant"] + counts["irrelevant"]), 3)}
        for origin, counts in by_origin.items()}
    for label, test in (("high_overlap", lambda j: j >= HIGH_OVERLAP), ("low_overlap", lambda j: j < HIGH_OVERLAP)):
        subset = [q for q in questions if q["item"]["domain"] in ANSWERABLE and test(q["nearest_example"]["jaccard"])]
        summary.setdefault("example_overlap", {})[label] = {"questions": [q["item"]["id"] for q in subset], **{
            name: {"recall@6": _avg(q["metrics"][name]["@6"]["recall"] for q in subset),
                   "complete@6_pct": _pct(q["metrics"][name]["@6"]["complete"] for q in subset),
                   "graph_complete@6_pct": _pct(q["graph"][name]["@6"]["entities_complete"] for q in subset)}
            for name in STRATEGIES}}
    for flag in (True, False):
        subset = [q for q in questions if q["item"]["domain"] in ANSWERABLE and q["item"]["development"] is flag
                  and q["item"].get("phase", "4.3") == "4.3"]
        summary["development_vs_new"]["development" if flag else "new"] = {"questions": len(subset), **{
            name: {"recall@6": _avg(q["metrics"][name]["@6"]["recall"] for q in subset),
                   "complete@6_pct": _pct(q["metrics"][name]["@6"]["complete"] for q in subset),
                   "graph_complete@6_pct": _pct(q["graph"][name]["@6"]["entities_complete"] for q in subset)}
            for name in STRATEGIES}}
    for phase in PHASES:
        for group, domains in groups.items():
            subset = [q for q in questions if q["item"]["domain"] in domains and q["item"].get("phase", "4.3") == phase]
            if not subset:
                continue
            summary["by_phase"].setdefault(phase, {})[group] = {"questions": len(subset), **{
                name: {"precision@6": _avg(q["metrics"][name]["@6"]["precision"] for q in subset),
                       "recall@6": _avg(q["metrics"][name]["@6"]["recall"] for q in subset),
                       "f1@6": _avg(q["metrics"][name]["@6"]["f1"] for q in subset),
                       "complete@6_pct": _pct(q["metrics"][name]["@6"]["complete"] for q in subset),
                       "extra@6": _avg(q["metrics"][name]["@6"]["extra"] for q in subset),
                       "graph_complete@6_pct": _pct(q["graph"][name]["@6"]["entities_complete"] for q in subset),
                       "graph_extra@6": _avg(q["graph"][name]["@6"]["extra_entities"] for q in subset),
                       "relation_recall@6": _ratio([q["graph"][name]["@6"] for q in subset],
                                                   "relations_found", "relations_expected"),
                       "context_tokens@6": _avg(q["graph"][name]["@6"]["context_tokens_est"] for q in subset)}
                for name in STRATEGIES}}
    summary["encode_ms_mean"] = _avg(q["encode_ms"] for q in questions)
    return summary


def print_summary(result):
    block = result["summary"]["by_domain"]
    print("strat domain      P@6    R@6   F1@6  full@6%  exact%  graph_full@6%  rel_rec@6  extra@6  ctx_tok@6")
    for group in ("ALL", *ANSWERABLE):
        for name in STRATEGIES:
            s, g = block[group][name], block[group][name]["graph@6"]
            rel = g["relation_recall"] if g["relation_recall"] is not None else float("nan")
            print(f"{name:5} {group:10} {s['@6']['precision']:.3f}  {s['@6']['recall']:.3f}  {s['@6']['f1']:.3f}  "
                  f"{s['@6']['complete_pct']:7.1f}  {s['exact_pct']:6.1f}  {g['entities_complete_pct']:13.1f}  "
                  f"{rel:9.3f}  {g['extra_entities']:7.2f}  {g['context_tokens_est']:9.0f}")
    print("Current max: origin of top-6 entities (%):", result["summary"]["signal_dominance_top6_pct"])


def _json_default(value):
    if isinstance(value, (np.floating, np.integer)):
        return value.item()
    if isinstance(value, set):
        return sorted(value)
    raise TypeError(type(value).__name__)


def main(argv=None, explorer=None):
    parser = argparse.ArgumentParser(description="Paso 4.3 local retrieval evaluation (no LLM calls)")
    parser.add_argument("--output", default=None, help="default: results/local_retrieval_evaluation.json")
    options = parser.parse_args(argv)
    if explorer is None:
        from src.explorador import Explorer
        explorer = Explorer(multibase=True)
    history_path = resolve_results_path("explorer_multibase_evaluation.json")
    history = json.loads(history_path.read_text(encoding="utf-8")) if history_path.exists() else []
    start = perf_counter()
    result = evaluate(explorer, history=history)
    result["meta"] = {"rrf_k": RRF_K, "ks": KS, "column_ks": COLUMN_KS, "graph_ks": GRAPH_KS,
                      "encoder": type(explorer.model).__name__, "questions": len(result["questions"]),
                      "seconds": round(perf_counter() - start, 2), "llm_calls": 0,
                      "history_records": len(history),
                      # Operational path preparation breaks ties between equal-length paths in
                      # hash order; graph metrics are only reproducible with a fixed seed.
                      "pythonhashseed": os.environ.get("PYTHONHASHSEED")}
    path = Path(options.output) if options.output else resolve_results_path("local_retrieval_evaluation.json")
    path.write_text(json.dumps(result, ensure_ascii=False, indent=1, default=_json_default), encoding="utf-8")
    print_summary(result)
    print(f"Saved {path} ({result['meta']['questions']} questions, {result['meta']['seconds']} s, 0 LLM calls)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
