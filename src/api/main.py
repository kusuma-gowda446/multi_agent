"""FastAPI backend API for the minimal clinician screen.

Owner: Kusuma (Control, screen and measurement).
Docs: docs/10-output-and-clinician.md Part B & docs/team/kusuma.md Phase 1 task 2.
"""

from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

from src.common.clock import SystemClock, UuidFactory
from src.common.types import State, TrustTier
from src.graph.client import CaseGraphStorage, GraphClient
from src.orchestrator.engine import Run
from src.reasoning.kb import KB

app = FastAPI(title="MedAgents Clinician API", version="0.1.0")

# In-memory session stores for runtime
_STORAGES: dict[str, CaseGraphStorage] = {}
_RUNS: dict[str, Run] = {}
_KB: KB | None = None


def get_kb() -> KB:
    global _KB
    if _KB is None:
        _KB = KB.load("kb/")
    return _KB


class ClinicianScreenPayload(BaseModel):
    encounter_id: str
    run_state: State
    patient: dict[str, Any]
    escalation_banner: str | None = None
    must_not_miss: list[dict[str, Any]]
    differential: list[dict[str, Any]]
    unscored: list[dict[str, Any]]
    next_steps: list[dict[str, Any]]
    data_warnings: list[str]


@app.get("/api/health")
def health():
    return {"status": "ok", "version": "0.1.0"}


@app.get("/api/encounters/{encounter_id}/screen", response_model=ClinicianScreenPayload)
def get_clinician_screen(encounter_id: str):
    storage = _STORAGES.get(encounter_id)
    run = _RUNS.get(encounter_id)
    if not storage or not run:
        raise HTTPException(status_code=404, detail="Encounter not found")

    kb = get_kb()
    clock = SystemClock()
    id_factory = UuidFactory()
    client = GraphClient("orchestrator", "0.1.0", encounter_id, storage, clock, id_factory)
    view = client.view()

    # Must-not-miss list
    mnm_items = []
    mnm_defs = kb.must_not_miss(view.context.presenting_complaint)
    for m in mnm_defs:
        # Check if matched in hypotheses
        matched_hyp = next((h for h in view.hypotheses if m.name.lower() in h.name.lower()), None)
        status = "RULE-OUT PENDING"
        if matched_hyp and matched_hyp.status == "ruled_out":
            status = "RULED OUT"
        elif any(
            f.interpretation in ("critical_low", "critical_high") for f in view.confirmed_findings()
        ):
            status = "RED FLAG ALERT"
        mnm_items.append(
            {
                "name": m.name,
                "status": status,
                "rule_out_tests": m.rule_out_tests,
                "red_flags": m.red_flag_findings,
            }
        )

    # Differential ranking
    differential = []
    unscored = []
    for h in view.top_hypotheses(k=10):
        if h.p_calibrated is None:
            unscored.append(
                {
                    "name": h.name,
                    "origin": h.origin,
                    "rationale": h.rationale
                    or "Proposed candidate with no statistical KB prior data",
                }
            )
        else:
            differential.append(
                {
                    "id": h.id,
                    "name": h.name,
                    "band": h.band.value,
                    "p_raw": h.p_raw,
                    "p_calibrated": h.p_calibrated,
                    "must_not_miss": h.must_not_miss,
                    "lr_trail": [lr.model_dump() for lr in h.lr_trail],
                }
            )

    # Data provenance warnings
    warnings = []
    for f in view.findings:
        if f.trust_tier == TrustTier.T6:
            warnings.append(f"Unconfirmed finding: {f.code.display} (Tier T6) does not move scores")
        if f.provenance.source_type in ("lab_pdf", "lab_photo"):
            warnings.append(f"OCR lab value confirmed: {f.code.display} ({f.value} {f.unit})")

    return ClinicianScreenPayload(
        encounter_id=encounter_id,
        run_state=run.state,
        patient=view.context.model_dump(),
        escalation_banner=run.escalation_banner,
        must_not_miss=mnm_items,
        differential=differential,
        unscored=unscored,
        next_steps=[r.model_dump() for r in run.recommendations],
        data_warnings=warnings,
    )


@app.get("/ui", response_class=HTMLResponse)
def serve_ui():
    """Serve the static clinician screen UI."""
    from pathlib import Path

    ui_file = Path(__file__).resolve().parents[2] / "ui" / "index.html"
    if ui_file.exists():
        with open(ui_file) as f:
            return f.read()
    return "<h1>MedAgents Clinician Screen UI</h1>"
