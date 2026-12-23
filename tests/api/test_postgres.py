"""Integration tests for PostgreSQL 17 persistence (runs when PG is reachable)."""

import pytest
from fastapi.testclient import TestClient

from src.api.main import app, get_pg

client = TestClient(app)


@pytest.mark.skipif(
    not get_pg().ping().get("connected"),
    reason="PostgreSQL server not running in this environment",
)
def test_postgres_status_seeded_and_persistence():
    status = client.get("/api/db/status")
    assert status.status_code == 200
    st = status.json()
    assert st["connected"] is True
    assert st["tables"]["ddx_conditions"] == 49
    assert st["tables"]["ddx_evidences"] == 223
    assert st["tables"]["ddx_patients"] == 15
    assert st["tables"]["ddx_citations"] >= 49

    # Running an analysis as patient must persist BOTH analysis_runs AND patient_records
    analyze = client.post(
        "/api/ddx/analyze",
        json={
            "display_label": "Demo Check-In",
            "age": 29,
            "sex": "female",
            "vitals": {"temperature_c": 38.6},
            "free_text": "cough and fever",
            "evidence_answers": {"E_91": "present", "E_201": "present"},
            "actor": "patient",
        },
    )
    assert analyze.status_code == 200
    body = analyze.json()
    run_id = body["run_id"]
    saved_pid = body["saved_patient_id"]
    assert run_id and run_id.startswith("run-")
    assert saved_pid and saved_pid.startswith("PAT-")

    runs = client.get("/api/db/runs", params={"limit": 10}).json()
    assert any(r["run_id"] == run_id and r["actor"] == "patient" for r in runs)

    # Saved patient record must be listed & retrievable with full submitted details
    saved_list = client.get("/api/db/patients").json()
    assert any(p["patient_id"] == saved_pid for p in saved_list)
    rec = client.get(f"/api/db/patients/{saved_pid}").json()
    assert rec["display_label"] == "Demo Check-In"
    assert rec["age"] == 29
    assert rec["sex"] == "female"
    assert rec["temperature_c"] == 38.6
    assert rec["evidence_answers_json"]["E_91"] == "present"

    # Generating an HTML report must persist a row in saved_reports and be retrievable
    rpt = client.post(
        "/api/ddx/report/html",
        json={
            "patient_id": "PT000011",
            "audience": "combined",
            "clinician_name": "Dr. PG Test",
        },
    )
    assert rpt.status_code == 200
    report_id = rpt.headers.get("X-Report-Id")
    assert report_id and report_id.startswith("rpt-")

    fetched = client.get(f"/api/db/reports/{report_id}")
    assert fetched.status_code == 200
    assert "DDX-Prototype Differential Diagnosis Report" in fetched.text

    # Clean up synthetic test rows so the live DB stays tidy
    with get_pg()._connect() as conn:
        conn.execute("DELETE FROM saved_reports WHERE report_id = %s", (report_id,))
        conn.execute("DELETE FROM analysis_runs WHERE run_id = %s", (run_id,))
        conn.execute("DELETE FROM patient_records WHERE patient_id = %s", (saved_pid,))
        conn.commit()
