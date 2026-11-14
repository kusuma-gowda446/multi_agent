"""Unit tests for Lab PDF report parser.

Owner: Hema (Reasoning agents and checks).
"""

from src.common.clock import SequentialIdFactory
from src.common.types import TrustTier
from src.ingestion.lab_pdf import parse_lab_text_report


def test_parse_lab_text_report():
    id_factory = SequentialIdFactory()
    report = """
    HOSPITAL CLINICAL LABORATORY REPORT
    PATIENT ID: pt-001   DATE: 14-Nov-2026

    PLATELET COUNT: 85,000 /uL (150,000 - 450,000)
    TOTAL BILIRUBIN: 3.4 mg/dL (0.2 - 1.2)
    LEUKOCYTES: 3.1 10*3/uL (4.0 - 11.0)
    HEMOGLOBIN: 13.5 g/dL (12.0 - 16.0)
    """

    res = parse_lab_text_report(
        report_text=report,
        document_id="doc-lab-1",
        encounter_id="enc-lab-1",
        is_ocr=False,
        id_factory=id_factory,
    )

    assert len(res.findings) == 4
    assert res.needs_checkpoint_1 is True

    # Platelets normalized to 85.0 (10*3/uL)
    f_plt = next(f for f in res.findings if f.code.display == "Platelets")
    assert f_plt.value == 85.0
    assert f_plt.interpretation == "low"
    assert f_plt.trust_tier == TrustTier.T6
    assert f_plt.confirmation.status == "pending"

    # Bilirubin elevated
    f_bili = next(f for f in res.findings if f.code.display == "Bilirubin.total")
    assert f_bili.value == 3.4
    assert f_bili.interpretation == "high"


def test_parse_lab_critical_value():
    report = "PLATELET COUNT: 14,000 /uL (150,000 - 450,000)"
    res = parse_lab_text_report(
        report_text=report,
        document_id="doc-lab-2",
        encounter_id="enc-lab-2",
        is_ocr=True,
    )
    assert len(res.findings) == 1
    assert res.findings[0].interpretation == "critical_low"
    assert len(res.critical_values) == 1
    assert "Platelets" in res.critical_values[0]
