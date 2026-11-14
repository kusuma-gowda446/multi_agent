"""Automated benchmark runner evaluating deterministic core on synthetic DDXPlus sample.

Owner: Kusuma (Control, screen and measurement).
Docs: docs/11-evaluation.md section 2 & docs/team/kusuma.md Phase 1 task 3.
"""

import json
from pathlib import Path
from typing import Any

from eval.harness import EvalMetricResult, compute_ranking_metrics
from src.common.clock import FixedClock, SequentialIdFactory
from src.common.types import State
from src.graph.client import CaseGraphStorage, GraphClient
from src.ingestion.ddxplus import map_ddxplus_case_to_findings
from src.orchestrator.engine import Deps, Run, step
from src.reasoning.kb import KB
from src.verifiers.kb_link_checker import KBLinkChecker
from src.verifiers.lab_interpreter import LabInterpreter
from src.verifiers.mnm_checker import MNMChecker


def run_ddxplus_benchmark(
    sample_file_path: str = "eval/data/ddxplus_sample.json",
    kb_path: str = "kb/",
) -> EvalMetricResult:
    """Run Phase 1 deterministic differential diagnosis on all DDXPlus sample cases."""
    with open(sample_file_path) as f:
        cases_raw = json.load(f)

    kb = KB.load(kb_path)
    verifiers = [KBLinkChecker(), LabInterpreter(), MNMChecker()]

    evaluated_cases: list[dict[str, Any]] = []

    for case_data in cases_raw:
        case_id = case_data["case_id"]
        context, findings, ground_truth, is_mnm = map_ddxplus_case_to_findings(case_data)

        # Build in-memory graph
        storage = CaseGraphStorage(case_id, context)
        for f in findings:
            storage.findings[f.id] = f

        clock = FixedClock("2026-11-14T10:00:00Z")
        id_factory = SequentialIdFactory()

        def graph_factory(
            component: str,
            cid: str = case_id,
            st: CaseGraphStorage = storage,
            clk: FixedClock = clock,
            idf: SequentialIdFactory = id_factory,
        ):
            return GraphClient(component, "0.1.0", cid, st, clk, idf)

        deps = Deps(
            graph_factory=graph_factory,
            kb=kb,
            verifiers=verifiers,
            clock=clock,
            id_factory=id_factory,
            max_rounds=2,
        )

        run = Run(run_id=f"run-{case_id}", encounter_id=case_id, state=State.INTAKE)

        # Run state machine until Checkpoint 2
        max_steps = 25
        steps_count = 0
        while run.state != State.WAIT_FOR_CLINICIAN and steps_count < max_steps:
            run = step(run, deps)
            steps_count += 1
        # Step into WAIT_FOR_CLINICIAN to enter pause
        run = step(run, deps)

        client = graph_factory("eval_harness")
        view = client.view()
        top_hyps = [h.name for h in view.top_hypotheses(k=5)]

        # Check if must-not-miss was retained
        mnm_retained = True
        if is_mnm:
            mnm_retained = any(
                h.name.lower() in ground_truth.lower() or ground_truth.lower() in h.name.lower()
                for h in view.hypotheses
            )

        evaluated_cases.append(
            {
                "case_id": case_id,
                "ground_truth": ground_truth,
                "ranked_hypotheses": top_hyps,
                "must_not_miss_ground_truth": is_mnm,
                "must_not_miss_retained": mnm_retained,
            }
        )

    metrics = compute_ranking_metrics(evaluated_cases)

    # Save report
    report_dir = Path("eval/reports")
    report_dir.mkdir(parents=True, exist_ok=True)
    report_path = report_dir / "phase1_benchmark.json"
    with open(report_path, "w", encoding="utf-8") as f:
        json.dump(
            {
                "phase": "phase-1",
                "sample_cases": len(cases_raw),
                "kb_version": kb.version,
                "metrics": metrics.model_dump(),
            },
            f,
            indent=2,
        )

    return metrics


if __name__ == "__main__":
    result = run_ddxplus_benchmark()
    print("Benchmark complete:")
    print(f"Total cases: {result.total_cases}")
    print(f"Top-1 Accuracy: {result.top_1_accuracy * 100:.1f}%")
    print(f"Top-3 Accuracy: {result.top_3_accuracy * 100:.1f}%")
    print(f"Top-5 Accuracy: {result.top_5_accuracy * 100:.1f}%")
    print(f"MRR: {result.mean_reciprocal_rank:.4f}")
    print(f"Must-Not-Miss Recall: {result.must_not_miss_recall * 100:.1f}%")
