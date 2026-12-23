"""History and physical examination question generator.

Owner: Hema (Reasoning and verifiers).
Docs: docs/10-output-and-clinician.md Part A2 & docs/TEAM-PLAN.md Phase 4 Hema task 1.
"""

from typing import Any

from pydantic import BaseModel, Field

from src.common.errors import LLMInvalidOutput, LLMUnavailable
from src.common.llm import LLMClient
from src.common.types import TrustTier
from src.graph.models import CaseView
from src.reasoning.kb import KB

QUESTION_OUTPUT_SCHEMA: dict[str, Any] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "title": "QuestionGeneratorOutput",
    "type": "object",
    "required": ["question_text", "exam_instruction"],
    "additionalProperties": False,
    "properties": {
        "question_text": {"type": "string"},
        "exam_instruction": {"type": "string"},
    },
}


class QuestionRecommendation(BaseModel):
    finding_code: str
    finding_name: str
    target_disease: str
    targets: list[str] = Field(default_factory=list)
    question_text: str
    exam_instruction: str
    discriminative_power: float = Field(ge=1.0)
    rationale: str
    cost_inr: float = 0.0
    cost_label: str = "Free (Yes/No symptom check)"
    source: str = "kb"


# Clinical templates for key AFI findings
QUESTION_TEMPLATES: dict[str, tuple[str, str]] = {
    "Eschar": (
        "Have you noticed any painless black scab, cigarette-burn mark, or insect bite on your body?",
        "Search carefully in skin folds (groin, axilla, waistline, behind ears, under breasts) for a classic necrotic eschar with erythematous halo.",
    ),
    "Paddy field work": (
        "Have you worked in waterlogged paddy fields, walked in stagnant floodwaters, or had contact with rodents in the last 2 weeks?",
        "Examine skin of lower extremities for abrasions, maceration, or cuts exposed to muddy agricultural water.",
    ),
    "Retro-orbital pain": (
        "Do you experience severe aching pain behind your eyes that worsens when you move your eyeballs?",
        "Assess ocular movement tenderness and photophobia.",
    ),
    "Conjunctival suffusion": (
        "Have you noticed intense redness in your eyes without thick pus or discharge?",
        "Inspect bulbar conjunctiva for bilateral suffusion (flushed redness sparing cornea/pupil) without purulent exudate.",
    ),
    "Dysuria": (
        "Do you experience burning sensation or sharp pain while passing urine?",
        "Palpate suprapubic area and check costovertebral angles for tenderness.",
    ),
    "Flank pain": (
        "Do you have severe ache or throbbing pain on either side of your lower back?",
        "Perform gentle renal angle / costovertebral punch percussion bilaterally.",
    ),
    "Petechiae": (
        "Have you noticed any tiny pinpoint red or purple spots on your arms, legs, or palate?",
        "Inspect forearms and shins under direct lighting; perform tourniquet test if indicated.",
    ),
}


