"""Case graph data structures, events, NetworkX property-graph helpers, and snapshot views.

Owner: Poojitha (Data path, privacy and security).
Docs: docs/INTERFACES.md section 3 & docs/04-case-graph.md sections 1-5.
"""

from __future__ import annotations

from typing import Any, Literal

import networkx as nx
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


def encounter_node_id(encounter_id: str) -> str:
    """Canonical node id for the root encounter node in the property graph."""
    return f"encounter:{encounter_id}"


def add_finding_to_graph(g: nx.MultiDiGraph, encounter_id: str, f: Finding) -> None:
    """Materialize a Finding node and its structural Encounter -> Finding edge."""
    g.add_node(
        f.id,
        node_type="Finding",
        kind=f.kind,
        display=f.code.display,
        code=f.code.code,
        system=f.code.system,
        assertion=f.assertion,
        value=f.value,
        unit=f.unit,
        interpretation=f.interpretation,
        trust_tier=f.trust_tier.value,
        confirmation_status=f.confirmation.status,
        data=f.model_dump(),
    )
    enc_nid = encounter_node_id(encounter_id)
    if enc_nid in g:
        key = f"struct:has_finding:{f.id}"
        if not g.has_edge(enc_nid, f.id, key=key):
            g.add_edge(enc_nid, f.id, key=key, edge_id=key, edge_type="has_finding", data={})


def add_hypothesis_to_graph(g: nx.MultiDiGraph, encounter_id: str, h: Hypothesis) -> None:
    """Materialize a Hypothesis node and its structural Encounter -> Hypothesis edge."""
    g.add_node(
        h.id,
        node_type="Hypothesis",
        name=h.name,
        status=h.status,
        must_not_miss=h.must_not_miss,
        prior=h.prior,
        p_raw=h.p_raw,
        p_calibrated=h.p_calibrated,
        band=h.band.value,
        origin=list(h.origin),
        data=h.model_dump(),
    )
    enc_nid = encounter_node_id(encounter_id)
    if enc_nid in g:
        key = f"struct:has_hypothesis:{h.id}"
        if not g.has_edge(enc_nid, h.id, key=key):
            g.add_edge(enc_nid, h.id, key=key, edge_id=key, edge_type="has_hypothesis", data={})


def add_claim_to_graph(g: nx.MultiDiGraph, c: Claim) -> None:
    """Materialize a Claim node and structural links to its finding/hypothesis."""
    g.add_node(
        c.claim_id,
        node_type="Claim",
        claim_type=c.type.value,
        finding_id=c.finding_id,
        hypothesis_id=c.hypothesis_id,
        proposed_relation=c.proposed_relation,
        proposed_by=c.proposed_by,
        round=c.round,
        data=c.model_dump(),
    )
    if c.finding_id and c.finding_id in g:
        key = f"struct:targets_finding:{c.claim_id}"
        if not g.has_edge(c.claim_id, c.finding_id, key=key):
            g.add_edge(
                c.claim_id,
                c.finding_id,
                key=key,
                edge_id=key,
                edge_type="targets_finding",
                data={},
            )
    if c.hypothesis_id and c.hypothesis_id in g:
        key = f"struct:targets_hypothesis:{c.claim_id}"
        if not g.has_edge(c.claim_id, c.hypothesis_id, key=key):
            g.add_edge(
                c.claim_id,
                c.hypothesis_id,
                key=key,
                edge_id=key,
                edge_type="targets_hypothesis",
                data={},
            )


def add_verdict_to_graph(g: nx.MultiDiGraph, v: Verdict) -> None:
    """Materialize a Verdict node in the property graph."""
    g.add_node(
        v.verdict_id,
        node_type="Verdict",
        claim_id=v.claim_id,
        result=v.result.value,
        kb_entry=v.kb_entry,
        deterministic=v.deterministic,
        verifier=v.verifier,
        data=v.model_dump(),
    )


