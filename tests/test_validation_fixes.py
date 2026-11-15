"""Regression tests for the defects listed in docs/VALIDATION.md.

Each test names the finding it protects (V-xx). If one fails, read that entry first.
"""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from eval.harness import run_pipeline
from src.common.errors import LLMInvalidOutput, LLMUnavailable
from src.common.llm import BackendConfig, LLMClient
from src.common.models import Concept, Confirmation, Finding, PatientContext, Provenance
from src.common.types import State, TrustTier
from src.graph.client import CaseGraphStorage
from src.ingestion.coding import normalize_concept
from src.ingestion.extract import extract_findings_from_text
from src.reasoning.kb import KB
from src.verifiers.kb_link_checker import KBLinkChecker
from src.verifiers.lab_interpreter import LabInterpreter
from src.verifiers.mnm_checker import MNMChecker
from tests.fakes.fake_llm import FakeLLMClient

ROOT = Path(__file__).resolve().parents[1]
GOLDEN = json.loads((ROOT / "eval" / "golden" / "worked-example.json").read_text())


@pytest.fixture(scope="module")
def kb():
    return KB.load(str(ROOT / "kb"))


def _ctx(**kw):
    base = dict(
        age=32,
        sex="male",
        region="south_india",
        season="monsoon",
        setting="OPD",
        presenting_complaint="acute_fever",
        illness_day=4,
    )
    base.update(kw)
    return PatientContext(**base)


def _f(fid, display, code, assertion="present", kind="symptom", tier=TrustTier.T1, **kw):
    system = kw.pop("system", "SNOMED-CT")
    return Finding(
        id=fid,
        encounter_id="enc",
        kind=kind,
        code=Concept(system=system, code=code, display=display),
        assertion=assertion,
        trust_tier=tier,
        provenance=Provenance(
            source_id="s", source_type="exam_form", extractor="t", method="rules"
        ),
        confirmation=Confirmation(status="confirmed"),
        **kw,
    )


def _run(kb, findings, ctx=None):
    storage = CaseGraphStorage("enc", ctx or _ctx())
    for f in findings:
        storage.findings[f.id] = f
    return run_pipeline(storage, kb, [KBLinkChecker(), LabInterpreter(), MNMChecker()])


def test_v01_golden_worked_example_through_full_pipeline(kb):
    """V-01/V-02: the orchestrator, not only the scorer, reproduces the golden numbers."""
    findings = [
        _f("f-02", "Retro-orbital pain", "426000000"),
        _f("f-03", "Myalgia", "68962001"),
        _f("f-06", "Paddy field work", "224363007", kind="exposure"),
        _f(
            "f-07",
            "Platelets",
            "777-3",
            kind="lab",
            tier=TrustTier.T4,
            system="LOINC",
            value=85.0,
            unit="10*3/uL",
            interpretation="low",
        ),
        _f(
            "f-08",
            "Leukocytes",
            "6690-2",
            kind="lab",
            tier=TrustTier.T4,
            system="LOINC",
            value=3.2,
            unit="10*3/uL",
            interpretation="low",
        ),
        _f("f-10", "Jaundice", "18165001", assertion="absent", kind="sign"),
        _f("f-11", "Eschar", "271809000", assertion="unknown", kind="sign"),
    ]
    _, view = _run(kb, findings)
    got = {h.name: h.p_raw for h in view.hypotheses if h.p_raw is not None}
    for item in GOLDEN["cases"][0]["rounds"][0]["scoring"]:
        assert got[item["hypothesis"]] == pytest.approx(
            item["expected_p_raw"], abs=GOLDEN["tolerance"]
        )


def test_v02_pertinent_negative_lowers_score(kb):
    """V-02: an absent finding with LR- < 1 must lower the score (it was silently ignored)."""
    _, with_neg = _run(kb, [_f("f-e", "Eschar", "271809000", assertion="absent", kind="sign")])
    scrub = next(h for h in with_neg.hypotheses if h.name == "Scrub typhus")
    assert scrub.p_raw < scrub.prior
    assert [t.lr for t in scrub.lr_trail] == [0.6]


