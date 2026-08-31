"""Scale-plan verification: the tier structure and invariants hold as the
population grows by orders of magnitude; only fan-out changes."""
import time

from nexus.fleet import SEED_TAXONOMY, build_fleet


def test_same_shape_at_every_scale():
    small = build_fleet(variants_per_capability=1)
    large = build_fleet(variants_per_capability=100)
    # tier structure identical: same domains, same clusters -- only fan-out grows
    assert small.registry.domains() == large.registry.domains()
    for d in small.registry.domains():
        assert small.registry.clusters(d) == large.registry.clusters(d)
    assert large.registry.stats().population == 100 * len(SEED_TAXONOMY)
    assert small.registry.stats().population == len(SEED_TAXONOMY)


def test_routing_stays_sub_linear_as_population_grows():
    touches = {}
    for variants in (10, 100):
        fleet = build_fleet(variants_per_capability=variants)
        fleet.registry.scan_counter.touches = 0
        fleet.router.route("triage my unread email inbox")
        touches[variants] = fleet.registry.scan_counter.touches
        assert touches[variants] < fleet.registry.stats().population
    # 10x the population must NOT mean 10x the request-path work
    assert touches[100] < touches[10] * 10


def test_engagement_stays_bounded_at_scale():
    fleet = build_fleet(variants_per_capability=100)
    decision = fleet.router.route("summarize email and messages and plan meetings")
    assert len(decision.selected) <= fleet.router.engagement_ceiling


def test_batched_growth_at_thousand_scale_stays_unique():
    t0 = time.monotonic()
    fleet = build_fleet(variants_per_capability=72)  # 1,008 specialists
    stats = fleet.registry.stats()
    assert stats.population == 72 * len(SEED_TAXONOMY)
    ids = fleet.registry.all_ids()
    assert len(ids) == len({i for i in ids})
    assert time.monotonic() - t0 < 30  # growth pipeline is tractable
