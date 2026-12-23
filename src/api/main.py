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
from src.common.models import Concept, Confirmation, Finding, PatientContext, Provenance
from src.common.settings import load_dotenv
from src.common.types import ClaimType, State, TrustTier, VerdictResult
from src.db import PostgresStore
from src.ddx_db import DDXAnalyzeRequest, DDXPrototypeDB, render_ddx_report_html
from src.ddx_llm_advisor import DDXAskRequest, advise_with_ddx, get_training_info
from src.graph.client import CaseGraphStorage, GraphClient
from src.ingestion.deid import deidentify_clinical_text
from src.ingestion.extract import extract_findings_from_text
from src.ingestion.lab_pdf import parse_lab_text_report
from src.ingestion.vitals import VitalsForm, findings_from_vitals
from src.orchestrator.engine import Deps, Run, step
from src.reasoning.corpus import GuidelineCorpus
from src.reasoning.disease_profile import (
    disease_satisfaction_summary,
    independent_disease_evidence,
    overlay_patient_report,
)
from src.reasoning.kb import KB
from src.reasoning.pubmed import PubMedClient
from src.reporting import (
    FinalReportPayload,
    PatientDashboardPayload,
    build_final_report,
    build_patient_view,
    render_report_html,
)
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
_PII_CHECKS: dict[str, dict[str, Any]] = {}
_KB: KB | None = None
_DDX_DB: DDXPrototypeDB | None = None
_PG: PostgresStore | None = None
_PUBMED: PubMedClient | None = None
_LLM: LLMClient | None = None
_LLM_STATUS: dict[str, Any] = {"mode": "off", "warnings": [], "error": None}
_INDEP_CACHE: dict[tuple[str, str], Any] = {}
_OVERLAY_CACHE: dict[tuple[str, tuple[Any, ...], str, str], Any] = {}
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


def get_ddx_db() -> DDXPrototypeDB:
    """Lazy-load the bundled DDX-Prototype database (49 conditions, 223 evidences, 15 patients)."""
    global _DDX_DB
    if _DDX_DB is None:
        _DDX_DB = DDXPrototypeDB()
    return _DDX_DB


def get_pg() -> PostgresStore:
    """Lazy-load the PostgreSQL persistence store."""
    global _PG
    if _PG is None:
        _PG = PostgresStore()
    return _PG


def get_pubmed() -> PubMedClient:
    """PubMed grounder backed by local verified cache and NCBI E-utilities."""
    global _PUBMED
    if _PUBMED is None:
        _PUBMED = PubMedClient(cache_path=ROOT / "corpus" / "pubmed_cache.json")
    return _PUBMED


def get_llm() -> LLMClient | None:
    """LLM client from environment / .env (re-checked if not yet configured)."""
    global _LLM
    if _LLM is None:
        load_dotenv(ROOT / ".env")
        try:
            client = LLMClient.from_env(clock=_CLOCK)
            if client is not None:
                _LLM = client
                _LLM.prompts_dir = ROOT / "prompts"
                _LLM_STATUS["mode"] = "replay" if _LLM.replay_mode else "live"
                _LLM_STATUS["warnings"] = _LLM.check_configuration()
                _LLM_STATUS["models"] = {r: c.model for r, c in _LLM.backends.items()}
                _LLM_STATUS["error"] = None
            else:
                _LLM_STATUS["mode"] = "off"
                _LLM_STATUS["warnings"] = []
                _LLM_STATUS["error"] = None
        except LLMUnavailable as err:
            _LLM_STATUS["error"] = str(err)
    return _LLM


def _deps(encounter_id: str, max_rounds: int = 2) -> Deps:
    storage = _STORAGES[encounter_id]
    llm = get_llm()
    verifiers: list[Any] = [
        KBLinkChecker(),
        LabInterpreter(),
        MedicationChecker(),
        TimelineChecker(),
        MNMChecker(),
        NarrativeContradictionDetector(llm=llm),
    ]
    if llm is not None:
        corpus = GuidelineCorpus.load(str(ROOT / "corpus" / "fever_guidelines.yaml"))
        verifiers.append(CitationEntailmentJudge(corpus=corpus, llm=llm, pubmed=get_pubmed()))
    return Deps(
        graph_factory=lambda role: GraphClient(
            role, "0.2.0", encounter_id, storage, _CLOCK, _ids(encounter_id)
        ),
        kb=get_kb(),
        verifiers=verifiers,
        clock=_CLOCK,
        id_factory=_ids(encounter_id),
        llm=llm,
        pubmed=get_pubmed(),
        profile_fn=lambda disease_name, view, use_llm=True: _annotated_profile_for(
            encounter_id, disease_name, view, use_llm=use_llm
        ),
        max_rounds=max_rounds,
        calibration_map=None,  # no tuning set yet: show uncalibrated (docs/07 B5)
    )


def _advance(encounter_id: str, max_steps: int = 80, max_rounds: int | None = None) -> Run:
    """Run the state machine until it pauses at a checkpoint or closes."""
    run = _RUNS[encounter_id]
    eff_rounds = max_rounds if max_rounds is not None else max(2, run.round)
    deps = _deps(encounter_id, max_rounds=eff_rounds)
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


def _recompute_encounter(encounter_id: str, *, new_round: bool = False) -> Run:
    """Re-run the reasoning graph dynamically after an update, edit, or rejection."""
    run = _RUNS[encounter_id]
    if new_round:
        run.round += 1
        run.paused_reason = None
    else:
        run.paused_reason = "checkpoint_1_cleared"
    run.top_history = []
    run.state = State.EXTRACT
    return _advance(encounter_id, max_rounds=max(2, run.round))