def add_edge_to_graph(g: nx.MultiDiGraph, edge: Edge) -> None:
    """Materialize a domain Edge (creating Test or DiseaseFeature placeholder node if needed)."""
    for nid in (edge.src, edge.dst):
        if nid.startswith("test:") and nid not in g:
            g.add_node(nid, node_type="Test", test_code=nid.removeprefix("test:"))
        elif nid.startswith("feature:"):
            attrs: dict[str, Any] = {
                "node_type": "DiseaseFeature",
                "name": edge.data.get("name") or nid.removeprefix("feature:"),
                "category": edge.data.get("category", "symptom"),
                "cost_type": edge.data.get("cost_type", "free"),
                "cost_inr": edge.data.get("cost_inr", 0.0),
            }
            if nid not in g:
                g.add_node(nid, **attrs)
            else:
                g.nodes[nid].update(attrs)
    g.add_edge(
        edge.src,
        edge.dst,
        key=edge.edge_id,
        edge_id=edge.edge_id,
        edge_type=edge.edge_type,
        data=dict(edge.data),
    )


def build_property_graph(
    encounter_id: str,
    context: PatientContext,
    findings: list[Finding],
    hypotheses: list[Hypothesis],
    claims: list[Claim],
    verdicts: list[Verdict],
    edges: list[Edge],
) -> nx.MultiDiGraph:
    """Build a NetworkX MultiDiGraph projection from domain objects."""
    g = nx.MultiDiGraph()
    g.add_node(
        encounter_node_id(encounter_id),
        node_type="Encounter",
        encounter_id=encounter_id,
        context=context.model_dump(),
    )
    for f in findings:
        add_finding_to_graph(g, encounter_id, f)
    for h in hypotheses:
        add_hypothesis_to_graph(g, encounter_id, h)
    for c in claims:
        add_claim_to_graph(g, c)
    for v in verdicts:
        add_verdict_to_graph(g, v)
    for e in edges:
        add_edge_to_graph(g, e)
    return g


