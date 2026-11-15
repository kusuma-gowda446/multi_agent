"""Automated test verifying that the scoring engine reproduces the worked example numbers.

Single source of truth: eval/golden/worked-example.json
Docs: docs/07-reasoning-and-scoring.md Part C & eval/golden/worked-example.json.
"""

import json
from pathlib import Path

import pytest

from src.common.clock import FixedClock, SequentialIdFactory
from src.common.models import (
    Claim,
    Concept,
    Confirmation,
    Finding,
    Hypothesis,
    PatientContext,
    Provenance,
    Verdict,
    hypothesis_id,
)
from src.common.types import ClaimType, TrustTier, VerdictResult
from src.graph.client import CaseGraphStorage, GraphClient
from src.reasoning.kb import KB
from src.reasoning.score import score
from src.verifiers.kb_link_checker import KBLinkChecker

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

    # Verdicts come from the real KB Link Checker, one per (finding, hypothesis) pair.
    # A verdict for one hypothesis is never reused for another.
    storage = CaseGraphStorage("enc-01", context)
    for f in findings:
        storage.findings[f.id] = f
    checker = KBLinkChecker()
    expected = {s_["hypothesis"]: s_["expected_p_raw"] for s_ in case["rounds"][0]["scoring"]}

    for name, expected_p in expected.items():
        h = Hypothesis(
            id=hypothesis_id(name),
            encounter_id="enc-01",
            name=name,
            origin=["KB"],
            must_not_miss=False,
        )
        storage.hypotheses[h.id] = h
        view = GraphClient(
            "test_harness", "1", "enc-01", storage, FixedClock(), SequentialIdFactory()
        ).view()
        verdicts = {}
        for f in findings:
            claim = Claim(
                claim_id=f"c-{f.id}-{h.id}",
                encounter_id="enc-01",
                type=ClaimType.FINDING_DISEASE_LINK,
                finding_id=f.id,
                hypothesis_id=h.id,
                proposed_by="generator@kb-lookup",
            )
            verdicts[(f.id, h.id)] = checker.verify(claim, view, kb)

        res = score(h, findings, verdicts, kb, context)
        assert res is not None
        assert pytest.approx(expected_p, abs=golden_data["tolerance"]) == res.p_raw, name


def test_combined_pattern_needs_every_member(kb):
    """Thrombocytopenia alone must not earn the combined CBC-pattern LR (07 B3)."""
    context = PatientContext(
        age=32,
        sex="male",
        region="south_india",
        season="monsoon",
        setting="OPD",
        presenting_complaint="acute_fever",
        illness_day=4,
    )
    f = Finding(
        id="f-plt",
        encounter_id="enc-01",
        kind="lab",
        code=Concept(system="LOINC", code="777-3", display="Platelets"),
        value=60.0,
        unit="10*3/uL",
        interpretation="low",
        assertion="present",
        trust_tier=TrustTier.T2,
        provenance=Provenance(
            source_id="s", source_type="lab_lis", extractor="x", method="field_mapping"
        ),
        confirmation=Confirmation(status="not_required"),
    )
    h = Hypothesis(
        id="h-dengue", encounter_id="enc-01", name="Dengue", origin=["KB"], must_not_miss=False
    )
    v = Verdict(
        verdict_id="v1",
        claim_id="c1",
        result=VerdictResult.SUPPORT,
        deterministic=True,
        verifier="kb",
        reason="r",
    )
    res = score(h, [f], {(f.id, h.id): v}, kb, context)
    assert res is not None
    assert [t.lr for t in res.lr_trail] == [3.0]  # single thrombocytopenia LR, not 4.0


def test_normal_lab_is_evidence_against_not_for(kb):
    """A normal creatinine must lower leptospirosis (LR-), never count as elevated."""
    f = Finding(
        id="f-cr",
        encounter_id="enc-01",
        kind="lab",
        code=Concept(system="LOINC", code="2160-0", display="Creatinine"),
        value=1.0,
        unit="mg/dL",
        interpretation="normal",
        assertion="present",
        trust_tier=TrustTier.T2,
        provenance=Provenance(
            source_id="s", source_type="lab_lis", extractor="x", method="field_mapping"
        ),
        confirmation=Confirmation(status="not_required"),
    )
    link = kb.find_link("Leptospirosis", f)
    assert link is not None and link.evidence.present is False
    assert link.lr == 0.7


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
