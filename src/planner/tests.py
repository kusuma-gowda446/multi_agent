"""Diagnostic test recommender and next action planner.

Owner: Deepa (Tests) & Hema (Safety).
Docs: docs/INTERFACES.md section 8.5 & docs/10-output-and-clinician.md Part A.
"""

from pydantic import BaseModel, Field

from src.graph.models import CaseView
from src.reasoning.kb import KB


class TestRecommendation(BaseModel):
    """Recommendation for next laboratory or diagnostic test."""

    test_code: str
    name: str
    score: float = Field(ge=0.0)
    info_gain: float = Field(default=0.0)
    safety_value: int = Field(default=1)
    targets: list[str] = Field(default_factory=list)
    reason: str
    avoided: bool = False
    turnaround_hours: float = 2.0
    cost_inr: float = 0.0


def recommend_tests(
    view: CaseView,
    kb: KB,
    max_items: int = 5,
) -> list[TestRecommendation]:
    """Recommend highest-yield diagnostic tests based on current differential."""
    recommendations: list[TestRecommendation] = []
    top_hyps = view.top_hypotheses(k=5)
    target_names = {h.name.lower() for h in top_hyps}

    # Also always evaluate must-not-miss diseases in active fever
    mnm_list = kb.must_not_miss("acute_fever")
    mnm_diseases = {m.name.lower() for m in mnm_list}

    all_tests = kb.tests()
    for test in all_tests:
        target_lower = test.target_disease.lower()
        is_differential_target = any(
            target_lower in th or th in target_lower for th in target_names
        )
        is_mnm_target = any(target_lower in mn or mn in target_lower for mn in mnm_diseases)

        if not (is_differential_target or is_mnm_target):
            continue

        # Score calculation: Information gain heuristic (sensitivity * specificity)
        # Prioritize must-not-miss rule-outs
        base_score = test.sensitivity * test.specificity
        if is_mnm_target:
            base_score += 0.5

        # Heuristic rationale
        if "ns1" in test.test_name.lower():
            reason = "Optimal sensitivity (80%) and specificity (97%) during acute fever day 1-5"
        elif "malaria" in test.test_name.lower():
            reason = "Rapidly rules out must-not-miss severe malaria; cheap and available locally"
        elif "scrub" in test.test_name.lower():
            reason = "Differentiates scrub typhus from dengue in agrarian febrile presentations"
        elif "cbc" in test.test_name.lower():
            reason = (
                "Monitors severe dengue warning signs (platelet drop, hematocrit hemoconcentration)"
            )
        else:
            reason = f"Diagnostic test for suspected {test.target_disease}"

        recommendations.append(
            TestRecommendation(
                test_code=test.test_code,
                name=test.test_name,
                score=round(base_score, 3),
                info_gain=round(test.sensitivity * 0.5, 3),
                targets=[test.target_disease],
                reason=reason,
                avoided=False,
                turnaround_hours=test.turnaround_hours,
                cost_inr=float(test.cost_inr),
            )
        )

    # Sort descending by recommendation score
    recommendations.sort(key=lambda x: x.score, reverse=True)
    return recommendations[:max_items]
