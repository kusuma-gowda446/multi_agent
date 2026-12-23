"""Tests for the Clinician Dashboard, jargon-free Patient Dashboard, and Final Report Generator."""

import re

from fastapi.testclient import TestClient

from src.api.main import app

client = TestClient(app)

# Medical jargon that must NOT leak into patient-facing text fields
FORBIDDEN_PATIENT_JARGON = [
    r"\bthrombocytopenia\b",
    r"\bleukopenia\b",
    r"\bleukocytosis\b",
    r"\bhematocrit\b",
    r"\bhaematocrit\b",
    r"\bretro-orbital\b",
    r"\bconjunctival suffusion\b",
    r"\bmyalgia\b",
    r"\barthralgia\b",
    r"\bdysuria\b",
    r"\bflank pain\b",
    r"\beschar\b",
    r"\baltered sensorium\b",
    r"\bhypotension\b",
    r"\btachypnea\b",
    r"\bpyelonephritis\b",
    r"\bsepsis\b",
    r"\bseptic shock\b",
    r"\bmeningitis\b",
    r"\bencephalitis\b",
    r"\bserology\b",
    r"\bcreatinine\b",
    r"\bbilirubin\b",
    r"\bqsofa\b",
    r"\bcbc\b",
    r"\blr\s*x?\d",
    r"\bcalibrated\b",
    r"\buncalibrated\b",
    r"\bposterior\b",
    r"\bpubmed\b",
    r"\bpmid\b",
    r"\bt6\b",
    r"\bmnm\b",
]


def _create_ready_encounter() -> str:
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
            "clinical_note": "High fever for 4 days with retro-orbital pain and myalgia.",
            "lab_text": "Platelets: 85 10*3/uL\nWBC: 3.2 10*3/uL",
            "vitals": {"temperature_c": 39.1, "heart_rate": 102, "systolic_bp": 112},
            "synthetic_data_confirmed": True,
        },
    )
    assert create_res.status_code == 200
    enc_id = create_res.json()["encounter_id"]

    cp1 = client.get(f"/api/encounters/{enc_id}/checkpoint1").json()
    if cp1["items_to_confirm"]:
        sub = client.post(
            f"/api/encounters/{enc_id}/checkpoint1/submit",
            json={
                "encounter_id": enc_id,
                "decisions": [
                    {"finding_id": item["finding_id"], "action": "confirm"}
                    for item in cp1["items_to_confirm"]
                ],
                "no_personal_details_confirmed": True,
                "required_details_confirmed": True,
            },
        )
        assert sub.status_code == 200
    return enc_id


def _collect_patient_text(payload: dict) -> str:
    parts: list[str] = [
        payload["status_headline"],
        payload["status_summary"],
        payload["disclaimer"],
        *(payload.get("urgent_alerts") or []),
        *(payload.get("home_care_tips") or []),
    ]
    for c in payload["possible_causes"]:
        parts += [c["plain_name"], c["likelihood_label"], c["what_it_means"], c["care_note"]]
        parts += c.get("matching_clues") or []
    for a in payload["also_worth_checking"]:
        parts += [a["plain_name"], a["what_it_means"]]
    for s in payload["doctor_safety_checks"]:
        parts += [s["plain_name"], s["status_label"], s["plain_note"]]
        parts += s.get("how_doctors_check") or []
    for q in payload["quick_questions"]:
        parts += [q["question_text"], q["why_we_ask"]]
    for t in payload["suggested_tests"]:
        parts += [t["plain_name"], t["purpose"], t["how_long"], t["for_condition"]]
    for cl in payload["your_reported_clues"]:
        parts += [cl["item"], cl["status"]]
    for w in payload["when_to_get_help"]:
        parts += [w["title"], w["detail"]]
    return "\n".join(parts)


def test_dashboard_pages_served_with_navigation():
    ui_res = client.get("/ui")
    assert ui_res.status_code == 200
    assert "Clinician Dashboard" in ui_res.text
    assert "Patient Dashboard" in ui_res.text
    assert "Side-by-Side" in ui_res.text
    assert "Final Report" in ui_res.text
    assert "/api/ddx/analyze" in ui_res.text
    assert "/api/ddx/report/html" in ui_res.text

    alias_res = client.get("/clinician", follow_redirects=False)
    assert alias_res.status_code in (302, 307)
    assert alias_res.headers["location"] == "/ui"

    # /patient and /report serve the same unified workspace directly on the right tab
    pat_res = client.get("/patient")
    assert pat_res.status_code == 200
    assert "DDX-Prototype" in pat_res.text

    rpt_res = client.get("/report")
    assert rpt_res.status_code == 200
    assert "DDX-Prototype" in rpt_res.text


def test_patient_view_is_jargon_free():
    enc_id = _create_ready_encounter()

    listing = client.get("/api/encounters")
    assert listing.status_code == 200
    assert any(item["encounter_id"] == enc_id for item in listing.json())

    res = client.get(f"/api/encounters/{enc_id}/patient-view")
    assert res.status_code == 200
    data = res.json()
    assert data["encounter_id"] == enc_id
    assert len(data["possible_causes"]) > 0
    assert len(data["doctor_safety_checks"]) > 0
    assert len(data["when_to_get_help"]) > 0
    assert len(data["home_care_tips"]) > 0

    text = _collect_patient_text(data)
    for pattern in FORBIDDEN_PATIENT_JARGON:
        assert (
            re.search(pattern, text, re.I) is None
        ), f"Medical jargon matching {pattern!r} leaked into patient view"


def test_final_report_json_and_html_editions():
    enc_id = _create_ready_encounter()

    rpt_res = client.get(f"/api/encounters/{enc_id}/report")
    assert rpt_res.status_code == 200
    rpt = rpt_res.json()
    assert rpt["report_id"].startswith("rpt-")
    assert rpt["encounter_id"] == enc_id
    assert rpt["clinician_report"]["differential"]
    assert rpt["clinician_report"]["must_not_miss"]
    assert rpt["patient_report"]["possible_causes"]

    # Combined HTML contains both editions
    comb = client.get(
        f"/api/encounters/{enc_id}/report/html",
        params={
            "audience": "combined",
            "clinician_name": "Dr. Test <script>alert(1)</script>",
            "facility_name": "Demo Clinic",
            "follow_up_note": "Recheck blood count in 24 hours.",
        },
    )
    assert comb.status_code == 200
    assert "Differential Diagnosis &amp; Verification Report" in comb.text
    assert "What Your Fever Visit Shows" in comb.text
    assert "Demo Clinic" in comb.text
    assert "<script>alert(1)</script>" not in comb.text
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in comb.text

    # Clinician-only HTML
    clin = client.get(f"/api/encounters/{enc_id}/report/html", params={"audience": "clinician"})
    assert clin.status_code == 200
    assert "Differential Diagnosis &amp; Verification Report" in clin.text
    assert "What Your Fever Visit Shows" not in clin.text

    # Patient-only HTML
    pat = client.get(f"/api/encounters/{enc_id}/report/html", params={"audience": "patient"})
    assert pat.status_code == 200
    assert "What Your Fever Visit Shows" in pat.text
    assert "Differential Diagnosis &amp; Verification Report" not in pat.text
