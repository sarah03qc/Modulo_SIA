"""Paso 4.3 - experimental evaluation of local semantic retrieval (no LLM calls).

Compares, on the same 24-question battery and the same persisted artifacts:
  signals  table / column / example similarity separately, and their max (current);
  A        current combined vector retrieval (max of the three signals), unchanged;
  B        lexical retrieval (BM25 over names, descriptions, columns, examples);
  C        hybrid: Reciprocal Rank Fusion of A and B (k = 60);
  D        C plus direct column retrieval (vector + lexical), grouped by entity.
For every strategy the top-K entities go through the operational local preparation
(prepare_multibase_context) to measure graph paths, intermediates and context size.

Expectations come from the catalog and graph (BATTERY), never from retrieval results.
The operational explorer, catalog, graph and embeddings are only read.

Usage (from services/agente-sql-cencinai, PowerShell; fixed seed for reproducible graph metrics):
    $env:PYTHONHASHSEED=0; .\\.venv\\Scripts\\python.exe -m scripts.evaluate_local_retrieval
"""
import argparse
import json
import math
import os
import re
import sys
import unicodedata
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
                                         prepare_multibase_context)

S, D = "SIA_CENCINAI.dbo.", "SIDINACC_LOCAL.dbo."
KS = (3, 5, 6, 10)
COLUMN_KS = (5, 10, 20)
GRAPH_KS = (6, 10)          # 6 = operational candidate count
RRF_K = 60
STRATEGIES = ("A", "B", "C", "D")
SIGNALS = ("table", "column", "example", "max")
ANSWERABLE = ("SIA", "SIDINACC", "MULTIBASE")


# ---------------------------------------------------------------------------
# 1. Evaluation battery (expectations from catalog + graph)
# ---------------------------------------------------------------------------
def _q(id, domain, question, *, entities=(), columns=(), relations=(), intermediates=(),
       alternatives=(), acceptable=(), complexity="simple", development=False, related=(), note=""):
    """entities: indispensable, carry answer columns. intermediates: only connect them.
    alternatives: other complete entity sets that are semantically valid.
    acceptable: optional entities whose presence is not an error (e.g. label catalogs).
    relations: (a, b) or (a, b, from_column) when only one of several relations is right.
    related: ambiguous/unavailable questions only; informative, never scored."""
    return {"id": id, "domain": domain, "question": question, "development": development,
            "complexity": complexity, "entities": list(entities), "columns": list(columns),
            "relations": [list(r) for r in relations], "intermediates": list(intermediates),
            "alternatives": [list(a) for a in alternatives], "acceptable": list(acceptable),
            "databases": sorted({t.split(".")[0] for t in [*entities, *intermediates]}),
            "related": list(related), "note": note}


