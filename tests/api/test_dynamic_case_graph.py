"""Integration tests for dynamic Case Graph updates after edits, rejections, new data, and rule-outs.

Owner: Kusuma (Control, screen and measurement).
"""

from fastapi.testclient import TestClient

from src.api.main import app

client = TestClient(app)


def _create_base_encounter() -> str:
    res = client.post(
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
            "lab_text": "Platelets: 200 10*3/uL",
            "vitals": {},
            "synthetic_data_confirmed": True,
        },
    )
    assert res.status_code == 200
    enc_id = res.json()["encounter_id"]
    cp1 = client.get(f"/api/encounters/{enc_id}/checkpoint1").json()
    client.post(
        f"/api/encounters/{enc_id}/checkpoint1/submit",
        json={
            "encounter_id": enc_id,
            "decisions": [
                {"finding_id": it["finding_id"], "action": "confirm"}
                for it in cp1["items_to_confirm"]
            ],
        },
    )
    return enc_id


def test_dynamic_case_graph_updates_on_edit_reject_new_data_and_rule_out():
    enc_id = _create_base_encounter()

    # Initial graph & screen
    g0 = client.get(f"/api/encounters/{enc_id}/graph").json()
    assert g0["counts"]["edges"] > 0
    assert any(e["type"] == "supports" for e in g0["edges"])
    s0 = client.get(f"/api/encounters/{enc_id}/screen").json()
    dengue0 = next(h for h in s0["differential"] if h["name"] == "Dengue")
    p_initial = dengue0["p_calibrated"]

    # 1. Edit Platelets from 200 (normal) -> 45 (low) dynamically -> Dengue posterior rises & flips PubMed mark
    platelets = next(f for f in s0["findings"] if "Platelet" in f["display"])
    edit_res = client.post(
        f"/api/encounters/{enc_id}/findings/{platelets['id']}/action",
        json={"action": "edit", "edited_value": 45.0},
    )
    assert edit_res.status_code == 200
    assert edit_res.json()["graph_version"] > g0["version"]

    s1 = client.get(f"/api/encounters/{enc_id}/screen").json()
    dengue1 = next(h for h in s1["differential"] if h["name"] == "Dengue")
    assert dengue1["p_calibrated"] > p_initial
    indep1 = {f["name"]: f for f in dengue1["independent_evidence"]["features"]}
    assert indep1["Thrombocytopenia"]["patient_status"] == "mentioned_in_report"

    # 2. Add new clinical update (eschar in note + hypotension in vitals) -> pauses at CP1 for note T6
    upd = client.post(
        f"/api/encounters/{enc_id}/update",
        json={
            "clinical_note": "Eschar noted on right axilla.",
            "lab_text": "",
            "vitals": {"systolic_bp": 82},
        },
    )
    assert upd.status_code == 200
    upd_body = upd.json()
    assert upd_body["round"] >= 2
    assert upd_body["state"] == "CONFIRM"

    cp1_next = client.get(f"/api/encounters/{enc_id}/checkpoint1").json()
    assert any("Eschar" in it["display"] for it in cp1_next["items_to_confirm"])
    client.post(
        f"/api/encounters/{enc_id}/checkpoint1/submit",
        json={
            "encounter_id": enc_id,
            "decisions": [
                {"finding_id": it["finding_id"], "action": "confirm"}
                for it in cp1_next["items_to_confirm"]
            ],
        },
    )

    s2 = client.get(f"/api/encounters/{enc_id}/screen").json()
    # Hypotension escalation appears dynamically and Scrub typhus rises due to confirmed Eschar
    assert len(s2["escalations"]) > 0
    scrub2 = next(h for h in s2["differential"] if h["name"] == "Scrub typhus")
    assert any("Eschar" in t["evidence"] for t in scrub2["lr_trail"])
    scrub_indep = {f["name"]: f for f in scrub2["independent_evidence"]["features"]}
    assert scrub_indep["Eschar"]["patient_status"] == "mentioned_in_report"

    # 3. Reject Retro-orbital pain -> Dengue posterior drops and its supports edge is removed
    retro = next(f for f in s2["findings"] if "Retro-orbital" in f["display"])
    dengue_before_reject = next(h for h in s2["differential"] if h["name"] == "Dengue")[
        "p_calibrated"
    ]
    rej = client.post(
        f"/api/encounters/{enc_id}/findings/{retro['id']}/action",
        json={"action": "reject"},
    )
    assert rej.status_code == 200
    s3 = client.get(f"/api/encounters/{enc_id}/screen").json()
    dengue_after_reject = next(h for h in s3["differential"] if h["name"] == "Dengue")[
        "p_calibrated"
    ]
    assert dengue_after_reject < dengue_before_reject
    g3 = client.get(f"/api/encounters/{enc_id}/graph").json()
    assert not any(e["src"] == retro["id"] and e["type"] == "supports" for e in g3["edges"])

    # 4. Rule out Severe malaria -> bumps version and dynamically replans
    malaria = next(m for m in s3["must_not_miss"] if m["name"] == "Severe malaria")
    ro = client.post(
        f"/api/encounters/{enc_id}/hypotheses/{malaria['hypothesis_id']}/rule-out",
        json={"reason": "RDT negative"},
    )
    assert ro.status_code == 200
    assert ro.json()["graph_version"] > g3["version"]
