"""Base protocol and abstract helper for all verifiers.

Owner: Hema (Reasoning agents and checks).
Docs: docs/INTERFACES.md section 8.2 & docs/08-verification.md section 1.
"""

from typing import Any, Protocol

from src.common.models import Claim, Verdict
from src.common.types import ClaimType, VerdictResult


class Verifier(Protocol):
    """Protocol satisfied by every deterministic or LLM-judged verifier."""

    name: str
    version: str
    deterministic: bool
    handles: frozenset[ClaimType]

    def verify(self, claim: Claim, view: Any, kb: Any) -> Verdict:
        """Evaluate a claim against the case view and KB, returning a Verdict."""
        ...


class BaseVerifier:
    """Helper base class for verifiers implementing common boilerplate and dispatch guards."""

    name: str
    version: str
    deterministic: bool
    handles: frozenset[ClaimType]

    def verify(self, claim: Claim, view: Any, kb: Any) -> Verdict:
        """Default verification dispatcher."""
        if claim.type not in self.handles:
            return Verdict(
                verdict_id=f"v-na-{claim.claim_id}",
                claim_id=claim.claim_id,
                claim_type=claim.type,
                result=VerdictResult.NOT_APPLICABLE,
                deterministic=self.deterministic,
                verifier=f"{self.name}@{self.version}",
                reason=f"{self.name} does not handle claim type {claim.type}",
            )
        return self._do_verify(claim, view, kb)

    def _do_verify(self, claim: Claim, view: Any, kb: Any) -> Verdict:
        raise NotImplementedError("Subclasses must implement _do_verify")