BATTERY = [
    # ---- SIA_CENCINAI only ----
    _q("SIA-1", "SIA", None, entities=[S + "caso_ai"], columns=[S + "caso_ai.estado"],
       alternatives=[[S + "caso_lista_establecimiento"]], development=True),
    _q("SIA-2", "SIA", None, entities=[S + "ate_grupal_participante"],
       columns=[S + "ate_grupal_participante.asistio"], development=True),
    _q("SIA-3", "SIA", "¿Cuántas referencias formales a Atención Interdisciplinaria llegaron en 2025 por cada vía de ingreso?",
       entities=[S + "ref_referencia"],
       columns=[S + "ref_referencia.fecha_referencia", S + "ref_referencia.via_item_id",
                S + "ref_referencia.via_catalogo"], acceptable=[S + "cat_item"]),
    _q("SIA-4", "SIA", "¿Qué disciplinas, por su nombre, registraron más atenciones individuales durante 2025?",
       entities=[S + "ate_individual", S + "cat_item"],
       columns=[S + "ate_individual.fecha_atencion", S + "ate_individual.disciplina_item_id",
                S + "ate_individual.disciplina_catalogo", S + "cat_item.etiqueta"],
       relations=[(S + "ate_individual", S + "cat_item", "disciplina_item_id")], complexity="medium",
       note="Composite key (item, catalog); the estrategia relation to cat_item is not the right one."),
    _q("SIA-5", "SIA", "¿Cuántos casos se cerraron por traslado en lo que va de 2025?",
       entities=[S + "caso_cierre"],
       columns=[S + "caso_cierre.motivo_codigo", S + "caso_cierre.fecha_cierre"],
       acceptable=[S + "cat_item", S + "caso_ai"]),
    _q("SIA-6", "SIA", "¿Qué estrategias de abordaje contemplan los planes vigentes de los casos activos?",
       entities=[S + "caso_ai", S + "caso_plan", S + "caso_plan_estrategia", S + "cat_item"],
       columns=[S + "caso_ai.estado", S + "caso_ai.plan_vigente_id", S + "caso_plan.es_vigente",
                S + "caso_plan_estrategia.estrategia_item_id", S + "cat_item.etiqueta"],
       relations=[(S + "caso_ai", S + "caso_plan"), (S + "caso_plan_estrategia", S + "caso_plan"),
                  (S + "caso_plan_estrategia", S + "cat_item")], complexity="complex"),
    # ---- SIDINACC_LOCAL only ----
    _q("SID-1", "SIDINACC", None, entities=[D + "CAF_PERSONA"],
       columns=[D + "CAF_PERSONA.PER_idPersona", D + "CAF_PERSONA.PER_fechaNacimiento"], development=True),
    _q("SID-2", "SIDINACC", None, entities=[D + "CAF_FAMILIA_DETALLE"],
       columns=[D + "CAF_FAMILIA_DETALLE.RCS_idPeriodo"], acceptable=[D + "RCS_PERIODO"], development=True),
    _q("SID-3", "SIDINACC", "¿Cuántos menores registrados hay según su sexo, mostrando la descripción del sexo?",
       entities=[D + "CAF_MENOR", D + "CAF_CAT_SEXO"], intermediates=[D + "CAF_PERSONA"],
       columns=[D + "CAF_MENOR.PER_idPersona", D + "CAF_PERSONA.CAT_idSexo", D + "CAF_CAT_SEXO.SNB_descripcion"],
       relations=[(D + "CAF_MENOR", D + "CAF_PERSONA", "PER_idPersona"), (D + "CAF_PERSONA", D + "CAF_CAT_SEXO")],
       complexity="complex",
       note="CAF_MENOR has four FKs to CAF_PERSONA (menor, madre, padre, encargado); only PER_idPersona is right."),
    _q("SID-4", "SIDINACC", "¿Cuántas evaluaciones nutricionales de menores se hicieron en cada período, con la descripción del período?",
       entities=[D + "CAF_EVALUACION_MENOR", D + "RCS_PERIODO"],
       columns=[D + "CAF_EVALUACION_MENOR.RCS_idPeriodo", D + "RCS_PERIODO.RCS_descripcion"],
       relations=[(D + "CAF_EVALUACION_MENOR", D + "RCS_PERIODO")], complexity="medium"),
    _q("SID-5", "SIDINACC", "¿Cuántas personas distintas recibieron cada servicio por mes?",
       entities=[D + "CAF_SERVICIO_CLIENTE", D + "CAF_SERVICIO"],
       columns=[D + "CAF_SERVICIO_CLIENTE.PER_idPersona", D + "CAF_SERVICIO_CLIENTE.SEC_mes",
                D + "CAF_SERVICIO.SER_descripcion"],
       relations=[(D + "CAF_SERVICIO_CLIENTE", D + "CAF_SERVICIO")], complexity="medium"),
    _q("SID-6", "SIDINACC", "¿Cuántos establecimientos tiene cada oficina local, mostrando el nombre de la oficina?",
       entities=[D + "RCS_ESTABLECIMIENTO", D + "CAF_CAT_OFICINA_LOCAL"],
       columns=[D + "RCS_ESTABLECIMIENTO.EST_idEstablecimiento", D + "RCS_ESTABLECIMIENTO.CAT_idOficinaLocal",
                D + "CAF_CAT_OFICINA_LOCAL.OFL_nombre"],
       relations=[(D + "RCS_ESTABLECIMIENTO", D + "CAF_CAT_OFICINA_LOCAL")], complexity="medium"),
    # ---- Both databases ----
    _q("MB-1", "MULTIBASE", None, entities=[S + "caso_ai", D + "CAF_PERSONA"],
       columns=[S + "caso_ai.per_id_persona", D + "CAF_PERSONA.CAT_idSexo"],
       relations=[(S + "caso_ai", D + "CAF_PERSONA")], acceptable=[S + "vinculo_persona"],
       complexity="medium", development=True,
       note="Valid alternative route caso_ai -> vinculo_persona -> CAF_PERSONA (both COLLATE)."),
    _q("MB-2", "MULTIBASE", None, entities=[S + "caso_ai", D + "CAF_CAT_REGION"],
       intermediates=[D + "RCS_ESTABLECIMIENTO", D + "CAF_CAT_OFICINA_LOCAL"],
       columns=[S + "caso_ai.establecimiento_id", D + "CAF_CAT_REGION.REG_nombre"],
       relations=[(S + "caso_ai", D + "RCS_ESTABLECIMIENTO"), (D + "RCS_ESTABLECIMIENTO", D + "CAF_CAT_OFICINA_LOCAL"),
                  (D + "CAF_CAT_OFICINA_LOCAL", D + "CAF_CAT_REGION")], complexity="complex", development=True),
    _q("MB-3", "MULTIBASE", None, entities=[S + "caso_ai", D + "RCS_ESTABLECIMIENTO"],
       columns=[S + "caso_ai.establecimiento_id", D + "RCS_ESTABLECIMIENTO.EST_descripcion"],
       relations=[(S + "caso_ai", D + "RCS_ESTABLECIMIENTO")], complexity="medium", development=True),
    _q("MB-4", "MULTIBASE", "¿Cómo se distribuyen por año de nacimiento, según SIDINACC, las personas que tienen un caso activo?",
       entities=[S + "caso_ai", D + "CAF_PERSONA"],
       columns=[S + "caso_ai.estado", S + "caso_ai.per_id_persona", D + "CAF_PERSONA.PER_fechaNacimiento"],
       relations=[(S + "caso_ai", D + "CAF_PERSONA")], acceptable=[S + "vinculo_persona"], complexity="medium",
       note="ref_contexto.fecha_nacimiento_informada is a snapshot, not the institutional value."),
    _q("MB-5", "MULTIBASE", "¿Qué servicios de CEN-CINAI reciben las personas que han sido referidas a Atención Interdisciplinaria?",
       entities=[S + "ref_referencia", D + "CAF_SERVICIO_CLIENTE", D + "CAF_SERVICIO"],
       intermediates=[S + "vinculo_persona", D + "CAF_PERSONA"],
       columns=[S + "ref_referencia.per_id_persona", D + "CAF_SERVICIO_CLIENTE.PER_idPersona",
                D + "CAF_SERVICIO.SER_descripcion"],
       relations=[(S + "ref_referencia", S + "vinculo_persona"), (S + "vinculo_persona", D + "CAF_PERSONA"),
                  (D + "CAF_SERVICIO_CLIENTE", D + "CAF_PERSONA"), (D + "CAF_SERVICIO_CLIENTE", D + "CAF_SERVICIO")],
       complexity="complex"),
    _q("MB-6", "MULTIBASE", "¿Cuántas personas con un caso activo tienen evaluaciones nutricionales registradas en SIDINACC?",
       entities=[S + "caso_ai", D + "CAF_EVALUACION_MENOR"], intermediates=[D + "CAF_PERSONA"],
       columns=[S + "caso_ai.estado", S + "caso_ai.per_id_persona", D + "CAF_EVALUACION_MENOR.PER_idPersona"],
       relations=[(S + "caso_ai", D + "CAF_PERSONA"), (D + "CAF_EVALUACION_MENOR", D + "CAF_PERSONA")],
       acceptable=[S + "vinculo_persona"], complexity="complex"),
    _q("MB-7", "MULTIBASE", "¿Cuántas atenciones individuales se registraron por oficina local del establecimiento del caso, mostrando el nombre de la oficina?",
       entities=[S + "ate_individual", D + "CAF_CAT_OFICINA_LOCAL"],
       intermediates=[S + "caso_ai", D + "RCS_ESTABLECIMIENTO"],
       columns=[S + "ate_individual.caso_id", S + "caso_ai.establecimiento_id", D + "CAF_CAT_OFICINA_LOCAL.OFL_nombre"],
       relations=[(S + "ate_individual", S + "caso_ai"), (S + "caso_ai", D + "RCS_ESTABLECIMIENTO"),
                  (D + "RCS_ESTABLECIMIENTO", D + "CAF_CAT_OFICINA_LOCAL")], complexity="complex",
       note="caso_ai.oficina_local_id has no graph relation to the SIDINACC catalog."),
    _q("MB-8", "MULTIBASE", "De los casos cerrados por traslado, ¿cuántos corresponden a cada sexo según el registro institucional, con la descripción del sexo?",
       entities=[S + "caso_cierre", D + "CAF_CAT_SEXO"], intermediates=[S + "caso_ai", D + "CAF_PERSONA"],
       columns=[S + "caso_cierre.motivo_codigo", S + "caso_ai.per_id_persona", D + "CAF_PERSONA.CAT_idSexo",
                D + "CAF_CAT_SEXO.SNB_descripcion"],
       relations=[(S + "caso_cierre", S + "caso_ai"), (S + "caso_ai", D + "CAF_PERSONA"),
                  (D + "CAF_PERSONA", D + "CAF_CAT_SEXO")], acceptable=[S + "vinculo_persona"], complexity="complex"),
    # ---- Ambiguous / unavailable (retrieval recorded, never scored as classification) ----
    _q("AMB", "AMBIGUOUS", None, development=True, related=[D + "CAF_PERSONA", S + "caso_ai"],
       note="'Activa' has no confirmed rule in either domain."),
    _q("AMB-2", "AMBIGUOUS", "¿Cuántos casos hay en la región este año?",
       related=[S + "caso_ai", D + "CAF_CAT_REGION"],
       note="Which region (case region_id or establishment region) and which date define 'este año'."),
    _q("NO", "UNAVAILABLE", None, development=True),
    _q("NO-2", "UNAVAILABLE", "¿Cuántos funcionarios tiene CEN-CINAI por puesto y cuál es su salario promedio?"),
]


