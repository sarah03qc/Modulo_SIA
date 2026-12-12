"""Multibase chatbot pipeline (Paso 6): approved configuration of the experimental stage.

  1. question validation          (input bounds; no LLM)
  2. context                      FullSchemaProvider: architecture A, built once at start-up
  3. SQL generator                SQLQueryGeneratorAgent, prompt 5.4.1 + semantic overlay
  4. generate_with_autocorrection one correction at most, only for recoverable diagnostics
  5. multibase executor           execute_multibase_query: validates again, read-only checks
                                  on both databases, bounded fetch
  6. presentation                 ResponseComposer, grounded only in the executed result

Paso 7.3.1 (authorization): run(question, authorization) requires an AuthorizationContext
verified from the Node.js backend (src/authorization/contract.py). The generator sees only the
profile's entities and columns; every attempt is diagnosed with the authorization-aware validator
(never auto-corrected on authorization); the final SQL is analyzed and rewritten so that every
table instance is a protected source of the user scope; only that sealed GuardedQuery reaches the
executor; label lookups take the same path; personal or sensitive results are never sent to the
synthesis model; each request leaves one audit event.

No explorer, no retriever and no embedding model on this path. The historical single-base
flow (src/query_pipeline.py) is untouched and separate.

Everything reusable (verified graph, semantic knowledge, overlay, context, generator,
composer) is loaded and verified once in from_config(); run() handles one question and returns a
ChatResponse (src/chat_contract.py). Rejected SQL is never executed and never returned.

Paso 8.1 (conversational memory): run(question, authorization, memory) may receive the bounded memory
that Node selected for this conversation (src/conversation_memory.py), already bound to the signed
context. It is rendered within a token budget into the SAME generation call, which also declares the
interaction type and the autonomous question it answered; no other model call is added. Every turn is
generated, validated, authorized and executed again; the memory never authorizes anything. The
response carries a proposal for Node: a new state only after a successful execution, derived from
the executed SQL tree and the non-contradicted declaration (never from the answer text).
"""
import hashlib
import re
import threading
import time
import unicodedata

from src.chat_contract import Autocorrection, ChatResponse, ComponentUsage, TableResult
from src.response_composer import RESPONSE_PROMPT_VERSION, WRITE_MESSAGE
from src.inference import InferenceConfig
from src.sql_autocorrection import AutocorrectionConfig, controlled_error, generate_with_autocorrection

MAX_QUESTION_CHARS = 2000
MODEL_FORMAT_ERRORS = ("El modelo no usó la herramienta entregar_sql", "El modelo no entregó SQL ni error")
# Paso 7.1: requests to change data are answered without calling the generator (imperative verbs
# at the start of the request), and generator abstentions that cite write operations get the same
# friendly explanation. Neither replaces the validator, which still blocks any write SQL.
# Paso 7.2.1: also plural and quantified objects ("Cierra todos los casos", "Registra dos referencias").
_WRITE_OBJECT = (r"(?:(?:todos|todas)\s+(?:los|las)\s+|(?:el|la|los|las|un|una|unos|unas|este|esta|estos|estas|ese|esa|esos|esas)\s+"
                 r"|(?:\d+|dos|tres|cuatro|cinco|varios|varias)\s+)?(?:\w+\s+)?"
                 r"(?:casos?|expedientes?|registros?|referencias?|personas?|atenci[oó]n|atenciones|sesi[oó]n|sesiones|"
                 r"valoraci[oó]n|valoraciones|planes|plan|familias?|cierres?|ni[nñ]os?|ni[nñ]as?)\b")
WRITE_REQUEST = re.compile(r"^\s*(?:por favor[,\s]+)?(?:elimin|borr|actualiz|modific|insert|anul|desactiv)[a-záéíóú]*\b"
                           r"|^\s*(?:por favor[,\s]+)?(?:cierra|cierren|cerrar|registra|registren|registrar|crea|creen|crear|"
                           r"reabre|reabrir|reactiva|reactivar|archiva|archivar|asigna|asignar|traslada|trasladar)\s+" + _WRITE_OBJECT, re.I)
WRITE_TEXT = re.compile(r"\b(DELETE|INSERT|UPDATE|MERGE|DROP|eliminaci[oó]n|escritura|modificaci[oó]n de (datos|registros)|"
                        r"solo lectura|solo se permiten consultas)\b", re.I)
# Paso 8.1: contextual write requests ("Ahora ciérralos todos", "y bórralas"): enclitic pronouns after a connector.
CONTEXTUAL_WRITE = re.compile(r"^\s*(?:(?:y|e|ahora|entonces|luego|tambi[eé]n|por favor)[,\s]+)*"
                              r"(?:ci[eé]rr|cerr|b[oó]rr|elim[ií]n|actual[ií]z|modif[ií]c|an[uú]l|desact[ií]v|reabr|re[aá]br|arch[ií]v|"
                              r"as[ií]gn|trasl[aá]d|registr|cr[eé])[a-záéíóú]*?(?:los|las|lo|la|les)\b", re.I)
# Paso 8.1: a question that only points to a previous result ("¿Y esos por región?") cannot be resolved without
# conversation memory; it is clarified deterministically instead of guessing a population (no model call).
DANGLING_REFERENCE = re.compile(r"^(?:y|e|ahora|tambien|entonces)?\s*(?:(?:cuant[oa]s|cual(?:es)?|que)\s+de\s+)?"
                                r"(?:esos|esas|ellos|ellas|aquellos|aquellas|los anteriores|las anteriores|el primero|la primera|"
                                r"el anterior|la anterior|lo mismo)\b|^(?:volve|volver|regresa|regresar|vuelve)\s+a\s+la\s+consulta\b")
