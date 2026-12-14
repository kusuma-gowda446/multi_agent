"""End-to-end tests for Checkpoint 1 PII gate, conditional Devil's Advocate, Agent 3 Case Graph links, and Agent 4 lowest-cost elimination."""

from fastapi.testclient import TestClient

from src.api.main import app
from src.common.clock import FixedClock, SequentialIdFactory
from src.common.models import Concept, Confirmation, Finding, PatientContext, Provenance
from src.common.types import State, TrustTier
from src.graph.client import CaseGraphStorage, GraphClient
from src.orchestrator.engine import Deps, Run, step
from src.reasoning.kb import KB
from src.verifiers.kb_link_checker import KBLinkChecker
from src.verifiers.lab_interpreter import LabInterpreter
from src.verifiers.mnm_checker import MNMChecker
from tests.fakes.fake_llm import DEVILS_REPLY, FakeLLMClient

client = TestClient(app)


def test_checkpoint1_pii_redaction_and_required_confirmations():
    res = client.post(
        "/api/encounters",
        json={
            "context": {
                "age": 30,
                "sex": "male",
                "region": "south_india",
                "season": "monsoon",
                "setting": "OPD",
                "presenting_complaint": "acute_fever",
                "illness_day": 4,
            },
            "clinical_note": (
                "Patient Name: Ramesh Kumar, phone +91 9876543210, "
                "high fever with retro-orbital pain."
            ),
            "lab_text": "Platelets: 85 10*3/uL",
            "vitals": {},
            "synthetic_data_confirmed": True,
        },
    )
    assert res.status_code == 200
    body = res.json()
    enc_id = body["encounter_id"]
    assert body["pii_check"]["clean"] is False
    assert body["pii_check"]["detected_count"] >= 2

    cp1 = client.get(f"/api/encounters/{enc_id}/checkpoint1").json()
    assert cp1["pii_clean"] is False
    assert cp1["pii_detected_count"] >= 2
    assert "Removed" in cp1["pii_summary"]

    # Reject submission if personal-detail or required-detail confirmation is unchecked
    bad = client.post(
        f"/api/encounters/{enc_id}/checkpoint1/submit",
        json={
            "encounter_id": enc_id,
            "decisions": [
                {"finding_id": it["finding_id"], "action": "confirm"}
                for it in cp1["items_to_confirm"]
            ],
            "no_personal_details_confirmed": False,
            "required_details_confirmed": True,
        },
    )
    assert bad.status_code == 400

    ok = client.post(
        f"/api/encounters/{enc_id}/checkpoint1/submit",
        json={
            "encounter_id": enc_id,
            "decisions": [
                {"finding_id": it["finding_id"], "action": "confirm"}
                for it in cp1["items_to_confirm"]
            ],
            "no_personal_details_confirmed": True,
            "required_details_confirmed": True,
        },
    )
    assert ok.status_code == 200
    assert ok.json()["status"] == "checkpoint_1_cleared"


def test_agent2_devils_advocate_pauses_when_covered_and_wakes_when_missed(tmp_path):
    kb = KB.load("kb")
    verifiers = [KBLinkChecker(), LabInterpreter(), MNMChecker()]
    ctx = PatientContext(
        age=32,
        sex="male",
        region="south_india",
        season="monsoon",
        setting="OPD",
        presenting_complaint="acute_fever",
        illness_day=4,
    )

    # Case A: All symptoms explained by KB/Agent 1 -> Devil's Advocate stays PAUSED
    storage_a = CaseGraphStorage("enc-cov-a", ctx)
    clock_a = FixedClock("2026-11-14T10:00:00Z")
    ids_a = SequentialIdFactory()
    gc_a = GraphClient("ingestion", "0.1.0", "enc-cov-a", storage_a, clock_a, ids_a)
    gc_a.add_finding(
        Finding(
            id="f-retro",
            encounter_id="enc-cov-a",
            kind="symptom",
            code=Concept(system="SNOMED-CT", code="426000000", display="Retro-orbital pain"),
            assertion="present",
            trust_tier=TrustTier.T1,
            provenance=Provenance(
                source_id="s1", source_type="clinical_note", extractor="t", method="rules"
            ),
            confirmation=Confirmation(status="confirmed"),
        )
    )
    llm_a = FakeLLMClient(tmp_path / "a")
    deps_a = Deps(
        graph_factory=lambda role: GraphClient(
            role, "0.1.0", "enc-cov-a", storage_a, clock_a, ids_a
        ),
        kb=kb,
        verifiers=verifiers,
        clock=clock_a,
        id_factory=ids_a,
        llm=llm_a,
        max_rounds=2,
    )
    run_a = Run(run_id="r-a", encounter_id="enc-cov-a")
    while run_a.state != State.WAIT_FOR_CLINICIAN:
        run_a = step(run_a, deps_a)
    assert run_a.devils_advocate_status.startswith("paused")
    assert "DevilsAdvocateOutput" not in llm_a.calls

    # Case B: Left-out finding not linked by KB/Agent 1 -> Agent 2 (Devil's Advocate) wakes up
    storage_b = CaseGraphStorage("enc-miss-b", ctx)
    clock_b = FixedClock("2026-11-14T10:00:00Z")
    ids_b = SequentialIdFactory()
    gc_b = GraphClient("ingestion", "0.1.0", "enc-miss-b", storage_b, clock_b, ids_b)
    gc_b.add_finding(
        Finding(
            id="f-unusual",
            encounter_id="enc-miss-b",
            kind="symptom",
            code=Concept(system="SNOMED-CT", code="999999", display="Photophobia"),
            assertion="present",
            trust_tier=TrustTier.T1,
            provenance=Provenance(
                source_id="s1", source_type="clinical_note", extractor="t", method="rules"
            ),
            confirmation=Confirmation(status="confirmed"),
        )
    )
    llm_b = FakeLLMClient(
        tmp_path / "b",
        replies={
            "DevilsAdvocateOutput": {
                **DEVILS_REPLY,
                "alternative_candidates": [
                    {"name": "Viral encephalitis", "rationale": "Explains photophobia"}
                ],
            }
        },
    )
    deps_b = Deps(
        graph_factory=lambda role: GraphClient(
            role, "0.1.0", "enc-miss-b", storage_b, clock_b, ids_b
        ),
        kb=kb,
        verifiers=verifiers,
        clock=clock_b,
        id_factory=ids_b,
        llm=llm_b,
        max_rounds=2,
    )
    run_b = Run(run_id="r-b", encounter_id="enc-miss-b")
    while run_b.state != State.WAIT_FOR_CLINICIAN:
        run_b = step(run_b, deps_b)
    assert run_b.devils_advocate_status.startswith("active")
    assert "Photophobia" in run_b.missed_findings
    assert "DevilsAdvocateOutput" in llm_b.calls


