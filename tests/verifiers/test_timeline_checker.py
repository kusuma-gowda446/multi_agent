"""Unit tests for TimelineChecker verifier.

Owner: Hema (Reasoning agents and checks).
"""

from src.common.clock import FixedClock, SequentialIdFactory
from src.common.models import Claim, Concept, Confirmation, Finding, PatientContext, Provenance
from src.common.types import ClaimType, TrustTier, VerdictResult
from src.graph.client import CaseGraphStorage, GraphClient
from src.reasoning.kb import KB
from src.verifiers.timeline_checker import TimelineChecker


def test_timeline_checker_test_safety_window():
    clock = FixedClock("2026-10-15T10:00:00Z")
    id_factory = SequentialIdFactory()
    kb = KB.load("kb")
    checker = TimelineChecker()

    # Patient on illness day 3
    ctx_day3 = PatientContext(
        age=32,
        sex="male",
        region="south_india",
        season="monsoon",
        setting="OPD",
        presenting_complaint="acute_fever",
        illness_day=3,
    )
    storage_day3 = CaseGraphStorage(encounter_id="enc-time-1", context=ctx_day3)
    client_day3 = GraphClient(
        "ingestion",
        "0.1.0",
        "enc-time-1",
        storage_day3,
        clock,
        id_factory,
    )

    claim_day3 = Claim(
        claim_id="c-ns1-day3",
        encounter_id="enc-time-1",
        type=ClaimType.TEST_SAFETY,
        test_code="loc-dengue-ns1",
        proposed_by="checker@rules",
    )
    verdict_day3 = checker.verify(claim_day3, client_day3.view(), kb)
    assert verdict_day3.result == VerdictResult.SUPPORT
    assert verdict_day3.deterministic is True
    assert "valid on illness days 1-5" in verdict_day3.reason

    # Patient on illness day 8 (beyond day 5 window)
    ctx_day8 = PatientContext(
        age=32,
        sex="male",
        region="south_india",
        season="monsoon",
        setting="OPD",
        presenting_complaint="acute_fever",
        illness_day=8,
    )
    storage_day8 = CaseGraphStorage(encounter_id="enc-time-2", context=ctx_day8)
    client_day8 = GraphClient(
        "ingestion",
        "0.1.0",
        "enc-time-2",
        storage_day8,
        clock,
        id_factory,
    )

    claim_day8 = Claim(
        claim_id="c-ns1-day8",
        encounter_id="enc-time-2",
        type=ClaimType.TEST_SAFETY,
        test_code="loc-dengue-ns1",
        proposed_by="checker@rules",
    )
    verdict_day8 = checker.verify(claim_day8, client_day8.view(), kb)
    assert verdict_day8.result == VerdictResult.REFUTE
    assert verdict_day8.deterministic is True
    assert "patient is on day 8" in verdict_day8.reason


def test_timeline_checker_fact_consistency_onset_order():
    clock = FixedClock("2026-10-15T10:00:00Z")
    id_factory = SequentialIdFactory()
    kb = KB.load("kb")
    checker = TimelineChecker()

    ctx = PatientContext(
        age=25,
        sex="female",
        region="south_india",
        season="monsoon",
        setting="OPD",
        presenting_complaint="acute_fever",
        illness_day=3,
    )
    storage = CaseGraphStorage(encounter_id="enc-time-3", context=ctx)
    client = GraphClient(
        "ingestion",
        "0.1.0",
        "enc-time-3",
        storage,
        clock,
        id_factory,
    )

    # Finding with onset 2 days prior to presentation (onset_day = -2)
    client.add_finding(
        Finding(
            id="f-fever-past",
            encounter_id="enc-time-3",
            kind="symptom",
            code=Concept(system="SNOMED-CT", code="386661006", display="Fever"),
            assertion="present",
            trust_tier=TrustTier.T1,
            onset_day=-2,
            provenance=Provenance(
                source_id="s1", source_type="clinical_note", extractor="ex@1", method="rules"
            ),
            confirmation=Confirmation(status="confirmed"),
        )
    )
    # Finding with impossible future onset (onset_day = 2)
    client.add_finding(
        Finding(
            id="f-fever-future",
            encounter_id="enc-time-3",
            kind="symptom",
            code=Concept(system="SNOMED-CT", code="386661006", display="Fever"),
            assertion="present",
            trust_tier=TrustTier.T1,
            onset_day=2,
            provenance=Provenance(
                source_id="s1", source_type="clinical_note", extractor="ex@1", method="rules"
            ),
            confirmation=Confirmation(status="confirmed"),
        )
    )

    claim_valid = Claim(
        claim_id="c-valid-onset",
        encounter_id="enc-time-3",
        type=ClaimType.FACT_CONSISTENCY,
        finding_id="f-fever-past",
        proposed_by="checker@rules",
    )
    verdict_valid = checker.verify(claim_valid, client.view(), kb)
    assert verdict_valid.result == VerdictResult.SUPPORT

    claim_invalid = Claim(
        claim_id="c-invalid-onset",
        encounter_id="enc-time-3",
        type=ClaimType.FACT_CONSISTENCY,
        finding_id="f-fever-future",
        proposed_by="checker@rules",
    )
    verdict_invalid = checker.verify(claim_invalid, client.view(), kb)
    assert verdict_invalid.result == VerdictResult.REFUTE
    assert "cannot be after presentation day" in verdict_invalid.reason
