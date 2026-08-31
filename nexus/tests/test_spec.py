import pytest

from nexus.fleet import ANALYST_TEMPLATE, SEED_TAXONOMY
from nexus.spec import (
    UNTRUSTED_CONTENT_CLAUSE,
    SpecValidationError,
    validate_spec,
)


def make_record(**overrides):
    record = ANALYST_TEMPLATE.instantiate(SEED_TAXONOMY[0], "core", "human:test")
    record.update(overrides)
    return record


def test_valid_record_passes():
    spec = validate_spec(make_record())
    assert spec.identity.agent_id == "communication.email_triage.core"


def test_untrusted_content_clause_is_required():
    record = make_record()
    record["operating_instructions"] = "Do the task."
    with pytest.raises(SpecValidationError, match="untrusted-content clause"):
        validate_spec(record)


def test_every_seed_agent_carries_untrusted_clause():
    for node in SEED_TAXONOMY:
        record = ANALYST_TEMPLATE.instantiate(node, "core", "human:test")
        assert UNTRUSTED_CONTENT_CLAUSE in record["operating_instructions"]
        validate_spec(record)


def test_bad_agent_id_blocks_with_actionable_error():
    record = make_record()
    record["identity"] = {**record["identity"], "agent_id": "NotValid"}
    with pytest.raises(SpecValidationError, match="domain.capability.variant"):
        validate_spec(record)


def test_bad_version_blocks():
    record = make_record()
    record["identity"] = {**record["identity"], "version": "1.0"}
    with pytest.raises(SpecValidationError, match="semantic"):
        validate_spec(record)


def test_unknown_fields_are_rejected_not_coerced():
    record = make_record()
    record["extra_namespace"] = {"anything": 1}
    with pytest.raises(SpecValidationError):
        validate_spec(record)


def test_execute_tier_requires_tool_allowlist():
    record = make_record()
    record["permissions"] = {
        "tool_allowlist": [],
        "risk_tier": "execute",
        "data_sensitivity": [],
    }
    with pytest.raises(SpecValidationError, match="tool allow-list"):
        validate_spec(record)
