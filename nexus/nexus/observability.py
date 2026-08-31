"""Observability: distributed tracing, structured logs, cost telemetry, lineage.

Every question in Section 9 of the design (what ran, why selected, what tools,
what it cost, where it failed, what was rejected and why) is answerable from
these records alone.
"""
from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Optional


@dataclass
class Span:
    trace_id: str
    span_id: str
    parent_span_id: Optional[str]
    name: str
    tags: dict[str, Any] = field(default_factory=dict)
    events: list[dict] = field(default_factory=list)
    started_at: float = field(default_factory=time.monotonic)
    ended_at: Optional[float] = None
    status: str = "in_progress"

    def event(self, name: str, **attrs: Any) -> None:
        self.events.append({"name": name, "ts": time.monotonic(), **attrs})

    def end(self, status: str = "ok") -> None:
        self.ended_at = time.monotonic()
        self.status = status


@dataclass
class CostRecord:
    trace_id: str
    agent_id: str
    tokens: int
    cost_usd: float
    latency_ms: float


class Tracer:
    def __init__(self) -> None:
        self.spans: list[Span] = []
        self.logs: list[dict] = []
        self.costs: list[CostRecord] = []
        self.lineage: list[tuple[str, str]] = []  # (caller, callee) in order

    def start_span(self, name: str, parent: Optional[Span] = None, **tags: Any) -> Span:
        span = Span(
            trace_id=parent.trace_id if parent else uuid.uuid4().hex,
            span_id=uuid.uuid4().hex,
            parent_span_id=parent.span_id if parent else None,
            name=name,
            tags=tags,
        )
        self.spans.append(span)
        return span

    def log(self, level: str, message: str, **fields: Any) -> None:
        self.logs.append({"level": level, "message": message, **fields})

    def record_cost(self, record: CostRecord) -> None:
        self.costs.append(record)

    def record_call(self, caller: str, callee: str) -> None:
        self.lineage.append((caller, callee))

    # -- query helpers: Section 9 answers come from data alone -------------
    def spans_for_trace(self, trace_id: str) -> list[Span]:
        return [s for s in self.spans if s.trace_id == trace_id]

    def total_cost(self, trace_id: str) -> float:
        return sum(c.cost_usd for c in self.costs if c.trace_id == trace_id)

    def failures(self, trace_id: str) -> list[Span]:
        return [s for s in self.spans_for_trace(trace_id) if s.status not in ("ok", "in_progress")]