class CaseView:
    """An immutable snapshot of the event-sourced NetworkX case graph at a single version."""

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
        graph: nx.MultiDiGraph | None = None,
    ):
        self.encounter_id = encounter_id
        self.version = version
        self.context = context
        self.findings = findings
        self.hypotheses = hypotheses
        self.claims = claims
        self.verdicts = verdicts
        self.edges = edges
        self._findings_by_id = {f.id: f for f in findings}
        self._hypotheses_by_id = {h.id: h for h in hypotheses}
        base_graph = (
            graph
            if graph is not None
            else build_property_graph(
                encounter_id, context, findings, hypotheses, claims, verdicts, edges
            )
        )
        # Read-only frozen NetworkX property graph shared with every agent
        self.graph: nx.MultiDiGraph = nx.freeze(base_graph.copy())

    def confirmed_findings(self) -> list[Finding]:
        """Return findings confirmed at tiers T1 to T5 and not rejected (04 section 3)."""
        return [
            f
            for f in self.findings
            if f.trust_tier
            in (TrustTier.T1, TrustTier.T2, TrustTier.T3, TrustTier.T4, TrustTier.T5)
            and f.confirmation.status != "rejected"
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

    def neighbors_for(
        self,
        node_id: str,
        edge_type: str | None = None,
        direction: Literal["out", "in", "both"] = "out",
    ) -> list[tuple[str, dict[str, Any]]]:
        """Query adjacent nodes in the NetworkX property graph filtered by edge_type."""
        if node_id not in self.graph:
            return []
        results: list[tuple[str, dict[str, Any]]] = []
        if direction in ("out", "both"):
            for _src, dst, edata in self.graph.out_edges(node_id, data=True):
                if edge_type is None or edata.get("edge_type") == edge_type:
                    results.append((dst, edata))
        if direction in ("in", "both"):
            for src, _dst, edata in self.graph.in_edges(node_id, data=True):
                if edge_type is None or edata.get("edge_type") == edge_type:
                    results.append((src, edata))
        return results

    def supporting_findings(self, hypothesis_id: str) -> list[Finding]:
        """Return Finding nodes connected to `hypothesis_id` via `supports` edges."""
        out: list[Finding] = []
        seen: set[str] = set()
        for src, _edata in self.neighbors_for(hypothesis_id, edge_type="supports", direction="in"):
            if src not in seen and src in self._findings_by_id:
                seen.add(src)
                out.append(self._findings_by_id[src])
        return out

    def refuting_findings(self, hypothesis_id: str) -> list[Finding]:
        """Return Finding nodes connected to `hypothesis_id` via `refutes` edges."""
        out: list[Finding] = []
        seen: set[str] = set()
        for src, _edata in self.neighbors_for(hypothesis_id, edge_type="refutes", direction="in"):
            if src not in seen and src in self._findings_by_id:
                seen.add(src)
                out.append(self._findings_by_id[src])
        return out

    def contradictions_for(self, finding_id: str) -> list[dict[str, Any]]:
        """Return contradiction edge payloads touching `finding_id`."""
        return [
            {"other_node": nid, **edata}
            for nid, edata in self.neighbors_for(
                finding_id, edge_type="contradicts", direction="both"
            )
        ]

    def explained_finding_ids(self, hypothesis_ids: set[str] | None = None) -> set[str]:
        """Return IDs of findings that have a verified `supports` edge to target hypotheses."""
        targets = hypothesis_ids if hypothesis_ids is not None else set(self._hypotheses_by_id)
        explained: set[str] = set()
        for hid in targets:
            for src, _edata in self.neighbors_for(hid, edge_type="supports", direction="in"):
                explained.add(src)
        return explained

    def disease_features_for(self, hypothesis_id: str) -> list[dict[str, Any]]:
        """Return Agent 3 independent disease-symptom/test links targeting `hypothesis_id`."""
        items: list[dict[str, Any]] = []
        for src, edata in self.neighbors_for(
            hypothesis_id, edge_type="disease_feature", direction="in"
        ):
            payload = dict(edata.get("data") or {})
            payload["feature_node_id"] = src
            payload["hypothesis_id"] = hypothesis_id
            items.append(payload)
        return items

    def unsatisfied_free_features(
        self, hypothesis_ids: set[str] | None = None
    ) -> list[dict[str, Any]]:
        """Return unknown free symptom/sign/exposure features across target hypotheses."""
        targets = hypothesis_ids if hypothesis_ids is not None else set(self._hypotheses_by_id)
        grouped: dict[str, dict[str, Any]] = {}
        for hid in targets:
            hyp = self._hypotheses_by_id.get(hid)
            if hyp is None or hyp.status == "ruled_out":
                continue
            for item in self.disease_features_for(hid):
                if item.get("satisfied") != "unknown" or item.get("cost_type", "free") != "free":
                    continue
                name = str(item.get("name") or "").strip()
                if not name:
                    continue
                key = name.lower()
                if key not in grouped:
                    grouped[key] = {
                        "name": name,
                        "category": item.get("category", "symptom"),
                        "cost_inr": 0.0,
                        "targets": [],
                        "pmid": item.get("pmid"),
                        "quote": item.get("quote"),
                    }
                if hyp.name not in grouped[key]["targets"]:
                    grouped[key]["targets"].append(hyp.name)
        return list(grouped.values())

    def graph_summary(self) -> dict[str, Any]:
        """Summarize NetworkX property graph nodes and edges by type."""
        node_counts: dict[str, int] = {}
        for _nid, ndata in self.graph.nodes(data=True):
            ntype = str(ndata.get("node_type", "Unknown"))
            node_counts[ntype] = node_counts.get(ntype, 0) + 1
        edge_counts: dict[str, int] = {}
        for _u, _v, edata in self.graph.edges(data=True):
            etype = str(edata.get("edge_type", "unknown"))
            edge_counts[etype] = edge_counts.get(etype, 0) + 1
        return {
            "total_nodes": self.graph.number_of_nodes(),
            "total_edges": self.graph.number_of_edges(),
            "nodes_by_type": node_counts,
            "edges_by_type": edge_counts,
        }
