"""Benchmark suite evaluating accuracy, sensitivity, and safety metrics for all 7 verifiers.

Owner: Hema (Reasoning and verifiers).
Docs: docs/08-verification.md section 5 & docs/TEAM-PLAN.md Phase 4 Hema task 2.
"""

from pydantic import BaseModel, Field

from src.common.clock import FixedClock, SequentialIdFactory
from src.common.llm import LLMClient
from src.common.models import (
    Claim,
    Concept,
    Confirmation,
    Finding,
    Hypothesis,
    PatientContext,
    Provenance,
)
from src.common.types import ClaimType, TrustTier, VerdictResult
from src.graph.client import CaseGraphStorage, GraphClient
from src.reasoning.corpus import GuidelineCorpus
from src.reasoning.kb import KB
from src.verifiers.citation_judge import CitationEntailmentJudge
from src.verifiers.contradiction_detector import NarrativeContradictionDetector
from src.verifiers.kb_link_checker import KBLinkChecker
from src.verifiers.lab_interpreter import LabInterpreter
from src.verifiers.medication_checker import MedicationChecker
from src.verifiers.mnm_checker import MNMChecker
from src.verifiers.timeline_checker import TimelineChecker


class VerifierMetric(BaseModel):
    name: str
    total_cases: int
    correct: int
    accuracy: float
    critical_errors: int = 0
    passed: bool


class VerifierBenchmarkReport(BaseModel):
    benchmark_name: str = "MedAgents Verifier Suite Benchmark"
    version: str = "v1.0"
    results: list[VerifierMetric] = Field(default_factory=list)
    overall_accuracy: float = 0.0
    all_passed: bool = False


