"""Unit tests for Phase 4 evaluation on local retrospective cases.

Owner: Kusuma (Control, screen and measurement).
"""

from eval.eval_local_cases import evaluate_local_cases


def test_phase4_local_evaluation_execution():
    report = evaluate_local_cases()
    assert report.total_cases == 5
    assert report.all_safety_targets_met is True

    full_variant = report.variants["Full System"]
    assert full_variant.metrics.top_3_accuracy >= 0.80
    assert full_variant.metrics.must_not_miss_recall == 1.0
    assert full_variant.unsafe_test_recommendations == 0
    assert full_variant.expected_calibration_error <= 0.12
