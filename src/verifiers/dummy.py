"""Dummy verifier stub for dispatch testing and bootstrapping.

Owner: Hema (Reasoning agents and checks).
Docs: docs/team/hema.md Phase 0 task 3.
"""

from typing import Any

from src.common.models import Claim, Verdict
from src.common.types import ClaimType, VerdictResult
from src.verifiers.base import BaseVerifier


class DummyVerifier(BaseVerifier):
    """Stub verifier that handles FINDING_DISEASE_LINK claims for interface testing."""

    name = "dummy-verifier"
    version = "0.1.0"
    deterministic = True
    handles = frozenset([ClaimType.FINDING_DISEASE_LINK])

    def _do_verify(self, claim: Claim, view: Any, kb: Any) -> Verdict:
        # Simple deterministic stub logic
        if claim.proposed_relation == "supports":
            return Verdict(
                verdict_id=f"v-dummy-{claim.claim_id}",
                claim_id=claim.claim_id,
                claim_type=claim.type,
                result=VerdictResult.SUPPORT,
                rule_id="dummy-rule-01",
                deterministic=True,
                verifier=f"{self.name}@{self.version}",
                reason="Dummy stub supported claim for testing",
                latency_ms=1,
            )
        elif claim.proposed_relation == "refutes":
            return Verdict(
                verdict_id=f"v-dummy-{claim.claim_id}",
                claim_id=claim.claim_id,
                claim_type=claim.type,
                result=VerdictResult.REFUTE,
                rule_id="dummy-rule-02",
                deterministic=True,
                verifier=f"{self.name}@{self.version}",
                reason="Dummy stub refuted claim for testing",
                latency_ms=1,
            )
        return Verdict(
            verdict_id=f"v-dummy-{claim.claim_id}",
            claim_id=claim.claim_id,
            claim_type=claim.type,
            result=VerdictResult.UNVERIFIABLE,
            unverifiable_reason="no_source_found",
            deterministic=True,
            verifier=f"{self.name}@{self.version}",
            reason="Dummy stub cannot verify relation",
            latency_ms=1,
        )
