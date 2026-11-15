"""Phase 2 Ablation Evaluation Harness.

Compares:
  1. LLM-only (zero tools, naive prompting)
  2. KB-only (Phase 1 deterministic core)
  3. Full system (Phase 2 hybrid with verifiers and Bayes scoring)

Owner: Kusuma (Control, screen and measurement).
Docs: docs/11-evaluation.md section 3 & docs/ROADMAP.md Phase 2 tasks.
"""

import json
import time
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from eval.harness import EvalMetricResult, compute_ranking_metrics
from src.common.clock import FixedClock, SequentialIdFactory
from src.common.errors import LLMInvalidOutput, LLMUnavailable
from src.common.llm import LLMClient
from src.common.types import State
from src.graph.client import CaseGraphStorage, GraphClient
from src.ingestion.ddxplus import map_ddxplus_case_to_findings
from src.orchestrator.engine import Deps, Run, step
from src.reasoning.corpus import GuidelineCorpus
from src.reasoning.kb import KB
from src.verifiers.citation_judge import CitationEntailmentJudge
from src.verifiers.kb_link_checker import KBLinkChecker
from src.verifiers.lab_interpreter import LabInterpreter
from src.verifiers.mnm_checker import MNMChecker
from src.verifiers.timeline_checker import TimelineChecker


class VariantMetrics(BaseModel):
    variant_name: str
    description: str
    metrics: EvalMetricResult | None
    avg_latency_ms: float
    total_tokens: int
    estimated_cost_usd: float


class AblationReport(BaseModel):
    benchmark_name: str = "DDXPlus Sample Fever Ablation (Phase 2)"
    evaluated_at: str
    total_cases: int
    variants: dict[str, VariantMetrics]
    summary_findings: list[str]


def evaluate_llm_only(
    cases_raw: list[dict[str, Any]],
    llm: LLMClient | None,
) -> tuple[EvalMetricResult | None, float, int]:
    """Variant 1: the proposer model asked directly for a differential (no KB, no Bayes).

    Runs only when an LLM is configured. Returns (None, 0, 0) otherwise. There are no
    hand-written "simulated LLM" answers.
    """
    if llm is None:
        return None, 0.0, 0
    from eval.eval_local_cases import DIFFERENTIAL_SCHEMA

    evaluated: list[dict[str, Any]] = []
    total_tokens = 0
    t0 = time.monotonic()
    for case_data in cases_raw:
        context, findings, ground_truth, is_mnm = map_ddxplus_case_to_findings(case_data)
        try:
            res = llm.complete_json(
                role="proposer",
                prompt_id="differential",
                prompt_version="v1",
                inputs={
                    "context": context.model_dump(),
                    "findings": [
                        {"display": f.code.display, "assertion": f.assertion} for f in findings
                    ],
                },
                output_schema=DIFFERENTIAL_SCHEMA,
            )
            candidates = res.output["ranked_diagnoses"][:5]
            total_tokens += res.tokens_in + res.tokens_out
        except (LLMUnavailable, LLMInvalidOutput):
            candidates = []
        gt = ground_truth.lower()
        evaluated.append(
            {
                "case_id": case_data["case_id"],
                "ground_truth": ground_truth,
                "ranked_hypotheses": candidates,
                "must_not_miss_ground_truth": is_mnm,
                "must_not_miss_retained": any(c.lower() == gt for c in candidates),
            }
        )
    avg_latency = (time.monotonic() - t0) * 1000 / max(1, len(cases_raw))
    return compute_ranking_metrics(evaluated), avg_latency, total_tokens