def _recompute_lab_interpretation(finding, ctx: PatientContext) -> None:
    """Refresh lab interpretation against KB reference ranges after a numeric edit."""
    if finding.kind != "lab" or not isinstance(finding.value, int | float):
        return
    lr = get_kb().lab_range(finding.code.code, ctx.age, ctx.sex)
    if lr is None:
        return
    val = float(finding.value)
    if lr.critical_low is not None and val <= lr.critical_low:
        finding.interpretation = "critical_low"
    elif lr.critical_high is not None and val >= lr.critical_high:
        finding.interpretation = "critical_high"
    elif val < lr.low:
        finding.interpretation = "low"
    elif val > lr.high:
        finding.interpretation = "high"
    else:
        finding.interpretation = "normal"


# ---------------------------------------------------------------------- models


class EncounterCreate(BaseModel):
    context: PatientContext
    clinical_note: str = ""
    lab_text: str = ""
    vitals: VitalsForm = Field(default_factory=VitalsForm)
    synthetic_data_confirmed: bool = False


class EncounterUpdate(BaseModel):
    clinical_note: str = ""
    lab_text: str = ""
    vitals: VitalsForm = Field(default_factory=VitalsForm)
    illness_day: int | None = None
    season: str | None = None
    setting: str | None = None


class FindingActionBody(BaseModel):
    action: Literal["confirm", "edit", "reject"]
    edited_value: float | str | None = None
    edited_assertion: (
        Literal["present", "absent", "possible", "historical", "family", "unknown"] | None
    ) = None
    clinician_id: str = "clinician-opd-01"


class QuestionAnswerBody(BaseModel):
    finding_code: str
    finding_name: str
    answer: Literal["yes", "no", "unknown"]
    clinician_id: str = "clinician-opd-01"


class QuestionAnswerBatchBody(BaseModel):
    answers: list[QuestionAnswerBody] = Field(default_factory=list)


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
    citations: list[dict[str, Any]] = Field(default_factory=list)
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
    pii_clean: bool = True
    pii_detected_count: int = 0
    pii_entity_counts: dict[str, int] = Field(default_factory=dict)
    pii_summary: str = "No personal details (PII) detected."


class Checkpoint1Decision(BaseModel):
    finding_id: str
    action: str  # "confirm" | "edit" | "reject"
    edited_value: float | str | None = None
    edited_assertion: str | None = None
    clinician_id: str = "clinician-opd-01"


class Checkpoint1Submission(BaseModel):
    encounter_id: str
    decisions: list[Checkpoint1Decision]
    no_personal_details_confirmed: bool = True
    required_details_confirmed: bool = True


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
    pm = get_pubmed()
    ddx = get_ddx_db()
    pg = get_pg()
    pg_ping = pg.ping()
    return {
        "status": "ok",
        "version": app.version,
        "kb_version": get_kb().version,
        "postgres": {**pg_ping, "tables": pg.table_counts() if pg_ping.get("connected") else {}},
        "ddx_database": {
            "source": "DDX-Prototype",
            "conditions": len(ddx.conditions),
            "evidences": len(ddx.evidences),
            "sample_patients": len(ddx.patients),
        },
        "llm": _LLM_STATUS,
        "pubmed": {
            "online": pm.online,
            "cached_articles": len(pm.cached_articles()),
        },
        "calibration": "none (uncalibrated: no tuning set)",
    }