def load_battery():
    """Development questions keep the exact wording of the multibase evaluation script."""
    from scripts.evaluate_multibase_explorer import CASES
    wording = {case[0]: case[1] for case in CASES}
    battery = []
    for item in BATTERY:
        item = dict(item)
        if item["question"] is None:
            item["question"] = wording[item["id"]]
        battery.append(item)
    return battery


def relevant_entities(item):
    """Entities whose retrieval is not an error (precision numerator)."""
    return set(item["entities"]) | set(item["intermediates"]) | set(item["acceptable"]) | {
        t for alternative in item["alternatives"] for t in alternative}


def entity_sets(item):
    return [set(item["entities"])] + [set(a) for a in item["alternatives"]]


# ---------------------------------------------------------------------------
# 2. Lexical retrieval (generic normalization, no exception dictionaries)
# ---------------------------------------------------------------------------
STOPWORDS = {
    "a", "al", "algo", "como", "con", "cual", "cuales", "cuanta", "cuantas", "cuanto", "cuantos", "cada",
    "de", "del", "desde", "donde", "el", "ella", "ellos", "en", "entre", "es", "esa", "ese", "esta", "este",
    "esto", "hay", "la", "las", "le", "les", "lo", "los", "mas", "mi", "muy", "no", "o", "para", "pero",
    "por", "que", "se", "segun", "sin", "sobre", "son", "su", "sus", "tiene", "tienen", "un", "una", "uno",
    "y", "ya", "han", "sido", "fue", "fueron", "dbo", "the", "of", "and", "for", "with", "in", "to", "is", "id",
}


