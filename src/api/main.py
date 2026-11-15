"""FastAPI backend for the clinician screen: intake, checkpoint 1, analysis, checkpoint 2.

Owner: Kusuma (Control, screen and measurement).
Docs: docs/10-output-and-clinician.md, docs/09-orchestrator.md, docs/DEMO.md.

Run:  uvicorn src.api.main:app --reload   then open http://127.0.0.1:8000/ui

State is in memory (one process, demo only). Data entered here must be synthetic unless
the deployment is inside the hospital trust boundary (docs/03).
"""

import json
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse
from pydantic import BaseModel, Field

from src.common.clock import SequentialIdFactory, SystemClock, UuidFactory
from src.common.errors import ImplausibleValue, LLMUnavailable
from src.common.llm import LLMClient
from src.common.models import PatientContext
from src.common.settings import load_dotenv
from src.common.types import ClaimType, State, TrustTier, VerdictResult
from src.graph.client import CaseGraphStorage, GraphClient
from src.ingestion.extract import extract_findings_from_text
from src.ingestion.lab_pdf import parse_lab_text_report
from src.ingestion.vitals import VitalsForm, findings_from_vitals
from src.orchestrator.engine import Deps, Run, step
from src.reasoning.corpus import GuidelineCorpus
from src.reasoning.kb import KB
from src.verifiers.citation_judge import CitationEntailmentJudge
from src.verifiers.contradiction_detector import NarrativeContradictionDetector
from src.verifiers.kb_link_checker import KBLinkChecker
from src.verifiers.lab_interpreter import LabInterpreter
from src.verifiers.medication_checker import MedicationChecker
from src.verifiers.mnm_checker import MNMChecker
from src.verifiers.timeline_checker import TimelineChecker

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")  # .env settings, unless already set in the environment
app = FastAPI(title="MedAgents Clinician API", version="0.2.0")

# In-memory session stores (demo: one process, lost on restart)
_STORAGES: dict[str, CaseGraphStorage] = {}
_RUNS: dict[str, Run] = {}
_DECISIONS: dict[str, dict[str, Any]] = {}
_KB: KB | None = None
_LLM: LLMClient | None = None
_LLM_STATUS: dict[str, Any] = {"mode": "off", "warnings": [], "error": None}
_CLOCK = SystemClock()
_IDS = UuidFactory()
# Per-encounter sequential ids: the same case yields the same finding and claim ids, so the
# LLM inputs are identical and recorded responses replay exactly (docs/DEMO.md, replay).
_ENC_IDS: dict[str, SequentialIdFactory] = {}


def _ids(encounter_id: str) -> SequentialIdFactory:
    return _ENC_IDS.setdefault(encounter_id, SequentialIdFactory())


def get_kb() -> KB:
    global _KB
    if _KB is None:
        _KB = KB.load(str(ROOT / "kb"))
    return _KB


def get_llm() -> LLMClient | None:
    """LLM client from environment (MEDAGENTS_LLM_MODE), built once. None = KB-only."""
    global _LLM
    if _LLM is None and _LLM_STATUS["mode"] == "off" and _LLM_STATUS["error"] is None:
        try:
            _LLM = LLMClient.from_env(clock=_CLOCK)
            if _LLM is not None:
                _LLM.prompts_dir = ROOT / "prompts"
                _LLM_STATUS["mode"] = "replay" if _LLM.replay_mode else "live"
                _LLM_STATUS["warnings"] = _LLM.check_configuration()
                _LLM_STATUS["models"] = {r: c.model for r, c in _LLM.backends.items()}
        except LLMUnavailable as err:
            _LLM_STATUS["error"] = str(err)
    return _LLM


def _deps(encounter_id: str) -> Deps:
    storage = _STORAGES[encounter_id]
    llm = get_llm()
    verifiers: list[Any] = [
        KBLinkChecker(),
        LabInterpreter(),
        MedicationChecker(),
        TimelineChecker(),
        MNMChecker(),
        NarrativeContradictionDetector(),
    ]
    if llm is not None:
        corpus = GuidelineCorpus.load(str(ROOT / "corpus" / "fever_guidelines.yaml"))
        verifiers.append(CitationEntailmentJudge(corpus=corpus, llm=llm))
    return Deps(
        graph_factory=lambda role: GraphClient(
            role, "0.2.0", encounter_id, storage, _CLOCK, _ids(encounter_id)
        ),
        kb=get_kb(),
        verifiers=verifiers,
        clock=_CLOCK,
        id_factory=_ids(encounter_id),
        llm=llm,
        max_rounds=2,
        calibration_map=None,  # no tuning set yet: show uncalibrated (docs/07 B5)
    )


