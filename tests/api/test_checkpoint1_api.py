"""Unit tests for Checkpoint 1 confirmation screen API.

Owner: Kusuma (Control, screen and measurement).
"""

from fastapi.testclient import TestClient

from src.api.main import _RUNS, _STORAGES, app
from src.common.clock import FixedClock, SequentialIdFactory
from src.common.models import (
    Concept,
    Confirmation,
    Finding,
    PatientContext,
    Provenance,
)
from src.common.types import State, TrustTier
from src.graph.client import CaseGraphStorage, GraphClient
from src.orchestrator.engine import Run


def test_checkpoint1_api_flow():
    client_api = TestClient(app)
    enc_id = "enc-test-cp1"

    clock = FixedClock("2026-11-15T10:00:00Z")
    id_factory = SequentialIdFactory()
    ctx = PatientContext(
        age=30,
        sex="male",
        region="south_india",
        season="monsoon",
        setting="OPD",
        presenting_complaint="acute_fever",
        illness_day=4,
    )
    storage = CaseGraphStorage(enc_id, ctx)
    client_graph = GraphClient("ingestion", "0.1.0", enc_id, storage, clock, id_factory)

    # Add 2 pending findings (T6)
    f1 = Finding(
        id="f-01",
        encounter_id=enc_id,
        kind="symptom",
        code=Concept(system="SNOMED-CT", code="386661006", display="Fever"),
        assertion="present",
        trust_tier=TrustTier.T6,
        confidence=0.92,
        provenance=Provenance(
            source_id="note-1",
            source_type="clinical_note",
            extractor="ex@1",
            method="rules",
            quote="high fever",
        ),
        confirmation=Confirmation(status="pending"),
    )
    f2 = Finding(
        id="f-02",
        encounter_id=enc_id,
        kind="lab",
        code=Concept(system="LOINC", code="777-3", display="Platelets"),
        assertion="present",
        value=15.0,  # Critical low
        unit="10*3/uL",
        interpretation="critical_low",
        trust_tier=TrustTier.T6,
        confidence=0.98,
        provenance=Provenance(
            source_id="lab-1",
            source_type="lab_pdf",
            extractor="ex@1",
            method="field_mapping",
            quote="Platelets 15,000",
        ),
        confirmation=Confirmation(status="pending"),
    )
    client_graph.add_finding(f1)
    client_graph.add_finding(f2)

    run = Run(run_id=f"run-{enc_id}", encounter_id=enc_id, state=State.CONFIRM)
    _STORAGES[enc_id] = storage
    _RUNS[enc_id] = run

    # 1. GET Checkpoint 1 screen
    resp_get = client_api.get(f"/api/encounters/{enc_id}/checkpoint1")
    assert resp_get.status_code == 200
    data_get = resp_get.json()
    assert data_get["encounter_id"] == enc_id
    assert len(data_get["items_to_confirm"]) == 2
    assert data_get["has_critical_values"] is True
    assert any("Platelets" in crit for crit in data_get["critical_summary"])

    # 2. POST submit decisions: confirm f1, edit f2
    submit_payload = {
        "encounter_id": enc_id,
        "decisions": [
            {
                "finding_id": "f-01",
                "action": "confirm",
                "clinician_id": "clinician-demo",
            },
            {
                "finding_id": "f-02",
                "action": "edit",
                "edited_value": 18.0,
                "clinician_id": "clinician-demo",
            },
        ],
    }
    resp_post = client_api.post(f"/api/encounters/{enc_id}/checkpoint1/submit", json=submit_payload)
    assert resp_post.status_code == 200
    assert resp_post.json()["status"] == "checkpoint_1_cleared"
    assert resp_post.json()["confirmed_count"] == 2

    # Verify findings are upgraded from T6 to T1/T4
    assert storage.findings["f-01"].trust_tier == TrustTier.T1
    assert storage.findings["f-01"].confirmation.status == "confirmed"
    assert storage.findings["f-02"].trust_tier == TrustTier.T4  # lab_pdf upgrades to T4
    assert storage.findings["f-02"].confirmation.status == "edited"
    assert storage.findings["f-02"].value == 18.0

    # Verify run pause cleared
    # The analysis continued after checkpoint 1 and paused at checkpoint 2
    assert run.paused_reason in ("checkpoint_1_cleared", "checkpoint_2")
