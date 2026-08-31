# Nexus Fleet

Fleet-scale agent orchestration: a capability pool designed to hold up to
100,000 specialist agents while any single task engages only a small,
budgeted, auditable subset.

## Quick start

```bash
pip install -e .[dev]
python3 -m pytest tests -q     # 56 tests
python3 demo.py 50             # 700-agent fleet, end-to-end run
```

## Usage

```python
from nexus import build_fleet

fleet = build_fleet(variants_per_capability=10)
envelope = fleet.orchestrator.intake(
    "triage my email inbox then plan a meeting", owner_id="me"
)
report = fleet.orchestrator.run(envelope)
print(report.status, [d.rationale for d in report.routing])
```

## Layout

| Path | Contents |
|---|---|
| `nexus/spec.py` | agent specification schema (fails closed, untrusted-content clause mandatory) |
| `nexus/registry.py` | domain/cluster hierarchy, tag + ANN indexes, versioning, lifecycle |
| `nexus/router.py` | 3-stage sub-linear router with cache and engagement ceiling |
| `nexus/orchestrator.py` | intake, planner, run loop, stateless specialists |
| `nexus/gateway.py` | the single execution/approval/audit choke-point |
| `nexus/security.py` | untrusted-content quarantine, SSRF guard |
| `nexus/budgets.py` | run/session/domain/fleet ledgers, fleet scheduler |
| `nexus/evaluation.py` | graduated 4-stage evaluation ladder |
| `nexus/observability.py` | spans, structured logs, cost telemetry, lineage |
| `nexus/population.py` | batched population growth, dedup, gap reports |
| `nexus/improvement.py` | governed self-improvement with staged rollout/rollback |
| `nexus/fleet.py` | seed taxonomy and fleet assembly |
| `docs/` | discovery memo, architecture, acceptance report |

## Documents

- [Discovery memo](docs/discovery_memo.md) — what existed before this build (nothing), and the decisions that followed.
- [Architecture](docs/architecture.md) — tier map, cross-cutting planes, scale plan to 100k.
- [Acceptance report](docs/acceptance_report.md) — Definition-of-Done mapping to runnable tests, divergences.
