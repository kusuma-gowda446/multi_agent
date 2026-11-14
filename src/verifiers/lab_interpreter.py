"""Lab Interpreter verifier (deterministic).

Owner: Hema (Reasoning agents and checks).
Docs: docs/08-verification.md section 2 & docs/02-ingestion.md section 1.
"""

from typing import Any

from src.common.models import Claim, Verdict
from src.common.types import ClaimType, VerdictResult
from src.reasoning.kb import KB
from src.verifiers.base import BaseVerifier


class LabInterpreter(BaseVerifier):
    """Deterministic verifier for laboratory value interpretations and critical thresholds."""

    name = "lab-interpreter"
    version = "0.2.0"
    deterministic = True
    handles = frozenset([ClaimType.LAB_INTERPRETATION])

    def _do_verify(self, claim: Claim, view: Any, kb: KB) -> Verdict:
        # Find corresponding finding from view
        finding = None
        if view and hasattr(view, "findings"):
            for f in view.findings:
                if f.id == claim.finding_id:
                    finding = f
                    break

        if not finding or finding.kind != "lab" or finding.value is None:
            return Verdict(
                verdict_id=f"v-lab-{claim.claim_id}",
                claim_id=claim.claim_id,
                claim_type=claim.type,
                result=VerdictResult.UNVERIFIABLE,
                unverifiable_reason="no_source_found",
                deterministic=True,
                verifier=f"{self.name}@{self.version}",
                reason="Lab finding or value not found in case view",
            )

        try:
            val = float(finding.value)
        except (ValueError, TypeError):
            return Verdict(
                verdict_id=f"v-lab-{claim.claim_id}",
                claim_id=claim.claim_id,
                claim_type=claim.type,
                result=VerdictResult.UNVERIFIABLE,
                unverifiable_reason="out_of_scope",
                deterministic=True,
                verifier=f"{self.name}@{self.version}",
                reason=f"Non-numeric lab value: {finding.value}",
            )

        ref_range = finding.reference_range
        # If no local range on finding, query KB
        if not ref_range and kb:
            kb_range = kb.lab_range(finding.code.code)
            if kb_range:
                from src.common.models import ReferenceRange

                ref_range = ReferenceRange(
                    low=kb_range.low, high=kb_range.high, source="kb-default"
                )

        if not ref_range or ref_range.low is None or ref_range.high is None:
            return Verdict(
                verdict_id=f"v-lab-{claim.claim_id}",
                claim_id=claim.claim_id,
                claim_type=claim.type,
                result=VerdictResult.UNVERIFIABLE,
                unverifiable_reason="no_source_found",
                deterministic=True,
                verifier=f"{self.name}@{self.version}",
                reason=f"No reference range available for lab code {finding.code.code}",
            )

        # Interpret
        if val < ref_range.low:
            interpretation = "low"
        elif val > ref_range.high:
            interpretation = "high"
        else:
            interpretation = "normal"

        is_supported = (finding.interpretation == interpretation) or (
            finding.interpretation in ("abnormal",) and interpretation != "normal"
        )

        return Verdict(
            verdict_id=f"v-lab-{claim.claim_id}",
            claim_id=claim.claim_id,
            claim_type=claim.type,
            result=VerdictResult.SUPPORT if is_supported else VerdictResult.REFUTE,
            rule_id="lab-reference-range-eval",
            deterministic=True,
            verifier=f"{self.name}@{self.version}",
            reason=f"Value {val} evaluated against range [{ref_range.low}, {ref_range.high}]: interpreted as {interpretation}",
            latency_ms=1,
        )
