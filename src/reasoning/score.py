"""Bayesian scoring engine with log-odds, finding grouping, and expert opinion clipping.

Owner: Deepa (Knowledge and numbers).
Docs: docs/INTERFACES.md section 8.4, docs/07-reasoning-and-scoring.md Part B & C.
"""

import math
from typing import Any

from pydantic import BaseModel, Field

from src.common.models import Finding, Hypothesis, LRUsed, PatientContext, Verdict
from src.common.types import Band, TrustTier, VerdictResult
from src.reasoning.kb import KB


class ScoreResult(BaseModel):
    """Result of scoring one hypothesis."""

    prior: float
    p_raw: float
    lr_trail: list[LRUsed]
    flagged_kb_entries: list[str] = Field(default_factory=list)


def clip_expert_opinion(lr: float, quality: str) -> float:
    """Clip expert-opinion LRs to safe bounds [0.5, 2.0] (07 B4)."""
    if quality == "expert-opinion":
        return max(0.5, min(2.0, lr))
    return lr


DEFAULT_CALIBRATION_POINTS = [
    (0.0, 0.0),
    (0.08, 0.08),
    (0.12, 0.12),
    (0.147, 0.15),
    (0.60, 0.55),
    (1.0, 1.0),
]


def calibrate(p_raw: float, calibration_map: dict[str, Any] | None = None) -> float:
    """Apply isotonic calibration curve to raw posterior probability (07 B5)."""
    points = calibration_map.get("points") if calibration_map else DEFAULT_CALIBRATION_POINTS
    if points:
        sorted_pts = sorted(points, key=lambda x: x[0])
        if p_raw <= sorted_pts[0][0]:
            return sorted_pts[0][1]
        if p_raw >= sorted_pts[-1][0]:
            return sorted_pts[-1][1]
        for i in range(len(sorted_pts) - 1):
            x0, y0 = sorted_pts[i]
            x1, y1 = sorted_pts[i + 1]
            if x0 <= p_raw <= x1:
                t = (p_raw - x0) / (x1 - x0) if x1 > x0 else 0.0
                return round(y0 + t * (y1 - y0), 3)

    return round(p_raw, 3)


def band(p_calibrated: float) -> Band:
    """Categorize calibrated probability into display bands (07 B6)."""
    if p_calibrated >= 0.50:
        return Band.HIGH
    elif p_calibrated >= 0.15:
        return Band.MODERATE
    elif p_calibrated >= 0.02:
        return Band.LOW
    else:
        return Band.VERY_LOW


