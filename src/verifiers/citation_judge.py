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
from src.reasoning.pubmed import PubMedClient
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

    def __init__(
        self,
        corpus: GuidelineCorpus,
        llm: LLMClient,
        pubmed: PubMedClient | None = None,
    ):
        self.corpus = corpus
        self.llm = llm
        self.pubmed = pubmed

    def _do_verify(self, claim: Claim, view: CaseView, kb: KB) -> Verdict:
        # Preserve legacy lowercase hypothesis slug for replay cache-key stability
        claim_hypothesis = claim.hypothesis_id or ""
        if claim_hypothesis.startswith("h-"):
            claim_hypothesis = claim_hypothesis[2:].replace("-", " ")
        disease_name = next(
            (h.name for h in view.hypotheses if h.id == claim.hypothesis_id),
            claim_hypothesis,
        )

        # Look up candidate guideline chunks relevant to the disease first (preserves replay)
        relevant_chunks = self.corpus.find_relevant_chunks(claim_hypothesis)
        source_kind = "guideline"
        source_text = ""
        chunk_payload: dict[str, str] = {}
        citation_meta: dict[str, str | None] = {}

        if relevant_chunks:
            target_chunk = relevant_chunks[0]
            source_text = target_chunk.text
            chunk_payload = {
                "chunk_id": target_chunk.chunk_id,
                "guideline": target_chunk.guideline,
                "section": target_chunk.section,
                "text": target_chunk.text,
            }
            citation_meta = {
                "source": target_chunk.source_corpus,
                "chunk_id": target_chunk.chunk_id,
                "title": f"{target_chunk.guideline} ({target_chunk.edition}, {target_chunk.section})",
                "pmid": None,
                "doi": None,
                "url": None,
                "authors": None,
                "journal": target_chunk.guideline,
                "year": target_chunk.edition,
            }
        elif self.pubmed is not None:
            finding_display = next(
                (f.code.display for f in view.findings if f.id == claim.finding_id),
                None,
            )
            articles = self.pubmed.search_for_claim(disease_name, finding_display, max_results=3)
            articles = [a for a in articles if a.abstract]
            if articles:
                art = articles[0]
                source_kind = "pubmed"
                source_text = art.abstract
                chunk_payload = {
                    "chunk_id": f"pmid-{art.pmid}",
                    "guideline": f"{art.citation_short} - {art.title}",
                    "section": f"PubMed PMID {art.pmid} Abstract",
                    "text": art.abstract,
                }
                citation_meta = {
                    "source": "pubmed",
                    "chunk_id": f"pmid-{art.pmid}",
                    "title": art.title,
                    "pmid": art.pmid,
                    "doi": art.doi,
                    "url": art.url,
                    "authors": art.authors,
                    "journal": art.journal,
                    "year": art.year,
                }

        if not chunk_payload:
            return Verdict(
                verdict_id=f"v-cite-{claim.claim_id}",
                claim_id=claim.claim_id,
                claim_type=claim.type,
                result=VerdictResult.UNVERIFIABLE,
                unverifiable_reason="no_source_found",
                deterministic=False,
                verifier=f"{self.name}@{self.version}",
                model=self.llm.judge_model,
                reason=f"No guideline chunks or PubMed abstracts found for disease '{disease_name}'",
                latency_ms=1,
            )

        inputs = {
            "claim": {
                "claim_id": claim.claim_id,
                "finding_id": claim.finding_id,
                "hypothesis": claim_hypothesis,
                "proposed_relation": claim.proposed_relation,
            },
            "chunk": chunk_payload,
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
        span = span_check(source_text, quoted_text)
        if not span:
            # Hallmark hallucination detection: Quote not found in source text
            source_label = "PubMed abstract" if source_kind == "pubmed" else "guideline chunk"
            return Verdict(
                verdict_id=f"v-cite-{claim.claim_id}",
                claim_id=claim.claim_id,
                claim_type=claim.type,
                result=VerdictResult.UNVERIFIABLE,
                unverifiable_reason="no_source_found",
                deterministic=False,
                verifier=f"{self.name}@{self.version}",
                model=self.llm.judge_model,
                reason=f"Span check failed: Quoted sentence not found verbatim in {source_label}",
                latency_ms=res.latency_ms,
            )

        citation = Citation(
            source=citation_meta["source"] or source_kind,
            chunk_id=citation_meta["chunk_id"] or "",
            quote=quoted_text,
            pmid=citation_meta["pmid"],
            doi=citation_meta["doi"],
            url=citation_meta["url"],
            title=citation_meta["title"],
            authors=citation_meta["authors"],
            journal=citation_meta["journal"],
            year=citation_meta["year"],
            grounded=True,
        )

        if entails:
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
            citation=citation,
            deterministic=False,
            verifier=f"{self.name}@{self.version}",
            model=self.llm.judge_model,
            reason=output.get("rationale", "Guideline passage refutes or fails to entail claim"),
            latency_ms=res.latency_ms,
        )
