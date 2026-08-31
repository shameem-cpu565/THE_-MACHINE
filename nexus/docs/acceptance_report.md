# Final Acceptance Report

Every claim below is backed by a runnable check: `python3 -m pytest tests -q`
(56 tests) and `python3 demo.py <variants>`.

## Definition-of-Done mapping

| Criterion | Status | Runnable evidence |
|---|---|---|
| Repository inspected before design | Done — inspection found no Nexus repo; owner confirmed greenfield | `docs/discovery_memo.md` |
| Every state-changing action through ONE approval/audit path | Done — `ExecutionGateway.invoke` is the only tool path; no second path exists | `test_gateway_security.py` (allow-list, approval, sensitivity, audit outcomes) |
| Same tier structure at 100 and 100,000 | Done — tiers fixed, fan-out grows | `test_scale.py::test_same_shape_at_every_scale` |
| No request path scans the full population | Done — instrumented via `scan_counter`; probes hard-capped at 64 | `test_routing.py::test_routing_never_scans_full_population`, `test_scale.py::test_routing_stays_sub_linear_as_population_grows` |
| Spec schema enforced by running validation | Done — write-time and load-time, fails closed with actionable errors | `test_spec.py` (7 tests) |
| Population-count / uniqueness / coverage backed by running tests | Done | `test_registry_and_population.py::test_population_count_and_uniqueness_hold`, `::test_capability_gap_report_is_queryable` |
| Untrusted-content clause in every agent's instructions, verified | Done — schema validator rejects specs without it; no such agent can exist | `test_spec.py::test_untrusted_content_clause_is_required`, `::test_every_seed_agent_carries_untrusted_clause` |
| Failure states visible; nothing fabricates success | Done — 13 explicit states in report + tracing; evaluator rejects evidence-free "success" | `test_orchestration.py::test_budget_exceeded_fails_closed_and_is_visible`, `test_evaluation_improvement.py::test_fabricated_success_is_rejected_with_visible_reasons` |
| Self-improvement versioned/reviewable, never self-applying | Done — promotion requires eval pass, human review above low risk, and a rollback path | `test_evaluation_improvement.py::test_self_improvement_never_self_applies` |
| Final report states divergences | This document, below | — |

## "Do Not" list compliance

- No flat registry: domain → cluster hierarchy with inverted + ANN indexes.
- No hand-authored agent code files: agents are data records minted from
  parameterized templates through the batch pipeline only.
- No full-population scan: tested invariant (see above).
- No second execution path: the gateway is constructed once and injected.
- No downward risk reassignment: `_enforce` reads only the agent's own spec;
  `test_caller_cannot_downgrade_risk_tier` proves a caller cannot help.
- No trusted-by-default content: all tool output wrapped `UntrustedContent`
  with `trusted=False`; injection attempts are detected and reported as facts
  (`test_prompt_injection_in_fetched_content_is_reported_not_obeyed`).
- No self-applying improvement, no fabricated success: tested (see table).

## What was built

Registry + capability graph; spec schema; 3-stage router with cache and
engagement ceiling; orchestrator (intake/planner/execution) with stateless
specialists; execution gateway (audit, permissions, sensitivity, approvals,
idempotency, rate limits, SSRF, quarantine); budget ledgers at 4
granularities + fleet scheduler; graduated 4-stage evaluation ladder;
observability (spans, logs, cost, lineage); lifecycle states with legal
transitions and never-reused ids; batch population pipeline with dedup,
marginal-value scoring, gap reports, and bounded batches; governed
self-improvement with staged rollout and rollback; 56-test suite; demo.

## Divergences from the prompt, and why

1. **No existing system to extend** — the prompt's central premise. Owner
   confirmed greenfield; every "reuse the existing X" requirement became
   "build X once, as the single instance."
2. **Specialists are deterministic stubs, not LLM calls.** The prompt's
   deliverable is the *orchestration architecture*; wiring a model provider
   is a one-seam change (`SpecialistBehavior`), and stubs make every safety
   invariant hermetically testable.
3. **In-memory persistence.** Registry, audit log, traces, and ledgers are
   process-local. Interfaces were shaped so a store swap does not change any
   tier. This is the main remaining work item for production use.
4. **Population demonstrated at 10³ scale, designed for 10⁵.** Per the
   prompt's own working process (step 7: don't build 100k infrastructure
   before a 1k version is proven), tests prove the 1,000+ path; the ANN
   index, batch bounds, and cluster sharding are the load-bearing pieces for
   10⁵ and are the documented swap points.

## What remains for production

Real embedding model + ANN store; durable persistence and append-only audit;
LLM-backed specialist behaviors per template; multi-owner isolation;
async/parallel subtask execution; drift monitoring and automated calibration
jobs feeding reputation back into routing.
