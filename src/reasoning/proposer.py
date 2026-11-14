"""LLM candidate diagnosis and claim proposer with schema-constrained output.

Owner: Hema (Reasoning agents and checks).
Docs: docs/INTERFACES.md section 8.1, docs/07-reasoning-and-scoring.md Part A3 & D.
"""

import logging

from pydantic import BaseModel

from src.common.clock import IdFactory
from src.common.errors import LLMInvalidOutput, LLMUnavailable
from src.common.llm import LLMClient
from src.common.models import Claim, Hypothesis
from src.common.types import ClaimType
from src.graph.models import CaseView

logger = logging.getLogger("medagents.proposer")

PROPOSER_OUTPUT_SCHEMA = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "title": "ProposerOutput",
    "type": "object",
    "required": ["candidates", "claims"],
    "additionalProperties": False,
    "properties": {
        "candidates": {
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


class ProposerResult(BaseModel):
    candidates: list[Hypothesis]
    claims: list[Claim]
    tokens_used: int = 0
    latency_ms: int = 0
    failed: bool = False
    error_message: str | None = None


def propose_candidates(
    view: CaseView,
    llm: LLMClient,
    id_factory: IdFactory,
    round_num: int = 1,
) -> ProposerResult:
    """Generate candidate diagnoses and finding claims via LLM with strict validation.

    Enforces:
      - Prompt v1 adherence.
      - Output validation against PROPOSER_OUTPUT_SCHEMA.
      - Graceful degradation if LLM is unavailable (09 section 1).
    """
    inputs = {
        "context": view.context.model_dump(),
        "confirmed_findings": [
            {
                "id": f.id,
                "display": f.code.display,
                "assertion": f.assertion,
                "value": f.value,
                "unit": f.unit,
            }
            for f in view.confirmed_findings()
        ],
        "existing_hypotheses": [h.name for h in view.hypotheses],
        "round": round_num,
    }

    try:
        llm_res = llm.complete_json(
            role="proposer",
            prompt_id="proposer",
            prompt_version="v1",
            inputs=inputs,
            output_schema=PROPOSER_OUTPUT_SCHEMA,
            max_retries=1,
        )
    except (LLMUnavailable, LLMInvalidOutput) as exc:
        logger.warning(
            "Proposer LLM call failed: %s. Continuing with KB and must-not-miss candidates.",
            exc,
        )
        return ProposerResult(candidates=[], claims=[], failed=True, error_message=str(exc))

    raw = llm_res.output
    candidates: list[Hypothesis] = []
    for cand in raw.get("candidates", []):
        cand_name = cand["name"].strip()
        h_id = f"h-{cand_name.lower().replace(' ', '-')}"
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
        h_id = f"h-{target_name.lower().replace(' ', '-')}"
        claims.append(
            Claim(
                claim_id=id_factory.new_id("claim-llm"),
                encounter_id=view.encounter_id,
                type=ClaimType.FINDING_DISEASE_LINK,
                finding_id=cl["finding_id"],
                hypothesis_id=h_id,
                proposed_relation=cl.get("proposed_relation", "supports"),
                proposed_by=f"proposer@{llm_res.model}:{llm_res.prompt_ref}",
                round=round_num,
            )
        )

    tokens_used = llm_res.tokens_in + llm_res.tokens_out
    latency_ms = llm_res.latency_ms

    return ProposerResult(
        candidates=candidates,
        claims=claims,
        tokens_used=tokens_used,
        latency_ms=latency_ms,
        failed=False,
    )
