"""
Explorer agent via LangChain + open-source model (gpt-oss-120b on Groq).

Same architecture as agent_explorador.py (vector search + graph as tools,
LLM decides what to call and when to stop), but using LangChain as the
orchestration layer and an open-weight model instead of Claude.

Installation:
    pip install langchain langchain-groq langchain-core
    (for Ollama instead of Groq: pip install langchain-ollama, then run
     `ollama pull llama3.1` locally first)

Configuration:
    export GROQ_API_KEY="..."   (free at https://console.groq.com)
"""
import json
import os
import sys
import re
from collections import deque
from time import perf_counter, monotonic, sleep
from pathlib import Path

if __package__ in (None, ""):
    project_root = Path(__file__).resolve().parent.parent
    if str(project_root) not in sys.path:
        sys.path.insert(0, str(project_root))

from langchain_core.tools import tool
from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage
from src.services.agent_services import invoke_with_backoff, _try_salvage_from_error, build_llm
from src.services.explorer_tools import search_tables as search_tables_impl
from src.services.explorer_tools import table_neighbors as table_neighbors_impl
from src.semantic_policy import RULES
from src.services.explorer_tools import find_join_path as find_join_path_impl, finalize_multibase, compact_tool_result
from src.services.explorer_tools import _relation_id



def build_tools(explorer):
    """Wraps the already-tuned retrieval tool as LangChain tools."""

    if getattr(explorer, "multibase", False):
        @tool
        def search_tables(query: str, top_n: int = 6, database: str | None = None) -> list:
            """Search both domains globally (default), or refine one explicitly named database."""
            return search_tables_impl(explorer, query, top_n, database)

        @tool
        def table_neighbors(table: str, target: str | None = None) -> dict:
            """Discover incoming/outgoing joins; specify target when a candidate entity is known."""
            result = table_neighbors_impl(explorer, table)
            if target is not None and "error" not in result:
                result["neighbors"] = [n for n in result["neighbors"] if n == target]
                result["relationships"] = [r for r in result["relationships"]
                                           if target in (r["from_table"], r["to_table"])
                                           and (target != table or r["from_table"] == r["to_table"])]
            return result

        @tool
        def find_join_path(source: str, target: str) -> dict:
            """Discover up to three simple candidate paths, at most five relationships each."""
            return find_join_path_impl(explorer, source, target)

        @tool
        def deliver_final_tables(tables: list[str], reasoning: str, status: str = "ready",
                                 message: str = "", join_paths: list[list[str]] | None = None,
                                 relation_ids: list[str] | None = None, path_ids: list[str] | None = None) -> str:
            """Finish once. Status ready/clarification/unsupported/failed; non-ready needs message and no tables.
            For used paths supply returned path_ids or exact node sequences; use relation_ids to select discovered alternatives.
            """
            return "Final payload received; deterministic validation follows."

        return [search_tables, table_neighbors, find_join_path, deliver_final_tables]
    @tool
    def search_tables(query: str, top_n: int = 6) -> list:
        """Searches the schema for tables semantically related to the query."""
        return search_tables_impl(explorer, query, top_n)

    @tool
    def table_neighbors(table: str) -> dict:
        """Returns graph neighbors, distinguishing declared physical FKs from approved inferred links."""
        return table_neighbors_impl(explorer, table)

    @tool
    def deliver_final_tables(tables: list, reasoning: str) -> str:
        """MANDATORY FINAL ACTION.

        Once you have finished analyzing the question, you MUST call this tool to deliver the final tables.

        Do not respond with free text.
        Do not call any tool named commentary.
        The exact tool name is deliver_final_tables.
        """
        return "delivered"

    return [search_tables, table_neighbors, deliver_final_tables]


