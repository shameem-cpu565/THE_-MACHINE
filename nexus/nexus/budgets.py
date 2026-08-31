"""Budget and scheduling governance.

Budgets exist at per-run, per-session, per-domain, and fleet-wide
granularities.  Token, cost, wall-clock, and recursion ceilings all fail
closed mid-run the instant they are crossed -- for any reason.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field


class BudgetExceeded(Exception):
    pass


@dataclass
class Budget:
    name: str
    token_ceiling: int
    cost_ceiling_usd: float
    wallclock_ceiling_s: float
    recursion_ceiling: int
    tokens_used: int = 0
    cost_used_usd: float = 0.0
    started_at: float = field(default_factory=time.monotonic)

    def charge(self, tokens: int = 0, cost_usd: float = 0.0, depth: int = 0) -> None:
        self.tokens_used += tokens
        self.cost_used_usd += cost_usd
        if self.tokens_used > self.token_ceiling:
            raise BudgetExceeded(f"{self.name}: token ceiling {self.token_ceiling} crossed")
        if self.cost_used_usd > self.cost_ceiling_usd:
            raise BudgetExceeded(f"{self.name}: cost ceiling ${self.cost_ceiling_usd} crossed")
        if time.monotonic() - self.started_at > self.wallclock_ceiling_s:
            raise BudgetExceeded(f"{self.name}: wall-clock ceiling crossed")
        if depth > self.recursion_ceiling:
            raise BudgetExceeded(f"{self.name}: recursion ceiling {self.recursion_ceiling} crossed")


@dataclass
class BudgetLedger:
    """Charges cascade through every granularity; any ceiling fails the run."""

    run: Budget
    session: Budget
    domain: Budget
    fleet: Budget

    def charge(self, tokens: int = 0, cost_usd: float = 0.0, depth: int = 0) -> None:
        for budget in (self.run, self.session, self.domain, self.fleet):
            budget.charge(tokens=tokens, cost_usd=cost_usd, depth=depth)


@dataclass
class FleetScheduler:
    """Fleet-wide concurrency ceiling + priority fairness, separate from any
    single run's budget."""

    max_concurrent: int
    _active: int = 0
    _queued: list[tuple[int, str]] = field(default_factory=list)

    def acquire(self, task_id: str, priority: int = 5) -> bool:
        if self._active >= self.max_concurrent:
            self._queued.append((priority, task_id))
            self._queued.sort()
            return False
        self._active += 1
        return True

    def release(self) -> str | None:
        self._active = max(0, self._active - 1)
        if self._queued:
            _, task_id = self._queued.pop(0)
            return task_id
        return None
