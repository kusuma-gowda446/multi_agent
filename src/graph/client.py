"""Case graph client with permission enforcement and append-only event logging.

Owner: Poojitha (Data path, privacy and security).
Docs: docs/INTERFACES.md section 3 & docs/04-case-graph.md sections 4-5.
"""

from typing import Any

from src.common.clock import Clock, IdFactory
from src.common.errors import PermissionDenied, StaleVersion
from src.common.models import Claim, Finding, Hypothesis, LRUsed, PatientContext, Verdict
from src.common.types import Band, TrustTier
from src.graph.models import CaseView, Edge, Event


class CaseGraphStorage:
    """Shared in-memory or database-backed store for an encounter's graph state."""

    def __init__(self, encounter_id: str, context: PatientContext):
        self.encounter_id = encounter_id
        self.context = context
        self.version = 0
        self.findings: dict[str, Finding] = {}
        self.hypotheses: dict[str, Hypothesis] = {}
        self.claims: dict[str, Claim] = {}
        self.verdicts: dict[str, Verdict] = {}
        self.edges: list[Edge] = []
        self.events: list[Event] = []


class GraphClient:
    """Scoped case graph client for a specific component with strict write permissions."""

    def __init__(
        self,
        component: str,
        component_version: str,
        encounter_id: str,
        storage: CaseGraphStorage,
        clock: Clock,
        id_factory: IdFactory,
    ):
        self.component = component
        self.component_version = component_version
        self.actor = f"{component}@{component_version}"
        self.encounter_id = encounter_id
        self.storage = storage
        self.clock = clock
        self.id_factory = id_factory

    def view(self) -> CaseView:
        """Return an immutable snapshot view of current case state."""
        return CaseView(
            encounter_id=self.storage.encounter_id,
            version=self.storage.version,
            context=self.storage.context,
            findings=list(self.storage.findings.values()),
            hypotheses=list(self.storage.hypotheses.values()),
            claims=list(self.storage.claims.values()),
            verdicts=list(self.storage.verdicts.values()),
            edges=list(self.storage.edges),
        )

    def events(self, since: str | None = None) -> list[Event]:
        """Query event history."""
        if not since:
            return list(self.storage.events)
        return [e for e in self.storage.events if e.event_id > since]

    def add_finding(self, finding: Finding, expected_version: int | None = None) -> Finding:
        """Add a finding to the graph (allowed for ingestion)."""
        if self.component not in ("ingestion", "test_harness", "orchestrator"):
            raise PermissionDenied(f"Component '{self.component}' is not allowed to write findings")

        self._check_version(expected_version)
        self.storage.findings[finding.id] = finding
        self._record_event(
            event_type="FINDING_ADDED",
            target=finding.id,
            after=finding.model_dump(),
        )
        return finding

    def confirm_finding(self, finding_id: str, by: str, edited: Finding | None = None) -> Finding:
        """Confirm or edit a finding at Checkpoint 1 (allowed for clinician / checkpoint 1)."""
        if self.component not in ("checkpoint_1", "clinician", "test_harness", "orchestrator"):
            raise PermissionDenied(f"Component '{self.component}' cannot confirm findings")

        finding = self.storage.findings.get(finding_id)
        if not finding:
            raise KeyError(f"Finding {finding_id} not found")

        before_dump = finding.model_dump()
        if edited:
            finding = edited
            finding.confirmation.status = "edited"
        else:
            finding.confirmation.status = "confirmed"

        finding.confirmation.by = by
        finding.confirmation.at = self.clock.iso_now()
        # Upgrade tier from T6 if confirmed or edited by clinician
        if finding.trust_tier == TrustTier.T6:
            if finding.provenance.source_type == "lab_pdf":
                finding.trust_tier = TrustTier.T4
            else:
                finding.trust_tier = TrustTier.T1

        self.storage.findings[finding_id] = finding
        self._record_event(
            event_type="FINDING_CONFIRMED",
            target=finding_id,
            before=before_dump,
            after=finding.model_dump(),
        )
        return finding

    def add_hypothesis(self, hypothesis: Hypothesis) -> Hypothesis:
        """Add a candidate hypothesis (allowed for proposer, kb_lookup, mnm_lookup)."""
        allowed = ("proposer", "kb_lookup", "mnm_lookup", "test_harness", "orchestrator")
        if not any(self.component.startswith(a) for a in allowed):
            raise PermissionDenied(f"Component '{self.component}' cannot propose hypotheses")

        self.storage.hypotheses[hypothesis.id] = hypothesis
        self._record_event(
            event_type="HYPOTHESIS_ADDED",
            target=hypothesis.id,
            after=hypothesis.model_dump(),
        )
        return hypothesis

    def add_claim(self, claim: Claim) -> Claim:
        """Add a claim for verifier dispatch (allowed for proposer, generator)."""
        allowed = ("proposer", "generator", "test_harness", "orchestrator")
        if not any(self.component.startswith(a) for a in allowed):
            raise PermissionDenied(f"Component '{self.component}' cannot propose claims")

        self.storage.claims[claim.claim_id] = claim
        self._record_event(
            event_type="CLAIM_ADDED",
            target=claim.claim_id,
            after=claim.model_dump(),
        )
        return claim

    def add_verdict(self, verdict: Verdict) -> Verdict:
        """Add a verifier outcome (allowed for verifiers)."""
        if not (
            self.component.startswith("verifier")
            or "checker" in self.component
            or "interpreter" in self.component
            or self.component in ("test_harness", "orchestrator")
        ):
            raise PermissionDenied(f"Component '{self.component}' cannot write verdicts")

        self.storage.verdicts[verdict.verdict_id] = verdict
        self._record_event(
            event_type="VERDICT_ADDED",
            target=verdict.verdict_id,
            after=verdict.model_dump(),
            because=[verdict.claim_id],
        )
        return verdict

    def update_scores(
        self,
        hypothesis_id: str,
        prior: float | None,
        p_raw: float | None,
        p_calibrated: float | None,
        band: Band,
        lr_trail: list[LRUsed],
        because: list[str],
        expected_version: int | None = None,
    ) -> Hypothesis:
        """Update hypothesis posterior and audit trail (allowed for scorer)."""
        if self.component not in ("scorer", "test_harness", "orchestrator"):
            raise PermissionDenied(f"Component '{self.component}' cannot write scores")

        self._check_version(expected_version)
        hyp = self.storage.hypotheses.get(hypothesis_id)
        if not hyp:
            raise KeyError(f"Hypothesis {hypothesis_id} not found")

        before_dump = hyp.model_dump()
        hyp.prior = prior
        hyp.p_raw = p_raw
        hyp.p_calibrated = p_calibrated
        hyp.band = band
        hyp.lr_trail = lr_trail

        self.storage.hypotheses[hypothesis_id] = hyp
        self._record_event(
            event_type="HYPOTHESIS_RESCORED",
            target=hypothesis_id,
            before=before_dump,
            after=hyp.model_dump(),
            because=because,
        )
        return hyp

    def set_hypothesis_status(self, hypothesis_id: str, status: str, reason: str) -> Hypothesis:
        """Update hypothesis clinical status (allowed for clinician, orchestrator)."""
        allowed = ("clinician", "orchestrator", "test_harness")
        if self.component not in allowed:
            raise PermissionDenied(f"Component '{self.component}' cannot change status")

        hyp = self.storage.hypotheses.get(hypothesis_id)
        if not hyp:
            raise KeyError(f"Hypothesis {hypothesis_id} not found")

        before_dump = hyp.model_dump()
        hyp.status = status  # type: ignore
        hyp.ruled_out_by = reason
        self.storage.hypotheses[hypothesis_id] = hyp
        self._record_event(
            event_type="HYPOTHESIS_STATUS_CHANGED",
            target=hypothesis_id,
            before=before_dump,
            after=hyp.model_dump(),
        )
        return hyp

    def add_edge(
        self, edge_type: str, src: str, dst: str, data: dict[str, Any] | None = None
    ) -> Edge:
        """Connect two nodes with a typed relation."""
        edge = Edge(
            edge_id=self.id_factory.new_id("edge"),
            edge_type=edge_type,
            src=src,
            dst=dst,
            data=data or {},
        )
        self.storage.edges.append(edge)
        self._record_event(
            event_type="EDGE_ADDED",
            target=edge.edge_id,
            after=edge.model_dump(),
        )
        return edge

    def _check_version(self, expected_version: int | None) -> None:
        if expected_version is not None and expected_version != self.storage.version:
            raise StaleVersion(
                f"Version mismatch: current is {self.storage.version}, expected {expected_version}"
            )

    def _record_event(
        self,
        event_type: str,
        target: str,
        before: dict[str, Any] | None = None,
        after: dict[str, Any] | None = None,
        because: list[str] | None = None,
    ) -> None:
        self.storage.version += 1
        event = Event(
            event_id=self.id_factory.new_id("ev"),
            encounter_id=self.encounter_id,
            at=self.clock.iso_now(),
            actor=self.actor,
            type=event_type,
            target=target,
            before=before,
            after=after,
            because=because or [],
        )
        self.storage.events.append(event)
