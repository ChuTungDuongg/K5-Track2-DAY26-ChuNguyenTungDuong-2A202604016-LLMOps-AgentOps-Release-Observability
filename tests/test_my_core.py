"""Boundary cases for evidence-first gates and auditable release decisions."""

import json
import pytest

from lab.bundle import Bundle, PINNED_FIELDS, compute_digest
from lab.gate import QUALITY_CHECKS, REQUIRED_METRICS, decide
from lab.registry import LocalRegistry
from lab.release import AUDIT_FIELDS, decide_and_record


def test_digest_is_independent_of_nested_key_order():
    first = {"model": "logix-mini", "params": {"temperature": 0.2, "nested": {"b": 2, "a": 1}},
             "prompt": "Trả JSON", "tools": [{"parameters": {"b": 2, "a": 1}, "name": "lookup"}]}
    second = {"tools": [{"name": "lookup", "parameters": {"a": 1, "b": 2}}], "prompt": "Trả JSON",
              "params": {"nested": {"a": 1, "b": 2}, "temperature": 0.2}, "model": "logix-mini"}
    assert compute_digest(first) == compute_digest(second)
    assert compute_digest(first) != compute_digest({**first, "tools": []})


@pytest.mark.parametrize("field", PINNED_FIELDS)
def test_digest_changes_for_every_pinned_field(field):
    baseline = {"model": "logix-mini", "params": {}, "prompt": "JSON", "tools": []}
    changed = {**baseline, field: "changed"}
    assert compute_digest(baseline) != compute_digest(changed)


def test_digest_distinguishes_absent_and_null_fields():
    assert compute_digest({"model": "x"}) != compute_digest({"model": "x", "tools": None})


@pytest.mark.parametrize("role", ["baseline", "candidate"])
@pytest.mark.parametrize("metric", REQUIRED_METRICS)
def test_gate_missing_evidence_takes_priority_over_quality_failures(policy, metrics, role, metric):
    reports = {"baseline": metrics(), "candidate": metrics(json_valid_rate=0.5, tool_error_rate=0.8)}
    reports[role].pop(metric)
    result = decide(reports["baseline"], reports["candidate"], policy)
    assert result["decision"] == "INCONCLUSIVE"
    assert any(role in reason and metric in reason for reason in result["reasons"])


@pytest.mark.parametrize("role", ["baseline", "candidate"])
def test_gate_judge_coverage_is_required_for_both_reports(policy, metrics, role):
    reports = {"baseline": metrics(), "candidate": metrics()}
    reports[role]["judge_coverage"] = 0.8999
    assert decide(reports["baseline"], reports["candidate"], policy)["decision"] == "INCONCLUSIVE"


@pytest.mark.parametrize("metric", ["p95_latency_ms", "cost_per_item_usd"])
def test_gate_cannot_compare_against_zero_baseline_denominator(policy, metrics, metric):
    assert decide(metrics(**{metric: 0}), metrics(), policy)["decision"] == "INCONCLUSIVE"


def test_gate_exact_thresholds_pass_and_evaluate_every_check(policy, metrics):
    baseline = metrics()
    candidate = metrics(n=15, judge_coverage=0.9, json_valid_rate=0.95, tool_error_rate=0.05,
                        score=0.78, p95_latency_ms=1300, cost_per_item_usd=0.0002)
    result = decide(baseline, candidate, policy)
    assert result["decision"] == "PASS"
    assert [item["name"] for item in result["checks"]] == list(QUALITY_CHECKS)
    assert not result["reasons"]


def test_gate_detects_relative_regression_and_all_failures(policy, metrics):
    result = decide(metrics(score=0.99), metrics(score=0.96, json_valid_rate=0.9, tool_error_rate=0.1,
                                              p95_latency_ms=1400, cost_per_item_usd=0.0003), policy)
    assert result["decision"] == "FAIL"
    assert len(result["checks"]) == len(result["reasons"]) == 5


@pytest.mark.parametrize("value", [None, float("nan"), float("inf")])
def test_gate_does_not_pass_non_finite_or_unscored_metrics(policy, metrics, value):
    assert decide(metrics(), metrics(score=value), policy)["decision"] == "INCONCLUSIVE"


def make_registry(tmp_path):
    registry = LocalRegistry(tmp_path / "registry.json")
    old_data = {"model": "logix-mini", "prompt": "baseline", "params": {}, "tools": []}
    old = Bundle(tmp_path / "v1.yaml", old_data, compute_digest(old_data))
    entry = registry.register(old)
    registry.set_label(entry["version"], "production", reason="test baseline")
    new_data = {**old_data, "prompt": "candidate"}
    candidate = Bundle(tmp_path / "v2.yaml", new_data, compute_digest(new_data))
    return registry, entry, candidate


def run_decision(tmp_path, policy, decision, override=None, registry_args=None):
    registry, baseline, candidate = registry_args or make_registry(tmp_path)
    record = decide_and_record(release_id="rel-boundary", gate_result={"decision": decision},
                               candidate=candidate, baseline_entry=baseline, registry=registry,
                               audit_path=tmp_path / "audit.jsonl", policy=policy,
                               dataset_version="ds-test", evidence={"gate": "report.json"},
                               actor="student-2A202604016", override=override)
    return registry, record


def test_release_inconclusive_pauses_and_preserves_production(tmp_path, policy):
    registry, record = run_decision(tmp_path, policy, "INCONCLUSIVE")
    assert record["action"] == "paused"
    assert registry.by_label()["version"] == record["production_version_after"] == 1
    assert len(registry.state["versions"]) == 2
    assert set(record) == set(AUDIT_FIELDS)
    lines = (tmp_path / "audit.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1 and json.loads(lines[0]) == record


@pytest.mark.parametrize("decision", ["FAIL", "INCONCLUSIVE"])
def test_release_named_override_promotes_and_retains_original_gate_result(tmp_path, policy, decision):
    override = {"name": "emergency-promotion-v1", "reason": "Mô phỏng khẩn cấp", "ticket": "INC-TEST"}
    registry, record = run_decision(tmp_path, policy, decision, override)
    assert record["action"] == "override-promoted"
    assert record["decision"] == decision and record["override"] == override
    assert registry.by_label()["version"] == 2


@pytest.mark.parametrize("override", [
    {}, {"name": "unknown", "reason": "gấp", "ticket": "INC-1"},
    {"name": "emergency-promotion-v1", "reason": " ", "ticket": "INC-1"},
    {"name": "emergency-promotion-v1", "reason": "gấp", "ticket": 123},
])
def test_release_invalid_override_never_promotes_or_writes_audit(tmp_path, policy, override):
    registry_args = make_registry(tmp_path)
    registry = registry_args[0]
    with pytest.raises(ValueError):
        run_decision(tmp_path, policy, "FAIL", override, registry_args)
    assert registry.by_label()["version"] == 1
    assert not (tmp_path / "audit.jsonl").exists()


def test_release_reuses_registered_candidate_version_and_appends_audit(tmp_path, policy):
    registry_args = make_registry(tmp_path)
    registry, paused = run_decision(tmp_path, policy, "INCONCLUSIVE", registry_args=registry_args)
    registry, promoted = run_decision(tmp_path, policy, "PASS", registry_args=registry_args)
    assert paused["candidate_version"] == promoted["candidate_version"] == 2
    assert len(registry.state["versions"]) == 2
    assert registry.by_label()["version"] == 2
    assert len((tmp_path / "audit.jsonl").read_text(encoding="utf-8").splitlines()) == 2