def _advance(encounter_id: str, max_steps: int = 80) -> Run:
    """Run the state machine until it pauses at a checkpoint or closes."""
    run = _RUNS[encounter_id]
    deps = _deps(encounter_id)
    for _ in range(max_steps):
        if run.state == State.CLOSED:
            break
        if run.state == State.CONFIRM and run.paused_reason == "checkpoint_1":
            break
        if run.state == State.WAIT_FOR_CLINICIAN and run.paused_reason == "checkpoint_2":
            break
        run = step(run, deps)
    _RUNS[encounter_id] = run
    return run


# ---------------------------------------------------------------------- models


class EncounterCreate(BaseModel):
    context: PatientContext
    clinical_note: str = ""
    lab_text: str = ""
    vitals: VitalsForm = Field(default_factory=VitalsForm)
    synthetic_data_confirmed: bool = False


class ClinicianScreenPayload(BaseModel):
    encounter_id: str
    run_state: State
    patient: dict[str, Any]
    escalation_banner: str | None = None
    escalations: list[str] = Field(default_factory=list)
    must_not_miss: list[dict[str, Any]]
    differential: list[dict[str, Any]]
    unscored: list[dict[str, Any]]
    next_steps: list[dict[str, Any]]
    questions: list[dict[str, Any]] = Field(default_factory=list)
    findings: list[dict[str, Any]] = Field(default_factory=list)
    data_warnings: list[str]
    system: dict[str, Any] = Field(default_factory=dict)
    decision: dict[str, Any] | None = None


class Checkpoint1Item(BaseModel):
    finding_id: str
    display: str
    assertion: str
    value: float | str | None = None
    unit: str | None = None
    interpretation: str | None = None
    source_type: str
    quote: str | None = None
    confidence: float
    trust_tier: str
    confirmation_status: str


class Checkpoint1ScreenPayload(BaseModel):
    encounter_id: str
    items_to_confirm: list[Checkpoint1Item]
    has_critical_values: bool
    critical_summary: list[str]


class Checkpoint1Decision(BaseModel):
    finding_id: str
    action: str  # "confirm" | "edit" | "reject"
    edited_value: float | str | None = None
    edited_assertion: str | None = None
    clinician_id: str = "clinician-opd-01"


class Checkpoint1Submission(BaseModel):
    encounter_id: str
    decisions: list[Checkpoint1Decision]


class RuleOut(BaseModel):
    reason: str = Field(min_length=3)
    clinician_id: str = "clinician-opd-01"


class Checkpoint2Decision(BaseModel):
    action: Literal["accept", "modify", "reject"]
    reason_code: Literal[
        "clinical_judgement",
        "data_wrong",
        "missing_context",
        "test_unavailable",
        "patient_preference",
        "kb_error",
        "system_error",
        "other",
    ]
    note: str = ""
    clinician_id: str = "clinician-opd-01"


# ---------------------------------------------------------------------- endpoints


@app.get("/", include_in_schema=False)
def root() -> RedirectResponse:
    return RedirectResponse(url="/ui")


@app.get("/api/health")
def health():
    get_llm()
    return {
        "status": "ok",
        "version": app.version,
        "kb_version": get_kb().version,
        "llm": _LLM_STATUS,
        "calibration": "none (uncalibrated: no tuning set)",
    }


@app.get("/api/demo-cases")
def demo_cases():
    """Synthetic demo vignettes (eval/data/local_fever_cases.json). Not real patients."""
    path = ROOT / "eval" / "data" / "local_fever_cases.json"
    cases = json.loads(path.read_text(encoding="utf-8"))
    return [
        {
            "case_id": c["case_id"],
            "title": f"{c['age']} {c['sex']}, {c['season']}, day {c['illness_day']}",
            "context": {
                "age": c["age"],
                "sex": c["sex"],
                "region": c["region"],
                "season": c["season"],
                "setting": c["setting"],
                "presenting_complaint": c["presenting_complaint"],
                "illness_day": c["illness_day"],
            },
            "clinical_note": c["clinical_note"],
            "lab_text": c["lab_text"],
            "expected_answer": c["ground_truth"],
        }
        for c in cases
    ]


