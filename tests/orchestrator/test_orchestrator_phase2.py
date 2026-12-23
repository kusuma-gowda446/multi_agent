"""Unit and integration tests for Phase 2 Orchestrator with LLM proposer and devil's advocate.

Owner: Kusuma (Control, screen and measurement).
"""

from src.common.clock import FixedClock, SequentialIdFactory
from src.common.models import (
    Concept,
    Confirmation,
    Finding,
    PatientContext,
    Provenance,
)
from src.common.types import State, TrustTier
from src.graph.client import CaseGraphStorage, GraphClient
from src.orchestrator.engine import Deps, Run, step
from src.reasoning.corpus import GuidelineCorpus
from src.reasoning.kb import KB
from src.verifiers.citation_judge import CitationEntailmentJudge
from src.verifiers.kb_link_checker import KBLinkChecker
from src.verifiers.lab_interpreter import LabInterpreter
from src.verifiers.mnm_checker import MNMChecker
from src.verifiers.timeline_checker import TimelineChecker
from tests.fakes.fake_llm import FakeLLMClient


def test_orchestrator_phase2_llm_proposer_and_budget(tmp_path):
    clock = FixedClock("2026-10-15T10:00:00Z")
    id_factory = SequentialIdFactory()
    encounter_id = "enc-orch-p2-1"

    ctx = PatientContext(
        age=28,
        sex="male",
        region="south_india",
        season="monsoon",
        setting="OPD",
        presenting_complaint="acute_fever",
        illness_day=3,
    )
    storage = CaseGraphStorage(encounter_id=encounter_id, context=ctx)

    def graph_factory(role: str) -> GraphClient:
        return GraphClient(
            role,
            "0.1.0",
            encounter_id,
            storage,
            clock,
            id_factory,
        )

    # Ingest patient context and findings
    client = graph_factory("ingestion")
    client.add_finding(
        Finding(
            id="f-fever",
            encounter_id=encounter_id,
            kind="symptom",
            code=Concept(system="SNOMED-CT", code="386661006", display="Fever"),
            assertion="present",
            trust_tier=TrustTier.T1,
            provenance=Provenance(
                source_id="s1", source_type="clinical_note", extractor="ex@1", method="rules"
            ),
            confirmation=Confirmation(status="confirmed"),
        )
    )
    client.add_finding(
        Finding(
            id="f-platelets",
            encounter_id=encounter_id,
            kind="lab",
            code=Concept(system="LOINC", code="777-3", display="Platelets"),
            assertion="present",
            value=85000,
            unit="/uL",
            trust_tier=TrustTier.T1,
            provenance=Provenance(
                source_id="s1", source_type="lab_lis", extractor="lis@1", method="field_mapping"
            ),
            confirmation=Confirmation(status="confirmed"),
        )
    )

    kb = KB.load("kb")
    corpus = GuidelineCorpus.load("corpus/fever_guidelines.yaml")
    llm = FakeLLMClient(tmp_path)

    verifiers = [
        KBLinkChecker(),
        LabInterpreter(),
        MNMChecker(),
        TimelineChecker(),
        CitationEntailmentJudge(corpus=corpus, llm=llm),
    ]

    deps = Deps(
        graph_factory=graph_factory,
        kb=kb,
        verifiers=verifiers,
        clock=clock,
        id_factory=id_factory,
        llm=llm,
        max_rounds=2,
    )

    run = Run(run_id="run-p2-1", encounter_id=encounter_id)
    initial_tokens = run.budget.tokens_left
    initial_time = run.budget.time_seconds_left

    # Run loop until paused or closed
    max_steps = 30
    steps_taken = 0
    while run.state != State.CLOSED and steps_taken < max_steps:
        if run.state == State.WAIT_FOR_CLINICIAN:
            run.paused_reason = "checkpoint_2_cleared"
        run = step(run, deps)
        steps_taken += 1

    assert run.state == State.CLOSED
    # Budget was decremented for LLM usage
    assert run.budget.tokens_left < initial_tokens
    assert run.budget.time_seconds_left <= initial_time

    # Hypotheses include both KB/MNM and LLM candidates
    view = graph_factory("orchestrator").view()
    hyp_names = [h.name for h in view.hypotheses]
    assert "Dengue" in hyp_names
    assert "Chikungunya" in hyp_names  # LLM candidate, unscored (no KB prior)
    chik = next(h for h in view.hypotheses if h.name == "Chikungunya")
    assert chik.origin == ["LLM"] and chik.p_calibrated is None
    assert "ProposerOutput" in llm.calls
    assert len(view.claims) > 0
    assert len(run.top_history) >= 1
    assert len(run.recommendations) > 0


def test_budget_exhaustion_does_not_loop_in_plan():
    clock = FixedClock("2026-10-15T10:00:00Z")
    id_factory = SequentialIdFactory()
    encounter_id = "enc-orch-budget-0"
    ctx = PatientContext(
        age=32,
        sex="male",
        region="south_india",
        season="monsoon",
        setting="OPD",
        presenting_complaint="acute_fever",
        illness_day=4,
    )
    storage = CaseGraphStorage(encounter_id=encounter_id, context=ctx)
    gc = GraphClient("ingestion", "0.1.0", encounter_id, storage, clock, id_factory)
    gc.add_finding(
        Finding(
            id="f-retro",
            encounter_id=encounter_id,
            kind="symptom",
            code=Concept(system="SNOMED-CT", code="426000000", display="Retro-orbital pain"),
            assertion="present",
            trust_tier=TrustTier.T1,
            provenance=Provenance(
                source_id="s1", source_type="clinical_note", extractor="ex@1", method="rules"
            ),
            confirmation=Confirmation(status="confirmed"),
        )
    )
    deps = Deps(
        graph_factory=lambda role: GraphClient(
            role, "0.1.0", encounter_id, storage, clock, id_factory
        ),
        kb=KB.load("kb"),
        verifiers=[KBLinkChecker(), LabInterpreter(), MNMChecker()],
        clock=clock,
        id_factory=id_factory,
        max_rounds=2,
    )
    run = Run(run_id="run-b0", encounter_id=encounter_id, state=State.GENERATE)
    run = step(run, deps)  # GENERATE populates KB/MNM hypotheses
    assert run.state == State.VERIFY
    run.budget.time_seconds_left = 0.0

    for _ in range(20):
        if run.state == State.WAIT_FOR_CLINICIAN and run.paused_reason == "checkpoint_2":
            break
        run = step(run, deps)

    assert run.partial is True
    assert run.state == State.WAIT_FOR_CLINICIAN
    assert run.paused_reason == "checkpoint_2"
    assert len(run.recommendations) > 0
    assert any(
        h.p_calibrated is not None for h in deps.graph_factory("orchestrator").view().hypotheses
    )
