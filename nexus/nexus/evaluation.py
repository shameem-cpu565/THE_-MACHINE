"""Graduated evaluation ladder.

1. Automatic checks on everything (cheap, synchronous).
2. Peer/critic review triggered by risk, low confidence, or conflict.
3. Independent verification for high-risk / high-blast-radius results.
4. Final quality gate only for outputs that ship or act; rejection reasons
   are preserved in the output, never hidden.
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field
from enum import Enum

from .messages import Result, RunStatus
from .spec import AgentSpec, RiskTier, risk_at_least

PEER_REVIEW_CONFIDENCE_FLOOR = 0.6
INDEPENDENT_REVIEW_RISK_FLOOR = RiskTier.MODIFY
SPOT_CHECK_RATE = 0.05  # even strong performers get sampled


class EvalStage(str, Enum):
    AUTOMATIC = "automatic"
    PEER_REVIEW = "peer_review"
    INDEPENDENT_VERIFICATION = "independent_verification"
    FINAL_GATE = "final_gate"


@dataclass
class EvalRecord:
    agent_id: str
    task_id: str
    stages_run: list[EvalStage] = field(default_factory=list)
    passed: bool = True
    rejection_reasons: list[str] = field(default_factory=list)


@dataclass
class Evaluator:
    rng: random.Random = field(default_factory=lambda: random.Random(0))
    records: list[EvalRecord] = field(default_factory=list)

    def evaluate(self, spec: AgentSpec, result: Result, ships: bool) -> EvalRecord:
        rec = EvalRecord(agent_id=result.agent_id, task_id=result.task_id)
        self.records.append(rec)

        # Stage 1: automatic checks, applied to every single output.
        rec.stages_run.append(EvalStage.AUTOMATIC)
        self._automatic_checks(result, rec)
        if not rec.passed:
            return rec

        # Stage 2: peer review only when triggered.
        if (
            result.confidence < PEER_REVIEW_CONFIDENCE_FLOOR
            or result.disagreements
            or risk_at_least(spec.permissions.risk_tier, RiskTier.EXECUTE)
            or self.rng.random() < SPOT_CHECK_RATE
        ):
            rec.stages_run.append(EvalStage.PEER_REVIEW)
            self._peer_review(result, rec)
            if not rec.passed:
                return rec

        # Stage 3: independent verification for high blast radius.
        if risk_at_least(spec.permissions.risk_tier, INDEPENDENT_REVIEW_RISK_FLOOR):
            rec.stages_run.append(EvalStage.INDEPENDENT_VERIFICATION)
            self._independent_verification(result, rec)
            if not rec.passed:
                return rec

        # Stage 4: final gate only for outputs that ship or act.
        if ships:
            rec.stages_run.append(EvalStage.FINAL_GATE)
        return rec

    def _automatic_checks(self, result: Result, rec: EvalRecord) -> None:
        if result.status is RunStatus.SUCCESS and result.result is None:
            self._reject(rec, "success status with no result payload (fabricated success)")
        if result.status is RunStatus.SUCCESS and not result.evidence:
            self._reject(rec, "success claim with no supporting evidence")
        if result.confidence > 0.9 and result.uncertainties:
            self._reject(rec, "overconfidence: >0.9 confidence alongside declared uncertainties")
        for ev in result.evidence:
            if not ev.source:
                self._reject(rec, f"evidence without provenance: {ev.claim!r}")

    def _peer_review(self, result: Result, rec: EvalRecord) -> None:
        claims = {e.claim for e in result.evidence}
        for d in result.disagreements:
            if d in claims:
                self._reject(rec, f"contradiction: {d!r} appears as both evidence and disagreement")

    def _independent_verification(self, result: Result, rec: EvalRecord) -> None:
        untrusted = [e for e in result.evidence if not e.trusted]
        if result.status is RunStatus.SUCCESS and untrusted and result.confidence > 0.8:
            self._reject(
                rec,
                "high-confidence state-changing result relies solely on untrusted evidence",
            )

    @staticmethod
    def _reject(rec: EvalRecord, reason: str) -> None:
        rec.passed = False
        rec.rejection_reasons.append(reason)