def evaluate_kb_only(
    cases_raw: list[dict[str, Any]],
    kb: KB,
) -> tuple[EvalMetricResult, float, int]:
    """Variant 2: KB-only Phase 1 deterministic core (zero LLM calls)."""
    evaluated: list[dict[str, Any]] = []
    verifiers = [KBLinkChecker(), LabInterpreter(), MNMChecker()]
    clock = FixedClock("2026-11-14T10:00:00Z")
    id_factory = SequentialIdFactory()
    total_latency_ms = 0.0

    for case_data in cases_raw:
        cid = case_data["case_id"]
        context, findings, ground_truth, is_mnm = map_ddxplus_case_to_findings(case_data)

        storage = CaseGraphStorage(cid, context)
        for f in findings:
            storage.findings[f.id] = f

        def graph_factory(
            component: str,
            c_id: str = cid,
            st: CaseGraphStorage = storage,
            clk: FixedClock = clock,
            idf: SequentialIdFactory = id_factory,
        ):
            return GraphClient(component, "0.1.0", c_id, st, clk, idf)

        deps = Deps(
            graph_factory=graph_factory,
            kb=kb,
            verifiers=verifiers,
            clock=clock,
            id_factory=id_factory,
            llm=None,  # No LLM
            max_rounds=1,
        )

        run = Run(run_id=f"run-kbonly-{cid}", encounter_id=cid, state=State.INTAKE)
        t0 = time.monotonic()
        steps = 0
        while run.state != State.WAIT_FOR_CLINICIAN and steps < 25:
            run = step(run, deps)
            steps += 1
        run = step(run, deps)
        lat = (time.monotonic() - t0) * 1000
        total_latency_ms += lat

        view = graph_factory("eval_harness").view()
        top_hyps = [h.name for h in view.top_hypotheses(k=5)]

        mnm_retained = True
        if is_mnm:
            mnm_retained = any(
                h.name.lower() == ground_truth.lower() and h.status != "ruled_out"
                for h in view.hypotheses
            )

        evaluated.append(
            {
                "case_id": cid,
                "ground_truth": ground_truth,
                "ranked_hypotheses": top_hyps,
                "must_not_miss_ground_truth": is_mnm,
                "must_not_miss_retained": mnm_retained,
            }
        )

    metrics = compute_ranking_metrics(evaluated)
    avg_latency = total_latency_ms / max(1, len(cases_raw))
    return metrics, avg_latency, 0


def evaluate_full_system(
    cases_raw: list[dict[str, Any]],
    kb: KB,
    corpus: GuidelineCorpus,
    llm: LLMClient | None,
) -> tuple[EvalMetricResult, float, int]:
    """Variant 3: Phase 2 full hybrid system (KB + LLM Proposer + DA + Citation Judge + Verifiers + Bayes)."""
    evaluated: list[dict[str, Any]] = []
    verifiers = [
        KBLinkChecker(),
        LabInterpreter(),
        MNMChecker(),
        TimelineChecker(),
    ]
    if llm is not None:
        verifiers.append(CitationEntailmentJudge(corpus=corpus, llm=llm))
    clock = FixedClock("2026-11-14T10:00:00Z")
    id_factory = SequentialIdFactory()
    total_latency_ms = 0.0
    total_tokens = 0

    for case_data in cases_raw:
        cid = case_data["case_id"]
        context, findings, ground_truth, is_mnm = map_ddxplus_case_to_findings(case_data)

        storage = CaseGraphStorage(cid, context)
        for f in findings:
            storage.findings[f.id] = f

        def graph_factory(
            component: str,
            c_id: str = cid,
            st: CaseGraphStorage = storage,
            clk: FixedClock = clock,
            idf: SequentialIdFactory = id_factory,
        ):
            return GraphClient(component, "0.1.0", c_id, st, clk, idf)

        deps = Deps(
            graph_factory=graph_factory,
            kb=kb,
            verifiers=verifiers,
            clock=clock,
            id_factory=id_factory,
            llm=llm,
            max_rounds=2,
        )

        run = Run(run_id=f"run-full-{cid}", encounter_id=cid, state=State.INTAKE)
        t0 = time.monotonic()
        steps = 0
        while run.state != State.WAIT_FOR_CLINICIAN and steps < 30:
            run = step(run, deps)
            steps += 1
        run = step(run, deps)
        lat = (time.monotonic() - t0) * 1000
        total_latency_ms += lat
        tokens_used = 100000 - run.budget.tokens_left
        total_tokens += tokens_used

        view = graph_factory("eval_harness").view()
        top_hyps = [h.name for h in view.top_hypotheses(k=5)]

        mnm_retained = True
        if is_mnm:
            mnm_retained = any(
                h.name.lower() == ground_truth.lower() and h.status != "ruled_out"
                for h in view.hypotheses
            )

        evaluated.append(
            {
                "case_id": cid,
                "ground_truth": ground_truth,
                "ranked_hypotheses": top_hyps,
                "must_not_miss_ground_truth": is_mnm,
                "must_not_miss_retained": mnm_retained,
            }
        )

    metrics = compute_ranking_metrics(evaluated)
    avg_latency = total_latency_ms / max(1, len(cases_raw))
    return metrics, avg_latency, total_tokens


