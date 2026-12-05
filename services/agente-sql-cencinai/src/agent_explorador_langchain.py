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

import networkx as nx
import sys
import re
from collections import deque
from time import perf_counter, monotonic, sleep
from pathlib import Path
from typing import Literal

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
from src.services.explorer_tools import finalize_multibase, prepare_multibase_context, compact_selection_context
from src.services.explorer_tools import _relation_id, _stable_id, assemble_selected_columns, validate_column_uses
from pydantic import BaseModel, Field


class ColumnUse(BaseModel):
    """One catalog column the question needs; JOIN keys are added by Python."""
    table: str = Field(description="Entidad calificada del contexto (base.esquema.tabla)")
    column: str = Field(description="Nombre exacto de una columna listada para esa entidad")
    role: Literal["requested", "filter_group", "count_unit"] = Field(
        description="requested: dato solicitado; filter_group: filtro, agrupación o restricción; "
                    "count_unit: identifica la unidad que se cuenta")



def build_tools(explorer):
    """Wraps the already-tuned retrieval tool as LangChain tools."""

    if getattr(explorer, "multibase", False):
        @tool
        def select_context(status: Literal["ready", "clarification", "unsupported", "refine"], reasoning: str = "",
                           tables: list[str] | None = None, relation_ids: list[str] | None = None,
                           path_ids: list[str] | None = None, message: str = "",
                           refinement_queries: list[str] | None = None, keep_tables: list[str] | None = None,
                           refinement_database: Literal["SIA_CENCINAI", "SIDINACC_LOCAL"] | None = None,
                           columns_used: list[ColumnUse] | None = None) -> str:
            """Única entrega estructurada. tables: entidades calificadas del contexto; relation_ids/path_ids: solo ids del contexto.
            columns_used: columnas que la consulta necesita, por entidad y rol; no incluyas claves de JOIN.
            No-ready: tables, relation_ids, path_ids y columns_used vacíos y message breve. refine solo cuando se ofrezca."""
            return "Selection received; deterministic finalization follows."

        return [select_context]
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


MULTIBASE_PROMPT = """Eres el selector semántico de contexto para dos bases sintéticas.
SIA_CENCINAI contiene procesos operativos de Atención Interdisciplinaria.
SIDINACC_LOCAL contiene información institucional, no expedientes operativos SIA.
El sistema ya recuperó localmente: entidades candidatas de la búsqueda global
(role=candidate), relaciones directas verificadas entre ellas y caminos candidatos con
entidades intermedias (role=intermediate). Cada relación tiene relation_id; cada camino,
path_id y relationship_ids por tramo. columns muestra las columnas más relevantes con su
descripción y other_columns el nombre de todas las demás columnas de la entidad.
Responde una sola vez con select_context.
Selección:
- Incluye únicamente las entidades indispensables. No uses ambas bases si una basta.
- tables declara todas las entidades necesarias. relation_ids y path_ids solo las conectan:
  Python descarta relaciones hacia entidades no declaradas que no estén entre ellas.
- columns_used: para cada entidad declarada, las columnas exactas que la consulta usa, con
  rol requested (dato solicitado o proyectado), filter_group (filtro, agrupación o
  restricción, incluida la existencia en otra entidad) o count_unit (identifica la unidad
  que se cuenta). Usa solo nombres listados en columns u other_columns. No incluyas
  claves de JOIN: Python las agrega desde las relaciones. Una entidad declarada sin
  columnas y que no conecte otras entidades se descarta.
- Conecta entidades con relation_ids o path_ids del contexto. Python construye los JOIN
  desde el grafo local: no escribas condiciones JOIN ni SQL. Las intermedias de un path_id
  se incorporan automáticamente.
- Código frente a descripción de catálogo: si se pide un código o identificador y la entidad
  principal ya contiene esa columna, no agregues la tabla de catálogo; agrégala solo si se
  pide su descripción, nombre o etiqueta.
- Distingue información institucional actual y snapshots operativos, y respeta la vía
  solicitada (por ejemplo, establecimiento registrado frente a domicilio).
- Los caminos son candidatos, no garantía de corrección semántica: verifica granularidad,
  cardinalidad, vigencia y reglas.
- No inventes tablas, columnas, relaciones, valores ni reglas. No decidas prioridad
  profesional ni extrapoles reglas provisionales.
Estados:
- ready: tu tarea NO es obtener valores de filas ni calcular resultados: los datos se
  consultarán en una fase posterior. Si existe esquema suficiente para formular la
  consulta, entrega ready aunque no puedas ejecutar el conteo ni acceder a las filas.
- clarification: ambigüedad material; message contiene la pregunta.
- unsupported significa exclusivamente que las entidades/campos necesarios no existen
  en el catálogo, no que no puedas ejecutar SQL. Un contexto inicial incompleto no es
  motivo de unsupported: usa refine si está disponible.
- refine: solo si se ofrece; pide entidades faltantes con refinement_queries breves.
  Cada consulta describe en lenguaje natural un concepto faltante (por ejemplo, el nombre
  del objeto de negocio), nunca SQL ni nombres de tablas supuestos. Usa refinement_database
  solo si la pregunta nombra explícitamente esa base; si dudas, omítelo.
Los estados no-ready requieren tables=[], relation_ids=[], path_ids=[], columns_used=[] y un
mensaje breve.
Máximo ocho entidades con intermediarias.
La semántica histórica a continuación SOLO corresponde a SIDINACC; no la apliques a
estados operativos SIA documentados. Usa las reglas de cada entidad recuperada.
""" + RULES