SYSTEM_PROMPT = """You are the Explorer agent for a database query system.

Your job: given a natural-language question, determine EXACTLY which database tables are
required to answer it — neither more nor fewer.

=== CRITICAL INSTRUCTIONS ===
1. ALWAYS start by calling search_tables() with the user's question.
2. Analyze the results: do you need more tables? Does it require a JOIN?
3. If you need JOINs, use table_neighbors() to discover them.
4. Once you have the definitive list, call deliver_final_tables() EXACTLY ONCE.
5. NEVER answer the user directly without calling a tool first.

=== AVAILABLE TOOLS ===
- search_tables(query, top_n): Semantic search. You may call it more than once with different
  reformulations if the first search does not provide convincing results.

- table_neighbors(table): Returns tables connected by foreign keys. Use it when you suspect the
  question requires a JOIN.

- deliver_final_tables(tables, reasoning): Your final answer. It must be called exactly once at the end.

4. deliver_final_tables is the ONLY valid way to finish.
5. DO NOT answer with free text.
6. DO NOT invent tool names.
7. DO NOT use "commentary" as a tool.
8. Do not include SQL. Only select the tables needed.

The final call must have exactly this conceptual structure:

deliver_final_tables(
    tables=[...],
    reasoning="..."
)
"""


MULTIBASE_PROMPT = """Eres el explorador semántico de dos bases sintéticas.
SIA_CENCINAI contiene procesos operativos de Atención Interdisciplinaria.
SIDINACC_LOCAL contiene información institucional, no expedientes operativos SIA.
La búsqueda semántica inicial global ya fue ejecutada por el sistema; analiza sus resultados.
Puedes refinar con search_tables(query, top_n, database); no restrinjas dominio sin fundamento. Las columnas omitidas de una vista compacta no significan ausencia del campo: refina la búsqueda si lo necesitas.
Selecciona únicamente entidades indispensables. No uses ambas bases si una basta.
Distingue información institucional actual y snapshots operativos.
Consulta table_neighbors(table, target) para JOINs directos cuando conozcas ambos extremos; evita vecinos indiscriminados. Si no hay enlace directo, usa find_join_path. Los caminos son candidatos, no
garantía de corrección semántica: verifica granularidad, cardinalidad, vigencia y reglas.
Si usas un camino, selecciona sus path_ids o secuencia exacta de nodos en join_paths. Usa relation_ids para seleccionar relaciones descubiertas, cuando corresponda; Python ensamblará el contexto completo.
No inventes tablas, columnas, relaciones, valores ni reglas. No generes SQL.
No decidas prioridad profesional ni extrapoles reglas provisionales.
Tu tarea NO es obtener valores de filas ni calcular resultados: los datos se consultarán
en una fase posterior. Si existe esquema suficiente para formular la consulta, entrega
ready aunque no puedas ejecutar el conteo ni acceder a las filas.
unsupported significa exclusivamente que las entidades/campos necesarios no existen
en el catálogo, no que no puedas ejecutar SQL. Solicita aclaración si hay ambigüedad material.
Entrega exclusivamente mediante deliver_final_tables(tables, reasoning, status, message, join_paths).
Estados: ready, clarification, unsupported, failed. Los estados no-ready requieren
tables=[], join_paths=[] y un mensaje breve. Máximo ocho entidades con intermediarias.
La semántica histórica a continuación SOLO corresponde a SIDINACC; no la apliques a
estados operativos SIA documentados. Usa las reglas de cada entidad recuperada.
""" + RULES

