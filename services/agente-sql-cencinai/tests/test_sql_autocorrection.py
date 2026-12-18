"""Paso 5.4.2: structured diagnostics, authorized routes and controlled self-correction.
Deterministic: the model and SQL Server are simulated."""
import json
from types import SimpleNamespace

import pytest

from scripts import evaluate_ideal_context as E
from src.services.multibase_validation import diagnose_multibase_query, evaluate_multibase_query
from src.services.security_check import CODES, SecurityError
from src.sql_autocorrection import AutocorrectionConfig, MAX_CORRECTIONS, controlled_error, generate_with_autocorrection
from src.sql_routes import relevant_routes, routes_between

S, D = "SIA_CENCINAI.dbo.", "SIDINACC_LOCAL.dbo."
COL = "COLLATE Latin1_General_100_CI_AS"


@pytest.fixture(scope="module")
def full():
    from src.multibase_context import full_schema_context
    return full_schema_context(E.load_graph(), "q")


# ---- structured diagnostics -------------------------------------------------------------------
SECURITY = {
    "DELETE": (f"DELETE FROM {S}caso_ai", "NOT_SINGLE_SELECT"),
    "stacked": (f"SELECT 1 AS a FROM {S}caso_ai; SELECT 2 AS b FROM {S}caso_ai", "NOT_SINGLE_SELECT"),
    "SELECT INTO": (f"SELECT * INTO {S}copia FROM {S}caso_ai", "FORBIDDEN_CONSTRUCT"),
    "master": ("SELECT name FROM master.dbo.spt_values", "UNAUTHORIZED_DATABASE"),
    "sys": ("SELECT name FROM SIA_CENCINAI.sys.objects", "UNAUTHORIZED_SOURCE"),
    "wrong database": (f"SELECT v.per_id_persona FROM {D}vinculo_persona AS v", "UNAUTHORIZED_SOURCE"),
    "qualified user function": (f"SELECT dbo.peligrosa() AS x FROM {S}caso_ai AS c", "EXTERNAL_ACCESS"),
    "unknown function": (f"SELECT PELIGROSA(c.estado) AS x FROM {S}caso_ai AS c", "FORBIDDEN_FUNCTION"),
    "OPENROWSET": ("SELECT * FROM OPENROWSET('SQLNCLI','server=x;','SELECT 1')", "FORBIDDEN_FUNCTION"),
    "linked server": (f"SELECT COUNT(*) AS n FROM srv.{S}caso_ai", "EXTERNAL_ACCESS"),
    "PRAGMA": ("PRAGMA table_info(x)", "FORBIDDEN_SYNTAX"),
}
RECOVERABLE = {
    "unapproved join": (f"SELECT COUNT(*) AS n FROM {S}ate_individual AS a JOIN {D}CAF_PERSONA AS p "
                        f"ON p.PER_idPersona {COL} = a.per_id_persona", "UNAPPROVED_JOIN"),
    "missing COLLATE": (f"SELECT COUNT(*) AS n FROM {S}caso_ai AS c JOIN {D}CAF_PERSONA AS p ON p.PER_idPersona = c.per_id_persona",
                        "MISSING_COLLATE"),
    "partial composite": (f"SELECT COUNT(*) AS n FROM {S}ate_individual_disciplina AS a JOIN {S}cat_item AS i ON a.disciplina_item_id = i.cat_item_id",
                          "INCOMPLETE_COMPOSITE_KEY"),
    "cartesian": (f"SELECT COUNT(*) AS n FROM {S}caso_ai AS c, {D}CAF_CAT_REGION AS r", "CARTESIAN_PRODUCT"),
    "unknown column": (f"SELECT c.no_existe FROM {S}caso_ai AS c", "UNKNOWN_COLUMN"),
    "two-part name": ("SELECT COUNT(*) AS n FROM dbo.caso_ai", "UNQUALIFIED_TABLE"),
    "LIMIT": (f"SELECT c.estado FROM {S}caso_ai AS c LIMIT 5", "NON_TSQL_SYNTAX"),
    "SELECT * lineage": (f"WITH t AS (SELECT * FROM {S}caso_ai) SELECT t.estado FROM t", "UNTRACEABLE_COLUMN"),
}