def test_v03_normal_lab_never_counts_as_abnormal(kb):
    """V-03: creatinine 1.1 (normal) must not add 'Elevated creatinine' LR+ to leptospirosis."""
    cr = _f(
        "f-cr",
        "Creatinine",
        "2160-0",
        kind="lab",
        system="LOINC",
        tier=TrustTier.T2,
        value=1.1,
        unit="mg/dL",
        interpretation="normal",
    )
    _, view = _run(kb, [cr])
    lepto = next(h for h in view.hypotheses if h.name == "Leptospirosis")
    assert all(t.lr < 1 for t in lepto.lr_trail)


def test_v04_red_flag_escalates(kb):
    """V-04: a confirmed red flag (altered sensorium) must escalate in the same pass."""
    run, _ = _run(kb, [_f("f-as", "Altered sensorium", "419284004", kind="sign")])
    assert any("Red flag" in e and "Sepsis" in e for e in run.escalations)


def test_v04_hypotension_from_vitals_escalates(kb):
    """V-04: systolic BP 84 becomes 'Hypotension: present', a sepsis red flag."""
    sbp = _f(
        "f-bp",
        "Systolic blood pressure",
        "8480-6",
        kind="vital",
        system="LOINC",
        value=84.0,
        unit="mm[Hg]",
        interpretation="low",
    )
    run, _ = _run(kb, [sbp])
    assert any("Hypotension" in e for e in run.escalations)


def test_v05_compound_red_flag_needs_whole_flag(kb):
    """V-05: 'Eschar' alone is not the red flag 'Eschar with multi-organ dysfunction'."""
    run, _ = _run(kb, [_f("f-e", "Eschar", "271809000", kind="sign")])
    assert not any("Complicated scrub typhus" in e for e in run.escalations)


def test_v06_alert_needs_threshold_crossed(kb):
    """V-06: a prior already at the alert threshold must not alert on every patient."""
    run, _ = _run(kb, [_f("f-fev", "Fever", "386661006")])
    assert run.escalations == []


def test_v07_negation_scope_ends_at_sentence():
    res = extract_findings_from_text(
        "No vomiting. Retro-orbital headache since 2 days.", "d", "e", source_type="clinical_note"
    )
    by_name = {f.code.display: f.assertion for f in res.findings}
    assert by_name["Vomiting"] == "absent"
    assert by_name["Retro-orbital pain"] == "present"


def test_v07_duration_history_is_current_illness():
    res = extract_findings_from_text("4 days history of high grade fever.", "d", "e")
    assert {f.code.display: f.assertion for f in res.findings}["Fever"] == "present"


def test_v08_concept_matching_is_whole_word_and_stable():
    assert normalize_concept("Past history").system == "LOCAL"  # used to map to AST
    assert normalize_concept("Unknown thing").code == normalize_concept("Unknown thing").code


def test_v09_no_silent_llm_placeholder(tmp_path):
    """V-09: with no backend the client raises; it no longer invents JSON."""
    llm = LLMClient(records_dir=tmp_path, outbound_log_path=tmp_path / "o.jsonl")
    with pytest.raises(LLMUnavailable):
        llm.complete_json("proposer", "proposer", "v1", {"x": 1}, {"type": "object"})


def test_v09_external_backend_needs_opt_in(monkeypatch, tmp_path):
    monkeypatch.delenv("MEDAGENTS_ALLOW_EXTERNAL_LLM", raising=False)
    ext = BackendConfig(provider="openai", model="m", base_url="https://api.example.com/v1")
    llm = LLMClient(records_dir=tmp_path, backends={"proposer": ext})
    with pytest.raises(LLMUnavailable, match="synthetic"):
        llm.check_configuration()
    monkeypatch.setenv("MEDAGENTS_ALLOW_EXTERNAL_LLM", "synthetic-data-only")
    assert any("External" in w for w in llm.check_configuration())


def test_v09_invalid_output_retries_then_fails(tmp_path):
    llm = FakeLLMClient(tmp_path, replies={"Strict": {"wrong": True}})
    schema = {"title": "Strict", "type": "object", "required": ["ok"]}
    with pytest.raises(LLMInvalidOutput):
        llm.complete_json("proposer", "proposer", "v1", {"x": 1}, schema, max_retries=1)
    assert llm.calls.count("Strict") == 2  # first try + one corrective retry


