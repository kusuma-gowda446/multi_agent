"""Unit tests for Phase 4 evaluation on the frozen case file.

Owner: Kusuma (Control, screen and measurement).
"""

from eval.eval_local_cases import evaluate_local_cases


def test_phase4_local_evaluation_execution(monkeypatch):
    monkeypatch.setenv("MEDAGENTS_LLM_MODE", "off")
    report = evaluate_local_cases(report_output_path=None)
    assert report.total_cases == 5
    assert "synthetic" in report.dataset_note

    kb = report.variants["kb_only"]
    assert kb.status == "ran" and kb.metrics is not None
    assert kb.metrics.must_not_miss_recall == 1.0
    assert kb.unsafe_test_recommendations == 0
    # The severe malaria vignette has a critical haemoglobin and altered sensorium
    assert kb.escalated_cases >= 1

    # Without verifiers no likelihood ratio can enter a score
    nv = report.variants["no_verifiers"]
    assert nv.metrics is not None
    assert nv.metrics.top_1_accuracy <= kb.metrics.top_1_accuracy

    # LLM variants are reported as not run, never filled with made-up numbers
    for key in ("full", "llm_only", "no_devils_advocate"):
        assert report.variants[key].status == "not_run"
