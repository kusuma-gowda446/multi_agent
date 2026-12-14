"""Active diagnostic test recommender using information gain and safety weighting.

Owner: Deepa (Tests) & Hema (Safety).
Docs: docs/10-output-and-clinician.md Part A & docs/INTERFACES.md section 8.5.
"""

from pydantic import BaseModel

from src.common.types import TrustTier
from src.graph.models import CaseView
from src.planner.tests import TestRecommendation
from src.reasoning.kb import KB


class RecommenderWeights(BaseModel):
    w_safety: float = 1.5
    w_cost: float = 0.001
    w_risk: float = 0.5
    w_time: float = 0.05


INVASIVENESS_WEIGHTS: dict[str, float] = {
    "low": 0.0,
    "moderate": 1.0,
    "high": 2.0,
}


def recommend_tests_with_information_gain(
    view: CaseView,
    kb: KB,
    weights: RecommenderWeights | None = None,
    max_items: int = 5,
) -> list[TestRecommendation]:
    """Recommend diagnostic tests that maximize entropy reduction and safety rule-out (10 Part A)."""
    w = weights or RecommenderWeights()
    top_hyps = [h for h in view.top_hypotheses(k=8) if h.status != "ruled_out"][:5]
    if not top_hyps:
        return []

    prior_probs = [max(0.01, h.p_calibrated or 0.05) for h in top_hyps]

    mnm_list = kb.must_not_miss(view.context.presenting_complaint)
    mnm_disease_names = {m.name.lower(): m for m in mnm_list}

    # Inspect current findings for contraindications
    has_severe_thrombocytopenia = False
    has_renal_failure = False

    for f in view.findings:
        is_confirmed = f.trust_tier != TrustTier.T6 and (
            f.confirmation is None or f.confirmation.status not in ("pending", "rejected")
        )
        if is_confirmed:
            if "platelet" in f.code.display.lower() and (f.value or 100.0) < 20.0:
                has_severe_thrombocytopenia = True
            if "creatinine" in f.code.display.lower() and (f.value or 1.0) > 2.5:
                has_renal_failure = True

    candidates: list[TestRecommendation] = []
    all_tests = kb.tests()

    for t in all_tests:
        # Check local availability
        if not t.available_here:
            continue

        target_lower = t.target_disease.lower()
        # Find matching hypothesis index
        matched_idx = None
        for idx, h in enumerate(top_hyps):
            if target_lower in h.name.lower() or h.name.lower() in target_lower:
                matched_idx = idx
                break

        is_mnm = any(target_lower in mn or mn in target_lower for mn in mnm_disease_names)

        # Contraindication safety check
        if has_severe_thrombocytopenia and "lumbar" in t.test_name.lower():
            candidates.append(
                TestRecommendation(
                    test_code=t.test_code,
                    name=t.test_name,
                    score=0.0,
                    info_gain=0.0,
                    safety_value=0,
                    targets=[t.target_disease],
                    reason="Avoided because of severe thrombocytopenia (bleeding risk during spinal puncture)",
                    avoided=True,
                    turnaround_hours=t.turnaround_hours,
                )
            )
            continue

        if has_renal_failure and "contrast" in t.test_name.lower():
            candidates.append(
                TestRecommendation(
                    test_code=t.test_code,
                    name=t.test_name,
                    score=0.0,
                    info_gain=0.0,
                    safety_value=0,
                    targets=[t.target_disease],
                    reason="Avoided because of renal impairment (risk of contrast-induced nephropathy)",
                    avoided=True,
                    turnaround_hours=t.turnaround_hours,
                )
            )
            continue

        # Only evaluate tests targeting an active hypothesis
        if matched_idx is None:
            # Check if active MNM hypothesis with non-trivial prior
            matching_mnm_hyps = [
                h
                for h in top_hyps
                if h.must_not_miss
                and (target_lower in h.name.lower() or h.name.lower() in target_lower)
            ]
            if not matching_mnm_hyps:
                continue

        # Mathematical information gain & diagnostic discrimination
        sens = max(0.5, min(0.99, t.sensitivity))
        spec = max(0.5, min(0.99, t.specificity))

        p_h = prior_probs[matched_idx] if matched_idx is not None else 0.05
        # Chance of test result: P(T+) = P(H)*sens + (1 - P(H))*(1 - spec)
        p_t_pos = p_h * sens + (1.0 - p_h) * (1.0 - spec)
        p_t_neg = 1.0 - p_t_pos

        # Posterior if positive: p_post_pos = (P(H) * sens) / P(T+)
        p_post_pos = (p_h * sens) / max(1e-5, p_t_pos)
        # Posterior if negative: p_post_neg = (P(H) * (1 - sens)) / max(1e-5, p_t_neg)
        p_post_neg = (p_h * (1.0 - sens)) / max(1e-5, p_t_neg)

        # Expected diagnostic belief separation E[|P(post) - P(prior)|]
        belief_change = p_t_pos * abs(p_post_pos - p_h) + p_t_neg * abs(p_post_neg - p_h)
        info_gain = max(0.0, belief_change)

        # Safety value: 1 if test targets an active must-not-miss item and negative result rules it out
        safety_value = 0
        if is_mnm and p_post_neg < 0.05:
            safety_value = 1

        # Denominator cost terms
        invasiveness_score = INVASIVENESS_WEIGHTS.get(t.invasiveness.lower(), 0.0)
        cost_term = w.w_cost * t.cost_inr
        risk_term = w.w_risk * invasiveness_score
        time_term = w.w_time * t.turnaround_hours
        denominator = 1.0 + cost_term + risk_term + time_term

        test_score = round((info_gain + w.w_safety * safety_value) / denominator, 4)

        # Clinical explanation
        if "ns1" in t.test_name.lower():
            reason = f"Dengue NS1: High specificity ({int(spec * 100)}%) separates dengue; best on illness days 1-5."
        elif "malaria" in t.test_name.lower():
            reason = f"Malaria antigen/smear: High sensitivity ({int(sens * 100)}%) rapidly rules out must-not-miss severe malaria."
        elif "scrub" in t.test_name.lower():
            reason = f"Scrub typhus IgM: Differentiates scrub typhus from dengue; turnaround ~{t.turnaround_hours}h."
        elif "urine" in t.test_name.lower():
            reason = f"Urinalysis: Identifies pyuria to evaluate acute pyelonephritis / UTI at low cost (₹{t.cost_inr})."
        elif "culture" in t.test_name.lower():
            reason = "Blood culture: Gold standard rule-out for bacteremia/sepsis before prolonged antibiotics."
        else:
            reason = f"Discriminative diagnostic test for {t.target_disease} (Sens {int(sens * 100)}%, Spec {int(spec * 100)}%)."

        candidates.append(
            TestRecommendation(
                test_code=t.test_code,
                name=t.test_name,
                score=test_score,
                info_gain=round(info_gain, 4),
                safety_value=safety_value,
                targets=[t.target_disease],
                reason=reason,
                avoided=False,
                turnaround_hours=t.turnaround_hours,
                cost_inr=float(t.cost_inr),
            )
        )

    # Sort candidates by test_score descending
    valid_candidates = [c for c in candidates if not c.avoided]
    avoided_candidates = [c for c in candidates if c.avoided]

    valid_candidates.sort(key=lambda x: x.score, reverse=True)
    return (valid_candidates[:max_items]) + avoided_candidates
