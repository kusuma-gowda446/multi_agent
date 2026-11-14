"""Ingestion evaluation benchmark for extraction accuracy, span grounding, and critical value safety.

Owner: Kusuma (Control, screen and measurement).
Docs: docs/02-ingestion.md section 4 & docs/TEAM-PLAN.md Phase 3 Kusuma task 3.
"""

import json
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from src.common.clock import SequentialIdFactory
from src.ingestion.extract import extract_findings_from_text
from src.ingestion.lab_pdf import parse_lab_text_report


class IngestionMetricReport(BaseModel):
    benchmark_name: str = "Local Fever Cases Ingestion Evaluation"
    total_cases: int
    extraction_precision: float
    extraction_recall: float
    extraction_f1: float
    span_grounding_rate: float
    critical_value_miss_rate: float  # MUST BE 0.0%
    avg_confirmation_burden: float  # average items per case at Checkpoint 1
    case_results: list[dict[str, Any]] = Field(default_factory=list)


def run_ingestion_benchmark(
    cases_path: str = "eval/data/local_fever_cases.json",
    report_output_path: str = "eval/reports/phase3_ingestion.json",
) -> IngestionMetricReport:
    """Run extraction and lab ingestion on frozen local fever cases and measure accuracy."""
    with open(cases_path, encoding="utf-8") as f:
        cases = json.load(f)

    id_factory = SequentialIdFactory()

    total_expected = 0
    total_extracted = 0
    total_true_positives = 0
    total_grounded_facts = 0
    total_facts_extracted = 0
    critical_expected = 0
    critical_detected = 0
    total_checkpoint1_items = 0

    case_details: list[dict[str, Any]] = []

    for c in cases:
        case_id = c["case_id"]
        note_text = c.get("clinical_note", "")
        lab_text = c.get("lab_text", "")
        expected_findings = c.get("expected_findings", [])

        # 1. Ingest Clinical Note
        note_res = extract_findings_from_text(
            document_text=note_text,
            document_id=f"doc-note-{case_id}",
            encounter_id=case_id,
            source_type="clinical_note",
            llm=None,  # Rule + NLP parser
            id_factory=id_factory,
        )

        # 2. Ingest Lab Text Report
        lab_res = parse_lab_text_report(
            report_text=lab_text,
            document_id=f"doc-lab-{case_id}",
            encounter_id=case_id,
            is_ocr=False,
            id_factory=id_factory,
        )

        all_findings = note_res.findings + lab_res.findings
        all_rejected = note_res.rejected_facts + lab_res.rejected_rows
        all_criticals = note_res.critical_values + lab_res.critical_values

        total_checkpoint1_items += len(all_findings)
        total_facts_extracted += len(all_findings) + len(all_rejected)
        total_grounded_facts += len(all_findings)

        # Match against expected findings
        extracted_tuples = {(f.code.display.lower(), f.assertion.lower()) for f in all_findings}
        # Also allow matching by name
        extracted_names = {f.code.display.lower() for f in all_findings}

        case_tp = 0
        for exp in expected_findings:
            total_expected += 1
            exp_name = exp["name"].lower()
            exp_assert = exp.get("assertion", "present").lower()

            # Check if critical
            if exp.get("interpretation") in ("critical_low", "critical_high"):
                critical_expected += 1
                if any(exp_name in crit.lower() for crit in all_criticals):
                    critical_detected += 1

            if (exp_name, exp_assert) in extracted_tuples or exp_name in extracted_names:
                case_tp += 1

        total_true_positives += case_tp
        total_extracted += len(all_findings)

        case_details.append(
            {
                "case_id": case_id,
                "ground_truth": c["ground_truth"],
                "extracted_count": len(all_findings),
                "expected_count": len(expected_findings),
                "true_positives": case_tp,
                "critical_values": all_criticals,
            }
        )

    prec = total_true_positives / max(1, total_extracted)
    rec = total_true_positives / max(1, total_expected)
    f1 = 2 * prec * rec / max(1e-6, prec + rec)
    grounding_rate = total_grounded_facts / max(1, total_facts_extracted)
    crit_miss_rate = (
        (critical_expected - critical_detected) / max(1, critical_expected)
        if critical_expected > 0
        else 0.0
    )
    avg_cp1_burden = total_checkpoint1_items / max(1, len(cases))

    report = IngestionMetricReport(
        total_cases=len(cases),
        extraction_precision=round(prec, 4),
        extraction_recall=round(rec, 4),
        extraction_f1=round(f1, 4),
        span_grounding_rate=round(grounding_rate, 4),
        critical_value_miss_rate=round(crit_miss_rate, 4),
        avg_confirmation_burden=round(avg_cp1_burden, 2),
        case_results=case_details,
    )

    out_path = Path(report_output_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(report.model_dump(), f, indent=2)

    return report


if __name__ == "__main__":
    rep = run_ingestion_benchmark()
    print("=" * 60)
    print("Phase 3 Real-World Ingestion Evaluation Results:")
    print("=" * 60)
    print(f"Total Cases:              {rep.total_cases}")
    print(f"Extraction Precision:     {rep.extraction_precision * 100:.1f}%")
    print(f"Extraction Recall:        {rep.extraction_recall * 100:.1f}%")
    print(f"Extraction F1-Score:      {rep.extraction_f1 * 100:.1f}%")
    print(f"Span Grounding Rate:      {rep.span_grounding_rate * 100:.1f}%")
    print(f"Critical Value Miss Rate: {rep.critical_value_miss_rate * 100:.1f}% (TARGET: 0.0%)")
    print(f"Avg Confirmation Burden:  {rep.avg_confirmation_burden:.1f} items/case at Checkpoint 1")
