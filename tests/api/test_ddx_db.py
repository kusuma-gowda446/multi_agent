"""Tests for the bundled DDX-Prototype database engine, API, jargon-free patient view, and reports."""

import re

from fastapi.testclient import TestClient

from src.api.main import app

client = TestClient(app)

FORBIDDEN_DDX_PATIENT_JARGON = [
    r"\bdyspnea\b",
    r"\brhinorrhea\b",
    r"\bmyalgia\b",
    r"\barthralgia\b",
    r"\bphotophobia\b",
    r"\bdysuria\b",
    r"\bedema\b",
    r"\bpallor\b",
    r"\bhemoptysis\b",
    r"\bsyncope\b",
    r"\bstridor\b",
    r"\bcyanosis\b",
    r"\btachycardi\w*\b",
    r"\bhypotension\b",
    r"\bhypertension\b",
    r"\bicd-?10\b",
    r"\bsnomed\b",
    r"\bloinc\b",
    r"\bnstemi\b",
    r"\bstemi\b",
    r"\bpsvt\b",
    r"\bantecedent\b",
    r"\bexacerbation\b",
]


def _flatten_patient_view(pv: dict) -> str:
    parts = [
        pv["status_headline"],
        pv["status_summary"],
        pv["disclaimer"],
        *(pv.get("urgent_alerts") or []),
        *(pv.get("home_care_tips") or []),
    ]
    for c in pv["possible_causes"]:
        parts += [c["plain_name"], c["likelihood_label"], c["what_it_means"], c["care_note"]]
        parts += c.get("matching_clues") or []
    for s in pv["doctor_safety_checks"]:
        parts += [s["plain_name"], s["status_label"], s["plain_note"]]
    for q in pv["quick_questions"]:
        parts += [q["question_text"], q["why_we_ask"]]
    for cl in pv["your_reported_clues"]:
        parts += [cl["item"], cl["status"]]
    for lab in pv["your_simple_lab_checks"]:
        parts += [lab["item"], lab["status"]]
    for h in pv["when_to_get_help"]:
        parts += [h["title"], h["detail"]]
    return "\n".join(parts)


def test_ddx_database_endpoints():
    meta = client.get("/api/ddx/meta")
    assert meta.status_code == 200
    m = meta.json()
    assert m["conditions_count"] == 49
    assert m["evidences_count"] == 223
    assert m["sample_patients_count"] == 15

    conds = client.get("/api/ddx/conditions").json()
    assert len(conds) == 49
    pneum = client.get("/api/ddx/conditions/Pneumonia")
    assert pneum.status_code == 200
    pd = pneum.json()
    assert pd["icd10"]
    assert len(pd["symptoms"]) > 0

    evs = client.get("/api/ddx/evidences", params={"search": "fever"}).json()
    assert any(e["code"] == "E_91" for e in evs)

    pts = client.get("/api/ddx/patients").json()
    assert len(pts) == 15


def test_ddx_analyze_all_sample_patients_are_jargon_free():
    pts = client.get("/api/ddx/patients").json()
    for p in pts:
        res = client.post("/api/ddx/analyze", json={"patient_id": p["patient_id"]})
        assert res.status_code == 200
        data = res.json()
        assert data["clinician_view"]["differential"]
        assert data["clinician_view"]["must_not_miss"]

        # Patient view must contain zero medical jargon
        text = _flatten_patient_view(data["patient_view"])
        for pat in FORBIDDEN_DDX_PATIENT_JARGON:
            assert (
                re.search(pat, text, re.I) is None
            ), f"Jargon {pat!r} leaked for {p['patient_id']}"


def test_ddx_custom_symptoms_and_html_report():
    res = client.post(
        "/api/ddx/analyze",
        json={
            "age": 40,
            "sex": "female",
            "evidence_answers": {"E_91": "present", "E_201": "present", "E_66": "present"},
            "vitals": {"spo2": 91},
        },
    )
    assert res.status_code == 200
    data = res.json()
    assert data["clinician_view"]["vital_alerts"]
    assert data["patient_view"]["status_tone"] == "urgent"

    rpt = client.post(
        "/api/ddx/report/html",
        json={
            "patient_id": "PT000011",
            "audience": "combined",
            "clinician_name": "Dr. X <script>bad()</script>",
            "facility_name": "Test OPD",
        },
    )
    assert rpt.status_code == 200
    assert "DDX-Prototype Differential Diagnosis Report" in rpt.text
    assert "What Your Visit Shows" in rpt.text
    assert "<script>bad()</script>" not in rpt.text
    assert "&lt;script&gt;bad()&lt;/script&gt;" in rpt.text


def test_ddx_training_manifest_and_advisor_endpoint():
    info = client.get("/api/ddx/training-info")
    assert info.status_code == 200
    m = info.json()
    assert m["conditions_covered"] == 49
    assert m["total_examples"] > 400
    assert m["train_examples"] > 0
    assert m["val_examples"] > 0

    adv = client.post(
        "/api/ddx/ask-llm",
        json={
            "patient_id": "PT000011",
            "question": "What are the top matches and what should we check next?",
            "use_llm": False,
        },
    )
    assert adv.status_code == 200
    data = adv.json()
    assert data["training_examples_used"] > 0
    assert data["clinician_summary"]
    assert data["key_differentials"]
    assert data["patient_summary"]
    for pat in FORBIDDEN_DDX_PATIENT_JARGON:
        assert (
            re.search(pat, data["patient_summary"], re.I) is None
        ), f"Jargon {pat!r} leaked into advisor patient_summary"


def test_ddx_citations_verified_and_exposure_bias_mitigated():
    # Overall 49-condition citation coverage must be 100% real PMIDs with verified quotes
    cov = client.get("/api/ddx/citations")
    assert cov.status_code == 200
    c = cov.json()
    assert c["total_conditions"] == 49
    assert c["pubmed_verified_count"] == 49
    assert c["quote_verified_pct"] == 100.0

    # Specific condition lookup returns real verified PMID + exact quote
    bronch = client.get("/api/ddx/citations", params={"condition": "Bronchitis"}).json()
    assert bronch["citations"][0]["tier"] == "PUBMED_VERIFIED"
    assert bronch["citations"][0]["pmid"]
    assert bronch["citations"][0]["quote_verified"] is True

    # Exposure-bias gate: PT000007 (cough/fever/runny nose, no Ebola exposure) must NOT rank Ebola #1
    res = client.post("/api/ddx/analyze", json={"patient_id": "PT000007"})
    assert res.status_code == 200
    cv = res.json()["clinician_view"]
    assert cv["differential"][0]["name"] == "URTI"
    assert cv["citations"]
    assert cv["citation_coverage"]["quote_verified_pct"] == 100.0
    ba = cv["bias_audit"]
    assert ba["devils_advocate"]
    assert any(ch["id"] == "base_rate_exposure_gate" for ch in ba["checks"])
    # Yet Ebola remains pinned in Must-Not-Miss as EXPOSURE CHECK PENDING (zero safety loss)
    ebola_mnm = next(m for m in cv["must_not_miss"] if m["name"] == "Ebola")
    assert ebola_mnm["status"] == "EXPOSURE CHECK PENDING"
