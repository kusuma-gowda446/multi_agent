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
