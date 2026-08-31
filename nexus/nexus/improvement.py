"""Governed self-improvement.

The system may propose fixes for weak agents, poor routing, expensive
workflows, and recurring failures -- but never applies a behavioral change to
production on its own.  Every proposal is versioned, tested, promoted through
a staged rollout with a rollback path, and human-reviewed above low risk.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from enum import Enum
from typing import Callable


class RolloutStage(str, Enum):
    PROPOSED = "proposed"
    TESTED = "tested"
    SHADOW = "shadow"
    LIMITED = "limited"
    FULL = "full"
    ROLLED_BACK = "rolled_back"
    REJECTED = "rejected"


_ORDER = [RolloutStage.PROPOSED, RolloutStage.TESTED, RolloutStage.SHADOW,
          RolloutStage.LIMITED, RolloutStage.FULL]


class PromotionError(Exception):
    pass


@dataclass
class ChangeProposal:
    proposal_id: str
    description: str
    target: str  # agent id, router config key, etc.
    risk: str  # "low" | "medium" | "high"
    version: int = 1
    stage: RolloutStage = RolloutStage.PROPOSED
    test_passed: bool = False
    human_approved: bool = False
    rollback: Callable[[], None] | None = None
    history: list[RolloutStage] = field(default_factory=list)


class ImprovementGovernor:
    def __init__(self) -> None:
        self.proposals: dict[str, ChangeProposal] = {}

    def propose(self, description: str, target: str, risk: str,
                rollback: Callable[[], None] | None = None) -> ChangeProposal:
        p = ChangeProposal(uuid.uuid4().hex, description, target, risk,
                           rollback=rollback)
        self.proposals[p.proposal_id] = p
        return p

    def record_test(self, proposal_id: str, passed: bool) -> None:
        p = self.proposals[proposal_id]
        p.test_passed = passed
        if passed and p.stage is RolloutStage.PROPOSED:
            self._move(p, RolloutStage.TESTED)

    def approve(self, proposal_id: str) -> None:
        self.proposals[proposal_id].human_approved = True

    def promote(self, proposal_id: str) -> RolloutStage:
        """Advance one stage; fails closed if gates are not met."""
        p = self.proposals[proposal_id]
        if p.stage in (RolloutStage.ROLLED_BACK, RolloutStage.REJECTED):
            raise PromotionError(f"{proposal_id} is terminal ({p.stage.value})")
        if not p.test_passed:
            raise PromotionError(f"{proposal_id} has not passed the eval harness")
        if p.risk != "low" and not p.human_approved:
            raise PromotionError(
                f"{proposal_id} risk={p.risk} requires human review before promotion"
            )
        if p.rollback is None:
            raise PromotionError(f"{proposal_id} has no rollback path")
        idx = _ORDER.index(p.stage)
        if idx + 1 >= len(_ORDER):
            raise PromotionError(f"{proposal_id} already at full rollout")
        self._move(p, _ORDER[idx + 1])
        return p.stage

    def roll_back(self, proposal_id: str) -> None:
        p = self.proposals[proposal_id]
        if p.rollback is not None:
            p.rollback()
        self._move(p, RolloutStage.ROLLED_BACK)

    @staticmethod
    def _move(p: ChangeProposal, stage: RolloutStage) -> None:
        p.history.append(p.stage)
        p.stage = stage
        p.version += 1
