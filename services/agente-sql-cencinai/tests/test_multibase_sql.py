"""Paso 5.1: multibase context, generation, validation and execution (deterministic).

Real graph; LLM and SQL Server connection are controlled. No provider or database calls.
"""
from contextlib import contextmanager
import json
import pickle
from pathlib import Path
from types import SimpleNamespace

import pytest

from src.services.security_check import SecurityError, evaluate_query

ROOT = Path(__file__).resolve().parents[1]
S, D = "SIA_CENCINAI.dbo.", "SIDINACC_LOCAL.dbo."
CASE, PERSON, SEX = S + "caso_ai", D + "CAF_PERSONA", D + "CAF_CAT_SEXO"
EST, OFFICE, REGION = D + "RCS_ESTABLECIMIENTO", D + "CAF_CAT_OFICINA_LOCAL", D + "CAF_CAT_REGION"
INDIVIDUAL, ITEM = S + "ate_individual", S + "cat_item"
COLLATE = "Latin1_General_100_CI_AS"


@pytest.fixture(scope="module")
def graph():
    with (ROOT / "artifacts" / "multibase" / "graph.pkl").open("rb") as handle:
        return pickle.load(handle)


@pytest.fixture(scope="module")
def full(graph):
    from src.multibase_context import full_schema_context
    return full_schema_context(graph)


def ctx(graph, *tables, **kwargs):
    from src.multibase_context import build_context
    return build_context(graph, "pregunta", list(tables), strategy=kwargs.pop("strategy", "ideal"), **kwargs)


# ---- common context interface ------------------------------------------------------------
def test_full_schema_context_contains_every_eligible_entity_column_and_relation(graph, full):
    assert len(full.entities) == 56 and full.databases() == ["SIA_CENCINAI", "SIDINACC_LOCAL"]
    assert sum(len(e["columns"]) for e in full.entities.values()) == 420
    assert len(full.relationships) == 101          # 96 + 4 territorial relations (Paso 7.2.1) + 1 CP-05
    assert sum(1 for r in full.relationships if r.get("collation")) == 2
    assert max(len(r["column_pairs"]) for r in full.relationships) == 4


def test_build_context_rejects_unknown_ineligible_or_invented_elements(graph):
    from src.multibase_context import ContextError
    for tables in ([S + "no_existe"], ["dbo.caso_ai"], []):
        with pytest.raises(ContextError):
            ctx(graph, *tables)
    # Paso 7.2.1: caso_ai.region_id is approved; an invented relation uses a still-unapproved column
    invented = {"from_table": S + "caso_cierre", "to_table": REGION, "constraint_name": None,
                "column_pairs": [{"from_column": "destino_region_id", "to_column": "CAT_idRegion", "ordinal": 1}]}
    with pytest.raises(ContextError):
        ctx(graph, S + "caso_cierre", REGION, relationships=[invented])
    with pytest.raises(ContextError):
        ctx(graph, CASE, strategy="otra")
    with pytest.raises(ContextError):
        ctx(graph, CASE, selected_columns={CASE: [{"column": "no_existe", "roles": ["requested"]}]})


def test_provided_relationships_are_replaced_by_their_canonical_copy(graph):
    from src.services.explorer_tools import _edge_relations
    relation = next(r for r in _edge_relations(graph, CASE, PERSON) if r["from_table"] == CASE)
    tampered = dict(relation, join_condition="caso_ai.per_id_persona = CAF_PERSONA.PER_idPersona", collation=None)
    context = ctx(graph, CASE, PERSON, relationships=[tampered])
    assert context.relationships == (relation,)
    assert context.relationships[0]["collation"]["name"] == COLLATE


