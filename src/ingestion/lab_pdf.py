"""Lab PDF and OCR report extraction pipeline with reference range and plausibility checks.

Owner: Hema (Reasoning agents and checks).
Docs: docs/02-ingestion.md section 1 & docs/team/hema.md Phase 3 task 1.
"""

import re
from typing import Any

from pydantic import BaseModel, Field

from src.common.clock import IdFactory, SequentialIdFactory
from src.common.models import (
    Confirmation,
    Finding,
    Provenance,
    ReferenceRange,
)
from src.common.span import span_check
from src.common.types import TrustTier
from src.ingestion.coding import check_and_normalize_measurement, normalize_concept


class LabReportResult(BaseModel):
    findings: list[Finding] = Field(default_factory=list)
    rejected_rows: list[dict[str, Any]] = Field(default_factory=list)
    critical_values: list[str] = Field(default_factory=list)
    needs_checkpoint_1: bool = True  # Lab PDF and OCR reports always route through CP1


def parse_lab_text_report(
    report_text: str,
    document_id: str,
    encounter_id: str,
    is_ocr: bool = False,
    id_factory: IdFactory | None = None,
) -> LabReportResult:
    """Parse tabular lab report text (e.g. from PDF text layer or OCR engine).

    Expected format: Lines containing test name, numeric value, unit, and optional reference range.
    Example:
      PLATELET COUNT: 85,000 /uL (150,000 - 450,000)
      HEMOGLOBIN: 14.2 g/dL (12.0 - 16.0)
      TOTAL BILIRUBIN: 3.4 mg/dL (0.2 - 1.2)
    """
    id_factory = id_factory or SequentialIdFactory()
    findings: list[Finding] = []
    rejected_rows: list[dict[str, Any]] = []
    critical_values: list[str] = []

    # Regex to capture test row: Test Name [:=] Value [Unit] [(Ref Range)]
    row_pattern = re.compile(
        r"^(?P<name>[A-Za-z\s\(\)\/\.-]+?)[\s:=]+\s*(?P<val>\d+(?:[\.,]\d+)?)\s*(?P<unit>[A-Za-z0-9\*\/%^]+)?(?:\s*[\(\[](?P<ref>[^\)\]]+)[\)\]])?",
        re.MULTILINE,
    )

    for match in row_pattern.finditer(report_text):
        row_quote = match.group(0).strip()
        test_name = match.group("name").strip()
        val_str = match.group("val").replace(",", "")
        unit = (match.group("unit") or "").strip()

        # Skip headers or irrelevant metadata rows
        if any(
            h in test_name.lower()
            for h in ["page", "date", "age", "doctor", "phone", "test", "investigation"]
        ):
            continue

        try:
            numeric_val = float(val_str)
        except ValueError:
            rejected_rows.append({"row": row_quote, "reason": f"Non-numeric value '{val_str}'"})
            continue

        # Step 2: Grounding (verify line in source)
        span = span_check(report_text, row_quote)
        char_start = span.char_start if span else match.start()
        char_end = span.char_end if span else match.end()

        # Step 4: Code & normalize
        concept = normalize_concept(test_name)
        plaus = check_and_normalize_measurement(concept.code, numeric_val, unit)

        if not plaus.is_plausible:
            rejected_rows.append(
                {
                    "row": row_quote,
                    "reason": plaus.warning
                    or f"Implausible value {numeric_val} for {concept.display}",
                }
            )
            continue

        # Use the reporting lab's own reference range when the row prints one (docs/02
        # step 4: "use the local lab's range, not a textbook one"). Critical limits still
        # come from the agreed critical-value list.
        ref_text = match.group("ref")
        ref_nums = re.findall(r"\d+(?:[.,]\d+)*", ref_text or "")
        if len(ref_nums) == 2 and isinstance(plaus.normalized_value, float) and numeric_val:
            factor = plaus.normalized_value / numeric_val
            low, high = (float(x.replace(",", "")) * factor for x in ref_nums)
            plaus.reference_range = ReferenceRange(
                low=round(low, 3), high=round(high, 3), source="local-lab"
            )
            if plaus.interpretation in ("low", "normal", "high"):
                if plaus.normalized_value < low:
                    plaus.interpretation = "low"
                elif plaus.normalized_value > high:
                    plaus.interpretation = "high"
                else:
                    plaus.interpretation = "normal"

        if plaus.interpretation in ("critical_low", "critical_high"):
            critical_values.append(
                f"{concept.display} ({plaus.normalized_value} {plaus.normalized_unit})"
            )

        # All OCR and PDF reports require Checkpoint 1 confirmation (T6 until confirmed)
        trust_tier = TrustTier.T6
        confirmation = Confirmation(status="pending")

        finding = Finding(
            id=id_factory.new_id("f-lab"),
            encounter_id=encounter_id,
            kind="lab",
            code=concept,
            original_text=row_quote,
            value=plaus.normalized_value,
            unit=plaus.normalized_unit,
            reference_range=plaus.reference_range,
            interpretation=plaus.interpretation,
            assertion="present",
            trend="single_value",
            provenance=Provenance(
                source_id=document_id,
                source_type="lab_pdf" if not is_ocr else "lab_photo",
                char_start=char_start,
                char_end=char_end,
                quote=row_quote,
                extractor="lab_pdf_parser@0.3.0",
                method="field_mapping" if not is_ocr else "ocr",
            ),
            confidence=0.98 if not is_ocr else 0.88,
            trust_tier=trust_tier,
            confirmation=confirmation,
        )
        findings.append(finding)

    return LabReportResult(
        findings=findings,
        rejected_rows=rejected_rows,
        critical_values=critical_values,
        needs_checkpoint_1=True,
    )
