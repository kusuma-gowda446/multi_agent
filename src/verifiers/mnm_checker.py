"""Must-Not-Miss Rule Checker verifier (deterministic).

Owner: Hema (Reasoning agents and checks).
Docs: docs/08-verification.md section 2 & docs/05-knowledge-base.md section 2.
"""

from typing import Any

from src.common.models import Claim, Verdict
from src.common.types import ClaimType, VerdictResult
from src.reasoning.kb import KB
from src.verifiers.base import BaseVerifier


class MNMChecker(BaseVerifier):
    """Deterministic verifier for critical red flags and must-not-miss condition status."""

    name = "mnm-checker"
    version = "0.2.0"
    deterministic = True
    handles = frozenset([ClaimType.MNM_STATUS])

    def _do_verify(self, claim: Claim, view: Any, kb: KB) -> Verdict:
        if not kb:
            return Verdict(
                verdict_id=f"v-mnm-{claim.claim_id}",
                claim_id=claim.claim_id,
                claim_type=claim.type,
                result=VerdictResult.UNVERIFIABLE,
                unverifiable_reason="tool_unavailable",
                deterministic=True,
                verifier=f"{self.name}@{self.version}",
                reason="KB not available",
            )

        mnm_list = kb.must_not_miss("acute_fever")
        condition_name = claim.hypothesis_id or ""
        if condition_name.startswith("h-"):
            condition_name = condition_name[2:].replace("-", " ")

        matched_entry = None
        for item in mnm_list:
            if (
                item.name.lower() in condition_name.lower()
                or condition_name.lower() in item.name.lower()
            ):
                matched_entry = item
                break

        if not matched_entry:
            return Verdict(
                verdict_id=f"v-mnm-{claim.claim_id}",
                claim_id=claim.claim_id,
                claim_type=claim.type,
                result=VerdictResult.NOT_APPLICABLE,
                deterministic=True,
                verifier=f"{self.name}@{self.version}",
                reason=f"{condition_name} is not in the acute fever must-not-miss list",
            )

        # Check for confirmed red flag findings in case view
        active_red_flags: list[str] = []
        if view and hasattr(view, "confirmed_findings"):
            for f in view.confirmed_findings():
                if f.assertion == "present":
                    for rf in matched_entry.red_flag_findings:
                        if rf.lower() in f.code.display.lower() or (
                            f.original_text and rf.lower() in f.original_text.lower()
                        ):
                            active_red_flags.append(f"{rf} ({f.id})")

        if active_red_flags:
            return Verdict(
                verdict_id=f"v-mnm-{claim.claim_id}",
                claim_id=claim.claim_id,
                claim_type=claim.type,
                result=VerdictResult.SUPPORT,
                rule_id="mnm-red-flag-triggered",
                deterministic=True,
                verifier=f"{self.name}@{self.version}",
                reason=f"Active red flags detected for {matched_entry.name}: {', '.join(active_red_flags)}",
                latency_ms=1,
            )

        return Verdict(
            verdict_id=f"v-mnm-{claim.claim_id}",
            claim_id=claim.claim_id,
            claim_type=claim.type,
            result=VerdictResult.REFUTE
            if claim.proposed_relation == "supports"
            else VerdictResult.SUPPORT,
            rule_id="mnm-no-red-flags-present",
            deterministic=True,
            verifier=f"{self.name}@{self.version}",
            reason=f"No confirmed red-flag findings present for {matched_entry.name}",
            latency_ms=1,
        )
