"""KB Link Checker verifier (deterministic).

Owner: Hema (Reasoning agents and checks).
Docs: docs/08-verification.md section 2 & docs/INTERFACES.md section 8.2.
"""

from typing import Any

from src.common.models import Claim, Verdict
from src.common.types import ClaimType, VerdictResult
from src.reasoning.kb import KB
from src.verifiers.base import BaseVerifier


class KBLinkChecker(BaseVerifier):
    """Deterministic verifier that validates finding-disease links against the reviewed KB."""

    name = "kb-link-checker"
    version = "0.2.0"
    deterministic = True
    handles = frozenset([ClaimType.FINDING_DISEASE_LINK])

    def _do_verify(self, claim: Claim, view: Any, kb: KB) -> Verdict:
        if not kb:
            return Verdict(
                verdict_id=f"v-kblk-{claim.claim_id}",
                claim_id=claim.claim_id,
                claim_type=claim.type,
                result=VerdictResult.UNVERIFIABLE,
                unverifiable_reason="tool_unavailable",
                deterministic=True,
                verifier=f"{self.name}@{self.version}",
                reason="KB not available",
            )

        # Lookup disease and finding in KB
        # Check hypothesis and finding from claim or view
        disease_name = claim.hypothesis_id
        if disease_name and disease_name.startswith("h-"):
            disease_name = disease_name[2:].replace("-", " ")

        finding_key = claim.finding_id or ""
        # Check if view is provided to get exact finding display or code
        finding_obj = None
        if view and hasattr(view, "findings"):
            for f in view.findings:
                if f.id == claim.finding_id:
                    finding_obj = f
                    finding_key = f.code.code
                    break

        # Check for group or individual LR entry
        entry = kb.lr(disease_name, finding_key) or (
            finding_obj
            and (
                kb.lr(disease_name, finding_obj.code.display)
                or (finding_obj.finding_group and kb.lr(disease_name, finding_obj.finding_group))
            )
        )

        if not entry:
            return Verdict(
                verdict_id=f"v-kblk-{claim.claim_id}",
                claim_id=claim.claim_id,
                claim_type=claim.type,
                result=VerdictResult.UNVERIFIABLE,
                unverifiable_reason="no_source_found",
                deterministic=True,
                verifier=f"{self.name}@{self.version}",
                reason=f"No reviewed KB entry for {finding_key} -> {disease_name}",
            )

        is_present = True
        if finding_obj:
            is_present = finding_obj.assertion == "present"

        lr_val = entry.lr_positive if is_present else entry.lr_negative
        if lr_val is None:
            lr_val = 1.0

        # Determine SUPPORT or REFUTE
        # If proposed_relation is supports and LR > 1.0 -> SUPPORT
        # If proposed_relation is refutes and LR < 1.0 -> SUPPORT
        # If LR == 1.0 -> UNVERIFIABLE
        if lr_val > 1.0:
            result = (
                VerdictResult.SUPPORT
                if (claim.proposed_relation != "refutes")
                else VerdictResult.REFUTE
            )
        elif lr_val < 1.0:
            result = (
                VerdictResult.REFUTE
                if (claim.proposed_relation != "refutes")
                else VerdictResult.SUPPORT
            )
        else:
            result = VerdictResult.UNVERIFIABLE

        return Verdict(
            verdict_id=f"v-kblk-{claim.claim_id}",
            claim_id=claim.claim_id,
            claim_type=claim.type,
            result=result,
            kb_entry=entry.id,
            deterministic=True,
            verifier=f"{self.name}@{self.version}",
            reason=f"KB entry {entry.id} reports LR={lr_val} for {entry.finding.display} in {entry.disease.display}",
            latency_ms=2,
        )