@app.post("/api/encounters")
def create_encounter(body: EncounterCreate):
    """Intake: ingest note, lab report and vitals, then run until checkpoint 1."""
    llm = get_llm()
    if llm is not None and _LLM_STATUS["warnings"] and not body.synthetic_data_confirmed:
        if any("External" in w for w in _LLM_STATUS["warnings"]):
            raise HTTPException(
                status_code=400,
                detail="An external LLM is configured: confirm the case data is synthetic.",
            )

    encounter_id = _IDS.new_id("enc")
    storage = CaseGraphStorage(encounter_id, body.context)
    _STORAGES[encounter_id] = storage
    ingest = GraphClient("ingestion", "0.2.0", encounter_id, storage, _CLOCK, _ids(encounter_id))
    rejected: list[dict[str, Any]] = []

    if body.clinical_note.strip():
        res = extract_findings_from_text(
            document_text=body.clinical_note,
            document_id=f"note-{encounter_id}",
            encounter_id=encounter_id,
            source_type="clinical_note",
            llm=llm,
            id_factory=_ids(encounter_id),
        )
        for f in res.findings:
            ingest.add_finding(f)
        rejected += res.rejected_facts
    if body.lab_text.strip():
        lab = parse_lab_text_report(
            report_text=body.lab_text,
            document_id=f"lab-{encounter_id}",
            encounter_id=encounter_id,
            id_factory=_ids(encounter_id),
        )
        for f in lab.findings:
            ingest.add_finding(f)
        rejected += [{"item": r["row"], "reason": r["reason"]} for r in lab.rejected_rows]
    try:
        for f in findings_from_vitals(
            body.vitals, encounter_id, f"vitals-{encounter_id}", _ids(encounter_id)
        ):
            ingest.add_finding(f)
    except ImplausibleValue as err:
        raise HTTPException(status_code=422, detail=str(err)) from err

    _RUNS[encounter_id] = Run(run_id=_ids(encounter_id).new_id("run"), encounter_id=encounter_id)
    run = _advance(encounter_id)
    return {
        "encounter_id": encounter_id,
        "state": run.state,
        "findings": len(storage.findings),
        "rejected": [
            {"reason": r.get("reason"), "item": str(r.get("item"))[:200]} for r in rejected
        ],
    }


@app.get("/api/encounters/{encounter_id}/checkpoint1", response_model=Checkpoint1ScreenPayload)
def get_checkpoint1_screen(encounter_id: str):
    """Items that need clinician confirmation at checkpoint 1."""
    storage = _STORAGES.get(encounter_id)
    if not storage:
        raise HTTPException(status_code=404, detail="Encounter not found")

    view = GraphClient(
        "checkpoint_1", "0.2.0", encounter_id, storage, _CLOCK, _ids(encounter_id)
    ).view()
    items = []
    critical_summary = []
    for f in view.findings:
        if f.confirmation.status == "rejected":
            continue
        is_pending = f.confirmation.status == "pending" or f.trust_tier == TrustTier.T6
        is_critical = f.interpretation in ("critical_low", "critical_high")
        if is_critical:
            critical_summary.append(
                f"CRITICAL: {f.code.display} ({f.value} {f.unit}) - {f.interpretation}"
            )
        if is_pending or is_critical:
            items.append(
                Checkpoint1Item(
                    finding_id=f.id,
                    display=f.code.display,
                    assertion=f.assertion,
                    value=f.value,
                    unit=f.unit,
                    interpretation=f.interpretation,
                    source_type=f.provenance.source_type,
                    quote=f.provenance.quote,
                    confidence=f.confidence or 1.0,
                    trust_tier=f.trust_tier.value,
                    confirmation_status=f.confirmation.status,
                )
            )
    return Checkpoint1ScreenPayload(
        encounter_id=encounter_id,
        items_to_confirm=items,
        has_critical_values=len(critical_summary) > 0,
        critical_summary=critical_summary,
    )


