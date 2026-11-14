"""Unit tests for the verifier interface stub and dummy verifier.

Owner: Hema (Reasoning agents and checks).
Docs: docs/team/hema.md Phase 0 task 3.
"""

from src.common.models import Claim
from src.common.types import ClaimType, VerdictResult
from src.verifiers.dummy import DummyVerifier


def test_dummy_verifier_supported_claim():
    verifier = DummyVerifier()
    claim = Claim(
        claim_id="c-001",
        encounter_id="enc-01",
        type=ClaimType.FINDING_DISEASE_LINK,
        finding_id="f-01",
        hypothesis_id="h-dengue",
        proposed_relation="supports",
        proposed_by="proposer@stub:v1",
        round=1,
    )

    verdict = verifier.verify(claim, view=None, kb=None)
    assert verdict.result == VerdictResult.SUPPORT
    assert verdict.rule_id == "dummy-rule-01"
    assert verdict.deterministic is True
    assert verdict.claim_id == "c-001"


def test_dummy_verifier_not_applicable():
    verifier = DummyVerifier()
    # Verifier only handles FINDING_DISEASE_LINK, not LAB_INTERPRETATION
    claim = Claim(
        claim_id="c-002",
        encounter_id="enc-01",
        type=ClaimType.LAB_INTERPRETATION,
        finding_id="f-07",
        proposed_by="proposer@stub:v1",
        round=1,
    )

    verdict = verifier.verify(claim, view=None, kb=None)
    assert verdict.result == VerdictResult.NOT_APPLICABLE