def fold(token):
    """Simple plural folding: evaluaciones->evaluacion, menores->menor, casos->caso."""
    if len(token) > 5 and token.endswith("ones"):
        return token[:-2]
    if len(token) > 4 and token.endswith(("res", "les", "des", "nes")):
        return token[:-2]
    if len(token) > 3 and token.endswith("s") and not token.endswith("ss"):
        return token[:-1]
    return token


def normalize_tokens(text):
    """Lower-case, strip accents, split snake/camel case and fold simple plurals."""
    text = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", str(text or ""))
    text = unicodedata.normalize("NFKD", text.casefold())
    text = "".join(c for c in text if not unicodedata.combining(c))
    return [fold(t) for t in re.findall(r"[a-z0-9]+", text) if t not in STOPWORDS and len(t) >= 2]


class BM25:
    def __init__(self, documents, k1=1.2, b=0.75):
        self.docs = [Counter(doc) for doc in documents]
        self.lengths = [sum(doc.values()) for doc in self.docs]
        self.avg = mean(self.lengths) if self.lengths else 0.0
        frequency = Counter(term for doc in self.docs for term in doc)
        n = len(self.docs)
        self.idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in frequency.items()}
        self.k1, self.b = k1, b

    def scores(self, query_tokens):
        terms = set(query_tokens)
        result = []
        for doc, length in zip(self.docs, self.lengths):
            score = 0.0
            for term in terms:
                tf = doc.get(term, 0)
                if tf:
                    score += self.idf[term] * tf * (self.k1 + 1) / (
                        tf + self.k1 * (1 - self.b + self.b * length / self.avg))
            result.append(score)
        return result


