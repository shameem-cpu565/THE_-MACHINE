"""Capability router: staged, sub-linear narrowing with explainable output.

Stage 1  domain/cluster classification via the inverted tag index (cheap).
Stage 2  semantic shortlist inside the selected clusters only.
Stage 3  final scoring on capability match, reputation, cost, risk, state.

Decisions are cached by normalized task text, and the number of agents
engaged on any task is bounded by an explicit configurable ceiling.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .embeddings import _TOKEN_RE
from .registry import Registry
from .spec import AgentSpec, LifecycleState, ModelTier, RISK_ORDER, RiskTier

DEFAULT_ENGAGEMENT_CEILING = 8
MAX_CLUSTERS = 4
SHORTLIST_SIZE = 16

_MODEL_COST = {ModelTier.CHEAP: 0.1, ModelTier.STANDARD: 0.4, ModelTier.FRONTIER: 1.0}


@dataclass(frozen=True)
class RoutingDecision:
    task: str
    considered_domains: list[str]
    considered_clusters: list[str]
    shortlist: list[str]
    selected: list[str]
    rationale: str
    cached: bool = False


@dataclass
class Router:
    registry: Registry
    engagement_ceiling: int = DEFAULT_ENGAGEMENT_CEILING
    _cache: dict[str, RoutingDecision] = field(default_factory=dict)

    def route(self, task: str, max_agents: int | None = None) -> RoutingDecision:
        limit = min(max_agents or self.engagement_ceiling, self.engagement_ceiling)
        key = self._normalize(task)
        cached = self._cache.get(key)
        if cached is not None:
            return RoutingDecision(**{**cached.__dict__, "cached": True})

        # Stage 1: tag-index hits -> candidate clusters (never a full scan)
        tokens = set(_TOKEN_RE.findall(task.lower()))
        cluster_hits: dict[tuple[str, str], int] = {}
        for tok in tokens:
            for aid in self.registry.by_tag(tok):
                spec = self.registry.get(aid)
                k = (spec.identity.domain, spec.identity.cluster)
                cluster_hits[k] = cluster_hits.get(k, 0) + 1
        ranked_clusters = sorted(cluster_hits, key=cluster_hits.get, reverse=True)
        chosen = ranked_clusters[:MAX_CLUSTERS]
        if not chosen:
            # fall back to the semantically nearest clusters via their names
            chosen = self._nearest_clusters(task)
        domains = sorted({d for d, _ in chosen})
        clusters = [c for _, c in chosen]

        # Stage 2: semantic shortlist inside the chosen clusters only
        shortlist = self.registry.semantic_search(clusters, task, SHORTLIST_SIZE)

        # Stage 3: final scoring on the bounded shortlist
        scored: list[tuple[float, str]] = []
        for aid, sim in shortlist:
            spec = self.registry.get(aid)
            if spec.lifecycle.state is not LifecycleState.ACTIVE:
                continue
            scored.append((self._score(spec, sim), aid))
        scored.sort(reverse=True)
        selected = [aid for _, aid in scored[:limit]]

        decision = RoutingDecision(
            task=task,
            considered_domains=domains,
            considered_clusters=clusters,
            shortlist=[aid for aid, _ in shortlist],
            selected=selected,
            rationale=(
                f"stage1 matched {len(cluster_hits)} clusters via tag index, kept "
                f"top {len(clusters)}: {clusters}; stage2 shortlisted "
                f"{len(shortlist)} by semantic similarity; stage3 selected "
                f"{len(selected)} (ceiling {limit}) by capability match x "
                "reputation / (cost x risk)"
            ),
        )
        self._cache[key] = decision
        return decision

    def _score(self, spec: AgentSpec, similarity: float) -> float:
        cost = _MODEL_COST[spec.operating_limits.model_tier]
        risk_penalty = 1.0 + RISK_ORDER.index(spec.permissions.risk_tier) * 0.15
        return (similarity * (0.5 + spec.quality.reputation_score)) / (
            (0.5 + cost) * risk_penalty
        )

    def _nearest_clusters(self, task: str) -> list[tuple[str, str]]:
        from .embeddings import cosine, embed

        qv = embed(task)
        ranked = sorted(
            (
                (cosine(qv, embed(f"{d} {c}")), d, c)
                for d in self.registry.domains()
                for c in self.registry.clusters(d)
            ),
            reverse=True,
        )
        return [(d, c) for _, d, c in ranked[:MAX_CLUSTERS]]

    @staticmethod
    def _normalize(task: str) -> str:
        return re.sub(r"\s+", " ", task.strip().lower())
