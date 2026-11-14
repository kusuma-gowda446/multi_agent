"""Test to ensure the verifier benchmark runs and maintains 100% accuracy.

Owner: Hema (Reasoning and verifiers).
"""

from eval.verifier_metrics import run_verifier_benchmark


def test_all_verifiers_pass_benchmark():
    report = run_verifier_benchmark()
    assert report.all_passed is True
    assert report.overall_accuracy == 1.0
    for r in report.results:
        assert r.passed is True
        assert r.accuracy == 1.0