def test_v09_live_then_replay_gives_same_output(tmp_path):
    live = FakeLLMClient(tmp_path)
    schema = {"title": "DifferentialOutput", "type": "object", "required": ["ranked_diagnoses"]}
    out = live.complete_json("proposer", "differential", "v1", {"case": 1}, schema).output
    replay = LLMClient(
        replay_mode=True, records_dir=tmp_path / "records", outbound_log_path=tmp_path / "r.jsonl"
    )
    assert replay.complete_json("proposer", "differential", "v1", {"case": 1}, schema).output == out


def test_v10_api_end_to_end_demo_flow(monkeypatch):
    """V-10: the screen is driven by the real pipeline, from intake to checkpoint 2."""
    monkeypatch.setenv("MEDAGENTS_LLM_MODE", "off")
    client = TestClient(__import__("src.api.main", fromlist=["app"]).app)
    case = next(
        c for c in client.get("/api/demo-cases").json() if c["expected_answer"] == "Severe malaria"
    )
    r = client.post(
        "/api/encounters",
        json={
            "context": case["context"],
            "clinical_note": case["clinical_note"],
            "lab_text": case["lab_text"],
            "synthetic_data_confirmed": True,
        },
    ).json()
    eid = r["encounter_id"]
    assert r["state"] == State.CONFIRM
    items = client.get(f"/api/encounters/{eid}/checkpoint1").json()["items_to_confirm"]
    decisions = [{"finding_id": i["finding_id"], "action": "confirm"} for i in items]
    sub = client.post(
        f"/api/encounters/{eid}/checkpoint1/submit",
        json={"encounter_id": eid, "decisions": decisions},
    )
    assert sub.json()["state"] == State.WAIT_FOR_CLINICIAN
    screen = client.get(f"/api/encounters/{eid}/screen").json()
    assert screen["escalations"], "severe malaria vignette must escalate"
    assert any(
        m["name"] == "Severe malaria" and m["status"] == "RED FLAG" for m in screen["must_not_miss"]
    )
    assert any("UNCALIBRATED" in w for w in screen["data_warnings"])
    done = client.post(
        f"/api/encounters/{eid}/decision",
        json={"action": "accept", "reason_code": "clinical_judgement"},
    )
    assert done.json()["state"] == State.CLOSED


def test_v10_same_case_gives_same_ids_for_replay(monkeypatch):
    """V-10: ids feed the LLM inputs, so they must repeat per case or replay never matches."""
    monkeypatch.setenv("MEDAGENTS_LLM_MODE", "off")
    client = TestClient(__import__("src.api.main", fromlist=["app"]).app)
    case = client.get("/api/demo-cases").json()[0]
    body = {
        "context": case["context"],
        "clinical_note": case["clinical_note"],
        "lab_text": case["lab_text"],
        "synthetic_data_confirmed": True,
    }
    ids = []
    for _ in range(2):
        eid = client.post("/api/encounters", json=body).json()["encounter_id"]
        items = client.get(f"/api/encounters/{eid}/checkpoint1").json()["items_to_confirm"]
        ids.append([i["finding_id"] for i in items])
    assert ids[0] == ids[1]


def test_dotenv_loader_respects_existing_environment(monkeypatch, tmp_path):
    from src.common.settings import load_dotenv

    monkeypatch.delenv("MEDAGENTS_SKIP_DOTENV")
    monkeypatch.setenv("MEDAGENTS_T_KEEP", "env")
    monkeypatch.delenv("MEDAGENTS_T_NEW", raising=False)
    env = tmp_path / ".env"
    env.write_text('# c\nMEDAGENTS_T_KEEP=file\nexport MEDAGENTS_T_NEW="x y"  \n', encoding="utf-8")
    assert load_dotenv(env) == ["MEDAGENTS_T_NEW"]
    import os

    assert os.environ["MEDAGENTS_T_KEEP"] == "env"
    assert os.environ["MEDAGENTS_T_NEW"] == "x y"
    monkeypatch.delenv("MEDAGENTS_T_NEW")
