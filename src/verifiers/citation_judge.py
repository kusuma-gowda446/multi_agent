"""Citation Entailment Judge verifier (LLM-judged with exact character span grounding).

Owner: Deepa (Knowledge and numbers) & Hema (Verifier Catalogue).
Docs: docs/08-verification.md sections 1-2 & docs/team/deepa.md Phase 2 task 2.
"""

from src.common.errors import LLMInvalidOutput, LLMUnavailable
from src.common.llm import LLMClient
from src.common.models import Citation, Claim, Verdict
from src.common.span import span_check
from src.common.types import ClaimType, VerdictResult
from src.graph.models import CaseView
from src.reasoning.corpus import GuidelineCorpus
from src.reasoning.kb import KB
from src.verifiers.base import BaseVerifier

CITATION_JUDGE_OUTPUT_SCHEMA = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "title": "CitationJudgeOutput",
    "type": "object",
    "required": ["entails", "quote", "rationale"],
    "additionalProperties": False,
    "properties": {
        "entails": {"type": "boolean"},
        "quote": {"type": "string"},
        "rationale": {"type": "string"},
    },
}


class CitationEntailmentJudge(BaseVerifier):
    """LLM-judged verifier running on Family B to verify guideline quote citations.

    Guardrails (08 section 2):
      1. Runs on independent model Family B (different lineage from proposer).
      2. Must quote an exact passage from the guideline corpus.
      3. The quote is verified character-for-character via span_check against the corpus.
      4. If span check fails, the verdict is rejected.
      5. LLM-judged SUPPORT without a KB LR never moves a score.
    """

    name = "citation-entailment-judge"
    version = "0.2.0"
    deterministic = False
    handles = frozenset([ClaimType.FINDING_DISEASE_LINK])

    def __init__(self, corpus: GuidelineCorpus, llm: LLMClient):
        self.corpus = corpus
        self.llm = llm

    def _do_verify(self, claim: Claim, view: CaseView, kb: KB) -> Verdict:
        # Identify disease name
        disease_name = claim.hypothesis_id or ""
        if disease_name.startswith("h-"):
            disease_name = disease_name[2:].replace("-", " ")

        # Look up candidate guideline chunks relevant to the disease
        relevant_chunks = self.corpus.find_relevant_chunks(disease_name)
        if not relevant_chunks:
            return Verdict(
                verdict_id=f"v-cite-{claim.claim_id}",
                claim_id=claim.claim_id,
                claim_type=claim.type,
                result=VerdictResult.UNVERIFIABLE,
                unverifiable_reason="no_source_found",
                deterministic=False,
                verifier=f"{self.name}@{self.version}",
                model=self.llm.judge_model,
                reason=f"No guideline chunks found for disease '{disease_name}'",
                latency_ms=1,
            )

        target_chunk = relevant_chunks[0]

        inputs = {
            "claim": {
                "claim_id": claim.claim_id,
                "finding_id": claim.finding_id,
                "hypothesis": disease_name,
                "proposed_relation": claim.proposed_relation,
            },
            "chunk": {
                "chunk_id": target_chunk.chunk_id,
                "guideline": target_chunk.guideline,
                "section": target_chunk.section,
                "text": target_chunk.text,
            },
        }

        try:
            res = self.llm.complete_json(
                role="judge",
                prompt_id="citation-entailment",
                prompt_version="v1",
                inputs=inputs,
                output_schema=CITATION_JUDGE_OUTPUT_SCHEMA,
                max_retries=1,
            )
        except (LLMUnavailable, LLMInvalidOutput) as exc:
            return Verdict(
                verdict_id=f"v-cite-{claim.claim_id}",
                claim_id=claim.claim_id,
                claim_type=claim.type,
                result=VerdictResult.UNVERIFIABLE,
                unverifiable_reason="tool_unavailable",
                deterministic=False,
                verifier=f"{self.name}@{self.version}",
                model=self.llm.judge_model,
                reason=f"LLM Judge call failed: {exc}",
                latency_ms=1,
            )

        output = res.output
        quoted_text = output.get("quote", "").strip()
        entails = bool(output.get("entails", False))

        # Strict character-for-character span check
        span = span_check(target_chunk.text, quoted_text)
        if not span:
            # Hallmark hallucination detection: Quote not found in source text
            return Verdict(
                verdict_id=f"v-cite-{claim.claim_id}",
                claim_id=claim.claim_id,
                claim_type=claim.type,
                result=VerdictResult.UNVERIFIABLE,
                unverifiable_reason="no_source_found",
                deterministic=False,
                verifier=f"{self.name}@{self.version}",
                model=self.llm.judge_model,
                reason="Span check failed: Quoted sentence not found verbatim in guideline chunk",
                latency_ms=res.latency_ms,
            )

        if entails:
            citation = Citation(
                source=target_chunk.source_corpus,
                chunk_id=target_chunk.chunk_id,
                quote=quoted_text,
            )
            return Verdict(
                verdict_id=f"v-cite-{claim.claim_id}",
                claim_id=claim.claim_id,
                claim_type=claim.type,
                result=VerdictResult.SUPPORT,
                citation=citation,
                deterministic=False,
                verifier=f"{self.name}@{self.version}",
                model=self.llm.judge_model,
                reason=output.get("rationale", "Passage entails clinical relation"),
                latency_ms=res.latency_ms,
            )

        return Verdict(
            verdict_id=f"v-cite-{claim.claim_id}",
            claim_id=claim.claim_id,
            claim_type=claim.type,
            result=VerdictResult.REFUTE,
            citation=Citation(
                source=target_chunk.source_corpus,
                chunk_id=target_chunk.chunk_id,
                quote=quoted_text,
            ),
            deterministic=False,
            verifier=f"{self.name}@{self.version}",
            model=self.llm.judge_model,
            reason=output.get("rationale", "Guideline passage refutes or fails to entail claim"),
            latency_ms=res.latency_ms,
        )
