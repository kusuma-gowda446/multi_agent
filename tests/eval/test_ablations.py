"""Unit tests for Phase 2 ablation evaluation harness.

Owner: Kusuma (Control, screen and measurement).
"""

from pathlib import Path

from eval.ablations import run_phase2_ablations


def test_phase2_ablations_execution(tmp_path):
    report_path = tmp_path / "ablation_report.json"
    report = run_phase2_ablations(
        sample_file_path="eval/data/ddxplus_sample.json",
        kb_path="kb/",
        corpus_path="corpus/fever_guidelines.yaml",
        report_output_path=str(report_path),
    )

    assert report.total_cases == 10
    assert "llm_only" in report.variants
    assert "kb_only" in report.variants
    assert "full_system" in report.variants

    full_v = report.variants["full_system"]
    assert full_v.metrics is not None
    assert 0.0 <= full_v.metrics.must_not_miss_recall <= 1.0
    assert full_v.avg_latency_ms > 0
    # With no LLM configured the LLM-only baseline is reported as not run, never invented
    if report.variants["llm_only"].metrics is None:
        assert "NOT RUN" in report.variants["llm_only"].description
        assert full_v.total_tokens == 0

    assert Path(report_path).exists()