DANGLING_MESSAGE = ("No hay una consulta anterior en esta conversación a la que pueda referirse la pregunta. "
                    "Escribe la pregunta completa, por ejemplo: ¿cuántos casos activos hay por región?")
CLARIFICATION_HINT = re.compile(r"ambig|aclar|precis|especifi|indique|indica |a qué te refieres|cuál de|qué tipo de", re.I)

MESSAGES = {
    "empty": "Escribe una pregunta sobre los datos de SIA-CENCINAI o SIDINACC.",
    "too_long": f"La pregunta es demasiado larga; resúmela en un máximo de {MAX_QUESTION_CHARS} caracteres.",
    "provider": "El servicio de modelos no respondió. No se ejecutó ninguna consulta; intenta de nuevo en unos momentos.",
    "model_format": "El modelo no entregó una consulta en el formato esperado. No se ejecutó ninguna consulta; intenta reformular la pregunta.",
    "security": "Por seguridad, este asistente solo ejecuta consultas de lectura; la consulta generada no cumplía esas políticas y no se ejecutó.",
    "internal": "No fue posible verificar la consulta generada, así que no se ejecutó. Intenta reformular la pregunta.",
    "unbuildable": "No se pudo construir una consulta válida con las relaciones autorizadas; no se ejecutó ninguna consulta.",
    "database": "La consulta autorizada no pudo ejecutarse en SQL Server. No hay resultados que mostrar.",
    "configuration": "La conexión de solo lectura no está configurada correctamente. Revisa el diagnóstico de configuración.",
    "unexpected": "No se pudo completar la consulta por un error inesperado. No hay resultados que mostrar.",
    "context_invalid": "No se pudo verificar la autorización de esta consulta. Vuelve a intentarlo desde SIA; "
                       "no se ejecutó ninguna consulta.",
}
# Paso 7.3.1: only the user's own scope is named; nothing is said about other units.
OUT_OF_SCOPE_MESSAGE = ("La información solicitada está fuera de su ámbito autorizado ({ambito}). "
                        "No se ejecutó ninguna consulta.")
SCOPE_EMPTY_NOTE = ("No hay registros que cumplan la consulta dentro de su ámbito autorizado ({ambito}). "
                    "Este resultado no indica si existen registros fuera de ese ámbito.")


MATERIAL = {"unidad", "filtros", "periodo"}
SHAPE_WARNINGS = {
    "RANKING_SHAPE": "La consulta no aplicó el ranking pedido; el resultado puede incluir más o menos elementos de los solicitados.",
    "DISTRIBUTION_SHAPE": "La consulta devolvió registros individuales en lugar de una distribución agrupada.",
    "PERSONAL_IDENTIFIER": "La consulta incluye identificadores personales que no se pidieron.",
}


def transparency_notes(interpretation, shape_problem):
    """Visible notes, apart from the verified result (Paso 7.2.1): the declared reading of the
    query and its assumptions (claims of the model, not institutional facts) and warnings for
    contradictions or an unmet query shape."""
    notes = []
    if interpretation:
        declared = interpretation["declared"]
        contradicted = [a for a in interpretation["contradicted"] if a in MATERIAL]
        if contradicted:
            names = {"unidad": "la unidad contada", "filtros": "los filtros", "periodo": "el período"}
            notes.append({"kind": "advertencia", "text": "La interpretación declarada no coincide con la consulta ejecutada en "
                          + " y ".join(names[a] for a in contradicted) + ". Verifica la cifra antes de usarla."})
        elif declared.get("supuestos"):
            parts = [p for p in (declared.get("unidad"), declared.get("poblacion")) if p]
            if declared.get("periodo"):
                parts.append("período: " + declared["periodo"])
            if parts:
                notes.append({"kind": "interpretacion", "text": "; ".join(parts)})
            notes += [{"kind": "supuesto", "text": s} for s in declared["supuestos"][:3]]
    if shape_problem and shape_problem.get("code") in SHAPE_WARNINGS:
        notes.append({"kind": "advertencia", "text": SHAPE_WARNINGS[shape_problem["code"]]})
    return notes


class PipelineInitError(RuntimeError):
    """Start-up verification failed; message is safe to show."""


def provider_code(exc):
    """Provider error code only (for example 'tool_use_failed'); never the message body, which can
    echo prompt or data fragments (Paso 7.2.1)."""
    body = getattr(exc, "body", None)
    if isinstance(body, dict):
        error = body.get("error", body)
        if isinstance(error, dict) and isinstance(error.get("code"), str):
            return error["code"][:60]
    match = re.search(r"'code':\s*'([a-z_]{3,60})'", str(exc))
    return match.group(1) if match else None


class RecordingLLM:
    """Per-call latency, tokens and provider errors of the wrapped chat model, by phase."""

    def __init__(self, llm):
        self.llm, self.phase, self.calls = llm, "generacion", []

    def invoke(self, messages, *args, **kwargs):
        started = time.perf_counter()
        call = {"phase": self.phase}
        try:
            response = self.llm.invoke(messages, *args, **kwargs)
        except Exception as exc:
            call.update(seconds=round(time.perf_counter() - started, 3), error=type(exc).__name__,
                        http_status=getattr(exc, "status_code", None), provider_code=provider_code(exc))
            self.calls.append(call)
            raise
        meta = getattr(response, "usage_metadata", None) or {}
        call.update(seconds=round(time.perf_counter() - started, 3), input_tokens=meta.get("input_tokens", 0) or 0,
                    output_tokens=meta.get("output_tokens", 0) or 0)
        self.calls.append(call)
        return response

    def __getattr__(self, name):
        return getattr(self.llm, name)