def run_phase2_ablations(
    sample_file_path: str = "eval/data/ddxplus_sample.json",
    kb_path: str = "kb/",
    corpus_path: str = "corpus/fever_guidelines.yaml",
    report_output_path: str = "eval/reports/phase2_ablation.json",
) -> AblationReport:
    """Execute complete 3-way ablation comparison and output structured report."""
    with open(sample_file_path) as f:
        cases_raw = json.load(f)

    clock = FixedClock("2026-11-14T10:00:00Z")
    kb = KB.load(kb_path)
    corpus = GuidelineCorpus.load(corpus_path)
    llm = LLMClient.from_env(clock=clock)

    # 1. LLM Only (only with a configured LLM)
    m_llm, lat_llm, tok_llm = evaluate_llm_only(cases_raw, llm)
    v_llm = VariantMetrics(
        variant_name="LLM-only",
        description="Proposer model asked directly for a differential (no KB, no Bayes)"
        if m_llm
        else "NOT RUN: no LLM configured (docs/DEMO.md)",
        metrics=m_llm,
        avg_latency_ms=round(lat_llm, 2),
        total_tokens=tok_llm,
        estimated_cost_usd=round(tok_llm * 0.0000002, 5),
    )

    # 2. KB Only
    m_kb, lat_kb, tok_kb = evaluate_kb_only(cases_raw, kb)
    v_kb = VariantMetrics(
        variant_name="KB-only",
        description="Deterministic core (KB priors, Bayes log-odds, deterministic verifiers, zero LLM)",
        metrics=m_kb,
        avg_latency_ms=round(lat_kb, 2),
        total_tokens=tok_kb,
        estimated_cost_usd=0.0,
    )

    # 3. Full System
    m_full, lat_full, tok_full = evaluate_full_system(cases_raw, kb, corpus, llm)
    v_full = VariantMetrics(
        variant_name="Full System (Phase 2)",
        description="KB + MNM + proposer + devil's advocate + judge + Bayes"
        if llm is not None
        else "LLM off: identical to KB-only except extra verifiers (no LLM configured)",
        metrics=m_full,
        avg_latency_ms=round(lat_full, 2),
        total_tokens=tok_full,
        estimated_cost_usd=round(tok_full * 0.0000002, 5),
    )

    summary_findings = [
        f"KB-only: top-5 {v_kb.metrics.top_5_accuracy:.0%}, MNM recall {v_kb.metrics.must_not_miss_recall:.0%}.",
        f"Full system: top-5 {v_full.metrics.top_5_accuracy:.0%}, tokens {tok_full}."
        + ("" if llm is not None else " (LLM off, so this equals KB-only)"),
        "LLM-only: " + ("ran" if m_llm else "not run (no LLM configured)"),
        "DDXPlus is synthetic and not India-specific; these numbers are a pipeline check only.",
    ]

    report = AblationReport(
        evaluated_at=clock.iso_now(),
        total_cases=len(cases_raw),
        variants={
            "llm_only": v_llm,
            "kb_only": v_kb,
            "full_system": v_full,
        },
        summary_findings=summary_findings,
    )

    out_file = Path(report_output_path)
    out_file.parent.mkdir(parents=True, exist_ok=True)
    with open(out_file, "w") as f:
        json.dump(report.model_dump(), f, indent=2)

    return report


if __name__ == "__main__":
    rep = run_phase2_ablations()
    print("=" * 60)
    print("Phase 2 Ablation Evaluation Results:")
    print("=" * 60)
    for v in rep.variants.values():
        print(f"\n--- {v.variant_name} ---")
        if v.metrics is None:
            print(v.description)
            continue
        print(f"Top-1 Accuracy: {v.metrics.top_1_accuracy * 100:.1f}%")
        print(f"Top-3 Accuracy: {v.metrics.top_3_accuracy * 100:.1f}%")
        print(f"Top-5 Accuracy: {v.metrics.top_5_accuracy * 100:.1f}%")
        print(f"MRR:            {v.metrics.mean_reciprocal_rank:.4f}")
        print(f"MNM Recall:     {v.metrics.must_not_miss_recall * 100:.1f}%")
        print(f"Avg Latency:    {v.avg_latency_ms:.1f} ms")
        print(f"Total Tokens:   {v.total_tokens}")
        print(f"Estimated Cost: ${v.estimated_cost_usd:.5f}")
    print("\nSummary Findings:")
    for finding in rep.summary_findings:
        print(f" * {finding}")
