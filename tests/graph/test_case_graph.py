"""Unit tests for the Case Graph storage, permission checks, and event logs.

Owner: Poojitha (Data path, privacy and security).
Docs: docs/04-case-graph.md section 5 & docs/INTERFACES.md section 3.
"""

import networkx as nx
import pytest

from src.common.clock import FixedClock, SequentialIdFactory
from src.common.errors import PermissionDenied, StaleVersion
from src.common.models import (
    Claim,
    Concept,
    Confirmation,
    Finding,
    Hypothesis,
    PatientContext,
    Provenance,
    Verdict,
)
from src.common.types import Band, ClaimType, TrustTier, VerdictResult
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


def test_event_sourced_networkx_property_graph_rebuild_and_agent_queries(sample_context):
    clock = FixedClock("2026-11-14T10:00:00Z")
    ids = SequentialIdFactory()
    storage = CaseGraphStorage("enc-nx-1", sample_context)

    ingest = GraphClient("ingestion", "0.2.0", "enc-nx-1", storage, clock, ids)
    cp1 = GraphClient("checkpoint_1", "0.2.0", "enc-nx-1", storage, clock, ids)
    proposer = GraphClient("proposer", "0.2.0", "enc-nx-1", storage, clock, ids)
    verifier = GraphClient("verifier", "0.2.0", "enc-nx-1", storage, clock, ids)
    orch = GraphClient("orchestrator", "0.2.0", "enc-nx-1", storage, clock, ids)

    f1 = Finding(
        id="f-01",
        encounter_id="enc-nx-1",
        kind="symptom",
        code=Concept(system="SNOMED-CT", code="426000000", display="Retro-orbital pain"),
        assertion="present",
        trust_tier=TrustTier.T6,
        provenance=Provenance(
            source_id="s1", source_type="clinical_note", extractor="ex", method="rules"
        ),
        confirmation=Confirmation(status="pending"),
    )
    ingest.add_finding(f1)
    cp1.confirm_finding("f-01", by="dr-1")
    proposer.add_hypothesis(
        Hypothesis(
            id="h-dengue", encounter_id="enc-nx-1", name="Dengue", origin=["KB"], must_not_miss=True
        )
    )
    proposer.add_claim(
        Claim(
            claim_id="c-01",
            encounter_id="enc-nx-1",
            type=ClaimType.FINDING_DISEASE_LINK,
            finding_id="f-01",
            hypothesis_id="h-dengue",
            proposed_relation="supports",
            proposed_by="generator@kb",
        )
    )
    verifier.add_verdict(
        Verdict(
            verdict_id="v-01",
            claim_id="c-01",
            result=VerdictResult.SUPPORT,
            kb_entry="lr-0044",
            deterministic=True,
            verifier="kb-link-checker@0.3.0",
            reason="LR+=1.5",
        )
    )
    orch.upsert_edge("supports", "f-01", "h-dengue", {"lr": 1.5})

    # Any agent receives a frozen NetworkX MultiDiGraph + graph query methods
    agent_view = proposer.view()
    assert isinstance(agent_view.graph, nx.MultiDiGraph)
    assert nx.is_frozen(agent_view.graph)
    with pytest.raises(nx.NetworkXError):
        agent_view.graph.add_node("illegal-mutation")

    assert [f.id for f in agent_view.supporting_findings("h-dengue")] == ["f-01"]
    assert agent_view.explained_finding_ids({"h-dengue"}) == {"f-01"}
    summary = agent_view.graph_summary()
    assert summary["nodes_by_type"]["Finding"] == 1
    assert summary["nodes_by_type"]["Hypothesis"] == 1
    assert summary["edges_by_type"]["supports"] == 1

    # True event sourcing: rebuild entire NetworkX property graph purely by replaying events
    rebuilt = CaseGraphStorage.rebuild_from_events("enc-nx-1", sample_context, storage.events)
    assert rebuilt.version == storage.version
    assert set(rebuilt.graph.nodes) == set(storage.graph.nodes)
    assert rebuilt.graph.number_of_edges() == storage.graph.number_of_edges()
    assert list(rebuilt.graph.in_edges("h-dengue", data=True)) == list(
        storage.graph.in_edges("h-dengue", data=True)
    )

    # Rejection + invalidation removes edges cleanly and replays identically
    cp1.reject_finding("f-01", by="dr-1")
    cp1.invalidate_finding_derivations("f-01")
    after_reject_view = proposer.view()
    assert after_reject_view.supporting_findings("h-dengue") == []
    rebuilt_after = CaseGraphStorage.rebuild_from_events("enc-nx-1", sample_context, storage.events)
    assert set(rebuilt_after.graph.nodes) == set(storage.graph.nodes)
    assert rebuilt_after.graph.number_of_edges() == storage.graph.number_of_edges()
