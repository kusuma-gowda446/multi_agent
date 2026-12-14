"""Unit tests for Narrative Contradiction Detector verifier.

Owner: Hema (Reasoning agents and checks).
"""

from src.common.clock import FixedClock, SequentialIdFactory
from src.common.models import (
    Claim,
    Concept,
    Confirmation,
    Finding,
    PatientContext,
    Provenance,
)
from src.common.types import ClaimType, TrustTier, VerdictResult
from src.graph.client import CaseGraphStorage, GraphClient
from src.reasoning.kb import KB
from src.verifiers.contradiction_detector import NarrativeContradictionDetector


def test_contradiction_afebrile_vs_elevated_temperature():
    clock = FixedClock("2026-11-15T10:00:00Z")
    id_factory = SequentialIdFactory()
    ctx = PatientContext(
        age=30,
        sex="male",
        region="south_india",
        season="monsoon",
        setting="OPD",
        presenting_complaint="acute_fever",
        illness_day=3,
    )
    storage = CaseGraphStorage("enc-contra-1", ctx)
    client = GraphClient("ingestion", "0.1.0", "enc-contra-1", storage, clock, id_factory)

    # Finding 1: Note says fever is absent (afebrile)
    f_afebrile = Finding(
        id="f-afebrile",
        encounter_id="enc-contra-1",
        kind="symptom",
        code=Concept(system="SNOMED-CT", code="386661006", display="Fever"),
        assertion="absent",
        trust_tier=TrustTier.T1,
        provenance=Provenance(
            source_id="note-1", source_type="clinical_note", extractor="ex@1", method="rules"
        ),
        confirmation=Confirmation(status="confirmed"),
    )
    client.add_finding(f_afebrile)

    # Finding 2: Objective vitals record temperature 39.2 C
    f_temp = Finding(
        id="f-temp",
        encounter_id="enc-contra-1",
        kind="vital",
        code=Concept(system="LOINC", code="8310-5", display="Body temperature"),
        assertion="present",
        value=39.2,
        unit="Cel",
        trust_tier=TrustTier.T1,
        provenance=Provenance(
            source_id="vitals-1",
            source_type="vitals_form",
            extractor="ex@1",
            method="field_mapping",
        ),
        confirmation=Confirmation(status="confirmed"),
    )
    client.add_finding(f_temp)

    kb = KB.load("kb/")
    detector = NarrativeContradictionDetector()

    claim = Claim(
        claim_id="c-check-afebrile",
        encounter_id="enc-contra-1",
        type=ClaimType.FACT_CONSISTENCY,
        finding_id="f-afebrile",
        proposed_by="checker@rules",
    )
    verdict = detector.verify(claim, client.view(), kb)
    # Must detect contradiction and REFUTE
    assert verdict.result == VerdictResult.REFUTE
    assert "Clinical contradiction detected" in verdict.reason
    assert "39.2" in verdict.reason


def test_consistent_narrative():
    clock = FixedClock("2026-11-15T10:00:00Z")
    id_factory = SequentialIdFactory()
    ctx = PatientContext(
        age=30,
        sex="male",
        region="south_india",
        season="monsoon",
        setting="OPD",
        presenting_complaint="acute_fever",
        illness_day=3,
    )
    storage = CaseGraphStorage("enc-contra-2", ctx)
    client = GraphClient("ingestion", "0.1.0", "enc-contra-2", storage, clock, id_factory)

    f_fever = Finding(
        id="f-fever-yes",
        encounter_id="enc-contra-2",
        kind="symptom",
        code=Concept(system="SNOMED-CT", code="386661006", display="Fever"),
        assertion="present",
        trust_tier=TrustTier.T1,
        provenance=Provenance(
            source_id="note-1", source_type="clinical_note", extractor="ex@1", method="rules"
        ),
        confirmation=Confirmation(status="confirmed"),
    )
    client.add_finding(f_fever)

    kb = KB.load("kb/")
    detector = NarrativeContradictionDetector()

    claim = Claim(
        claim_id="c-check-consistent",
        encounter_id="enc-contra-2",
        type=ClaimType.FACT_CONSISTENCY,
        finding_id="f-fever-yes",
        proposed_by="checker@rules",
    )
    verdict = detector.verify(claim, client.view(), kb)
    assert verdict.result == VerdictResult.SUPPORT


def test_narrative_contradiction_detector_llm_catches_semantic_conflict(tmp_path):
    from src.common.llm import LLMClient

    clock = FixedClock("2026-10-15T10:00:00Z")
    id_factory = SequentialIdFactory()
    ctx = PatientContext(
        age=30,
        sex="male",
        region="south_india",
        season="monsoon",
        setting="OPD",
        presenting_complaint="acute_fever",
        illness_day=3,
    )
    storage = CaseGraphStorage("enc-contra-llm", ctx)
    client = GraphClient("ingestion", "0.1.0", "enc-contra-llm", storage, clock, id_factory)

    f_note = Finding(
        id="f-note-plt",
        encounter_id="enc-contra-llm",
        kind="history",
        code=Concept(system="LOCAL", code="normal-cbc", display="Normal blood counts"),
        assertion="present",
        trust_tier=TrustTier.T1,
        provenance=Provenance(
            source_id="note-1",
            source_type="clinical_note",
            quote="normal blood counts",
            extractor="ex@1",
            method="llm",
        ),
        confirmation=Confirmation(status="confirmed"),
    )
    f_lab = Finding(
        id="f-lab-plt",
        encounter_id="enc-contra-llm",
        kind="lab",
        code=Concept(system="LOINC", code="777-3", display="Platelets"),
        value=42.0,
        unit="10*3/uL",
        interpretation="low",
        assertion="present",
        trust_tier=TrustTier.T2,
        provenance=Provenance(
            source_id="lab-1", source_type="lab_lis", extractor="lis", method="field_mapping"
        ),
        confirmation=Confirmation(status="confirmed"),
    )
    client.add_finding(f_note)
    client.add_finding(f_lab)

    llm = LLMClient(
        prompts_dir=tmp_path / "prompts",
        records_dir=tmp_path / "records",
        outbound_log_path=tmp_path / "outbound.jsonl",
        clock=clock,
    )
    inputs = {
        "target_finding": {
            "id": f_note.id,
            "display": f_note.code.display,
            "assertion": f_note.assertion,
            "value": f_note.value,
            "unit": f_note.unit,
            "interpretation": f_note.interpretation,
            "quote": f_note.provenance.quote,
        },
        "other_findings": [
            {
                "id": f_lab.id,
                "display": f_lab.code.display,
                "assertion": f_lab.assertion,
                "value": f_lab.value,
                "unit": f_lab.unit,
                "interpretation": f_lab.interpretation,
                "quote": f_lab.provenance.quote,
            }
        ],
    }
    llm.register_canned_response(
        "judge",
        "contradiction-check",
        "v1",
        inputs,
        {
            "contradicts": True,
            "conflicting_finding_id": "f-lab-plt",
            "reason": "Note claims normal blood counts, but Platelets are low at 42.0 10*3/uL.",
        },
    )

    kb = KB.load("kb/")
    detector = NarrativeContradictionDetector(llm=llm)
    claim = Claim(
        claim_id="c-check-llm",
        encounter_id="enc-contra-llm",
        type=ClaimType.FACT_CONSISTENCY,
        finding_id="f-note-plt",
        proposed_by="generator@consistency-check",
    )
    verdict = detector.verify(claim, client.view(), kb)
    assert verdict.result == VerdictResult.REFUTE
    assert not verdict.deterministic
    assert "Platelets" in verdict.reason