def score(
    hypothesis: Hypothesis,
    confirmed_findings: list[Finding],
    verdicts_by_finding_id: dict[str, Verdict],
    kb: KB,
    context: PatientContext,
) -> ScoreResult | None:
    """Calculate posterior probability for hypothesis using Bayes log-odds.

    Returns ScoreResult, or None if no KB prior exists (goes to 'Also consider').
    """
    prior = kb.prior(
        disease=hypothesis.name,
        complaint=context.presenting_complaint,
        age_band="18-60",
        season=context.season,
        region=context.region,
    )
    if prior is None or prior <= 0 or prior >= 1:
        return None

    # prior odds = p0 / (1 - p0)
    prior_odds = prior / (1.0 - prior)
    log_odds = math.log(prior_odds)

    lr_trail: list[LRUsed] = []
    flagged_kb_entries: list[str] = []

    # Filter findings confirmed at T1-T5 (07 B2 rule 1)
    eligible_findings = [
        f
        for f in confirmed_findings
        if f.trust_tier in (TrustTier.T1, TrustTier.T2, TrustTier.T3, TrustTier.T4, TrustTier.T5)
        and f.assertion in ("present", "absent")
    ]

    # Handle correlated finding groups (07 B3)
    # Check if multiple findings belong to a group
    grouped_findings: dict[str, list[Finding]] = {}
    ungrouped_findings: list[Finding] = []

    for f in eligible_findings:
        # Check if finding belongs to a group for this disease
        gid = (
            f.finding_group
            or kb.group_of(hypothesis.name, f.code.code)
            or kb.group_of(hypothesis.name, f.code.display)
        )
        if gid:
            grouped_findings.setdefault(gid, []).append(f)
        else:
            ungrouped_findings.append(f)

    # Helper to lookup verdict for finding and this hypothesis
    def get_verdict(f_id: str) -> Verdict | None:
        if (f_id, hypothesis.id) in verdicts_by_finding_id:
            return verdicts_by_finding_id[(f_id, hypothesis.id)]
        if (f_id, hypothesis.name) in verdicts_by_finding_id:
            return verdicts_by_finding_id[(f_id, hypothesis.name)]
        if (f_id, hypothesis.name.lower()) in verdicts_by_finding_id:
            return verdicts_by_finding_id[(f_id, hypothesis.name.lower())]
        return verdicts_by_finding_id.get(f_id)

    # 1. Process Finding Groups
    for gid, group_members in grouped_findings.items():
        # Check if group has a combined LR entry
        combined_entry = kb.lr(hypothesis.name, gid)
        # Check if any member has a verified verdict
        member_verdicts = [
            get_verdict(f.id) for f in group_members if get_verdict(f.id) is not None
        ]
        has_support = any(v and v.result == VerdictResult.SUPPORT for v in member_verdicts)

        if combined_entry and combined_entry.is_group_combined and has_support:
            lr_val = combined_entry.lr_positive if combined_entry.lr_positive else 1.0
            lr_val = clip_expert_opinion(lr_val, combined_entry.quality)
            log_odds += math.log(lr_val)
            first_v_id = next(
                (v.verdict_id for v in member_verdicts if v and v.result == VerdictResult.SUPPORT),
                "v-group",
            )
            lr_trail.append(
                LRUsed(
                    finding_or_group=gid,
                    lr=lr_val,
                    kb_entry=combined_entry.id,
                    verdict_id=first_v_id,
                )
            )
        else:
            # Fallback: take strongest single LR among group members
            best_lr = 1.0
            best_entry = None
            best_v_id = None
            for f in group_members:
                v = get_verdict(f.id)
                if not v or v.result not in (VerdictResult.SUPPORT, VerdictResult.REFUTE):
                    continue
                is_present = f.assertion == "present"
                entry = kb.lr(hypothesis.name, f.code.code) or kb.lr(
                    hypothesis.name, f.code.display
                )
                if entry:
                    chosen_lr = entry.lr_positive if is_present else entry.lr_negative
                    if chosen_lr and abs(math.log(chosen_lr)) > abs(math.log(best_lr)):
                        best_lr = chosen_lr
                        best_entry = entry
                        best_v_id = v.verdict_id

            if best_entry and best_lr != 1.0 and best_v_id:
                best_lr = clip_expert_opinion(best_lr, best_entry.quality)
                log_odds += math.log(best_lr)
                lr_trail.append(
                    LRUsed(
                        finding_or_group=best_entry.finding.display,
                        lr=best_lr,
                        kb_entry=best_entry.id,
                        verdict_id=best_v_id,
                    )
                )

    # 2. Process Ungrouped Findings
    for f in ungrouped_findings:
        v = get_verdict(f.id)
        if not v or v.result not in (VerdictResult.SUPPORT, VerdictResult.REFUTE):
            # 07 B2 rule 2: unverified links do not move score
            continue

        is_present = f.assertion == "present"
        entry = kb.lr(hypothesis.name, f.code.code) or kb.lr(hypothesis.name, f.code.display)
        if not entry:
            continue

        raw_lr = entry.lr_positive if is_present else entry.lr_negative
        if raw_lr is None or raw_lr <= 0:
            continue

        # 07 B2: Verdict direction agreement check
        # SUPPORT must agree with LR > 1, REFUTE with LR < 1
        if v.result == VerdictResult.SUPPORT and raw_lr < 1.0:
            flagged_kb_entries.append(entry.id)
            continue
        if v.result == VerdictResult.REFUTE and raw_lr > 1.0:
            flagged_kb_entries.append(entry.id)
            continue

        effective_lr = clip_expert_opinion(raw_lr, entry.quality)
        log_odds += math.log(effective_lr)
        lr_trail.append(
            LRUsed(
                finding_or_group=entry.finding.display,
                lr=effective_lr,
                kb_entry=entry.id,
                verdict_id=v.verdict_id,
            )
        )

    # posterior_odds = exp(log_odds)
    # p_raw = posterior_odds / (1 + posterior_odds)
    posterior_odds = math.exp(log_odds)
    p_raw = posterior_odds / (1.0 + posterior_odds)

    return ScoreResult(
        prior=prior,
        p_raw=p_raw,
        lr_trail=lr_trail,
        flagged_kb_entries=flagged_kb_entries,
    )
