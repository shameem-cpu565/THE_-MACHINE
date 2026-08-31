"""Deterministic local embeddings and a cluster-sharded ANN-style index.

A hashing-based embedding keeps the system dependency-free and fully
deterministic for tests.  The interface is the seam where a real embedding
model / vector database is swapped in at higher scale -- the routing code
only depends on `embed` and `EmbeddingIndex`.
"""
from __future__ import annotations

import hashlib
import math
import re

DIM = 64
_TOKEN_RE = re.compile(r"[a-z0-9]+")


def embed(text: str) -> list[float]:
    vec = [0.0] * DIM
    for tok in _TOKEN_RE.findall(text.lower()):
        h = hashlib.sha256(tok.encode()).digest()
        idx = int.from_bytes(h[:4], "big") % DIM
        sign = 1.0 if h[4] % 2 == 0 else -1.0
        vec[idx] += sign
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [v / norm for v in vec]


def cosine(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b))


_N_PLANES = 6


def _hyperplanes() -> list[list[float]]:
    import random

    rng = random.Random(42)
    return [[rng.uniform(-1, 1) for _ in range(DIM)] for _ in range(_N_PLANES)]


_PLANES = _hyperplanes()


def _lsh_bucket(vec: list[float]) -> int:
    code = 0
    for plane in _PLANES:
        code = (code << 1) | (sum(p * v for p, v in zip(plane, vec)) >= 0)
    return code


class EmbeddingIndex:
    """Approximate-nearest-neighbor index sharded by cluster, then LSH-bucketed
    within each shard, so search work is sub-linear in the population and in
    any single cluster's size."""

    def __init__(self) -> None:
        # cluster -> bucket -> {key: vector}
        self._shards: dict[str, dict[int, dict[str, list[float]]]] = {}

    def add(self, cluster: str, key: str, text: str) -> None:
        vec = embed(text)
        shard = self._shards.setdefault(cluster, {})
        shard.setdefault(_lsh_bucket(vec), {})[key] = vec

    def remove(self, cluster: str, key: str) -> None:
        for bucket in self._shards.get(cluster, {}).values():
            bucket.pop(key, None)

    def search(
        self, clusters: list[str], query: str, top_k: int,
        max_candidates: int = 64,
    ) -> tuple[list[tuple[str, float]], int]:
        """Returns (top matches, number of candidate vectors probed).

        Work per query is hard-capped at `max_candidates` regardless of
        population size -- a full-population scan is a bug, not a slow path.
        """
        qv = embed(query)
        target = _lsh_bucket(qv)
        # probe the query's bucket and hamming-distance-1 neighbors
        probes = [target] + [target ^ (1 << i) for i in range(_N_PLANES)]
        scored: list[tuple[str, float]] = []
        probed = 0
        for cluster in clusters:
            shard = self._shards.get(cluster, {})
            for code in probes:
                for key, vec in shard.get(code, {}).items():
                    if probed >= max_candidates:
                        break
                    scored.append((key, cosine(qv, vec)))
                    probed += 1
        if not scored:
            # bounded fallback: full scan of the already-narrowed clusters only
            for cluster in clusters:
                for bucket in self._shards.get(cluster, {}).values():
                    for key, vec in bucket.items():
                        if probed >= max_candidates:
                            break
                        scored.append((key, cosine(qv, vec)))
                        probed += 1
        scored.sort(key=lambda kv: kv[1], reverse=True)
        return scored[:top_k], probed