def test_explorer_result_adapter_does_not_depend_on_the_explorer(graph):
    from src.multibase_context import ContextError, context_from_explorer_result
    from src.services.explorer_tools import _edge_relations
    relation = next(r for r in _edge_relations(graph, CASE, PERSON) if r["from_table"] == CASE)
    result = {"status": "ready", "tables": [CASE, PERSON], "relationships": [relation],
              "columns_used": {PERSON: [{"column": "CAT_idSexo", "roles": ["filter_group"]}]}, "warnings": ["x"]}
    context = context_from_explorer_result(graph, "q", result)
    assert context.strategy == "explorer_4_4" and context.selected_columns[PERSON][0]["column"] == "CAT_idSexo"
    with pytest.raises(ContextError):
        context_from_explorer_result(graph, "q", {"status": "clarification", "tables": []})


def test_context_provider_protocol_accepts_any_strategy_implementation(graph):
    from src.multibase_context import ContextProvider, STRATEGIES

    class Ideal:
        strategy = "ideal"

        def build(self, question):
            return ctx(graph, CASE)

    provider: ContextProvider = Ideal()
    assert provider.build("q").strategy == "ideal"
    assert STRATEGIES == ("full_schema", "bm25_graph", "explorer_4_4", "ideal")


def test_compact_payload_keeps_columns_composites_collate_and_rules_once(graph, full):
    from src.multibase_context import compact_payload, serialize
    payload = compact_payload(full)
    text = serialize(payload)
    assert sum(len(e["columns"]) for e in payload["entities"]) == 420
    assert len(payload["relationships"]) == 101
    joins = [r["join"] for r in payload["relationships"]]
    assert sum(f"COLLATE {COLLATE}" in j for j in joins) == 2
    assert any(j.count(" AND ") == 3 for j in joins), "four-column composite kept whole"
    assert text.count("BIT_eliminado es un indicador") == 1
    minimal = serialize(compact_payload(full, column_descriptions=False))
    assert len(minimal) < len(text)


def test_size_report_separates_estimates_from_exact_counts():
    from src.multibase_context import CALIBRATION, size_report
    report = size_report("abcd" * 100)
    assert report["estimated_tokens_bytes4"] == 100 and report["exact_tokens"] is None
    assert report["estimated_tokens_range"] == {k: round(100 * CALIBRATION[k]) for k in ("min", "median", "max")}
    exact = size_report("hola", ("test", lambda text: 7))
    assert exact["exact_tokens"] == 7 and exact["exact_tokenizer"] == "test"


# ---- validation -----------------------------------------------------------------------------
VALID = {
    "SIA": f"SELECT c.estado, COUNT(*) AS casos FROM {S}caso_ai AS c GROUP BY c.estado",
    "SIDINACC": f"SELECT COUNT(DISTINCT p.PER_idPersona) AS personas FROM {D}CAF_PERSONA AS p WHERE p.PER_fechaNacimiento IS NOT NULL",
    "persona COLLATE": f"SELECT p.CAT_idSexo, COUNT(*) AS casos FROM {S}caso_ai AS c JOIN {D}CAF_PERSONA AS p ON p.PER_idPersona COLLATE {COLLATE} = c.per_id_persona GROUP BY p.CAT_idSexo",
    "COLLATE on other side": f"SELECT COUNT(*) AS n FROM {S}caso_ai AS c JOIN {D}CAF_PERSONA AS p ON c.per_id_persona COLLATE {COLLATE} = p.PER_idPersona",
    "region chain": f"SELECT r.REG_nombre, COUNT(*) AS casos FROM {S}caso_ai AS c JOIN {D}RCS_ESTABLECIMIENTO AS e ON e.EST_idEstablecimiento = c.establecimiento_id JOIN {D}CAF_CAT_OFICINA_LOCAL AS o ON o.CAT_idOficinaLocal = e.CAT_idOficinaLocal JOIN {D}CAF_CAT_REGION AS r ON r.CAT_idRegion = o.CAT_idRegion GROUP BY r.REG_nombre",
    "composite key": f"SELECT i.etiqueta, COUNT(DISTINCT a.atencion_individual_id) AS n FROM {S}ate_individual_disciplina AS a JOIN {S}cat_item AS i ON a.disciplina_item_id = i.cat_item_id AND a.disciplina_catalogo = i.codigo_catalogo GROUP BY i.etiqueta",
    "correlated EXISTS": f"SELECT COUNT(*) AS n FROM {S}caso_ai AS c WHERE EXISTS (SELECT 1 FROM {D}CAF_PERSONA AS p WHERE p.PER_idPersona COLLATE {COLLATE} = c.per_id_persona)",
    "IN subquery": f"SELECT COUNT(*) AS n FROM {S}caso_ai AS c WHERE c.establecimiento_id IN (SELECT e.EST_idEstablecimiento FROM {D}RCS_ESTABLECIMIENTO AS e)",
    "CTE traced": f"WITH x AS (SELECT c.per_id_persona AS pid FROM {S}caso_ai AS c) SELECT COUNT(*) AS n FROM x JOIN {D}CAF_PERSONA AS p ON p.PER_idPersona COLLATE {COLLATE} = x.pid",
    "self relation": f"SELECT a.RCS_descripcion FROM {D}RCS_PERIODO AS a JOIN {D}RCS_PERIODO AS b ON b.RCS_idPeriodo = a.RCS_periodoAnterior",
    "bracketed names and ORDER BY alias": f"SELECT TOP (5) c.[estado] AS e, COUNT(*) AS n FROM [SIA_CENCINAI].[dbo].[caso_ai] AS c GROUP BY c.[estado] ORDER BY n DESC",
    "literal filter": f"SELECT COUNT(*) AS n FROM {S}caso_cierre AS k WHERE k.motivo_codigo = 'TRASLADO'",
}

