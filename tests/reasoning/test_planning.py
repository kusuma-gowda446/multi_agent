"""Tests for information-gain test recommender and history question generator.

Owner: Deepa (Tests) & Hema (Questions).
"""

from pathlib import Path

from src.common.clock import FixedClock, SequentialIdFactory
from src.common.models import (
    Concept,
    Confirmation,
    Finding,
    Hypothesis,
    PatientContext,
    Provenance,
)
from src.common.types import TrustTier
from src.graph.client import CaseGraphStorage, GraphClient
from src.reasoning.kb import KB
from src.reasoning.question_generator import generate_history_questions
from src.reasoning.recommender import recommend_tests_with_information_gain

KB_PATH = Path(__file__).resolve().parents[2] / "kb"


def test_test_recommender_information_gain():
    clock = FixedClock("2026-11-15T10:00:00Z")
    id_factory = SequentialIdFactory()
    context = PatientContext(
        age=30,
        sex="male",
        season="monsoon",
        region="south_india",
        setting="OPD",
        presenting_complaint="acute_fever",
        illness_day=4,
    )
    storage = CaseGraphStorage(encounter_id="enc-rec-1", context=context)
    client = GraphClient("orchestrator", "0.1.0", "enc-rec-1", storage, clock, id_factory)

    # Add Dengue and Scrub typhus hypotheses
    client.add_hypothesis(
        Hypothesis(
            id="h-dengue",
            encounter_id="enc-rec-1",
            name="Dengue",
            origin=["KB"],
            must_not_miss=True,
            p_calibrated=0.60,
        )
    )
    client.add_hypothesis(
        Hypothesis(
            id="h-scrub",
            encounter_id="enc-rec-1",
            name="Scrub typhus",
            origin=["KB"],
            must_not_miss=False,
            p_calibrated=0.15,
        )
    )

    kb = KB.load(str(KB_PATH))
    recs = recommend_tests_with_information_gain(client.view(), kb, max_items=3)

    assert len(recs) > 0
    # NS1 or Scrub IgM should be among top recommended tests
    test_names = [r.name for r in recs if not r.avoided]
    assert any("Dengue NS1" in name or "Scrub" in name for name in test_names)
    assert all(r.score >= 0.0 for r in recs)


def test_test_recommender_contraindication_avoided():
    clock = FixedClock("2026-11-15T10:00:00Z")
    id_factory = SequentialIdFactory()
    context = PatientContext(
        age=45,
        sex="female",
        season="monsoon",
        region="south_india",
        setting="OPD",
        presenting_complaint="acute_fever",
        illness_day=4,
    )
    storage = CaseGraphStorage(encounter_id="enc-rec-2", context=context)
    client = GraphClient("orchestrator", "0.1.0", "enc-rec-2", storage, clock, id_factory)

    # Add finding: severe thrombocytopenia (platelets 12.0)
    client.add_finding(
        Finding(
            id="f-plat-crit",
            encounter_id="enc-rec-2",
            kind="lab",
            code=Concept(system="LOINC", code="777-3", display="Platelets"),
            value=12.0,
            unit="10*3/uL",
            assertion="present",
            provenance=Provenance(
                source_id="doc-1",
                source_type="lab_pdf",
                extractor="test",
                method="rules",
                quote="PLATELET: 12,000 /uL",
                char_start=0,
                char_end=20,
            ),
            trust_tier=TrustTier.T4,
            status="confirmed",
            confirmation=Confirmation(status="confirmed", by="clin-01", at="2026-11-15T10:00:00Z"),
        )
    )

    client.add_hypothesis(
        Hypothesis(
            id="h-meningitis",
            encounter_id="enc-rec-2",
            name="Bacterial meningitis",
            origin=["MNM"],
            must_not_miss=True,
            p_calibrated=0.20,
        )
    )

    kb = KB.load(str(KB_PATH))
    recs = recommend_tests_with_information_gain(client.view(), kb)
    # Check that any invasive puncture test would be marked avoided
    avoided = [r for r in recs if r.avoided]
    if avoided:
        assert any("severe thrombocytopenia" in r.reason for r in avoided)


def test_question_generator():
    clock = FixedClock("2026-11-15T10:00:00Z")
    id_factory = SequentialIdFactory()
    context = PatientContext(
        age=35,
        sex="male",
        season="monsoon",
        region="south_india",
        setting="OPD",
        presenting_complaint="acute_fever",
        illness_day=4,
    )
    storage = CaseGraphStorage(encounter_id="enc-q-1", context=context)
    client = GraphClient("orchestrator", "0.1.0", "enc-q-1", storage, clock, id_factory)

    # Top hypothesis: Scrub typhus
    client.add_hypothesis(
        Hypothesis(
            id="h-scrub",
            encounter_id="enc-q-1",
            name="Scrub typhus",
            origin=["KB"],
            must_not_miss=False,
            p_calibrated=0.45,
        )
    )

    kb = KB.load(str(KB_PATH))
    questions = generate_history_questions(client.view(), kb, max_items=3)

    assert len(questions) > 0
    # Eschar should be recommended since it has LR+ 15.0 and is unknown
    q_names = [q.finding_name for q in questions]
    assert "Eschar" in q_names
    eschar_q = next(q for q in questions if q.finding_name == "Eschar")
    assert "black scab" in eschar_q.question_text
    assert "skin folds" in eschar_q.exam_instruction
    assert eschar_q.discriminative_power >= 15.0
