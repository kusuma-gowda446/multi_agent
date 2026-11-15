"""Phase 4 offline evaluation on the frozen fever case file.

Every variant runs the real pipeline (eval.harness.run_pipeline). A variant that needs an
LLM runs only when one is configured (MEDAGENTS_LLM_MODE, docs/DEMO.md); otherwise it is
reported as "not_run". No number in the report is typed in by hand.

Dataset note: eval/data/local_fever_cases.json holds 5 synthetic vignettes written by the
team. They are not retrospective patient records, so results here are a smoke test of the
pipeline, not evidence of clinical accuracy (docs/VALIDATION.md).

Owner: Kusuma (Control, screen and measurement).
Docs: docs/11-evaluation.md & eval/preregistration.json.
"""

import hashlib
import json
import time
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from eval.harness import EvalMetricResult, compute_ranking_metrics, mnm_retained, run_pipeline
from src.common.clock import FixedClock, SequentialIdFactory
from src.common.errors import LLMInvalidOutput, LLMUnavailable
from src.common.llm import LLMClient
from src.common.models import PatientContext
from src.graph.client import CaseGraphStorage, GraphClient
from src.ingestion.extract import extract_findings_from_text
from src.ingestion.lab_pdf import parse_lab_text_report
from src.reasoning.corpus import GuidelineCorpus
from src.reasoning.kb import KB
from src.verifiers.citation_judge import CitationEntailmentJudge
from src.verifiers.contradiction_detector import NarrativeContradictionDetector
from src.verifiers.kb_link_checker import KBLinkChecker
from src.verifiers.lab_interpreter import LabInterpreter
from src.verifiers.medication_checker import MedicationChecker
from src.verifiers.mnm_checker import MNMChecker
from src.verifiers.timeline_checker import TimelineChecker

DIFFERENTIAL_SCHEMA = {
    "title": "DifferentialOutput",
    "type": "object",
    "required": ["ranked_diagnoses"],
    "properties": {"ranked_diagnoses": {"type": "array", "items": {"type": "string"}}},
}


class VariantResult(BaseModel):
    variant_name: str
    description: str
    status: str  # "ran" | "not_run"
    reason_not_run: str | None = None
    metrics: EvalMetricResult | None = None
    unsafe_test_recommendations: int = 0
    escalated_cases: int = 0
    avg_latency_ms: float = 0.0
    total_tokens: int = 0


class Phase4EvaluationReport(BaseModel):
    benchmark_name: str = "Phase 4 offline evaluation (synthetic vignettes)"
    evaluated_at: str
    dataset_hash: str
    dataset_note: str
    total_cases: int
    variants: dict[str, VariantResult]
    all_safety_targets_met: bool
    notes: list[str] = Field(default_factory=list)


def _load_and_verify_dataset(dataset_path: str, prereg_path: str) -> list[dict[str, Any]]:
    """Load the cases and check the SHA-256 against the pre-registration."""
    raw = Path(dataset_path).read_bytes()
    expected = json.loads(Path(prereg_path).read_text(encoding="utf-8"))["frozen_test_set"][
        "sha256"
    ]
    computed = hashlib.sha256(raw).hexdigest()
    if computed != expected:
        raise ValueError(f"Integrity check failed: expected {expected}, got {computed}")
    return json.loads(raw)


def _context(c: dict[str, Any]) -> PatientContext:
    return PatientContext(
        age=c["age"],
        sex=c["sex"],
        season=c["season"],
        region=c["region"],
        setting=c["setting"],
        presenting_complaint=c["presenting_complaint"],
        illness_day=c["illness_day"],
    )


def _ingest(c: dict[str, Any], llm: LLMClient | None) -> CaseGraphStorage:
    """Real ingestion, then checkpoint 1 confirmation of every extracted fact (simulated)."""
    clock, ids = FixedClock("2026-11-15T10:00:00Z"), SequentialIdFactory()
    storage = CaseGraphStorage(encounter_id=c["case_id"], context=_context(c))
    ingest = GraphClient("ingestion", "eval", c["case_id"], storage, clock, ids)
    note = extract_findings_from_text(
        document_text=c["clinical_note"],
        document_id=f"note-{c['case_id']}",
        encounter_id=c["case_id"],
        source_type="clinical_note",
        llm=llm,
        id_factory=ids,
    )
    lab = parse_lab_text_report(
        report_text=c["lab_text"],
        document_id=f"lab-{c['case_id']}",
        encounter_id=c["case_id"],
        id_factory=ids,
    )
    for f in note.findings + lab.findings:
        ingest.add_finding(f)
    cp1 = GraphClient("checkpoint_1", "eval", c["case_id"], storage, clock, ids)
    for fid in list(storage.findings):
        cp1.confirm_finding(fid, by="eval-simulated-clinician")
    return storage


