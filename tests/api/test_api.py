"""Unit tests for the FastAPI Clinician Screen backend API.

Owner: Kusuma (Control, screen and measurement).
Docs: docs/team/kusuma.md Phase 1 task 2.
"""

from fastapi.testclient import TestClient

from src.api.main import _RUNS, _STORAGES, app
from src.common.models import (
    Concept,
    Confirmation,
    Finding,
    Hypothesis,
    PatientContext,
    Provenance,
)
from src.common.types import Band, State, TrustTier
from src.graph.client import CaseGraphStorage
from src.orchestrator.engine import Run

client = TestClient(app)


def test_health_check():
    res = client.get("/api/health")
    assert res.status_code == 200
    assert res.json()["status"] == "ok"


def test_ui_served():
    res = client.get("/ui")
    assert res.status_code == 200
    assert "Must-not-miss" in res.text
    assert "Checkpoint 1" in res.text
    assert "/api/encounters" in res.text  # the screen is wired to the live API


def test_clinician_screen_endpoint():
    encounter_id = "enc-test-api"
    ctx = PatientContext(
        age=32,
        sex="male",
        region="south_india",
        season="monsoon",
        setting="OPD",
        presenting_complaint="acute_fever",
        illness_day=4,
    )
    storage = CaseGraphStorage(encounter_id, ctx)

    # Add finding
    f = Finding(
        id="f-01",
        encounter_id=encounter_id,
        kind="symptom",
        code=Concept(system="SNOMED-CT", code="426000000", display="Retro-orbital pain"),
        assertion="present",
        trust_tier=TrustTier.T1,
        provenance=Provenance(
            source_id="s1", source_type="transcript", extractor="ex@1", method="rules"
        ),
        confirmation=Confirmation(status="confirmed"),
    )
    storage.findings[f.id] = f

    # Add scored hypothesis
    h = Hypothesis(
        id="h-dengue",
        encounter_id=encounter_id,
        name="Dengue",
        origin=["KB"],
        must_not_miss=True,
        prior=0.20,
        p_raw=0.60,
        p_calibrated=0.55,
        band=Band.HIGH,
    )
    storage.hypotheses[h.id] = h

    run = Run(
        run_id="run-api-01",
        encounter_id=encounter_id,
        state=State.WAIT_FOR_CLINICIAN,
        paused_reason="checkpoint_2",
    )

    _STORAGES[encounter_id] = storage
    _RUNS[encounter_id] = run

    res = client.get(f"/api/encounters/{encounter_id}/screen")
    assert res.status_code == 200
    data = res.json()
    assert data["encounter_id"] == encounter_id
    assert len(data["must_not_miss"]) > 0
    assert len(data["differential"]) == 1
    assert data["differential"][0]["name"] == "Dengue"
    assert data["differential"][0]["band"] == "HIGH"
