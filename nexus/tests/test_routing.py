from nexus.fleet import build_fleet


def test_routing_never_scans_full_population():
    """Sub-linearity is a runnable invariant: per-agent touches on a request
    must stay well below the population size."""
    fleet = build_fleet(variants_per_capability=50)
    population = fleet.registry.stats().population
    assert population == 700
    fleet.registry.scan_counter.touches = 0
    decision = fleet.router.route("summarize my unread email inbox")
    assert decision.selected
    # Only the chosen clusters' shards were searched -- a fraction of the pool.
    assert fleet.registry.scan_counter.touches < population / 2
    assert fleet.registry.scan_counter.touches > 0


def test_engagement_ceiling_enforced():
    fleet = build_fleet(variants_per_capability=50)
    decision = fleet.router.route("email inbox triage summarize draft compose")
    assert len(decision.selected) <= fleet.router.engagement_ceiling
    # a caller asking for more than the ceiling is still capped
    decision2 = fleet.router.route("plan meetings and detect calendar conflicts",
                                   max_agents=10_000)
    assert len(decision2.selected) <= fleet.router.engagement_ceiling


def test_routing_decision_is_explainable():
    fleet = build_fleet()
    decision = fleet.router.route("categorize my spending this month")
    assert decision.considered_domains
    assert decision.considered_clusters
    assert "stage1" in decision.rationale and "stage3" in decision.rationale


def test_repeated_tasks_hit_the_cache():
    fleet = build_fleet()
    first = fleet.router.route("audit my subscriptions")
    fleet.registry.scan_counter.touches = 0
    second = fleet.router.route("  Audit my  SUBSCRIPTIONS ")
    assert second.cached is True
    assert second.selected == first.selected
    assert fleet.registry.scan_counter.touches == 0  # zero tokens re-spent


def test_only_active_agents_are_selected():
    fleet = build_fleet()
    for aid in list(fleet.registry.all_ids()):
        spec = fleet.registry.get(aid)
        if spec.identity.domain == "finance":
            fleet.registry.transition(aid, "deprecated")
    decision = fleet.router.route("categorize my spending budget")
    for aid in decision.selected:
        assert fleet.registry.get(aid).lifecycle.state.value == "active"
