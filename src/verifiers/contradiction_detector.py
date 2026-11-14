"""Narrative Contradiction Detector verifier.

Owner: Hema (Reasoning agents and checks).
Docs: docs/08-verification.md section 2 & docs/team/hema.md Phase 3 task 3.
"""

from src.common.models import Claim, Verdict
from src.common.types import ClaimType, VerdictResult
from src.graph.models import CaseView
from src.reasoning.kb import KB
from src.verifiers.base import BaseVerifier


class NarrativeContradictionDetector(BaseVerifier):
    """Deterministic verifier for conflicting narrative assertions vs objective vital/lab values."""

    name = "narrative-contradiction-detector"
    version = "0.3.0"
    deterministic = True
    handles = frozenset([ClaimType.FACT_CONSISTENCY])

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
