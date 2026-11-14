"""Automated test verifying that the scoring engine reproduces the worked example numbers.

Single source of truth: eval/golden/worked-example.json
Docs: docs/07-reasoning-and-scoring.md Part C & eval/golden/worked-example.json.
"""

import json
from pathlib import Path

import pytest

from src.common.models import (
    Concept,
    Confirmation,
    Finding,
    Hypothesis,
    PatientContext,
    Provenance,
    Verdict,
)
from src.common.types import Band, TrustTier, VerdictResult
from src.reasoning.kb import KB
from src.reasoning.score import band, calibrate, score

GOLDEN_PATH = Path(__file__).resolve().parents[2] / "eval" / "golden" / "worked-example.json"
KB_PATH = Path(__file__).resolve().parents[2] / "kb"


@pytest.fixture
def golden_data():
    with open(GOLDEN_PATH) as f:
        return json.load(f)


@pytest.fixture
def kb():
    return KB.load(str(KB_PATH))


def test_reproduce_worked_example_round_1(golden_data, kb):
    """Deepa & Kusuma Golden Test: Assert round 1 scoring exactly matches worked-example.json."""
    case = golden_data["cases"][0]
    ctx_data = case["context"]
    context = PatientContext(
        age=ctx_data["age"],
        sex=ctx_data["sex"],
        region=ctx_data["region"],
        season=ctx_data["season"],
        setting=ctx_data["setting"],
        presenting_complaint=ctx_data["presenting_complaint"],
        illness_day=ctx_data["illness_day"],
        occupation=ctx_data["occupation"],
    )

    # Findings from worked example
    # f-02: retro-orbital pain (present, T1)
    # f-03: myalgia (present, T1)
    # f-06: paddy field work (present, T1)
    # f-07: platelets 85 (present, T4)
    # f-08: wbc 3.2 (present, T4)
    # f-10: rash, neck stiffness, jaundice (absent, T1)
    findings = [
        Finding(
            id="f-02",
            encounter_id="enc-01",
            kind="symptom",
            code=Concept(system="SNOMED-CT", code="426000000", display="Retro-orbital pain"),
            assertion="present",
            trust_tier=TrustTier.T1,
            provenance=Provenance(
                source_id="s1", source_type="transcript", extractor="ex@1", method="rules"
            ),
            confirmation=Confirmation(status="confirmed"),
        ),
        Finding(
            id="f-03",
            encounter_id="enc-01",
            kind="symptom",
            code=Concept(system="SNOMED-CT", code="68962001", display="Myalgia"),
            assertion="present",
            trust_tier=TrustTier.T1,
            provenance=Provenance(
                source_id="s1", source_type="transcript", extractor="ex@1", method="rules"
            ),
            confirmation=Confirmation(status="confirmed"),
        ),
        Finding(
            id="f-06",
            encounter_id="enc-01",
            kind="exposure",
            code=Concept(system="SNOMED-CT", code="224363007", display="Paddy field work"),
            assertion="present",
            trust_tier=TrustTier.T1,
            provenance=Provenance(
                source_id="s1", source_type="transcript", extractor="ex@1", method="rules"
            ),
            confirmation=Confirmation(status="confirmed"),
        ),
        Finding(
            id="f-07",
            encounter_id="enc-01",
            kind="lab",
            code=Concept(system="SNOMED-CT", code="267036007", display="Thrombocytopenia"),
            finding_group="cbc_dengue_pattern",
            assertion="present",
            trust_tier=TrustTier.T4,
            provenance=Provenance(
                source_id="s1", source_type="lab_pdf", extractor="ex@1", method="ocr"
            ),
            confirmation=Confirmation(status="confirmed"),
        ),
        Finding(
            id="f-08",
            encounter_id="enc-01",
            kind="lab",
            code=Concept(system="SNOMED-CT", code="84828003", display="Leukopenia"),
            finding_group="cbc_dengue_pattern",
            assertion="present",
            trust_tier=TrustTier.T4,
            provenance=Provenance(
                source_id="s1", source_type="lab_pdf", extractor="ex@1", method="ocr"
            ),
            confirmation=Confirmation(status="confirmed"),
        ),
        Finding(
            id="f-10",
            encounter_id="enc-01",
            kind="sign",
            code=Concept(system="SNOMED-CT", code="18165001", display="Jaundice"),
            assertion="absent",
            trust_tier=TrustTier.T1,
            provenance=Provenance(
                source_id="s1", source_type="exam_form", extractor="ex@1", method="rules"
            ),
            confirmation=Confirmation(status="confirmed"),
        ),
    ]

    # Verified verdicts
    verdicts_by_finding = {
        "f-02": Verdict(
            verdict_id="v-01",
            claim_id="c-01",
            result=VerdictResult.SUPPORT,
            kb_entry="lr-0044",
            deterministic=True,
            verifier="kb@1",
            reason="retro-orbital pain",
        ),
        "f-03": Verdict(
            verdict_id="v-02",
            claim_id="c-02",
            result=VerdictResult.SUPPORT,
            kb_entry="lr-0052",
            deterministic=True,
            verifier="kb@1",
            reason="myalgia",
        ),
        "f-06": Verdict(
            verdict_id="v-03",
            claim_id="c-03",
            result=VerdictResult.SUPPORT,
            kb_entry="lr-0051",
            deterministic=True,
            verifier="kb@1",
            reason="field work",
        ),
        "f-07": Verdict(
            verdict_id="v-04",
            claim_id="c-04",
            result=VerdictResult.SUPPORT,
            kb_entry="lr-0041",
            deterministic=True,
            verifier="kb@1",
            reason="cbc group",
        ),
        "f-08": Verdict(
            verdict_id="v-05",
            claim_id="c-05",
            result=VerdictResult.SUPPORT,
            kb_entry="lr-0041",
            deterministic=True,
            verifier="kb@1",
            reason="cbc group",
        ),
        "f-10": Verdict(
            verdict_id="v-06",
            claim_id="c-06",
            result=VerdictResult.REFUTE,
            kb_entry="lr-0053",
            deterministic=True,
            verifier="kb@1",
            reason="jaundice absent (LR-)",
        ),
    }

    # 1. Test Dengue scoring
    h_dengue = Hypothesis(
        id="h-dengue",
        encounter_id="enc-01",
        name="Dengue",
        origin=["KB", "MNM"],
        must_not_miss=True,
    )
    res_dengue = score(h_dengue, findings, verdicts_by_finding, kb, context)
    assert res_dengue is not None
    assert res_dengue.prior == 0.20
    # Expected p_raw = 0.600
    assert pytest.approx(0.600, abs=1e-3) == res_dengue.p_raw
    assert band(calibrate(res_dengue.p_raw)) == Band.HIGH

    # 2. Test Leptospirosis scoring
    h_lepto = Hypothesis(
        id="h-lepto",
        encounter_id="enc-01",
        name="Leptospirosis",
        origin=["KB"],
        must_not_miss=False,
    )
    res_lepto = score(h_lepto, findings, verdicts_by_finding, kb, context)
    assert res_lepto is not None
    assert res_lepto.prior == 0.04
    # Expected p_raw = 0.080
    assert pytest.approx(0.080, abs=1e-3) == res_lepto.p_raw
    assert band(calibrate(res_lepto.p_raw)) == Band.LOW

    # 3. Test Scrub Typhus scoring
    h_scrub = Hypothesis(
        id="h-scrub",
        encounter_id="enc-01",
        name="Scrub typhus",
        origin=["KB"],
        must_not_miss=False,
    )
    res_scrub = score(h_scrub, findings, verdicts_by_finding, kb, context)
    assert res_scrub is not None
    assert res_scrub.prior == 0.06
    # Expected p_raw = 0.147
    assert pytest.approx(0.147, abs=1e-3) == res_scrub.p_raw
    assert band(calibrate(res_scrub.p_raw)) == Band.MODERATE


