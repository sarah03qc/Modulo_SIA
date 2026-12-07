"""Paso 5.3.2: quota profiles, pacing, resumable benchmark run and comparison (no Groq, no SQL Server)."""
import json
import pickle
from pathlib import Path
from types import SimpleNamespace

import pytest

from scripts import evaluate_architectures as A
from scripts import evaluate_ideal_context as E
from src import provider_limits as P

ROOT = Path(__file__).resolve().parents[1]


class NoEmbeddings:
    def encode(self, *args, **kwargs):
        raise AssertionError("embedding requested")

    def get_sentence_embedding_dimension(self):
        return 384


@pytest.fixture(scope="module")
def graph():
    with (ROOT / "artifacts" / "multibase" / "graph.pkl").open("rb") as handle:
        return pickle.load(handle)


@pytest.fixture(scope="module")
def explorer():
    from src.explorador import Explorer
    return Explorer(multibase=True, model=NoEmbeddings(), retrieval_strategy="lexical")


@pytest.fixture()
def questions():
    return A.load_questions()


# ---- quota profiles -------------------------------------------------------------------------
def test_profiles_and_developer_confirmation():
    free = P.resolve("free")
    assert (free.tpm, free.rpm, free.tpd, free.rpd) == (8000, 30, 200000, 1000) and free.request_limit == 7600
    with pytest.raises(P.QuotaError, match="confirm"):
        P.resolve("developer")
    developer = P.resolve("developer", confirm_developer=True)
    assert developer.tpm == 250000 and developer.request_limit == 131072, "never above the context window"
    assert P.resolve("free", tpd=150000).tpd == 150000


def test_developer_profile_does_not_block_the_full_schema(graph, questions):
    from src.context_providers import FullSchemaProvider
    from src.agent_generator_langchain import SQLQueryGeneratorAgent
    items, _ = questions
    generator = SQLQueryGeneratorAgent.__new__(SQLQueryGeneratorAgent)
    size, _ = A.request_size(generator, items[0]["question"], FullSchemaProvider(graph).build(items[0]["question"]))
    assert size["estimated_input_tokens_max"] > P.resolve("free").request_limit
    assert size["estimated_input_tokens_max"] < P.resolve("developer", confirm_developer=True).request_limit


def test_explorer_pacing_follows_the_profile(explorer, monkeypatch):
    import src.agent_explorador_langchain as module
    monkeypatch.setattr(module, "build_llm", lambda *a, **k: SimpleNamespace(bind_tools=lambda *x, **y: None))
    environ = {}
    P.apply_to_explorer_environment(P.resolve("developer", confirm_developer=True), environ)
    monkeypatch.setenv("GROQ_EXPLORER_TPM_LIMIT", environ["GROQ_EXPLORER_TPM_LIMIT"])
    agent = module.AgentExplorerLC(explorer, "groq", "openai/gpt-oss-120b")
    assert agent.tpm_limit == 250000 and agent.context_budget_tokens == 6000, "selection budget unchanged"


def make_pacer(profile, history=()):
    now, slept = [1000.0], []

    def sleep(seconds):
        slept.append(seconds)
        now[0] += seconds
    return P.QuotaPacer(profile, clock=lambda: now[0], sleep=sleep, history=history), now, slept


def test_pacer_waits_for_tpm_and_rpm():
    pacer, now, slept = make_pacer(P.resolve("free"))
    assert pacer.wait(5000) == 0
    pacer.spend(5000)
    assert pacer.wait(3000) > 0 and slept
    rpm = P.QuotaPacer(P.QuotaProfile("t", tpm=10**6, rpm=2, tpd=None, rpd=None, margin=1.0),
                       clock=lambda: now[0], sleep=lambda s: now.__setitem__(0, now[0] + s))
    rpm.spend(1), rpm.spend(1)
    assert rpm.wait(1) > 0


def test_pacer_stops_at_the_daily_budget_and_restores_history():
    profile = P.QuotaProfile("t", tpm=10**6, rpm=1000, tpd=10000, rpd=None, margin=1.0)
    pacer, now, _ = make_pacer(profile)
    pacer.spend(9000)
    with pytest.raises(P.DailyQuotaExhausted):
        pacer.wait(2000)
    restored = P.QuotaPacer(profile, clock=lambda: now[0], sleep=lambda s: None, history=pacer.history())
    with pytest.raises(P.DailyQuotaExhausted):
        restored.check_daily(2000)
    now[0] += 86401
    restored.check_daily(2000)