class AgentExplorerLC:
    def __init__(self, explorer, provider="groq", model_name="openai/gpt-oss-120b", max_iterations=8, context_budget_tokens=None):
        self.explorer = explorer
        self.tools = build_tools(explorer)
        self.tools_by_name = {t.name: t for t in self.tools}
        self.llm = build_llm(provider, model_name, **({"max_retries": 0} if getattr(explorer, "multibase", False) else {})).bind_tools(self.tools)
        self.max_iterations = max_iterations
        self.context_budget_tokens = int(context_budget_tokens if context_budget_tokens is not None
                                         else os.getenv("GROQ_EXPLORER_CONTEXT_BUDGET_TOKENS", "6000"))
        if self.context_budget_tokens <= 0:
            raise ValueError("Context budget must be positive")
        # Local pacing for the provider tokens-per-minute quota (Groq on_demand: 8000 TPM).
        # It delays a request locally instead of sending it and retrying after HTTP 429.
        self.tpm_limit = int(os.getenv("GROQ_EXPLORER_TPM_LIMIT", "8000"))
        self._tpm_window = deque()
        self._clock, self._sleep = monotonic, sleep
        self.last_diagnostics = {}

    def _pace(self, estimated):
        """Wait until the last 60 s of tokens plus this estimate fit the TPM limit."""
        if self.tpm_limit <= 0:
            return 0.0
        waited = 0.0
        while True:
            now = self._clock()
            while self._tpm_window and now - self._tpm_window[0][0] >= 60:
                self._tpm_window.popleft()
            used = sum(tokens for _, tokens in self._tpm_window)
            if not self._tpm_window or used + estimated <= self.tpm_limit:
                return round(waited, 3)
            delay = max(0.0, 60 - (now - self._tpm_window[0][0])) + 0.5
            self._sleep(delay)
            waited += delay

    def retrieve(self, question: str, verbose: bool = False) -> dict:
        if getattr(self.explorer, "multibase", False):
            return self._retrieve_multibase(question)
        messages = [SystemMessage(content=SYSTEM_PROMPT+'\n'+RULES), HumanMessage(content=question)]
        iterations = 0
        trace = []
        usage_total = {"input_tokens": 0, "output_tokens": 0}

        while iterations < self.max_iterations:
            try:
                ai_msg = invoke_with_backoff(self.llm, messages)
            except Exception as e:
                if getattr(e, 'status_code', None) in {401, 403, 429, 500, 502, 503}:
                    raise
                salvaged = _try_salvage_from_error(e)
                if salvaged:
                    pass
                    return {
                        "tables": salvaged["tables"],
                        "reasoning": salvaged["reasoning"],
                        "tool_calls": iterations,
                        "usage": usage_total,
                        "trace": trace,
                    }
                messages.append(HumanMessage(
                    content=(
                        "Your last response was rejected because it used an invalid tool name. "
                        "The ONLY valid tool names are: search_tables, table_neighbors, deliver_final_tables. "
                        "Do not invent names such as 'json' or 'commentary'. Please try again."
                    )
                ))
                iterations += 1
                continue

            messages.append(ai_msg)
            usage = getattr(ai_msg, "usage_metadata", {}) or {}
            usage_total["input_tokens"] += usage.get("input_tokens", 0)
            usage_total["output_tokens"] += usage.get("output_tokens", 0)

            if not ai_msg.tool_calls:
                break

            for tc in ai_msg.tool_calls:
                if tc["name"] == "deliver_final_tables":
                    pass
                    for table in tc["args"]["tables"]:
                        pass
                    pass
                    return {
                        "tables": tc["args"]["tables"],
                        "reasoning": tc["args"]["reasoning"],
                        "tool_calls": iterations,
                        "usage": usage_total,
                        "trace": trace,
                    }

                tool_fn = self.tools_by_name[tc["name"]]
                result = tool_fn.invoke(tc["args"])
                trace.append({"tool": tc["name"], "input": tc["args"], "result": result})

                if tc["name"] == "search_tables":
                    pass
                    for item in result:
                        pass
                elif tc["name"] == "table_neighbors":
                    pass

                if verbose:
                    pass

                messages.append(
                    ToolMessage(content=json.dumps(result, ensure_ascii=False), tool_call_id=tc["id"])
                )
                iterations += 1

        return {
            "tables": [],
            "reasoning": "iteration limit reached without a final answer",
            "tool_calls": iterations,
            "usage": usage_total,
            "trace": trace,
        }


    def _retrieve_multibase(self, question):
        trace = []
        usage_total = {"input_tokens": 0, "output_tokens": 0}
        calls = 0
        started = perf_counter()
        diagnostics = {"calls": [], "tool_responses": [], "usage": usage_total,
                       "budget_estimated_input_tokens": self.context_budget_tokens,
                       "estimation_method": "ceil(UTF-8 bytes / 4); heuristic calibrated on live Groq usage (real/estimate 0.81-0.90), not provider tokenizer",
                       "automatic_retries": 0, "wait_seconds": 0}
        self.last_diagnostics = diagnostics

        def finish(args):
            diagnostics["elapsed_seconds"] = round(perf_counter() - started, 3)
            return dict(finalize_multibase(self.explorer, args, trace),
                        tool_calls=calls, usage=usage_total, trace=trace, diagnostics=diagnostics)

        def project(name, result, query, key, args=None):
            compact = compact_tool_result(self.explorer, name, result, query)
            if name == "search_tables" and isinstance(compact, list):
                # Refinement searches: tables already sent keep only identity and score.
                compact = [{"table": item["table"], "database": item["database"], "score": item["score"],
                            "already_sent": True} if item["table"] in sent_tables else item
                           for item in compact]
                sent_tables.update(item["table"] for item in compact)
            if name == "find_join_path" and isinstance(compact, dict) and "paths" in compact and args:
                # A direct relationship between both endpoints was already sent by
                # table_neighbors: send only its ids and the path skeletons. The full
                # result stays in the local trace for deterministic finalization.
                ends = {args.get("source"), args.get("target")}
                direct = sorted({_relation_id(r) for step in trace if step["tool"] == "table_neighbors"
                                 and isinstance(step["result"], dict)
                                 for r in step["result"].get("relationships", [])
                                 if {r["from_table"], r["to_table"]} == ends})
                if direct:
                    compact = {"direct_relation_ids": direct,
                               "notice": "Direct relationship already returned by table_neighbors; reuse relation_ids. "
                                         "Alternative paths listed by id only.",
                               "paths": [{"path_id": p["path_id"], "nodes": p["nodes"]} for p in compact["paths"]]}
            signature = (name, json.dumps(compact, ensure_ascii=False, sort_keys=True))
            repeated = key in seen or signature in seen_payloads
            seen_payloads.add(signature)
            if repeated:
                compact = {"notice": "Identical result already provided in this conversation; reuse it."}
            seen.add(key)
            wire = json.dumps(compact, ensure_ascii=False, separators=(",", ":"))
            diagnostics["tool_responses"].append({
                "tool": name, "original_bytes": len(json.dumps(result, ensure_ascii=False).encode("utf-8")),
                "sent_bytes": len(wire.encode("utf-8")), "duplicate": repeated})
            return wire

        seen = set()
        seen_payloads = set()
        sent_tables = set()
        cached_results = {}
        initial = search_tables_impl(self.explorer, question)
        trace.append({"tool": "search_tables", "input": {"query": question}, "result": initial})
        calls += 1
        first_key = ("search_tables", json.dumps({"query": question, "top_n": 6, "database": None}, sort_keys=True))
        cached_results[first_key] = initial
        initial_wire = project("search_tables", initial, question, first_key)
        messages = [SystemMessage(content=MULTIBASE_PROMPT),
                    HumanMessage(content=question),
                    HumanMessage(content="Resultado de search_tables global (metadata):\n" + initial_wire)]
        for _ in range(self.max_iterations):
            # Count the serialized messages and tool schemas, not the final local schema.
            from langchain_core.utils.function_calling import convert_to_openai_tool
            from langchain_core.messages import convert_to_openai_messages
            payload = {"messages": convert_to_openai_messages(messages),
                       "tools": [convert_to_openai_tool(t) for t in self.tools],
                       "tool_names": [t.name for t in self.tools]}
            size = len(json.dumps(payload, ensure_ascii=False, default=str, separators=(",", ":")).encode("utf-8"))
            estimated = (size + 3) // 4
            record = {"request_bytes_estimated": size, "estimated_input_tokens": estimated,
                      "message_count": len(messages), "tool_calls": calls,
                      "retry_count": 0, "wait_seconds": 0}
            diagnostics["calls"].append(record)
            if estimated > self.context_budget_tokens:
                record["status"] = "budget_blocked"
                return finish({"status": "failed", "tables": [], "reasoning": "",
                               "message": "Estimated provider context budget exceeded; narrow the question."})
            waited = self._pace(estimated)
            record["wait_seconds"] = waited
            diagnostics["wait_seconds"] = round(diagnostics["wait_seconds"] + waited, 3)
            call_start = perf_counter()
            try:
                # Do not auto-retry oversized/rate-limited requests. Retain legacy callable
                # for non-multibase and deterministic test adapters.
                invoke = invoke_with_backoff
                if hasattr(invoke, "retry_with"):
                    from tenacity import stop_after_attempt
                    invoke = invoke.retry_with(stop=stop_after_attempt(1))
                ai_msg = invoke(self.llm, messages)
            except Exception as exc:
                status = getattr(exc, "status_code", None)
                body = getattr(exc, "body", None)
                if isinstance(body, dict):
                    body = body.get("error", body)
                    if isinstance(body, dict):
                        body = body.get("message", type(exc).__name__)
                detail = str(body if body is not None else exc)
                # Redact keys, bearer credentials, and configured secrets. No request/headers.
                for secret in (os.getenv("GROQ_API_KEY"),):
                    if secret:
                        detail = detail.replace(secret, "[REDACTED]")
                detail = re.sub(r"(?i)(bearer\s+|api[_-]?key[=: ]+)[\w.-]+", "[REDACTED]", detail)
                detail = re.sub(r"gsk_[\w-]+", "[REDACTED]", detail)
                self._tpm_window.append((self._clock(), estimated))
                record.update(status="provider_error", http_status=status, provider_message=detail[:1200],
                              elapsed_seconds=round(perf_counter()-call_start, 3))
                diagnostics["elapsed_seconds"] = round(perf_counter()-started, 3)
                if status == 400:
                    salvaged = _try_salvage_from_error(exc)
                    if salvaged:
                        calls += 1
                        return finish(salvaged)
                    messages.append(HumanMessage(content="Usa solo las cuatro herramientas disponibles."))
                    continue
                raise
            usage = getattr(ai_msg, "usage_metadata", {}) or {}
            record.update(status="ok", elapsed_seconds=round(perf_counter()-call_start, 3),
                          usage={key: usage.get(key, 0) or 0 for key in usage_total})
            for key in usage_total:
                usage_total[key] += record["usage"][key]
            spent = sum(record["usage"].values())
            self._tpm_window.append((self._clock(), spent or estimated))
            messages.append(ai_msg)
            if not ai_msg.tool_calls:
                messages.append(HumanMessage(content="Finaliza mediante deliver_final_tables."))
                continue
            for tc in ai_msg.tool_calls:
                name, args = tc["name"], tc["args"]
                calls += 1
                if name == "deliver_final_tables":
                    return finish(args)
                key_args = ({"top_n": 6, "database": None, **args} if name == "search_tables" else args)
                key = (name, json.dumps(key_args, sort_keys=True))
                if key in cached_results:
                    result = cached_results[key]
                elif name not in self.tools_by_name:
                    result = {"error": "Unknown tool"}
                else:
                    try:
                        result = self.tools_by_name[name].invoke(args)
                    except (ValueError, TypeError) as exc:
                        result = {"error": str(exc)}
                cached_results[key] = result
                trace.append({"tool": name, "input": args, "result": result})
                wire = project(name, result, args.get("query", question), key, args)
                messages.append(ToolMessage(content=wire, tool_call_id=tc["id"]))
        return finish({"status": "failed", "tables": [], "reasoning": "",
                       "message": "Iteration limit reached without a valid final answer."})