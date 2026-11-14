"""Case graph data structures, events, and snapshot views.

Owner: Poojitha (Data path, privacy and security).
Docs: docs/INTERFACES.md section 3 & docs/04-case-graph.md.
"""

from typing import Any

from pydantic import BaseModel, Field

from src.common.models import Claim, Finding, Hypothesis, PatientContext, Verdict
from src.common.types import TrustTier


class Edge(BaseModel):
    """An edge between nodes in the case graph (04 section 1)."""

    edge_id: str
    edge_type: str  # e.g., "supports", "refutes", "explains", "contradicts", "caused_by"
    src: str
    dst: str
    data: dict[str, Any] = Field(default_factory=dict)


class Event(BaseModel):
    """An immutable event appended to the case log (04 section 4)."""

    event_id: str
    encounter_id: str
    at: str
    actor: str  # e.g. "scorer@0.4.0", "ingestion@0.2.1"
    type: str  # e.g. "FINDING_ADDED", "HYPOTHESIS_RESCORED"
    target: str
    before: dict[str, Any] | None = None
    after: dict[str, Any] | None = None
    because: list[str] = Field(default_factory=list)
    round: int = 0


class CaseView:
    """An immutable snapshot of the case graph at a single version."""

    def __init__(
        self,
        encounter_id: str,
        version: int,
        context: PatientContext,
        findings: list[Finding],
        hypotheses: list[Hypothesis],
        claims: list[Claim],
        verdicts: list[Verdict],
        edges: list[Edge],
    ):
        self.encounter_id = encounter_id
        self.version = version
        self.context = context
        self.findings = findings
        self.hypotheses = hypotheses
        self.claims = claims
        self.verdicts = verdicts
        self.edges = edges

    def confirmed_findings(self) -> list[Finding]:
        """Return findings confirmed at tiers T1 to T5 (04 section 3)."""
        return [
            f
            for f in self.findings
            if f.trust_tier
            in (TrustTier.T1, TrustTier.T2, TrustTier.T3, TrustTier.T4, TrustTier.T5)
        ]

    def verdict_for(self, claim_id: str) -> Verdict | None:
        """Find verdict for a given claim_id."""
        for v in self.verdicts:
            if v.claim_id == claim_id:
                return v
        return None

    def top_hypotheses(self, k: int = 5) -> list[Hypothesis]:
        """Return top hypotheses ranked by calibrated posterior."""
        scored = [h for h in self.hypotheses if h.p_calibrated is not None]
        scored.sort(key=lambda x: x.p_calibrated or 0.0, reverse=True)
        return scored[:k]
