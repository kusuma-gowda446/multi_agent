"""DDXPlus synthetic dataset loader and finding mapper.

Owner: Poojitha (Data path, privacy and security).
Docs: docs/team/poojitha.md Phase 1 task 3 & docs/ddxplus-exploration.md.
"""

from typing import Any

from src.common.models import (
    Concept,
    Confirmation,
    Finding,
    PatientContext,
    Provenance,
)
from src.common.types import TrustTier


def map_ddxplus_case_to_findings(
    case_data: dict[str, Any],
) -> tuple[PatientContext, list[Finding], str, bool]:
    """Map a DDXPlus case into PatientContext and confirmed Finding records.

    Returns:
        (PatientContext, list[Finding], ground_truth_disease, is_must_not_miss)
    """
    case_id = case_data.get("case_id", "ddx-001")
    age = int(case_data.get("age", 30))
    sex = "male" if case_data.get("sex", "M") == "M" else "female"
    complaint = case_data.get("presenting_complaint", "acute_fever")
    ground_truth = case_data.get("ground_truth", "Unknown")
    is_mnm = bool(case_data.get("is_must_not_miss", False))

    context = PatientContext(
        age=age,
        sex=sex,
        region="south_india",
        season="monsoon",
        setting="OPD",
        presenting_complaint=complaint,
        illness_day=4,
    )

    findings: list[Finding] = []
    for idx, ev in enumerate(case_data.get("evidences", [])):
        code_str = ev.get("code", f"LOCAL-{idx}")
        name_str = ev.get("name", "Unknown symptom")
        assertion = ev.get("assertion", "present")
        finding_group = ev.get("finding_group")

        kind = "symptom"
        if "work" in name_str.lower() or "exposure" in name_str.lower():
            kind = "exposure"
        elif "jaundice" in name_str.lower() or "rash" in name_str.lower():
            kind = "sign"
        elif "thrombocytopenia" in name_str.lower() or "leukopenia" in name_str.lower():
            kind = "lab"

        f = Finding(
            id=f"f-{case_id}-{idx:02d}",
            encounter_id=case_id,
            kind=kind,  # type: ignore
            code=Concept(system="SNOMED-CT", code=code_str, display=name_str),
            assertion=assertion,
            finding_group=finding_group,
            trust_tier=TrustTier.T1,  # Ground truth synthetic practice data is pre-confirmed
            provenance=Provenance(
                source_id=f"ddxplus-dataset-{case_id}",
                source_type="intake_form",
                extractor="ddxplus-loader@0.1.0",
                method="field_mapping",
            ),
            confirmation=Confirmation(status="confirmed", by="synthetic-oracle"),
        )
        findings.append(f)

    return context, findings, ground_truth, is_mnm
