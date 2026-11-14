"""Unit tests for DDXPlus ingestion and Phase 1 benchmark execution.

Owner: Poojitha (Ingestion) & Kusuma (Measurement).
Docs: docs/team/poojitha.md & docs/team/kusuma.md Phase 1.
"""

from eval.benchmark import run_ddxplus_benchmark
from src.common.types import TrustTier
from src.ingestion.ddxplus import map_ddxplus_case_to_findings


def test_map_ddxplus_case():
    raw = {
        "case_id": "ddx-test-01",
        "age": 25,
        "sex": "M",
        "presenting_complaint": "acute_fever",
        "ground_truth": "Dengue",
        "is_must_not_miss": True,
        "evidences": [{"name": "Retro-orbital pain", "assertion": "present", "code": "426000000"}],
    }
    context, findings, gt, is_mnm = map_ddxplus_case_to_findings(raw)
    assert context.age == 25
    assert context.sex == "male"
    assert len(findings) == 1
    assert findings[0].id == "f-ddx-test-01-00"
    assert findings[0].trust_tier == TrustTier.T1
    assert gt == "Dengue"
    assert is_mnm is True


def test_ddxplus_benchmark_run():
    metrics = run_ddxplus_benchmark()
    assert metrics.total_cases == 10
    assert metrics.top_5_accuracy >= 0.50
    assert metrics.must_not_miss_recall == 1.0  # 100% must-not-miss retention