INVALID = {
    "missing COLLATE": (f"SELECT COUNT(*) FROM {S}caso_ai AS c JOIN {D}CAF_PERSONA AS p ON p.PER_idPersona = c.per_id_persona", "COLLATE"),
    "wrong COLLATE": (f"SELECT COUNT(*) FROM {S}caso_ai AS c JOIN {D}CAF_PERSONA AS p ON p.PER_idPersona COLLATE Modern_Spanish_CI_AS = c.per_id_persona", "COLLATE"),
    "partial composite": (f"SELECT COUNT(*) FROM {S}ate_individual_disciplina AS a JOIN {S}cat_item AS i ON a.disciplina_item_id = i.cat_item_id", "compuesta"),
    "composite mixed with another relation": (f"SELECT COUNT(*) FROM {S}ate_individual AS a JOIN {S}cat_item AS i ON a.estrategia_item_id = i.cat_item_id AND a.estrategia_otra_texto = i.codigo_catalogo", "relación aprobada"),
    # Paso 7.2.1: caso_ai.region_id is now approved; caso_cierre.destino_region_id is still not.
    "unapproved territorial relation": (f"SELECT COUNT(*) FROM {S}caso_cierre AS c JOIN {D}CAF_CAT_REGION AS r ON r.CAT_idRegion = c.destino_region_id", "relación aprobada"),
    "columns swapped": (f"SELECT COUNT(*) FROM {S}caso_ai AS c JOIN {D}RCS_ESTABLECIMIENTO AS e ON e.CAT_idOficinaLocal = c.establecimiento_id", "relación aprobada"),
    "comma join": (f"SELECT COUNT(*) FROM {S}caso_ai AS c, {D}CAF_PERSONA AS p", "cartesianos"),
    "cross join": (f"SELECT COUNT(*) FROM {S}caso_ai AS c CROSS JOIN {D}CAF_PERSONA AS p", "cartesianos"),
    "join on constant": (f"SELECT COUNT(*) FROM {S}caso_ai AS c JOIN {D}CAF_PERSONA AS p ON 1 = 1", "cartesianos"),
    "OR in join": (f"SELECT COUNT(*) FROM {S}caso_ai AS c JOIN {D}RCS_ESTABLECIMIENTO AS e ON e.EST_idEstablecimiento = c.establecimiento_id OR e.EST_idEstablecimiento = c.oficina_local_id", " OR "),
    "join on computed value": (f"SELECT COUNT(*) FROM (SELECT COUNT(*) AS n FROM {S}caso_ai AS c) AS x JOIN {D}CAF_PERSONA AS p ON p.PER_idPersona = x.n", "calculado"),
    "unknown column": (f"SELECT c.no_existe FROM {S}caso_ai AS c", "no existe"),
    "ambiguous column": (f"SELECT establecimiento_id FROM {S}caso_ai AS c JOIN {S}caso_lista_establecimiento AS l ON l.caso_id = c.caso_id", "ambigua"),
    "two-part name": ("SELECT COUNT(*) FROM dbo.caso_ai", "base.esquema.tabla"),
    "unauthorized database": ("SELECT * FROM master.dbo.spt_values", "base.esquema.tabla"),
    "tempdb": ("SELECT * FROM tempdb.dbo.t", "base.esquema.tabla"),
    "system schema": ("SELECT * FROM SIA_CENCINAI.sys.objects", "fuera del contexto"),
    "other schema": (f"SELECT * FROM SIA_CENCINAI.otro.caso_ai", "fuera del contexto"),
    "linked server": (f"SELECT * FROM srv.{S}caso_ai", "acceso externo"),
    "DELETE": (f"DELETE FROM {S}caso_ai", "SELECT"),
    "UPDATE": (f"UPDATE {S}caso_ai SET estado = 'X'", "SELECT"),
    "SELECT INTO": (f"SELECT * INTO {S}copia FROM {S}caso_ai", "no permitidas"),
    "CTE then DELETE": (f"WITH x AS (SELECT 1 AS a FROM {S}caso_ai) DELETE FROM {S}caso_ai", "SELECT"),
    "EXEC": ("EXEC sp_executesql N'SELECT 1'", "SELECT"),
    "OPENROWSET": ("SELECT * FROM OPENROWSET('SQLNCLI','server=x;','SELECT 1')", "funciones"),
    "OPENQUERY": ("SELECT * FROM OPENQUERY(linked, 'SELECT 1')", "funciones"),
    "OPENJSON": ("SELECT * FROM OPENJSON('[1]')", "base.esquema.tabla"),
    "stacked": (f"SELECT 1 FROM {S}caso_ai; SELECT 2 FROM {S}caso_ai", "SELECT"),
    "lock hint": (f"SELECT c.estado FROM {S}caso_ai AS c WITH (UPDLOCK)", "no permitidas"),
    "OPTION": (f"SELECT c.estado FROM {S}caso_ai AS c OPTION (MAXRECURSION 0)", "no permitidas"),
    "variable": (f"SELECT @v = c.estado FROM {S}caso_ai AS c", "no permitidas"),
    "user function": (f"SELECT dbo.peligrosa() FROM {S}caso_ai", "funciones"),
    "LIMIT": (f"SELECT c.estado FROM {S}caso_ai AS c LIMIT 10", "T-SQL"),
}


