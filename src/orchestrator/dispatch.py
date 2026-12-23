"""Targeted verifier dispatch with verdict caching and disagreement resolution.

Owner: Kusuma (Control, screen and measurement).
Docs: docs/INTERFACES.md section 8.3 & docs/08-verification.md sections 3-4.
"""

from src.common.models import Claim, Verdict
from src.common.types import ClaimType, VerdictResult
from src.graph.models import CaseView
from src.reasoning.kb import KB
from src.verifiers.base import Verifier


class VerdictCache:
    """In-memory or persistent cache of verified claims."""

    def __init__(self):
        self._cache: dict[tuple[str, str, str, str | None, str | None, str], Verdict] = {}

    def get(self, claim: Claim, kb_version: str, verifier_version: str) -> Verdict | None:
        key = (
            claim.type.value,
            claim.proposed_relation or "",
            claim.finding_id or "",
            claim.hypothesis_id,
            kb_version,
            verifier_version,
        )
        return self._cache.get(key)

    def put(self, claim: Claim, kb_version: str, verifier_version: str, verdict: Verdict) -> None:
        key = (
            claim.type.value,
            claim.proposed_relation or "",
            claim.finding_id or "",
            claim.hypothesis_id,
            kb_version,
            verifier_version,
        )
        self._cache[key] = verdict


def dispatch(
    claims: list[Claim],
    verifiers: list[Verifier],
    view: CaseView,
    kb: KB,
    cache: VerdictCache | None = None,
    max_llm_calls: int | None = None,
) -> list[Verdict]:
    """Route claims only to handling verifiers, caching results and resolving conflicts (08 section 3-4)."""
    if cache is None:
        cache = VerdictCache()

    final_verdicts: list[Verdict] = []
    llm_calls_used = 0
    llm_unavailable = False

    for claim in claims:
        # Targeted dispatch: select verifiers whose handles include claim.type
        eligible_verifiers = [v for v in verifiers if claim.type in v.handles]
        if not eligible_verifiers:
            final_verdicts.append(
                Verdict(
                    verdict_id=f"v-na-{claim.claim_id}",
                    claim_id=claim.claim_id,
                    claim_type=claim.type,
                    result=VerdictResult.NOT_APPLICABLE,
                    deterministic=True,
                    verifier="dispatcher@0.1.0",
                    reason=f"No verifiers registered for claim type {claim.type}",
                )
            )
            continue

        def run(v: Verifier, claim: Claim = claim) -> Verdict:
            # MNM_STATUS and FACT_CONSISTENCY depend on all current findings in view, not one finding_id
            if claim.type in (ClaimType.MNM_STATUS, ClaimType.FACT_CONSISTENCY):
                return v.verify(claim, view, kb)
            cached = cache.get(claim, kb.version, v.version)
            if cached:
                if cached.claim_id == claim.claim_id:
                    return cached
                return cached.model_copy(
                    update={
                        "claim_id": claim.claim_id,
                        "verdict_id": f"{cached.verdict_id}#{claim.claim_id}",
                    }
                )
            verdict = v.verify(claim, view, kb)
            cache.put(claim, kb.version, v.version, verdict)
            return verdict

        # Deterministic verifiers first. LLM judges run only when no deterministic verifier
        # decided, and only for claims an LLM proposed (08 section 3: the Citation Entailment
        # Judge is used when the KB has no entry). KB-generated claims always have an entry.
        verdicts_for_claim = [run(v) for v in eligible_verifiers if v.deterministic]
        decided = any(
            vd.result in (VerdictResult.SUPPORT, VerdictResult.REFUTE) for vd in verdicts_for_claim
        )
        llm_proposed = claim.proposed_by.startswith(("proposer", "devils-advocate"))
        if not decided and llm_proposed:
            for v in eligible_verifiers:
                if v.deterministic:
                    continue
                if llm_unavailable or (
                    max_llm_calls is not None and llm_calls_used >= max_llm_calls
                ):
                    verdicts_for_claim.append(
                        Verdict(
                            verdict_id=f"v-skip-{claim.claim_id}",
                            claim_id=claim.claim_id,
                            claim_type=claim.type,
                            result=VerdictResult.UNVERIFIABLE,
                            unverifiable_reason="tool_unavailable",
                            deterministic=False,
                            verifier=f"{v.name}@{v.version}",
                            reason="LLM verifier budget reached or backend temporarily unavailable",
                        )
                    )
                    continue
                cached_hit = cache.get(claim, kb.version, v.version) is not None
                vd = run(v)
                if not cached_hit:
                    llm_calls_used += 1
                    if vd.unverifiable_reason == "tool_unavailable":
                        llm_unavailable = True
                verdicts_for_claim.append(vd)
        if not verdicts_for_claim:
            final_verdicts.append(
                Verdict(
                    verdict_id=f"v-skip-{claim.claim_id}",
                    claim_id=claim.claim_id,
                    claim_type=claim.type,
                    result=VerdictResult.UNVERIFIABLE,
                    unverifiable_reason="no_source_found",
                    deterministic=True,
                    verifier="dispatcher@0.2.0",
                    reason="No deterministic verifier decided and the claim was not LLM-proposed",
                )
            )
            continue

        # Disagreement and conflict resolution (08 section 4)
        # Rule 1: Deterministic verifier wins over LLM-judged verifier
        det_verdicts = [
            vd
            for vd in verdicts_for_claim
            if vd.deterministic and vd.result in (VerdictResult.SUPPORT, VerdictResult.REFUTE)
        ]
        if det_verdicts:
            chosen = det_verdicts[0]
            final_verdicts.append(chosen)
            continue

        # Rule 2: If multiple LLM judges disagree -> UNVERIFIABLE
        non_det = [
            vd
            for vd in verdicts_for_claim
            if not vd.deterministic and vd.result in (VerdictResult.SUPPORT, VerdictResult.REFUTE)
        ]
        if non_det:
            first_res = non_det[0].result
            if all(vd.result == first_res for vd in non_det):
                final_verdicts.append(non_det[0])
            else:
                final_verdicts.append(
                    Verdict(
                        verdict_id=f"v-disagree-{claim.claim_id}",
                        claim_id=claim.claim_id,
                        claim_type=claim.type,
                        result=VerdictResult.UNVERIFIABLE,
                        unverifiable_reason="judges_disagree",
                        deterministic=False,
                        verifier="dispatcher@0.1.0",
                        reason="Independent LLM judges disagreed on claim",
                    )
                )
            continue

        # Default fallback to first result
        final_verdicts.append(verdicts_for_claim[0])

    return final_verdicts