@app.get("/api/pubmed/search")
def pubmed_search(disease: str, finding: str | None = None, limit: int = 5):
    """Search PubMed (local verified cache + live NCBI E-utilities) for truth-grounded citations."""
    pm = get_pubmed()
    capped = max(1, min(limit, 10))
    articles = (
        pm.search_for_claim(disease, finding, max_results=capped)
        if finding
        else pm.search(disease, max_results=capped)
    )
    kws = [k for k in (disease, finding) if k]
    return {
        "disease": disease,
        "finding": finding,
        "online": pm.online,
        "articles": [
            {
                "pmid": a.pmid,
                "title": a.title,
                "authors": a.authors,
                "journal": a.journal,
                "year": a.year,
                "doi": a.doi,
                "url": a.url,
                "citation": a.citation_short,
                "abstract": a.abstract,
                "quote": pm.best_grounded_sentence(a, kws),
                "grounded": bool(a.abstract or a.title),
            }
            for a in articles
        ],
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


def _scan_and_deidentify(
    encounter_id: str, clinical_note: str, lab_text: str
) -> tuple[str, str, dict[str, Any]]:
    """Scrub personal identifiers (PII) before any LLM/extraction call and record check status."""
    note_res = deidentify_clinical_text(clinical_note) if clinical_note else None
    lab_res = deidentify_clinical_text(lab_text) if lab_text else None
    counts: dict[str, int] = {}
    for res in (note_res, lab_res):
        if res is None:
            continue
        for k, v in res.entity_counts.items():
            counts[k] = counts.get(k, 0) + v
    total = sum(counts.values())
    if total == 0:
        summary = "No personal details (PII) detected."
    else:
        parts = ", ".join(f"{k}: {v}" for k, v in sorted(counts.items()))
        summary = f"Removed {total} personal detail(s) automatically before analysis ({parts})."
    info = {
        "clean": total == 0,
        "detected_count": total,
        "entity_counts": counts,
        "summary": summary,
        "no_personal_details_confirmed": False,
        "required_details_confirmed": False,
    }
    _PII_CHECKS[encounter_id] = info
    return (
        note_res.clean_text if note_res is not None else clinical_note,
        lab_res.clean_text if lab_res is not None else lab_text,
        info,
    )


@app.post("/api/encounters")
def create_encounter(body: EncounterCreate):
    """Intake: scrub PII, ingest note, lab report and vitals, then run until checkpoint 1."""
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
    clean_note, clean_lab, pii_info = _scan_and_deidentify(
        encounter_id, body.clinical_note, body.lab_text
    )

    if clean_note.strip():
        res = extract_findings_from_text(
            document_text=clean_note,
            document_id=f"note-{encounter_id}",
            encounter_id=encounter_id,
            source_type="clinical_note",
            llm=llm,
            id_factory=_ids(encounter_id),
        )
        for f in res.findings:
            ingest.add_finding(f)
        rejected += res.rejected_facts
    if clean_lab.strip():
        lab = parse_lab_text_report(
            report_text=clean_lab,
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
        "pii_check": pii_info,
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
    pii = _PII_CHECKS.get(
        encounter_id,
        {
            "clean": True,
            "detected_count": 0,
            "entity_counts": {},
            "summary": "No personal details (PII) detected.",
        },
    )
    return Checkpoint1ScreenPayload(
        encounter_id=encounter_id,
        items_to_confirm=items,
        has_critical_values=len(critical_summary) > 0,
        critical_summary=critical_summary,
        pii_clean=pii["clean"],
        pii_detected_count=pii["detected_count"],
        pii_entity_counts=pii["entity_counts"],
        pii_summary=pii["summary"],
    )


@app.post("/api/encounters/{encounter_id}/checkpoint1/submit")
def submit_checkpoint1_decisions(encounter_id: str, submission: Checkpoint1Submission):
    """Apply clinician decisions (confirm, edit, reject), then continue the analysis."""
    storage = _STORAGES.get(encounter_id)
    if not storage:
        raise HTTPException(status_code=404, detail="Encounter not found")
    if not submission.no_personal_details_confirmed or not submission.required_details_confirmed:
        raise HTTPException(
            status_code=400,
            detail="Checkpoint 1 requires confirming no personal details remain and required details are correct.",
        )
    if encounter_id in _PII_CHECKS:
        _PII_CHECKS[encounter_id]["no_personal_details_confirmed"] = True
        _PII_CHECKS[encounter_id]["required_details_confirmed"] = True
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
                _recompute_lab_interpretation(edited, storage.context)
            if dec.edited_assertion is not None:
                edited.assertion = dec.edited_assertion  # type: ignore[assignment]
            edited.confirmation.original_value = f.value
            client.confirm_finding(dec.finding_id, by=dec.clinician_id, edited=edited)
            client.invalidate_finding_derivations(dec.finding_id)
            confirmed_count += 1
        elif dec.action == "reject":
            client.reject_finding(dec.finding_id, by=dec.clinician_id)
            client.invalidate_finding_derivations(dec.finding_id)
            rejected_count += 1

    run = _RUNS.get(encounter_id)
    state = None
    if run:
        run.paused_reason = "checkpoint_1_cleared"
        if run.state == State.CONFIRM:
            state = _advance(encounter_id).state
        else:
            state = _recompute_encounter(encounter_id, new_round=False).state

    return {
        "status": "checkpoint_1_cleared",
        "confirmed_count": confirmed_count,
        "rejected_count": rejected_count,
        "state": state,
        "graph_version": storage.version,
    }


@app.post("/api/encounters/{encounter_id}/update")
def update_encounter(encounter_id: str, body: EncounterUpdate):
    """Add new note/lab/vitals/context to an encounter and advance the Case Graph dynamically."""
    storage = _STORAGES.get(encounter_id)
    run = _RUNS.get(encounter_id)
    if not storage or not run:
        raise HTTPException(status_code=404, detail="Encounter not found")

    llm = get_llm()
    ingest = GraphClient("ingestion", "0.2.0", encounter_id, storage, _CLOCK, _ids(encounter_id))
    rejected: list[dict[str, Any]] = []
    added_count = 0

    ctx_updates = {
        "illness_day": body.illness_day,
        "season": body.season,
        "setting": body.setting,
    }
    if any(v is not None for v in ctx_updates.values()):
        ingest.update_context(**ctx_updates)

    clean_note, clean_lab, _pii = _scan_and_deidentify(
        encounter_id, body.clinical_note, body.lab_text
    )

    if clean_note.strip():
        res = extract_findings_from_text(
            document_text=clean_note,
            document_id=f"note-{encounter_id}-r{run.round + 1}",
            encounter_id=encounter_id,
            source_type="clinical_note",
            llm=llm,
            id_factory=_ids(encounter_id),
        )
        for f in res.findings:
            ingest.add_finding(f)
            added_count += 1
        rejected += res.rejected_facts

    if clean_lab.strip():
        lab = parse_lab_text_report(
            report_text=clean_lab,
            document_id=f"lab-{encounter_id}-r{run.round + 1}",
            encounter_id=encounter_id,
            id_factory=_ids(encounter_id),
        )
        for f in lab.findings:
            ingest.add_finding(f)
            added_count += 1
        rejected += [{"item": r["row"], "reason": r["reason"]} for r in lab.rejected_rows]

    try:
        for f in findings_from_vitals(
            body.vitals, encounter_id, f"vitals-{encounter_id}-r{run.round + 1}", _ids(encounter_id)
        ):
            ingest.add_finding(f)
            added_count += 1
    except ImplausibleValue as err:
        raise HTTPException(status_code=422, detail=str(err)) from err

    run = _recompute_encounter(encounter_id, new_round=True)
    return {
        "encounter_id": encounter_id,
        "state": run.state,
        "round": run.round,
        "graph_version": storage.version,
        "added_findings": added_count,
        "total_findings": len(storage.findings),
        "rejected": [
            {"reason": r.get("reason"), "item": str(r.get("item"))[:200]} for r in rejected
        ],
    }


@app.post("/api/encounters/{encounter_id}/findings/{finding_id}/action")
def finding_action(encounter_id: str, finding_id: str, body: FindingActionBody):
    """Confirm, edit, or reject any finding and recompute the Case Graph dynamically."""
    storage = _STORAGES.get(encounter_id)
    run = _RUNS.get(encounter_id)
    if not storage or not run or finding_id not in storage.findings:
        raise HTTPException(status_code=404, detail="Encounter or finding not found")

    client = GraphClient("clinician", "0.2.0", encounter_id, storage, _CLOCK, _ids(encounter_id))
    f = storage.findings[finding_id]

    if body.action == "confirm":
        client.confirm_finding(finding_id, by=body.clinician_id)
    elif body.action == "edit":
        edited = f.model_copy(deep=True)
        if body.edited_value is not None:
            edited.value = body.edited_value
            _recompute_lab_interpretation(edited, storage.context)
        if body.edited_assertion is not None:
            edited.assertion = body.edited_assertion
        edited.confirmation.original_value = f.value
        client.confirm_finding(finding_id, by=body.clinician_id, edited=edited)
        client.invalidate_finding_derivations(finding_id)
    elif body.action == "reject":
        client.reject_finding(finding_id, by=body.clinician_id)
        client.invalidate_finding_derivations(finding_id)

    run = _recompute_encounter(encounter_id, new_round=False)
    return {
        "encounter_id": encounter_id,
        "finding_id": finding_id,
        "status": storage.findings[finding_id].confirmation.status,
        "state": run.state,
        "round": run.round,
        "graph_version": storage.version,
    }


def _record_question_answer(
    encounter_id: str,
    storage: CaseGraphStorage,
    run: Run,
    body: QuestionAnswerBody,
) -> str:
    """Apply one Yes/No/Unknown answer to CaseGraphStorage without recomputing yet."""
    assertion_map: dict[str, Literal["present", "absent", "unknown"]] = {
        "yes": "present",
        "no": "absent",
        "unknown": "unknown",
    }
    assertion = assertion_map[body.answer]
    client = GraphClient("clinician", "0.2.0", encounter_id, storage, _CLOCK, _ids(encounter_id))

    existing = next(
        (
            f
            for f in storage.findings.values()
            if f.code.display.lower() == body.finding_name.strip().lower()
            and f.confirmation.status != "rejected"
        ),
        None,
    )
    if existing is not None:
        edited = existing.model_copy(deep=True)
        edited.assertion = assertion
        client.confirm_finding(existing.id, by=body.clinician_id, edited=edited)
        client.invalidate_finding_derivations(existing.id)
        return existing.id

    ingest = GraphClient("ingestion", "0.2.0", encounter_id, storage, _CLOCK, _ids(encounter_id))
    system = "SNOMED-CT" if body.finding_code.isdigit() else "LOCAL"
    new_f = Finding(
        id=_ids(encounter_id).new_id("f"),
        encounter_id=encounter_id,
        kind="symptom",
        code=Concept(system=system, code=body.finding_code, display=body.finding_name.strip()),
        assertion=assertion,
        trust_tier=TrustTier.T1,
        provenance=Provenance(
            source_id=f"qa-{encounter_id}-r{run.round + 1}",
            source_type="transcript",
            quote=f"Patient answered {body.answer} to {body.finding_name}",
            extractor="agent4@qa",
            method="field_mapping",
        ),
        confirmation=Confirmation(
            status="confirmed",
            by=body.clinician_id,
            at=_CLOCK.iso_now(),
        ),
    )
    ingest.add_finding(new_f)
    return new_f.id


@app.post("/api/encounters/{encounter_id}/questions/answer")
def answer_question(encounter_id: str, body: QuestionAnswerBody):
    """Record one Agent 4 Yes/No patient answer into Case Graph and recompute dynamically."""
    storage = _STORAGES.get(encounter_id)
    run = _RUNS.get(encounter_id)
    if not storage or not run:
        raise HTTPException(status_code=404, detail="Encounter not found")

    target_fid = _record_question_answer(encounter_id, storage, run, body)
    run = _recompute_encounter(encounter_id, new_round=True)
    return {
        "encounter_id": encounter_id,
        "finding_id": target_fid,
        "finding_name": body.finding_name,
        "answer": body.answer,
        "state": run.state,
        "round": run.round,
        "graph_version": storage.version,
    }


@app.post("/api/encounters/{encounter_id}/questions/answer-batch")
def answer_questions_batch(encounter_id: str, body: QuestionAnswerBatchBody):
    """Record multiple Agent 4 Yes/No patient answers into Case Graph and recompute once."""
    storage = _STORAGES.get(encounter_id)
    run = _RUNS.get(encounter_id)
    if not storage or not run:
        raise HTTPException(status_code=404, detail="Encounter not found")
    if not body.answers:
        raise HTTPException(status_code=400, detail="At least one answer is required")

    finding_ids = [
        _record_question_answer(encounter_id, storage, run, item) for item in body.answers
    ]
    run = _recompute_encounter(encounter_id, new_round=True)
    return {
        "encounter_id": encounter_id,
        "answered_count": len(finding_ids),
        "finding_ids": finding_ids,
        "state": run.state,
        "round": run.round,
        "graph_version": storage.version,
    }


@app.post("/api/encounters/{encounter_id}/hypotheses/{hypothesis_id}/rule-out")
def rule_out(encounter_id: str, hypothesis_id: str, body: RuleOut):
    """Clinician rules out a hypothesis with a reason and replans dynamically (docs/07 A5)."""
    storage = _STORAGES.get(encounter_id)
    run = _RUNS.get(encounter_id)
    if not storage or not run or hypothesis_id not in storage.hypotheses:
        raise HTTPException(status_code=404, detail="Encounter or hypothesis not found")
    client = GraphClient("clinician", "0.2.0", encounter_id, storage, _CLOCK, _ids(encounter_id))
    h = client.set_hypothesis_status(
        hypothesis_id, "ruled_out", f"{body.clinician_id}: {body.reason}"
    )
    run.state = State.PLAN
    run.paused_reason = None
    run = _advance(encounter_id)
    return {
        "hypothesis_id": h.id,
        "status": h.status,
        "ruled_out_by": h.ruled_out_by,
        "graph_version": storage.version,
    }


@app.get("/api/encounters/{encounter_id}/graph")
def get_case_graph(encounter_id: str, event_limit: int = 30):
    """Return live Case Graph nodes, edges, version, and recent event log."""
    storage = _STORAGES.get(encounter_id)
    run = _RUNS.get(encounter_id)
    if not storage or not run:
        raise HTTPException(status_code=404, detail="Encounter not found")
    view = GraphClient(
        "orchestrator", "0.2.0", encounter_id, storage, _CLOCK, _ids(encounter_id)
    ).view()
    finding_names = {f.id: f.code.display for f in view.findings}
    hyp_names = {h.id: h.name for h in view.hypotheses}
    return {
        "encounter_id": encounter_id,
        "version": view.version,
        "round": run.round,
        "state": run.state,
        "networkx": view.graph_summary(),
        "counts": {
            "findings": len(view.findings),
            "confirmed_findings": len(view.confirmed_findings()),
            "hypotheses": len(view.hypotheses),
            "claims": len(view.claims),
            "verdicts": len(view.verdicts),
            "edges": len(view.edges),
            "events": len(storage.events),
        },
        "edges": [
            {
                "edge_id": e.edge_id,
                "type": e.edge_type,
                "src": e.src,
                "src_label": finding_names.get(e.src, e.src),
                "dst": e.dst,
                "dst_label": hyp_names.get(e.dst, e.dst),
                "data": e.data,
            }
            for e in view.edges
        ],
        "recent_events": [
            {
                "event_id": ev.event_id,
                "at": ev.at,
                "actor": ev.actor,
                "type": ev.type,
                "target": ev.target,
            }
            for ev in storage.events[-event_limit:]
        ],
    }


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


@app.get("/api/encounters/{encounter_id}/disease-evidence")
def get_disease_evidence(encounter_id: str, disease: str):
    """Return independent PubMed evidence for `disease`, then mark patient-reported matches."""
    storage = _STORAGES.get(encounter_id)
    if not storage:
        raise HTTPException(status_code=404, detail="Encounter not found")
    view = GraphClient(
        "orchestrator", "0.2.0", encounter_id, storage, _CLOCK, _ids(encounter_id)
    ).view()
    annotated = _annotated_profile_for(encounter_id, disease, view)
    return annotated.model_dump()


def _findings_fingerprint(findings: list[Any]) -> tuple[Any, ...]:
    return tuple(
        sorted(
            (f.id, f.assertion, f.value, f.trust_tier.value, f.confirmation.status)
            for f in findings
        )
    )


def _annotated_profile_for(
    encounter_id: str,
    disease_name: str,
    view: Any,
    *,
    use_llm: bool = True,
):
    """Fetch cached Stage 1 independent disease profile and Stage 2 patient-report overlay."""
    kb = get_kb()
    pm = get_pubmed()
    llm = get_llm() if use_llm else None
    llm_tag = llm.proposer_model if llm is not None else "none"

    indep_key = (disease_name.lower(), llm_tag)
    indep = _INDEP_CACHE.get(indep_key)
    if indep is None:
        indep = independent_disease_evidence(disease_name, kb, pm, llm=llm)
        _INDEP_CACHE[indep_key] = indep

    ov_key = (encounter_id, _findings_fingerprint(view.findings), disease_name.lower(), llm_tag)
    annotated = _OVERLAY_CACHE.get(ov_key)
    if annotated is None:
        annotated = overlay_patient_report(indep, view.findings, kb, llm=llm)
        _OVERLAY_CACHE[ov_key] = annotated
    return annotated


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

    finding_index = {f.id: f for f in view.findings}
    hyp_index = {h.id: h for h in view.hypotheses}

    def _citation_from_verdict(c, v) -> dict[str, Any] | None:
        if v is None or v.citation is None:
            return None
        if v.result not in (VerdictResult.SUPPORT, VerdictResult.REFUTE):
            return None
        cit = v.citation
        finding_obj = finding_index.get(c.finding_id) if c.finding_id else None
        hyp_obj = hyp_index.get(c.hypothesis_id) if c.hypothesis_id else None
        short_label = " ".join(p for p in (cit.authors, cit.journal, cit.year) if p) or (
            f"PMID {cit.pmid}" if cit.pmid else cit.chunk_id
        )
        return {
            "source": cit.source,
            "chunk_id": cit.chunk_id,
            "pmid": cit.pmid,
            "doi": cit.doi,
            "pubmed_url": cit.url,
            "title": cit.title,
            "citation": short_label,
            "quote": cit.quote,
            "grounded": cit.grounded,
            "verifier": v.verifier,
            "result": v.result.value,
            "reason": v.reason,
            "finding": finding_obj.code.display if finding_obj else c.finding_id,
            "hypothesis": hyp_obj.name if hyp_obj else c.hypothesis_id,
        }

    hyp_verdict_citations: dict[str, list[dict[str, Any]]] = {}
    for c in view.claims:
        if not c.hypothesis_id:
            continue
        v = view.verdict_for(c.claim_id)
        item = _citation_from_verdict(c, v)
        if item:
            hyp_verdict_citations.setdefault(c.hypothesis_id, []).append(item)

    def trail(h) -> list[dict[str, Any]]:
        out = []
        for lr in h.lr_trail:
            entry = lr_index.get(lr.kb_entry)
            v = verdict_index.get(lr.verdict_id)
            src = entry.source if entry else None
            vcit = v.citation if v else None
            pmid = (vcit.pmid if vcit and vcit.pmid else None) or (src.pmid if src else None)
            doi = (vcit.doi if vcit and vcit.doi else None) or (src.doi if src else None)
            pubmed_url = (vcit.url if vcit and vcit.url else None) or (
                src.pubmed_url if src else None
            )
            title = (vcit.title if vcit and vcit.title else None) or (src.title if src else None)
            quote = (vcit.quote if vcit else None) or (src.abstract_quote if src else None)
            grounded = bool((vcit and vcit.grounded) or (pmid and quote))
            out.append(
                {
                    "evidence": lr.finding_or_group,
                    "lr": lr.lr,
                    "kb_entry": lr.kb_entry,
                    "citation": src.citation if src else None,
                    "pmid": pmid,
                    "doi": doi,
                    "pubmed_url": pubmed_url,
                    "title": title,
                    "quote": quote,
                    "grounded": grounded,
                    "quality": entry.quality if entry else None,
                    "verifier": v.verifier if v else None,
                    "verdict_reason": v.reason if v else None,
                }
            )
        return out

    def extra_citations_for(h, trail_items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        seen = {(t.get("pmid") or t.get("citation"), t.get("quote")) for t in trail_items}
        extras: list[dict[str, Any]] = []
        for item in hyp_verdict_citations.get(h.id, []):
            key = (item.get("pmid") or item.get("chunk_id"), item.get("quote"))
            if key not in seen:
                seen.add(key)
                extras.append(item)
        return extras

    scored = [h for h in view.hypotheses if h.p_calibrated is not None]
    scored.sort(key=lambda h: h.p_calibrated or 0.0, reverse=True)
    differential = []
    for idx, h in enumerate(scored[:10]):
        tr = trail(h)
        # Use LLM extraction/overlay for the top leading prediction (cached per findings fingerprint)
        annotated = _annotated_profile_for(encounter_id, h.name, view, use_llm=(idx == 0))
        differential.append(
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
                "lr_trail": tr,
                "citations": extra_citations_for(h, tr),
                "independent_evidence": annotated.model_dump(),
                "evidence_summary": disease_satisfaction_summary(annotated, kb),
            }
        )

    unscored = []
    for h in view.hypotheses:
        if h.p_calibrated is None and not h.must_not_miss:
            cits = list(hyp_verdict_citations.get(h.id, []))
            annotated_u = _annotated_profile_for(encounter_id, h.name, view, use_llm=False)
            if not cits:
                for src in annotated_u.sources[:1]:
                    if src.get("quote"):
                        cits.append(
                            {
                                "source": "pubmed",
                                "chunk_id": f"pmid-{src['pmid']}",
                                "pmid": src["pmid"],
                                "doi": src.get("doi"),
                                "pubmed_url": src.get("pubmed_url"),
                                "title": src.get("title"),
                                "citation": src.get("citation"),
                                "quote": src.get("quote"),
                                "grounded": bool(src.get("grounded")),
                                "verifier": "pubmed-disease-profile",
                                "result": "REFERENCE",
                                "reason": f"Independent PubMed literature profile for {h.name}",
                                "finding": None,
                                "hypothesis": h.name,
                            }
                        )
            unscored.append(
                {
                    "id": h.id,
                    "name": h.name,
                    "origin": h.origin,
                    "rationale": h.rationale or "No KB prior: cannot be scored",
                    "citations": cits,
                    "independent_evidence": annotated_u.model_dump(),
                    "evidence_summary": disease_satisfaction_summary(annotated_u, kb),
                }
            )

    # Aggregate unique truth-grounded citations across differential & unscored hypotheses
    agg: dict[tuple[str | None, str | None], dict[str, Any]] = {}

    def _add_agg(
        *,
        source: str,
        pmid: str | None,
        doi: str | None,
        pubmed_url: str | None,
        title: str | None,
        citation_text: str | None,
        quote: str | None,
        grounded: bool,
        verifier: str | None,
        hyp_name: str,
        evidence_label: str | None,
    ) -> None:
        if not (citation_text or quote or pmid):
            return
        key = (pmid or citation_text, quote)
        if key not in agg:
            agg[key] = {
                "source": source,
                "pmid": pmid,
                "doi": doi,
                "pubmed_url": pubmed_url,
                "title": title,
                "citation": citation_text or (f"PMID {pmid}" if pmid else "Guideline"),
                "quote": quote,
                "grounded": grounded,
                "verifiers": [],
                "hypotheses": [],
                "links": [],
            }
        rec = agg[key]
        if verifier and verifier not in rec["verifiers"]:
            rec["verifiers"].append(verifier)
        if hyp_name not in rec["hypotheses"]:
            rec["hypotheses"].append(hyp_name)
        if evidence_label:
            link_str = f"{hyp_name}: {evidence_label}"
            if link_str not in rec["links"]:
                rec["links"].append(link_str)

    for h in differential:
        for t in h["lr_trail"]:
            _add_agg(
                source="pubmed" if t.get("pmid") else "kb",
                pmid=t.get("pmid"),
                doi=t.get("doi"),
                pubmed_url=t.get("pubmed_url"),
                title=t.get("title"),
                citation_text=t.get("citation"),
                quote=t.get("quote"),
                grounded=bool(t.get("grounded")),
                verifier=t.get("verifier"),
                hyp_name=h["name"],
                evidence_label=f"{t.get('evidence')} (LR x{t.get('lr')})",
            )
        for c in h["citations"]:
            _add_agg(
                source=c.get("source") or "guideline",
                pmid=c.get("pmid"),
                doi=c.get("doi"),
                pubmed_url=c.get("pubmed_url"),
                title=c.get("title"),
                citation_text=c.get("citation"),
                quote=c.get("quote"),
                grounded=bool(c.get("grounded")),
                verifier=c.get("verifier"),
                hyp_name=h["name"],
                evidence_label=f"{c.get('finding') or 'Claim'} ({c.get('result')})",
            )
    for u in unscored:
        for c in u["citations"]:
            _add_agg(
                source=c.get("source") or "pubmed",
                pmid=c.get("pmid"),
                doi=c.get("doi"),
                pubmed_url=c.get("pubmed_url"),
                title=c.get("title"),
                citation_text=c.get("citation"),
                quote=c.get("quote"),
                grounded=bool(c.get("grounded")),
                verifier=c.get("verifier"),
                hyp_name=u["name"],
                evidence_label=c.get("finding") or c.get("result"),
            )
    citations_summary = sorted(
        agg.values(),
        key=lambda x: (not x["grounded"], x["pmid"] is None, x["citation"] or ""),
    )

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
    warnings.append(
        "KB numeric LRs and priors are illustrative (not calibrated clinical values); citations are PubMed-grounded"
    )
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
        citations=citations_summary,
        data_warnings=warnings,
        system={
            "kb_version": kb.version,
            "llm": {k: v for k, v in _LLM_STATUS.items() if k != "warnings"},
            "proposer": run.proposer_status,
            "agents": {
                "proposer": run.proposer_status or "active",
                "devils_advocate": run.devils_advocate_status,
                "missed_findings": run.missed_findings,
                "evidence": run.evidence_status or "grounded",
            },
            "rounds": run.round,
            "graph_version": view.version,
            "edges": len(view.edges),
            "events": len(storage.events),
            "verifiers": sorted({v.verifier for v in view.verdicts}),
        },
        decision=_DECISIONS.get(encounter_id),
    )


@app.get("/api/encounters")
def list_encounters():
    """List active in-memory encounters so all dashboards and the report generator share state."""
    items = []
    for eid, storage in reversed(list(_STORAGES.items())):
        run = _RUNS.get(eid)
        top = sorted(
            [h for h in storage.hypotheses.values() if h.p_calibrated is not None],
            key=lambda h: h.p_calibrated or 0.0,
            reverse=True,
        )
        ctx = storage.context
        items.append(
            {
                "encounter_id": eid,
                "state": run.state.value if run else "UNKNOWN",
                "round": run.round if run else 0,
                "patient_summary": f"{ctx.age} {ctx.sex}, {ctx.season}, day {ctx.illness_day}",
                "top_condition": top[0].name if top else None,
                "top_band": top[0].band.value if top else None,
                "has_decision": eid in _DECISIONS,
            }
        )
    return items


@app.get("/api/encounters/{encounter_id}/patient-view", response_model=PatientDashboardPayload)
def get_patient_view(encounter_id: str):
    """Return a calm, jargon-free patient-friendly summary of the live encounter."""
    screen = get_clinician_screen(encounter_id)
    return build_patient_view(screen.model_dump(mode="json"))


@app.get("/api/encounters/{encounter_id}/report", response_model=FinalReportPayload)
def get_final_report(encounter_id: str):
    """Generate structured Final Report JSON containing both Clinician and Patient editions."""
    screen = get_clinician_screen(encounter_id)
    graph_data = get_case_graph(encounter_id)
    return build_final_report(
        screen.model_dump(mode="json"),
        report_id=_IDS.new_id("rpt"),
        generated_at=_CLOCK.iso_now(),
        graph_summary=graph_data,
    )


@app.get("/api/encounters/{encounter_id}/report/html", response_class=HTMLResponse)
def get_final_report_html(
    encounter_id: str,
    audience: Literal["combined", "clinician", "patient"] = "combined",
    clinician_name: str = "",
    facility_name: str = "",
    patient_label: str = "",
    follow_up_note: str = "",
):
    """Render a standalone, print-ready HTML final report (Print / Save as PDF)."""
    report = get_final_report(encounter_id)
    return render_report_html(
        report,
        audience=audience,
        clinician_name=clinician_name,
        facility_name=facility_name,
        patient_label=patient_label,
        follow_up_note=follow_up_note,
    )


class DDXReportRequest(DDXAnalyzeRequest):
    audience: Literal["combined", "clinician", "patient"] = "combined"
    clinician_name: str = ""
    facility_name: str = ""
    patient_label: str = ""
    follow_up_note: str = ""


@app.get("/api/ddx/meta")
def ddx_meta():
    """Return metadata for the bundled DDX-Prototype database."""
    return get_ddx_db().meta()


@app.get("/api/ddx/conditions")
def ddx_conditions(search: str = "", severity: int | None = None):
    """List all 49 DDXPlus conditions with ICD-10, severity, and plain-language labels."""
    return get_ddx_db().list_conditions(search=search, severity=severity)


@app.get("/api/ddx/conditions/{condition_name:path}")
def ddx_condition_detail(condition_name: str):
    """Return full symptom and antecedent definitions for one DDXPlus condition."""
    detail = get_ddx_db().get_condition(condition_name)
    if detail is None:
        raise HTTPException(status_code=404, detail="Condition not found in DDX-Prototype DB")
    return detail


@app.get("/api/ddx/evidences")
def ddx_evidences(
    search: str = "",
    kind: str = "all",
    data_type: str = "all",
    limit: int = 250,
):
    """List all 223 real DDXPlus symptoms & antecedents with exact questions."""
    return get_ddx_db().list_evidences(search=search, kind=kind, data_type=data_type, limit=limit)


@app.get("/api/ddx/patients")
def ddx_patients():
    """List the 15 adult synthetic patient records from DDX-Prototype sample_data."""
    return get_ddx_db().list_sample_patients()


@app.post("/api/ddx/analyze")
def ddx_analyze(body: DDXAnalyzeRequest):
    """Score all 49 DDXPlus conditions, persist run & patient details to PostgreSQL."""
    db = get_ddx_db()
    pg = get_pg()
    analysis = db.analyze(body)
    cv = analysis["clinician_view"]
    top = cv["differential"][0] if cv["differential"] else None

    saved_patient_id = None
    # Automatically store patient details whenever the patient submits inputs (or custom case)
    if body.actor == "patient" or (
        body.actor == "clinician"
        and (body.patient_id is None or body.patient_id.startswith("PAT-"))
        and (body.evidence_answers or body.free_text.strip())
    ):
        saved_patient_id = pg.upsert_patient_record(
            patient_id=body.patient_id,
            display_label=body.display_label or "Patient Check-In",
            age=body.age,
            sex=body.sex,
            vitals=body.vitals,
            free_text=body.free_text,
            evidence_answers=body.evidence_answers,
            top_condition=top["name"] if top else None,
            top_band=top["band"] if top else None,
            source_actor=body.actor,
        )
        if saved_patient_id:
            cv["patient"]["patient_id"] = saved_patient_id
            if body.display_label.strip():
                cv["patient"]["synthetic_name"] = body.display_label.strip()

    run_id = pg.record_analysis_run(
        request_payload=body.model_dump(mode="json"),
        analysis=analysis,
    )
    analysis["run_id"] = run_id
    analysis["saved_patient_id"] = saved_patient_id
    return analysis


@app.get("/api/db/patients")
def db_list_patients(limit: int = 50):
    """Return all saved patient submissions stored in PostgreSQL."""
    return get_pg().list_patient_records(limit=limit)


@app.get("/api/db/patients/{patient_id}")
def db_get_patient(patient_id: str):
    """Return one saved patient record from PostgreSQL."""
    rec = get_pg().get_patient_record(patient_id)
    if rec is None:
        raise HTTPException(status_code=404, detail="Saved patient record not found")
    return rec


@app.get("/api/db/status")
def db_status():
    """Return live PostgreSQL connection status and row counts across all tables."""
    pg = get_pg()
    info = pg.ping()
    return {**info, "tables": pg.table_counts() if info.get("connected") else {}}


@app.get("/api/db/runs")
def db_list_runs(limit: int = 30):
    """Return persisted Patient & Clinician analysis runs from PostgreSQL."""
    return get_pg().list_analysis_runs(limit=limit)


@app.get("/api/db/reports")
def db_list_reports(limit: int = 30):
    """Return persisted Final Reports stored in PostgreSQL."""
    return get_pg().list_reports(limit=limit)


@app.get("/api/db/reports/{report_id}", response_class=HTMLResponse)
def db_get_report(report_id: str):
    """Serve a previously saved Final Report HTML straight from PostgreSQL."""
    content = get_pg().get_report_html(report_id)
    if content is None:
        raise HTTPException(status_code=404, detail="Saved report not found")
    return content


@app.get("/api/ddx/training-info")
def ddx_training_info():
    """Return manifest for the DDX-Prototype SFT training & validation JSONL dataset."""
    return get_training_info()


@app.get("/api/ddx/citations")
def ddx_citations(condition: str | None = None):
    """Return verified PubMed citations for one condition or overall 49-condition coverage."""
    db = get_ddx_db()
    db.citations.reload()
    if condition:
        icd = (db.conditions.get(condition) or {}).get("icd10-id", "")
        return {
            "condition": condition,
            "icd10": icd,
            "citations": db.citations.citations_for(condition, icd),
        }
    return db.citations.coverage_summary(sorted(db.conditions.keys()))


@app.post("/api/ddx/ask-llm")
def ddx_ask_llm(body: DDXAskRequest):
    """Answer a disease question using DDX-Prototype RAG + few-shot training exemplars."""
    return advise_with_ddx(get_ddx_db(), body, llm=get_llm())


@app.post("/api/ddx/report/html", response_class=HTMLResponse)
def ddx_report_html(body: DDXReportRequest):
    """Render & persist a standalone print-ready Final Report to PostgreSQL."""
    analysis = get_ddx_db().analyze(body)
    rendered = render_ddx_report_html(
        analysis,
        audience=body.audience,
        clinician_name=body.clinician_name,
        facility_name=body.facility_name,
        patient_label=body.patient_label,
        follow_up_note=body.follow_up_note,
        generated_at=_CLOCK.iso_now(),
    )
    cv = analysis["clinician_view"]
    top = cv["differential"][0]["name"] if cv["differential"] else None
    report_id = get_pg().save_report(
        audience=body.audience,
        clinician_name=body.clinician_name,
        facility_name=body.facility_name,
        patient_label=body.patient_label,
        follow_up_note=body.follow_up_note,
        patient_id=cv["patient"].get("patient_id"),
        top_condition=top,
        html_content=rendered,
    )
    headers = {"X-Report-Id": report_id} if report_id else {}
    return HTMLResponse(content=rendered, headers=headers)


@app.get("/ui", response_class=HTMLResponse)
def serve_ui():
    """Serve the unified MedAgents workspace (Clinician, Patient, Side-by-Side, Final Report)."""
    ui_file = ROOT / "ui" / "index.html"
    if ui_file.exists():
        return ui_file.read_text(encoding="utf-8")
    return "<h1>MedAgents Unified Workspace</h1>"


@app.get("/clinician", include_in_schema=False)
def serve_clinician_alias() -> RedirectResponse:
    return RedirectResponse(url="/ui")


@app.get("/patient", response_class=HTMLResponse)
def serve_patient_ui():
    """Serve the unified workspace opened to the jargon-free Patient Dashboard tab."""
    return serve_ui()


@app.get("/report", response_class=HTMLResponse)
def serve_report_ui():
    """Serve the unified workspace opened to the Final Report Generator tab."""
    return serve_ui()
