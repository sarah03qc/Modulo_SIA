"""Experimental context providers for the architecture benchmark (Paso 5.3.1).

All three produce the common MultibaseContext consumed by the same generator, validator and
executor:
  A  FullSchemaProvider           every eligible entity and enabled relation (no retrieval)
  B  DeterministicRetrievalProvider  operational BM25 search (six candidates) + graph paths,
                                  built in Python without the LLM explorer
  C  ExplorerProvider             the Paso 4.4 explorer and its MultibaseContext adapter

run(question) returns a ProviderResult with the context (when ready) and per-component
diagnostics: LLM calls, tokens, latency, quota wait and provider errors. None of the
providers modifies the explorer, the catalog or the graph.
"""
from dataclasses import dataclass, field
from time import perf_counter

from src.multibase_context import ContextError, build_context, context_from_explorer_result, full_schema_context

ARCHITECTURES = {"A": "full_schema", "B": "bm25_graph", "C": "explorer_4_4"}


@dataclass
class ProviderResult:
    architecture: str
    status: str                       # ready | clarification | unsupported | failed | provider_error
    context: object = None
    message: str = ""
    retrieval: dict = field(default_factory=dict)


def _retrieval(seconds, llm_calls=0, usage=None, wait=0.0, llm_seconds=0.0, **extra):
    usage = usage or {}
    return {"llm_calls": llm_calls, "input_tokens": usage.get("input_tokens", 0) or 0,
            "output_tokens": usage.get("output_tokens", 0) or 0, "quota_wait_seconds": round(wait, 3),
            "llm_seconds": round(llm_seconds, 3), "seconds": round(seconds, 3), **extra}


class FullSchemaProvider:
    """A: the complete eligible schema; nothing is trimmed."""
    architecture, strategy = "A", "full_schema"

    def __init__(self, graph):
        self.graph = graph

    def build(self, question):
        return full_schema_context(self.graph, question)

    def run(self, question):
        started = perf_counter()
        context = self.build(question)
        return ProviderResult("A", "ready", context, retrieval=_retrieval(perf_counter() - started))


class DeterministicRetrievalProvider:
    """B: operational retriever (explorer search_tables, BM25 by default) with six initial
    candidates, then the explorer's deterministic preparation (direct verified relations among
    candidates and shortest verified paths between unconnected groups, with their
    intermediate entities). No LLM call; no column roles are invented."""
    architecture, strategy = "B", "bm25_graph"

    def __init__(self, explorer, top_n=6):
        self.explorer, self.top_n = explorer, top_n

    def candidates(self, question):
        from src.services.explorer_tools import prepare_multibase_context, search_tables
        hits = search_tables(self.explorer, question, top_n=self.top_n)
        return prepare_multibase_context(self.explorer, hits)

    def build(self, question):
        prepared = self.candidates(question)
        tables = list(dict.fromkeys(prepared["tables"] + prepared["intermediates"]))
        relations = list(prepared["relationships"])
        for path in prepared["paths"]:
            for segment in path["segments"]:
                relations.extend(segment["relationships"])
        context = build_context(self.explorer.graph, question, tables, strategy="bm25_graph", relationships=relations)
        return context, prepared

    def run(self, question):
        started = perf_counter()
        try:
            context, prepared = self.build(question)
        except ContextError as exc:
            return ProviderResult("B", "failed", message=str(exc), retrieval=_retrieval(perf_counter() - started))
        return ProviderResult("B", "ready", context, retrieval=_retrieval(
            perf_counter() - started, candidates=prepared["tables"], intermediates=prepared["intermediates"],
            paths=len(prepared["paths"])))


class ExplorerProvider:
    """C: the Paso 4.4 explorer, unchanged, through context_from_explorer_result."""
    architecture, strategy = "C", "explorer_4_4"

    def __init__(self, agent):
        self.agent = agent

    def build(self, question):
        result = self.agent.retrieve(question)
        return context_from_explorer_result(self.agent.explorer.graph, question, result)

    def run(self, question):
        started = perf_counter()
        try:
            result = self.agent.retrieve(question)
        except Exception as exc:      # provider errors are recorded apart from accuracy
            diagnostics = getattr(self.agent, "last_diagnostics", {}) or {}
            calls = diagnostics.get("calls") or [{}]
            return ProviderResult("C", "provider_error", message=f"{type(exc).__name__}: {str(exc)[:300]}",
                                  retrieval=_retrieval(perf_counter() - started, diagnostics.get("llm_calls", 0),
                                                       diagnostics.get("usage"), diagnostics.get("wait_seconds", 0.0),
                                                       diagnostics.get("llm_seconds", 0.0),
                                                       http_status=getattr(exc, "status_code", None) or calls[-1].get("http_status")))
        diagnostics = result.get("diagnostics") or {}
        retrieval = _retrieval(perf_counter() - started, result.get("llm_calls", diagnostics.get("llm_calls", 0)),
                               result.get("usage"), diagnostics.get("wait_seconds", 0.0), diagnostics.get("llm_seconds", 0.0),
                               explorer_status=result.get("status"), tables=result.get("tables", []))
        status = result.get("status")
        if status != "ready":
            return ProviderResult("C", status or "failed", message=result.get("message") or result.get("reasoning", ""),
                                  retrieval=retrieval)
        try:
            context = context_from_explorer_result(self.agent.explorer.graph, question, result)
        except ContextError as exc:
            return ProviderResult("C", "failed", message=str(exc), retrieval=retrieval)
        return ProviderResult("C", "ready", context, retrieval=retrieval)


def build_provider(architecture, *, graph=None, explorer=None, agent=None, top_n=6):
    if architecture == "A":
        return FullSchemaProvider(graph if graph is not None else explorer.graph)
    if architecture == "B":
        return DeterministicRetrievalProvider(explorer, top_n=top_n)
    if architecture == "C":
        return ExplorerProvider(agent)
    raise ValueError(f"Unknown architecture {architecture}")