class _PhasedGenerator:
    """Marks which phase each model call belongs to; behaviour of the generator is unchanged.
    Paso 8.1: on a turn with memory it passes the rendered memory to the generation and to the single
    correction, and lets the turn observe the declared interaction and resolved question."""

    def __init__(self, generator, recorder):
        self.generator, self.recorder = generator, recorder
        self.memory_text, self.turn = None, None

    def generate_from_context(self, question, context):
        self.recorder.phase = "generacion"
        if self.memory_text:
            result = self.generator.generate_from_context(question, context, memory_text=self.memory_text)
        else:
            result = self.generator.generate_from_context(question, context)
        if self.turn is not None:
            self.turn.observe(result)
        return result

    def correct_from_diagnostic(self, *args, **kwargs):
        self.recorder.phase = "correccion"
        if self.memory_text:
            kwargs.update(memory_text=self.memory_text, resolved=self.turn.resolved if self.turn else None)
        result = self.generator.correct_from_diagnostic(*args, **kwargs)
        if self.turn is not None and self.memory_text:
            self.turn.observe(result, correction=True)
        return result


class _Turn:
    """Contextual reading of one turn (Paso 8.1). Without memory it is the question itself."""

    def __init__(self, question, shape, contextual):
        self.question, self.resolved, self.interaction = question, question, "independiente"
        self.shape, self.contextual = shape, contextual

    def observe(self, result, correction=False):
        from src.conversation_memory import clean, normalize_interaction
        if not self.contextual or not isinstance(result, dict):
            return
        resolved = clean(result.get("resolved_question"), 400)
        if correction and not resolved:
            return
        if result.get("interaction") or not correction:
            self.interaction = normalize_interaction(result.get("interaction"))
        if resolved:
            self.resolved = resolved
        if self.shape is not None and self.resolved != self.question:
            # Shape intentions (ranking, distribution, detail) follow the resolved question
            from src.query_shape import intent
            self.shape.spec = intent(self.resolved)


def normalize_question(question):
    """Strip control characters and redundant whitespace; returns (text, problem)."""
    text = "".join(ch for ch in unicodedata.normalize("NFC", question or "")
                   if unicodedata.category(ch)[0] != "C" or ch in "\n\t")
    text = re.sub(r"\s+", " ", text).strip()
    if not text:
        return text, "empty"
    if len(text) > MAX_QUESTION_CHARS:
        return text, "too_long"
    if WRITE_REQUEST.search(text) or CONTEXTUAL_WRITE.search(text):
        return text, "write"
    return text, None


def sources_from_tree(tree, context):
    """Qualified context tables read by the executed SQL (CTE names excluded)."""
    from sqlglot import exp
    canonical = {name.casefold(): name for name in context.entities}
    found = []
    for table in tree.find_all(exp.Table):
        name = f"{table.catalog}.{table.db}.{table.name}".casefold()
        if name in canonical and canonical[name] not in found:
            found.append(canonical[name])
    return sorted(found)