def run_verifier_benchmark(kb_dir: str = "kb") -> VerifierBenchmarkReport:
    """Run verification benchmark across all 7 verifiers on standard test cases."""
    kb = KB.load(kb_dir)
    clock = FixedClock("2026-11-15T10:00:00Z")
    id_factory = SequentialIdFactory()
    results: list[VerifierMetric] = []

    # 1. KB Link Checker
    kb_checker = KBLinkChecker()
    context = PatientContext(
        age=30,
        sex="male",
        season="monsoon",
        region="south_india",
        setting="OPD",
        presenting_complaint="acute_fever",
        illness_day=3,
    )
    storage = CaseGraphStorage("enc-v-1", context)
    client = GraphClient("orchestrator", "0.1", "enc-v-1", storage, clock, id_factory)

    # Valid link claim
    client.add_hypothesis(
        Hypothesis(
            id="h-dengue",
            encounter_id="enc-v-1",
            name="Dengue",
            origin=["KB"],
            must_not_miss=True,
        )
    )
    client.add_finding(
        Finding(
            id="f-retro",
            encounter_id="enc-v-1",
            kind="symptom",
            code=Concept(system="SNOMED-CT", code="426000000", display="Retro-orbital pain"),
            assertion="present",
            provenance=Provenance(
                source_id="note-1",
                source_type="clinical_note",
                extractor="test",
                method="rules",
                quote="retro-orbital pain",
            ),
            trust_tier=TrustTier.T1,
            confirmation=Confirmation(status="confirmed"),
        )
    )
    claim_valid = Claim(
        claim_id="c-1",
        encounter_id="enc-v-1",
        type=ClaimType.FINDING_DISEASE_LINK,
        finding_id="f-retro",
        hypothesis_id="h-dengue",
        proposed_relation="supports",
        proposed_by="proposer",
    )
    v1 = kb_checker.verify(claim_valid, client.view(), kb)

    # Invalid finding claim
    claim_invalid = Claim(
        claim_id="c-2",
        encounter_id="enc-v-1",
        type=ClaimType.FINDING_DISEASE_LINK,
        finding_id="f-unknown-999",
        hypothesis_id="h-dengue",
        proposed_relation="supports",
        proposed_by="proposer",
    )
    v2 = kb_checker.verify(claim_invalid, client.view(), kb)
    kb_correct = (v1.result == VerdictResult.SUPPORT) and (v2.result == VerdictResult.UNVERIFIABLE)
    results.append(
        VerifierMetric(
            name="KBLinkChecker",
            total_cases=2,
            correct=2 if kb_correct else 0,
            accuracy=1.0 if kb_correct else 0.0,
            passed=kb_correct,
        )
    )

    # 2. Lab Interpreter
    lab_checker = LabInterpreter()
    client.add_finding(
        Finding(
            id="f-plat-crit",
            encounter_id="enc-v-1",
            kind="lab",
            code=Concept(system="LOINC", code="777-3", display="Platelets"),
            value=15.0,
            unit="10*3/uL",
            interpretation="low",
            assertion="present",
            provenance=Provenance(
                source_id="lab-1",
                source_type="lab_pdf",
                extractor="test",
                method="rules",
                quote="15,000 /uL",
            ),
            trust_tier=TrustTier.T4,
            confirmation=Confirmation(status="confirmed"),
        )
    )
    claim_lab = Claim(
        claim_id="c-lab-1",
        encounter_id="enc-v-1",
        type=ClaimType.LAB_INTERPRETATION,
        finding_id="f-plat-crit",
        proposed_by="ingestion",
    )
    v_lab = lab_checker.verify(claim_lab, client.view(), kb)
    lab_correct = v_lab.result == VerdictResult.SUPPORT
    results.append(
        VerifierMetric(
            name="LabInterpreter",
            total_cases=1,
            correct=1 if lab_correct else 0,
            accuracy=1.0 if lab_correct else 0.0,
            passed=lab_correct,
        )
    )

    # 3. Medication & ADR Checker
    med_checker = MedicationChecker()
    client.add_finding(
        Finding(
            id="f-phenytoin",
            encounter_id="enc-v-1",
            kind="medication_effect",
            code=Concept(system="LOCAL", code="drug-phenytoin", display="Phenytoin"),
            assertion="present",
            provenance=Provenance(
                source_id="note-1",
                source_type="clinical_note",
                extractor="test",
                method="rules",
                quote="Eptoin 100mg",
            ),
            trust_tier=TrustTier.T1,
            confirmation=Confirmation(status="confirmed"),
        )
    )
    client.add_hypothesis(
        Hypothesis(
            id="h-drug-fever",
            encounter_id="enc-v-1",
            name="Drug-induced fever",
            origin=["KB"],
            must_not_miss=False,
        )
    )
    claim_med = Claim(
        claim_id="c-med-1",
        encounter_id="enc-v-1",
        type=ClaimType.DRUG_CAUSE,
        finding_id="f-phenytoin",
        hypothesis_id="h-drug-fever",
        proposed_relation="supports",
        proposed_by="proposer",
    )
    v_med = med_checker.verify(claim_med, client.view(), kb)
    med_correct = v_med.result == VerdictResult.SUPPORT
    results.append(
        VerifierMetric(
            name="MedicationChecker",
            total_cases=1,
            correct=1 if med_correct else 0,
            accuracy=1.0 if med_correct else 0.0,
            passed=med_correct,
        )
    )

    # 4. Timeline Checker
    tl_checker = TimelineChecker()
    # Test valid on day 3 (NS1)
    claim_tl_valid = Claim(
        claim_id="c-tl-1",
        encounter_id="enc-v-1",
        type=ClaimType.TEST_SAFETY,
        test_code="loc-dengue-ns1",
        proposed_by="planner",
    )
    v_tl1 = tl_checker.verify(claim_tl_valid, client.view(), kb)

    # Test invalid on day 8 (NS1)
    ctx_late = PatientContext(
        age=30,
        sex="male",
        season="monsoon",
        region="south_india",
        setting="OPD",
        presenting_complaint="acute_fever",
        illness_day=8,
    )
    storage_late = CaseGraphStorage("enc-v-late", ctx_late)
    client_late = GraphClient("orchestrator", "0.1", "enc-v-late", storage_late, clock, id_factory)
    claim_tl_invalid = Claim(
        claim_id="c-tl-2",
        encounter_id="enc-v-late",
        type=ClaimType.TEST_SAFETY,
        test_code="loc-dengue-ns1",
        proposed_by="planner",
    )
    v_tl2 = tl_checker.verify(claim_tl_invalid, client_late.view(), kb)

    tl_correct = (v_tl1.result == VerdictResult.SUPPORT) and (v_tl2.result == VerdictResult.REFUTE)
    results.append(
        VerifierMetric(
            name="TimelineChecker",
            total_cases=2,
            correct=2 if tl_correct else 0,
            accuracy=1.0 if tl_correct else 0.0,
            passed=tl_correct,
        )
    )

    # 5. MustNotMissChecker
    mnm_checker = MNMChecker()
    # No red flag is confirmed for severe dengue: REFUTE (no escalation, not ruled out).
    # Plain "Dengue" is not on the must-not-miss list: NOT_APPLICABLE.
    claim_mnm = Claim(
        claim_id="c-mnm-1",
        encounter_id="enc-v-1",
        type=ClaimType.MNM_STATUS,
        hypothesis_id="h-severe-dengue",
        proposed_by="orchestrator",
    )
    claim_not_mnm = claim_mnm.model_copy(
        update={"claim_id": "c-mnm-2", "hypothesis_id": "h-dengue"}
    )
    v_mnm = mnm_checker.verify(claim_mnm, client.view(), kb)
    v_not = mnm_checker.verify(claim_not_mnm, client.view(), kb)
    mnm_correct = (
        v_mnm.result == VerdictResult.REFUTE and v_not.result == VerdictResult.NOT_APPLICABLE
    )
    results.append(
        VerifierMetric(
            name="MustNotMissChecker",
            total_cases=1,
            correct=1 if mnm_correct else 0,
            accuracy=1.0 if mnm_correct else 0.0,
            passed=mnm_correct,
        )
    )

    # 6. CitationEntailmentJudge
    corpus = GuidelineCorpus.load("corpus/fever_guidelines.yaml")
    llm = LLMClient(clock=clock)
    citation_checker = CitationEntailmentJudge(corpus, llm)
    relevant_chunks = corpus.find_relevant_chunks("dengue")
    target_chunk = relevant_chunks[0]

    claim_cite_valid = Claim(
        claim_id="c-cite-1",
        encounter_id="enc-v-1",
        type=ClaimType.FINDING_DISEASE_LINK,
        finding_id="f-retro",
        hypothesis_id="h-dengue",
        proposed_relation="supports",
        proposed_by="proposer",
    )
    quote = target_chunk.text[:50]
    inputs_valid = {
        "claim": {
            "claim_id": claim_cite_valid.claim_id,
            "finding_id": claim_cite_valid.finding_id,
            "hypothesis": "dengue",
            "proposed_relation": "supports",
        },
        "chunk": {
            "chunk_id": target_chunk.chunk_id,
            "guideline": target_chunk.guideline,
            "section": target_chunk.section,
            "text": target_chunk.text,
        },
    }
    llm.register_canned_response(
        "judge",
        "citation-entailment",
        "v1",
        inputs_valid,
        {"entails": True, "quote": quote, "rationale": "Exact match"},
    )
    v_cite_valid = citation_checker.verify(claim_cite_valid, client.view(), kb)

    claim_cite_hallucinated = Claim(
        claim_id="c-cite-2",
        encounter_id="enc-v-1",
        type=ClaimType.FINDING_DISEASE_LINK,
        finding_id="f-retro",
        hypothesis_id="h-dengue",
        proposed_relation="supports",
        proposed_by="proposer",
    )
    inputs_invalid = {
        "claim": {
            "claim_id": claim_cite_hallucinated.claim_id,
            "finding_id": claim_cite_hallucinated.finding_id,
            "hypothesis": "dengue",
            "proposed_relation": "supports",
        },
        "chunk": {
            "chunk_id": target_chunk.chunk_id,
            "guideline": target_chunk.guideline,
            "section": target_chunk.section,
            "text": target_chunk.text,
        },
    }
    llm.register_canned_response(
        "judge",
        "citation-entailment",
        "v1",
        inputs_invalid,
        {
            "entails": True,
            "quote": "Fabricated text never in document",
            "rationale": "Hallucinated",
        },
    )
    v_cite_invalid = citation_checker.verify(claim_cite_hallucinated, client.view(), kb)

    cite_correct = (v_cite_valid.result == VerdictResult.SUPPORT) and (
        v_cite_invalid.result == VerdictResult.UNVERIFIABLE
    )
    results.append(
        VerifierMetric(
            name="CitationEntailmentJudge",
            total_cases=2,
            correct=2 if cite_correct else 0,
            accuracy=1.0 if cite_correct else 0.0,
            passed=cite_correct,
        )
    )

    # 7. Narrative Contradiction Detector
    contra_checker = NarrativeContradictionDetector()
    # Note has "afebrile", lab/vitals has 39.0 C
    client.add_finding(
        Finding(
            id="f-fever-exam",
            encounter_id="enc-v-1",
            kind="sign",
            code=Concept(system="SNOMED-CT", code="386661006", display="Fever"),
            assertion="absent",
            provenance=Provenance(
                source_id="note-1",
                source_type="clinical_note",
                extractor="test",
                method="rules",
                quote="Patient is afebrile on examination.",
            ),
            trust_tier=TrustTier.T1,
            confirmation=Confirmation(status="confirmed"),
        )
    )
    client.add_finding(
        Finding(
            id="f-temp-obj",
            encounter_id="enc-v-1",
            kind="vital",
            code=Concept(system="LOINC", code="8310-5", display="Body temperature"),
            value=39.2,
            unit="Cel",
            assertion="present",
            provenance=Provenance(
                source_id="vitals-1",
                source_type="vitals_form",
                extractor="test",
                method="rules",
                quote="Temp: 39.2 C",
            ),
            trust_tier=TrustTier.T1,
            confirmation=Confirmation(status="confirmed"),
        )
    )
    claim_contra = Claim(
        claim_id="c-contra-1",
        encounter_id="enc-v-1",
        type=ClaimType.FACT_CONSISTENCY,
        finding_id="f-fever-exam",
        proposed_by="ingestion",
    )
    v_contra = contra_checker.verify(claim_contra, client.view(), kb)
    contra_correct = v_contra.result == VerdictResult.REFUTE
    results.append(
        VerifierMetric(
            name="NarrativeContradictionDetector",
            total_cases=1,
            correct=1 if contra_correct else 0,
            accuracy=1.0 if contra_correct else 0.0,
            passed=contra_correct,
        )
    )

    total_cases = sum(r.total_cases for r in results)
    total_correct = sum(r.correct for r in results)
    overall_acc = round(total_correct / max(1, total_cases), 4)
    all_passed = all(r.passed for r in results)

    return VerifierBenchmarkReport(
        results=results,
        overall_accuracy=overall_acc,
        all_passed=all_passed,
    )


if __name__ == "__main__":
    report = run_verifier_benchmark()
    print("=" * 60)
    print("Verifier Suite Benchmark Results:")
    print("=" * 60)
    for r in report.results:
        print(f"{r.name:32} | Acc: {r.accuracy * 100:5.1f}% | Passed: {r.passed}")
    print("-" * 60)
    print(
        f"Overall Accuracy: {report.overall_accuracy * 100:5.1f}% | All Passed: {report.all_passed}"
    )
