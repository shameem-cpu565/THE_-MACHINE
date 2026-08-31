"""Orchestration tiers.

Intake -> Global Orchestrator -> Task Planner -> Capability Router ->
Domain Coordinators -> Specialist Agents -> Capability Surface (gateway).

The Global Orchestrator owns budget/policy/session state and never calls a
tool directly.  Specialists are stateless: instantiated from a spec on
demand, they carry no durable state of their own.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Callable, Optional, Protocol

from .budgets import Budget, BudgetExceeded, BudgetLedger, FleetScheduler
from .evaluation import EvalRecord, Evaluator
from .gateway import ApprovalRequired, ExecutionGateway, PolicyViolation
from .messages import (
    CompletionSignal,
    Result,
    RunStatus,
    TaskEnvelope,
)
from .observability import CostRecord, Tracer
from .registry import Registry
from .router import Router, RoutingDecision
from .spec import AgentSpec, SpecValidationError

MAX_RECURSION_DEPTH = 3


@dataclass(frozen=True)
class Subtask:
    subtask_id: str
    description: str
    depends_on: tuple[str, ...] = ()


class SpecialistBehavior(Protocol):
    """The runtime a specialist spec is interpreted with at call time."""

    def __call__(
        self, spec: AgentSpec, envelope: TaskEnvelope, gateway: ExecutionGateway
    ) -> Result: ...


def default_behavior(
    spec: AgentSpec, envelope: TaskEnvelope, gateway: ExecutionGateway
) -> Result:
    """Analysis-only default: produces a structured result with no tool use."""
    from .messages import Evidence

    return Result(
        agent_id=spec.identity.agent_id,
        task_id=envelope.task_id,
        status=RunStatus.SUCCESS,
        result={"analysis": f"{spec.contract.mission} applied to: {envelope.task}"},
        evidence=[
            Evidence(claim="task text analyzed", source=f"envelope:{envelope.task_id}")
        ],
        confidence=0.7,
    )


class TaskPlanner:
    """Decomposes a goal into a dependency graph of subtasks."""

    def plan(self, task: str) -> list[Subtask]:
        parts = [p.strip() for p in task.split(" then ") if p.strip()]
        subtasks: list[Subtask] = []
        prev: Optional[str] = None
        for part in parts or [task]:
            sid = uuid.uuid4().hex[:8]
            subtasks.append(
                Subtask(sid, part, depends_on=(prev,) if prev else ())
            )
            prev = sid
        return subtasks


@dataclass
class RunReport:
    task_id: str
    trace_id: str
    routing: list[RoutingDecision]
    results: list[Result]
    evaluations: list[EvalRecord]
    completions: list[CompletionSignal]
    status: RunStatus
    non_success_states: list[str] = field(default_factory=list)


class GlobalOrchestrator:
    """Single entry point. Owns budget, policy, and session state."""

    def __init__(
        self,
        registry: Registry,
        router: Router,
        gateway: ExecutionGateway,
        tracer: Tracer,
        evaluator: Evaluator,
        scheduler: FleetScheduler,
        session_budget: Budget,
        fleet_budget: Budget,
        behavior: SpecialistBehavior = default_behavior,
    ) -> None:
        self.registry = registry
        self.router = router
        self.gateway = gateway
        self.tracer = tracer
        self.evaluator = evaluator
        self.scheduler = scheduler
        self.session_budget = session_budget
        self.fleet_budget = fleet_budget
        self.behavior = behavior
        self.planner = TaskPlanner()

    # -- Intake -------------------------------------------------------------
    def intake(self, task: str, owner_id: str, budget_usd: float = 1.0,
               token_budget: int = 50_000, deadline_s: float = 120.0) -> TaskEnvelope:
        return TaskEnvelope(
            task_id=uuid.uuid4().hex,
            task=task.strip(),
            budget_remaining_usd=budget_usd,
            token_budget_remaining=token_budget,
            deadline_seconds=deadline_s,
            owner_id=owner_id,
            authority_context=f"owner:{owner_id}",
        )

    # -- Run ------------------------------------------------------------------
    def run(self, envelope: TaskEnvelope) -> RunReport:
        root = self.tracer.start_span(
            "orchestrator.run", task_id=envelope.task_id, owner=envelope.owner_id
        )
        ledger = BudgetLedger(
            run=Budget(
                name=f"run:{envelope.task_id}",
                token_ceiling=envelope.token_budget_remaining,
                cost_ceiling_usd=envelope.budget_remaining_usd,
                wallclock_ceiling_s=envelope.deadline_seconds,
                recursion_ceiling=MAX_RECURSION_DEPTH,
            ),
            session=self.session_budget,
            domain=Budget(  # per-domain budget scoped to this run's domains
                name="domain", token_ceiling=10**7, cost_ceiling_usd=50.0,
                wallclock_ceiling_s=3600.0, recursion_ceiling=MAX_RECURSION_DEPTH,
            ),
            fleet=self.fleet_budget,
        )
        if not self.scheduler.acquire(envelope.task_id):
            root.end("queued")
            return RunReport(
                envelope.task_id, root.trace_id, [], [], [], [],
                status=RunStatus.RETRY, non_success_states=["queued: fleet concurrency ceiling"],
            )

        routing: list[RoutingDecision] = []
        results: list[Result] = []
        evals: list[EvalRecord] = []
        completions: list[CompletionSignal] = []
        non_success: list[str] = []
        try:
            for subtask in self.planner.plan(envelope.task):
                span = self.tracer.start_span(
                    "subtask", parent=root, subtask_id=subtask.subtask_id
                )
                decision = self.router.route(subtask.description)
                routing.append(decision)
                span.event("routed", selected=decision.selected, rationale=decision.rationale)
                if not decision.selected:
                    non_success.append(
                        f"{subtask.subtask_id}: no capable active agent (capability gap)"
                    )
                    completions.append(CompletionSignal(
                        task_id=envelope.task_id, agent_id="router",
                        status=RunStatus.ESCALATE_TO_ALTERNATE_AGENT, partial=True,
                        detail="capability gap; propose minting via batch pipeline",
                    ))
                    span.end("no_route")
                    continue
                for aid in decision.selected:
                    spec = self.registry.get(aid)
                    result = self._run_specialist(spec, envelope, subtask, ledger, span)
                    results.append(result)
                    rec = self.evaluator.evaluate(spec, result, ships=True)
                    evals.append(rec)
                    if not rec.passed:
                        result = result.model_copy(update={
                            "status": RunStatus.POLICY_BLOCKED,
                            "rejection_reasons": rec.rejection_reasons,
                        })
                        results[-1] = result
                    if result.status is not RunStatus.SUCCESS:
                        non_success.append(
                            f"{aid}: {result.status.value}"
                            + (f" ({result.failure_reason})" if result.failure_reason else "")
                        )
                    completions.append(CompletionSignal(
                        task_id=envelope.task_id, agent_id=aid, status=result.status,
                        partial=result.status is not RunStatus.SUCCESS,
                    ))
                span.end("ok")
            status = self._overall_status(results, non_success)
            root.end("ok" if status is RunStatus.SUCCESS else status.value)
        except BudgetExceeded as exc:
            non_success.append(f"budget: {exc}")
            status = RunStatus.BUDGET_EXCEEDED
            root.end("budget_exceeded")
        finally:
            self.scheduler.release()
        return RunReport(
            envelope.task_id, root.trace_id, routing, results, evals,
            completions, status, non_success,
        )

    def _run_specialist(
        self,
        spec: AgentSpec,
        envelope: TaskEnvelope,
        subtask: Subtask,
        ledger: BudgetLedger,
        parent_span,
    ) -> Result:
        span = self.tracer.start_span(
            "specialist", parent=parent_span, agent_id=spec.identity.agent_id,
            **{t: True for t in spec.observability.trace_tags},
        )
        self.tracer.record_call("orchestrator", spec.identity.agent_id)
        sub_env = envelope.model_copy(update={"task": subtask.description})
        est_tokens = min(spec.operating_limits.token_budget, 500)
        est_cost = min(spec.operating_limits.cost_ceiling_usd, 0.01)
        try:
            ledger.charge(tokens=est_tokens, cost_usd=est_cost,
                          depth=envelope.recursion_depth)
            raw = self.behavior(spec, sub_env, self.gateway)
            result = Result.model_validate(raw.model_dump())  # fail closed on shape
            span.end("ok" if result.status is RunStatus.SUCCESS else result.status.value)
        except BudgetExceeded:
            span.end("budget_exceeded")
            raise
        except ApprovalRequired as exc:
            span.end("human_escalation")
            result = self._failure(spec, envelope, RunStatus.HUMAN_ESCALATION, str(exc))
        except PolicyViolation as exc:
            span.end("policy_blocked")
            result = self._failure(spec, envelope, RunStatus.POLICY_BLOCKED, str(exc))
        except (SpecValidationError, ValueError) as exc:
            span.end("schema_failure")
            result = self._failure(spec, envelope, RunStatus.SCHEMA_FAILURE, str(exc))
        except Exception as exc:  # noqa: BLE001 - tool failure is a named state
            span.end("tool_failure")
            result = self._failure(spec, envelope, RunStatus.TOOL_FAILURE, str(exc))
        self.tracer.record_cost(CostRecord(
            trace_id=span.trace_id, agent_id=spec.identity.agent_id,
            tokens=est_tokens, cost_usd=est_cost,
            latency_ms=((span.ended_at or 0) - span.started_at) * 1000,
        ))
        return result

    @staticmethod
    def _failure(spec: AgentSpec, envelope: TaskEnvelope, status: RunStatus,
                 reason: str) -> Result:
        return Result(
            agent_id=spec.identity.agent_id, task_id=envelope.task_id,
            status=status, confidence=0.0, failure_reason=reason,
        )

    @staticmethod
    def _overall_status(results: list[Result], non_success: list[str]) -> RunStatus:
        if not results:
            return RunStatus.INSUFFICIENT_EVIDENCE
        if not non_success:
            return RunStatus.SUCCESS
        if any(r.status is RunStatus.SUCCESS for r in results):
            return RunStatus.PARTIAL_SUCCESS
        return results[-1].status
