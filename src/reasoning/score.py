"""Bayesian scoring engine with log-odds, finding grouping, and expert opinion clipping.

Owner: Deepa (Knowledge and numbers).
Docs: docs/INTERFACES.md section 8.4, docs/07-reasoning-and-scoring.md Part B & C.
"""

import math
from typing import Any

from pydantic import BaseModel, Field

from src.common.models import Finding, Hypothesis, LRUsed, PatientContext, Verdict
from src.common.types import Band, TrustTier, VerdictResult
from src.reasoning.kb import KB, Link, age_band

SCORING_TIERS = (TrustTier.T1, TrustTier.T2, TrustTier.T3, TrustTier.T4, TrustTier.T5)


class ScoreResult(BaseModel):
    """Result of scoring one hypothesis."""

    prior: float
    p_raw: float
    lr_trail: list[LRUsed]
    flagged_kb_entries: list[str] = Field(default_factory=list)
    prior_exact_match: bool = True


def clip_expert_opinion(lr: float, quality: str) -> float:
    """Clip expert-opinion LRs to safe bounds [0.5, 2.0] (07 B4)."""
    if quality == "expert-opinion":
        return max(0.5, min(2.0, lr))
    return lr


def calibrate(p_raw: float, calibration_map: dict[str, Any] | None = None) -> float:
    """Apply a fitted calibration curve to a raw posterior (07 B5).

    With no map, the raw value is returned unchanged. The caller must then show the
    result as uncalibrated: a calibration map is only valid when fitted on a tuning set
    for the current KB version.
    """
    points = calibration_map.get("points") if calibration_map else None
    if not points:
        return p_raw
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
            return y0 + t * (y1 - y0)
    return p_raw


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


class _UsedLink(BaseModel):
    finding: Finding
    link: Link
    lr: float
    verdict: Verdict


def score(
    hypothesis: Hypothesis,
    confirmed_findings: list[Finding],
    verdicts: dict[tuple[str, str], Verdict],
    kb: KB,
    context: PatientContext,
) -> ScoreResult | None:
    """Calculate posterior probability for one hypothesis using Bayes in log-odds.

    `verdicts` is keyed by (finding_id, hypothesis_id). A verdict for the same finding
    and a different hypothesis is never reused.

    An LR enters the score only when (07 B2):
      1. the finding is confirmed (T1 to T5),
      2. the link has a SUPPORT or REFUTE verdict for this hypothesis,
      3. the KB has an entry, and its direction agrees with the verdict
         (SUPPORT with LR > 1, REFUTE with LR < 1). A disagreement flags the KB entry.

    Returns None when the KB has no prior: the hypothesis is shown as unscored.
    """
    prior, exact = kb.prior_match(
        disease=hypothesis.name,
        complaint=context.presenting_complaint,
        age_band=age_band(context.age),
        season=context.season,
        region=context.region,
    )
    if prior is None or prior <= 0 or prior >= 1:
        return None

    log_odds = math.log(prior / (1.0 - prior))
    lr_trail: list[LRUsed] = []
    flagged: list[str] = []

    # Collect verified, direction-consistent links (07 B2)
    used: list[_UsedLink] = []
    for f in confirmed_findings:
        if f.trust_tier not in SCORING_TIERS:
            continue
        link = kb.find_link(hypothesis.name, f)
        if link is None:
            continue
        v = verdicts.get((f.id, hypothesis.id))
        if v is None or v.result not in (VerdictResult.SUPPORT, VerdictResult.REFUTE):
            continue
        lr = link.lr
        if lr is None or lr <= 0 or lr == 1.0:
            continue
        if (v.result == VerdictResult.SUPPORT) != (lr > 1.0):
            flagged.append(link.entry.id)
            continue
        used.append(_UsedLink(finding=f, link=link, lr=lr, verdict=v))

    # Correlated findings count once (07 B3)
    groups: dict[str, list[_UsedLink]] = {}
    singles: list[_UsedLink] = []
    for u in used:
        gid = u.link.entry.finding_group
        if gid:
            groups.setdefault(gid, []).append(u)
        else:
            singles.append(u)

    for u in singles:
        lr = clip_expert_opinion(u.lr, u.link.entry.quality)
        log_odds += math.log(lr)
        lr_trail.append(
            LRUsed(
                finding_or_group=u.link.entry.finding.display,
                lr=lr,
                kb_entry=u.link.entry.id,
                verdict_id=u.verdict.verdict_id,
            )
        )

    for gid, members in groups.items():
        combined = kb.combined_group_entry(hypothesis.name, gid)
        member_codes = kb.group_member_codes(gid)
        seen = {m.link.evidence.code: m.link.evidence.present for m in members}
        whole_pattern_seen = bool(member_codes) and set(seen) == member_codes

        chosen_lr: float | None = None
        entry = None
        if combined and whole_pattern_seen and all(seen.values()):
            chosen_lr, entry = combined.lr_positive, combined
        elif combined and whole_pattern_seen and not any(seen.values()):
            chosen_lr, entry = combined.lr_negative, combined

        if chosen_lr is None or entry is None:
            # Mixed or partial pattern: strongest single LR in the group only
            best = max(members, key=lambda m: abs(math.log(m.lr)))
            chosen_lr, entry = best.lr, best.link.entry
            label = entry.finding.display
            verdict_id = best.verdict.verdict_id
        else:
            label = gid
            verdict_id = members[0].verdict.verdict_id

        chosen_lr = clip_expert_opinion(chosen_lr, entry.quality)
        log_odds += math.log(chosen_lr)
        lr_trail.append(
            LRUsed(
                finding_or_group=label,
                lr=chosen_lr,
                kb_entry=entry.id,
                verdict_id=verdict_id,
            )
        )

    p_raw = 1.0 / (1.0 + math.exp(-log_odds))
    return ScoreResult(
        prior=prior,
        p_raw=p_raw,
        lr_trail=lr_trail,
        flagged_kb_entries=flagged,
        prior_exact_match=exact,
    )
