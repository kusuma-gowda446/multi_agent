"""Must-Not-Miss Rule Checker verifier (deterministic).

Owner: Hema (Reasoning agents and checks).
Docs: docs/08-verification.md section 2 & docs/05-knowledge-base.md section 2.

For an MNM_STATUS claim:
  SUPPORT = at least one red-flag finding for this must-not-miss condition is confirmed
            present. The orchestrator escalates immediately (09 section 3).
  REFUTE  = no red flag is confirmed present (this does NOT rule the condition out).
"""

import re
from typing import Any

from src.common.models import Claim, Verdict
from src.common.types import ClaimType, VerdictResult
from src.reasoning.kb import KB
from src.verifiers.base import BaseVerifier
from src.verifiers.kb_link_checker import hypothesis_name


def _matches(red_flag: str, text: str) -> bool:
    """True when the finding text contains the whole red flag (or one of its "/" options).

    "Eschar" does not match "Eschar with multi-organ dysfunction": the finding must state
    the whole red flag. A parenthetical such as "(SpO2 < 94%)" is ignored.
    """
    t = " ".join(text.lower().split())
    flag = re.sub(r"\(.*?\)", "", red_flag.lower())
    for option in flag.split("/"):
        opt = " ".join(option.split())
        if len(opt) >= 4 and re.search(rf"\b{re.escape(opt)}\b", t):
            return True
    return False


class MNMChecker(BaseVerifier):
    """Deterministic verifier for critical red flags and must-not-miss condition status."""

    name = "mnm-checker"
    version = "0.3.0"
    deterministic = True
    handles = frozenset([ClaimType.MNM_STATUS])

    def _verdict(self, claim: Claim, result: VerdictResult, reason: str, **kw: Any) -> Verdict:
        return Verdict(
            verdict_id=f"v-mnm-{claim.claim_id}",
            claim_id=claim.claim_id,
            claim_type=claim.type,
            result=result,
            deterministic=True,
            verifier=f"{self.name}@{self.version}",
            reason=reason,
            **kw,
        )

    def _do_verify(self, claim: Claim, view: Any, kb: KB) -> Verdict:
        if not kb:
            return self._verdict(
                claim,
                VerdictResult.UNVERIFIABLE,
                "KB not available",
                unverifiable_reason="tool_unavailable",
            )

        complaint = "acute_fever"
        if view is not None and hasattr(view, "context"):
            complaint = view.context.presenting_complaint
        condition = hypothesis_name(claim, view).lower()
        entry = next((m for m in kb.must_not_miss(complaint) if m.name.lower() == condition), None)
        if entry is None:
            return self._verdict(
                claim,
                VerdictResult.NOT_APPLICABLE,
                f"{condition} is not on the {complaint} must-not-miss list",
            )

        active: list[str] = []
        if view is not None and hasattr(view, "confirmed_findings"):
            for f in view.confirmed_findings():
                labels = [ev.display for ev in kb.evidence_for(f) if ev.present]
                if f.kind not in ("lab", "vital") and f.assertion == "present":
                    labels.append(f.code.display)
                    if f.original_text:
                        labels.append(f.original_text)
                for rf in entry.red_flag_findings:
                    if any(_matches(rf, lab) for lab in labels):
                        active.append(f"{rf} ({f.id})")
                        break

        if active:
            return self._verdict(
                claim,
                VerdictResult.SUPPORT,
                f"Red flags confirmed for {entry.name}: {', '.join(active)}",
                rule_id="mnm-red-flag-triggered",
                latency_ms=1,
            )
        return self._verdict(
            claim,
            VerdictResult.REFUTE,
            f"No confirmed red-flag finding for {entry.name} (not ruled out)",
            rule_id="mnm-no-red-flags-present",
            latency_ms=1,
        )
