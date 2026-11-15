"""Tests for data quality checklist verification.

Owner: Poojitha (Data path, privacy and security).
"""

import json

from src.ingestion.quality_checklist import run_data_quality_checklist

PREREG = json.load(open("eval/preregistration.json", encoding="utf-8"))


def test_data_quality_checklist_on_local_fever_cases():
    report = run_data_quality_checklist(
        dataset_path="eval/data/local_fever_cases.json",
        expected_sha256=PREREG["frozen_test_set"]["sha256"],
    )
    assert report.total_cases == 5
    by_name = {c.name: c for c in report.checks}
    # The vignettes are synthetic and nobody has adjudicated them: this check must fail
    # until two clinicians sign each case (docs/VALIDATION.md I-08).
    assert by_name["Ground truth present and dual-clinician adjudicated"].passed is False
    assert report.all_passed is False
    assert all(c.passed for n, c in by_name.items() if "adjudicated" not in n)
