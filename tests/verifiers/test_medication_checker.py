"""Unit tests for Medication and ADR Checker verifier.

Owner: Deepa (Knowledge and numbers) & Hema (Verifier Catalogue).
"""

from src.common.clock import FixedClock, SequentialIdFactory
from src.common.models import Claim, PatientContext
from src.common.types import ClaimType, VerdictResult
from src.graph.client import CaseGraphStorage, GraphClient
from src.reasoning.kb import KB
from src.verifiers.medication_checker import MedicationChecker


def test_medication_checker_causes_fever():
    clock = FixedClock("2026-11-15T10:00:00Z")
    id_factory = SequentialIdFactory()
    ctx = PatientContext(
        age=34,
        sex="male",
        region="south_india",
        season="monsoon",
        setting="OPD",
        presenting_complaint="acute_fever",
        illness_day=5,
    )
    storage = CaseGraphStorage("enc-med-1", ctx)
    client = GraphClient("orchestrator", "0.1.0", "enc-med-1", storage, clock, id_factory)

    kb = KB.load("kb/")
    checker = MedicationChecker("kb/drugs.yaml")

    # Phenytoin (Eptoin) is a recognized cause of drug fever / DRESS syndrome
    claim = Claim(
        claim_id="c-phenytoin-fever",
        encounter_id="enc-med-1",
        type=ClaimType.DRUG_CAUSE,
        test_code="Phenytoin",
        proposed_by="checker@rules",
    )
    verdict = checker.verify(claim, client.view(), kb)
    assert verdict.result == VerdictResult.SUPPORT
    assert "DRESS syndrome" in verdict.reason

    # Brand name Eptoin
    claim_brand = Claim(
        claim_id="c-eptoin-fever",
        encounter_id="enc-med-1",
        type=ClaimType.DRUG_CAUSE,
        test_code="Eptoin",
        proposed_by="checker@rules",
    )
    verdict_brand = checker.verify(claim_brand, client.view(), kb)
    assert verdict_brand.result == VerdictResult.SUPPORT


def test_medication_checker_does_not_cause_fever():
    clock = FixedClock("2026-11-15T10:00:00Z")
    id_factory = SequentialIdFactory()
    ctx = PatientContext(
        age=34,
        sex="male",
        region="south_india",
        season="monsoon",
        setting="OPD",
        presenting_complaint="acute_fever",
        illness_day=5,
    )
    storage = CaseGraphStorage("enc-med-2", ctx)
    client = GraphClient("orchestrator", "0.1.0", "enc-med-2", storage, clock, id_factory)

    kb = KB.load("kb/")
    checker = MedicationChecker("kb/drugs.yaml")

    claim = Claim(
        claim_id="c-paracetamol-fever",
        encounter_id="enc-med-2",
        type=ClaimType.DRUG_CAUSE,
        test_code="Paracetamol",
        proposed_by="checker@rules",
    )
    verdict = checker.verify(claim, client.view(), kb)
    assert verdict.result == VerdictResult.REFUTE
    assert "not a documented cause of drug-induced fever" in verdict.reason