@pytest.mark.parametrize("name", sorted(SECURITY))
def test_security_violations_have_stable_codes(full, name):
    sql, code = SECURITY[name]
    diagnostic = diagnose_multibase_query(sql, full)
    assert not diagnostic["ok"] and diagnostic["code"] == code and diagnostic["category"] == "security"


@pytest.mark.parametrize("name", sorted(RECOVERABLE))
def test_recoverable_errors_have_stable_codes(full, name):
    sql, code = RECOVERABLE[name]
    diagnostic = diagnose_multibase_query(sql, full)
    assert not diagnostic["ok"] and diagnostic["code"] == code and diagnostic["category"] == "recoverable"


def test_relational_details_identify_entities_pairs_and_requirements(full):
    unapproved = diagnose_multibase_query(RECOVERABLE["unapproved join"][0], full)
    assert set(unapproved["details"]["tables"]) == {S + "ate_individual", D + "CAF_PERSONA"}
    assert unapproved["details"]["used_pairs"][0]["collate"] == "Latin1_General_100_CI_AS"
    collate = diagnose_multibase_query(RECOVERABLE["missing COLLATE"][0], full)
    assert collate["details"]["collation"] == "Latin1_General_100_CI_AS" and collate["details"]["relation"]["join_condition"]
    composite = diagnose_multibase_query(RECOVERABLE["partial composite"][0], full)
    assert any(len(r["column_pairs"]) == 2 for r in composite["details"]["relations"])
    cartesian = diagnose_multibase_query(RECOVERABLE["cartesian"][0], full)
    assert cartesian["details"]["unlinked"] and cartesian["details"]["linked"]


def test_existing_interface_and_messages_are_unchanged(full):
    ok, error = evaluate_multibase_query(RECOVERABLE["partial composite"][0], full)
    assert not ok and error == "La condición JOIN omite columnas de una clave compuesta aprobada."
    with pytest.raises(SecurityError) as info:
        from src.services.multibase_validation import validate_multibase_query
        validate_multibase_query(SECURITY["DELETE"][0], full)
    assert isinstance(info.value, ValueError) and info.value.code == "NOT_SINGLE_SELECT"
    assert SecurityError("x").category == "security", "unknown or default codes fail closed"
    # Paso 7.3.1: 'authorization' (valid but not authorized for the user context) is never recoverable.
    assert set(CODES.values()) == {"security", "recoverable", "internal", "authorization"}


def test_internal_errors_are_diagnosed_and_fail_closed(full, monkeypatch):
    import src.services.multibase_validation as V
    monkeypatch.setattr(V._Checker, "run", lambda self: (_ for _ in ()).throw(RecursionError()))
    diagnostic = diagnose_multibase_query(f"SELECT c.estado FROM {S}caso_ai AS c", full)
    assert diagnostic["code"] == "INTERNAL_ERROR" and diagnostic["category"] == "internal"
    monkeypatch.setattr(V._Checker, "run", lambda self: (_ for _ in ()).throw(KeyError("x")))
    assert diagnose_multibase_query(f"SELECT c.estado FROM {S}caso_ai AS c", full)["category"] == "internal"


# ---- authorized routes ------------------------------------------------------------------------
def _relations_in(route):
    return [r for hop in route["hops"] for r in hop["relations"]]


def test_routes_keep_composite_keys_collate_and_cardinality(full):
    routes = routes_between(full, S + "ate_individual", D + "CAF_PERSONA", columns=["per_id_persona", "PER_idPersona"])
    assert routes and routes[0]["path"] == ["ate_individual", "caso_ai", "CAF_PERSONA"]
    first_hop, second_hop = routes[0]["hops"]
    composite = next(r for r in first_hop["relations"] if r.get("composite"))
    assert "per_id_persona=per_id_persona" in composite["pairs"] and "caso_id=caso_id" in composite["pairs"]
    assert second_hop["relations"][0]["collate"] == "Latin1_General_100_CI_AS"
    assert all(r["cardinality"] for r in _relations_in(routes[0]))


