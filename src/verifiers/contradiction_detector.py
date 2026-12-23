"""Narrative Contradiction Detector verifier (deterministic rules + LLM judge when configured).

Owner: Hema (Reasoning agents and checks).
Docs: docs/08-verification.md section 2 & docs/team/hema.md Phase 3 task 3.
"""

from __future__ import annotations

from typing import Any

from src.common.errors import LLMInvalidOutput, LLMUnavailable
from src.common.llm import LLMClient
from src.common.models import Claim, Verdict
from src.common.types import ClaimType, VerdictResult
from src.graph.models import CaseView
from src.reasoning.kb import KB
from src.verifiers.base import BaseVerifier

CONTRADICTION_OUTPUT_SCHEMA: dict[str, Any] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "title": "ContradictionCheckOutput",
    "type": "object",
    "required": ["contradicts", "conflicting_finding_id", "reason"],
    "additionalProperties": False,
    "properties": {
        "contradicts": {"type": "boolean"},
        "conflicting_finding_id": {"type": ["string", "null"]},
        "reason": {"type": "string"},
    },
}


class NarrativeContradictionDetector(BaseVerifier):
    """Verifier for conflicting narrative assertions vs objective vital/lab values."""

    name = "narrative-contradiction-detector"
    version = "0.4.0"
    deterministic = True
    handles = frozenset([ClaimType.FACT_CONSISTENCY])

    def __init__(self, llm: LLMClient | None = None):
        self.llm = llm

    def _do_verify(self, claim: Claim, view: CaseView, kb: KB) -> Verdict:
        if not claim.finding_id:
            return Verdict(
                verdict_id=f"v-contra-{claim.claim_id}",
                claim_id=claim.claim_id,
                claim_type=claim.type,
                result=VerdictResult.SUPPORT,
                deterministic=True,
                verifier=f"{self.name}@{self.version}",
                reason="No finding ID specified; assumed consistent",
                latency_ms=1,
            )

        target_finding = next((f for f in view.findings if f.id == claim.finding_id), None)
        if not target_finding:
            return Verdict(
                verdict_id=f"v-contra-{claim.claim_id}",
                claim_id=claim.claim_id,
                claim_type=claim.type,
                result=VerdictResult.UNVERIFIABLE,
                unverifiable_reason="no_source_found",
                deterministic=True,
                verifier=f"{self.name}@{self.version}",
                reason=f"Finding '{claim.finding_id}' not found in case graph",
                latency_ms=1,
            )

        # Contradiction Check 1: Afebrile / Fever absent vs Objective Temperature >= 38.0 C
        if target_finding.code.code == "386661006" and target_finding.assertion == "absent":
            temp_finding = next(
                (f for f in view.findings if f.code.code == "8310-5" and f.value is not None),
                None,
            )
            if temp_finding:
                try:
                    t_val = float(temp_finding.value)
                    if t_val >= 38.0:
                        return Verdict(
                            verdict_id=f"v-contra-{claim.claim_id}",
                            claim_id=claim.claim_id,
                            claim_type=claim.type,
                            result=VerdictResult.REFUTE,
                            rule_id="contradiction-afebrile-vs-elevated-temp",
                            deterministic=True,
                            verifier=f"{self.name}@{self.version}",
                            reason=(
                                f"Clinical contradiction detected: Note states fever is absent, but objective "
                                f"temperature record is elevated at {t_val} {temp_finding.unit}"
                            ),
                            latency_ms=1,
                        )
                except (ValueError, TypeError):
                    pass

        # Contradiction Check 2: Jaundice absent vs Elevated Total Bilirubin (> 2.5 mg/dL)
        if target_finding.code.code == "18165001" and target_finding.assertion == "absent":
            bili_finding = next(
                (f for f in view.findings if f.code.code == "1975-2" and f.value is not None),
                None,
            )
            if bili_finding:
                try:
                    b_val = float(bili_finding.value)
                    if b_val > 2.5:
                        return Verdict(
                            verdict_id=f"v-contra-{claim.claim_id}",
                            claim_id=claim.claim_id,
                            claim_type=claim.type,
                            result=VerdictResult.REFUTE,
                            rule_id="contradiction-icterus-absent-vs-elevated-bilirubin",
                            deterministic=True,
                            verifier=f"{self.name}@{self.version}",
                            reason=(
                                f"Clinical contradiction detected: Note states jaundice is absent, but laboratory "
                                f"bilirubin is elevated at {b_val} {bili_finding.unit}"
                            ),
                            latency_ms=1,
                        )
                except (ValueError, TypeError):
                    pass

        # Contradiction Check 3: Conflicting assertions on identical concept
        for other in view.findings:
            if other.id != target_finding.id and other.code.code == target_finding.code.code:
                if (
                    target_finding.assertion in ("present", "absent")
                    and other.assertion in ("present", "absent")
                    and target_finding.assertion != other.assertion
                ):
                    return Verdict(
                        verdict_id=f"v-contra-{claim.claim_id}",
                        claim_id=claim.claim_id,
                        claim_type=claim.type,
                        result=VerdictResult.REFUTE,
                        rule_id="contradiction-opposing-assertions",
                        deterministic=True,
                        verifier=f"{self.name}@{self.version}",
                        reason=(
                            f"Contradictory assertions for {target_finding.code.display}: "
                            f"asserted as {target_finding.assertion} in {target_finding.id} but "
                            f"{other.assertion} in {other.id}"
                        ),
                        latency_ms=1,
                    )

        if (
            self.llm is not None
            and len(view.findings) > 1
            and target_finding.kind not in ("lab", "vital")
            and target_finding.provenance.source_type == "clinical_note"
            and (
                target_finding.assertion == "absent"
                or target_finding.kind == "history"
                or target_finding.code.system == "LOCAL"
            )
        ):
            try:
                res = self.llm.complete_json(
                    role="judge",
                    prompt_id="contradiction-check",
                    prompt_version="v1",
                    inputs={
                        "target_finding": {
                            "id": target_finding.id,
                            "display": target_finding.code.display,
                            "assertion": target_finding.assertion,
                            "value": target_finding.value,
                            "unit": target_finding.unit,
                            "interpretation": target_finding.interpretation,
                            "quote": target_finding.provenance.quote,
                        },
                        "other_findings": [
                            {
                                "id": f.id,
                                "display": f.code.display,
                                "assertion": f.assertion,
                                "value": f.value,
                                "unit": f.unit,
                                "interpretation": f.interpretation,
                                "quote": f.provenance.quote,
                            }
                            for f in view.findings
                            if f.id != target_finding.id and f.confirmation.status != "rejected"
                        ],
                    },
                    output_schema=CONTRADICTION_OUTPUT_SCHEMA,
                    max_retries=1,
                )
                if res.output.get("contradicts"):
                    return Verdict(
                        verdict_id=f"v-contra-{claim.claim_id}",
                        claim_id=claim.claim_id,
                        claim_type=claim.type,
                        result=VerdictResult.REFUTE,
                        rule_id="llm-contradiction-check",
                        deterministic=False,
                        verifier=f"{self.name}@{self.version}",
                        model=self.llm.judge_model,
                        reason=res.output.get("reason", "Contradiction detected by LLM judge"),
                        latency_ms=res.latency_ms,
                    )
                return Verdict(
                    verdict_id=f"v-contra-{claim.claim_id}",
                    claim_id=claim.claim_id,
                    claim_type=claim.type,
                    result=VerdictResult.SUPPORT,
                    rule_id="llm-consistency-check",
                    deterministic=False,
                    verifier=f"{self.name}@{self.version}",
                    model=self.llm.judge_model,
                    reason=res.output.get("reason", "Consistent with other findings (LLM judge)"),
                    latency_ms=res.latency_ms,
                )
            except (LLMUnavailable, LLMInvalidOutput):
                pass

        return Verdict(
            verdict_id=f"v-contra-{claim.claim_id}",
            claim_id=claim.claim_id,
            claim_type=claim.type,
            result=VerdictResult.SUPPORT,
            rule_id="narrative-consistent",
            deterministic=True,
            verifier=f"{self.name}@{self.version}",
            reason=f"No narrative contradictions found for {target_finding.code.display}",
            latency_ms=1,
        )
