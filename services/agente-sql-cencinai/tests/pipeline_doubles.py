"""Test doubles for the multibase pipeline (Paso 6): scripted chat model behind the REAL
generator (real prompt, forced tool call parsing) and a simulated SQL Server that validates
exactly like the real executor before 'connecting'.

Paso 7.3.1: the simulated server, like execute_guarded_query, only accepts a GuardedQuery sealed
by src/authorization/guard.py and verifies it again. `calls` keeps the logical (validated model)
query that reached execution, so the assertions of earlier steps keep their purpose; `executed`
keeps the guarded SQL that actually ran. make_pipeline builds a pipeline whose run() uses the
synthetic Nacional identity of the Node contract by default (tests only); the production code
requires the context."""
from types import SimpleNamespace

S, D = "SIA_CENCINAI.dbo.", "SIDINACC_LOCAL.dbo."
COL = "COLLATE Latin1_General_100_CI_AS"
SIA_ONLY = f"SELECT COUNT(*) AS total_casos FROM {S}caso_ai AS t1"
SID_ONLY = f"SELECT COUNT(*) AS total_personas FROM {D}CAF_PERSONA AS t1"
MULTI = (f"SELECT COUNT(*) AS n FROM {S}ate_individual AS t1 JOIN {S}caso_ai AS t2 "
         f"ON t1.caso_id = t2.caso_id AND t1.per_id_persona = t2.per_id_persona "
         f"JOIN {D}CAF_PERSONA AS t3 ON t3.PER_idPersona {COL} = t2.per_id_persona")
UNAPPROVED = (f"SELECT COUNT(*) AS n FROM {S}ate_individual AS t1 JOIN {D}CAF_PERSONA AS t2 "
              f"ON t2.PER_idPersona {COL} = t1.per_id_persona")
MISSING_COLLATE = f"SELECT COUNT(*) AS n FROM {S}caso_ai AS t1 JOIN {D}CAF_PERSONA AS t2 ON t2.PER_idPersona = t1.per_id_persona"
DELETE = f"DELETE FROM {S}caso_ai"
NOTOOL = object()
USAGE = {"input_tokens": 1000, "output_tokens": 50}


class ScriptedChat:
    """Chat model double: each answer is SQL (str), a dict of tool arguments, 'ERROR:<text>' (model error field),
    NOTOOL (no tool call) or an Exception (provider failure)."""

    def __init__(self, answers):
        self.answers, self.messages, self.kwargs = list(answers), [], []

    def invoke(self, messages, *args, **kwargs):
        self.messages.append(messages)
        self.kwargs.append(kwargs)                     # Paso 8.1: contextual turns override the bound tool
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        if answer is NOTOOL:
            return SimpleNamespace(tool_calls=[], content="texto libre", usage_metadata=USAGE)
        if isinstance(answer, dict):                   # full tool arguments (contract 7.2)
            args = answer
        else:
            args = {"error": answer[6:]} if answer.startswith("ERROR:") else {"sql": answer}
        return SimpleNamespace(tool_calls=[{"name": "entregar_sql", "args": args}], content="", usage_metadata=USAGE)


def real_generator(answers, prompt_version="5.4.1"):
    from src.agent_generator_langchain import SQLQueryGeneratorAgent
    generator = SQLQueryGeneratorAgent.__new__(SQLQueryGeneratorAgent)
    generator.provider, generator.model_name, generator.prompt_version = "test", "openai/gpt-oss-120b", prompt_version
    generator.llm = ScriptedChat(answers)
    return generator


class FakeDatabase:
    """Records every SQL that reaches 'execution'; validates first, as the real executor does.
    `lookups` maps a catalog table to the rows returned by a presentation lookup on it."""

    def __init__(self, rows=None, truncated=False, exc=None, lookups=None, require_guard=True):
        self.rows, self.truncated, self.exc, self.calls, self.executed = rows, truncated, exc, [], []
        self.lookups, self.require_guard = lookups or {}, require_guard

    def __call__(self, sql, context, question=None, max_rows=None):
        from src.authorization.guard import GuardedQuery, verify_for_execution
        from src.services.multibase_validation import validate_multibase_query
        if isinstance(sql, GuardedQuery) or self.require_guard:
            tree = verify_for_execution(sql, context)          # raises UNGUARDED_QUERY for plain text
            logical = sql.source
        else:
            tree = validate_multibase_query(sql, context, question)
            logical = sql
        self.calls.append(logical)
        self.executed.append(str(sql))
        if self.exc is not None:
            raise self.exc
        catalog = next((t for t in self.lookups if f"FROM {t} AS t1 WHERE" in logical), None)
        if catalog is not None:
            rows = self.lookups[catalog]
            return {"columns": ["clave", "etiqueta"], "rows": rows, "row_count": len(rows), "truncated": False,
                    "elapsed_ms": 1.0}, tree
        rows = [{"n": 7}] if self.rows is None else self.rows
        columns = list(rows[0]) if rows else ["n"]
        return {"columns": columns, "rows": rows, "row_count": len(rows), "truncated": self.truncated,
                "elapsed_ms": 1.0}, tree


class SynthesisChat:
    """Answer-model double: `text` may be a list (one answer per call)."""
    def __init__(self, text, exc=None):
        self.texts = list(text) if isinstance(text, (list, tuple)) else None
        self.text, self.exc, self.calls, self.messages = text, exc, 0, []

    def invoke(self, messages, *args, **kwargs):
        self.calls += 1
        self.messages.append(messages)
        if self.exc:
            raise self.exc
        text = self.texts.pop(0) if self.texts is not None else self.text
        return SimpleNamespace(content=text, usage_metadata={"input_tokens": 300, "output_tokens": 40})


DEV_ENVIRON = {"SIA_ENTORNO": "desarrollo", "SIA_AUTORIZACION_DESARROLLO": "1"}
PERIOD = 2026


def dev_context(principal, question, period_id=PERIOD):
    """Verified-shape context of a synthetic Node identity, bound to the question (tests only)."""
    from src.authorization.contract import development_context
    return development_context(principal, question or "", period_id=period_id, environ=DEV_ENVIRON)


def make_pipeline(context, answers, db=None, *, mode="determinista", synthesis=None, autocorrection=True, glossary=True,
                  prompt_version="5.4.1", principal="dev-nacional"):
    from src.inference import InferenceConfig
    from src.multibase_pipeline import MultibasePipeline
    from src.response_composer import ResponseComposer
    from src.sql_autocorrection import AutocorrectionConfig

    class ScopedPipeline(MultibasePipeline):
        """run(question) without a context uses the synthetic identity `principal` (tests only)."""
        def run(self, question, authorization=None, memory=None):
            if authorization is None:
                authorization = dev_context(principal, question)
            return super().run(question, authorization, memory)

    db = db or FakeDatabase()
    pipeline = ScopedPipeline(context=context, generator=real_generator(answers, prompt_version),
                                 composer=ResponseComposer(mode, synthesis, "openai/gpt-oss-20b"),
                                 config=InferenceConfig(glossary_clarification=glossary, prompt_version=prompt_version),
                                 autocorrection=AutocorrectionConfig(autocorrection),
                                 execute=db, max_rows=200, info={"architecture": "A"})
    return pipeline, db