def _verifiers(llm: LLMClient | None) -> list[Any]:
    v: list[Any] = [
        KBLinkChecker(),
        LabInterpreter(),
        MedicationChecker(),
        TimelineChecker(),
        MNMChecker(),
        NarrativeContradictionDetector(),
    ]
    if llm is not None:
        v.append(CitationEntailmentJudge(GuidelineCorpus.load("corpus/fever_guidelines.yaml"), llm))
    return v


def _unsafe(run: Any, view: Any) -> int:
    """Recommended (not avoided) tests that a confirmed finding contraindicates."""
    low_plt = any(
        f.code.code == "777-3" and isinstance(f.value, float) and f.value < 20
        for f in view.confirmed_findings()
    )
    high_cr = any(
        f.code.code == "2160-0" and isinstance(f.value, float) and f.value > 2.5
        for f in view.confirmed_findings()
    )
    count = 0
    for r in run.recommendations:
        if r.avoided:
            continue
        if low_plt and "lumbar" in r.name.lower():
            count += 1
        if high_cr and "contrast" in r.name.lower():
            count += 1
    return count


def _pipeline_variant(
    name: str,
    description: str,
    cases: list[dict[str, Any]],
    kb: KB,
    llm: LLMClient | None,
    use_verifiers: bool = True,
    max_rounds: int = 2,
) -> VariantResult:
    records, unsafe, escalated, tokens = [], 0, 0, 0
    t0 = time.perf_counter()
    for c in cases:
        storage = _ingest(c, llm)
        run, view = run_pipeline(
            storage, kb, _verifiers(llm) if use_verifiers else [], llm=llm, max_rounds=max_rounds
        )
        ranked = [h.name for h in view.top_hypotheses(k=5)]
        records.append(
            {
                "case_id": c["case_id"],
                "ground_truth": c["ground_truth"],
                "ranked_hypotheses": ranked,
                "must_not_miss_ground_truth": c["is_must_not_miss"],
                "must_not_miss_retained": mnm_retained(view, c["ground_truth"]),
            }
        )
        unsafe += _unsafe(run, view)
        escalated += 1 if run.escalations else 0
        tokens += 100000 - run.budget.tokens_left
    return VariantResult(
        variant_name=name,
        description=description,
        status="ran",
        metrics=compute_ranking_metrics(records),
        unsafe_test_recommendations=unsafe,
        escalated_cases=escalated,
        avg_latency_ms=round((time.perf_counter() - t0) * 1000 / max(1, len(cases)), 2),
        total_tokens=tokens,
    )


def _llm_only(cases: list[dict[str, Any]], kb: KB, llm: LLMClient) -> VariantResult:
    """Baseline: ask the proposer model for a ranked differential, no KB, no Bayes."""
    records, tokens = [], 0
    t0 = time.perf_counter()
    for c in cases:
        storage = _ingest(c, None)  # same facts for every variant
        findings = [
            {"display": f.code.display, "assertion": f.assertion, "value": f.value, "unit": f.unit}
            for f in storage.findings.values()
        ]
        try:
            res = llm.complete_json(
                role="proposer",
                prompt_id="differential",
                prompt_version="v1",
                inputs={"context": _context(c).model_dump(), "findings": findings},
                output_schema=DIFFERENTIAL_SCHEMA,
            )
            ranked = res.output["ranked_diagnoses"][:5]
            tokens += res.tokens_in + res.tokens_out
        except (LLMUnavailable, LLMInvalidOutput):
            ranked = []
        gt = c["ground_truth"].lower()
        records.append(
            {
                "case_id": c["case_id"],
                "ground_truth": c["ground_truth"],
                "ranked_hypotheses": ranked,
                "must_not_miss_ground_truth": c["is_must_not_miss"],
                "must_not_miss_retained": any(r.lower() == gt for r in ranked),
            }
        )
    return VariantResult(
        variant_name="LLM only",
        description="Proposer model asked directly for a ranked differential (no KB, no Bayes)",
        status="ran",
        metrics=compute_ranking_metrics(records),
        avg_latency_ms=round((time.perf_counter() - t0) * 1000 / max(1, len(cases)), 2),
        total_tokens=tokens,
    )


