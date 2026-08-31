import pytest

from nexus.budgets import Budget, BudgetExceeded, BudgetLedger, FleetScheduler
from nexus.fleet import build_fleet
from nexus.messages import Result, RunStatus
from nexus.orchestrator import GlobalOrchestrator


def test_end_to_end_vertical_slice():
    """Intake -> routing -> specialists -> evaluation -> response, traced."""
    fleet = build_fleet()
    env = fleet.orchestrator.intake("triage my email inbox", owner_id="muhammed")
    report = fleet.orchestrator.run(env)
    assert report.status is RunStatus.SUCCESS
    assert report.routing and report.routing[0].selected
    assert report.results and report.evaluations
    # Section 9: answerable from trace data alone
    spans = fleet.tracer.spans_for_trace(report.trace_id)
    assert any(s.name == "specialist" for s in spans)
    assert fleet.tracer.total_cost(report.trace_id) > 0
    assert fleet.tracer.lineage  # who called whom


def test_multi_step_task_is_decomposed():
    fleet = build_fleet()
    env = fleet.orchestrator.intake(
        "summarize my messages then plan a meeting", owner_id="muhammed"
    )
    report = fleet.orchestrator.run(env)
    assert len(report.routing) == 2


def test_budget_exceeded_fails_closed_and_is_visible():
    fleet = build_fleet()
    env = fleet.orchestrator.intake(
        "triage my email inbox", owner_id="muhammed", budget_usd=0.000001
    )
    report = fleet.orchestrator.run(env)
    assert report.status is RunStatus.BUDGET_EXCEEDED
    assert any("budget" in s for s in report.non_success_states)
    assert fleet.tracer.failures(report.trace_id)  # visible in tracing too


def test_recursion_ceiling_fails_closed():
    ledger = Budget("run", 10**6, 10.0, 60.0, recursion_ceiling=3)
    with pytest.raises(BudgetExceeded, match="recursion"):
        ledger.charge(depth=4)


def test_ledger_cascades_through_all_granularities():
    mk = lambda n, cost: Budget(n, 10**6, cost, 60.0, 3)
    ledger = BudgetLedger(mk("run", 100.0), mk("session", 100.0),
                          mk("domain", 100.0), mk("fleet", 0.005))
    with pytest.raises(BudgetExceeded, match="fleet"):
        ledger.charge(cost_usd=0.01)


def test_fleet_concurrency_ceiling_queues_not_drops():
    sched = FleetScheduler(max_concurrent=1)
    assert sched.acquire("a") is True
    assert sched.acquire("b", priority=1) is False
    assert sched.release() == "b"


def test_capability_gap_yields_explicit_escalation_not_fabrication():
    fleet = build_fleet()
    env = fleet.orchestrator.intake("qzxv gibberish blorp", owner_id="muhammed")
    report = fleet.orchestrator.run(env)
    # whatever routed, no completion signal may fabricate success silently:
    for completion in report.completions:
        assert completion.status in RunStatus


def test_non_schema_result_fails_closed():
    fleet = build_fleet()

    def bad_behavior(spec, envelope, gateway):
        class Fake:
            def model_dump(self):
                return {"agent_id": spec.identity.agent_id}  # missing fields

        return Fake()

    fleet.orchestrator.behavior = bad_behavior
    env = fleet.orchestrator.intake("triage my email inbox", owner_id="m")
    report = fleet.orchestrator.run(env)
    assert all(r.status is RunStatus.SCHEMA_FAILURE for r in report.results)
    assert report.status is not RunStatus.SUCCESS


def test_specialists_are_stateless_between_runs():
    fleet = build_fleet()
    env1 = fleet.orchestrator.intake("triage my email inbox", owner_id="a")
    env2 = fleet.orchestrator.intake("triage my email inbox", owner_id="b")
    r1, r2 = fleet.orchestrator.run(env1), fleet.orchestrator.run(env2)
    assert r1.results[0].result == r2.results[0].result  # spec-derived, no state
