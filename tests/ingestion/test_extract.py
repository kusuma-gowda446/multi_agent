"""Unit tests for clinical fact extraction pipeline.

Owner: Poojitha (Data path, privacy and security).
"""

from src.common.clock import FixedClock, SequentialIdFactory
from src.common.llm import LLMClient
from src.common.types import TrustTier
from src.ingestion.extract import extract_findings_from_text


def test_extract_findings_rule_based():
    id_factory = SequentialIdFactory()

    text = "Patient has high fever for 4 days with severe headache. No neck stiffness noted. Denies cough."
    res = extract_findings_from_text(
        document_text=text,
        document_id="doc-1",
        encounter_id="enc-1",
        source_type="clinical_note",
        llm=None,
        id_factory=id_factory,
    )

    assert len(res.findings) >= 3
    # Fever present with timeline
    f_fever = next(f for f in res.findings if f.code.display == "Fever")
    assert f_fever.assertion == "present"
    assert f_fever.onset_day == -4
    assert f_fever.duration_days == 4.0
    assert f_fever.trust_tier == TrustTier.T6  # Starts at T6 until confirmed
    assert f_fever.confirmation.status == "pending"

    # Pertinent negatives
    f_neck = next(f for f in res.findings if f.code.display == "Neck stiffness")
    assert f_neck.assertion == "absent"

    f_cough = next(f for f in res.findings if f.code.display == "Cough")
    assert f_cough.assertion == "absent"


def test_extract_with_llm_and_span_grounding(tmp_path):
    clock = FixedClock("2026-11-15T10:00:00Z")
    id_factory = SequentialIdFactory()
    llm = LLMClient(
        prompts_dir=tmp_path / "prompts",
        records_dir=tmp_path / "records",
        outbound_log_path=tmp_path / "outbound.jsonl",
        clock=clock,
    )

    doc_text = "Fever and prominent skin rash on the abdomen. No jaundice observed."
    inputs = {
        "document_text": doc_text,
        "document_type": "clinical_note",
    }

    # 1 grounded item + 1 hallucinated quote item
    canned_extraction = {
        "extracted_items": [
            {
                "name": "Skin rash",
                "quote": "prominent skin rash",
                "kind": "sign",
                "assertion": "present",
                "confidence": 0.95,
            },
            {
                "name": "Eschar",
                "quote": "black necrotic crust in groin",  # Hallucinated: does not exist in doc_text
                "kind": "sign",
                "assertion": "present",
                "confidence": 0.90,
            },
        ]
    }
    llm.register_canned_response("proposer", "extraction", "v1", inputs, canned_extraction)

    res = extract_findings_from_text(
        document_text=doc_text,
        document_id="doc-2",
        encounter_id="enc-2",
        source_type="clinical_note",
        llm=llm,
        id_factory=id_factory,
    )

    # The grounded item must be retained
    assert len(res.findings) == 1
    assert res.findings[0].code.display == "Skin rash"
    assert res.findings[0].provenance.char_start is not None

    # The ungrounded item must be rejected
    assert len(res.rejected_facts) == 1
    assert "Span check failed" in res.rejected_facts[0]["reason"]