class MultibasePipeline:
    def __init__(self, *, context, generator, composer, config=None, autocorrection=None, execute=None,
                 max_rows=None, info=None, audit=None):
        from src.db import limits
        self.config = config or InferenceConfig()
        self.context, self.composer = context, composer
        self.autocorrection = autocorrection or AutocorrectionConfig(enabled=self.config.autocorrection)
        self.recorder = RecordingLLM(generator.llm)
        generator.llm = self.recorder
        self.generator = _PhasedGenerator(generator, self.recorder)
        if execute is None:
            # Paso 7.3.1: the default executor only accepts sealed GuardedQuery objects
            from src.agent_ejecutor import execute_guarded_query as execute
        self.execute = execute
        if audit is None:
            from src.authorization.audit import NullAudit
            audit = NullAudit()
        self.audit = audit
        self._profiles = {}
        self.max_rows = max_rows or limits()[0]
        self.composer.max_rows = self.max_rows
        self.info = info or {}
        self._lock = threading.Lock()      # one request at a time: shared recorder, bounded load

    # ---- start-up ---------------------------------------------------------------------------
    @classmethod
    def from_config(cls, config=None, *, generator=None, synthesis_llm=None, execute=None):
        """Load and verify every reusable component once. generator/synthesis_llm/execute may
        be injected (tests); otherwise they are built from the centralized configuration."""
        started = time.perf_counter()
        config = (config or InferenceConfig.from_env()).validate()
        from scripts.build_full_schema_context import load_verified_graph
        from src import semantic_knowledge, semantic_overlay
        from src.context_providers import FullSchemaProvider
        from src.project_paths import resolve_multibase_artifact_path
        from src.response_composer import ResponseComposer
        try:
            graph = load_verified_graph()               # SHA-256 checked against the manifest
        except FileNotFoundError:
            raise PipelineInitError("Falta el grafo multibase verificado (artifacts/multibase).") from None
        except ValueError:
            raise PipelineInitError("El grafo multibase no coincide con su manifiesto; no se inicia el servicio.") from None
        from src import ambiguity
        from src import catalog_values
        problems = semantic_knowledge.validate(graph) + semantic_overlay.validate(graph) + ambiguity.validate()
        if config.catalog_values and catalog_values.available():
            problems += catalog_values.validate(graph)
        if problems:
            raise PipelineInitError(f"El conocimiento semántico no es coherente con el grafo ({len(problems)} problemas).")
        context = FullSchemaProvider(graph).build("")
        from src.authorization import matrix as authorization_matrix
        try:
            problems = authorization_matrix.validate(context)
        except Exception:
            problems = ["matriz o contrato de Node ilegibles"]
        if problems:
            raise PipelineInitError(f"La matriz de autorización no es coherente con el grafo ({len(problems)} problemas).")
        from src.result_presentation import load_catalogs, validate_catalogs
        problems = validate_catalogs(context)
        if problems:
            raise PipelineInitError(f"El catálogo de etiquetas de presentación no es coherente ({len(problems)} problemas).")
        if generator is None:
            generator = config.build_generator()
        if synthesis_llm is None and config.synthesis_mode != "determinista":
            synthesis_llm = config.build_chat_model("synthesis")
        composer = ResponseComposer(config.synthesis_mode, synthesis_llm, config.synthesis_model)
        graph_bytes = resolve_multibase_artifact_path("graph.pkl").read_bytes()
        info = {"architecture": "A", "strategy": context.strategy, "entities": len(context.entities),
                "relationships": len(context.relationships), "databases": context.databases(),
                "graph_sha256": hashlib.sha256(graph_bytes).hexdigest()[:16],
                "versions": dict(generator.prompt_metadata() if hasattr(generator, "prompt_metadata") else {},
                                 response_prompt=RESPONSE_PROMPT_VERSION, presentation_labels=load_catalogs()[0],
                                 ambiguity_rules=ambiguity.load()[0],
                                 authorization_matrix=authorization_matrix.load()["version"]),
                "inference": config.public_summary(), "init_seconds": round(time.perf_counter() - started, 3)}
        from src.authorization.audit import AuditLog
        return cls(context=context, generator=generator, composer=composer, config=config, execute=execute, info=info,
                   audit=AuditLog.from_env())

    # ---- one question -----------------------------------------------------------------------
    def run(self, question, authorization=None, memory=None):
        """One question under a verified AuthorizationContext (mandatory: without it the answer is
        contexto_invalido and nothing is generated or executed). memory (Paso 8.1): None, or the
        conversation memory of this request (conversation_memory.Memory, or TextualHistory in the
        experiment), already validated and bound to the context by the caller."""
        with self._lock:
            return self._run(question, authorization, memory)

    def _usage(self, phase, attempt):
        calls = [c for c in self.recorder.calls if c["phase"] == phase]
        tokens = (attempt or {}).get("usage") or {}
        tin = tokens.get("input_tokens") or sum(c.get("input_tokens", 0) for c in calls)
        tout = tokens.get("output_tokens") or sum(c.get("output_tokens", 0) for c in calls)
        model = self.config.generator_model
        return ComponentUsage(seconds=(attempt or {}).get("seconds", 0.0), llm_calls=len(calls), input_tokens=tin,
                              output_tokens=tout, model=model if calls else None,
                              cost_usd=self.config.cost(model, tin, tout) if calls else None)

    def _synthesis_usage(self, u):
        return ComponentUsage(seconds=u["seconds"], llm_calls=u["llm_calls"], input_tokens=u["input_tokens"],
                              output_tokens=u["output_tokens"], model=u["model"],
                              cost_usd=self.config.cost(u["model"], u["input_tokens"], u["output_tokens"]) if u["llm_calls"] else None)

    def _profile(self, authorization):
        """Profile (matrix x verified context), cached per scope and capabilities."""
        from src.authorization.matrix import build_profile
        key = authorization.scope_key()
        if key not in self._profiles:
            self._profiles[key] = build_profile(self.context, authorization)
        return self._profiles[key]

    def _guarded_lookup(self, profile):
        """Label lookups (Paso 7.1) through the same authorization path as the main query."""
        from src.authorization.guard import authorize_sql, is_sealed

        def lookup(sql, context, question=None):
            _, _, guarded = authorize_sql(sql, self.context, profile)
            if not is_sealed(guarded):
                raise RuntimeError("unguarded lookup")
            return self.execute(guarded, self.context, None)
        return lookup

    def _run(self, raw_question, authorization, memory=None):
        from src.authorization.contract import ASSISTANT_CAPABILITY, AuthorizationContext
        from src.authorization.guard import MESSAGES as AUTH_MESSAGES, authorize_sql, diagnose_authorized, is_sealed
        from src.services.security_check import SecurityError
        started = time.perf_counter()
        self.recorder.calls = []
        usage, technical = {}, {"pipeline": "multibase", **{k: self.info.get(k) for k in ("architecture", "versions")}}
        state = {"estado": "no_evaluada", "profile": None, "analysis": None, "rows": 0, "empty": False}
        verified = authorization if isinstance(authorization, AuthorizationContext) else None
        question = raw_question or ""
        turn_box = {"turn": None}
        self.generator.memory_text, self.generator.turn = None, None

        def respond(status, message, **kwargs):
            technical["provider_calls"] = list(self.recorder.calls)
            block = self._authorization_block(verified, state, status, technical.get("code"))
            extra = {"request_id": verified.request_id} if verified is not None else {}
            turn = turn_box["turn"]
            memory_out = self._memory_proposal(status, message, technical, turn, state, verified, question)
            response = ChatResponse(status, message, question=question, usage=usage, technical=technical,
                                    authorization=block, total_seconds=round(time.perf_counter() - started, 3),
                                    resolved_question=turn.resolved if turn else None,
                                    interaction=turn.interaction if turn else None, memory=memory_out,
                                    **extra, **kwargs)
            self._audit_response(response, verified, state, raw_question)
            return response

        # ---- 0. verified authorization context (fail closed, before any model call) -------------
        problem_code = None
        if verified is None:
            problem_code = "AUTH_CONTEXT_MISSING"
        elif not verified.bound_to(raw_question or ""):
            problem_code = "AUTH_CONTEXT_MISMATCH"
        elif verified.environment != self.config.environment or (
                verified.origin == "desarrollo" and self.config.environment != "desarrollo"):
            problem_code = "AUTH_CONTEXT_MISMATCH"
        elif not verified.scope_confirmed:
            problem_code = "AUTH_SCOPE_UNCONFIRMED"
        elif not verified.allows(ASSISTANT_CAPABILITY):
            problem_code = "AUTH_CAPABILITY_MISSING"
        if problem_code:
            technical["code"] = problem_code
            state["estado"] = "contexto_invalido"
            return respond("contexto_invalido", MESSAGES["context_invalid"])
        try:
            profile = self._profile(verified)
        except Exception:                               # matrix/profile problem: fail closed
            technical["code"] = "AUTH_POLICY_MISMATCH"
            state["estado"] = "contexto_invalido"
            return respond("contexto_invalido", MESSAGES["context_invalid"])
        state["profile"] = profile

        t = time.perf_counter()
        question, problem = normalize_question(raw_question)
        usage["validacion_pregunta"] = ComponentUsage(seconds=round(time.perf_counter() - t, 4))
        usage["contexto"] = ComponentUsage(seconds=0.0)        # prebuilt once (info.init_seconds)
        if problem == "write":
            technical["code"] = "WRITE_REQUEST"
            return respond("abstencion", WRITE_MESSAGE)
        memory_text = None
        if memory is not None and not problem:
            memory_text = self._render_memory(memory, technical)
        if not problem and self.config.memory and not memory_text:
            from src.ambiguity import normalize
            if DANGLING_REFERENCE.search(re.sub(r"[^\w\s]", " ", normalize(question)).strip()):
                technical["code"] = "CONTEXT_REFERENCE_MISSING"
                return respond("aclaracion", DANGLING_MESSAGE)
        if not problem and self.config.glossary_clarification:
            from src.ambiguity import check as ambiguity_check
            ambiguous = ambiguity_check(question)
            if ambiguous:
                technical.update(code="GLOSSARY_AMBIGUITY", ambiguity_rule=ambiguous["rule"], ambiguity_term=ambiguous["term"])
                return respond("aclaracion", ambiguous["clarification"])
        if problem:
            technical["code"] = f"QUESTION_{problem.upper()}"
            return respond("aclaracion", MESSAGES[problem])

        shape = None
        if self.config.shape_checks:
            from src.query_shape import ShapeCheck
            shape = ShapeCheck(question, self.context)
            technical["shape_intent"] = shape.spec
        turn = _Turn(question, shape, contextual=bool(memory_text))
        turn_box["turn"] = turn
        self.generator.memory_text, self.generator.turn = memory_text, turn
        # RF-107: the generator only sees the profile's entities and columns; every attempt (first and
        # correction) is diagnosed with the authorization-aware validator (on the resolved question, 8.1).
        diagnose = lambda sql, _context, q: diagnose_authorized(sql, self.context, profile, turn.resolved)  # noqa: E731
        try:
            record = generate_with_autocorrection(self.generator, question, profile.context, self.autocorrection,
                                                  shape=shape, diagnose=diagnose)
        finally:
            self.generator.memory_text, self.generator.turn = None, None
        if shape is not None and turn.resolved != question:
            technical["shape_intent"] = shape.spec
        if turn.contextual:
            technical.update(interaction=turn.interaction)
            if turn.resolved != question and (WRITE_REQUEST.search(turn.resolved) or CONTEXTUAL_WRITE.search(turn.resolved)):
                technical["code"] = "WRITE_REQUEST"
                return respond("abstencion", WRITE_MESSAGE)
        usage["generacion"] = self._usage("generacion", record["first"])
        if record["correction"] is not None:
            usage["correccion"] = self._usage("correccion", record["correction"])
        first_diag = record["first"].get("diagnostic") or {}
        final = record["final"]
        auto = Autocorrection(enabled=self.autocorrection.enabled, attempted=record["corrections_attempted"] > 0,
                              recovered=final["status"] in ("valid_after_correction", "valid_after_shape_correction"),
                              first_code=None if first_diag.get("ok", True) else first_diag.get("code"),
                              final_status=final["status"])
        technical.update(final_status=final["status"], first_code=auto.first_code,
                         first_category=None if first_diag.get("ok", True) else first_diag.get("category"))
        provider_failed = any("error" in c for c in self.recorder.calls)

        if not final["valid"]:
            return self._failure(record, final, auto, provider_failed, technical, respond, turn.resolved, usage, state)

        sql = final["sql"]
        # ---- deterministic authorization of the final SQL, then the protected rewrite ------------
        try:
            tree, analysis, guarded = authorize_sql(sql, self.context, profile, question)
            if not is_sealed(guarded):
                raise SecurityError(AUTH_MESSAGES["UNGUARDED_QUERY"], "UNGUARDED_QUERY")
        except SecurityError as exc:
            technical.update(code=exc.code, category=exc.category)
            return self._authorization_failure(exc, auto, respond, state)
        state.update(estado="concedida", analysis=analysis)
        technical["authorization"] = {"matrix": profile.matrix_version, "level": verified.level,
                                      "scope_sha256": verified.scope_sha256(), "entities": list(analysis.entities),
                                      "guard_instances": len(guarded.plan),
                                      "guarded_sha256": hashlib.sha256(str(guarded).encode("utf-8")).hexdigest()[:16],
                                      "exposed": sorted(analysis.exposed)}
        if self.config.environment == "desarrollo":
            technical["sql_ejecutado"] = str(guarded)
        t = time.perf_counter()
        try:
            result, _ = self.execute(guarded, self.context, question)
        except Exception as exc:                      # nothing is presented as a result
            usage["ejecucion"] = ComponentUsage(seconds=round(time.perf_counter() - t, 3))
            return self._execution_failure(exc, sql, auto, technical, respond, state)
        usage["ejecucion"] = ComponentUsage(seconds=round(time.perf_counter() - t, 3))
        technical["db_elapsed_ms"] = result.get("elapsed_ms")
        state["rows"] = result["row_count"]
        state["empty"] = result["row_count"] == 0

        presentation = {"labels": {}, "lookups": 0, "seconds": 0.0, "errors": [], "skipped": []}
        if self.config.resolve_labels:
            from src.result_presentation import resolve_labels
            try:
                presentation = resolve_labels(result, tree, self.context, self._guarded_lookup(profile), question)
            except Exception as exc:              # display aid only; the answer stays valid
                presentation["errors"] = [{"error": type(exc).__name__}]
        from src.result_presentation import display_table, value_labels
        table = TableResult(columns=result["columns"], rows=result["rows"], row_count=result["row_count"],
                            truncated=result["truncated"], max_rows=self.max_rows, labels=presentation["labels"],
                            value_labels=value_labels(result, skip=presentation["labels"]))
        usage["presentacion"] = ComponentUsage(seconds=presentation["seconds"])
        technical["presentation"] = {"lookups": presentation["lookups"], "errors": presentation["errors"],
                                     "labeled_columns": sorted(presentation["labels"]),
                                     "already_described": presentation.get("skipped", [])}
        from src.interpretation import check as check_interpretation, normalize_declared, summarize
        source = record["correction"] if final["source"] == "correction" else record["first"]
        declared = normalize_declared(source.get("interpretation"))
        interpretation = summarize(declared, check_interpretation(declared, tree, sql)) if declared else None
        first_shape = (record["first"].get("shape") or {}).get("code")
        remaining = (final.get("shape_problem") or {})
        technical["shape"] = {"first": first_shape, "final": remaining.get("code"), "details": remaining.get("details")}
        notes = transparency_notes(interpretation, remaining)
        if state["empty"] and verified.level != "NACIONAL":
            notes.append({"kind": "ambito", "text": SCOPE_EMPTY_NOTE.format(ambito=verified.scope_label())})
        contradicted = bool(interpretation and set(interpretation["contradicted"]) & MATERIAL)
        # Personal (C1) or sensitive (C4) data never reach the synthesis model: deterministic text.
        state["memory_state"] = self._memory_state(turn, interpretation, tree, sql, result, analysis)
        visualization = self._visualization(table, tree, analysis, turn, shape, memory, technical, state)
        # Paso 8.1: the answer is phrased for the resolved question; the history is never sent to the composer
        composed = self.composer.compose(turn.resolved, sql, result, tree, display_table(table), interpretation,
                                         deterministic=contradicted or bool(analysis.exposed))
        u = composed["usage"]
        usage["respuesta"] = self._synthesis_usage(u)
        if composed["grounding"]:
            technical["grounding"] = composed["grounding"]
        sources = sources_from_tree(tree, self.context)
        return respond("exito", composed["answer"], table=table, sources=sources,
                       databases=sorted({s.split(".")[0] for s in sources}), sql=sql, autocorrection=auto,
                       answer_mode=composed["mode"], interpretation=interpretation, notes=notes,
                       visualization=visualization)

    # ---- visualization (Paso 8.2) --------------------------------------------------------------
    def _visualization(self, table, tree, analysis, turn, shape, memory, technical, state):
        """Deterministic chart spec of the executed, authorized result; never a reason to fail the answer."""
        from src.result_presentation import display_table
        from src.visualization import VERSION, build, preference_of
        started = time.perf_counter()
        previous = None
        if memory is not None and getattr(memory, "states", None):
            previous = (memory.states[0].get("presentacion") or {}).get("tipo")
        try:
            spec = build(table=table, display=display_table(table), tree=tree, exposed=self._chart_exposure(tree, analysis),
                         question=turn.question, resolved=turn.resolved, shape_spec=shape.spec if shape else None,
                         preference=previous)
        except Exception as exc:                  # fallback: the table and the text stay
            spec = {"version": VERSION, "eligible": False, "reason": "ERROR", "message": None, "error": type(exc).__name__}
        technical["visualizacion"] = {"ms": round((time.perf_counter() - started) * 1000, 2), "tipo": spec.get("type"),
                                      "elegible": spec["eligible"], "motivo": spec.get("reason")}
        # The preference persists across turns until the user asks for another presentation
        preference = preference_of(spec) or ({"tipo": previous} if previous and spec.get("requested") is None else None)
        if preference and state.get("memory_state") is not None:
            state["memory_state"]["presentacion"] = preference
        spec.pop("error", None)
        return spec

    def _chart_exposure(self, tree, analysis):
        """True when a chart could show personal or sensitive data: sensitive classes in the query, or a
        displayed column that is a personal column. A personal column used only inside an aggregated
        subquery (ages computed from birth dates, distinct persons) does not reach the displayed result."""
        from src.conversation_memory import _PERSONAL_COLUMN
        from src.query_shape import PERSONAL_COLUMNS
        from src.result_presentation import column_lineage
        if "C4" in analysis.exposed:
            return True
        try:
            lineage = column_lineage(tree, self.context)
        except Exception:
            return bool(analysis.exposed)
        return any(column.casefold() in PERSONAL_COLUMNS or _PERSONAL_COLUMN.search(column) for _, column in lineage.values())

    # ---- conversational memory (Paso 8.1) -------------------------------------------------------
    def _render_memory(self, memory, technical):
        """Rendered memory for the generation prompt, or None (memory disabled or empty)."""
        from src.conversation_memory import MEMORY_RULES, estimate_tokens
        from src.agent_generator_langchain import PROMPT_VERSION_7_2
        if not self.config.memory or self.config.prompt_version != PROMPT_VERSION_7_2 or not memory:
            technical["memoria"] = {"usada": False, "motivo": "deshabilitada" if not self.config.memory else "vacia"}
            return None
        text, meta = memory.render(self.config.memory_tokens, include_sql=self.config.memory_sql)
        meta = dict(meta, usada=bool(text), presupuesto=self.config.memory_tokens,
                    tokens_reglas=estimate_tokens(MEMORY_RULES))
        technical["memoria"] = meta
        return text or None

    def _memory_state(self, turn, interpretation, tree, sql, result, analysis):
        if not self.config.memory:
            return None
        from src.conversation_memory import build_state
        try:
            return build_state(question=turn.question, resolved=turn.resolved, interpretation=interpretation, tree=tree,
                               sql=sql, sources=sources_from_tree(tree, self.context), row_count=result["row_count"],
                               truncated=result["truncated"], exposed=bool(analysis.exposed), include_sql=self.config.memory_sql)
        except Exception:                       # a state that cannot be built is not kept; the answer stays
            return None

    def _memory_proposal(self, status, message, technical, turn, state, verified, question):
        """What Node should do with the conversation after this turn (None when memory is disabled)."""
        if not self.config.memory:
            return None
        from src.conversation_memory import clean, proposal
        conv = (verified.extra or {}).get("conversacion") if verified is not None else None
        echo = {"id": conv["id"], "version": conv["version"]} if conv else None
        code = technical.get("code")
        interaction = turn.interaction if turn else "independiente"
        # A failed provider call or an unverifiable context did not consume the pending clarification
        pending = "mantener" if status == "contexto_invalido" or code in ("PROVIDER_ERROR", "MODEL_FORMAT_ERROR") else "descartar"
        meta = technical.get("memoria")
        if status == "exito" and state.get("memory_state"):
            return proposal(action="actualizar", interaction=interaction, conversation=echo, state=state["memory_state"],
                            pending="descartar", reason="exito", meta=meta)
        if status == "aclaracion" and code in ("MODEL_CLARIFICATION", "GLOSSARY_AMBIGUITY"):
            base = turn.resolved if turn else question
            return proposal(action="aclaracion", interaction=interaction, conversation=echo, pending="descartar",
                            clarification={"pregunta": clean(base, 300), "aclaracion": clean(message, 400)},
                            reason=code, meta=meta)
        return proposal(action="conservar", interaction=interaction, conversation=echo, pending=pending,
                        reason=code or status, meta=meta)

    # ---- authorization outcome, block and audit -------------------------------------------------
    def _authorization_failure(self, exc, auto, respond, state):
        from src.authorization.guard import MESSAGES as AUTH_MESSAGES
        if exc.category == "authorization":
            state["estado"] = "denegada"
            message = AUTH_MESSAGES.get(exc.code, AUTH_MESSAGES["UNAUTHORIZED_ENTITY"])
            if exc.code == "OUT_OF_SCOPE_UNIT" and state.get("profile") is not None:
                message = OUT_OF_SCOPE_MESSAGE.format(ambito=state["profile"].authorization.scope_label())
            return respond("no_autorizado", message, autocorrection=auto)
        state["estado"] = "denegada"
        return respond("bloqueo_seguridad", MESSAGES["security"], autocorrection=auto)

    def _authorization_block(self, verified, state, status, code):
        if verified is None or state["estado"] == "contexto_invalido":
            return {"estado": "contexto_invalido", "codigo": code}
        block = dict(verified.public(), estado=state["estado"])
        profile, analysis = state.get("profile"), state.get("analysis")
        if profile is not None:
            block["matriz"] = profile.matrix_version
        if state["estado"] == "denegada":
            block["codigo"] = code
        if analysis is not None and status == "exito":
            block.update(entidades=list(analysis.entities),
                         modo="agregado" if analysis.aggregate_only else "detalle",
                         datos_personales="C1" in analysis.exposed, datos_sensibles="C4" in analysis.exposed,
                         vacio_en_ambito=bool(state["empty"]))
        return block

    def _memory_audit(self, response, verified):
        """Paso 8.1: conversation metadata for the audit line (no memory content, no question)."""
        conv = (verified.extra or {}).get("conversacion") if verified is not None else None
        memory = response.memory or {}
        meta = response.technical.get("memoria") or {}
        return {"conversation_ref": self.audit.fingerprint("conversacion:" + conv["id"])[:24] if conv else None,
                "memory_version": conv["version"] if conv else None, "interaction": response.interaction,
                "memory_tokens": meta.get("tokens_estimados"), "memory_pending": meta.get("aclaracion"),
                "memory_action": memory.get("accion")}

    def _audit_response(self, response, verified, state, raw_question):
        try:
            analysis = state.get("analysis")
            self.audit.record(
                request_id=verified.request_id if verified else None,
                principal_ref=verified.principal_ref if verified else None,
                identity_source=verified.identity_source if verified else None,
                origin=verified.origin if verified else None, capability="assistant.query",
                level=verified.level if verified else None, scope_sha256=verified.scope_sha256() if verified else None,
                authorization=(response.authorization or {}).get("estado"), status=response.status,
                code=response.technical.get("code"), entities=list(analysis.entities) if analysis else None,
                matrix=state["profile"].matrix_version if state.get("profile") else None,
                seconds=response.total_seconds, row_count=state["rows"],
                question_fingerprint=self.audit.fingerprint(raw_question), **self._memory_audit(response, verified))
        except Exception:                                # the audit never changes the answer
            response.technical["audit_error"] = True

    def _failure(self, record, final, auto, provider_failed, technical, respond, question, usage, state):
        status = final["status"]
        if status == "not_recoverable_authorization" or (
                status == "rejected_after_correction" and (record["correction"].get("diagnostic") or {}).get("category")
                == "authorization"):
            from src.services.security_check import SecurityError
            diagnostic = (record["correction"] or {}).get("diagnostic") if status == "rejected_after_correction" else None
            code = (diagnostic or {}).get("code") or final.get("code")
            technical.update(code=code, category="authorization")
            return self._authorization_failure(SecurityError("", code), auto, respond, state)
        if provider_failed and status in ("abstention_or_generation_error", "correction_declined_or_failed"):
            # Paso 7.2.1: HTTP 400 tool_use_failed means the model produced an invalid tool call,
            # not an unavailable service (lesson of Paso 5.3.2).
            if any(c.get("provider_code") == "tool_use_failed" for c in self.recorder.calls if "error" in c):
                technical["code"] = "MODEL_FORMAT_ERROR"
                return respond("error_controlado", MESSAGES["model_format"], autocorrection=auto)
            technical["code"] = "PROVIDER_ERROR"
            return respond("error_controlado", MESSAGES["provider"], autocorrection=auto)
        if status == "abstention_or_generation_error":
            text = (record["first"]["generator_error"] or "").strip()
            if text in MODEL_FORMAT_ERRORS:
                technical["code"] = "MODEL_FORMAT_ERROR"
                return respond("error_controlado", MESSAGES["model_format"], autocorrection=auto)
            if WRITE_TEXT.search(text):
                technical["code"] = "MODEL_ABSTENTION_WRITE"
                return respond("abstencion", WRITE_MESSAGE, autocorrection=auto)
            if CLARIFICATION_HINT.search(text):
                technical["code"] = "MODEL_CLARIFICATION"
                composed = self.composer.clarification(question, text[:800])
                usage["respuesta"] = self._synthesis_usage(composed["usage"])
                technical["clarification_mode"] = composed["mode"]
                if composed.get("rejected"):
                    technical["clarification_rejected"] = composed["rejected"]
                return respond("aclaracion", composed["answer"], autocorrection=auto)
            technical["code"] = "MODEL_ABSTENTION"
            return respond("abstencion", self.composer.abstention(text[:800]), autocorrection=auto)
        if status.startswith("not_recoverable_security"):
            technical["code"] = final.get("code")
            return respond("bloqueo_seguridad", MESSAGES["security"], autocorrection=auto)
        if status.startswith("not_recoverable_internal"):
            technical["code"] = final.get("code")
            return respond("error_controlado", MESSAGES["internal"], autocorrection=auto)
        if status == "rejected_after_correction":
            second = record["correction"].get("diagnostic") or {}
            technical.update(code=second.get("code"), correction_category=second.get("category"))
            if second.get("category") == "security":
                return respond("bloqueo_seguridad", MESSAGES["security"], autocorrection=auto)
            return respond("error_controlado", MESSAGES["unbuildable"], autocorrection=auto)
        # autocorrection_disabled, correction_declined_or_failed (model declined to correct)
        technical["code"] = final.get("code") or status.upper()
        return respond("error_controlado", controlled_error(record) if status != "autocorrection_disabled"
                       else MESSAGES["unbuildable"], autocorrection=auto)

    def _execution_failure(self, exc, sql, auto, technical, respond, state):
        from src.db import ConfigurationError, DatabaseError
        from src.services.security_check import SecurityError
        technical["error_type"] = type(exc).__name__
        if isinstance(exc, SecurityError):
            technical.update(code=exc.code, category=exc.category)
            if exc.category == "authorization":
                return self._authorization_failure(exc, auto, respond, state)
            if exc.category == "security":
                return respond("bloqueo_seguridad", MESSAGES["security"], autocorrection=auto)
            return respond("error_controlado", MESSAGES["unbuildable"], autocorrection=auto)
        if isinstance(exc, DatabaseError):
            technical.update(code="DATABASE_ERROR", sql_error_number=exc.sql_error_number,
                             sql_error_category=exc.category, sql_autorizado=sql)
            return respond("error_controlado", MESSAGES["database"], autocorrection=auto)
        if isinstance(exc, ConfigurationError):
            technical["code"] = "CONFIGURATION_ERROR"
            return respond("error_controlado", MESSAGES["configuration"], autocorrection=auto)
        technical["code"] = "UNEXPECTED_ERROR"
        return respond("error_controlado", MESSAGES["unexpected"], autocorrection=auto)