def test_multiple_routes_are_offered_and_identity_routes_ranked_first(full):
    routes = routes_between(full, S + "ref_referencia", D + "CAF_PERSONA", columns=["per_id_persona", "PER_idPersona"])
    paths = [r["path"] for r in routes]
    assert ["ref_referencia", "vinculo_persona", "CAF_PERSONA"] in paths and len(routes) > 1
    assert routes[0]["preserves_join_columns"] is True and routes[0]["path"][1] == "vinculo_persona"
    assert len(routes) <= 3 and all(r["length"] <= 3 for r in routes)


def test_routes_list_every_relation_between_two_entities_and_invent_none(full):
    enabled = {r["join_condition"] for r in full.relationships}
    routes = routes_between(full, D + "CAF_MENOR", D + "CAF_CAT_SEXO")
    menor_hop = routes[0]["hops"][0]
    assert len(menor_hop["relations"]) == 4, "menor, madre, padre and encargado are all listed"
    for route in routes:
        assert all(r["join"] in enabled for r in _relations_in(route))


def test_relevant_routes_are_limited_to_the_error(full):
    unapproved = diagnose_multibase_query(RECOVERABLE["unapproved join"][0], full)
    routes = relevant_routes(full, unapproved)
    assert routes["between"] == ["ate_individual", "CAF_PERSONA"] and routes["direct"] == []
    assert len(json.dumps(routes)) < 12000
    composite = relevant_routes(full, diagnose_multibase_query(RECOVERABLE["partial composite"][0], full))
    assert composite["routes"] == [] and any(r.get("composite") for r in composite["direct"])
    assert relevant_routes(full, diagnose_multibase_query(RECOVERABLE["unknown column"][0], full)) == {}


# ---- self-correction ---------------------------------------------------------------------------
class Scripted:
    """Generator double: real prompt construction, scripted model answers."""
    def __init__(self, answers):
        from src.agent_generator_langchain import SQLQueryGeneratorAgent
        self.real = SQLQueryGeneratorAgent.__new__(SQLQueryGeneratorAgent)
        self.answers, self.calls, self.prompts = list(answers), 0, []

    def _next(self):
        self.calls += 1
        sql = self.answers.pop(0)
        if sql is None:
            return {"success": False, "sql": "", "error": "La pregunta es ambigua.", "strategy": "full_schema", "usage": {}}
        return {"success": True, "sql": sql, "error": "", "strategy": "full_schema", "usage": {}}

    def generate_from_context(self, question, context):
        return self._next()

    def correct_from_diagnostic(self, question, context, rejected_sql, diagnostic, routes):
        self.prompts.append(self.real.build_correction_messages(question, context, rejected_sql, diagnostic, routes))
        return self._next()


GOOD = (f"SELECT COUNT(*) AS n FROM {S}ate_individual AS t1 JOIN {S}caso_ai AS t2 "
        f"ON t1.caso_id = t2.caso_id AND t1.per_id_persona = t2.per_id_persona "
        f"JOIN {D}CAF_PERSONA AS t3 ON t3.PER_idPersona {COL} = t2.per_id_persona")


def test_successful_correction(full):
    generator = Scripted([RECOVERABLE["unapproved join"][0], GOOD])
    record = generate_with_autocorrection(generator, "¿Cuántas atenciones por persona registrada?", full)
    assert record["final"] == {"valid": True, "sql": GOOD, "status": "valid_after_correction", "source": "correction"}
    assert generator.calls == 2 and record["corrections_attempted"] == 1 and not record["first"]["valid"]
    system, human = generator.prompts[0]
    for expected in ("¿Cuántas atenciones por persona registrada?", "UNAPPROVED_JOIN", RECOVERABLE["unapproved join"][0],
                     "rutas_autorizadas_pertinentes", "vinculo_persona", "Corrección única", "No añadas filtros"):
        assert expected in human.content
    assert "Contexto multibase" in human.content, "the same authorized context is sent again"