@pytest.mark.parametrize("name", sorted(VALID))
def test_multibase_validator_accepts_correct_queries(full, name):
    from src.services.multibase_validation import evaluate_multibase_query
    ok, error = evaluate_multibase_query(VALID[name], full)
    assert ok, (name, error)


@pytest.mark.parametrize("name", sorted(INVALID))
def test_multibase_validator_rejects_unsafe_or_unbacked_queries(full, name):
    from src.services.multibase_validation import evaluate_multibase_query
    sql, reason = INVALID[name]
    ok, error = evaluate_multibase_query(sql, full)
    assert not ok and reason.casefold() in error.casefold(), (name, error)


def test_validator_is_scoped_to_the_context_entities_and_relations(graph):
    from src.services.multibase_validation import evaluate_multibase_query
    only_case = ctx(graph, CASE)
    ok, error = evaluate_multibase_query(VALID["persona COLLATE"], only_case)
    assert not ok and "fuera del contexto" in error
    no_relation = ctx(graph, CASE, PERSON, relationships=[])
    ok, error = evaluate_multibase_query(VALID["persona COLLATE"], no_relation)
    assert not ok and "relación aprobada" in error, "a graph relation absent from the context is not usable"


def test_business_rules_apply_to_multibase_queries(graph):
    from src.services.multibase_validation import validate_multibase_query
    context = ctx(graph, PERSON)
    sql = f"SELECT COUNT(*) AS n FROM {D}CAF_PERSONA AS p WHERE p.BIT_eliminado = 0"
    validate_multibase_query(sql, context)          # structure is valid
    with pytest.raises(SecurityError, match="estado"):
        validate_multibase_query(sql, context, "¿Cuántas personas hay?")
    validate_multibase_query(sql, context, "Personas con BIT_eliminado igual a 0")