def test_cost_uses_configured_prices():
    assert P.cost(1_000_000, 1_000_000) == pytest.approx(P.PRICES["input_per_million"] + P.PRICES["output_per_million"])


# ---- resumable benchmark ------------------------------------------------------------------
class FakeGenerator:
    def __init__(self, recorder, reply):
        from src.agent_generator_langchain import SQLQueryGeneratorAgent
        self.real, self.recorder, self.reply, self.calls = SQLQueryGeneratorAgent.__new__(SQLQueryGeneratorAgent), recorder, reply, 0

    def build_multibase_messages(self, question, context):
        return self.real.build_multibase_messages(question, context)

    def generate_from_context(self, question, context):
        self.calls += 1
        try:
            self.recorder.invoke([])
        except Exception:
            return {"success": False, "sql": "", "error": "x", "strategy": context.strategy}
        return self.reply(question, context)


def usage(messages):
    return SimpleNamespace(usage_metadata={"input_tokens": 3000, "output_tokens": 400, "total_tokens": 3400})


def setup_run(questions, explorer, ids, reply, invoke=usage, profile=None):
    from src.context_providers import DeterministicRetrievalProvider
    items, references = questions
    items = [i for i in items if i["id"] in ids]
    recorder = E.RecordingLLM(SimpleNamespace(invoke=invoke))
    generator = FakeGenerator(recorder, reply)
    pacer, _, _ = make_pacer(profile or P.QuotaProfile("t", tpm=10**6, rpm=1000, tpd=None, rpd=None))
    return items, references, {"B": DeterministicRetrievalProvider(explorer)}, generator, recorder, pacer


def reference_executor(questions):
    _, references = questions

    def execute(sql, context, question):
        for qid, runs in references.items():
            if any(sql == item["references"][0] for item in questions[0] if item["id"] == qid):
                ref = runs[0]
                return {k: ref[k] for k in ("columns", "rows", "row_count", "truncated")}
        raise AssertionError("unexpected SQL")
    return execute


def correct_reply(questions):
    by_question = {i["question"]: i["references"][0] for i in questions[0]}
    return lambda q, c: {"success": True, "sql": by_question[q], "error": "", "strategy": c.strategy}


def test_benchmark_saves_after_each_row_and_resumes_without_new_requests(graph, questions, explorer):
    items, references, providers, generator, recorder, pacer = setup_run(questions, explorer, {"SIA-1", "SIA-5"},
                                                                          correct_reply(questions))
    saved, state = [], {"rows": [], "events": [], "time_references": {}}
    finished = A.benchmark(graph, items, references, ["B"], providers, generator, recorder, pacer, state,
                           lambda s: saved.append(len(s["rows"])), request_limit=7600, today="2026-12-07",
                           execute=reference_executor(questions), run_references=lambda g, i: pytest.fail("no date dependency"))
    assert finished and saved == [1, 2] and generator.calls == 2
    assert all(r["execution_accuracy"] and r["cost_usd"] > 0 and r["kind"] == "catalogo" for r in state["rows"])
    again = A.benchmark(graph, items, references, ["B"], providers, generator, recorder, pacer, state,
                        lambda s: saved.append(len(s["rows"])), request_limit=7600, today="2026-12-08",
                        execute=reference_executor(questions))
    assert again and generator.calls == 2, "completed rows are never requested again"


def test_benchmark_stops_cleanly_on_the_daily_quota(graph, questions, explorer):
    profile = P.QuotaProfile("t", tpm=10**6, rpm=1000, tpd=9000, rpd=None, margin=1.0)
    items, references, providers, generator, recorder, pacer = setup_run(questions, explorer, {"SIA-1", "SIA-5"},
                                                                          correct_reply(questions), profile=profile)
    state = {"rows": [], "events": [], "time_references": {}}
    finished = A.benchmark(graph, items, references, ["B"], providers, generator, recorder, pacer, state, lambda s: None,
                           request_limit=7600, today="2026-12-07", execute=reference_executor(questions))
    assert not finished and len(state["rows"]) == 1 and state["events"][-1]["event"] == "daily_quota_stop"
    assert state["quota_history"], "spent tokens are stored for the next run"


