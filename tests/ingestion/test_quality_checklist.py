"""Tests for data quality checklist verification.

Owner: Poojitha (Data path, privacy and security).
"""

from src.ingestion.quality_checklist import run_data_quality_checklist


def test_data_quality_checklist_on_local_fever_cases():
    report = run_data_quality_checklist(
        dataset_path="eval/data/local_fever_cases.json",
        expected_sha256="6417e123f50af1bc816434e70ec5bdacd258da29f0d47532e70318834c54a05c",
    )
    assert report.total_cases == 5
    assert report.all_passed is True
    assert all(c.passed for c in report.checks)