@app.post("/api/encounters/{encounter_id}/checkpoint1/submit")
def submit_checkpoint1_decisions(encounter_id: str, submission: Checkpoint1Submission):
    """Apply clinician decisions (confirm, edit, reject), then continue the analysis."""
    storage = _STORAGES.get(encounter_id)
    if not storage:
        raise HTTPException(status_code=404, detail="Encounter not found")
    client = GraphClient("checkpoint_1", "0.2.0", encounter_id, storage, _CLOCK, _ids(encounter_id))

    confirmed_count = 0
    rejected_count = 0
    for dec in submission.decisions:
        f = storage.findings.get(dec.finding_id)
        if not f:
            continue
        if dec.action == "confirm":
            client.confirm_finding(dec.finding_id, by=dec.clinician_id)
            confirmed_count += 1
        elif dec.action == "edit":
            edited = f.model_copy(deep=True)
            if dec.edited_value is not None:
                edited.value = dec.edited_value
            if dec.edited_assertion is not None:
                edited.assertion = dec.edited_assertion  # type: ignore[assignment]
            edited.confirmation.original_value = f.value
            client.confirm_finding(dec.finding_id, by=dec.clinician_id, edited=edited)
            confirmed_count += 1
        elif dec.action == "reject":
            f.confirmation.status = "rejected"
            f.confirmation.by = dec.clinician_id
            rejected_count += 1

    run = _RUNS.get(encounter_id)
    state = None
    if run:
        run.paused_reason = "checkpoint_1_cleared"
        if run.state == State.CONFIRM:
            state = _advance(encounter_id).state

    return {
        "status": "checkpoint_1_cleared",
        "confirmed_count": confirmed_count,
        "rejected_count": rejected_count,
        "state": state,
    }


@app.post("/api/encounters/{encounter_id}/hypotheses/{hypothesis_id}/rule-out")
def rule_out(encounter_id: str, hypothesis_id: str, body: RuleOut):
    """Clinician rules out a hypothesis with a reason (docs/07 A5)."""
    storage = _STORAGES.get(encounter_id)
    if not storage or hypothesis_id not in storage.hypotheses:
        raise HTTPException(status_code=404, detail="Encounter or hypothesis not found")
    client = GraphClient("clinician", "0.2.0", encounter_id, storage, _CLOCK, _ids(encounter_id))
    h = client.set_hypothesis_status(
        hypothesis_id, "ruled_out", f"{body.clinician_id}: {body.reason}"
    )
    return {"hypothesis_id": h.id, "status": h.status, "ruled_out_by": h.ruled_out_by}


@app.post("/api/encounters/{encounter_id}/decision")
def checkpoint2_decision(encounter_id: str, body: Checkpoint2Decision):
    """Checkpoint 2: record the clinician's decision and close the encounter."""
    run = _RUNS.get(encounter_id)
    if not run:
        raise HTTPException(status_code=404, detail="Encounter not found")
    _DECISIONS[encounter_id] = {**body.model_dump(), "at": _CLOCK.iso_now()}
    run.paused_reason = "checkpoint_2_cleared"
    run = _advance(encounter_id)
    return {"state": run.state, "decision": _DECISIONS[encounter_id]}


@app.get("/api/encounters/{encounter_id}/events")
def events(encounter_id: str, limit: int = 200):
    """The append-only event log (audit trail)."""
    storage = _STORAGES.get(encounter_id)
    if not storage:
        raise HTTPException(status_code=404, detail="Encounter not found")
    return {
        "total": len(storage.events),
        "events": [
            {
                "event_id": e.event_id,
                "at": e.at,
                "actor": e.actor,
                "type": e.type,
                "target": e.target,
            }
            for e in storage.events[-limit:]
        ],
    }