def generate_history_questions(
    view: CaseView,
    kb: KB,
    max_items: int = 4,
    llm: LLMClient | None = None,
) -> list[QuestionRecommendation]:
    """Generate high-yield history and physical examination prompts for unknown findings (10 Part A2)."""
    top_hyps = view.top_hypotheses(k=5)
    if not top_hyps:
        return []

    # Collect findings already evaluated (either present or absent)
    evaluated_finding_names = set()
    for f in view.findings:
        is_confirmed = f.trust_tier != TrustTier.T6 and (
            f.confirmation is None or f.confirmation.status != "unconfirmed"
        )
        if is_confirmed:
            evaluated_finding_names.add(f.code.display.lower())
            # Lab values already answer their derived concepts (platelets -> thrombocytopenia)
            for ev in kb.evidence_for(f):
                evaluated_finding_names.add(ev.display.lower())

    top_disease_names = {h.name for h in top_hyps}
    # Also include active unscored LLM hypotheses so Agent 4 asks free questions for all candidates
    active_hyps = [h for h in view.hypotheses if h.status != "ruled_out"]
    questions: list[QuestionRecommendation] = []
    seen_targets: set[str] = set()

    all_lrs = kb.likelihood_ratios()

    for lr in all_lrs:
        disease_name = lr.disease.display
        if disease_name not in top_disease_names:
            continue

        # Only history and examination findings become free questions. Combined patterns, lab
        # derived concepts and test results are handled by the paid test recommender.
        if (
            lr.is_group_combined
            or lr.finding.system == "LOINC"
            or lr.finding.code.startswith(("derived:", "loc-dengue-ns1"))
            or "positive" in lr.finding.display.lower()
        ):
            continue

        finding_name = lr.finding.display
        finding_lower = finding_name.lower()

        if any(finding_lower in ev or ev in finding_lower for ev in evaluated_finding_names):
            continue
        if finding_lower in seen_targets:
            continue

        lr_pos = lr.lr_positive
        lr_neg = lr.lr_negative
        neg_power = (1.0 / lr_neg) if lr_neg > 0 else 1.0
        disc_power = round(max(lr_pos, neg_power), 2)

        template = QUESTION_TEMPLATES.get(finding_name)
        if template:
            q_text, exam_inst = template
        else:
            q_text = f"Does the patient have {finding_name.lower()}? (Yes / No)"
            exam_inst = f"Perform focused bedside check for {finding_name.lower()}."

        rationale = (
            f"Free Yes/No check for {disease_name} (LR+ {lr_pos}, LR- {lr_neg}); "
            f"rules conditions in or out without lab test cost."
        )

        questions.append(
            QuestionRecommendation(
                finding_code=lr.finding.code,
                finding_name=finding_name,
                target_disease=disease_name,
                targets=[disease_name],
                question_text=q_text,
                exam_instruction=exam_inst,
                discriminative_power=disc_power,
                rationale=rationale,
                cost_inr=0.0,
                cost_label="Free (Yes/No symptom check)",
                source="kb",
            )
        )
        seen_targets.add(finding_lower)

    # Also read unsatisfied free symptom/sign/exposure nodes from Agent 3's Case Graph edges
    active_ids = {h.id for h in active_hyps}
    for feat in view.unsatisfied_free_features(active_ids):
        finding_name = feat["name"]
        finding_lower = finding_name.lower()
        if any(finding_lower in ev or ev in finding_lower for ev in evaluated_finding_names):
            continue
        if finding_lower in seen_targets:
            continue
        targets = feat.get("targets") or []
        primary = targets[0] if targets else "predicted differential"
        template = QUESTION_TEMPLATES.get(finding_name)
        if template:
            q_text, exam_inst = template
        else:
            q_text = f"Has the patient experienced {finding_name.lower()}? (Yes / No)"
            exam_inst = f"Ask or examine for {finding_name.lower()}."
        questions.append(
            QuestionRecommendation(
                finding_code=f"graph:{finding_lower.replace(' ', '_')}",
                finding_name=finding_name,
                target_disease=primary,
                targets=targets,
                question_text=q_text,
                exam_instruction=exam_inst,
                discriminative_power=round(max(1.5, 1.5 * len(targets)), 2),
                rationale=(
                    f"Free Yes/No check from PubMed disease evidence for {', '.join(targets[:3])}."
                ),
                cost_inr=0.0,
                cost_label="Free (Yes/No symptom check)",
                source="case_graph",
            )
        )
        seen_targets.add(finding_lower)

    # Rank lowest-cost (₹0) and highest discriminative power first, then phrase top items with LLM
    questions.sort(key=lambda x: (x.cost_inr, -x.discriminative_power))
    selected = questions[:max_items]
    if llm is not None:
        known_displays = [f.code.display for f in view.confirmed_findings()]
        llm_phrased = 0
        for q in selected:
            if q.finding_name in QUESTION_TEMPLATES:
                continue
            if llm_phrased >= 2:
                break
            try:
                res = llm.complete_json(
                    role="proposer",
                    prompt_id="question-generator",
                    prompt_version="v1",
                    inputs={
                        "context": view.context.model_dump(),
                        "target_finding": q.finding_name,
                        "target_disease": q.target_disease,
                        "known_findings": known_displays,
                    },
                    output_schema=QUESTION_OUTPUT_SCHEMA,
                    max_retries=1,
                )
                q.question_text = res.output["question_text"].strip()
                q.exam_instruction = res.output["exam_instruction"].strip()
                llm_phrased += 1
            except (LLMUnavailable, LLMInvalidOutput):
                break
    return selected
