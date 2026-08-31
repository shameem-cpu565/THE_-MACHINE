"""Typed collaboration contracts.

Agents cooperate through these schema-validated messages only -- never
free-form chatter.  Output that fails validation fails closed downstream.
"""
from __future__ import annotations

from enum import Enum
from typing import Optional

from pydantic import Field

from .spec import StrictModel


class RunStatus(str, Enum):
    SUCCESS = "success"
    PARTIAL_SUCCESS = "partial_success"
    INSUFFICIENT_EVIDENCE = "insufficient_evidence"
    RETRY = "retry"
    ESCALATE_TO_ALTERNATE_AGENT = "escalate_to_alternate_agent"
    CONFLICT_DETECTED = "conflict_detected"
    TOOL_FAILURE = "tool_failure"
    POLICY_BLOCKED = "policy_blocked"
    UNSAFE_ACTION_BLOCKED = "unsafe_action_blocked"
    BUDGET_EXCEEDED = "budget_exceeded"
    TIMEOUT = "timeout"
    SCHEMA_FAILURE = "schema_failure"
    HUMAN_ESCALATION = "human_escalation"


NON_SUCCESS = {s for s in RunStatus if s is not RunStatus.SUCCESS}


class TaskEnvelope(StrictModel):
    task_id: str
    task: str
    constraints: list[str] = Field(default_factory=list)
    budget_remaining_usd: float = Field(ge=0)
    token_budget_remaining: int = Field(ge=0)
    deadline_seconds: float = Field(gt=0)
    owner_id: str
    authority_context: str
    recursion_depth: int = Field(ge=0, default=0)


class Handoff(StrictModel):
    from_agent: str
    to_agent: str
    subtask: str
    prior_findings: list[str] = Field(default_factory=list)
    expected_output_schema: dict


class Evidence(StrictModel):
    claim: str
    source: str = Field(description="provenance -- tool call id, URL, doc ref")
    trusted: bool = False


class Result(StrictModel):
    agent_id: str
    task_id: str
    status: RunStatus
    result: Optional[dict] = None
    evidence: list[Evidence] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    uncertainties: list[str] = Field(default_factory=list)
    disagreements: list[str] = Field(default_factory=list)
    recommendations: list[str] = Field(default_factory=list)
    confidence: float = Field(ge=0.0, le=1.0)
    failure_reason: Optional[str] = None
    rejection_reasons: list[str] = Field(default_factory=list)


class ReviewRequest(StrictModel):
    requested_by: str
    task_id: str
    reason: str
    context_summary: str
    target: str = Field(description="agent id, 'coordinator', or 'human'")


class CompletionSignal(StrictModel):
    task_id: str
    agent_id: str
    status: RunStatus
    partial: bool = False
    detail: str = ""
