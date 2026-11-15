"""History and physical examination question generator.

Owner: Hema (Reasoning and verifiers).
Docs: docs/10-output-and-clinician.md Part A2 & docs/TEAM-PLAN.md Phase 4 Hema task 1.
"""

from pydantic import BaseModel, Field

from src.common.types import TrustTier
from src.graph.models import CaseView
from src.reasoning.kb import KB


class QuestionRecommendation(BaseModel):
    finding_code: str
    finding_name: str
    target_disease: str
    question_text: str
    exam_instruction: str
    discriminative_power: float = Field(ge=1.0)
    rationale: str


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

    top_disease_names = [h.name for h in top_hyps]
    questions: list[QuestionRecommendation] = []
    seen_targets = set()

    all_lrs = kb.likelihood_ratios()

    for lr in all_lrs:
        disease_name = lr.disease.display
        if disease_name not in top_disease_names:
            continue

        # Only history and examination findings become questions. Combined patterns, lab
        # derived concepts and test results are handled by the test recommender.
        if (
            lr.is_group_combined
            or lr.finding.system == "LOINC"
            or lr.finding.code.startswith(("derived:", "loc-dengue-ns1"))
            or "positive" in lr.finding.display.lower()
        ):
            continue

        finding_name = lr.finding.display
        finding_lower = finding_name.lower()

        # Skip if finding is already in graph
        if any(finding_lower in ev or ev in finding_lower for ev in evaluated_finding_names):
            continue

        # Skip duplicate recommendations for the same finding
        if finding_lower in seen_targets:
            continue

        # Discriminative power = max(LR+, 1/LR-)
        lr_pos = lr.lr_positive
        lr_neg = lr.lr_negative
        neg_power = (1.0 / lr_neg) if lr_neg > 0 else 1.0
        disc_power = round(max(lr_pos, neg_power), 2)

        # Look up template or construct default
        template = QUESTION_TEMPLATES.get(finding_name)
        if template:
            q_text, exam_inst = template
        else:
            q_text = f"Ask patient regarding presence or history of {finding_name.lower()}."
            exam_inst = f"Perform focused clinical assessment for {finding_name.lower()}."

        rationale = (
            f"Strong discriminative finding for {disease_name} (LR+ {lr_pos}, LR- {lr_neg}); "
            f"inexpensive bed-side inquiry to separate differential."
        )

        questions.append(
            QuestionRecommendation(
                finding_code=lr.finding.code,
                finding_name=finding_name,
                target_disease=disease_name,
                question_text=q_text,
                exam_instruction=exam_inst,
                discriminative_power=disc_power,
                rationale=rationale,
            )
        )
        seen_targets.add(finding_lower)

    # Rank by discriminative power descending
    questions.sort(key=lambda x: x.discriminative_power, reverse=True)
    return questions[:max_items]
