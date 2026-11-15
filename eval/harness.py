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
            # Exact name match only: "Malaria" must not count as "Severe malaria"
            if candidate == gt:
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
            if case["must_not_miss_retained"]:  # required: no silent default of True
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


def run_pipeline(
    storage: Any,
    kb: Any,
    verifiers: list[Any],
    llm: Any = None,
    max_rounds: int = 2,
    calibration_map: dict[str, Any] | None = None,
    start_state: Any = None,
) -> tuple[Any, Any]:
    """Run the real orchestrator on a prepared case graph until checkpoint 2.

    Returns (run, view). Used by every evaluation script, so no variant has its own
    shortcut implementation of the pipeline.
    """
    from src.common.clock import FixedClock, SequentialIdFactory
    from src.common.types import State
    from src.graph.client import GraphClient
    from src.orchestrator.engine import Deps, Run, step

    clock = FixedClock("2026-11-15T10:00:00Z")
    ids = SequentialIdFactory()
    deps = Deps(
        graph_factory=lambda role: GraphClient(
            role, "eval", storage.encounter_id, storage, clock, ids
        ),
        kb=kb,
        verifiers=verifiers,
        clock=clock,
        id_factory=ids,
        llm=llm,
        max_rounds=max_rounds,
        calibration_map=calibration_map,
    )
    run = Run(
        run_id=f"run-{storage.encounter_id}",
        encounter_id=storage.encounter_id,
        state=start_state or State.GENERATE,
    )
    for _ in range(80):
        if run.state == State.WAIT_FOR_CLINICIAN:
            break
        run = step(run, deps)
    return run, deps.graph_factory("eval").view()


def mnm_retained(view: Any, ground_truth: str) -> bool:
    """True when a must-not-miss ground-truth diagnosis is still visible (not ruled out)."""
    gt = ground_truth.strip().lower()
    return any(h.name.lower() == gt and h.status != "ruled_out" for h in view.hypotheses)