def test_unconfirmed_finding_does_not_move_score(kb):
    """Safety Rule 3: Unconfirmed (T6) findings must never alter probability."""
    context = PatientContext(
        age=32,
        sex="male",
        region="south_india",
        season="monsoon",
        setting="OPD",
        presenting_complaint="acute_fever",
        illness_day=4,
    )
    # T6 finding
    unconfirmed = [
        Finding(
            id="f-unconfirmed",
            encounter_id="enc-01",
            kind="symptom",
            code=Concept(system="SNOMED-CT", code="426000000", display="Retro-orbital pain"),
            assertion="present",
            trust_tier=TrustTier.T6,  # T6 should be ignored
            provenance=Provenance(
                source_id="s1", source_type="transcript", extractor="ex@1", method="llm"
            ),
            confirmation=Confirmation(status="pending"),
        )
    ]
    verdicts = {
        "f-unconfirmed": Verdict(
            verdict_id="v-99",
            claim_id="c-99",
            result=VerdictResult.SUPPORT,
            kb_entry="lr-0044",
            deterministic=True,
            verifier="kb@1",
            reason="retro-orbital",
        )
    }
    h = Hypothesis(
        id="h-dengue", encounter_id="enc-01", name="Dengue", origin=["KB"], must_not_miss=True
    )
    res = score(h, unconfirmed, verdicts, kb, context)
    assert res is not None
    # With no confirmed findings, p_raw remains equal to prior (0.20)
    assert pytest.approx(0.20, abs=1e-3) == res.p_raw
