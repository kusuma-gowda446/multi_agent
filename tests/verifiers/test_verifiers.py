"""Unit tests for the three Phase 1 deterministic verifiers.

Owner: Hema (Reasoning agents and checks).
Docs: docs/08-verification.md & docs/team/hema.md Phase 1.
"""

from pathlib import Path

import pytest

from src.common.clock import FixedClock, SequentialIdFactory
from src.common.models import (
    Claim,
    Concept,
    Confirmation,
    Finding,
    PatientContext,
    Provenance,
    ReferenceRange,
)
from src.common.types import ClaimType, TrustTier, VerdictResult
from src.graph.client import CaseGraphStorage, GraphClient
from src.reasoning.kb import KB
from src.verifiers.kb_link_checker import KBLinkChecker
from src.verifiers.lab_interpreter import LabInterpreter
from src.verifiers.mnm_checker import MNMChecker

KB_PATH = Path(__file__).resolve().parents[2] / "kb"


@pytest.fixture
def kb():
    return KB.load(str(KB_PATH))


@pytest.fixture
def sample_graph():
    ctx = PatientContext(
        age=32,
        sex="male",
        region="south_india",
        season="monsoon",
        setting="OPD",
        presenting_complaint="acute_fever",
        illness_day=4,
    )
    storage = CaseGraphStorage("enc-01", ctx)
    clock = FixedClock()
    id_factory = SequentialIdFactory()
    client = GraphClient("ingestion", "0.1.0", "enc-01", storage, clock, id_factory)

    # Add findings
    f_platelets = Finding(
        id="f-07",
        encounter_id="enc-01",
        kind="lab",
        code=Concept(system="LOINC", code="777-3", display="Platelets"),
        value=85.0,
        unit="10*3/uL",
        reference_range=ReferenceRange(low=150.0, high=410.0, source="local-lab"),
        interpretation="low",
        assertion="present",
        trust_tier=TrustTier.T4,
        provenance=Provenance(
            source_id="s1", source_type="lab_pdf", extractor="ex@1", method="ocr"
        ),
        confirmation=Confirmation(status="confirmed"),
    )
    f_retro = Finding(
        id="f-02",
        encounter_id="enc-01",
        kind="symptom",
        code=Concept(system="SNOMED-CT", code="426000000", display="Retro-orbital pain"),
        assertion="present",
        trust_tier=TrustTier.T1,
        provenance=Provenance(
            source_id="s1", source_type="transcript", extractor="ex@1", method="rules"
        ),
        confirmation=Confirmation(status="confirmed"),
    )
    f_jaundice = Finding(
        id="f-10",
        encounter_id="enc-01",
        kind="sign",
        code=Concept(system="SNOMED-CT", code="18165001", display="Jaundice"),
        assertion="absent",
        trust_tier=TrustTier.T1,
        provenance=Provenance(
            source_id="s1", source_type="exam_form", extractor="ex@1", method="rules"
        ),
        confirmation=Confirmation(status="confirmed"),
    )
    client.add_finding(f_platelets)
    client.add_finding(f_retro)
    client.add_finding(f_jaundice)
    return client.view()


def test_kb_link_checker(kb, sample_graph):
    checker = KBLinkChecker()

    # Claim: Retro-orbital pain supports Dengue
    claim_support = Claim(
        claim_id="c-01",
        encounter_id="enc-01",
        type=ClaimType.FINDING_DISEASE_LINK,
        finding_id="f-02",
        hypothesis_id="h-dengue",
        proposed_relation="supports",
        proposed_by="proposer@llm",
        round=1,
    )
    v1 = checker.verify(claim_support, sample_graph, kb)
    assert v1.result == VerdictResult.SUPPORT
    assert v1.kb_entry == "lr-0044"
    assert v1.deterministic is True

    # Claim: Jaundice absent (refutes leptospirosis)
    claim_refute = Claim(
        claim_id="c-02",
        encounter_id="enc-01",
        type=ClaimType.FINDING_DISEASE_LINK,
        finding_id="f-10",
        hypothesis_id="h-leptospirosis",
        proposed_relation="refutes",
        proposed_by="proposer@llm",
        round=1,
    )
    v2 = checker.verify(claim_refute, sample_graph, kb)
    # Absent finding with LR- = 0.8 is evidence AGAINST the hypothesis (08 section 1)
    assert v2.result == VerdictResult.REFUTE
    assert v2.kb_entry == "lr-0053"

    # Claim: Unreviewed finding
    claim_unknown = Claim(
        claim_id="c-03",
        encounter_id="enc-01",
        type=ClaimType.FINDING_DISEASE_LINK,
        finding_id="f-999",
        hypothesis_id="h-dengue",
        proposed_relation="supports",
        proposed_by="proposer@llm",
        round=1,
    )
    v3 = checker.verify(claim_unknown, sample_graph, kb)
    assert v3.result == VerdictResult.UNVERIFIABLE


def test_lab_interpreter(kb, sample_graph):
    interpreter = LabInterpreter()
    claim = Claim(
        claim_id="c-lab-01",
        encounter_id="enc-01",
        type=ClaimType.LAB_INTERPRETATION,
        finding_id="f-07",
        proposed_relation="supports",
        proposed_by="proposer@ocr",
        round=1,
    )
    v = interpreter.verify(claim, sample_graph, kb)
    assert v.result == VerdictResult.SUPPORT
    assert v.rule_id == "lab-reference-range-eval"


def test_mnm_checker_no_red_flags(kb, sample_graph):
    mnm_checker = MNMChecker()
    claim = Claim(
        claim_id="c-mnm-01",
        encounter_id="enc-01",
        type=ClaimType.MNM_STATUS,
        hypothesis_id="h-severe-dengue",
        proposed_relation="supports",
        proposed_by="proposer@llm",
        round=1,
    )
    v = mnm_checker.verify(claim, sample_graph, kb)
    # No red flags present in sample graph, so supports is refuted
    assert v.result == VerdictResult.REFUTE
    assert v.rule_id == "mnm-no-red-flags-present"