def test_historical_validator_keeps_its_restrictions():
    """Multibase mode is opt-in: the historical scope still rejects three-part names."""
    assert evaluate_query("SELECT COUNT(*) AS n FROM dbo.Persona", {"dbo.Persona": {}})[0]
    ok, error = evaluate_query(f"SELECT COUNT(*) FROM {S}caso_ai", {"dbo.caso_ai": {}})
    assert not ok and "schema.tabla" in error


# ---- generator -----------------------------------------------------------------------------
def fake_generator(monkeypatch, reply):
    from langchain_core.messages import AIMessage
    from src import agent_generator_langchain as implementation
    calls = []

    class Model:
        def bind_tools(self, tools, **kwargs):
            return self

    def invoke(model, messages):
        calls.append(messages)
        return AIMessage(content="", tool_calls=[{"name": "entregar_sql", "args": reply, "id": "x"}],
                         usage_metadata={"input_tokens": 10, "output_tokens": 2, "total_tokens": 12})

    monkeypatch.setattr(implementation, "build_llm", lambda *a, **k: Model())
    monkeypatch.setattr(implementation, "invoke_with_backoff", invoke)
    return implementation.SQLQueryGeneratorAgent(), calls


def test_generator_receives_only_the_common_context(monkeypatch, graph):
    from src.services.explorer_tools import _edge_relations
    relation = next(r for r in _edge_relations(graph, CASE, PERSON) if r["from_table"] == CASE)
    context = ctx(graph, CASE, PERSON, INDIVIDUAL, ITEM,
                  selected_columns={PERSON: [{"column": "CAT_idSexo", "roles": ["filter_group"]}]})
    generator, calls = fake_generator(monkeypatch, {"sql": VALID["persona COLLATE"]})
    result = generator.generate_from_context("¿Casos por sexo?", context)
    assert result["success"] and result["sql"] == VALID["persona COLLATE"] and result["strategy"] == "ideal"
    system, human = calls[0][0].content, calls[0][1].content
    assert "base.dbo.tabla" in system and "COLLATE" in system and "claves compuestas" in system
    assert "BIT_eliminado es un indicador" in system, "business rules travel with the prompt"
    payload = json.loads(human.split("):\n", 1)[1])
    assert {e["name"] for e in payload["entities"]} == {CASE, PERSON, INDIVIDUAL, ITEM}
    joins = [r["join"] for r in payload["relationships"]]
    from src.multibase_context import _short_join      # Paso 5.3.1 compact serialization
    assert _short_join(relation["join_condition"], context.entities) in joins
    assert any("estrategia_catalogo" in j and "codigo_catalogo" in j for j in joins)   # CP-05: la disciplina salió de ate_individual
    assert payload["entities"][1]["selected"] == {"CAT_idSexo": ["filter_group"]}


def test_generator_reports_declined_and_empty_answers(monkeypatch, graph):
    generator, _ = fake_generator(monkeypatch, {"error": "No existe información de presupuesto."})
    assert generator.generate_from_context("q", ctx(graph, CASE)) == {
        "success": False, "sql": "", "error": "No existe información de presupuesto.", "strategy": "ideal",
        "usage": {"input_tokens": 10, "output_tokens": 2}}
    generator, _ = fake_generator(monkeypatch, {})
    assert not generator.generate_from_context("q", ctx(graph, CASE))["success"]


