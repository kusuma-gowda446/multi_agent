"""Unexplained findings computation and Devil's Advocate round (premature closure defense).

Owner: Hema (Reasoning agents and checks).
Docs: docs/07-reasoning-and-scoring.md Part A4 & docs/INTERFACES.md section 8.1.
"""

import logging

from src.common.clock import IdFactory
from src.common.errors import LLMInvalidOutput, LLMUnavailable
from src.common.llm import LLMClient
from src.common.models import Claim, Finding, Hypothesis, hypothesis_id
from src.common.types import ClaimType, VerdictResult
from src.graph.models import CaseView
from src.reasoning.proposer import ProposerResult

logger = logging.getLogger("medagents.devils_advocate")

DEVILS_ADVOCATE_OUTPUT_SCHEMA = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "title": "DevilsAdvocateOutput",
    "type": "object",
    "required": ["alternative_candidates", "claims"],
    "additionalProperties": False,
    "properties": {
        "alternative_candidates": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["name", "rationale"],
                "additionalProperties": False,
                "properties": {
                    "name": {"type": "string"},
                    "rationale": {"type": "string"},
                },
            },
        },
        "claims": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["finding_id", "hypothesis_name", "proposed_relation", "reason"],
                "additionalProperties": False,
                "properties": {
                    "finding_id": {"type": "string"},
                    "hypothesis_name": {"type": "string"},
                    "proposed_relation": {"type": "string", "enum": ["supports", "refutes"]},
                    "reason": {"type": "string"},
                },
            },
        },
    },
}


def unexplained_findings(view: CaseView, top_k: int = 5) -> list[Finding]:
    """Find confirmed abnormal findings with no verified SUPPORT link to any top-k hypothesis (07 A4).

    Fights premature closure by surfacing clinical evidence left unexplained by the leading candidates.
    """
    top_hyps = view.top_hypotheses(k=top_k)
    top_hyp_ids = {h.id for h in top_hyps}

    # Query the NetworkX property graph for findings connected via `supports` edges,
    # plus verdict-based fallback for standalone CaseView fixtures.
    explained_finding_ids: set[str] = view.explained_finding_ids(top_hyp_ids)
    for c in view.claims:
        if c.hypothesis_id in top_hyp_ids and c.finding_id:
            verdict = view.verdict_for(c.claim_id)
            if verdict and verdict.result == VerdictResult.SUPPORT:
                explained_finding_ids.add(c.finding_id)

    unexplained: list[Finding] = []
    for f in view.confirmed_findings():
        # Only consider findings asserted present or abnormal
        if f.assertion == "present" or f.interpretation in (
            "low",
            "high",
            "critical_low",
            "critical_high",
            "abnormal",
        ):
            if f.id not in explained_finding_ids:
                unexplained.append(f)

    return unexplained


def devils_advocate_round(
    view: CaseView,
    unexplained: list[Finding],
    llm: LLMClient,
    id_factory: IdFactory,
    round_num: int = 2,
) -> ProposerResult:
    """Challenge leading diagnoses by asking what alternatives/co-existing illnesses explain residual findings."""
    top_hyps = view.top_hypotheses(k=5)
    inputs = {
        "context": view.context.model_dump(),
        "top_hypotheses": [
            {"name": h.name, "band": h.band.value, "p_calibrated": h.p_calibrated} for h in top_hyps
        ],
        "unexplained_findings": [
            {
                "id": f.id,
                "display": f.code.display,
                "assertion": f.assertion,
                "value": f.value,
                "unit": f.unit,
            }
            for f in unexplained
        ],
        "round": round_num,
    }

    try:
        res = llm.complete_json(
            role="proposer",
            prompt_id="devils-advocate",
            prompt_version="v1",
            inputs=inputs,
            output_schema=DEVILS_ADVOCATE_OUTPUT_SCHEMA,
            max_retries=1,
        )
    except (LLMUnavailable, LLMInvalidOutput) as exc:
        logger.warning("Devil's advocate challenge failed: %s", exc)
        return ProposerResult(candidates=[], claims=[], failed=True, error_message=str(exc))

    raw = res.output
    candidates: list[Hypothesis] = []
    for cand in raw.get("alternative_candidates", []):
        cand_name = cand["name"].strip()
        h_id = hypothesis_id(cand_name)
        candidates.append(
            Hypothesis(
                id=h_id,
                encounter_id=view.encounter_id,
                name=cand_name,
                origin=["LLM"],
                must_not_miss=False,
                rationale=cand.get("rationale"),
                round=round_num,
            )
        )

    claims: list[Claim] = []
    for cl in raw.get("claims", []):
        target_name = cl["hypothesis_name"].strip()
        h_id = hypothesis_id(target_name)
        claims.append(
            Claim(
                claim_id=id_factory.new_id("claim-da"),
                encounter_id=view.encounter_id,
                type=ClaimType.FINDING_DISEASE_LINK,
                finding_id=cl["finding_id"],
                hypothesis_id=h_id,
                proposed_relation=cl.get("proposed_relation", "supports"),
                proposed_by=f"devils-advocate@{res.model}:{res.prompt_ref}",
                round=round_num,
            )
        )

    tokens_used = res.tokens_in + res.tokens_out
    latency_ms = res.latency_ms

    return ProposerResult(
        candidates=candidates,
        claims=claims,
        tokens_used=tokens_used,
        latency_ms=latency_ms,
        failed=False,
    )
