"""KB Link Checker verifier (deterministic).

Owner: Hema (Reasoning agents and checks).
Docs: docs/08-verification.md section 2 & docs/INTERFACES.md section 8.2.

Verdict meaning follows docs/08 section 1 and docs/07 B2:
  SUPPORT = the finding, as observed, is evidence FOR the hypothesis (LR > 1)
  REFUTE  = the finding, as observed, is evidence AGAINST the hypothesis (LR < 1)
The proposer's claimed relation does not change the verdict. When the proposer claimed
the opposite direction, the reason records it as a proposer error (08 section 4).
"""

from typing import Any

from src.common.models import Citation, Claim, Verdict
from src.common.types import ClaimType, VerdictResult
from src.reasoning.kb import KB
from src.verifiers.base import BaseVerifier


def hypothesis_name(claim: Claim, view: Any) -> str:
    """Resolve the hypothesis name for a claim from the case view, else from its id."""
    if view is not None and hasattr(view, "hypotheses"):
        for h in view.hypotheses:
            if h.id == claim.hypothesis_id:
                return h.name
    name = claim.hypothesis_id or ""
    if name.startswith("h-"):
        name = name[2:].replace("-", " ")
    return name


class KBLinkChecker(BaseVerifier):
    """Deterministic verifier that validates finding-disease links against the reviewed KB."""

    name = "kb-link-checker"
    version = "0.3.0"
    deterministic = True
    handles = frozenset([ClaimType.FINDING_DISEASE_LINK])

    def _verdict(self, claim: Claim, result: VerdictResult, reason: str, **kw: Any) -> Verdict:
        return Verdict(
            verdict_id=f"v-kblk-{claim.claim_id}",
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

        disease = hypothesis_name(claim, view)
        finding = None
        if view is not None and hasattr(view, "findings"):
            finding = next((f for f in view.findings if f.id == claim.finding_id), None)
        if finding is None:
            return self._verdict(
                claim,
                VerdictResult.UNVERIFIABLE,
                f"Finding {claim.finding_id} not in case view",
                unverifiable_reason="no_source_found",
            )

        link = kb.find_link(disease, finding)
        if link is None:
            return self._verdict(
                claim,
                VerdictResult.UNVERIFIABLE,
                f"No reviewed KB entry links {finding.code.display} to {disease}",
                unverifiable_reason="no_source_found",
            )

        lr = link.lr
        status = "present" if link.evidence.present else "absent"
        if lr is None or lr == 1.0:
            return self._verdict(
                claim,
                VerdictResult.UNVERIFIABLE,
                f"KB entry {link.entry.id} has no LR for {link.evidence.display} {status}",
                unverifiable_reason="no_source_found",
                kb_entry=link.entry.id,
            )

        result = VerdictResult.SUPPORT if lr > 1.0 else VerdictResult.REFUTE
        reason = (
            f"KB entry {link.entry.id}: {link.evidence.display} {status} gives "
            f"LR={lr} for {link.entry.disease.display}"
        )
        expected = "supports" if result == VerdictResult.SUPPORT else "refutes"
        if claim.proposed_relation and claim.proposed_relation != expected:
            reason += f" (proposer claimed '{claim.proposed_relation}': proposer error)"

        citation = None
        src = link.entry.source
        if src.pmid and src.abstract_quote:
            citation = Citation(
                source="pubmed",
                chunk_id=f"pmid-{src.pmid}",
                quote=src.abstract_quote,
                pmid=src.pmid,
                doi=src.doi,
                url=src.pubmed_url or f"https://pubmed.ncbi.nlm.nih.gov/{src.pmid}/",
                title=src.title,
                grounded=True,
            )

        return self._verdict(
            claim,
            result,
            reason,
            kb_entry=link.entry.id,
            citation=citation,
            latency_ms=1,
        )
