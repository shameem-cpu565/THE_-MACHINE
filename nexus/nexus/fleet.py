"""Fleet assembly: seed taxonomy, population growth, and a wired system.

The taxonomy below is the seed capability structure for the personal-AI
domains Nexus covers.  Population scales by widening fan-out (variants per
capability) -- the tier structure never changes with scale.
"""
from __future__ import annotations

from dataclasses import dataclass

from .budgets import Budget, FleetScheduler
from .evaluation import Evaluator
from .gateway import ExecutionGateway, HumanApprovalQueue
from .improvement import ImprovementGovernor
from .observability import Tracer
from .orchestrator import GlobalOrchestrator
from .population import (
    MAX_BATCH_SIZE,
    BatchReport,
    CapabilityNode,
    PopulationPipeline,
    SpecialistTemplate,
)
from .registry import Registry
from .router import Router
from .spec import DataSensitivity, LifecycleState, RiskTier

SEED_TAXONOMY: list[CapabilityNode] = [
    CapabilityNode("communication", "email", "email_triage", ("email", "inbox", "triage")),
    CapabilityNode("communication", "email", "email_drafting", ("email", "draft", "compose"),
                   risk_tier=RiskTier.PROPOSE),
    CapabilityNode("communication", "messaging", "message_summarize", ("message", "chat", "summarize")),
    CapabilityNode("scheduling", "calendar", "conflict_detection", ("calendar", "conflict", "schedule")),
    CapabilityNode("scheduling", "calendar", "meeting_planning", ("calendar", "meeting", "plan"),
                   risk_tier=RiskTier.PROPOSE),
    CapabilityNode("health", "metrics", "sleep_analysis", ("health", "sleep", "analysis"),
                   sensitivity=(DataSensitivity.SENSITIVE,)),
    CapabilityNode("health", "metrics", "activity_trends", ("health", "activity", "fitness"),
                   sensitivity=(DataSensitivity.SENSITIVE,)),
    CapabilityNode("finance", "budgeting", "spend_categorize", ("finance", "spend", "budget"),
                   sensitivity=(DataSensitivity.SENSITIVE,)),
    CapabilityNode("finance", "budgeting", "subscription_audit", ("finance", "subscription", "audit"),
                   sensitivity=(DataSensitivity.SENSITIVE,)),
    CapabilityNode("home", "devices", "device_status", ("home", "device", "status")),
    CapabilityNode("home", "devices", "automation_proposal", ("home", "automation", "routine"),
                   risk_tier=RiskTier.PROPOSE),
    CapabilityNode("learning", "study", "topic_explain", ("learning", "explain", "topic")),
    CapabilityNode("research", "web", "source_gather", ("research", "web", "gather"),
                   risk_tier=RiskTier.RETRIEVE),
    CapabilityNode("research", "synthesis", "evidence_synthesize", ("research", "synthesis", "evidence")),
]

ANALYST_TEMPLATE = SpecialistTemplate(name="analyst_v1")
RETRIEVER_TEMPLATE = SpecialistTemplate(
    name="retriever_v1", tool_allowlist=("fetch_url",)
)


@dataclass
class Fleet:
    registry: Registry
    router: Router
    gateway: ExecutionGateway
    tracer: Tracer
    evaluator: Evaluator
    orchestrator: GlobalOrchestrator
    pipeline: PopulationPipeline
    approvals: HumanApprovalQueue
    governor: ImprovementGovernor


def grow_population(
    pipeline: PopulationPipeline,
    taxonomy: list[CapabilityNode],
    variants_per_capability: int = 1,
    created_by: str = "generation_run:seed",
) -> list[BatchReport]:
    """Mint specialists in bounded batches; each batch must clear dedup,
    schema validation, and the baseline eval before the next opens."""
    records: list[dict] = []
    for node in taxonomy:
        template = (
            RETRIEVER_TEMPLATE if node.risk_tier is RiskTier.RETRIEVE else ANALYST_TEMPLATE
        )
        for i in range(variants_per_capability):
            variant = f"v{i:04d}" if variants_per_capability > 1 else "core"
            records.append(template.instantiate(node, variant, created_by))
    reports: list[BatchReport] = []
    for start in range(0, len(records), MAX_BATCH_SIZE):
        reports.append(pipeline.submit_batch(records[start : start + MAX_BATCH_SIZE]))
    return reports


def activate_all(registry: Registry) -> None:
    """Promote every draft through shadow to active (used for seeding demos
    and tests; production promotion goes through the improvement governor)."""
    for aid in sorted(registry.all_ids()):
        spec = registry.get(aid)
        if spec.lifecycle.state is LifecycleState.DRAFT:
            registry.transition(aid, LifecycleState.SHADOW)
            registry.transition(aid, LifecycleState.ACTIVE)


def build_fleet(variants_per_capability: int = 1) -> Fleet:
    registry = Registry()
    tracer = Tracer()
    approvals = HumanApprovalQueue()
    gateway = ExecutionGateway(tracer, approvals)
    router = Router(registry)
    evaluator = Evaluator()
    scheduler = FleetScheduler(max_concurrent=32)
    session_budget = Budget("session", 10**6, 10.0, 3600.0, 3)
    fleet_budget = Budget("fleet", 10**8, 500.0, 86_400.0, 3)
    pipeline = PopulationPipeline(registry)
    grow_population(pipeline, SEED_TAXONOMY, variants_per_capability)
    activate_all(registry)
    orchestrator = GlobalOrchestrator(
        registry, router, gateway, tracer, evaluator, scheduler,
        session_budget, fleet_budget,
    )
    return Fleet(
        registry, router, gateway, tracer, evaluator, orchestrator,
        pipeline, approvals, ImprovementGovernor(),
    )
