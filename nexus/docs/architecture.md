# Nexus Fleet Architecture (100 → 100,000 specialists)

The tier structure is fixed at every scale; only fan-out within tiers and the
indexing/caching strategy change.

```
Intake                orchestrator.GlobalOrchestrator.intake()
Global Orchestrator   orchestrator.GlobalOrchestrator.run()   (never calls a tool)
Task Planner          orchestrator.TaskPlanner                (dependency graph)
Capability Router     router.Router                           (3-stage narrowing)
Domain Coordinators   registry hierarchy: domain -> cluster   (bounded, legible)
Capability Clusters   identity.cluster = domain.subdomain     (dedup/version grain)
Specialist Agents     stateless AgentSpec records interpreted at call time
Capability Surface    gateway.ExecutionGateway                (the ONE choke-point)
```

## Cross-cutting planes (each a first-class module)

| Plane | Module | Key mechanism |
|---|---|---|
| Registry & capability graph | `registry.py` | hierarchy + inverted tag index + cluster-sharded LSH/ANN embedding index; versioned records; retired ids never reused |
| Evaluation ladder | `evaluation.py` | 4 graduated stages; rejection reasons preserved; spot-check sampling |
| Security & permissions | `security.py`, `gateway.py`, `spec.py` | untrusted-by-default content wrapper, single SSRF guard, 7-tier risk model, sensitivity as a routing input |
| Observability | `observability.py` | spans, structured logs, cost records, lineage — built into control flow |
| Cost & scheduling | `budgets.py` | run/session/domain/fleet ledgers, all fail closed mid-run; fleet concurrency ceiling + priority queue |
| Lifecycle governance | `improvement.py`, `population.py` | draft→shadow→active→deprecated→retired; versioned change proposals with staged rollout and mandatory rollback |

## Agent specification (`spec.py`)

Ten namespaces (identity, lineage, contract, capability, permissions,
operating_limits, quality, lifecycle, observability, escalation) plus
`operating_instructions`, which **must** contain the untrusted-content clause
verbatim — enforced by a model validator, so an agent without it cannot exist
in the registry at all. Validation runs at write time (`Registry.register`)
and load time (`Registry.load`), and unknown fields are rejected
(`extra="forbid"`), never coerced.

## Routing (`router.py`)

- **Stage 1** — tokenized task terms hit the inverted tag index; hits are
  aggregated per cluster; top `MAX_CLUSTERS` (4) survive. No per-agent scan.
- **Stage 2** — LSH-bucketed similarity search *inside those clusters only*,
  hard-capped at 64 candidate probes per query regardless of population.
- **Stage 3** — bounded shortlist scored on `similarity × reputation /
  (cost × risk)`; only `active` agents selectable; selection capped by the
  engagement ceiling (8) which a caller can lower but never raise.
- Decisions carry an explainable rationale and are cached by normalized task
  text; a cache hit spends zero tokens.
- `Registry.scan_counter` counts per-agent touches on the request path, so
  "no full-population scan" is a *tested invariant*, not a claim
  (`tests/test_routing.py`, `tests/test_scale.py`).

## Execution (`orchestrator.py`, `gateway.py`)

Specialists are stateless: a spec is interpreted at call time by a
`SpecialistBehavior`; no durable per-agent state exists. Every tool call goes
through `ExecutionGateway.invoke`, which (in order) writes an audit entry,
checks tool existence, allow-list membership, forbidden actions, risk-tier
sufficiency (an agent acts only on its own grant — confused-deputy safe),
data-sensitivity grants, human approval for modify/irreversible, rate limits,
idempotency replay, and SSRF validation for external fetches — then wraps any
retrieved content in `UntrustedContent` with embedded-instruction detection.

Failures land in the 13 explicit `RunStatus` states; every non-success state
appears in the run report *and* in span statuses. A result that does not
match the `Result` schema fails closed as `schema_failure`.

## Scale plan by order of magnitude

| Scale | What changes (implemented seam) |
|---|---|
| ~100 | seed taxonomy, one batch, everything direct |
| ~1,000 | already exercised in tests (`test_batched_growth_at_thousand_scale_stays_unique`); versioned registry, bounded batches |
| ~10,000 | swap `embeddings.embed` for a real embedding model behind the same interface; persist registry shards per domain; graph jobs async |
| ~100,000 | replace `EmbeddingIndex` with a production ANN store (the interface — `add/remove/search(clusters, query, top_k, max_candidates)` — is the seam); externalize audit log and ledgers; per-cluster circuit breakers |

The demo (`python3 demo.py 700` ≈ 9,800 agents) shows request-path touches
stay ≤64 while population grows arbitrarily.

## What is deliberately NOT here (greenfield honesty)

- No LLM calls: `SpecialistBehavior` is the seam where model inference plugs
  in. The default behavior is a deterministic analysis stub so every
  architectural invariant is testable hermetically.
- No persistence: registry/audit/traces are in-memory; production would back
  them with a document store + append-only log behind the same interfaces.
- Single-owner: multi-tenant isolation would key every registry/budget/audit
  structure by `owner_id`, already threaded through `TaskEnvelope`.
