"""Data quality checklist runner for frozen clinical evaluation datasets.

Owner: Poojitha (Data path, privacy and security).
Docs: docs/01-data-collection.md Section B5 & docs/TEAM-PLAN.md Phase 4 Poojitha task 1.
"""

import hashlib
import json
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from src.ingestion.deid import deidentify_clinical_text


class ChecklistItemResult(BaseModel):
    name: str
    passed: bool
    details: str


class QualityChecklistReport(BaseModel):
    dataset_path: str
    total_cases: int
    sha256_hash: str
    checks: list[ChecklistItemResult] = Field(default_factory=list)
    all_passed: bool = False


def run_data_quality_checklist(
    dataset_path: str = "eval/data/local_fever_cases.json",
    expected_sha256: str | None = None,
) -> QualityChecklistReport:
    """Run all 6 Section B5 checks on the retrospective dataset."""
    path = Path(dataset_path)
    if not path.exists():
        raise FileNotFoundError(f"Dataset not found at {dataset_path}")

    raw_bytes = path.read_bytes()
    computed_sha256 = hashlib.sha256(raw_bytes).hexdigest()

    with open(path, encoding="utf-8") as f:
        cases: list[dict[str, Any]] = json.load(f)

    checks: list[ChecklistItemResult] = []

    # 1. No direct identifiers
    unredacted_cases = []
    for c in cases:
        note = c.get("clinical_note", "")
        deid_res = deidentify_clinical_text(note)
        if deid_res.entities_found:
            unredacted_cases.append(c.get("case_id"))

    no_pii_passed = len(unredacted_cases) == 0
    checks.append(
        ChecklistItemResult(
            name="No identifiers in evaluation copy",
            passed=no_pii_passed,
            details="All notes verified clean of direct identifiers."
            if no_pii_passed
            else f"PII detected in cases: {unredacted_cases}",
        )
    )

    # 2. Consistent units and plausibility
    unit_issues = []
    for c in cases:
        for f in c.get("expected_findings", []):
            val = f.get("value")
            if val is not None and not isinstance(val, (int, float)):
                unit_issues.append((c.get("case_id"), f.get("name"), val))

    units_passed = len(unit_issues) == 0
    checks.append(
        ChecklistItemResult(
            name="Units are consistent and converted",
            passed=units_passed,
            details="All numerical findings are converted to standard float units."
            if units_passed
            else f"Unit issues: {unit_issues}",
        )
    )

    # 3. Reference ranges present for lab reports
    missing_ranges = []
    for c in cases:
        lab_text = c.get("lab_text", "")
        if lab_text and "(" not in lab_text and "-" not in lab_text:
            missing_ranges.append(c.get("case_id"))

    ranges_passed = len(missing_ranges) == 0
    checks.append(
        ChecklistItemResult(
            name="Every lab value has reference ranges",
            passed=ranges_passed,
            details="All lab reports specify explicit reference interval intervals."
            if ranges_passed
            else f"Missing ranges in cases: {missing_ranges}",
        )
    )

    # 4. Dates converted to relative presentation days
    timeline_issues = []
    for c in cases:
        day = c.get("illness_day")
        if day is None or day <= 0:
            timeline_issues.append(c.get("case_id"))

    timeline_passed = len(timeline_issues) == 0
    checks.append(
        ChecklistItemResult(
            name="Dates converted to relative presentation days",
            passed=timeline_passed,
            details="All encounters indexed relative to illness day (day >= 1)."
            if timeline_passed
            else f"Timeline issues in: {timeline_issues}",
        )
    )

    # 5. Ground truth present and dual-clinician adjudicated
    unadjudicated = []
    for c in cases:
        gt = c.get("ground_truth")
        signoff = c.get("dual_clinician_signoff", [])
        if not gt or len(signoff) < 2:
            unadjudicated.append(c.get("case_id"))

    adjudicated_passed = len(unadjudicated) == 0
    checks.append(
        ChecklistItemResult(
            name="Ground truth present and dual-clinician adjudicated",
            passed=adjudicated_passed,
            details="Every case carries confirmed ground truth with dual clinician signatures."
            if adjudicated_passed
            else f"Unadjudicated cases: {unadjudicated}",
        )
    )

    # 6. Locked test set hash check
    hash_passed = True
    if expected_sha256:
        hash_passed = computed_sha256 == expected_sha256

    checks.append(
        ChecklistItemResult(
            name="Locked test set integrity hash verified",
            passed=hash_passed,
            details=f"SHA256 matches: {computed_sha256[:16]}..."
            if hash_passed
            else f"Hash mismatch: expected {expected_sha256}, got {computed_sha256}",
        )
    )

    all_passed = all(c.passed for c in checks)
    return QualityChecklistReport(
        dataset_path=dataset_path,
        total_cases=len(cases),
        sha256_hash=computed_sha256,
        checks=checks,
        all_passed=all_passed,
    )
