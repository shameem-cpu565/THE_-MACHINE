"""End-to-end demo: build a fleet, run a task, show the traced report.

    python3 demo.py [variants_per_capability]
"""
from __future__ import annotations

import sys

from nexus import build_fleet


def main() -> None:
    variants = int(sys.argv[1]) if len(sys.argv) > 1 else 10
    fleet = build_fleet(variants_per_capability=variants)
    stats = fleet.registry.stats()
    print(f"population={stats.population} domains={stats.domains} "
          f"clusters={stats.clusters}")

    env = fleet.orchestrator.intake(
        "triage my email inbox then plan a meeting", owner_id="demo"
    )
    fleet.registry.scan_counter.touches = 0
    report = fleet.orchestrator.run(env)

    print(f"status={report.status.value}")
    for decision in report.routing:
        print(f"  route[{decision.task!r}]: selected={decision.selected}")
        print(f"    rationale: {decision.rationale}")
    print(f"request-path agent touches: {fleet.registry.scan_counter.touches} "
          f"(population {stats.population})")
    print(f"total cost: ${fleet.tracer.total_cost(report.trace_id):.4f}")
    print(f"spans: {len(fleet.tracer.spans_for_trace(report.trace_id))}, "
          f"evaluations: {len(report.evaluations)}, "
          f"non-success states: {report.non_success_states or 'none'}")


if __name__ == "__main__":
    main()
