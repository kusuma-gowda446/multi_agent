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
    body = res.json()
    assert body["status"] == "ok"
    assert "pubmed" in body
    assert body["pubmed"]["cached_articles"] > 0


def test_ui_served():
    res = client.get("/ui")
    assert res.status_code == 200
    assert "Must-not-miss" in res.text
    assert "Checkpoint 1" in res.text
    assert "/api/encounters" in res.text  # the screen is wired to the live API
    assert "/api/pubmed/search" in res.text
    assert "PubMed citations" in res.text


def test_pubmed_search_endpoint():
    res = client.get(
        "/api/pubmed/search", params={"disease": "Dengue", "finding": "thrombocytopenia"}
    )
    assert res.status_code == 200
    data = res.json()
    assert len(data["articles"]) > 0
    first = data["articles"][0]
    assert first["pmid"]
    assert first["url"].startswith("https://pubmed.ncbi.nlm.nih.gov/")
    assert first["quote"]
    assert first["grounded"] is True


def test_encounter_screen_exposes_truth_grounded_pubmed_citations():
    create_res = client.post(
        "/api/encounters",
        json={
            "context": {
                "age": 32,
                "sex": "male",
                "region": "south_india",
                "season": "monsoon",
                "setting": "OPD",
                "presenting_complaint": "acute_fever",
                "illness_day": 4,
            },
            "clinical_note": "High fever for 4 days with retro-orbital pain.",
            "lab_text": "Platelets: 85 10*3/uL\nWBC: 3.2 10*3/uL",
            "vitals": {},
            "synthetic_data_confirmed": True,
        },
    )
    assert create_res.status_code == 200
    enc_id = create_res.json()["encounter_id"]

    cp1 = client.get(f"/api/encounters/{enc_id}/checkpoint1").json()
    client.post(
        f"/api/encounters/{enc_id}/checkpoint1/submit",
        json={
            "encounter_id": enc_id,
            "decisions": [
                {"finding_id": item["finding_id"], "action": "confirm"}
                for item in cp1["items_to_confirm"]
            ],
        },
    )

    screen = client.get(f"/api/encounters/{enc_id}/screen").json()
    dengue = next(h for h in screen["differential"] if h["name"] == "Dengue")
    assert len(dengue["lr_trail"]) > 0
    first_lr = dengue["lr_trail"][0]
    assert first_lr["grounded"] is True
    assert first_lr["pmid"]
    assert first_lr["pubmed_url"].startswith("https://pubmed.ncbi.nlm.nih.gov/")
    assert first_lr["quote"]

    assert len(screen["citations"]) > 0
    assert any(c["grounded"] and c["pmid"] for c in screen["citations"])

    # Independent PubMed disease evidence + patient report overlay on differential and dedicated endpoint
    indep = dengue["independent_evidence"]
    assert indep["disease_name"] == "Dengue"
    assert len(indep["sources"]) > 0
    feat_map = {f["name"]: f for f in indep["features"]}
    assert feat_map["Retro-orbital pain"]["patient_status"] == "mentioned_in_report"
    assert feat_map["Thrombocytopenia"]["patient_status"] == "mentioned_in_report"
    assert feat_map["Arthralgia"]["patient_status"] == "not_mentioned"

    de_res = client.get(f"/api/encounters/{enc_id}/disease-evidence", params={"disease": "Dengue"})
    assert de_res.status_code == 200
    assert de_res.json()["mentioned_count"] >= 2
    assert de_res.json()["not_mentioned_count"] >= 1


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
