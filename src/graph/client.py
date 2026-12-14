"""Event-sourced NetworkX property graph client with permissions and audit log.

Owner: Poojitha (Data path, privacy and security).
Docs: docs/INTERFACES.md section 3 & docs/04-case-graph.md sections 4-5.
"""

from typing import Any

import networkx as nx

from src.common.clock import Clock, IdFactory
from src.common.errors import PermissionDenied, StaleVersion
from src.common.models import Claim, Finding, Hypothesis, LRUsed, PatientContext, Verdict
from src.common.types import Band, TrustTier
from src.graph.models import (
    CaseView,
    Edge,
    Event,
    add_claim_to_graph,
    add_edge_to_graph,
    add_finding_to_graph,
    add_hypothesis_to_graph,
    add_verdict_to_graph,
    encounter_node_id,
)


class CaseGraphStorage:
    """Event-sourced property graph store backed by a NetworkX MultiDiGraph."""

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
        self.graph: nx.MultiDiGraph = nx.MultiDiGraph()
        self.graph.add_node(
            encounter_node_id(encounter_id),
            node_type="Encounter",
            encounter_id=encounter_id,
            context=context.model_dump(),
        )

    def append_and_apply(self, event: Event) -> None:
        """Append an immutable event to the log and project it onto the NetworkX graph."""
        self.version += 1
        self.events.append(event)
        self.apply_event(event)

    def apply_event(self, event: Event) -> None:
        """Deterministic event projector updating the NetworkX MultiDiGraph and node tables."""
        etype = event.type
        after = event.after or {}

        if etype == "CONTEXT_UPDATED":
            self.context = PatientContext.model_validate(after)
            self.graph.add_node(
                encounter_node_id(self.encounter_id),
                node_type="Encounter",
                encounter_id=self.encounter_id,
                context=self.context.model_dump(),
            )

        elif etype in ("FINDING_ADDED", "FINDING_CONFIRMED", "FINDING_REJECTED"):
            f = Finding.model_validate(after)
            self.findings[f.id] = f
            add_finding_to_graph(self.graph, self.encounter_id, f)
            if etype == "FINDING_REJECTED":
                self._remove_edges_for_finding(f.id)

        elif etype in ("HYPOTHESIS_ADDED", "HYPOTHESIS_RESCORED", "HYPOTHESIS_STATUS_CHANGED"):
            h = Hypothesis.model_validate(after)
            self.hypotheses[h.id] = h
            add_hypothesis_to_graph(self.graph, self.encounter_id, h)

        elif etype == "CLAIM_ADDED":
            c = Claim.model_validate(after)
            self.claims[c.claim_id] = c
            add_claim_to_graph(self.graph, c)

        elif etype == "VERDICT_ADDED":
            v = Verdict.model_validate(after)
            self.verdicts[v.verdict_id] = v
            add_verdict_to_graph(self.graph, v)

        elif etype == "EDGE_ADDED":
            e = Edge.model_validate(after)
            self.edges.append(e)
            add_edge_to_graph(self.graph, e)

        elif etype == "EDGE_UPDATED":
            e = Edge.model_validate(after)
            for idx, existing in enumerate(self.edges):
                if existing.edge_id == e.edge_id:
                    self.edges[idx] = e
                    break
            else:
                self.edges.append(e)
            if self.graph.has_edge(e.src, e.dst, key=e.edge_id):
                self.graph.remove_edge(e.src, e.dst, key=e.edge_id)
            add_edge_to_graph(self.graph, e)

        elif etype == "DERIVATIONS_INVALIDATED":
            stale_claim_ids = list(after.get("removed_claim_ids", []))
            stale_verdict_ids = list(after.get("removed_verdict_ids", []))
            for cid in stale_claim_ids:
                self.claims.pop(cid, None)
                if cid in self.graph:
                    self.graph.remove_node(cid)
            for vid in stale_verdict_ids:
                self.verdicts.pop(vid, None)
                if vid in self.graph:
                    self.graph.remove_node(vid)
            self._remove_edges_for_finding(event.target, extra_claim_ids=set(stale_claim_ids))

    def _remove_edges_for_finding(
        self, finding_id: str, extra_claim_ids: set[str] | None = None
    ) -> int:
        """Remove reasoning/claim edges connected to `finding_id` from both list and MultiDiGraph."""
        claim_ids = extra_claim_ids or set()
        kept: list[Edge] = []
        removed = 0
        for edge in self.edges:
            touches = (
                edge.src == finding_id
                or edge.dst == finding_id
                or edge.src in claim_ids
                or edge.dst in claim_ids
            )
            if touches:
                removed += 1
                if self.graph.has_edge(edge.src, edge.dst, key=edge.edge_id):
                    self.graph.remove_edge(edge.src, edge.dst, key=edge.edge_id)
            else:
                kept.append(edge)
        self.edges = kept
        return removed

    def sync_direct_writes(self) -> None:
        """Mirror any fixtures written directly to storage dicts into the NetworkX graph."""
        for f in self.findings.values():
            if f.id not in self.graph:
                add_finding_to_graph(self.graph, self.encounter_id, f)
        for h in self.hypotheses.values():
            if h.id not in self.graph:
                add_hypothesis_to_graph(self.graph, self.encounter_id, h)
        for c in self.claims.values():
            if c.claim_id not in self.graph:
                add_claim_to_graph(self.graph, c)
        for v in self.verdicts.values():
            if v.verdict_id not in self.graph:
                add_verdict_to_graph(self.graph, v)
        for e in self.edges:
            if not self.graph.has_edge(e.src, e.dst, key=e.edge_id):
                add_edge_to_graph(self.graph, e)

    @classmethod
    def rebuild_from_events(
        cls,
        encounter_id: str,
        initial_context: PatientContext,
        events: list[Event],
    ) -> "CaseGraphStorage":
        """Reconstruct a complete CaseGraphStorage and NetworkX graph strictly by replaying events."""
        rebuilt = cls(encounter_id=encounter_id, context=initial_context)
        for ev in events:
            rebuilt.append_and_apply(ev.model_copy(deep=True))
        return rebuilt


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
        """Return an immutable snapshot view with a frozen NetworkX MultiDiGraph."""
        self.storage.sync_direct_writes()
        return CaseView(
            encounter_id=self.storage.encounter_id,
            version=self.storage.version,
            context=self.storage.context,
            findings=list(self.storage.findings.values()),
            hypotheses=list(self.storage.hypotheses.values()),
            claims=list(self.storage.claims.values()),
            verdicts=list(self.storage.verdicts.values()),
            edges=list(self.storage.edges),
            graph=self.storage.graph,
        )

    def events(self, since: str | None = None) -> list[Event]:
        """Query event history."""
        if not since:
            return list(self.storage.events)
        return [e for e in self.storage.events if e.event_id > since]

    def add_finding(self, finding: Finding, expected_version: int | None = None) -> Finding:
        """Add a finding to the event-sourced property graph (allowed for ingestion)."""
        if self.component not in ("ingestion", "test_harness", "orchestrator"):
            raise PermissionDenied(f"Component '{self.component}' is not allowed to write findings")

        self._check_version(expected_version)
        self._record_event(
            event_type="FINDING_ADDED",
            target=finding.id,
            after=finding.model_dump(),
        )
        return self.storage.findings[finding.id]

    def confirm_finding(self, finding_id: str, by: str, edited: Finding | None = None) -> Finding:
        """Confirm or edit a finding at Checkpoint 1 (allowed for clinician / checkpoint 1)."""
        if self.component not in ("checkpoint_1", "clinician", "test_harness", "orchestrator"):
            raise PermissionDenied(f"Component '{self.component}' cannot confirm findings")

        existing = self.storage.findings.get(finding_id)
        if not existing:
            raise KeyError(f"Finding {finding_id} not found")

        before_dump = existing.model_dump()
        updated = edited.model_copy(deep=True) if edited else existing.model_copy(deep=True)
        updated.confirmation.status = "edited" if edited else "confirmed"
        updated.confirmation.by = by
        updated.confirmation.at = self.clock.iso_now()
        # Upgrade tier from T6 if confirmed or edited by clinician
        if updated.trust_tier == TrustTier.T6:
            if updated.provenance.source_type == "lab_pdf":
                updated.trust_tier = TrustTier.T4
            else:
                updated.trust_tier = TrustTier.T1

        self._record_event(
            event_type="FINDING_CONFIRMED",
            target=finding_id,
            before=before_dump,
            after=updated.model_dump(),
        )
        return self.storage.findings[finding_id]

    def reject_finding(self, finding_id: str, by: str) -> Finding:
        """Reject a finding so it no longer participates in scoring (allowed for clinician/cp1)."""
        if self.component not in ("checkpoint_1", "clinician", "test_harness", "orchestrator"):
            raise PermissionDenied(f"Component '{self.component}' cannot reject findings")

        existing = self.storage.findings.get(finding_id)
        if not existing:
            raise KeyError(f"Finding {finding_id} not found")

        before_dump = existing.model_dump()
        updated = existing.model_copy(deep=True)
        updated.confirmation.status = "rejected"
        updated.confirmation.by = by
        updated.confirmation.at = self.clock.iso_now()
        self._record_event(
            event_type="FINDING_REJECTED",
            target=finding_id,
            before=before_dump,
            after=updated.model_dump(),
        )
        return self.storage.findings[finding_id]

    def invalidate_finding_derivations(self, finding_id: str) -> int:
        """Remove stale claims, verdicts, and edges tied to `finding_id` after edit/rejection."""
        if self.component not in ("checkpoint_1", "clinician", "test_harness", "orchestrator"):
            raise PermissionDenied(f"Component '{self.component}' cannot invalidate derivations")

        stale_claim_ids = [
            cid for cid, c in self.storage.claims.items() if c.finding_id == finding_id
        ]
        stale_set = set(stale_claim_ids)
        stale_verdict_ids = [
            vid for vid, v in self.storage.verdicts.items() if v.claim_id in stale_set
        ]
        removed_edge_ids = [
            e.edge_id
            for e in self.storage.edges
            if e.src == finding_id
            or e.dst == finding_id
            or e.src in stale_set
            or e.dst in stale_set
        ]
        if stale_claim_ids or stale_verdict_ids or removed_edge_ids:
            self._record_event(
                event_type="DERIVATIONS_INVALIDATED",
                target=finding_id,
                after={
                    "removed_claim_ids": stale_claim_ids,
                    "removed_verdict_ids": stale_verdict_ids,
                    "removed_edge_ids": removed_edge_ids,
                },
            )
        return len(stale_claim_ids) + len(removed_edge_ids)

    def update_context(self, **updates: Any) -> PatientContext:
        """Update patient context fields (e.g. illness_day) and record event."""
        if self.component not in ("ingestion", "clinician", "test_harness", "orchestrator"):
            raise PermissionDenied(f"Component '{self.component}' cannot update context")
        before_dump = self.storage.context.model_dump()
        clean = {k: v for k, v in updates.items() if v is not None}
        if not clean:
            return self.storage.context
        new_ctx = self.storage.context.model_copy(update=clean)
        self._record_event(
            event_type="CONTEXT_UPDATED",
            target=self.encounter_id,
            before=before_dump,
            after=new_ctx.model_dump(),
        )
        return self.storage.context

    def add_hypothesis(self, hypothesis: Hypothesis) -> Hypothesis:
        """Add a candidate hypothesis (allowed for proposer, kb_lookup, mnm_lookup)."""
        allowed = ("proposer", "kb_lookup", "mnm_lookup", "test_harness", "orchestrator")
        if not any(self.component.startswith(a) for a in allowed):
            raise PermissionDenied(f"Component '{self.component}' cannot propose hypotheses")

        self._record_event(
            event_type="HYPOTHESIS_ADDED",
            target=hypothesis.id,
            after=hypothesis.model_dump(),
        )
        return self.storage.hypotheses[hypothesis.id]

    def add_claim(self, claim: Claim) -> Claim:
        """Add a claim for verifier dispatch (allowed for proposer, generator)."""
        allowed = ("proposer", "generator", "test_harness", "orchestrator")
        if not any(self.component.startswith(a) for a in allowed):
            raise PermissionDenied(f"Component '{self.component}' cannot propose claims")

        self._record_event(
            event_type="CLAIM_ADDED",
            target=claim.claim_id,
            after=claim.model_dump(),
        )
        return self.storage.claims[claim.claim_id]

    def add_verdict(self, verdict: Verdict) -> Verdict:
        """Add a verifier outcome (allowed for verifiers)."""
        if not (
            self.component.startswith("verifier")
            or "checker" in self.component
            or "interpreter" in self.component
            or self.component in ("test_harness", "orchestrator")
        ):
            raise PermissionDenied(f"Component '{self.component}' cannot write verdicts")

        self._record_event(
            event_type="VERDICT_ADDED",
            target=verdict.verdict_id,
            after=verdict.model_dump(),
            because=[verdict.claim_id],
        )
        return self.storage.verdicts[verdict.verdict_id]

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
        existing = self.storage.hypotheses.get(hypothesis_id)
        if not existing:
            raise KeyError(f"Hypothesis {hypothesis_id} not found")

        before_dump = existing.model_dump()
        updated = existing.model_copy(deep=True)
        updated.prior = prior
        updated.p_raw = p_raw
        updated.p_calibrated = p_calibrated
        updated.band = band
        updated.lr_trail = lr_trail

        self._record_event(
            event_type="HYPOTHESIS_RESCORED",
            target=hypothesis_id,
            before=before_dump,
            after=updated.model_dump(),
            because=because,
        )
        return self.storage.hypotheses[hypothesis_id]

    def set_hypothesis_status(self, hypothesis_id: str, status: str, reason: str) -> Hypothesis:
        """Update hypothesis clinical status (allowed for clinician, orchestrator)."""
        allowed = ("clinician", "orchestrator", "test_harness")
        if self.component not in allowed:
            raise PermissionDenied(f"Component '{self.component}' cannot change status")

        existing = self.storage.hypotheses.get(hypothesis_id)
        if not existing:
            raise KeyError(f"Hypothesis {hypothesis_id} not found")

        before_dump = existing.model_dump()
        updated = existing.model_copy(deep=True)
        updated.status = status  # type: ignore
        updated.ruled_out_by = reason
        self._record_event(
            event_type="HYPOTHESIS_STATUS_CHANGED",
            target=hypothesis_id,
            before=before_dump,
            after=updated.model_dump(),
        )
        return self.storage.hypotheses[hypothesis_id]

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
        self._record_event(
            event_type="EDGE_ADDED",
            target=edge.edge_id,
            after=edge.model_dump(),
        )
        return edge

    def upsert_edge(
        self, edge_type: str, src: str, dst: str, data: dict[str, Any] | None = None
    ) -> Edge:
        """Create or update an edge keyed by (edge_type, src, dst) without duplicates."""
        payload = data or {}
        for existing in self.storage.edges:
            if existing.edge_type == edge_type and existing.src == src and existing.dst == dst:
                if existing.data == payload:
                    return existing
                before_dump = existing.model_dump()
                updated = existing.model_copy(update={"data": payload})
                self._record_event(
                    event_type="EDGE_UPDATED",
                    target=updated.edge_id,
                    before=before_dump,
                    after=updated.model_dump(),
                )
                return updated
        return self.add_edge(edge_type, src, dst, payload)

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
        self.storage.append_and_apply(event)