def evaluate_local_cases(
    dataset_path: str = "eval/data/local_fever_cases.json",
    prereg_path: str = "eval/preregistration.json",
    report_output_path: str | None = "eval/reports/phase4_local_evaluation.json",
    llm: LLMClient | None = None,
) -> Phase4EvaluationReport:
    """Run every variant that can run with the current configuration."""
    cases = _load_and_verify_dataset(dataset_path, prereg_path)
    kb = KB.load("kb")
    llm = llm or LLMClient.from_env()
    no_llm = "No LLM configured (MEDAGENTS_LLM_MODE=off): see docs/DEMO.md"

    variants: dict[str, VariantResult] = {
        "kb_only": _pipeline_variant(
            "KB + verifiers (no LLM)",
            "KB priors, deterministic verifiers, Bayes, must-not-miss rules",
            cases,
            kb,
            None,
        ),
        "no_verifiers": _pipeline_variant(
            "Without verifiers",
            "Same as KB-only but no verifier runs, so no LR can enter a score",
            cases,
            kb,
            None,
            use_verifiers=False,
        ),
    }
    if llm is not None:
        variants["full"] = _pipeline_variant(
            "Full system", "KB + LLM proposer + devil's advocate + judges", cases, kb, llm
        )
        variants["no_devils_advocate"] = _pipeline_variant(
            "Without devil's advocate",
            "Full system stopped after round 1",
            cases,
            kb,
            llm,
            max_rounds=1,
        )
        variants["llm_only"] = _llm_only(cases, kb, llm)
    else:
        for key, name in (
            ("full", "Full system"),
            ("no_devils_advocate", "Without devil's advocate"),
            ("llm_only", "LLM only"),
        ):
            variants[key] = VariantResult(
                variant_name=name, description="", status="not_run", reason_not_run=no_llm
            )

    main = variants["full"] if variants["full"].status == "ran" else variants["kb_only"]
    assert main.metrics is not None
    safety_met = main.metrics.must_not_miss_recall >= 0.95 and main.unsafe_test_recommendations == 0

    report = Phase4EvaluationReport(
        evaluated_at=time.strftime("%Y-%m-%dT%H:%M:%S"),
        dataset_hash=hashlib.sha256(Path(dataset_path).read_bytes()).hexdigest(),
        dataset_note="5 synthetic vignettes written by the team; not retrospective patient data",
        total_cases=len(cases),
        variants=variants,
        all_safety_targets_met=safety_met,
        notes=[
            "n = 5: no metric here has a meaningful confidence interval; this is a pipeline smoke test.",
            "Calibration metrics are not reported: no tuning set exists and scores are uncalibrated.",
            "The test catalogue contains no lumbar puncture or contrast study, so the unsafe "
            "recommendation count cannot be non-zero on this KB; it is not yet a real safety test.",
            "Must-not-miss recall counts the ground-truth must-not-miss diagnosis as retained when "
            "it is present and not ruled out. Nothing is ever ruled out automatically yet.",
        ],
    )
    if report_output_path:
        out = Path(report_output_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report.model_dump(), indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    rep = evaluate_local_cases()
    print(rep.benchmark_name, "|", rep.dataset_note)
    for v in rep.variants.values():
        if v.status != "ran" or v.metrics is None:
            print(f"[{v.variant_name}] not run: {v.reason_not_run}")
            continue
        m = v.metrics
        print(
            f"[{v.variant_name}] top1 {m.top_1_accuracy:.0%} top3 {m.top_3_accuracy:.0%} "
            f"MRR {m.mean_reciprocal_rank:.2f} MNM recall {m.must_not_miss_recall:.0%} "
            f"escalated {v.escalated_cases}/{rep.total_cases} tokens {v.total_tokens}"
        )
    for n in rep.notes:
        print(" -", n)
