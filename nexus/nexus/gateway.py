"""Execution gateway: the ONE choke-point for every state-changing or
tool-invoking action.

Audit logging, permission enforcement, sensitivity gating, human-approval
gating, idempotency, and rate limiting all live here.  There is no second
path: specialists receive a handle to this gateway and nothing else.
"""
from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Optional

from .observability import Tracer
from .security import UntrustedContent, quarantine, validate_outbound_url
from .spec import AgentSpec, DataSensitivity, RiskTier, risk_at_least

APPROVAL_REQUIRED_FLOOR = RiskTier.MODIFY  # modify and irreversible need a human


class ApprovalDecision(str, Enum):
    APPROVED = "approved"
    DENIED = "denied"
    PENDING = "pending"


class PolicyViolation(Exception):
    pass


class ApprovalRequired(Exception):
    def __init__(self, request_id: str, message: str) -> None:
        super().__init__(message)
        self.request_id = request_id


@dataclass(frozen=True)
class ToolDefinition:
    name: str
    risk_tier: RiskTier
    data_sensitivity: DataSensitivity
    handler: Callable[..., Any]
    fetches_external_content: bool = False


@dataclass
class AuditEntry:
    entry_id: str
    ts: float
    agent_id: str
    tool: str
    args_summary: str
    outcome: str
    approval_id: Optional[str] = None


@dataclass
class ApprovalRequest:
    request_id: str
    agent_id: str
    tool: str
    args_summary: str
    decision: ApprovalDecision = ApprovalDecision.PENDING


class HumanApprovalQueue:
    """The human-in-the-loop gate for modify/irreversible actions."""

    def __init__(self) -> None:
        self.requests: dict[str, ApprovalRequest] = {}

    def submit(self, agent_id: str, tool: str, args_summary: str) -> ApprovalRequest:
        req = ApprovalRequest(uuid.uuid4().hex, agent_id, tool, args_summary)
        self.requests[req.request_id] = req
        return req

    def decide(self, request_id: str, decision: ApprovalDecision) -> None:
        self.requests[request_id].decision = decision


class ExecutionGateway:
    def __init__(self, tracer: Tracer, approvals: HumanApprovalQueue) -> None:
        self._tools: dict[str, ToolDefinition] = {}
        self._tracer = tracer
        self._approvals = approvals
        self.audit_log: list[AuditEntry] = []
        self._idempotency: dict[str, Any] = {}
        self._rate: dict[str, list[float]] = {}

    def register_tool(self, tool: ToolDefinition) -> None:
        if tool.name in self._tools:
            raise ValueError(f"tool {tool.name} already registered")
        self._tools[tool.name] = tool

    def invoke(
        self,
        spec: AgentSpec,
        tool_name: str,
        args: dict[str, Any],
        idempotency_key: str | None = None,
        approval_id: str | None = None,
    ) -> UntrustedContent | Any:
        """The single path for every tool invocation. Fails closed."""
        entry = AuditEntry(
            entry_id=uuid.uuid4().hex,
            ts=time.time(),
            agent_id=spec.identity.agent_id,
            tool=tool_name,
            args_summary=str(sorted(args))[:200],
            outcome="pending",
            approval_id=approval_id,
        )
        self.audit_log.append(entry)
        try:
            tool = self._tools.get(tool_name)
            if tool is None:
                raise PolicyViolation(f"unknown tool {tool_name!r}")
            self._enforce(spec, tool, approval_id, entry)
            self._rate_limit(spec)
            if idempotency_key is not None and idempotency_key in self._idempotency:
                entry.outcome = "idempotent_replay"
                return self._idempotency[idempotency_key]
            if tool.fetches_external_content and "url" in args:
                validate_outbound_url(args["url"])
            raw = tool.handler(**args)
            result: Any = raw
            if tool.fetches_external_content or isinstance(raw, str):
                result = quarantine(str(raw), source=f"tool:{tool_name}")
            if idempotency_key is not None:
                self._idempotency[idempotency_key] = result
            entry.outcome = "ok"
            self._tracer.log(
                "info", "tool_invocation", agent_id=spec.identity.agent_id,
                tool=tool_name, outcome="ok",
            )
            return result
        except Exception as exc:
            if entry.outcome == "pending":
                entry.outcome = f"blocked:{type(exc).__name__}"
            self._tracer.log(
                "warning", "tool_invocation_blocked",
                agent_id=spec.identity.agent_id, tool=tool_name, error=str(exc),
            )
            raise

    def _enforce(
        self,
        spec: AgentSpec,
        tool: ToolDefinition,
        approval_id: str | None,
        entry: AuditEntry,
    ) -> None:
        perms = spec.permissions
        if tool.name not in perms.tool_allowlist:
            raise PolicyViolation(
                f"{spec.identity.agent_id} has no allow-list entry for {tool.name}"
            )
        if tool.name in perms.forbidden_actions:
            raise PolicyViolation(f"{tool.name} is on the forbidden-action list")
        # The agent's own scoped grant applies -- never a caller's broader one,
        # and a declared risk tier is never reassigned downward.
        if not risk_at_least(perms.risk_tier, tool.risk_tier):
            raise PolicyViolation(
                f"{spec.identity.agent_id} risk tier {perms.risk_tier.value} "
                f"< tool requirement {tool.risk_tier.value}"
            )
        if (
            tool.data_sensitivity is not DataSensitivity.PUBLIC
            and tool.data_sensitivity not in perms.data_sensitivity
        ):
            raise PolicyViolation(
                f"{spec.identity.agent_id} not granted sensitivity "
                f"{tool.data_sensitivity.value}; no path to that data"
            )
        if risk_at_least(tool.risk_tier, APPROVAL_REQUIRED_FLOOR):
            if approval_id is None:
                req = self._approvals.submit(
                    spec.identity.agent_id, tool.name, entry.args_summary
                )
                raise ApprovalRequired(
                    req.request_id,
                    f"{tool.name} ({tool.risk_tier.value}) requires human approval",
                )
            req = self._approvals.requests.get(approval_id)
            if req is None or req.decision is not ApprovalDecision.APPROVED:
                raise PolicyViolation(f"approval {approval_id} not granted")
            entry.approval_id = approval_id

    def _rate_limit(self, spec: AgentSpec) -> None:
        now = time.monotonic()
        window = self._rate.setdefault(spec.identity.agent_id, [])
        window[:] = [t for t in window if now - t < 60.0]
        if len(window) >= spec.operating_limits.rate_limit_per_minute:
            raise PolicyViolation(
                f"{spec.identity.agent_id} exceeded rate limit "
                f"{spec.operating_limits.rate_limit_per_minute}/min"
            )
        window.append(now)
