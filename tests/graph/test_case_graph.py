"""Unit tests for the Case Graph storage, permission checks, and event logs.

Owner: Poojitha (Data path, privacy and security).
Docs: docs/04-case-graph.md section 5 & docs/INTERFACES.md section 3.
"""

import pytest

from src.common.clock import FixedClock, SequentialIdFactory
from src.common.errors import PermissionDenied, StaleVersion
from src.common.models import (
    Concept,
    Confirmation,
    Finding,
    Hypothesis,
    PatientContext,
    Provenance,
    Verdict,
)
from src.common.types import Band, TrustTier, VerdictResult
from src.graph.client import CaseGraphStorage, GraphClient


@pytest.fixture
def sample_context():
    return PatientContext(
        age=32,
        sex="male",
        region="south_india",
        season="monsoon",
        setting="OPD",
        presenting_complaint="acute_fever",
        illness_day=4,
    )


@pytest.fixture
def storage(sample_context):
    return CaseGraphStorage(encounter_id="enc-01", context=sample_context)


def test_ingestion_adds_finding_and_emits_event(storage):
    clock = FixedClock("2026-11-14T10:00:00Z")
    id_factory = SequentialIdFactory()
    client = GraphClient("ingestion", "0.1.0", "enc-01", storage, clock, id_factory)

    finding = Finding(
        id="f-01",
        encounter_id="enc-01",
        kind="symptom",
        code=Concept(system="SNOMED-CT", code="426000000", display="Retro-orbital pain"),
        assertion="present",
        trust_tier=TrustTier.T6,
        provenance=Provenance(
            source_id="s1", source_type="transcript", extractor="ex@1", method="llm"
        ),
        confirmation=Confirmation(status="pending"),
    )

    client.add_finding(finding)
    view = client.view()
    assert len(view.findings) == 1
    assert view.version == 1

    events = client.events()
    assert len(events) == 1
    assert events[0].type == "FINDING_ADDED"
    assert events[0].actor == "ingestion@0.1.0"


def test_permission_denied_for_unauthorized_write(storage):
    """Enforce write-permission table: Ingestion cannot write scores or hypotheses."""
    clock = FixedClock()
    id_factory = SequentialIdFactory()
    ingestion_client = GraphClient("ingestion", "0.1.0", "enc-01", storage, clock, id_factory)

    with pytest.raises(PermissionDenied):
        ingestion_client.update_scores(
            hypothesis_id="h-01",
            prior=0.2,
            p_raw=0.6,
            p_calibrated=0.55,
            band=Band.HIGH,
            lr_trail=[],
            because=[],
        )

    # Proposer cannot write verdicts
    proposer_client = GraphClient("proposer", "0.1.0", "enc-01", storage, clock, id_factory)
    verdict = Verdict(
        verdict_id="v-01",
        claim_id="c-01",
        result=VerdictResult.SUPPORT,
        deterministic=True,
        verifier="test@1",
        reason="test",
    )
    with pytest.raises(PermissionDenied):
        proposer_client.add_verdict(verdict)


def test_checkpoint1_confirm_upgrades_tier(storage):
    clock = FixedClock("2026-11-14T10:05:00Z")
    id_factory = SequentialIdFactory()
    ingestion = GraphClient("ingestion", "0.1.0", "enc-01", storage, clock, id_factory)
    clinician = GraphClient("checkpoint_1", "0.1.0", "enc-01", storage, clock, id_factory)

    f_unconfirmed = Finding(
        id="f-02",
        encounter_id="enc-01",
        kind="symptom",
        code=Concept(system="SNOMED-CT", code="426000000", display="Retro-orbital pain"),
        assertion="present",
        trust_tier=TrustTier.T6,
        provenance=Provenance(
            source_id="s1", source_type="transcript", extractor="ex@1", method="llm"
        ),
        confirmation=Confirmation(status="pending"),
    )
    ingestion.add_finding(f_unconfirmed)

    # Initially view has no confirmed findings
    assert len(ingestion.view().confirmed_findings()) == 0

    # Clinician confirms it
    confirmed = clinician.confirm_finding("f-02", by="dr-sharma")
    assert confirmed.trust_tier == TrustTier.T1
    assert confirmed.confirmation.status == "confirmed"
    assert confirmed.confirmation.by == "dr-sharma"

    # Now it is confirmed and eligible for scoring
    assert len(clinician.view().confirmed_findings()) == 1


def test_stale_version_rejection(storage):
    clock = FixedClock()
    id_factory = SequentialIdFactory()
    scorer = GraphClient("scorer", "0.1.0", "enc-01", storage, clock, id_factory)
    proposer = GraphClient("proposer", "0.1.0", "enc-01", storage, clock, id_factory)

    proposer.add_hypothesis(
        Hypothesis(
            id="h-01", encounter_id="enc-01", name="Dengue", origin=["KB"], must_not_miss=True
        )
    )

    # Expected version 0, but current version is 1
    with pytest.raises(StaleVersion):
        scorer.update_scores(
            hypothesis_id="h-01",
            prior=0.2,
            p_raw=0.6,
            p_calibrated=0.55,
            band=Band.HIGH,
            lr_trail=[],
            because=[],
            expected_version=0,
        )
