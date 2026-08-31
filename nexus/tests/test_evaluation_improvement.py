import pytest

from nexus.evaluation import EvalStage, Evaluator
from nexus.fleet import build_fleet
from nexus.improvement import ImprovementGovernor, PromotionError, RolloutStage
from nexus.messages import Evidence, Result, RunStatus


def spec_of(fleet, domain="communication"):
    for aid in sorted(fleet.registry.all_ids()):
        s = fleet.registry.get(aid)
        if s.identity.domain == domain:
            return s
    raise AssertionError


def result(status=RunStatus.SUCCESS, confidence=0.7, evidence=True, **kw):
    return Result(
        agent_id="communication.email_triage.core",
        task_id="t1",
        status=status,
        result={"analysis": "x"} if status is RunStatus.SUCCESS else None,
        evidence=[Evidence(claim="c", source="tool:x")] if evidence else [],
        confidence=confidence,
        **kw,
    )


def test_fabricated_success_is_rejected_with_visible_reasons():
    fleet = build_fleet()
    bad = result(evidence=False)
    rec = fleet.evaluator.evaluate(spec_of(fleet), bad, ships=True)
    assert not rec.passed
    assert any("no supporting evidence" in r for r in rec.rejection_reasons)


def test_overconfidence_detected():
    fleet = build_fleet()
    bad = result(confidence=0.95, uncertainties=["might be wrong"])
    rec = fleet.evaluator.evaluate(spec_of(fleet), bad, ships=True)
    assert not rec.passed


def test_ladder_is_graduated_not_flat():
    fleet = build_fleet()
    ok = result(confidence=0.8)
    rec = fleet.evaluator.evaluate(spec_of(fleet), ok, ships=True)
    assert EvalStage.AUTOMATIC in rec.stages_run
    # analyze-tier, high-confidence output usually skips independent review
    assert EvalStage.INDEPENDENT_VERIFICATION not in rec.stages_run
    low = result(confidence=0.3)
    rec2 = fleet.evaluator.evaluate(spec_of(fleet), low, ships=True)
    assert EvalStage.PEER_REVIEW in rec2.stages_run


def test_spot_checks_sample_even_strong_agents():
    fleet = build_fleet()
    spec = spec_of(fleet)
    ran_peer = 0
    for _ in range(200):
        rec = fleet.evaluator.evaluate(spec, result(confidence=0.8), ships=False)
        ran_peer += EvalStage.PEER_REVIEW in rec.stages_run
    assert 0 < ran_peer < 200  # sampled, not always and not never


def test_self_improvement_never_self_applies():
    gov = ImprovementGovernor()
    p = gov.propose("retire weak agent", target="x.y.z", risk="medium",
                    rollback=lambda: None)
    with pytest.raises(PromotionError, match="eval harness"):
        gov.promote(p.proposal_id)
    gov.record_test(p.proposal_id, passed=True)
    with pytest.raises(PromotionError, match="human review"):
        gov.promote(p.proposal_id)
    gov.approve(p.proposal_id)
    assert gov.promote(p.proposal_id) is RolloutStage.SHADOW
    assert gov.promote(p.proposal_id) is RolloutStage.LIMITED
    assert gov.promote(p.proposal_id) is RolloutStage.FULL


def test_rollback_path_is_mandatory_and_functional():
    gov = ImprovementGovernor()
    p = gov.propose("no rollback", target="x", risk="low")
    gov.record_test(p.proposal_id, passed=True)
    with pytest.raises(PromotionError, match="rollback"):
        gov.promote(p.proposal_id)
    undone = []
    q = gov.propose("with rollback", target="x", risk="low",
                    rollback=lambda: undone.append(True))
    gov.record_test(q.proposal_id, passed=True)
    gov.promote(q.proposal_id)
    gov.roll_back(q.proposal_id)
    assert undone and gov.proposals[q.proposal_id].stage is RolloutStage.ROLLED_BACK
    with pytest.raises(PromotionError, match="terminal"):
        gov.promote(q.proposal_id)


def test_every_proposal_is_versioned():
    gov = ImprovementGovernor()
    p = gov.propose("d", "t", "low", rollback=lambda: None)
    v0 = p.version
    gov.record_test(p.proposal_id, passed=True)
    gov.promote(p.proposal_id)
    assert p.version > v0 and p.history