def test_agent3_graph_links_and_agent4_free_yes_no_elimination():
    res = client.post(
        "/api/encounters",
        json={
            "context": {
                "age": 34,
                "sex": "male",
                "region": "south_india",
                "season": "monsoon",
                "setting": "OPD",
                "presenting_complaint": "acute_fever",
                "illness_day": 4,
            },
            "clinical_note": "High fever for 4 days with headache.",
            "lab_text": "",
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
            "no_personal_details_confirmed": True,
            "required_details_confirmed": True,
        },
    )

    # Agent 3 should have materialized disease_feature edges in the NetworkX Case Graph
    graph_data = client.get(f"/api/encounters/{enc_id}/graph").json()
    assert graph_data["networkx"]["nodes_by_type"].get("DiseaseFeature", 0) > 0
    assert graph_data["networkx"]["edges_by_type"].get("disease_feature", 0) > 0

    screen0 = client.get(f"/api/encounters/{enc_id}/screen").json()
    dengue0 = next(h for h in screen0["differential"] if h["name"] == "Dengue")
    assert "evidence_summary" in dengue0
    assert dengue0["evidence_summary"]["next_step_hint"]

    # Agent 4 exposes free Yes/No questions (cost_inr == 0) before paid tests (cost_inr > 0)
    assert len(screen0["questions"]) > 0
    assert all(q["cost_inr"] == 0.0 for q in screen0["questions"])
    assert any(t.get("cost_inr", 0) > 0 for t in screen0["next_steps"] if not t["avoided"])

    # Answer "yes" to Retro-orbital pain (or first available free question)
    retro_q = next(
        (q for q in screen0["questions"] if "retro-orbital" in q["finding_name"].lower()),
        screen0["questions"][0],
    )
    p_before = dengue0["p_calibrated"]
    ans = client.post(
        f"/api/encounters/{enc_id}/questions/answer",
        json={
            "finding_code": retro_q["finding_code"],
            "finding_name": retro_q["finding_name"],
            "answer": "yes",
        },
    )
    assert ans.status_code == 200
    assert ans.json()["graph_version"] > graph_data["version"]

    screen1 = client.get(f"/api/encounters/{enc_id}/screen").json()
    dengue1 = next(h for h in screen1["differential"] if h["name"] == "Dengue")
    if "retro-orbital" in retro_q["finding_name"].lower():
        assert dengue1["p_calibrated"] > p_before
    # Answered question should no longer be asked repeatedly
    assert all(
        q["finding_name"].lower() != retro_q["finding_name"].lower() for q in screen1["questions"]
    )

    # Batch-answer all remaining questions at once without skipping or bouncing back
    remaining = screen1["questions"]
    if remaining:
        batch_res = client.post(
            f"/api/encounters/{enc_id}/questions/answer-batch",
            json={
                "answers": [
                    {
                        "finding_code": q["finding_code"],
                        "finding_name": q["finding_name"],
                        "answer": "no",
                    }
                    for q in remaining
                ]
            },
        )
        assert batch_res.status_code == 200
        assert batch_res.json()["answered_count"] == len(remaining)
        screen2 = client.get(f"/api/encounters/{enc_id}/screen").json()
        answered_names = {q["finding_name"].lower() for q in remaining}
        assert all(q["finding_name"].lower() not in answered_names for q in screen2["questions"])
