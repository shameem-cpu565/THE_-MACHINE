# Phase 0 — Discovery Memo

**Date:** 2026-08-31
**Scope:** Pre-design inspection required by the master build prompt.

## The single most important finding

**The Nexus repository described in the prompt does not exist.** The prompt
assumes an existing, running personal AI system with an agent-orchestration
service, a working specialist population, an approval/audit choke-point, and
outbound-network containment. The only repository accessible in this
environment is `shameem-cpu565/THE_-MACHINE`, a system-monitoring CLI whose
`main.py` is empty. It contains no orchestration runtime, no agent framework,
no choke-point, no risk tiering, no SSRF defenses, no memory/knowledge store,
no observability stack, and no specialist population.

This was escalated to the owner, who confirmed: *"There is no Nexus repo —
build the entire system from scratch as a new greenfield implementation."*

Per the prompt's own rule ("the repository's real constraints win — update
your plan and say so plainly"), the plan was updated as follows.

## Point-by-point discovery answers

1. **Orchestration runtime / agent-framework dependencies:** none exist.
   Decision: build a minimal, dependency-light runtime (Python ≥3.10,
   `pydantic` for schema enforcement, stdlib for everything else). No public
   multi-agent framework was adopted: the prompt's constraints (single
   choke-point, sub-linear routing, fail-closed budgets, spec-as-data agents)
   are architectural invariants best guaranteed by owning the control flow
   directly, and common frameworks are designed for few-dozen-agent
   populations.
2. **Existing choke-point:** none exists. Rather than flagging and stopping
   (impossible in a greenfield build), one was created as the first-class
   subsystem `nexus/gateway.py` (`ExecutionGateway`) — the only path for any
   tool invocation, carrying audit logging, permission/sensitivity
   enforcement, human-approval gating, idempotency, and rate limiting. There
   is deliberately no second path: specialists receive a gateway handle and
   nothing else.
3. **Risk/approval tiering:** none existed; the prompt's 7-tier model
   (read → analyze → retrieve → propose → execute → modify → irreversible)
   was adopted directly (`nexus/spec.py::RiskTier`). Modify and Irreversible
   route through the human-approval queue.
4. **Outbound-network containment:** none existed; a single SSRF guard was
   built (`nexus/security.py::validate_outbound_url`) and is invoked by the
   gateway for every external-content-fetching tool — agents cannot carry
   their own copies.
5. **Memory/auth/observability/test conventions:** none existed. The system
   is single-owner today; `TaskEnvelope.owner_id` + `authority_context` make
   the identity model explicit so multi-owner isolation is an extension, not
   a rewrite. Observability is built into the control flow from the first
   slice (`nexus/observability.py`). Tests use `pytest`.
6. **Current specialist population (seed set):** none existed. A seed
   taxonomy of 14 atomic capabilities across 7 personal-AI domains
   (communication, scheduling, health, finance, home, learning, research)
   was derived from the domains the prompt names, and is the seed set
   migrated through the same spec schema and batch pipeline as any future
   growth (`nexus/fleet.py::SEED_TAXONOMY`).

## Consequence for the working process

Step 3 of the prompt's working process ("migrate the existing population")
became "mint the seed taxonomy through the batch pipeline," which serves the
same purpose: it proves the schema, registry, dedup, and eval machinery work
before scaling. Everything else in the prompt was implemented as written; see
`docs/acceptance_report.md` for the item-by-item mapping and the remaining
divergences.
