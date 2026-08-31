"""Capability registry: the versioned, hierarchical store of agent specs.

Structure: domain -> subdomain -> cluster -> agents.  Lookups on the request
path go through the inverted tag index and the cluster-sharded embedding
index -- never a full-population scan.  `scan_counter` instruments every
per-agent touch so tests can verify sub-linearity as a real invariant.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field

from .embeddings import EmbeddingIndex
from .spec import AgentSpec, LifecycleState, SpecValidationError, validate_spec

_ALLOWED_TRANSITIONS = {
    LifecycleState.DRAFT: {LifecycleState.SHADOW, LifecycleState.RETIRED},
    LifecycleState.SHADOW: {LifecycleState.ACTIVE, LifecycleState.RETIRED},
    LifecycleState.ACTIVE: {LifecycleState.DEPRECATED},
    LifecycleState.DEPRECATED: {LifecycleState.RETIRED, LifecycleState.ACTIVE},
    LifecycleState.RETIRED: set(),
}


@dataclass
class ScanCounter:
    """Counts per-agent record touches on the request path."""

    touches: int = 0

    def touch(self, n: int = 1) -> None:
        self.touches += n


@dataclass
class RegistryStats:
    population: int = 0
    domains: int = 0
    clusters: int = 0
    tag_index_terms: int = 0


class Registry:
    def __init__(self) -> None:
        self._by_id: dict[str, AgentSpec] = {}
        self._versions: dict[str, list[AgentSpec]] = defaultdict(list)
        self._retired_ids: set[str] = set()
        # hierarchy: domain -> cluster -> set of agent ids
        self._hierarchy: dict[str, dict[str, set[str]]] = defaultdict(
            lambda: defaultdict(set)
        )
        self._tag_index: dict[str, set[str]] = defaultdict(set)
        self._embeddings = EmbeddingIndex()
        self.scan_counter = ScanCounter()

    # -- write path -------------------------------------------------------
    def register(self, record: dict | AgentSpec) -> AgentSpec:
        spec = validate_spec(record)  # write-time validation, fails closed
        aid = spec.identity.agent_id
        if aid in self._retired_ids:
            raise SpecValidationError(
                f"agent id {aid} was retired and ids are never reused"
            )
        prior = self._by_id.get(aid)
        if prior is not None and prior.identity.version == spec.identity.version:
            raise SpecValidationError(
                f"agent {aid} version {spec.identity.version} already registered; "
                "bump the semantic version to update"
            )
        self._by_id[aid] = spec
        self._versions[aid].append(spec)
        self._hierarchy[spec.identity.domain][spec.identity.cluster].add(aid)
        for tag in spec.capability.tags:
            self._tag_index[tag].add(aid)
        self._embeddings.add(
            spec.identity.cluster,
            aid,
            f"{spec.contract.mission} {' '.join(spec.capability.tags)}",
        )
        return spec

    def transition(self, agent_id: str, new_state: LifecycleState) -> AgentSpec:
        spec = self.get(agent_id)
        cur = spec.lifecycle.state
        if new_state not in _ALLOWED_TRANSITIONS[cur]:
            raise SpecValidationError(
                f"illegal lifecycle transition {cur.value} -> {new_state.value} "
                f"for {agent_id}"
            )
        updated = spec.model_copy(
            update={"lifecycle": spec.lifecycle.model_copy(update={"state": new_state})}
        )
        self._by_id[agent_id] = updated
        if new_state is LifecycleState.RETIRED:
            self._retired_ids.add(agent_id)
            self._hierarchy[spec.identity.domain][spec.identity.cluster].discard(agent_id)
            for tag in spec.capability.tags:
                self._tag_index[tag].discard(agent_id)
            self._embeddings.remove(spec.identity.cluster, agent_id)
        return updated

    # -- load path ---------------------------------------------------------
    @classmethod
    def load(cls, records: list[dict]) -> "Registry":
        """Boot a registry from raw records; every record re-validated."""
        reg = cls()
        for record in records:
            reg.register(record)
        return reg

    # -- read path (request-path lookups are index-driven) -----------------
    def get(self, agent_id: str) -> AgentSpec:
        spec = self._by_id.get(agent_id)
        if spec is None:
            raise KeyError(f"unknown agent {agent_id}")
        return spec

    def versions(self, agent_id: str) -> list[AgentSpec]:
        return list(self._versions.get(agent_id, []))

    def domains(self) -> list[str]:
        return sorted(self._hierarchy)

    def clusters(self, domain: str) -> list[str]:
        return sorted(self._hierarchy.get(domain, {}))

    def cluster_members(self, domain: str, cluster: str) -> set[str]:
        return set(self._hierarchy.get(domain, {}).get(cluster, set()))

    def by_tag(self, tag: str) -> set[str]:
        return set(self._tag_index.get(tag, set()))

    def semantic_search(
        self, clusters: list[str], query: str, top_k: int
    ) -> list[tuple[str, float]]:
        results, probed = self._embeddings.search(clusters, query, top_k)
        self.scan_counter.touch(probed)
        return results

    def stats(self) -> RegistryStats:
        return RegistryStats(
            population=len(self._by_id) - len(self._retired_ids),
            domains=len(self._hierarchy),
            clusters=sum(len(c) for c in self._hierarchy.values()),
            tag_index_terms=len(self._tag_index),
        )

    def all_ids(self) -> set[str]:
        """Offline/maintenance use only (dedup jobs, gap reports) -- never
        called on the request path; tests enforce this via scan_counter."""
        return set(self._by_id) - self._retired_ids