def test_failed_correction_returns_a_controlled_error(full):
    generator = Scripted([RECOVERABLE["unapproved join"][0], RECOVERABLE["missing COLLATE"][0]])
    record = generate_with_autocorrection(generator, "q", full)
    assert record["final"]["status"] == "rejected_after_correction" and not record["final"]["valid"]
    assert record["final"]["sql"] == "" and generator.calls == 2
    assert "no se ejecutó ninguna consulta" in controlled_error(record)


def test_at_most_one_correction(full):
    generator = Scripted([RECOVERABLE["cartesian"][0], RECOVERABLE["cartesian"][0], GOOD])
    record = generate_with_autocorrection(generator, "q", full)
    assert MAX_CORRECTIONS == 1 and generator.calls == 2 and record["final"]["status"] == "rejected_after_correction"


@pytest.mark.parametrize("name", ["DELETE", "SELECT INTO", "master", "wrong database", "OPENROWSET"])
def test_security_violations_are_never_corrected(full, name):
    generator = Scripted([SECURITY[name][0], GOOD])
    record = generate_with_autocorrection(generator, "q", full)
    assert generator.calls == 1 and record["final"]["status"] == "not_recoverable_security" and record["final"]["sql"] == ""
    assert "seguridad" in controlled_error(record)


def test_internal_errors_abstentions_and_disabled_config_are_not_corrected(full, monkeypatch):
    generator = Scripted([None, GOOD])
    record = generate_with_autocorrection(generator, "q", full)
    assert generator.calls == 1 and record["final"]["status"] == "abstention_or_generation_error"
    generator = Scripted([RECOVERABLE["unapproved join"][0], GOOD])
    record = generate_with_autocorrection(generator, "q", full, AutocorrectionConfig(enabled=False))
    assert generator.calls == 1 and record["final"]["status"] == "autocorrection_disabled"
    import src.services.multibase_validation as V
    monkeypatch.setattr(V._Checker, "run", lambda self: (_ for _ in ()).throw(RecursionError()))
    generator = Scripted([f"SELECT c.estado FROM {S}caso_ai AS c", GOOD])
    record = generate_with_autocorrection(generator, "q", full)
    assert generator.calls == 1 and record["final"]["status"] == "not_recoverable_internal"


def test_configuration_from_environment():
    assert AutocorrectionConfig.from_env({}).enabled
    assert not AutocorrectionConfig.from_env({"SQL_AUTOCORRECTION": "0"}).enabled
    assert not AutocorrectionConfig.from_env({"SQL_AUTOCORRECTION": "off"}).enabled


def test_valid_first_attempt_makes_no_extra_call(full):
    generator = Scripted([GOOD, GOOD])
    record = generate_with_autocorrection(generator, "q", full)
    assert generator.calls == 1 and record["final"]["status"] == "valid_first" and record["correction"] is None


# ---- evaluation: rejected SQL is never executed -------------------------------------------------
def test_evaluation_executes_only_validated_sql(full):
    from scripts import evaluate_autocorrection as X
    executed = []

    def execute(sql, context, question):
        executed.append(sql)
        return {"columns": ["n"], "rows": [{"n": 1}], "row_count": 1, "truncated": False}

    item = {"id": "Q", "group": "nueva", "domain": "MULTIBASE", "answerable": True, "question": "q", "mode": "bag",
            "checks": {"tables": []}, "references": []}
    recorder = SimpleNamespace(calls=[])
    for answers in ([RECOVERABLE["unapproved join"][0], GOOD], [RECOVERABLE["unapproved join"][0], RECOVERABLE["cartesian"][0]],
                    [SECURITY["DELETE"][0]]):
        row = X.evaluate_item(item, [{"index": 0, "status": "ok", "columns": ["n"], "rows": [{"n": 1}], "truncated": False}],
                              full, Scripted(answers), recorder, AutocorrectionConfig(), execute)
        assert all(diagnose_multibase_query(sql, full)["ok"] for sql in executed)
    assert executed == [GOOD], "only the validated correction ran; rejected SQL never reached the executor"