def test_provider_errors_are_kept_unless_retry_is_requested(graph, questions, explorer):
    class Unavailable(Exception):
        status_code = 503

    def fail(messages):
        raise Unavailable("down")

    items, references, providers, generator, recorder, pacer = setup_run(questions, explorer, {"SIA-1"}, correct_reply(questions), fail)
    state = {"rows": [], "events": [], "time_references": {}}
    A.benchmark(graph, items, references, ["B"], providers, generator, recorder, pacer, state, lambda s: None,
                request_limit=7600, today="d", execute=reference_executor(questions))
    assert state["rows"][0]["provider_error"] and state["rows"][0]["error_origin"] == "proveedor"
    generator.recorder.llm = SimpleNamespace(invoke=usage)
    A.benchmark(graph, items, references, ["B"], providers, generator, recorder, pacer, state, lambda s: None,
                request_limit=7600, today="d", execute=reference_executor(questions))
    assert generator.calls == 1, "not retried by default"
    A.benchmark(graph, items, references, ["B"], providers, generator, recorder, pacer, state, lambda s: None,
                request_limit=7600, today="d", execute=reference_executor(questions), retry_provider_errors=True)
    assert generator.calls == 2 and not state["rows"][0]["provider_error"]


def test_common_time_reference_is_computed_once_per_date(graph, questions):
    items, references = questions
    calls = []

    def fresh(graph, dependent):
        calls.append([i["id"] for i in dependent])
        return {i["id"]: [{"index": 0, "status": "ok", "columns": ["edad"], "rows": [], "row_count": 0, "truncated": False}]
                for i in dependent}

    state = {}
    first = A.time_reference(graph, items, references, state, "2026-12-07", fresh)
    second = A.time_reference(graph, items, references, state, "2026-12-07", fresh)
    assert calls == [["EV-7"]] and first["EV-7"] == second["EV-7"] != references["EV-7"]
    assert next(i for i in items if i["id"] == "EV-7")["_frozen_references"] == references["EV-7"]
    assert first["SIA-1"] == references["SIA-1"], "frozen references unchanged"


def test_resume_refuses_a_different_configuration(tmp_path):
    header = A.run_header({"name": "free"}, "m", "m", {"prompt_version": "5.3.1"}, ["A"], ["SIA-1"])
    path = tmp_path / "bench.json"
    A.save_state(path, A.load_state(path, header))
    assert A.load_state(path, header)["header"] == header
    other = dict(header, metadata={"prompt_version": "otra"})
    with pytest.raises(SystemExit):
        A.load_state(path, other)


# ---- comparison ---------------------------------------------------------------------------
def row(arch, qid, *, ok=True, status="ok", domain="SIA", kind="catalogo", origin=None, provider=False):
    return {"architecture": arch, "id": qid, "domain": domain, "kind": kind, "set": "known", "status": status,
            "provider_error": provider, "execution_accuracy": ok and status == "ok", "structural_checks": {},
            "error_origin": origin, "retrieval": {"input_tokens": 100, "output_tokens": 10},
            "generation": {"input_tokens": 1000, "output_tokens": 100}}


def test_comparison_common_subset_groups_and_disagreements():
    rows = [row("A", "Q1", status="budget_blocked", ok=False, origin="limite_de_cuota"), row("B", "Q1"), row("C", "Q1"),
            row("A", "Q2"), row("B", "Q2", ok=False, status="inaccurate", origin="recuperacion"), row("C", "Q2", domain="SIA"),
            row("A", "Q3", domain="MULTIBASE", kind="cotidiana"), row("B", "Q3", domain="MULTIBASE", kind="cotidiana"),
            row("C", "Q3", domain="MULTIBASE", kind="cotidiana", ok=False, status="clarification", origin="abstencion_recuperacion")]
    out = A.compare(rows)
    assert out["common_subset"]["questions"] == ["Q2", "Q3"]
    assert out["all_questions"]["A"]["blocked_or_provider"] == 1 and out["all_questions"]["A"]["correct"] == 2
    assert out["common_subset"]["results"]["B"]["correct"] == 1
    disagreement = {d["id"]: d for d in out["disagreements"]}
    assert disagreement["Q2"]["failed"] == {"B": "recuperacion"} and disagreement["Q3"]["failed"] == {"C": "abstencion_recuperacion"}
    assert "Q1" not in disagreement, "a quota block is not counted as a model error"
    assert out["groups"]["kind=cotidiana"]["C"]["correct"] == 0 and out["all_questions"]["B"]["cost_usd"] > 0


def test_cli_requires_confirmations(monkeypatch):
    monkeypatch.setenv("SQLSERVER_MAX_ROWS", "200")
    with pytest.raises(SystemExit, match="confirm"):
        A.main(["run", "--quota-profile", "developer", "--confirm-llm-calls"])
    with pytest.raises(SystemExit, match="confirm-llm-calls"):
        A.main(["run", "--quota-profile", "free"])
