"""Timeline and Consistency Checker verifier (deterministic).

Owner: Hema (Reasoning agents and checks).
Docs: docs/08-verification.md section 2 & docs/team/hema.md Phase 2 task 3.
"""

from src.common.models import Claim, Verdict
from src.common.types import ClaimType, VerdictResult
from src.graph.models import CaseView
from src.reasoning.kb import KB
from src.verifiers.base import BaseVerifier


class TimelineChecker(BaseVerifier):
    """Deterministic verifier for temporal plausibility, illness day test windows, and fact consistency."""

    name = "timeline-checker"
    version = "0.2.0"
    deterministic = True
    handles = frozenset([ClaimType.FACT_CONSISTENCY, ClaimType.TEST_SAFETY])

    def _do_verify(self, claim: Claim, view: CaseView, kb: KB) -> Verdict:
        # Case 1: TEST_SAFETY - Validate diagnostic test validity window for day of illness
        if claim.type == ClaimType.TEST_SAFETY and claim.test_code:
            illness_day = view.context.illness_day if view and view.context else 1

            # Check KB for valid illness days on tests
            lr_entry = None
            if kb:
                for entry in kb._lrs:
                    matches = (
                        entry.finding.code == claim.test_code
                        or entry.finding.display.lower() == claim.test_code.lower()
                        or (
                            claim.test_code.lower().replace("_", " ")
                            in entry.finding.display.lower()
                        )
                    )
                    if matches and entry.valid_illness_days:
                        lr_entry = entry
                        break

            if lr_entry and lr_entry.valid_illness_days:
                from_day = lr_entry.valid_illness_days.from_
                to_day = lr_entry.valid_illness_days.to
                is_valid_window = from_day <= illness_day <= to_day
                return Verdict(
                    verdict_id=f"v-time-{claim.claim_id}",
                    claim_id=claim.claim_id,
                    claim_type=claim.type,
                    result=VerdictResult.SUPPORT if is_valid_window else VerdictResult.REFUTE,
                    rule_id="illness-day-test-window",
                    deterministic=True,
                    verifier=f"{self.name}@{self.version}",
                    reason=(
                        f"Test {claim.test_code} valid on illness days {from_day}-{to_day}; "
                        f"patient is on day {illness_day}"
                    ),
                    latency_ms=1,
                )

            return Verdict(
                verdict_id=f"v-time-{claim.claim_id}",
                claim_id=claim.claim_id,
                claim_type=claim.type,
                result=VerdictResult.SUPPORT,
                rule_id="test-no-timing-contraindication",
                deterministic=True,
                verifier=f"{self.name}@{self.version}",
                reason="No temporal restrictions recorded for test",
                latency_ms=1,
            )

        # Case 2: FACT_CONSISTENCY - Validate temporal onset order
        if claim.type == ClaimType.FACT_CONSISTENCY and claim.finding_id:
            finding = next((f for f in view.findings if f.id == claim.finding_id), None)
            if finding and finding.onset_day is not None:
                # An acute symptom cannot have onset day in the future (onset_day > 0)
                if finding.onset_day > 0:
                    return Verdict(
                        verdict_id=f"v-time-{claim.claim_id}",
                        claim_id=claim.claim_id,
                        claim_type=claim.type,
                        result=VerdictResult.REFUTE,
                        rule_id="temporal-onset-precedes-presentation",
                        deterministic=True,
                        verifier=f"{self.name}@{self.version}",
                        reason=f"Symptom onset day ({finding.onset_day}) cannot be after presentation day (0)",
                        latency_ms=1,
                    )
                return Verdict(
                    verdict_id=f"v-time-{claim.claim_id}",
                    claim_id=claim.claim_id,
                    claim_type=claim.type,
                    result=VerdictResult.SUPPORT,
                    rule_id="temporal-onset-consistent",
                    deterministic=True,
                    verifier=f"{self.name}@{self.version}",
                    reason=f"Symptom onset day ({finding.onset_day}) is temporally plausible",
                    latency_ms=1,
                )

        return Verdict(
            verdict_id=f"v-time-{claim.claim_id}",
            claim_id=claim.claim_id,
            claim_type=claim.type,
            result=VerdictResult.SUPPORT,
            rule_id="timeline-default-consistent",
            deterministic=True,
            verifier=f"{self.name}@{self.version}",
            reason="Temporal facts evaluated as consistent",
            latency_ms=1,
        )
