"""Unit and replay tests for the state machine orchestrator.

Owner: Kusuma (Control, screen and measurement).
Docs: docs/09-orchestrator.md section 8 & docs/team/kusuma.md Phase 1 task 1.
"""

from pathlib import Path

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
from src.reasoning.kb import KB
from src.verifiers.kb_link_checker import KBLinkChecker
from src.verifiers.lab_interpreter import LabInterpreter
from src.verifiers.mnm_checker import MNMChecker

KB_PATH = Path(__file__).resolve().parents[2] / "kb"


def setup_test_encounter(clock, id_factory):
    ctx = PatientContext(
        age=32,
        sex="male",
        region="south_india",
        season="monsoon",
        setting="OPD",
        presenting_complaint="acute_fever",
        illness_day=4,
        occupation="paddy field work",
    )
    storage = CaseGraphStorage("enc-replay-01", ctx)

    # Initial findings
    f_retro = Finding(
        id="f-02",
        encounter_id="enc-replay-01",
        kind="symptom",
        code=Concept(system="SNOMED-CT", code="426000000", display="Retro-orbital pain"),
        assertion="present",
        trust_tier=TrustTier.T1,
        provenance=Provenance(
            source_id="s1", source_type="transcript", extractor="ex@1", method="rules"
        ),
        confirmation=Confirmation(status="confirmed"),
    )
    f_platelets = Finding(
        id="f-07",
        encounter_id="enc-replay-01",
        kind="lab",
        code=Concept(system="SNOMED-CT", code="267036007", display="Thrombocytopenia"),
        value=85.0,
        unit="10*3/uL",
        finding_group="cbc_dengue_pattern",
        assertion="present",
        trust_tier=TrustTier.T4,
        provenance=Provenance(
            source_id="s1", source_type="lab_pdf", extractor="ex@1", method="ocr"
        ),
        confirmation=Confirmation(status="confirmed"),
    )
    storage.findings[f_retro.id] = f_retro
    storage.findings[f_platelets.id] = f_platelets

    kb = KB.load(str(KB_PATH))
    verifiers = [KBLinkChecker(), LabInterpreter(), MNMChecker()]

    def graph_factory(component: str):
        return GraphClient(component, "0.1.0", "enc-replay-01", storage, clock, id_factory)

    deps = Deps(
        graph_factory=graph_factory,
        kb=kb,
        verifiers=verifiers,
        clock=clock,
        id_factory=id_factory,
        max_rounds=2,
    )
    run = Run(run_id="run-01", encounter_id="enc-replay-01", state=State.INTAKE)
    return run, deps, storage


def test_orchestrator_end_to_end_loop():
    clock = FixedClock("2026-11-14T10:00:00Z")
    id_factory = SequentialIdFactory()
    run, deps, storage = setup_test_encounter(clock, id_factory)

    # Run state transitions until paused at Checkpoint 2
    max_steps = 25
    steps_taken = 0
    while run.state != State.WAIT_FOR_CLINICIAN and steps_taken < max_steps:
        run = step(run, deps)
        steps_taken += 1

    # Enter pause at checkpoint 2
    run = step(run, deps)
    assert run.state == State.WAIT_FOR_CLINICIAN
    assert run.paused_reason == "checkpoint_2"
    assert len(run.recommendations) > 0

    client = deps.graph_factory("orchestrator")
    view = client.view()
    top_hyps = view.top_hypotheses(k=3)
    assert len(top_hyps) > 0
    # Dengue should lead given retro-orbital pain + thrombocytopenia
    assert top_hyps[0].name == "Dengue"


def test_deterministic_replay():
    """Kusuma Replay Test: Two runs with same inputs and clock yield identical event logs."""
    # Run 1
    clock1 = FixedClock("2026-11-14T10:00:00Z")
    id1 = SequentialIdFactory()
    run1, deps1, storage1 = setup_test_encounter(clock1, id1)
    while run1.state != State.WAIT_FOR_CLINICIAN:
        run1 = step(run1, deps1)

    # Run 2
    clock2 = FixedClock("2026-11-14T10:00:00Z")
    id2 = SequentialIdFactory()
    run2, deps2, storage2 = setup_test_encounter(clock2, id2)
    while run2.state != State.WAIT_FOR_CLINICIAN:
        run2 = step(run2, deps2)

    events1 = [e.model_dump() for e in storage1.events]
    events2 = [e.model_dump() for e in storage2.events]

    assert len(events1) == len(events2)
    assert events1 == events2  # Exact deterministic replay match!