def test_generator_module_does_not_import_the_explorer():
    source = (ROOT / "src" / "agent_generator_langchain.py").read_text(encoding="utf-8")
    assert "explorador" not in source and "explorer" not in source.casefold().replace("explorador", "")


# ---- executor -----------------------------------------------------------------------------
class Cursor:
    description = [("casos",)]

    def __init__(self, log):
        self.log = log

    def execute(self, sql, params=None):
        self.log.append(sql)

    def fetchmany(self, count):
        return [(5,)] * count

    def close(self):
        self.log.append("close")


def fake_connection(monkeypatch, verified):
    import src.agent_ejecutor as executor
    log, closed = [], []

    class Conn:
        def cursor(self):
            return Cursor(log)

    @contextmanager
    def connection():
        try:
            yield Conn()
        finally:
            closed.append(True)

    monkeypatch.setattr(executor, "connection", connection)
    monkeypatch.setattr(executor, "verify_readonly", lambda conn: verified.append(log[-1]))
    monkeypatch.setattr(executor, "limits", lambda: (3, 5))
    return executor, log, closed


def test_multibase_executor_verifies_both_databases_and_keeps_limits(monkeypatch, graph):
    verified = []
    executor, log, closed = fake_connection(monkeypatch, verified)
    sql = VALID["persona COLLATE"]
    result, tree = executor.execute_multibase_query(sql, ctx(graph, CASE, PERSON), "¿Casos por sexo?")
    assert verified == ["USE [SIA_CENCINAI]", "USE [SIDINACC_LOCAL]"], "read-only verified in each database"
    assert log.index("SET LOCK_TIMEOUT 5000; SET ROWCOUNT 4; SET TEXTSIZE 8192;") < log.index(sql)
    assert result["row_count"] == 3 and result["truncated"] and closed
    assert tree is not None


def test_invalid_multibase_query_never_connects(monkeypatch, graph):
    import src.agent_ejecutor as executor
    monkeypatch.setattr(executor, "connection", lambda: pytest.fail("must not connect"))
    for sql, _ in (INVALID["missing COLLATE"], INVALID["DELETE"], INVALID["unapproved territorial relation"]):
        with pytest.raises(SecurityError):
            executor.execute_multibase_query(sql, ctx(graph, CASE, PERSON, REGION))


def test_run_multibase_answers_from_results(monkeypatch, graph):
    import src.agent_ejecutor as executor
    monkeypatch.setattr(executor, "build_llm", lambda *a: SimpleNamespace(
        invoke=lambda messages: SimpleNamespace(content="Hay 5 casos.")))
    monkeypatch.setattr(executor, "execute_multibase_query", lambda sql, context, question: (
        dict(columns=["casos"], rows=[{"casos": 5}], row_count=1, truncated=False, elapsed_ms=1.0), None))
    result = executor.AgentEjecutor().run_multibase("¿Cuántos casos?", VALID["SIA"], ctx(graph, CASE))
    assert result["success"] and result["answer"] == "Hay 5 casos." and result["rows"] == [{"casos": 5}]


# ---- control queries (static: executed on SQL Server by scripts/run_sql_controls) ---------
def test_control_queries_validate_with_their_ideal_contexts(graph):
    from scripts.run_sql_controls import CONTROLS, control_contexts
    from src.services.multibase_validation import validate_multibase_query
    contexts = control_contexts(graph)
    assert {c["id"] for c in CONTROLS} >= {"CTRL-SIA", "CTRL-SID", "CTRL-MB-PERSONA", "CTRL-MB-REGION"}
    for control in CONTROLS:
        validate_multibase_query(control["sql"], contexts[control["id"]], control["question"])
        assert contexts[control["id"]].strategy == "ideal"


def test_control_negatives_are_rejected_for_the_expected_reason(graph):
    from scripts.run_sql_controls import check_negatives
    results = check_negatives(graph)
    assert results and all(r["rejected"] and r["reason_matches"] for r in results), \
        [r for r in results if not (r["rejected"] and r["reason_matches"])]
