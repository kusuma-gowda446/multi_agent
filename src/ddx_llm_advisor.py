"""RAG + Few-Shot grounded LLM advisor backed by DDX-Prototype DB & training JSONL.

Since hosted API LLMs (e.g. Groq) cannot be weight-updated locally without a GPU, this module
immediately improves answer quality and grounding using two complementary techniques:
  1. Retrieval-Augmented Grounding (RAG): injects exact DDXPlus condition definitions, ICD-10 IDs,
     severity levels, matched/missing evidences, vitals, and lab flags from `data/ddx_prototype/`.
  2. Dynamic Few-Shot In-Context Learning: retrieves matching examples from our generated
     `data/ddx_training/train.jsonl` dataset for the top candidate conditions.

If the LLM is unavailable or rate-limited, returns a transparent deterministic fallback grounded
in the exact same DDX-Prototype records (`mode: "db_grounded_fallback"`).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from src.common.errors import LLMInvalidOutput, LLMUnavailable
from src.common.llm import LLMClient
from src.ddx_db import DDXAnalyzeRequest, DDXPrototypeDB, _plain_text

ROOT = Path(__file__).resolve().parents[1]
TRAIN_JSONL = ROOT / "data" / "ddx_training" / "train.jsonl"
MANIFEST_JSON = ROOT / "data" / "ddx_training" / "manifest.json"

ADVISOR_SCHEMA: dict[str, Any] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "title": "DDXAdvisorResponse",
    "type": "object",
    "required": [
        "clinician_summary",
        "key_differentials",
        "urgent_checks",
        "next_questions",
        "patient_summary",
    ],
    "additionalProperties": False,
    "properties": {
        "clinician_summary": {"type": "string"},
        "key_differentials": {"type": "array", "items": {"type": "string"}},
        "urgent_checks": {"type": "array", "items": {"type": "string"}},
        "next_questions": {"type": "array", "items": {"type": "string"}},
        "patient_summary": {"type": "string"},
    },
}


class DDXAskRequest(DDXAnalyzeRequest):
    question: str = ""
    use_llm: bool = True


class DDXAdvisorResult(BaseModel):
    mode: str
    model: str | None = None
    training_examples_used: int = 0
    clinician_summary: str
    key_differentials: list[str] = Field(default_factory=list)
    urgent_checks: list[str] = Field(default_factory=list)
    next_questions: list[str] = Field(default_factory=list)
    patient_summary: str
    grounding_note: str
    warning: str | None = None


_EXEMPLAR_CACHE: list[dict[str, Any]] | None = None


def _load_exemplars() -> list[dict[str, Any]]:
    global _EXEMPLAR_CACHE
    if _EXEMPLAR_CACHE is None:
        if TRAIN_JSONL.exists():
            _EXEMPLAR_CACHE = [
                json.loads(line)
                for line in TRAIN_JSONL.read_text(encoding="utf-8").splitlines()
                if line.strip()
            ]
        else:
            _EXEMPLAR_CACHE = []
    return _EXEMPLAR_CACHE


def get_training_info() -> dict[str, Any]:
    if MANIFEST_JSON.exists():
        return json.loads(MANIFEST_JSON.read_text(encoding="utf-8"))
    return {"status": "not_generated", "hint": "Run scripts/build_ddx_training_data.py"}


def _retrieve_few_shot(top_condition_names: list[str], max_items: int = 3) -> list[dict[str, Any]]:
    exemplars = _load_exemplars()
    if not exemplars or not top_condition_names:
        return []
    wanted = {n.lower() for n in top_condition_names}
    picked: list[dict[str, Any]] = []
    # Prefer differential_reason & condition_profile exemplars for the top matched diseases
    for task_pref in ("differential_reason", "condition_profile", "patient_explanation"):
        for ex in exemplars:
            if len(picked) >= max_items:
                return picked
            if ex.get("task") == task_pref and ex.get("condition", "").lower() in wanted:
                if ex not in picked:
                    picked.append(ex)
    return picked


def _fallback_result(
    analysis: dict[str, Any],
    *,
    examples_used: int,
    warning: str | None = None,
) -> DDXAdvisorResult:
    c = analysis["clinician_view"]
    p = analysis["patient_view"]
    top3 = c["differential"][:3]
    top_names = ", ".join(f"{h['name']} ({h['icd10']}, {h['band']})" for h in top3) or "None"
    urgent = [
        f"{m['name']} ({m['icd10']}, Severity {m['severity']}): {m['status']}"
        for m in c["must_not_miss"][:4]
    ]
    next_qs = [f"{q['question_en']} ({q['code']})" for q in c["next_questions"][:4]]
    return DDXAdvisorResult(
        mode="db_grounded_fallback",
        model=None,
        training_examples_used=examples_used,
        clinician_summary=(
            f"Based on DDX-Prototype evidence matching ({c['present_count']} present, "
            f"{c['absent_count']} absent), leading candidates are: {top_names}. "
            "Scores reflect uncalibrated database overlap; confirm clinically."
        ),
        key_differentials=[
            f"{h['name']} ({h['icd10']}) — {h['band']} ({h['matched_count']}/{h['total_condition_evidences']} linked evidences matched)"
            for h in c["differential"][:5]
        ],
        urgent_checks=urgent,
        next_questions=next_qs,
        patient_summary=_plain_text(f"{p['status_headline']}. {p['status_summary']}"),
        grounding_note="Grounded directly in bundled DDX-Prototype (49 conditions, 223 evidences).",
        warning=warning,
    )


def advise_with_ddx(
    db: DDXPrototypeDB,
    req: DDXAskRequest,
    llm: LLMClient | None = None,
) -> DDXAdvisorResult:
    """Answer a disease question using DDX-Prototype RAG grounding + few-shot training exemplars."""
    analysis = db.analyze(req)
    c = analysis["clinician_view"]
    top_conds = c["differential"][:5]
    top_names = [h["name"] for h in top_conds]
    few_shots = _retrieve_few_shot(top_names[:3], max_items=3)

    if not req.use_llm or llm is None:
        return _fallback_result(
            analysis,
            examples_used=len(few_shots),
            warning=None
            if not req.use_llm
            else "No live LLM configured; using DDX-Prototype DB fallback.",
        )

    context_lines = [
        f"Patient: age={c['patient'].get('age')}, sex={c['patient'].get('sex')}, "
        f"present_findings={c['present_count']}, absent_findings={c['absent_count']}",
        f"Vital alerts: {', '.join(c['vital_alerts']) or 'none'}",
        "Top DDX-Prototype matched conditions (uncalibrated overlap):",
        *[
            f"  - {h['name']} (ICD-10 {h['icd10']}, Sev {h['severity']}, {h['band']}, "
            f"{h['matched_count']}/{h['total_condition_evidences']} matched: "
            f"{', '.join(m['label'] for m in h['matched_present'][:4]) or 'none'})"
            for h in top_conds
        ],
        "Urgent Severity 1-2 conditions to screen:",
        *[
            f"  - {m['name']} ({m['icd10']}, Sev {m['severity']}, {m['status']})"
            for m in c["must_not_miss"][:4]
        ],
        "Top unanswered discriminating DDXPlus questions:",
        *[f"  - {q['code']}: {q['question_en']}" for q in c["next_questions"][:4]],
    ]
    if few_shots:
        context_lines.append("Reference training exemplars from DDX-Prototype dataset:")
        for idx, ex in enumerate(few_shots, start=1):
            ans = ex["messages"][-1]["content"].replace("\n", " ")[:320]
            context_lines.append(f"  [{idx}] ({ex['task']} / {ex['condition']}): {ans}")

    user_q = (
        req.question.strip() or "Explain the top likely conditions, urgent checks, and next steps."
    )
    prompt_user = (
        f"User question: {user_q}\n\n"
        + "\n".join(context_lines)
        + "\n\nRespond ONLY as valid JSON with keys: clinician_summary, key_differentials (array of strings), "
        "urgent_checks (array of strings), next_questions (array of strings), patient_summary (plain everyday words, ZERO medical jargon)."
    )
    system_prompt = (
        "You are MedAgents, grounded strictly in the DDX-Prototype (DDXPlus) database context provided. "
        "Do not invent probabilities or likelihood ratios. Make clinician_summary accurate with ICD-10 codes "
        "and Severity 1-2 safety checks. Make patient_summary warm, simple, and completely free of medical jargon."
    )

    try:
        resp = llm.complete_json(
            role="proposer",
            prompt_id="ddx-rag-advisor-v1",
            system=system_prompt,
            user=prompt_user,
            schema=ADVISOR_SCHEMA,
            temperature=0.1,
            max_tokens=900,
        )
        out = resp.parsed
        return DDXAdvisorResult(
            mode="llm_rag_fewshot",
            model=resp.model,
            training_examples_used=len(few_shots),
            clinician_summary=str(out["clinician_summary"]),
            key_differentials=[str(x) for x in out.get("key_differentials", [])],
            urgent_checks=[str(x) for x in out.get("urgent_checks", [])],
            next_questions=[str(x) for x in out.get("next_questions", [])],
            patient_summary=_plain_text(str(out["patient_summary"])),
            grounding_note=(
                f"Live LLM ({resp.model}) grounded with DDX-Prototype RAG + "
                f"{len(few_shots)} few-shot example(s) from data/ddx_training/train.jsonl."
            ),
        )
    except (LLMUnavailable, LLMInvalidOutput) as err:
        return _fallback_result(
            analysis,
            examples_used=len(few_shots),
            warning=f"Live LLM fallback ({err}). Showing deterministic DDX-Prototype answer.",
        )