@app.get("/api/encounters/{encounter_id}/screen", response_model=ClinicianScreenPayload)
def get_clinician_screen(encounter_id: str):
    storage = _STORAGES.get(encounter_id)
    run = _RUNS.get(encounter_id)
    if not storage or not run:
        raise HTTPException(status_code=404, detail="Encounter not found")

    kb = get_kb()
    view = GraphClient(
        "orchestrator", "0.2.0", encounter_id, storage, _CLOCK, _ids(encounter_id)
    ).view()
    lr_index = {e.id: e for e in kb.likelihood_ratios()}
    verdict_index = {v.verdict_id: v for v in view.verdicts}

    # Latest red-flag verdict per must-not-miss hypothesis
    red_flags: dict[str, str] = {}
    mnm_claims = [c for c in view.claims if c.type == ClaimType.MNM_STATUS and c.hypothesis_id]
    for c in sorted(mnm_claims, key=lambda c: c.round):
        v = view.verdict_for(c.claim_id)
        if v is None:
            continue
        if v.result == VerdictResult.SUPPORT:
            red_flags[c.hypothesis_id] = v.reason
        else:
            red_flags.pop(c.hypothesis_id, None)

    mnm_items = []
    for m in kb.must_not_miss(view.context.presenting_complaint):
        h = next((h for h in view.hypotheses if h.name.lower() == m.name.lower()), None)
        if h and h.status == "ruled_out":
            status = "RULED OUT"
        elif h and h.id in red_flags:
            status = "RED FLAG"
        else:
            status = "NOT RULED OUT"
        mnm_items.append(
            {
                "name": m.name,
                "hypothesis_id": h.id if h else None,
                "status": status,
                "detail": red_flags.get(h.id) if h else None,
                "ruled_out_by": h.ruled_out_by if h else None,
                "band": h.band.value if h and h.p_calibrated is not None else "UNSCORED",
                "p": h.p_calibrated if h else None,
                "rule_out_tests": m.rule_out_tests,
                "red_flags": m.red_flag_findings,
            }
        )

    def trail(h) -> list[dict[str, Any]]:
        out = []
        for lr in h.lr_trail:
            entry = lr_index.get(lr.kb_entry)
            v = verdict_index.get(lr.verdict_id)
            out.append(
                {
                    "evidence": lr.finding_or_group,
                    "lr": lr.lr,
                    "kb_entry": lr.kb_entry,
                    "citation": entry.source.citation if entry else None,
                    "quality": entry.quality if entry else None,
                    "verifier": v.verifier if v else None,
                    "verdict_reason": v.reason if v else None,
                }
            )
        return out

    scored = [h for h in view.hypotheses if h.p_calibrated is not None]
    scored.sort(key=lambda h: h.p_calibrated or 0.0, reverse=True)
    differential = [
        {
            "id": h.id,
            "name": h.name,
            "band": h.band.value,
            "prior": h.prior,
            "p_raw": h.p_raw,
            "p_calibrated": h.p_calibrated,
            "must_not_miss": h.must_not_miss,
            "status": h.status,
            "origin": h.origin,
            "lr_trail": trail(h),
        }
        for h in scored[:10]
    ]
    unscored = [
        {
            "id": h.id,
            "name": h.name,
            "origin": h.origin,
            "rationale": h.rationale or "No KB prior: cannot be scored",
        }
        for h in view.hypotheses
        if h.p_calibrated is None and not h.must_not_miss
    ]

    findings = [
        {
            "id": f.id,
            "display": f.code.display,
            "assertion": f.assertion,
            "value": f.value,
            "unit": f.unit,
            "interpretation": f.interpretation,
            "tier": f.trust_tier.value,
            "source": f.provenance.source_type,
            "quote": f.provenance.quote,
            "status": f.confirmation.status,
            "evidence": [
                f"{ev.display}: {'present' if ev.present else 'absent'}"
                for ev in kb.evidence_for(f)
            ],
        }
        for f in view.findings
    ]

    warnings = list(run.warnings)
    warnings.append("Probabilities are UNCALIBRATED: no local tuning set exists yet (docs/07 B5)")
    warnings.append("KB numbers and citations are illustrative placeholders, not clinical values")
    if _LLM_STATUS["mode"] == "off":
        warnings.append("LLM off: candidates come from the KB and must-not-miss list only")
    if _LLM_STATUS.get("error"):
        warnings.append(f"LLM configuration error: {_LLM_STATUS['error']}")
    warnings += _LLM_STATUS.get("warnings", [])
    for f in view.findings:
        if f.trust_tier == TrustTier.T6 and f.confirmation.status != "rejected":
            warnings.append(f"Unconfirmed: {f.code.display} (T6) does not move scores")
        if f.confirmation.status == "rejected":
            warnings.append(f"Rejected at checkpoint 1: {f.code.display}")
    if run.partial:
        warnings.append("Partial analysis: time or token budget ran out")

    return ClinicianScreenPayload(
        encounter_id=encounter_id,
        run_state=run.state,
        patient=view.context.model_dump(),
        escalation_banner=run.escalation_banner,
        escalations=run.escalations,
        must_not_miss=mnm_items,
        differential=differential,
        unscored=unscored,
        next_steps=[r.model_dump() for r in run.recommendations],
        questions=[q.model_dump() for q in run.question_recommendations],
        findings=findings,
        data_warnings=warnings,
        system={
            "kb_version": kb.version,
            "llm": {k: v for k, v in _LLM_STATUS.items() if k != "warnings"},
            "proposer": run.proposer_status,
            "rounds": run.round,
            "events": len(storage.events),
            "verifiers": sorted({v.verifier for v in view.verdicts}),
        },
        decision=_DECISIONS.get(encounter_id),
    )


@app.get("/ui", response_class=HTMLResponse)
def serve_ui():
    """Serve the clinician screen."""
    ui_file = ROOT / "ui" / "index.html"
    if ui_file.exists():
        return ui_file.read_text(encoding="utf-8")
    return "<h1>MedAgents Clinician Screen UI</h1>"
