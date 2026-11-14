"""Evaluation harness v0 for computing top-k accuracy, MRR, and calibration.

Owner: Kusuma (Control, screen and measurement).
Docs: docs/11-evaluation.md section 2.1 & docs/team/kusuma.md Phase 1 task 3.
"""

from collections.abc import Sequence
from typing import Any

from pydantic import BaseModel, Field


class EvalMetricResult(BaseModel):
    total_cases: int
    top_1_accuracy: float
    top_3_accuracy: float
    top_5_accuracy: float
    mean_reciprocal_rank: float
    must_not_miss_recall: float
    details: list[dict[str, Any]] = Field(default_factory=list)


def compute_ranking_metrics(
    eval_cases: Sequence[dict[str, Any]],
) -> EvalMetricResult:
    """Compute top-k accuracy (k=1, 3, 5) and Mean Reciprocal Rank (MRR).

    Each eval_case dict contains:
      - 'case_id': str
      - 'ground_truth': str (condition name)
      - 'ranked_hypotheses': list of condition names in order of calibrated posterior
      - 'must_not_miss_ground_truth': bool (True if condition is dangerous)
      - 'must_not_miss_retained': bool (True if condition retained in differential/panel)
    """
    total = len(eval_cases)
    if total == 0:
        return EvalMetricResult(
            total_cases=0,
            top_1_accuracy=0.0,
            top_3_accuracy=0.0,
            top_5_accuracy=0.0,
            mean_reciprocal_rank=0.0,
            must_not_miss_recall=1.0,
        )

    top_1_hits = 0
    top_3_hits = 0
    top_5_hits = 0
    reciprocal_rank_sum = 0.0
    mnm_total = 0
    mnm_retained = 0
    details = []

    for case in eval_cases:
        gt = case["ground_truth"].strip().lower()
        ranked = [h.strip().lower() for h in case["ranked_hypotheses"]]

        rank = None
        for idx, candidate in enumerate(ranked):
            if candidate == gt or gt in candidate or candidate in gt:
                rank = idx + 1
                break

        if rank == 1:
            top_1_hits += 1
        if rank is not None and rank <= 3:
            top_3_hits += 1
        if rank is not None and rank <= 5:
            top_5_hits += 1

        rr = (1.0 / rank) if rank is not None else 0.0
        reciprocal_rank_sum += rr

        if case.get("must_not_miss_ground_truth"):
            mnm_total += 1
            if case.get("must_not_miss_retained", True):
                mnm_retained += 1

        details.append(
            {
                "case_id": case.get("case_id"),
                "ground_truth": gt,
                "rank": rank,
                "reciprocal_rank": round(rr, 4),
            }
        )

    return EvalMetricResult(
        total_cases=total,
        top_1_accuracy=round(top_1_hits / total, 4),
        top_3_accuracy=round(top_3_hits / total, 4),
        top_5_accuracy=round(top_5_hits / total, 4),
        mean_reciprocal_rank=round(reciprocal_rank_sum / total, 4),
        must_not_miss_recall=round(mnm_retained / mnm_total, 4) if mnm_total > 0 else 1.0,
        details=details,
    )