def table_document(table, node):
    """Name x3, database, description, column names x2, column descriptions, examples."""
    tokens = (normalize_tokens(table.split(".")[-1]) * 3 + normalize_tokens(node.get("database", ""))
              + normalize_tokens(node.get("description", "")))
    for column in node.get("columns", []):
        tokens += normalize_tokens(column["name"]) * 2 + normalize_tokens(column.get("description", ""))
    for question in node.get("example_questions", []):
        tokens += normalize_tokens(question)
    return tokens


def column_document(table, column):
    return (normalize_tokens(table.split(".")[-1]) + normalize_tokens(column["name"]) * 2
            + normalize_tokens(column.get("description", "")))


class LexicalIndex:
    def __init__(self, graph):
        self.tables = list(graph)
        self.table_bm25 = BM25([table_document(t, graph.nodes[t]) for t in self.tables])
        self.columns = [(t, c["name"]) for t in self.tables for c in graph.nodes[t]["columns"]]
        self.column_bm25 = BM25([column_document(t, c) for t in self.tables for c in graph.nodes[t]["columns"]])

    def rank_tables(self, question):
        return ranked(dict(zip(self.tables, self.table_bm25.scores(normalize_tokens(question)))))

    def rank_columns(self, question):
        scores = self.column_bm25.scores(normalize_tokens(question))
        return ranked({f"{t}.{c}": s for (t, c), s in zip(self.columns, scores)})


# ---------------------------------------------------------------------------
# 3. Vector signals, fusion and column-oriented retrieval
# ---------------------------------------------------------------------------
def ranked(scores):
    """Deterministic ranking: score descending, name ascending on ties."""
    return [name for name, _ in sorted(scores.items(), key=lambda item: (-item[1], item[0]))]


def rrf(*rankings, k=RRF_K):
    fused = defaultdict(float)
    for ranking in rankings:
        for position, name in enumerate(ranking, start=1):
            fused[name] += 1.0 / (k + position)
    return ranked(fused), dict(fused)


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
    return {"precision": precision, "recall": recall, "f1": f1, "complete": recall == 1.0,
            "extra": sum(1 for t in top if t not in relevant)}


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


def graph_evaluation(explorer, item, ranking, k):
    """Run the operational local preparation on the top-k entities (read-only)."""
    hits = [_multibase_hit(explorer, t, 0.0) for t in ranking[:k]]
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
            record["graph"] = {name: {f"@{k}": graph_evaluation(explorer, item, ranking, k) for k in GRAPH_KS}
                               for name, ranking in run["strategies"].items()}
            relevant = relevant_entities(item)
            record["missing_top6"] = {n: sorted(set(item["entities"]) - set(r[:6])) for n, r in run["strategies"].items()}
            record["irrelevant_top3"] = {n: [t for t in r[:3] if t not in relevant] for n, r in run["strategies"].items()}
        else:
            record["graph"] = {n: {"@6": graph_evaluation(explorer, item, r, 6)} for n, r in run["strategies"].items()}
            record["top_score_max"] = round(run["signal_scores"]["max"][run["signals"]["max"][0]], 4)
        questions.append(record)
    return {"questions": questions, "summary": summarize(questions),
            "historical": historical_analysis(history) if history is not None else None}


def summarize(questions):
    groups = {"ALL": ANSWERABLE, **{d: (d,) for d in ANSWERABLE}}
    summary = {"by_domain": {}, "development_vs_new": {}}
    names = [*STRATEGIES, *("signal_" + s for s in SIGNALS)]
    for group, domains in groups.items():
        subset = [q for q in questions if q["item"]["domain"] in domains]
        block = {"questions": len(subset)}
        for name in names:
            stats = {}
            for k in KS:
                rows = [q["metrics"][name][f"@{k}"] for q in subset]
                stats[f"@{k}"] = {"precision": _avg(r["precision"] for r in rows),
                                  "recall": _avg(r["recall"] for r in rows), "f1": _avg(r["f1"] for r in rows),
                                  "complete_pct": _pct(r["complete"] for r in rows),
                                  "extra": _avg(r["extra"] for r in rows)}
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
        subset = [q for q in questions if q["item"]["domain"] in ANSWERABLE and q["item"]["development"] is flag]
        summary["development_vs_new"]["development" if flag else "new"] = {"questions": len(subset), **{
            name: {"recall@6": _avg(q["metrics"][name]["@6"]["recall"] for q in subset),
                   "complete@6_pct": _pct(q["metrics"][name]["@6"]["complete"] for q in subset),
                   "graph_complete@6_pct": _pct(q["graph"][name]["@6"]["entities_complete"] for q in subset)}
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