class AgentExplorerLC:
    def __init__(self, explorer, provider="groq", model_name="openai/gpt-oss-120b", max_iterations=8, context_budget_tokens=None):
        self.explorer = explorer
        self.tools = build_tools(explorer)
        self.tools_by_name = {t.name: t for t in self.tools}
        if getattr(explorer, "multibase", False):
            # One forced structured tool call per request; no provider-side retries.
            self.llm = build_llm(provider, model_name, max_retries=0).bind_tools(self.tools, tool_choice="required")
        else:
            self.llm = build_llm(provider, model_name).bind_tools(self.tools)
        self.max_iterations = max_iterations
        # Multibase: main selection plus at most one refinement/recovery call.
        self.max_llm_calls = 2
        self.max_refined_candidates = 10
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
        """Deterministic local retrieval, one structured LLM selection, deterministic finalization.

        At most self.max_llm_calls real provider calls: the main selection plus one
        optional refinement (or one recovery from a malformed tool call).
        """
        started = perf_counter()
        usage_total = {"input_tokens": 0, "output_tokens": 0}
        trace = []
        diagnostics = {"llm_calls": 0, "calls": [], "contexts": [], "usage": usage_total,
                       "budget_estimated_input_tokens": self.context_budget_tokens,
                       "estimation_method": "ceil(UTF-8 bytes / 4); heuristic calibrated on live Groq usage (real/estimate 0.81-0.90), not provider tokenizer",
                       "automatic_retries": 0, "refinement_used": False,
                       "wait_seconds": 0.0, "llm_seconds": 0.0, "local_seconds": 0.0}
        self.last_diagnostics = diagnostics

        def local(seconds):
            diagnostics["local_seconds"] = round(diagnostics["local_seconds"] + seconds, 3)

        def finish(args):
            mark = perf_counter()
            result = finalize_multibase(self.explorer, args, trace)
            ready = result["status"] == "ready"
            # Complementary output for the future generator; the explorer contract is unchanged.
            result["columns_used"] = assemble_selected_columns(result, args.get("column_uses", [])) if ready else {}
            result["column_selection"] = {"invalid": args.get("column_invalid", []),
                                          "dropped_entities": args.get("dropped_entities", [])}
            local(perf_counter() - mark)
            diagnostics["elapsed_seconds"] = round(perf_counter() - started, 3)
            return dict(result, tool_calls=diagnostics["llm_calls"], llm_calls=diagnostics["llm_calls"],
                        usage=usage_total, trace=trace, diagnostics=diagnostics)

        def prepare(hits):
            mark = perf_counter()
            context = prepare_multibase_context(self.explorer, hits)
            local(perf_counter() - mark)
            return context

        mark = perf_counter()
        hits = search_tables_impl(self.explorer, question)
        trace.append({"tool": "search_tables", "input": {"query": question}, "result": hits})
        local(perf_counter() - mark)
        context = prepare(hits)
        refinement_offered = True
        note = ""
        from langchain_core.utils.function_calling import convert_to_openai_tool
        from langchain_core.messages import convert_to_openai_messages
        tool_schemas = [convert_to_openai_tool(t) for t in self.tools]
        recorded = False
        while diagnostics["llm_calls"] < self.max_llm_calls:
            # Fit the request to the configured budget by dropping lowest-priority
            # candidate paths; never truncate entity or relationship metadata.
            mark = perf_counter()
            for max_paths in range(len(context["paths"]), -1, -1):
                compact = compact_selection_context(self.explorer, context, question, max_paths)
                wire = json.dumps(compact, ensure_ascii=False, separators=(",", ":"))
                messages = [SystemMessage(content=MULTIBASE_PROMPT),
                            HumanMessage(content=self._selection_message(question, wire, refinement_offered, note))]
                payload = {"messages": convert_to_openai_messages(messages), "tools": tool_schemas}
                size = len(json.dumps(payload, ensure_ascii=False, default=str, separators=(",", ":")).encode("utf-8"))
                estimated = (size + 3) // 4
                if estimated <= self.context_budget_tokens:
                    break
            local(perf_counter() - mark)
            if not recorded:
                recorded = True
                sent_paths = context["paths"][:max_paths]
                # Only what was actually offered to the model counts as recovered.
                trace.append({"tool": "prepare_context",
                              "input": {"candidates": context["tables"]},
                              "result": {"relationships": context["relationships"], "paths": sent_paths,
                                         "intermediates": [e["table"] for e in compact["entities"]
                                                           if e["role"] == "intermediate"]}})
                diagnostics["contexts"].append({
                    "candidates": len(context["tables"]), "relationships": len(context["relationships"]),
                    "paths_found": len(context["paths"]), "paths_sent": len(sent_paths),
                    "intermediates": len(trace[-1]["result"]["intermediates"]),
                    "sent_bytes": len(wire.encode("utf-8"))})
            record = {"purpose": "refinement" if diagnostics["refinement_used"] else "selection",
                      "request_bytes_estimated": size, "estimated_input_tokens": estimated,
                      "message_count": len(messages), "retry_count": 0, "wait_seconds": 0}
            diagnostics["calls"].append(record)
            if estimated > self.context_budget_tokens:
                record["status"] = "budget_blocked"
                return finish({"status": "failed", "tables": [], "reasoning": "",
                               "message": "Estimated provider context budget exceeded; narrow the question."})
            waited = self._pace(estimated)
            record["wait_seconds"] = waited
            diagnostics["wait_seconds"] = round(diagnostics["wait_seconds"] + waited, 3)
            call_start = perf_counter()
            diagnostics["llm_calls"] += 1
            try:
                # No automatic retry of oversized or rate-limited requests.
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
                elapsed = round(perf_counter() - call_start, 3)
                diagnostics["llm_seconds"] = round(diagnostics["llm_seconds"] + elapsed, 3)
                record.update(status="provider_error", http_status=status, provider_message=detail[:1200],
                              elapsed_seconds=elapsed)
                diagnostics["elapsed_seconds"] = round(perf_counter() - started, 3)
                if status == 400:
                    salvaged = _try_salvage_from_error(exc)
                    if salvaged:
                        return finish(self._final_args(salvaged, trace))
                    note = "Tu respuesta anterior fue rechazada: responde exclusivamente con la herramienta select_context."
                    continue
                raise
            elapsed = round(perf_counter() - call_start, 3)
            diagnostics["llm_seconds"] = round(diagnostics["llm_seconds"] + elapsed, 3)
            usage = getattr(ai_msg, "usage_metadata", {}) or {}
            record.update(status="ok", elapsed_seconds=elapsed,
                          usage={key: usage.get(key, 0) or 0 for key in usage_total})
            for key in usage_total:
                usage_total[key] += record["usage"][key]
            spent = sum(record["usage"].values())
            self._tpm_window.append((self._clock(), spent or estimated))
            selection = next((tc["args"] for tc in (ai_msg.tool_calls or [])
                              if tc["name"] == "select_context"), None)
            record["selection"] = selection  # raw model output, for auditing
            if not isinstance(selection, dict):
                record["status"] = "no_selection"
                note = "Responde exclusivamente con la herramienta select_context."
                continue
            if selection.get("status") == "refine":
                if not refinement_offered:
                    return finish({"status": "failed", "tables": [], "reasoning": selection.get("reasoning", "") or "",
                                   "message": "Insufficient retrieved context after the single refinement; "
                                              "rephrase the question or name the required entities."})
                mark = perf_counter()
                refined = self._refine(selection, context, trace)
                local(perf_counter() - mark)
                if refined is None:
                    return finish({"status": "failed", "tables": [], "reasoning": selection.get("reasoning", "") or "",
                                   "message": "Refinement requested without a usable search query."})
                context = prepare(refined[0])
                context["brief_tables"] = refined[1]
                recorded = False
                refinement_offered = False
                diagnostics["refinement_used"] = True
                note = ""
                continue
            return finish(self._final_args(selection, trace))
        return finish({"status": "failed", "tables": [], "reasoning": "",
                       "message": "No valid structured selection within the LLM call limit."})

    @staticmethod
    def _selection_message(question, wire, refinement_offered, note):
        parts = ["Pregunta: " + question,
                 "Contexto candidato recuperado localmente (JSON): " + wire]
        if refinement_offered:
            parts.append("Si falta una entidad necesaria puedes usar status=refine una sola vez, con "
                         "refinement_queries (1-3 conceptos en lenguaje natural, sin SQL) y keep_tables "
                         "(candidatas a conservar).")
        else:
            parts.append("El refinamiento ya se utilizó: no uses refine; decide ready, clarification o unsupported.")
        if note:
            parts.append(note)
        return "\n\n".join(parts)

    def _refine(self, selection, context, trace):
        """One local refinement that adds candidates and never discards retrieved anchors.

        Priority order: candidates the model asked to keep, new search hits, then the
        remaining earlier candidates (sent in brief form). keep_tables only orders and
        abbreviates; a model omission can no longer remove an entity needed to connect
        the new hits.
        """
        queries = [q.strip() for q in (selection.get("refinement_queries") or [])
                   if isinstance(q, str) and q.strip()][:3]
        if not queries:
            return None
        database = selection.get("refinement_database")
        keep = selection.get("keep_tables")
        current = {h["table"]: h for h in context["candidates"]}
        kept = [t for t in dict.fromkeys(keep) if t in current] if isinstance(keep, list) else []
        hits = [current[t] for t in kept]
        for query in queries:
            try:
                found = search_tables_impl(self.explorer, query, 4, database)
            except ValueError:
                found = search_tables_impl(self.explorer, query, 4)
            trace.append({"tool": "search_tables", "input": {"query": query, "top_n": 4, "database": database},
                          "result": found})
            hits.extend(h for h in found if h["table"] not in {x["table"] for x in hits})
        previous = [h for t, h in current.items() if t not in {x["table"] for x in hits}]
        hits = (hits + previous)[:self.max_refined_candidates]
        brief = {h["table"] for h in previous} if kept else set()
        return hits, brief

    def _final_args(self, selection, trace):
        """Map the structured selection to the finalization contract.

        columns_used (validated against the catalog and the offered entities) decides
        which declared entities contribute: an entity with at least one requested,
        filter_group or count_unit column contributes; a declared entity without columns
        is kept only if it lies between contributing entities. Without valid
        columns_used, tables is authoritative (previous behaviour). Selected
        relation_ids and path_ids only connect them: Python keeps an undeclared
        entity solely when it lies between declared ones (leaf pruning on the
        selected, recovered subgraph). Offered relationships among the kept
        entities complete the connection; a pair keeps the model's chosen
        relationship(s), otherwise all recovered alternatives. Unknown or
        unoffered identifiers are passed through so the finalization gate rejects them.
        """
        status = selection.get("status", "ready")
        reasoning = selection.get("reasoning") or ""
        message = selection.get("message") or ""
        if not isinstance(reasoning, str) or not isinstance(message, str):
            return {"status": "failed", "tables": [], "reasoning": "", "message": "Invalid selection explanation"}
        if status != "ready":
            return {"status": status, "tables": [], "reasoning": reasoning,
                    "message": message.strip() or reasoning.strip()}
        tables = selection.get("tables") or []
        relation_ids = selection.get("relation_ids") or []
        path_ids = selection.get("path_ids") or []
        if not all(isinstance(x, list) for x in (tables, relation_ids, path_ids)) or not all(
                isinstance(i, str) for i in [*tables, *relation_ids, *path_ids]):
            return {"status": "failed", "tables": [], "reasoning": reasoning, "message": "Invalid structured selection"}
        offered_relations, offered_paths = {}, {}
        for call in trace:
            if call["tool"] == "prepare_context":
                for relation in call["result"]["relationships"]:
                    offered_relations[_relation_id(relation)] = relation
                for path in call["result"]["paths"]:
                    offered_paths[_stable_id("path_", path["nodes"])] = path
                    for segment in path["segments"]:
                        for relation in segment["relationships"]:
                            offered_relations[_relation_id(relation)] = relation
        offered_entities = set()
        for call in trace:
            if call["tool"] == "prepare_context":
                offered_entities.update(call["input"]["candidates"])
                offered_entities.update(call["result"].get("intermediates", []))
        column_uses, column_invalid = validate_column_uses(
            self.explorer.graph, selection.get("columns_used") if isinstance(selection.get("columns_used"), list)
            else [], offered_entities)
        listed = list(dict.fromkeys(tables))
        if column_uses:
            contributing = list(dict.fromkeys(use["table"] for use in column_uses))
            declared = [t for t in listed if t in contributing] + [t for t in contributing if t not in listed]
        else:
            declared = listed
        unknown_relations = [i for i in relation_ids if i not in offered_relations]
        unknown_paths = [i for i in path_ids if i not in offered_paths]
        chosen = {i for i in relation_ids if i in offered_relations}
        paths = [offered_paths[i] for i in dict.fromkeys(path_ids) if i in offered_paths]

        def pair(relation):
            return frozenset((relation["from_table"], relation["to_table"]))

        selected = {}                      # node pair -> relationship ids
        order = list(declared)
        for identifier in sorted(chosen):
            relation = offered_relations[identifier]
            selected.setdefault(pair(relation), set()).add(identifier)
            order += [relation["from_table"], relation["to_table"]]
        for path in paths:
            order += path["nodes"]
            for segment in path["segments"]:
                ids = {_relation_id(r) for r in segment["relationships"]}
                key = frozenset((segment["from_node"], segment["to_node"]))
                selected.setdefault(key, set()).update(ids & chosen or ids)
        nodes = set(order)
        completing = {}                    # offered pairs the model did not choose explicitly
        for identifier, relation in offered_relations.items():
            key = pair(relation)
            if len(key) == 2 and key <= nodes and key not in selected:
                completing.setdefault(key, set()).add(identifier)
        edges = {**completing, **selected}
        graph = nx.Graph()
        graph.add_nodes_from(nodes)
        graph.add_edges_from(tuple(key) for key in edges if len(key) == 2)
        pruned = True
        while pruned:
            leaves = [n for n in graph if n not in declared and graph.degree(n) <= 1]
            graph.remove_nodes_from(leaves)
            pruned = bool(leaves)
        kept = set(graph)
        final_tables = list(dict.fromkeys(n for n in order if n in kept or n in declared))
        join_paths = []
        for path in paths:
            positions = [i for i, n in enumerate(path["nodes"]) if n in kept]
            if len(positions) >= 2 and positions == list(range(positions[0], positions[-1] + 1)):
                join_paths.append(path["nodes"][positions[0]:positions[-1] + 1])
        final_ids = None
        if relation_ids:
            final_ids = set()
            for key, ids in edges.items():
                if len(key) == 2 and key <= kept:
                    final_ids |= ids
            final_ids = sorted(final_ids) + unknown_relations
        return {"status": "ready", "tables": final_tables, "reasoning": reasoning, "message": message,
                "relation_ids": final_ids or None, "join_paths": join_paths,
                "path_ids": unknown_paths or None, "column_uses": column_uses,
                "column_invalid": column_invalid,
                "dropped_entities": [t for t in listed if t not in final_tables]}
